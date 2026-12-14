"""The undo log: one JSON file per applied batch.

Logs live in a hidden ``.organizer-undo`` folder inside the organized folder. Each move
is written to the log *before* the file is moved (status ``pending``) and updated
afterwards (``moved``), so even an interrupted batch can be undone.

Example::

    {
      "format": 1,
      "batch": "2026-11-09T23:10:41+08:00",
      "id": "20261109-231041-503921",
      "status": "applied",
      "created_dirs": ["Assignments"],
      "moves": [
        {"from": "download_27.pdf",
         "to": "Assignments/Marketing_Assignment_Deadline_15_Nov.pdf",
         "sha256": "c71a...5b02", "size": 18211, "status": "moved"}
      ]
    }
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

UNDO_DIR_NAME = ".organizer-undo"
LOG_FORMAT = 1
UNDOABLE_STATUSES = ("applied", "in_progress")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def relative(path: Path, root: Path) -> str:
    """Path relative to ``root`` with forward slashes, so logs are portable."""
    return Path(path).relative_to(root).as_posix()


class BatchLog:
    """A single batch's log file."""

    def __init__(self, path: Path, data: dict[str, Any]):
        self.path = path
        self.data = data

    # -- creating and loading -------------------------------------------------
    @classmethod
    def create(cls, root: Path) -> BatchLog:
        folder = root / UNDO_DIR_NAME
        folder.mkdir(exist_ok=True)
        now = datetime.now().astimezone()
        batch_id = now.strftime("%Y%m%d-%H%M%S-%f")
        data = {
            "format": LOG_FORMAT,
            "batch": now.isoformat(timespec="seconds"),
            "id": batch_id,
            "root": str(root),
            "status": "in_progress",
            "created_dirs": [],
            "moves": [],
        }
        log = cls(folder / f"batch-{batch_id}.json", data)
        log.save()
        return log

    @classmethod
    def load(cls, path: Path) -> BatchLog:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("moves"), list):
            raise ValueError(f"Not an undo log: {path}")
        data.setdefault("created_dirs", [])
        data.setdefault("status", "applied")
        data.setdefault("id", Path(path).stem.removeprefix("batch-"))
        return cls(Path(path), data)

    # -- properties -----------------------------------------------------------
    @property
    def batch_id(self) -> str:
        return str(self.data.get("id", ""))

    @property
    def status(self) -> str:
        return str(self.data.get("status", ""))

    @property
    def created(self) -> str:
        return str(self.data.get("batch", ""))

    @property
    def moves(self) -> list[dict[str, Any]]:
        return self.data["moves"]

    @property
    def created_dirs(self) -> list[str]:
        return self.data["created_dirs"]

    def count(self, status: str) -> int:
        return sum(1 for move in self.moves if move.get("status") == status)

    # -- updating -------------------------------------------------------------
    def add_created_dir(self, rel_dir: str) -> None:
        self.created_dirs.append(rel_dir)
        self.save()

    def add_move(self, src: str, dst: str, sha256: str, size: int) -> dict[str, Any]:
        entry = {"from": src, "to": dst, "sha256": sha256, "size": size, "status": "pending"}
        self.moves.append(entry)
        self.save()
        return entry

    def update_move(self, entry: dict[str, Any], status: str, *, error: str = "", save: bool = True) -> None:
        entry["status"] = status
        if error:
            entry["error"] = error
        if save:
            self.save()

    def finish(self, status: str, **extra: Any) -> None:
        self.data["status"] = status
        self.data[f"{status}_at"] = _now()
        self.data.update(extra)
        self.save()

    def discard(self, root: Path) -> None:
        """Remove a log for a batch that moved nothing, and any empty folders it created."""
        remove_empty_dirs(root, self.created_dirs)
        try:
            self.path.unlink()
            self.path.parent.rmdir()  # only succeeds if no other logs remain
        except OSError:
            pass

    def save(self) -> None:
        """Write atomically: a crash can never leave a half-written log."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def remove_empty_dirs(root: Path, rel_dirs: list[str]) -> None:
    """Remove folders the organizer created, but only if they are empty."""
    for rel_dir in sorted(rel_dirs, key=len, reverse=True):
        try:
            (root / rel_dir).rmdir()
        except OSError:
            pass


def list_batches(root: str | Path) -> list[BatchLog]:
    """All readable logs for ``root``, newest first."""
    folder = Path(root).expanduser() / UNDO_DIR_NAME
    if not folder.is_dir():
        return []
    logs: list[BatchLog] = []
    for path in sorted(folder.glob("batch-*.json"), reverse=True):
        try:
            logs.append(BatchLog.load(path))
        except (OSError, ValueError):
            continue
    return logs


def latest_undoable(root: str | Path) -> BatchLog | None:
    for log in list_batches(root):
        if log.status in UNDOABLE_STATUSES:
            return log
    return None


def has_undoable_batch(root: str | Path | None) -> bool:
    return root is not None and latest_undoable(root) is not None
