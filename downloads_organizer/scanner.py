"""Find the supported files in a folder."""

from __future__ import annotations

import os
from pathlib import Path

from .models import FileInfo

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".txt"})

_TYPE_LABELS = {".pdf": "PDF document", ".txt": "plain-text file"}


def file_type_label(ext: str) -> str:
    return _TYPE_LABELS.get(ext.lower(), f"{ext.lstrip('.').upper()} file")


def scan_folder(root: str | Path, extensions: frozenset[str] = SUPPORTED_EXTENSIONS) -> list[FileInfo]:
    """Return the supported files directly inside ``root``, sorted by name.

    Only the top level is scanned, so files the organizer already moved into
    sub-folders are left alone. Hidden files (names starting with ``.``, which
    includes the undo log folder) and symbolic links are skipped.
    """
    folder = Path(root).expanduser()
    if not folder.is_dir():
        raise NotADirectoryError(f"Not a folder: {folder}")

    found: list[FileInfo] = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    continue
                if os.path.splitext(entry.name)[1].lower() not in extensions:
                    continue
                stat = entry.stat(follow_symlinks=False)
            except OSError:
                continue  # vanished or unreadable while scanning
            found.append(FileInfo(Path(entry.path), stat.st_size, stat.st_mtime))

    found.sort(key=lambda info: info.name.lower())
    return found
