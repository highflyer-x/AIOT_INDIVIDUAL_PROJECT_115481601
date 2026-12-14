"""The desktop window (Tkinter): choose a folder, scan, review, apply, undo.

Scanning and moving run in a background thread so the window stays responsive; the
thread only talks to the window through a queue, because Tkinter is not thread-safe.
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from . import __version__
from .ai import PROVIDER_CHOICES, create_provider, describe_provider
from .config import ConfigError, Settings, load_settings
from .executor import ApplyResult, NothingToUndo, UndoResult, apply_plan, undo_last_batch
from .gui_model import (
    all_selected,
    apply_button_label,
    edit_folder,
    edit_name,
    editable_stem,
    plan_status,
    row_tags,
    row_values,
    selection_summary,
    set_all,
    toggle,
)
from .history import has_undoable_batch
from .models import Action, Plan, PlanItem
from .planner import PlanCancelled, build_plan

COLUMNS = ("selected", "current", "proposed", "folder", "note")
HEADINGS = {
    "selected": "✓",
    "current": "Current name",
    "proposed": "Proposed name (double-click to edit)",
    "folder": "Folder",
    "note": "Note",
}
WIDTHS = {"selected": 44, "current": 220, "proposed": 360, "folder": 130, "note": 280}
EDITABLE_COLUMNS = {"proposed", "folder"}

COLORS = {
    "ink": "#161B26",
    "slate": "#4F5869",
    "muted": "#8A93A3",
    "amber": "#F4B23E",
    "amber_light": "#FDF3DC",
    "violet": "#6E56F8",
    "teal": "#12867A",
    "coral": "#E05A4F",
}


def default_start_folder() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


class OrganizerApp(ttk.Frame):
    def __init__(self, master: tk.Tk, settings: Settings, folder: Path | None = None):
        super().__init__(master, padding=14)
        self.root_window = master
        self.settings = settings
        self.folder: Path | None = None
        self.plan: Plan | None = None
        self.row_items: dict[str, PlanItem] = {}
        self.events: queue.Queue[tuple[Any, ...]] = queue.Queue()
        self.job: str | None = None  # "scan", "apply" or "undo" while a background job runs
        self.cancel_event = threading.Event()
        self._editor: tuple[ttk.Entry, str, str] | None = None

        self._configure_styles()
        self._build()
        self.grid(row=0, column=0, sticky="nsew")
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        master.bind("<Control-o>", lambda _event: self.choose_folder())
        if sys.platform == "darwin":
            master.bind("<Command-o>", lambda _event: self.choose_folder())
        master.bind("<F5>", lambda _event: self.on_scan_clicked())

        if folder is not None:
            self.set_folder(Path(folder))
        self._update_controls()
        self.after(100, self._poll_events)

    # ------------------------------------------------------------------ layout
    def _configure_styles(self) -> None:
        style = ttk.Style(self.root_window)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=28)
        style.configure("Treeview.Heading", padding=(6, 4))
        # Work around old Tk versions that ignore Treeview tag colours.
        for option in ("foreground", "background"):
            current = style.map("Treeview", query_opt=option)
            style.map("Treeview", **{option: [spec for spec in current if spec[:2] != ("!disabled", "!selected")]})
        style.configure("Accent.TButton", background=COLORS["amber"], foreground=COLORS["ink"], padding=(14, 6))
        style.map("Accent.TButton", background=[("disabled", "#EFE6CF"), ("active", "#F7C467")])
        style.configure("Scan.TButton", background=COLORS["violet"], foreground="white", padding=(16, 6))
        style.map(
            "Scan.TButton",
            background=[("disabled", "#C3B9FB"), ("active", "#8572FA")],
            foreground=[("disabled", "#F4F2FF")],
        )
        style.configure("Muted.TLabel", foreground=COLORS["slate"])
        style.configure("Folder.TLabel", foreground=COLORS["ink"])

    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.columnconfigure(1, weight=1)
        self.choose_button = ttk.Button(toolbar, text="Choose folder…", command=self.choose_folder)
        self.choose_button.grid(row=0, column=0, padx=(0, 10))
        self.folder_var = tk.StringVar(value="No folder selected")
        ttk.Label(toolbar, textvariable=self.folder_var, style="Folder.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Label(toolbar, text="AI provider:", style="Muted.TLabel").grid(row=0, column=2, padx=(12, 4))
        self.provider_var = tk.StringVar(value=self.settings.provider)
        self.provider_box = ttk.Combobox(
            toolbar, textvariable=self.provider_var, values=PROVIDER_CHOICES, state="readonly", width=10
        )
        self.provider_box.grid(row=0, column=3)
        self.provider_box.bind("<<ComboboxSelected>>", self._on_provider_changed)
        self.scan_button = ttk.Button(toolbar, text="Scan", style="Scan.TButton", command=self.on_scan_clicked)
        self.scan_button.grid(row=0, column=4, padx=(10, 0))

        self.summary_var = tk.StringVar(
            value="Choose a folder, then click Scan. Nothing on your disk changes until you click Apply."
        )
        ttk.Label(self, textvariable=self.summary_var, style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(12, 6)
        )

        table = ttk.Frame(self)
        table.grid(row=2, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=COLUMNS, show="headings", selectmode="extended")
        for column in COLUMNS:
            if column == "selected":
                self.tree.heading(column, text=HEADINGS[column], command=self.toggle_all)
            else:
                self.tree.heading(column, text=HEADINGS[column], anchor="w")
            self.tree.column(
                column,
                width=WIDTHS[column],
                minwidth=40,
                anchor="center" if column == "selected" else "w",
                stretch=column in ("proposed", "note"),
            )
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.tree.tag_configure("skip", foreground=COLORS["muted"])
        self.tree.tag_configure("unselected", foreground=COLORS["muted"])
        self.tree.tag_configure("duplicate", foreground=COLORS["coral"])
        self.tree.tag_configure("edited", background=COLORS["amber_light"])
        self.tree.tag_configure("fallback", foreground=COLORS["slate"])
        self.tree.bind("<Button-1>", self._on_click, add="+")
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Return>", self._on_return)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<TouchpadScroll>"):
            try:
                self.tree.bind(sequence, self._on_scroll, add="+")
            except tk.TclError:  # <TouchpadScroll> (trackpads) only exists in Tk 9
                pass

        footer = ttk.Frame(self)
        footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        footer.columnconfigure(0, weight=1)
        self.selection_var = tk.StringVar(value="")
        ttk.Label(footer, textvariable=self.selection_var).grid(row=0, column=0, sticky="w")
        self.undo_button = ttk.Button(footer, text="Undo last batch", command=self.undo_last)
        self.undo_button.grid(row=0, column=1, padx=(0, 10))
        self.apply_button = ttk.Button(footer, text="Apply changes", style="Accent.TButton", command=self.apply_changes)
        self.apply_button.grid(row=0, column=2)

        statusbar = ttk.Frame(self)
        statusbar.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        statusbar.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value=f"AI provider: {describe_provider(self.settings)}")
        ttk.Label(statusbar, textvariable=self.status_var, style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(statusbar, mode="determinate", length=220, maximum=1)
        self.progress.grid(row=0, column=1, sticky="e")

    # ------------------------------------------------------------- state sync
    def _set_enabled(self, widget: ttk.Widget, enabled: bool) -> None:
        widget.state(["!disabled"] if enabled else ["disabled"])

    def _update_controls(self) -> None:
        busy = self.job is not None
        self._set_enabled(self.choose_button, not busy)
        self.provider_box.configure(state="disabled" if busy else "readonly")
        if self.job == "scan":
            self.scan_button.configure(text="Cancel")
            self._set_enabled(self.scan_button, True)
        else:
            self.scan_button.configure(text="Scan")
            self._set_enabled(self.scan_button, not busy)
        has_changes = self.plan is not None and bool(self.plan.selected_changes)
        self._set_enabled(self.apply_button, has_changes and not busy)
        self.apply_button.configure(text=apply_button_label(self.plan))
        self._set_enabled(self.undo_button, not busy and has_undoable_batch(self.folder))
        self.selection_var.set(selection_summary(self.plan))

    def _clear_table(self) -> None:
        self._finish_edit(commit=False)
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self.row_items.clear()

    def _show_plan(self, plan: Plan) -> None:
        self.plan = plan
        self._clear_table()
        for index, item in enumerate(plan.items):
            iid = str(index)
            self.tree.insert("", "end", iid=iid, values=row_values(item), tags=row_tags(item))
            self.row_items[iid] = item
        if plan.items:
            self.summary_var.set(plan_status(plan) + "   —   review the list, then click Apply.")
        else:
            self.summary_var.set("No PDF or TXT files were found directly inside this folder.")
        message = f"Suggestions from: {plan.provider_name}"
        if plan.warnings:
            message = plan.warnings[0]
        self.status_var.set(message)
        self._update_controls()

    def _refresh_rows(self) -> None:
        for iid, item in self.row_items.items():
            self.tree.item(iid, values=row_values(item), tags=row_tags(item))
        self._update_controls()

    # ---------------------------------------------------------------- folder
    def choose_folder(self) -> None:
        if self.job is not None:
            return
        start = self.folder or default_start_folder()
        chosen = filedialog.askdirectory(
            parent=self.root_window, initialdir=str(start), title="Choose the folder to organize", mustexist=True
        )
        if chosen:
            self.set_folder(Path(chosen))

    def set_folder(self, folder: Path) -> None:
        self.folder = folder.expanduser().resolve()
        self.folder_var.set(str(self.folder))
        self.plan = None
        self._clear_table()
        self.summary_var.set("Click Scan to see suggested names and folders. Nothing changes until you click Apply.")
        self._update_controls()

    def _on_provider_changed(self, _event: object = None) -> None:
        self.settings = self.settings.with_provider(self.provider_var.get())
        self.status_var.set(f"AI provider: {describe_provider(self.settings)}")

    # ------------------------------------------------------------------ scan
    def on_scan_clicked(self) -> None:
        if self.job == "scan":
            self.cancel_event.set()
            self.status_var.set("Cancelling…")
            return
        if self.job is not None:
            return
        if self.folder is None:
            self.choose_folder()
            if self.folder is None:
                return
        try:
            provider = create_provider(self.settings)
        except ConfigError as exc:
            messagebox.showerror("AI provider not ready", str(exc), parent=self.root_window)
            return
        folder, settings = self.folder, self.settings
        self.plan = None
        self._clear_table()
        self.summary_var.set("Scanning…")
        self.cancel_event = threading.Event()
        cancel = self.cancel_event
        self._run_in_background(
            "scan", lambda: build_plan(folder, settings, provider, progress=self._report_progress, cancel=cancel)
        )

    # ---------------------------------------------------------------- apply
    def apply_changes(self) -> None:
        if self.plan is None or self.job is not None:
            return
        self._finish_edit(commit=True)
        count = len(self.plan.selected_changes)
        if count == 0:
            return
        plural = "s" if count != 1 else ""
        if not messagebox.askyesno(
            "Apply changes",
            f"Rename and move {count} file{plural} in\n{self.plan.root}?\n\nYou can undo this batch afterwards.",
            parent=self.root_window,
        ):
            return
        plan = self.plan
        self._run_in_background("apply", lambda: apply_plan(plan, progress=self._report_progress))

    # ----------------------------------------------------------------- undo
    def undo_last(self) -> None:
        if self.folder is None or self.job is not None:
            return
        if not messagebox.askyesno(
            "Undo last batch",
            "Put the files from the most recent batch back where they were?",
            parent=self.root_window,
        ):
            return
        folder = self.folder
        self._run_in_background("undo", lambda: undo_last_batch(folder, progress=self._report_progress))

    # ------------------------------------------------------ background jobs
    def _run_in_background(self, job: str, work: Callable[[], Any]) -> None:
        self._finish_edit(commit=True)
        self.job = job
        self.progress.configure(value=0, maximum=1)
        self._update_controls()

        def runner() -> None:
            try:
                self.events.put(("finished", job, "ok", work()))
            except PlanCancelled:
                self.events.put(("finished", job, "cancelled", None))
            except Exception as exc:  # shown to the user in the window
                self.events.put(("finished", job, "error", exc))

        threading.Thread(target=runner, name=f"organizer-{job}", daemon=True).start()

    def _report_progress(self, done: int, total: int, message: str) -> None:
        self.events.put(("progress", done, total, message))  # called from the worker thread

    def _poll_events(self) -> None:
        try:
            while True:
                self._handle_event(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _handle_event(self, event: tuple[Any, ...]) -> None:
        if event[0] == "progress":
            _, done, total, message = event
            self.progress.configure(maximum=max(total, 1), value=done)
            self.status_var.set(message)
            return
        _, job, outcome, payload = event
        self.job = None
        if job == "scan":
            self._scan_finished(outcome, payload)
        elif job == "apply":
            self._apply_finished(outcome, payload)
        elif job == "undo":
            self._undo_finished(outcome, payload)
        self._update_controls()

    def _scan_finished(self, outcome: str, payload: Any) -> None:
        if outcome == "ok":
            self._show_plan(payload)
        elif outcome == "cancelled":
            self.summary_var.set("Scan cancelled. Click Scan to try again.")
            self.status_var.set("Scan cancelled")
        else:
            self.summary_var.set("The scan did not finish.")
            self.status_var.set(str(payload))
            messagebox.showerror("Scan failed", str(payload), parent=self.root_window)

    def _apply_finished(self, outcome: str, payload: Any) -> None:
        if outcome != "ok":
            messagebox.showerror("Apply failed", str(payload), parent=self.root_window)
            return
        result: ApplyResult = payload
        self.plan = None
        self._clear_table()
        moved = len(result.moved)
        message = f"{moved} file{'s' if moved != 1 else ''} organized."
        if result.failed:
            lines = "\n".join(f"• {path.name}: {reason}" for path, reason in result.failed[:10])
            message += f"\n\nThese files were not moved:\n{lines}"
        if moved:
            message += "\n\nChanged your mind? Click “Undo last batch”."
        self.summary_var.set(f"Done: {moved} file{'s' if moved != 1 else ''} organized. Scan again to continue.")
        self.status_var.set("Changes applied")
        (messagebox.showwarning if result.failed else messagebox.showinfo)(
            "Changes applied", message, parent=self.root_window
        )

    def _undo_finished(self, outcome: str, payload: Any) -> None:
        if outcome != "ok":
            title = "Nothing to undo" if isinstance(payload, NothingToUndo) else "Undo failed"
            messagebox.showerror(title, str(payload), parent=self.root_window)
            return
        result: UndoResult = payload
        self.plan = None
        self._clear_table()
        restored = len(result.restored)
        message = f"{restored} file{'s' if restored != 1 else ''} put back where they were."
        if result.skipped:
            lines = "\n".join(f"• {path}: {reason}" for path, reason in result.skipped[:10])
            message += f"\n\nThese files were left as they are:\n{lines}"
        self.summary_var.set(message.split("\n")[0])
        self.status_var.set("Batch undone")
        (messagebox.showwarning if result.skipped else messagebox.showinfo)(
            "Undo complete", message, parent=self.root_window
        )

    # --------------------------------------------------- ticking and editing
    def _column_at(self, x: int) -> str | None:
        column_id = self.tree.identify_column(x)  # "#1", "#2", ...
        try:
            return COLUMNS[int(column_id.lstrip("#")) - 1]
        except (ValueError, IndexError):
            return None

    def _on_click(self, event: tk.Event) -> str | None:
        if self.plan is None or self.job is not None:
            return None
        if self.tree.identify_region(event.x, event.y) != "cell" or self._column_at(event.x) != "selected":
            return None
        iid = self.tree.identify_row(event.y)
        if iid in self.row_items:
            self._finish_edit(commit=True)
            toggle(self.plan, [self.row_items[iid]])
            self._refresh_rows()
            return "break"
        return None

    def _on_space(self, _event: tk.Event) -> str | None:
        if self.plan is None or self.job is not None:
            return None
        items = [self.row_items[iid] for iid in self.tree.selection() if iid in self.row_items]
        if items:
            toggle(self.plan, items)
            self._refresh_rows()
        return "break"

    def toggle_all(self) -> None:
        if self.plan is None or self.job is not None:
            return
        self._finish_edit(commit=True)
        set_all(self.plan, not all_selected(self.plan))
        self._refresh_rows()

    def _on_double_click(self, event: tk.Event) -> str | None:
        if self.plan is None or self.job is not None:
            return None
        if self.tree.identify_region(event.x, event.y) != "cell":
            return None
        column = self._column_at(event.x)
        iid = self.tree.identify_row(event.y)
        if column in EDITABLE_COLUMNS and iid in self.row_items:
            self._start_edit(iid, column)
            return "break"
        return None

    def _on_scroll(self, _event: tk.Event) -> None:
        # Close an open editor so it doesn't float over the wrong row. Return None, not
        # "break": "break" would stop the Treeview's own binding, and the list would not scroll.
        if self._editor is not None:
            self._finish_edit(commit=True)

    def _on_return(self, _event: tk.Event) -> str | None:
        focused = self.tree.focus()
        if focused in self.row_items:
            self._start_edit(focused, "proposed")
            return "break"
        return None

    def _start_edit(self, iid: str, column: str) -> None:
        item = self.row_items[iid]
        if item.action is not Action.RENAME:
            self.status_var.set("Only files that are being renamed can be edited.")
            return
        self._finish_edit(commit=True)
        self.tree.see(iid)
        self.tree.update_idletasks()  # make sure the row is laid out before measuring it
        bbox = self.tree.bbox(iid, column)
        if not bbox:
            return
        x, y, width, height = bbox
        entry = ttk.Entry(self.tree)
        entry.insert(0, editable_stem(item) if column == "proposed" else item.folder)
        entry.select_range(0, "end")
        entry.icursor("end")
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus_set()
        entry.bind("<Return>", lambda _event: self._finish_edit(commit=True))
        entry.bind("<KP_Enter>", lambda _event: self._finish_edit(commit=True))
        entry.bind("<Escape>", lambda _event: self._finish_edit(commit=False))
        entry.bind("<FocusOut>", lambda _event: self._finish_edit(commit=True, refocus=False))
        self._editor = (entry, iid, column)
        self.status_var.set("Press Enter to keep the change, or Esc to cancel. The file extension is kept for you.")

    def _finish_edit(self, commit: bool, refocus: bool = True) -> str:
        if self._editor is None:
            return "break"
        entry, iid, column = self._editor
        self._editor = None  # set first: destroying the entry triggers <FocusOut> again
        text = entry.get()
        entry.destroy()
        item = self.row_items.get(iid)
        if commit and item is not None and self.plan is not None:
            if column == "proposed":
                error = edit_name(self.plan, item, text)
            else:
                error = edit_folder(self.plan, item, text, self.settings.folders)
            self.status_var.set(error or "Change saved. It will be used when you click Apply.")
            self._refresh_rows()
        if refocus:
            self.tree.focus_set()
        return "break"

    # ----------------------------------------------------------------- close
    def on_close(self) -> None:
        if self.job in ("apply", "undo"):
            messagebox.showwarning(
                "Please wait",
                "Files are being moved. The window can be closed when it finishes.",
                parent=self.root_window,
            )
            return
        self.cancel_event.set()
        self.root_window.destroy()


def _enable_high_dpi() -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        except Exception:
            pass


def main(folder: str | None = None) -> int:
    _enable_high_dpi()
    window = tk.Tk()
    window.title(f"AI Downloads Organizer {__version__}")
    window.geometry("1120x660")
    window.minsize(900, 480)
    app = OrganizerApp(window, load_settings(), Path(folder) if folder else None)
    window.protocol("WM_DELETE_WINDOW", app.on_close)
    window.mainloop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
