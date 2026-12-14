"""Command-line interface. Run with ``--help`` to see every command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import TextIO

from . import __version__
from .ai import create_provider
from .config import PROVIDERS, ConfigError, Settings, load_settings
from .demo import DEMO_FOLDER_NAME, make_demo_folder
from .executor import NothingToUndo, apply_plan, undo_last_batch
from .history import latest_undoable, list_batches
from .models import Action, Plan
from .planner import build_plan, plan_to_dict, resolve_name_clashes

TK_HELP = """\
The desktop window needs Tkinter, which is missing from this Python installation.
  Windows / macOS (python.org installer): Tkinter is included; reinstall Python if it was deselected.
  Ubuntu / Debian:  sudo apt install python3-tk
  Fedora:           sudo dnf install python3-tkinter
  macOS + Homebrew: brew install python-tk
The command line still works: scan, apply, undo and history."""


def _prog_name() -> str:
    return "python -m downloads_organizer" if sys.argv[0].endswith("__main__.py") else "downloads-organizer"


def _configure_output() -> None:
    """Never crash on a file name the console cannot display."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


class _Progress:
    """A one-line progress display on stderr (only in an interactive terminal)."""

    def __init__(self) -> None:
        self.enabled = sys.stderr.isatty()
        self.used = False

    def __call__(self, done: int, total: int, message: str) -> None:
        if self.enabled:
            sys.stderr.write(f"\r  {done}/{total}  {message[:60]:<60}")
            sys.stderr.flush()
            self.used = True

    def close(self) -> None:
        if self.used:
            sys.stderr.write("\r" + " " * 72 + "\r")
            sys.stderr.flush()


def _confirm(prompt: str) -> bool:
    try:
        answer = input(prompt)
    except EOFError:
        return False
    return answer.strip().lower() in {"y", "yes"}


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def print_plan(plan: Plan, out: TextIO | None = None) -> None:
    """Print the preview as a numbered list: what changes, and why."""
    out = out or sys.stdout
    counts = plan.counts()
    print(f"Folder:   {plan.root}", file=out)
    print(f"Provider: {plan.provider_name}", file=out)
    print(
        f"Found {counts['files']} file(s): {counts['renames']} to rename, "
        f"{counts['duplicates']} duplicate(s), {counts['skipped']} skipped.",
        file=out,
    )
    for warning in plan.warnings:
        print(f"Warning: {warning}", file=out)
    if not plan.items:
        return
    print(file=out)
    width = min(max(max(len(item.source.name) for item in plan.items), 12), 36)
    for number, item in enumerate(plan.items, start=1):
        mark = "x" if item.is_change and item.selected else " "
        target = f"-> {item.folder}/{item.new_name}" if item.is_change else "(no change)"
        print(f"{number:>3}. [{mark}] {_fit(item.source.name, width):<{width}}  {target}", file=out)
        note = item.note or item.reason
        if item.name_was_adjusted:
            note = f"{note}; name already taken, so a number was added".lstrip("; ")
        if note:
            print(f"{'':>9}{note}", file=out)


def _settings(args: argparse.Namespace) -> Settings:
    settings = load_settings()
    if getattr(args, "provider", None):
        settings = settings.with_provider(args.provider)
    return settings


def _make_plan(args: argparse.Namespace) -> Plan:
    settings = _settings(args)
    provider = create_provider(settings)  # fails early, with a clear message, if a key is missing
    progress = _Progress()
    try:
        plan = build_plan(args.folder, settings, provider, progress=progress)
    finally:
        progress.close()
    if getattr(args, "skip_duplicates", False):
        for item in plan.items:
            if item.action is Action.DUPLICATE:
                item.selected = False
        resolve_name_clashes(plan)
    return plan


def cmd_scan(args: argparse.Namespace) -> int:
    plan = _make_plan(args)
    if args.json:
        print(json.dumps(plan_to_dict(plan), indent=2, ensure_ascii=False))
        return 0
    print_plan(plan)
    print("\nThis was a preview: nothing was changed. Use the 'apply' command to make these changes.")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    plan = _make_plan(args)
    print_plan(plan)
    count = len(plan.selected_changes)
    if count == 0:
        print("\nThere is nothing to change.")
        return 0
    if not args.yes and not _confirm(f"\nRename and move {count} file(s)? [y/N] "):
        print("Cancelled. Nothing was changed.")
        return 0
    progress = _Progress()
    try:
        result = apply_plan(plan, progress=progress)
    finally:
        progress.close()
    print(f"\nDone: {len(result.moved)} file(s) organized.")
    for path, reason in result.failed:
        print(f"  Not moved: {path.name} ({reason})")
    if result.moved:
        print(f'To undo this batch, run: {_prog_name()} undo "{plan.root}"')
    return 1 if result.failed else 0


