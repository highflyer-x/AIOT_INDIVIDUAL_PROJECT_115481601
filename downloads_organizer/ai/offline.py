"""Offline naming rules: no network and no API key.

Used when no AI provider is configured, in the tests, and as the fallback whenever an
AI service fails. It matches keywords to pick a folder, takes the document's first
meaningful line as the name, and appends a date if one is found. The names are less
polished than an AI model's, but every word comes from the document itself.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from ..models import Suggestion
from .base import Provider


@dataclass(frozen=True)
class Rule:
    folder: str
    type_word: str  # added to the name when the title does not already say what it is
    keywords: dict[str, int]  # keyword -> weight
    patterns: dict[str, re.Pattern[str]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        compiled = {k: re.compile(rf"(?<!\w){re.escape(k)}(?!\w)", re.IGNORECASE) for k in self.keywords}
        object.__setattr__(self, "patterns", compiled)


RULES: tuple[Rule, ...] = (
    Rule(
        "Assignments",
        "Assignment",
        {
            "assignment": 3,
            "homework": 3,
            "coursework": 3,
            "problem set": 3,
            "lab report": 3,
            "deadline": 2,
            "submission": 2,
            "rubric": 2,
            "submit": 1,
            "marking": 1,
        },
    ),
    Rule(
        "Receipts",
        "Receipt",
        {
            "receipt": 3,
            "order number": 3,
            "order confirmation": 3,
            "total paid": 3,
            "amount paid": 3,
            "payment received": 3,
            "paid": 1,
        },
    ),
    Rule(
        "Bills",
        "Invoice",
        {"invoice": 3, "amount due": 3, "balance due": 3, "bill": 2, "statement": 1, "due date": 1, "fee": 1},
    ),
    Rule(
        "Forms",
        "Form",
        {"application form": 3, "please complete": 2, "consent": 2, "form": 1, "applicant": 1, "signature": 1},
    ),
    Rule(
        "Careers",
        "",
        {
            "internship": 3,
            "resume": 3,
            "curriculum vitae": 3,
            "cover letter": 3,
            "job offer": 3,
            "offer letter": 3,
            "interview": 2,
            "career": 2,
        },
    ),
    Rule(
        "Notes",
        "Notes",
        {
            "lecture": 2,
            "notes": 2,
            "slides": 2,
            "syllabus": 2,
            "tutorial": 2,
            "chapter": 1,
            "week": 1,
            "meeting": 1,
            "agenda": 1,
        },
    ),
    Rule(
        "Reading",
        "Paper",
        {"doi": 3, "abstract": 2, "journal": 2, "et al": 2, "proceedings": 2, "references": 1},
    ),
)

STOPWORDS = {
    "a",
    "an",
    "and",
    "the",
    "of",
    "for",
    "to",
    "in",
    "on",
    "with",
    "by",
    "at",
    "from",
    "your",
    "our",
    "my",
    "this",
    "that",
    "is",
    "are",
    "be",
    "please",
}
MAX_TITLE_WORDS = 6

_WORD = re.compile(r"[^\W_]+(?:['-][^\W_]+)*")
_MONTH_NAMES = (
    "Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    "|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_NAMES})\b\.?(?:,?\s+(\d{{4}}))?", re.I)
_MONTH_DAY = re.compile(rf"\b({_MONTH_NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DUE_HINT = re.compile(r"\b(?:due|deadline|submit|submission)\b", re.I)
MONTH_ABBREVIATIONS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _month_number(name: str) -> int:
    return MONTH_ABBREVIATIONS.index(name[:3].capitalize()) + 1


def _valid(day: int, month: int, year: int | None) -> bool:
    try:
        date(year or 2024, month, day)  # 2024 is a leap year, so 29 Feb is allowed
    except ValueError:
        return False
    return True


def find_date(text: str) -> tuple[int, int, int | None] | None:
    """Find the most relevant date as ``(day, month, year)``.

    A date shortly after "due" or "deadline" wins; otherwise the first date in the text.
    Ambiguous numeric dates such as 02/10/2026 are ignored on purpose.
    """
    found: list[tuple[int, int, int, int | None]] = []  # (position, day, month, year)
    for match in _DAY_MONTH.finditer(text):
        year = int(match.group(3)) if match.group(3) else None
        found.append((match.start(), int(match.group(1)), _month_number(match.group(2)), year))
    for match in _MONTH_DAY.finditer(text):
        year = int(match.group(3)) if match.group(3) else None
        found.append((match.start(), int(match.group(2)), _month_number(match.group(1)), year))
    for match in _ISO_DATE.finditer(text):
        found.append((match.start(), int(match.group(3)), int(match.group(2)), int(match.group(1))))

    dates = sorted(item for item in found if _valid(item[1], item[2], item[3]))
    if not dates:
        return None
    for hint in _DUE_HINT.finditer(text):
        for position, day, month, year in dates:
            if 0 <= position - hint.end() <= 40:
                return day, month, year
    _, day, month, year = dates[0]
    return day, month, year


def format_date(day: int, month: int) -> str:
    return f"{day:02d}_{MONTH_ABBREVIATIONS[month - 1]}"


def classify(text: str, file_name: str, folders: Sequence[str]) -> tuple[str, list[str], Rule | None]:
    """Pick the folder whose keywords score highest. Returns (folder, matched keywords, rule)."""
    haystack = f"{file_name}\n{text}"
    best: Rule | None = None
    best_score = 0
    best_hits: list[str] = []
    for rule in RULES:
        if rule.folder not in folders:
            continue
        hits = [keyword for keyword, pattern in rule.patterns.items() if pattern.search(haystack)]
        score = sum(rule.keywords[keyword] for keyword in hits)
        if score > best_score:
            best, best_score, best_hits = rule, score, hits
    if best is None:
        fallback = "Other" if "Other" in folders or not folders else folders[-1]
        return fallback, [], None
    best_hits.sort(key=lambda keyword: -best.keywords[keyword])
    return best.folder, best_hits, best


def title_words(text: str, limit: int = MAX_TITLE_WORDS) -> list[str]:
    """Words from the first line that looks like a title (at least two words)."""
    for line in text.splitlines():
        words = _WORD.findall(line)
        if len(words) < 2 or sum(ch.isalpha() for ch in line) < 6:
            continue
        picked: list[str] = []
        for word in words:
            if word.lower() in STOPWORDS:
                continue
            picked.append(word.capitalize() if word.islower() else word)
            if len(picked) == limit:
                break
        if picked:
            return picked
    return []


def build_name(words: list[str], rule: Rule | None, date_text: str) -> str:
    parts = list(words)
    present = {part.lower() for part in parts}
    if rule is not None and rule.type_word:
        single_keywords = {keyword for keyword in rule.keywords if " " not in keyword}
        if not present & (single_keywords | {rule.type_word.lower()}):
            parts.append(rule.type_word)
    if date_text:
        parts.append(date_text)
    return "_".join(parts)


class OfflineProvider(Provider):
    name = "Offline rules"
    is_ai = False

    def suggest(self, file_name: str, text: str, file_type: str, folders: Sequence[str]) -> Suggestion:
        folder, hits, rule = classify(text, file_name, folders)
        found = find_date(text)
        date_text = format_date(found[0], found[1]) if found else ""
        words = title_words(text)
        name = build_name(words, rule, date_text) if words else ""

        if hits:
            reason = "Matched: " + ", ".join(hits[:3])
        else:
            reason = "No category keywords found"
        if found:
            reason += f"; date {found[0]} {MONTH_ABBREVIATIONS[found[1] - 1]}"
        return Suggestion(name=name, folder=folder, reason=reason, source="offline")
