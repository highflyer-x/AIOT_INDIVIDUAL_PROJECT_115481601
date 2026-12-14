"""Build the preview: scan -> extract text -> suggest -> check -> plan.

Nothing on disk is changed here. The plan is shown to the user, who can edit or skip
items before ``executor.apply_plan`` performs the approved moves.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .ai import OfflineProvider, Provider, ProviderError, SuggestionError, create_provider
from .config import Settings
from .duplicates import find_duplicates
from .extractor import extract_text
from .fileops import existing_names
from .models import Action, FileInfo, Plan, PlanItem, Suggestion
from .naming import canonical_folder, sanitize_stem, unique_name
from .scanner import file_type_label, scan_folder

ProgressCallback = Callable[[int, int, str], None]

# Errors that will not fix themselves for the next file (bad key, unknown model, server down).
_FATAL_STATUSES = {401, 403, 404}


class PlanCancelled(Exception):
    """The user cancelled the scan."""


class _CircuitBreaker:
    """Stops calling the AI after an error that would repeat for every file."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.tripped = False
        self.message = ""
        self.errors = 0

    def record(self, exc: Exception) -> None:
        with self._lock:
            self.errors += 1
            if not self.message:
                self.message = str(exc)
            status = getattr(exc, "status", None)
            if isinstance(exc, ProviderError) and (status is None or status in _FATAL_STATUSES):
                self.tripped = True

    def warnings(self) -> list[str]:
        if not self.errors:
            return []
        return [f"AI provider problem: {self.message}. Offline rules were used for the affected files."]


def _report(progress: ProgressCallback | None, done: int, total: int, message: str) -> None:
    if progress is not None:
        progress(done, total, message)


def _suggest(
    provider: Provider,
    offline: OfflineProvider,
    breaker: _CircuitBreaker,
    info: FileInfo,
    text: str,
    settings: Settings,
) -> Suggestion:
    file_type = file_type_label(info.ext)
    if not provider.is_ai:
        return provider.suggest(info.name, text, file_type, settings.folders)
    if not breaker.tripped:
        try:
            return provider.suggest(info.name, text, file_type, settings.folders)
        except (ProviderError, SuggestionError) as exc:
            breaker.record(exc)
    fallback = offline.suggest(info.name, text, file_type, settings.folders)
    fallback.source = "fallback"
    return fallback


def _rename_item(info: FileInfo, suggestion: Suggestion, settings: Settings) -> PlanItem:
    stem = sanitize_stem(suggestion.name)
    folder = canonical_folder(suggestion.folder, settings.folders)
    note = "AI unavailable: offline rules used" if suggestion.source == "fallback" else ""
    if stem:
        base_name = stem + info.ext
    else:
        base_name = info.name
        note = note or "Name kept: not enough information in the text"
    return PlanItem(
        source=info.path,
        action=Action.RENAME,
        base_name=base_name,
        new_name=base_name,
        folder=folder,
        reason=suggestion.reason,
        note=note,
        suggestion_source=suggestion.source,
    )


def _duplicate_item(info: FileInfo, original: Path, settings: Settings) -> PlanItem:
    if settings.move_duplicates:
        return PlanItem(
            source=info.path,
            action=Action.DUPLICATE,
            base_name=info.name,
            new_name=info.name,
            folder=settings.duplicates_folder,
            reason="Same SHA-256 fingerprint as the original",
            note=f"Copy of {original.name}",
            duplicate_of=original,
        )
    return PlanItem(
        source=info.path,
        action=Action.SKIP,
        base_name=info.name,
        new_name=info.name,
        note=f"Copy of {original.name} (left in place)",
        selected=False,
        duplicate_of=original,
    )


def _skip_item(info: FileInfo, note: str) -> PlanItem:
    return PlanItem(
        source=info.path, action=Action.SKIP, base_name=info.name, new_name=info.name, note=note, selected=False
    )


def resolve_name_clashes(plan: Plan) -> None:
    """Give every selected change a final name that clashes with nothing.

    Checks both the files already in each destination folder and the other files in this
    plan; ``_2``, ``_3``... are added where needed. Unselected items reserve no names.
    """
    taken: dict[Path, set[str]] = {}
    for item in plan.items:
        item.new_name = item.base_name
        if not (item.is_change and item.selected):
            continue
        dest_dir = plan.root / item.folder if item.folder else plan.root
        names = taken.get(dest_dir)
        if names is None:
            names = taken[dest_dir] = existing_names(dest_dir)
        item.new_name = unique_name(item.base_name, names)
        names.add(item.new_name.lower())


def build_plan(
    root: str | Path,
    settings: Settings,
    provider: Provider | None = None,
    *,
    progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> Plan:
    """Scan ``root`` and return the proposed changes. Does not modify any file."""
    folder = Path(root).expanduser().resolve()
    provider = provider or create_provider(settings)
    files = scan_folder(folder)
    total = len(files)
    _report(progress, 0, total, f"Found {total} supported file{'s' if total != 1 else ''}")

    copies: dict[Path, Path] = {}
    if total > 1:
        _report(progress, 0, total, "Looking for exact duplicates...")
        for group in find_duplicates(files):
            for copy in group.copies:
                copies[copy] = group.original

    offline = OfflineProvider()
    breaker = _CircuitBreaker()

    def work(info: FileInfo) -> PlanItem:
        if cancel is not None and cancel.is_set():
            raise PlanCancelled
        try:
            if info.path in copies:
                return _duplicate_item(info, copies[info.path], settings)
            extraction = extract_text(info.path, settings.max_chars, settings.max_pages)
            if not extraction.ok:
                return _skip_item(info, extraction.error)
            return _rename_item(info, _suggest(provider, offline, breaker, info, extraction.text, settings), settings)
        except PlanCancelled:
            raise
        except Exception as exc:  # never let one strange file stop the whole scan
            return _skip_item(info, f"Error: {exc}")

    items: list[Any] = [None] * total
    if total:
        workers = max(1, min(settings.workers, total))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(work, info): index for index, info in enumerate(files)}
            try:
                for done, future in enumerate(as_completed(futures), start=1):
                    index = futures[future]
                    items[index] = future.result()
                    _report(progress, done, total, f"Read {files[index].name}")
                    if cancel is not None and cancel.is_set():
                        raise PlanCancelled
            except BaseException:
                for future in futures:
                    future.cancel()
                raise

    plan = Plan(root=folder, items=items, provider_name=provider.name, warnings=breaker.warnings())
    resolve_name_clashes(plan)
    return plan


def plan_to_dict(plan: Plan) -> dict[str, Any]:
    """A JSON-friendly view of a plan (used by ``scan --json``)."""
    return {
        "folder": str(plan.root),
        "provider": plan.provider_name,
        "summary": plan.counts(),
        "warnings": list(plan.warnings),
        "items": [
            {
                "file": item.source.name,
                "action": item.action.value,
                "selected": item.selected,
                "folder": item.folder,
                "new_name": item.new_name,
                "destination": (Path(item.folder) / item.new_name).as_posix() if item.is_change else None,
                "reason": item.reason,
                "note": item.note,
            }
            for item in plan.items
        ],
    }
