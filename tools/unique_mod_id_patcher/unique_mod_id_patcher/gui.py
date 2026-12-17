from datetime import datetime
from pathlib import Path
from difflib import unified_diff
from tkinter import simpledialog
from .version_planner import preview_implicit_version
from collections.abc import Callable
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .gui_model import (
    ALL_RESULTS,
    AMBIGUOUS_UNIQUE,
    IDENTITY_ISSUES,
    NO_CLASSIFIED_MODS,
    UNMATCHED_UNIQUE,
    VERSION_REVIEW,
    TARGET_IN_USE,
    ResultRow,
    build_result_rows,
    build_version_rows,
    collect_selected_replacements,
)
from .patcher import (
    apply_mod_match_to_line,
    write_mod_matches_to_file,
    write_version_batch,
)
from .models import BaseMigrationReview, ImplicitResolution
from .report import (
    format_analysis_summary,
    format_migration_reviews,
    format_patch_details,
    format_patch_report,
)
from .workflow import analyze_files, analyze_patch_files


FILTER_VALUES = (
    ALL_RESULTS,
    "Replacement",
    VERSION_REVIEW,
    TARGET_IN_USE,
    "Unresolved",
    "Ambiguous",
    "Already current",
    IDENTITY_ISSUES,
    NO_CLASSIFIED_MODS,
)


def _repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _existing_path(path: Path) -> str:
    return str(path) if path.is_file() else ""


class UniqueModIdPatcherApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("PoB Unique Mod-ID Patcher")
        self.root.geometry("1220x780")
        self.root.minsize(920, 620)

        repository_root = _repository_root()
        self.previous_dataset_path = tk.StringVar()
        self.dataset_path = tk.StringVar(
            value=_existing_path(repository_root / "uniques.json")
        )
        self.mod_text_path = tk.StringVar(
            value=_existing_path(
                repository_root / "src" / "Data" / "ModItemExclusive.lua"
            )
        )
        self.unique_lua_path = tk.StringVar(
            value=_existing_path(
                repository_root
                / "src"
                / "Export"
                / "Uniques"
                / "boots.lua"
            )
        )
        self.search_text = tk.StringVar()
        self.status_filter = tk.StringVar(value=ALL_RESULTS)
        self.summary_text = tk.StringVar(
            value="Choose the input files, then select Analyze."
        )
        self.selection_text = tk.StringVar(value="0 safe replacements selected")
        self.status_text = tk.StringVar(value="Ready")

        self.analyses = ()
        self.result_rows: tuple[ResultRow, ...] = ()
        self.rows_by_key: dict[str, ResultRow] = {}
        self.selected_keys: set[str] = set()
        self.analyzed_paths: tuple[Path, Path, Path] | None = None

        self._build_layout()
        self.search_text.trace_add(
            "write",
            lambda *_: self._refresh_result_tree(),
        )
        for path_variable in (
            self.dataset_path,
            self.mod_text_path,
            self.unique_lua_path,
        ):
            path_variable.trace_add(
                "write",
                self._mark_analysis_stale,
            )

    def _build_layout(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self.root, padding=12)
        main_frame.grid(row=0, column=0, sticky="nsew")
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)

        input_frame = ttk.LabelFrame(
            main_frame,
            text="Inputs",
            padding=10,
        )
        input_frame.grid(row=0, column=0, sticky="ew")
        input_frame.columnconfigure(1, weight=1)

        self._add_path_row(
            input_frame,
            row=0,
            label="Current JSON",
            variable=self.dataset_path,
            browse_command=lambda: self._browse_for_file(
                self.dataset_path,
                "Choose uniques.json",
                (("JSON files", "*.json"), ("All files", "*.*")),
            ),
        )
        self._add_path_row(
            input_frame,
            row=1,
            label="Mod text resolver",
            variable=self.mod_text_path,
            browse_command=lambda: self._browse_for_file(
                self.mod_text_path,
                "Choose ModItemExclusive.lua",
                (("Lua files", "*.lua"), ("All files", "*.*")),
            ),
        )
        self._add_path_row(
            input_frame,
            row=2,
            label="Unique export",
            variable=self.unique_lua_path,
            browse_command=lambda: self._browse_for_file(
                self.unique_lua_path,
                "Choose one unique export file",
                (("Lua files", "*.lua"), ("All files", "*.*")),
            ),
        )

        self._add_path_row(
            input_frame,
            row=3,
            label="Previous JSON",
            variable=self.previous_dataset_path,
            browse_command=lambda: self._browse_for_file(
                self.previous_dataset_path,
                "Choose previous uniques.json",
                (("JSON files", "*.json"), ("All files", "*.*")),
            ),
        )

        action_frame = ttk.Frame(main_frame, padding=(0, 10, 0, 10))
        action_frame.grid(row=1, column=0, sticky="ew")
        action_frame.columnconfigure(3, weight=1)

        ttk.Button(
            action_frame,
            text="Analyze",
            command=self._analyze,
        ).grid(row=0, column=0, padx=(0, 8))

        self.apply_button = ttk.Button(
            action_frame,
            text="Apply selected batch",
            command=self._apply_selected_batch,
            state="disabled",
        )
        self.apply_button.grid(row=0, column=1)
        ttk.Button(
            action_frame,
            text="Compare patches",
            command=self._compare_patches,
        ).grid(row=0, column=2, padx=(8, 0))

        ttk.Label(
            action_frame,
            textvariable=self.status_text,
            anchor="e",
        ).grid(row=0, column=3, sticky="ew")

        workspace = ttk.Panedwindow(
            main_frame,
            orient=tk.HORIZONTAL,
        )
        workspace.grid(row=2, column=0, sticky="nsew")

        sidebar = ttk.Frame(workspace, padding=(0, 0, 10, 0))
        sidebar.columnconfigure(0, weight=1)
        workspace.add(sidebar, weight=0)

        summary_frame = ttk.LabelFrame(
            sidebar,
            text="Analysis summary",
            padding=10,
        )
        summary_frame.grid(row=0, column=0, sticky="ew")
        summary_frame.columnconfigure(0, weight=1)
        ttk.Label(
            summary_frame,
            textvariable=self.summary_text,
            justify=tk.LEFT,
        ).grid(row=0, column=0, sticky="w")

        filter_frame = ttk.LabelFrame(
            sidebar,
            text="Find and filter",
            padding=10,
        )
        filter_frame.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        filter_frame.columnconfigure(0, weight=1)

        ttk.Label(filter_frame, text="Search").grid(
            row=0,
            column=0,
            sticky="w",
        )
        ttk.Entry(
            filter_frame,
            textvariable=self.search_text,
        ).grid(row=1, column=0, sticky="ew", pady=(2, 8))

        ttk.Label(filter_frame, text="Status").grid(
            row=2,
            column=0,
            sticky="w",
        )
        filter_box = ttk.Combobox(
            filter_frame,
            textvariable=self.status_filter,
            values=FILTER_VALUES,
            state="readonly",
        )
        filter_box.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        filter_box.bind(
            "<<ComboboxSelected>>",
            lambda _event: self._refresh_result_tree(),
        )

        selection_frame = ttk.LabelFrame(
            sidebar,
            text="Batch selection",
            padding=10,
        )
        selection_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        selection_frame.columnconfigure(0, weight=1)

        ttk.Label(
            selection_frame,
            textvariable=self.selection_text,
            wraplength=230,
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Button(
            selection_frame,
            text="Select all safe replacements",
            command=self._select_all_safe,
        ).grid(row=1, column=0, sticky="ew")
        ttk.Button(
            selection_frame,
            text="Clear selection",
            command=self._clear_selection,
        ).grid(row=2, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(
            selection_frame,
            text="Toggle highlighted rows",
            command=self._toggle_highlighted_rows,
        ).grid(row=3, column=0, sticky="ew", pady=(4, 0))

        results_frame = ttk.Frame(workspace)
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)
        workspace.add(results_frame, weight=1)

        columns = (
            "apply",
            "status",
            "item",
            "base",
            "line",
            "existing",
            "proposed",
        )
        self.result_tree = ttk.Treeview(
            results_frame,
            columns=columns,
            show="headings",
            selectmode="extended",
        )
        headings = {
            "apply": "Apply",
            "status": "Status",
            "item": "Unique item",
            "base": "Base type",
            "line": "Line",
            "existing": "Existing mod ID",
            "proposed": "Proposed mod ID",
        }
        widths = {
            "apply": 55,
            "status": 115,
            "item": 180,
            "base": 140,
            "line": 55,
            "existing": 235,
            "proposed": 235,
        }
        for column in columns:
            self.result_tree.heading(column, text=headings[column])
            self.result_tree.column(
                column,
                width=widths[column],
                minwidth=45,
                stretch=column in {"item", "existing", "proposed"},
            )

        vertical_scroll = ttk.Scrollbar(
            results_frame,
            orient=tk.VERTICAL,
            command=self.result_tree.yview,
        )
        horizontal_scroll = ttk.Scrollbar(
            results_frame,
            orient=tk.HORIZONTAL,
            command=self.result_tree.xview,
        )
        self.result_tree.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set,
        )

        self.result_tree.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")

        self.result_tree.tag_configure(
            "Replacement",
            background="#e8f5e9",
        )
        self.result_tree.tag_configure(
            "Unresolved",
            background="#fff8e1",
        )
        self.result_tree.tag_configure(
            "Ambiguous",
            background="#fff3e0",
        )
        self.result_tree.tag_configure(
            "Identity_issue",
            background="#ffebee",
        )
        self.result_tree.bind(
            "<<TreeviewSelect>>",
            self._show_selected_detail,
        )
        self.result_tree.bind(
            "<Double-1>",
            self._toggle_double_clicked_row,
        )

        detail_frame = ttk.LabelFrame(
            main_frame,
            text="Selected result",
            padding=8,
        )
        detail_frame.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        detail_frame.columnconfigure(0, weight=1)

        self.detail_text = tk.Text(
            detail_frame,
            height=7,
            wrap="none",
            font=("Consolas", 10),
            state="disabled",
        )
        self.detail_text.grid(row=0, column=0, sticky="ew")

    def _add_path_row(
        self,
        parent: ttk.LabelFrame,
        row: int,
        label: str,
        variable: tk.StringVar,
        browse_command: Callable[[], None]
    ) -> None:
        ttk.Label(parent, text=label, width=20).grid(
            row=row,
            column=0,
            sticky="w",
            pady=2,
        )
        ttk.Entry(parent, textvariable=variable).grid(
            row=row,
            column=1,
            sticky="ew",
            padx=(6, 6),
            pady=2,
        )
        ttk.Button(
            parent,
            text="Browse...",
            command=browse_command,
        ).grid(row=row, column=2, pady=2)

    def _browse_for_file(
        self,
        variable: tk.StringVar,
        title: str,
        file_types: tuple[tuple[str, str], ...],
    ) -> None:
        selected_path = filedialog.askopenfilename(
            parent=self.root,
            title=title,
            filetypes=file_types,
        )
        if selected_path:
            variable.set(selected_path)

    def _validated_path(
        self,
        variable: tk.StringVar,
        label: str,
    ) -> Path:
        raw_path = variable.get().strip().strip('"')
        if not raw_path:
            raise ValueError(f"{label} path is required")

        path = Path(raw_path)
        if not path.is_file():
            raise ValueError(f"{label} file does not exist: {path}")
        return path

    def _analyze(self) -> None:
        try:
            dataset_path = self._validated_path(
                self.dataset_path,
                "Authoritative JSON",
            )
            mod_text_path = self._validated_path(
                self.mod_text_path,
                "Mod text resolver",
            )
            unique_lua_path = self._validated_path(
                self.unique_lua_path,
                "Unique export",
            )
            analyses = analyze_files(
                dataset_path=dataset_path,
                mod_text_path=mod_text_path,
                unique_lua_path=unique_lua_path,
            )
        except Exception as error:
            self.status_text.set("Analysis failed")
            messagebox.showerror(
                "Analysis failed",
                str(error),
                parent=self.root,
            )
            return

        self.analyses = analyses
        self.analyzed_paths = (
            dataset_path.resolve(),
            mod_text_path.resolve(),
            unique_lua_path.resolve(),
        )
        self.result_rows = build_result_rows(analyses)
        self.rows_by_key = {
            row.key: row
            for row in self.result_rows
        }
        self.selected_keys = {
            row.key
            for row in self.result_rows
            if row.is_patchable
        }

        self.summary_text.set(format_analysis_summary(analyses))
        self.status_text.set(
            f"Analyzed {unique_lua_path.name}"
        )
        self._refresh_result_tree()

    def _compare_patches(self) -> None:
        try:
            previous = self._validated_path(
                self.previous_dataset_path, "Previous JSON"
            )
            current = self._validated_path(
                self.dataset_path, "Current JSON"
            )
            mod_text = self._validated_path(
                self.mod_text_path, "Mod text resolver"
            )
            unique_lua = self._validated_path(
                self.unique_lua_path, "Unique export"
            )

            result = analyze_patch_files(
                previous_path=previous,
                current_path=current,
                unique_lua_paths=(unique_lua,),
                mod_text_path=mod_text,
            )

            report = format_patch_report(
                result.analysis.exact_matches,
                previous_league=result.previous_league,
                current_league=result.current_league,
                skipped=result.analysis.skipped,
                migration_reviews=result.analysis.migration_reviews,
            )

        except Exception as error:
            self.status_text.set("Comparison failed")
            messagebox.showerror(
                "Comparison failed",
                str(error),
                parent=self.root,
            )
            return

        self.status_text.set("Comparison complete")
        window = tk.Toplevel(self.root)
        window.title(f"Patch comparison - {unique_lua.name}")
        window.geometry("900x650")

        notebook = ttk.Notebook(window)
        notebook.pack(fill="both", expand=True)

        report_tab = ttk.Frame(notebook)
        review_tab = ttk.Frame(notebook)

        notebook.add(report_tab, text="Full Report")
        notebook.add(review_tab, text="Item Review")

        viewer = ScrolledText(
            report_tab, wrap="word", padx=12, pady=12
        )
        viewer.pack(fill="both", expand=True)
        viewer.insert("1.0", report)
        review_rows = build_version_rows(result.analysis)
        review_by_key = {row.key: row for row in review_rows}
        lua_by_block = {
            analysis.block: analysis
            for analysis in result.reviewed_blocks
        }

        review_tab.columnconfigure(0, weight=1)
        review_tab.rowconfigure(0, weight=1)

        review_tree = ttk.Treeview(
            review_tab,
            columns=("name", "base", "implicit", "changes"),
            show="headings",
            selectmode="browse",
        )

        for column, heading, width in (
            ("name", "Unique Item", 240),
            ("base", "Base Type", 200),
            ("implicit", "Implicit Status", 160),
            ("changes", "Patch Changes", 120),
        ):
            review_tree.heading(column, text=heading)
            review_tree.column(column, width=width, anchor="w")

        scrollbar = ttk.Scrollbar(
            review_tab,
            orient="vertical",
            command=review_tree.yview,
        )
        review_tree.configure(yscrollcommand=scrollbar.set)

        review_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        for row in review_rows:
            item = row.pair.current

            review_tree.insert(
                "",
                "end",
                iid=row.key,
                values=(
                    item.name,
                    item.base_type,
                    row.implicit_status,
                    "Yes" if row.pair.has_changes else "No",
                ),
            )
        viewer.configure(state="disabled")
        details = ScrolledText(review_tab, height=12, wrap="word")
        details.grid(row=2, column=0, columnspan=2, sticky="ew")
        details.configure(state="disabled")

        def show_review_detail(_event: object) -> None:
            selected = review_tree.selection()
            if not selected:
                return

            pair = review_by_key[selected[0]].pair

            if isinstance(pair, BaseMigrationReview):
                text = format_migration_reviews((pair,))
            else:
                text = format_patch_details((pair,))

            lua_analysis = lua_by_block.get(pair.block)

            if lua_analysis is None:
                lua_ids = "Unavailable"
            else:
                ids = [
                    match.occurrence.mod_id
                    for match in lua_analysis.mod_matches
                    if match.occurrence.mod_group == "implicit"
                ]
                lua_ids = ", ".join(ids) or "None listed"

            text += f"\nLua implicits: {lua_ids}"

            for label, item in (
                
                ("Previous", pair.previous),
                ("Current", pair.current),
            ):
                ids = [
                    m.mod_id for m in item.mods
                    if m.mod_group == "implicit"
                ]
                text += f"\n{label} JSON implicits: {', '.join(ids) or 'None'}"

            details.configure(state="normal")
            if pair.base_implicit_ids is None:
                binary_ids = "Unavailable"
            else:
                binary_ids = ", ".join(pair.base_implicit_ids) or "None"

            text += f"\nBinary base implicits: {binary_ids}"
            details.delete("1.0", "end")
            details.insert("1.0", text)
            details.configure(state="disabled")

        review_tree.bind("<<TreeviewSelect>>", show_review_detail)

        filter_frame = ttk.Frame(review_tab)
        filter_frame.grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=6
        )

        review_filter = tk.StringVar(value="All")

        ttk.Label(
            filter_frame, text="Implicit status:"
        ).pack(side="left", padx=6)

        filter_box = ttk.Combobox(
            filter_frame,
            textvariable=review_filter,
            values=(
                "All",
                "Match",
                "Mismatch",
                "Charm slot review",
                "Unknown",
            ),
            state="readonly",
            width=22,
        )
        filter_box.pack(side="left")

        review_search = tk.StringVar()

        ttk.Label(
            filter_frame, text="Search:"
        ).pack(side="left", padx=6)

        ttk.Entry(
            filter_frame,
            textvariable=review_search,
        ).pack(side="left", fill="x", expand=True, padx=6)

        decisions: dict[str, ImplicitResolution] = {}
        approved: dict[str, tuple[str, tuple[str, ...]]] = {}
        approval_text = tk.StringVar(value="Approved: 0")

        def update_approval_count() -> None:
            approval_text.set(f"Approved: {len(approved)}")
            apply_button.configure(
                state="normal" if approved else "disabled"
            )

        labels = {
            ImplicitResolution.UNRESOLVED: "Unresolved",
            ImplicitResolution.KEEP_LUA: "Keep Lua",
            ImplicitResolution.USE_JSON: "Use JSON",
            ImplicitResolution.USE_BINARY: "Use binary",
        }

        ttk.Label(
            filter_frame, text="Resolution:"
        ).pack(side="left", padx=6)

        choice = ttk.Combobox(
            filter_frame, state="disabled", width=15
        )
        choice.pack(side="left")

        def load_choice(_event: object) -> None:
            selected = review_tree.selection()
            row = review_by_key[selected[0]] if selected else None

            if not row or not row.resolution_options:
                choice.set("")
                choice.configure(state="disabled", values=())
                return

            choice.configure(
                state="readonly",
                values=[labels[opt] for opt in row.resolution_options],
            )
            choice.set(
                labels[decisions.get(
                    row.key, ImplicitResolution.UNRESOLVED
                )]
            )

        def save_choice(_event: object) -> None:
            selected = review_tree.selection()

            if selected:
                row = review_by_key[selected[0]]

                for opt in row.resolution_options:
                    if labels[opt] == choice.get():
                        if decisions.get(row.key) != opt:
                            approved.pop(row.key, None)
                            update_approval_count()

                        decisions[row.key] = opt
                        break

        review_tree.bind("<<TreeviewSelect>>", load_choice, add="+")
        choice.bind("<<ComboboxSelected>>", save_choice)

        def show_preview() -> None:
            selected = review_tree.selection()
            if not selected:
                return

            key = selected[0]
            pair = review_by_key[key].pair
            resolution = decisions.get(
                key, ImplicitResolution.UNRESOLVED
            )

            if resolution not in (
                ImplicitResolution.USE_JSON,
                ImplicitResolution.USE_BINARY,
            ):
                messagebox.showinfo(
                    "Preview",
                    "Choose Use JSON or Use binary first.",
                    parent=window,
                )
                return

            patch = simpledialog.askstring(
                "Change patch",
                f"When did the implicit change for "
                f"{pair.current.name}? (e.g. 0.4.0)",
                parent=window,
            )

            if patch is None:
                return

            preview = preview_implicit_version(
                pair, resolution, patch.strip()
            )

            if preview is None:
                messagebox.showinfo(
                    "No preview",
                    "Check the patch number. The IDs may already match, "
                    "or this item may need manual editing.",
                    parent=window,
                )
                return

            popup = tk.Toplevel(window)
            popup.title(f"Implicit preview - {pair.current.name}")

            output = ScrolledText(
                popup, width=90, height=25, wrap="none"
            )
            output.pack(fill="both", expand=True)

            output.insert(
                "1.0",
                "\n".join(unified_diff(
                    pair.block.lines,
                    preview,
                    "Existing Lua",
                    "Proposed Lua",
                    lineterm="",
                )),
            )
            output.configure(state="disabled")
            popup.transient(window)
            popup.grab_set()

            def approve_preview() -> None:
                approved[key] = (patch.strip(), preview)
                update_approval_count()
                popup.destroy()

            ttk.Button(
                popup,
                text="Approve preview",
                command=approve_preview,
            ).pack(pady=8)

        ttk.Button(
            filter_frame,
            text="Preview",
            command=show_preview,
        ).pack(side="left", padx=6)

        ttk.Label(
            filter_frame,
            textvariable=approval_text,
        ).pack(side="left", padx=6)

        def apply_approved() -> None:
            if not approved:
                return

            edits = []
            items = []

            for key, (patch, preview) in approved.items():
                block = review_by_key[key].pair.block
                edits.append((block, preview))
                items.append(f"{block.name} (Pre {patch})")

            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = (
                _repository_root()
                / "Builds"
                / "unique-backups"
                / stamp
            )

            if not messagebox.askyesno(
                "Apply approved previews?",
                f"Update {unique_lua.absolute()}?\n\n"
                + "\n".join(items)
                + f"\n\nBackup folder:\n{backup}",
                parent=window,
                default="no",
            ):
                return

            try:
                backup.parent.mkdir(parents=True, exist_ok=True)
                written = write_version_batch(tuple(edits), backup)
            except (OSError, ValueError, RuntimeError) as error:
                messagebox.showerror(
                    "Apply failed", str(error), parent=window
                )
                return

            if written:
                if (
                    self.analyzed_paths
                    and self.analyzed_paths[2] == unique_lua.resolve()
                ):
                    self.analyzed_paths = None
                    self.apply_button.configure(state="disabled")

                self.status_text.set(
                    f"Updated {unique_lua.name}. Analyze again."
                )
                window.destroy()

                messagebox.showinfo(
                    "Changes saved",
                    f"Backup:\n{backup / unique_lua.name}",
                    parent=self.root,
                )

        apply_button = ttk.Button(
            review_tab,
            text="Apply approved",
            command=apply_approved,
            state="disabled",
        )
        apply_button.grid(
            row=3, column=0, columnspan=2,
            sticky="e", pady=6,
        )

        def refresh_review_rows(*_args: object) -> None:
            selected_filter = review_filter.get()
            query = review_search.get().strip().casefold()

            visible = [
                row.key
                for row in review_rows
                if (
                    selected_filter == "All"
                    or row.implicit_status == selected_filter
                )
                and (
                    query in row.pair.current.name.casefold()
                    or query in row.pair.current.base_type.casefold()
                )
            ]

            review_tree.set_children("", *visible)

            if visible:
                review_tree.selection_set(visible[0])
                review_tree.see(visible[0])
            else:
                review_tree.selection_remove(
                    *review_tree.selection()
                )
                details.configure(state="normal")
                details.delete("1.0", "end")
                details.configure(state="disabled")

        review_search.trace_add("write", refresh_review_rows)
        review_filter.trace_add("write", refresh_review_rows)
        refresh_review_rows()

    def _mark_analysis_stale(self, *_arguments: object) -> None:
        if self.analyzed_paths is None:
            return
        self.status_text.set("Inputs changed; analyze again before applying")
        self.apply_button.configure(state="disabled")

    def _row_is_visible(self, row: ResultRow) -> bool:
        selected_filter = self.status_filter.get()

        if selected_filter == IDENTITY_ISSUES:
            if row.status not in {UNMATCHED_UNIQUE, AMBIGUOUS_UNIQUE}:
                return False
        elif (
            selected_filter != ALL_RESULTS
            and row.status != selected_filter
        ):
            return False

        query = self.search_text.get().strip().casefold()
        if not query:
            return True

        searchable_text = " ".join(
            (
                row.block_name,
                row.base_type,
                row.status,
                row.existing_mod_id,
                row.proposed_mod_id,
                row.raw_line,
            )
        ).casefold()
        return query in searchable_text

    def _refresh_result_tree(self) -> None:
        for item_id in self.result_tree.get_children():
            self.result_tree.delete(item_id)

        for row in self.result_rows:
            if not self._row_is_visible(row):
                continue

            if row.is_patchable:
                apply_marker = (
                    "Yes"
                    if row.key in self.selected_keys
                    else "No"
                )
            else:
                apply_marker = ""

            if row.status in {UNMATCHED_UNIQUE, AMBIGUOUS_UNIQUE}:
                tag = "Identity_issue"
            elif row.status in {
                "Replacement",
                "Unresolved",
                "Ambiguous",
            }:
                tag = row.status
            else:
                tag = ""

            self.result_tree.insert(
                "",
                tk.END,
                iid=row.key,
                values=(
                    apply_marker,
                    row.status,
                    row.block_name,
                    row.base_type,
                    row.line_number or "",
                    row.existing_mod_id,
                    row.proposed_mod_id,
                ),
                tags=(tag,) if tag else (),
            )

        self._update_selection_state()

    def _update_selection_state(self) -> None:
        replacement_matches = collect_selected_replacements(
            self.result_rows,
            self.selected_keys,
        )
        replacement_count = len(replacement_matches)
        replacement_word = (
            "replacement"
            if replacement_count == 1
            else "replacements"
        )
        self.selection_text.set(
            f"{replacement_count} safe {replacement_word} selected"
        )
        self.apply_button.configure(
            state="normal" if replacement_count else "disabled"
        )

    def _select_all_safe(self) -> None:
        self.selected_keys = {
            row.key
            for row in self.result_rows
            if row.is_patchable
        }
        self._refresh_result_tree()

    def _clear_selection(self) -> None:
        self.selected_keys.clear()
        self._refresh_result_tree()

    def _toggle_highlighted_rows(self) -> None:
        for row_key in self.result_tree.selection():
            row = self.rows_by_key.get(row_key)
            if row is None or not row.is_patchable:
                continue
            if row_key in self.selected_keys:
                self.selected_keys.remove(row_key)
            else:
                self.selected_keys.add(row_key)
        self._refresh_result_tree()

    def _toggle_double_clicked_row(self, event: tk.Event) -> None:
        row_key = self.result_tree.identify_row(event.y)
        row = self.rows_by_key.get(row_key)
        if row is None or not row.is_patchable:
            return
        if row_key in self.selected_keys:
            self.selected_keys.remove(row_key)
        else:
            self.selected_keys.add(row_key)
        self._refresh_result_tree()

    def _show_selected_detail(self, _event: object = None) -> None:
        selected_rows = self.result_tree.selection()
        if not selected_rows:
            self._set_detail_text("")
            return

        row = self.rows_by_key[selected_rows[0]]
        proposed_line = row.raw_line

        if row.is_patchable and row.match is not None:
            proposed_line = apply_mod_match_to_line(
                row.raw_line,
                row.match,
            )

        candidate_text = (
            ", ".join(row.candidate_ids)
            if row.candidate_ids
            else "(none)"
        )
        detail = (
            f"Unique: {row.block_name}\n"
            f"Base type: {row.base_type or '(unresolved)'}\n"
            f"Status: {row.status}\n"
            f"Line: {row.line_number or '(none)'}\n"
            f"Candidates: {candidate_text}\n"
            f"Original: {row.raw_line}\n"
            f"Preview:  {proposed_line}"
        )
        self._set_detail_text(detail)

    def _set_detail_text(self, text: str) -> None:
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")

    def _apply_selected_batch(self) -> None:
        replacement_matches = collect_selected_replacements(
            self.result_rows,
            self.selected_keys,
        )
        if not replacement_matches:
            messagebox.showinfo(
                "Nothing selected",
                "Select at least one safe replacement.",
                parent=self.root,
            )
            return

        try:
            dataset_path = self._validated_path(
                self.dataset_path,
                "Authoritative JSON",
            )
            mod_text_path = self._validated_path(
                self.mod_text_path,
                "Mod text resolver",
            )
            unique_lua_path = self._validated_path(
                self.unique_lua_path,
                "Unique export",
            )
        except ValueError as error:
            messagebox.showerror(
                "Cannot apply batch",
                str(error),
                parent=self.root,
            )
            return

        current_paths = (
            dataset_path.resolve(),
            mod_text_path.resolve(),
            unique_lua_path.resolve(),
        )
        if self.analyzed_paths != current_paths:
            messagebox.showerror(
                "Analyze again",
                (
                    "One or more input paths changed after analysis. "
                    "Analyze the current inputs before applying a batch."
                ),
                parent=self.root,
            )
            return

        confirmed = messagebox.askyesno(
            "Apply selected batch?",
            (
                f"Apply {len(replacement_matches)} replacements to:\n\n"
                f"{unique_lua_path}\n\n"
                "Unresolved and ambiguous rows will not be changed."
            ),
            parent=self.root,
            icon="warning",
        )
        if not confirmed:
            return

        try:
            write_mod_matches_to_file(
                unique_lua_path,
                replacement_matches,
            )
        except Exception as error:
            self.status_text.set("Batch failed; no partial write was made")
            messagebox.showerror(
                "Batch failed",
                str(error),
                parent=self.root,
            )
            return

        messagebox.showinfo(
            "Batch applied",
            (
                f"Applied {len(replacement_matches)} replacements.\n"
                "The file will now be analyzed again."
            ),
            parent=self.root,
        )
        self._analyze()


def main() -> None:
    root = tk.Tk()
    UniqueModIdPatcherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
