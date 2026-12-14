"""Extract readable text from PDF and TXT files.

Only the beginning of each file is read: that is enough to recognise what a document
is, keeps the tool fast, and limits how much text is ever sent to an AI service.
"""

from __future__ import annotations

import codecs
import logging
import re
from dataclasses import dataclass
from pathlib import Path

# A document needs at least this many letters to count as readable. Scanned PDFs
# (images of pages) usually have no text layer at all.
MIN_LETTERS = 15

logging.getLogger("pypdf").setLevel(logging.ERROR)  # malformed PDFs are common; stay quiet

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


class EncryptedPdfError(Exception):
    """The PDF needs a password, so its text cannot be read."""


@dataclass
class Extraction:
    text: str
    pages: int = 0
    error: str = ""  # human-readable reason when no usable text was found

    @property
    def ok(self) -> bool:
        return not self.error


def normalize_text(text: str) -> str:
    """Tidy whitespace and drop control characters while keeping line breaks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub(" ", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def has_readable_text(text: str, min_letters: int = MIN_LETTERS) -> bool:
    return sum(ch.isalpha() for ch in text) >= min_letters


def decode_bytes(raw: bytes) -> str:
    """Decode text of unknown encoding: BOMs first, then UTF-8, then Windows-1252."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8) :].decode("utf-8", errors="replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start >= len(raw) - 3:  # we cut the file in the middle of a character
            return raw[: exc.start].decode("utf-8", errors="replace")
        return raw.decode("cp1252", errors="replace")


def _read_txt(path: Path, max_bytes: int) -> str:
    with open(path, "rb") as handle:
        return decode_bytes(handle.read(max_bytes))


def _read_pdf(path: Path, max_pages: int) -> tuple[str, int]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("pypdf is not installed. Run: pip install -r requirements.txt") from exc

    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")  # many PDFs are "encrypted" with an empty password
        except Exception as exc:  # missing crypto library, unsupported algorithm, ...
            raise EncryptedPdfError from exc
        if not unlocked:
            raise EncryptedPdfError

    parts: list[str] = []
    for index, page in enumerate(reader.pages):
        if index >= max_pages:
            break
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # one broken page should not hide the others
            continue
    return "\n".join(parts), len(reader.pages)


def extract_text(path: str | Path, max_chars: int = 2000, max_pages: int = 3) -> Extraction:
    """Return up to ``max_chars`` characters of text from a PDF or TXT file.

    Never raises for a bad file: problems are reported in ``Extraction.error``.
    """
    file_path = Path(path)
    ext = file_path.suffix.lower()
    pages = 0
    try:
        if ext == ".txt":
            text = _read_txt(file_path, max_bytes=max_chars * 4 + 1024)
        elif ext == ".pdf":
            text, pages = _read_pdf(file_path, max_pages)
        else:
            return Extraction("", error="Unsupported file type")
    except EncryptedPdfError:
        return Extraction("", error="Password-protected PDF")
    except Exception as exc:
        return Extraction("", error=f"Could not read file ({type(exc).__name__})")

    text = normalize_text(text)[:max_chars]
    if not has_readable_text(text):
        return Extraction(text, pages, error="No readable text")
    return Extraction(text, pages)
