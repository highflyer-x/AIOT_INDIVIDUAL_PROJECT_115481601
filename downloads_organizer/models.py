"""Data classes shared by every part of the organizer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path


class Action(str, Enum):
    """What the organizer proposes to do with one file."""

    RENAME = "rename"  # give the file a meaningful name and move it into a folder
    DUPLICATE = "duplicate"  # exact copy of another file: move it to the duplicates folder
    SKIP = "skip"  # leave the file exactly where it is


@dataclass(frozen=True)
class FileInfo:
    """A supported file found in the folder being organized."""

    path: Path
    size: int
    modified: float

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def ext(self) -> str:
        """Lower-case extension including the dot, e.g. ``.pdf``."""
        return self.path.suffix.lower()


@dataclass
class Suggestion:
    """A name and folder proposed by an AI model or by the offline rules.

    ``name`` is a file name *without* extension, exactly as the provider returned it;
    the planner cleans it before it is used.
    """

    name: str
    folder: str
    reason: str = ""
    source: str = "ai"  # "ai", "offline" or "fallback" (offline rules used after an AI error)


@dataclass
class PlanItem:
    """One row of the preview: a file and what will happen to it."""

    source: Path
    action: Action
    base_name: str = ""  # the desired file name (from the suggestion or the user's edit)
    new_name: str = ""  # the final file name after avoiding clashes (may add _2, _3, ...)
    folder: str = ""  # destination sub-folder, relative to the organized folder
    reason: str = ""  # short evidence for the suggestion, shown in the preview
    note: str = ""  # warnings or status, shown instead of the reason when present
    selected: bool = True  # ticked in the preview; only selected changes are applied
    edited: bool = False  # the user changed the name or folder by hand
    suggestion_source: str = ""
    duplicate_of: Path | None = None

    @property
    def is_change(self) -> bool:
        return self.action is not Action.SKIP

    @property
    def name_was_adjusted(self) -> bool:
        """True when a suffix such as ``_2`` was added to avoid overwriting a file."""
        return self.is_change and self.new_name != self.base_name

    def destination(self, root: Path) -> Path:
        return root / self.folder / self.new_name if self.folder else root / self.new_name


@dataclass
class Plan:
    """The full preview for one folder."""

    root: Path
    items: list[PlanItem]
    provider_name: str = ""
    warnings: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def changes(self) -> list[PlanItem]:
        return [item for item in self.items if item.is_change]

    @property
    def selected_changes(self) -> list[PlanItem]:
        return [item for item in self.items if item.is_change and item.selected]

    def counts(self) -> dict[str, int]:
        return {
            "files": len(self.items),
            "renames": sum(item.action is Action.RENAME for item in self.items),
            "duplicates": sum(item.action is Action.DUPLICATE for item in self.items),
            "skipped": sum(item.action is Action.SKIP for item in self.items),
            "selected": len(self.selected_changes),
        }
