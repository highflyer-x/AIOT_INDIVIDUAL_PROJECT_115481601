"""File operations that never overwrite anything."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def existing_names(folder: Path) -> set[str]:
    """Lower-case names of everything already inside ``folder`` (empty if it does not exist)."""
    try:
        return {entry.lower() for entry in os.listdir(folder)}
    except (FileNotFoundError, NotADirectoryError):
        return set()


def safe_move(src: Path, dst: Path) -> None:
    """Move ``src`` to ``dst``; raise ``FileExistsError`` instead of replacing a file.

    * Windows: ``os.rename`` already refuses to replace an existing file.
    * macOS/Linux: ``os.rename`` would silently replace, so the file is hard-linked to
      the new name (which fails if the name exists) and the old name is then removed.
      On drives without hard links (for example FAT/exFAT) it falls back to a checked
      rename.
    """
    src, dst = Path(src), Path(dst)
    if dst.exists() or dst.is_symlink():
        raise FileExistsError(f'"{dst.name}" already exists in {dst.parent}')
    if not src.is_file():
        raise FileNotFoundError(f'"{src.name}" no longer exists')

    if os.name == "nt":
        os.rename(src, dst)
        return

    try:
        os.link(src, dst)
    except FileExistsError:
        raise
    except OSError:  # hard links not supported here
        if dst.exists():
            raise FileExistsError(f'"{dst.name}" already exists in {dst.parent}') from None
        shutil.move(str(src), str(dst))
        return

    try:
        os.unlink(src)
    except OSError:
        os.unlink(dst)  # put things back the way they were before reporting the error
        raise
