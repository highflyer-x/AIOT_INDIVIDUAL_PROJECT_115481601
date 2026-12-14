"""Turn suggested names into safe, portable file and folder names.

AI output is treated as untrusted text: everything that reaches the disk passes
through these functions first.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Iterable, Sequence

MAX_STEM_LENGTH = 80
MAX_FOLDER_LENGTH = 40

# Extensions a model might append to a name even though it was asked not to.
_KNOWN_EXTENSIONS = {".pdf", ".txt", ".doc", ".docx", ".md", ".rtf", ".odt"}
# Names Windows refuses to use for files or folders, with or without an extension.
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
_NOT_ALLOWED = re.compile(r"[^\w-]+")  # anything except letters, digits, "_" and "-"
_REPEATED_UNDERSCORES = re.compile(r"_{2,}")
_REPEATED_HYPHENS = re.compile(r"-{2,}")


def _shorten(text: str, max_length: int) -> str:
    if len(text) <= max_length:
        return text
    cut = text.rfind("_", 0, max_length + 1)
    if cut < max_length // 2:  # no sensible word boundary: hard cut
        cut = max_length
    return text[:cut]


def _clean(raw: object, max_length: int) -> str:
    text = unicodedata.normalize("NFKC", str(raw or "")).strip()
    text = _NOT_ALLOWED.sub("_", text)
    text = _REPEATED_UNDERSCORES.sub("_", text)
    text = _REPEATED_HYPHENS.sub("-", text)
    text = _shorten(text.strip("_-"), max_length).strip("_-")
    if text.upper() in _WINDOWS_RESERVED:
        text += "_file"
    return text


def sanitize_stem(raw: object, max_length: int = MAX_STEM_LENGTH) -> str:
    """Make a file name (without extension) safe on Windows, macOS and Linux.

    Spaces and punctuation become underscores, characters such as ``/ \\ : * ? " < > |``
    are removed, length is limited, and a stray extension like ``.pdf`` is dropped.
    Returns an empty string when nothing usable is left.
    """
    text = str(raw or "").strip()
    root, ext = os.path.splitext(text)
    if ext.lower() in _KNOWN_EXTENSIONS:
        text = root
    return _clean(text, max_length)


def sanitize_folder(raw: object, max_length: int = MAX_FOLDER_LENGTH) -> str:
    """Make a single-level folder name safe (no path separators, no ``..``)."""
    return _clean(raw, max_length)


def canonical_folder(raw: object, folders: Sequence[str], default: str = "Other") -> str:
    """Map a suggested folder onto the configured list where possible.

    ``"assignments"``, ``"Assignment"`` and ``"ASSIGNMENTS"`` all become ``"Assignments"``.
    A genuinely new folder name is kept (cleaned and capitalised).
    """
    clean = sanitize_folder(raw)
    if not clean:
        return default
    key = clean.replace("_", "").replace("-", "").lower()
    for folder in folders:
        if folder.replace("_", "").replace("-", "").lower() == key:
            return folder
    for folder in folders:  # singular/plural: "Receipt" -> "Receipts"
        if folder.replace("_", "").replace("-", "").lower().rstrip("s") == key.rstrip("s"):
            return folder
    if clean.islower():
        clean = "_".join(part.capitalize() for part in clean.split("_"))
    return clean


def unique_name(name: str, taken: Iterable[str]) -> str:
    """Return ``name``, or ``name_2``, ``name_3``... if it is already taken.

    Comparison ignores case because Windows and macOS do, so the result is safe to
    use on any of them.
    """
    used = {item.lower() for item in taken}
    if name.lower() not in used:
        return name
    stem, ext = os.path.splitext(name)
    counter = 2
    while f"{stem}_{counter}{ext}".lower() in used:
        counter += 1
    return f"{stem}_{counter}{ext}"
