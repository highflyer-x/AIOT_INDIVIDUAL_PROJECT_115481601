"""Apply an approved plan, and undo the most recent batch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .duplicates import sha256_file
from .fileops import existing_names, safe_move
from .history import BatchLog, latest_undoable, relative, remove_empty_dirs
from .models import Plan
from .naming import unique_name

ProgressCallback = Callable[[int, int, str], None]


class NothingToUndo(Exception):
    """There is no applied batch to undo in this folder."""


@dataclass
class ApplyResult:
    moved: list[tuple[Path, Path]] = field(default_factory=list)  # (old path, new path)
    failed: list[tuple[Path, str]] = field(default_factory=list)  # (file, reason)
    batch_id: str | None = None


@dataclass
class UndoResult:
    batch_id: str
    restored: list[tuple[Path, Path]] = field(default_factory=list)  # (from, back to)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (relative path, reason)


def _describe(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or type(exc).__name__


def apply_plan(plan: Plan, progress: ProgressCallback | None = None) -> ApplyResult:
    """Rename and move every selected change in ``plan``.

    Each file is handled independently: a problem with one file is reported and the
    others still go ahead. Existing files are never overwritten.
    """
    result = ApplyResult()
    items = plan.selected_changes
    if not items:
        return result

    root = plan.root
    log = BatchLog.create(root)
    result.batch_id = log.batch_id
    names_in_use: dict[Path, set[str]] = {}

    for index, item in enumerate(items, start=1):
        entry = None
        try:
            source = item.source
            if not source.is_file():
                raise FileNotFoundError("the file is no longer in the folder")
            dest_dir = root / item.folder if item.folder else root
            if dest_dir.exists() and not dest_dir.is_dir():
                raise NotADirectoryError(f'"{item.folder}" exists but is not a folder')
            if not dest_dir.exists():
                dest_dir.mkdir(parents=True)
                log.add_created_dir(relative(dest_dir, root))

            taken = names_in_use.get(dest_dir)
            if taken is None:
                taken = names_in_use[dest_dir] = existing_names(dest_dir)
            final_name = unique_name(item.new_name, taken)  # the disk may have changed since the scan
            taken.add(final_name.lower())
            destination = dest_dir / final_name

            entry = log.add_move(
                relative(source, root), relative(destination, root), sha256_file(source), source.stat().st_size
            )
            safe_move(source, destination)
            log.update_move(entry, "moved")
            result.moved.append((source, destination))
        except Exception as exc:  # report and carry on with the next file
            result.failed.append((item.source, _describe(exc)))
            if entry is not None:
                log.update_move(entry, "failed", error=_describe(exc))
        if progress:
            progress(index, len(items), f"Moved {item.source.name}")

    if result.moved:
        log.finish("applied", moved=len(result.moved), failed=len(result.failed))
    else:
        log.discard(root)
        result.batch_id = None
    return result


def undo_last_batch(root: str | Path, progress: ProgressCallback | None = None) -> UndoResult:
    """Move every file from the most recent batch back to its original name and place.

    A file is skipped (and reported) rather than forced back when it has gone missing,
    when another file now uses its original name, or when its contents changed after it
    was organized (detected with the SHA-256 fingerprint saved in the log).
    """
    folder = Path(root).expanduser().resolve()
    log = latest_undoable(folder)
    if log is None:
        raise NothingToUndo("There is nothing to undo in this folder.")

    result = UndoResult(batch_id=log.batch_id)
    entries = [entry for entry in log.moves if entry.get("status") in ("moved", "pending")]
    total = len(entries)

    for index, entry in enumerate(reversed(entries), start=1):
        current = folder / entry["to"]
        original = folder / entry["from"]
        reason = ""
        if not current.is_file():
            if entry.get("status") == "pending" and original.is_file():
                log.update_move(entry, "not_moved", save=False)  # interrupted before the move
            else:
                reason = "it is no longer where the organizer put it"
        elif original.exists():
            reason = "another file now uses its original name"
        elif sha256_file(current) != entry.get("sha256"):
            reason = "it was changed after it was organized"
        else:
            try:
                safe_move(current, original)
                log.update_move(entry, "restored", save=False)
                result.restored.append((current, original))
            except OSError as exc:
                reason = _describe(exc)

        if reason:
            log.update_move(entry, "skipped", error=reason, save=False)
            result.skipped.append((entry["to"], reason))
        if progress:
            progress(index, total, f"Restored {Path(entry['from']).name}")

    remove_empty_dirs(folder, log.created_dirs)
    log.finish("undone", restored=len(result.restored), skipped=len(result.skipped))
    return result