def cmd_undo(args: argparse.Namespace) -> int:
    folder = Path(args.folder).expanduser().resolve()
    log = latest_undoable(folder)
    if log is None:
        print("There is nothing to undo in this folder.")
        return 1
    moved = log.count("moved") + log.count("pending")
    print(f"Most recent batch: {log.created} ({moved} file(s) moved).")
    if not args.yes and not _confirm("Put these files back where they were? [y/N] "):
        print("Cancelled. Nothing was changed.")
        return 0
    try:
        result = undo_last_batch(folder)
    except NothingToUndo as exc:
        print(exc)
        return 1
    print(f"Restored {len(result.restored)} file(s).")
    for rel_path, reason in result.skipped:
        print(f"  Skipped {rel_path}: {reason}")
    return 1 if result.skipped else 0


def cmd_history(args: argparse.Namespace) -> int:
    logs = list_batches(Path(args.folder).expanduser().resolve())
    if not logs:
        print("No batches have been applied in this folder yet.")
        return 0
    print(f"{'Applied':<27}{'Status':<12}{'Files':>6}  Batch id")
    for log in logs:
        files = sum(1 for move in log.moves if move.get("status") in {"moved", "pending", "restored", "skipped"})
        print(f"{log.created:<27}{log.status:<12}{files:>6}  {log.batch_id}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser()
    try:
        files = make_demo_folder(target)
    except (FileExistsError, NotADirectoryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    prog = _prog_name()
    print(f"Created {len(files)} demo files in {target.resolve()}\n")
    print("Try it:")
    print(f'  {prog} scan "{target}"     # preview only, changes nothing')
    print(f'  {prog} apply "{target}"    # organize (asks before changing anything)')
    print(f'  {prog} undo "{target}"     # put everything back')
    print(f'  {prog} gui "{target}"      # or use the desktop window')
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    try:
        from .gui import main as gui_main
    except ImportError:
        print(TK_HELP, file=sys.stderr)
        return 1
    return gui_main(getattr(args, "folder", None))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_prog_name(),
        description="Rename, sort and de-duplicate PDF and TXT files with AI suggestions, a preview and Undo.",
        epilog="With no command, the desktop window opens.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    def add_provider_option(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--provider",
            choices=PROVIDERS,
            help="naming provider (default: ORGANIZER_PROVIDER from .env, or offline)",
        )

    gui = commands.add_parser("gui", help="open the desktop window (default)")
    gui.add_argument("folder", nargs="?", help="folder to open")

    scan = commands.add_parser("scan", help="preview the proposed changes; changes nothing")
    scan.add_argument("folder")
    add_provider_option(scan)
    scan.add_argument("--json", action="store_true", help="print the plan as JSON")

    apply = commands.add_parser("apply", help="preview, confirm, then rename and move files")
    apply.add_argument("folder")
    add_provider_option(apply)
    apply.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    apply.add_argument("--skip-duplicates", action="store_true", help="leave duplicates where they are")

    undo = commands.add_parser("undo", help="undo the most recent batch in a folder")
    undo.add_argument("folder")
    undo.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")

    history = commands.add_parser("history", help="list the batches applied in a folder")
    history.add_argument("folder")

    demo = commands.add_parser("demo", help="create a messy demo folder to try the tool safely")
    demo.add_argument(
        "path", nargs="?", default=DEMO_FOLDER_NAME, help=f"new or empty folder (default: {DEMO_FOLDER_NAME})"
    )
    return parser


HANDLERS = {
    "gui": cmd_gui,
    "scan": cmd_scan,
    "apply": cmd_apply,
    "undo": cmd_undo,
    "history": cmd_history,
    "demo": cmd_demo,
}


def main(argv: list[str] | None = None) -> int:
    _configure_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        return cmd_gui(argparse.Namespace(folder=None))
    try:
        return HANDLERS[args.command](args)
    except BrokenPipeError:  # output piped into a command that stopped reading (e.g. `| head`)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 1
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
