"""Window logic that does not need Tkinter, so it can be unit-tested anywhere."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from .models import Action, Plan, PlanItem
from .naming import canonical_folder, sanitize_stem
from .planner import resolve_name_clashes

CHECKED = "☑"  # ballot box with check
UNCHECKED = "☐"  # empty ballot box
NOT_APPLICABLE = "–"  # en dash


def row_values(item: PlanItem) -> tuple[str, str, str, str, str]:
    """The five cells of a preview row: tick, current name, proposed name, folder, note."""
    if item.action is Action.SKIP:
        tick, proposed, folder = NOT_APPLICABLE, "no change", "—"
    else:
        tick = CHECKED if item.selected else UNCHECKED
        proposed = f"{item.new_name}  (name kept)" if item.action is Action.DUPLICATE else item.new_name
        folder = item.folder
    note = item.note
    if item.edited and not note:
        note = "Edited by you"
    if item.name_was_adjusted:
        note = "Name already taken: number added"
    return tick, item.source.name, proposed, folder, note or item.reason


def row_tags(item: PlanItem) -> tuple[str, ...]:
    tags: list[str] = []
    if item.action is Action.SKIP:
        tags.append("skip")
    if item.action is Action.DUPLICATE:
        tags.append("duplicate")
    if item.edited:
        tags.append("edited")
    if item.suggestion_source == "fallback":
        tags.append("fallback")
    if item.is_change and not item.selected:
        tags.append("unselected")
    return tuple(tags)


def plan_status(plan: Plan) -> str:
    counts = plan.counts()
    parts = [f"{counts['files']} file{'s' if counts['files'] != 1 else ''}"]
    parts.append(f"{counts['renames']} suggestion{'s' if counts['renames'] != 1 else ''}")
    if counts["duplicates"]:
        parts.append(f"{counts['duplicates']} duplicate{'s' if counts['duplicates'] != 1 else ''}")
    if counts["skipped"]:
        parts.append(f"{counts['skipped']} skipped")
    return "  ·  ".join(parts)


def selection_summary(plan: Plan | None) -> str:
    if plan is None:
        return ""
    return f"{len(plan.selected_changes)} of {len(plan.changes)} changes selected"


def apply_button_label(plan: Plan | None) -> str:
    count = len(plan.selected_changes) if plan else 0
    if count == 0:
        return "Apply changes"
    return f"Apply {count} change{'s' if count != 1 else ''}"


def toggle(plan: Plan, items: Iterable[PlanItem]) -> None:
    for item in items:
        if item.is_change:
            item.selected = not item.selected
    resolve_name_clashes(plan)


def set_all(plan: Plan, selected: bool) -> None:
    for item in plan.changes:
        item.selected = selected
    resolve_name_clashes(plan)


def all_selected(plan: Plan) -> bool:
    return bool(plan.changes) and all(item.selected for item in plan.changes)


def editable_stem(item: PlanItem) -> str:
    """The proposed name without its extension, which is what the user edits."""
    name = item.base_name
    suffix = item.source.suffix
    if suffix and name.lower().endswith(suffix.lower()):
        return name[: -len(suffix)]
    return name


def edit_name(plan: Plan, item: PlanItem, text: str) -> str | None:
    """Apply a name typed by the user. Returns an error message, or None if accepted."""
    if item.action is not Action.RENAME:
        return "Only renamed files can be given a different name."
    stem = sanitize_stem(text)
    if not stem:
        return "That name is empty once characters that aren't allowed are removed."
    new_base = stem + item.source.suffix.lower()
    if new_base != item.base_name:
        item.base_name = new_base
        item.edited = True
    resolve_name_clashes(plan)
    return None


def edit_folder(plan: Plan, item: PlanItem, text: str, folders: Sequence[str]) -> str | None:
    """Apply a folder typed by the user. Returns an error message, or None if accepted."""
    if item.action is not Action.RENAME:
        return "Only renamed files can be moved to a different folder."
    folder = canonical_folder(text, folders, default="")
    if not folder:
        return "Please enter a folder name."
    if folder != item.folder:
        item.folder = folder
        item.edited = True
    resolve_name_clashes(plan)
    return None
