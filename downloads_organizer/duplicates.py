"""Find exact duplicate files. Plain code, no AI: identical bytes mean identical files."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .models import FileInfo

_CHUNK_SIZE = 1024 * 1024

# Names browsers and operating systems give to copies: "file (1)", "file - Copy", "file copy 2"
_COPY_MARKER = re.compile(r"(\s*\(\d+\)|\s*-\s*copy(\s*\(\d+\))?|[\s_]+copy(\s*\d+)?)$", re.IGNORECASE)


def sha256_file(path: str | Path) -> str:
    """SHA-256 fingerprint of a file's contents, read in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def has_copy_marker(stem: str) -> bool:
    return bool(_COPY_MARKER.search(stem))


@dataclass
class DuplicateGroup:
    original: Path
    copies: list[Path]
    sha256: str


def _original_rank(info: FileInfo) -> tuple[bool, float, int, str]:
    """Sort key: the file most likely to be the original comes first."""
    return (has_copy_marker(info.path.stem), info.modified, len(info.name), info.name.lower())


def find_duplicates(files: list[FileInfo]) -> list[DuplicateGroup]:
    """Group files with identical contents.

    Files are first grouped by size, and only files sharing a size are hashed, so most
    files are never read. Empty files are ignored (they are all "identical").
    Within a group, the original is the file without a copy marker such as ``(1)``,
    then the oldest, then the shortest name.
    """
    by_size: dict[int, list[FileInfo]] = defaultdict(list)
    for info in files:
        if info.size > 0:
            by_size[info.size].append(info)

    groups: list[DuplicateGroup] = []
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_hash: dict[str, list[FileInfo]] = defaultdict(list)
        for info in same_size:
            try:
                by_hash[sha256_file(info.path)].append(info)
            except OSError:
                continue
        for digest, members in by_hash.items():
            if len(members) < 2:
                continue
            members.sort(key=_original_rank)
            groups.append(DuplicateGroup(members[0].path, [m.path for m in members[1:]], digest))

    groups.sort(key=lambda group: group.original.name.lower())
    return groups
