"""Actions, menus and the toolbar, and what is enabled when."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QLineEdit, QMenu, QPushButton, QToolBar, QToolButton

from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui import elevation, layout_profiles, shell_integration
from je_file_tree.gui.task_sources import feed_for
from je_file_tree.gui.layout_dialog import manage_layouts
from je_file_tree.gui.bin_labels import bin_key
from je_file_tree.gui.change_watch import supported as follow_supported
from je_file_tree.gui.diagnostics import ProblemNotice
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.graphics_export import SVG_MODES
from je_file_tree.gui.i18n import LANGUAGES
from je_file_tree.gui.scan_dashboard import AnalysisStatus
from je_file_tree.gui.list_transfer import ListCapture
from je_file_tree.gui.review_queue import ReviewController
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import TextSizeMenu
from je_file_tree.gui.ui_preferences import DensityMenu
from je_file_tree.gui.index_options import configure_index
from je_file_tree.gui.review_page import ReviewPage
from je_file_tree.gui.task_center import TaskCenter, show_tasks
from je_file_tree.gui.themes import ThemeMenu
from je_file_tree.gui.updates import UpdateNotice
from je_file_tree.gui.window_settings import ASK_ADMIN_KEY, AUTO_CPU_KEY, CLOSE_WITH_LAST_TAB_KEY, MFT_SCAN_KEY, UNITS

_ACTION_ICONS = {"open": "folder", "rescan": "refresh", "stop": "stop", "help": "help"}


class _ScanToolbar(QToolBar):
    """Reserve the path editor and scan button before showing action captions."""

    def __init__(self, path: QLineEdit, scan: QPushButton) -> None:
        super().__init__()
        self.path = path
        self.scan = scan

    def event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            size = min(28, text_scaled(18))
            if self.iconSize().width() != size:
                self.setIconSize(QSize(size, size))
            metrics = self.fontMetrics()
            width = self.path.sizeHint().width() + self.scan.sizeHint().width() + 64
            for action in self.actions():
                if not action.icon().isNull():
                    width += metrics.horizontalAdvance(action.iconText()) + self.iconSize().width() + 24
            style = Qt.ToolButtonStyle
            mode = style.ToolButtonIconOnly if width > self.width() else style.ToolButtonTextBesideIcon
            if mode != self.toolButtonStyle():
                self.setToolButtonStyle(mode)
        return super().event(event)


class WindowMenus:
    """Part of ``MainWindow``: actions, menus and the toolbar, and what is enabled when."""

    def _build_actions(self) -> None:
        self._updates = UpdateNotice(self.settings, self)
        self._problem_notice: ProblemNotice | None = None
        self._captures: set[ListCapture] = set()
        definitions: list[tuple[str, QKeySequence | str | None, Callable[[], object]]] = [
            ("open", QKeySequence.StandardKey.Open, self.choose_folder),
            ("multi_scan", None, self.choose_roots),
            ("open_csv", "Shift+F3", self.open_csv_list),
            ("rescan", QKeySequence.StandardKey.Refresh, self.rescan),
            ("rescan_selected", "Ctrl+F5", self.rescan_selected),
            ("rename", "F2", self.rename_selected),
            ("stop", "Esc", self.stop_scan),
            ("export_folders", None, lambda: self.export_results("folders")),
            ("export_largest", None, lambda: self.export_results("largest")),
            ("export_list", None, self.export_list),
            ("export_json", None, lambda: self.export_results("json")),
            ("export_chart_png", None, lambda: self.export_chart("png")),
            ("export_chart_svg", None, lambda: self.export_chart("svg")),
            ("print_view", QKeySequence.StandardKey.Print, self.print_current_view),
            ("export_view_pdf", None, self.export_view_pdf),
            ("export_report_html", None, lambda: self.export_report("html")),
            ("export_report_page", None, lambda: self.export_report("page")),
            ("export_report_xlsx", None, lambda: self.export_report("xlsx")),
            ("export_report_inventory", None, lambda: self.export_report("inventory")),
            ("trash", QKeySequence.StandardKey.Delete, self._trash_selected),
            ("permanent_delete", "Shift+Del", self._delete_selected),
            ("find", QKeySequence.StandardKey.Find, self._find),
            ("decimal_units", None, lambda: self.set_decimal_units(self._actions["decimal_units"].isChecked())),
            ("expand_all", "Shift+F4", self.expand_tree),
            ("collapse_all", "F4", self.collapse_tree),
            ("compare", None, self.choose_saved_scan),
            ("recent_actions", None, self.show_recent_actions),
            ("special_files", None, self.show_special_files),
            ("problem_files", None, self.show_problem_files),
            ("dev_tools", None, self.show_dev_tools),
            ("scan_overview", None, self.show_scan_overview),
            ("remote_scan", None, self.show_remote_scan),
            ("live_compare", None, self.compare_live_folders),
            ("git_history", None, self.show_git_history),
            ("history", None, self.show_history),
            ("recurring", None, self.show_recurring),
            ("history_settings", None, self.configure_history),
            ("scan_presets", None, self.configure_scan_presets),
            ("projects", None, self.show_projects),
            ("programs", None, self.show_programs),
            ("leftovers", None, self.show_leftovers),
            ("virtual_disks", None, self.show_virtual_disks),
            ("file_times", None, self.show_file_times),
            ("media_distribution", None, self.show_media_distribution),
            ("capture_file_times", None, lambda: None),
            ("capture_owners", None, lambda: None),
            ("exact_allocation", None, lambda: None),
            ("count_hard_links", None, lambda: None),
            ("follow_changes", None, lambda: None),
            ("local_index", None, lambda: configure_index(self)),
            ("tasks", None, lambda: show_tasks(self)),
            ("background_monitor", None, self.configure_background),
            ("folder_budgets", None, self.show_folder_budgets),
            ("volumes", None, self.show_volumes),
            ("disks", None, self.show_disks),
            ("bins", None, self.show_bins),
            ("quit", "Ctrl+Q", self.quit_application),  # Windows has no standard Quit key
            ("hidden", None, lambda: self.settings.setValue("include_hidden", self._actions["hidden"].isChecked())),
            ("elevate", None, self.restart_as_admin),
            ("exclusions", None, self.edit_exclusions),
            ("cleanup_policy", None, self.edit_cleanup_policy),
            ("shell_integration", None, self.edit_shell_integration),
            ("settings", "Ctrl+,", self.show_settings),
            ("shortcuts", None, self.edit_shortcuts),
            ("palette", "Ctrl+K", self.show_palette),
            ("gentle", None, lambda: self.settings.setValue("gentle_scan", self._actions["gentle"].isChecked())),
            ("low_memory", None, lambda: self.set_low_memory(self._actions["low_memory"].isChecked())),
            ("scan_workers", None, self.configure_workers),
            ("auto_cpu", None, lambda: self.settings.setValue(AUTO_CPU_KEY, self._actions["auto_cpu"].isChecked())),
            ("mft_scan", None, lambda: self.settings.setValue(MFT_SCAN_KEY, self._actions["mft_scan"].isChecked())),
            ("ask_admin", None, lambda: self.settings.setValue(ASK_ADMIN_KEY, self._actions["ask_admin"].isChecked())),
            ("close_with_last_tab", None, lambda: self.settings.setValue(
                CLOSE_WITH_LAST_TAB_KEY, self._actions["close_with_last_tab"].isChecked())),
            ("help", QKeySequence.StandardKey.HelpContents, self.show_help),
            ("problem_report", None, self.show_problem_report),
            ("about", None, self.show_about),
            ("check_updates", None, lambda: None),
        ]
        for key, shortcut, handler in definitions:
            action = QAction(self)
            if shortcut is not None:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda _checked=False, run=handler, name=key: self._run_action(name, run))
            self._actions[key] = action
        self._reclaim_action = QAction(self)
        self._reclaim_action.triggered.connect(
            lambda _checked=False: self._explain_busy(self._reclaim_action.text()) or self.show_reclaim())
        self._configure_actions()
        self.results.quick_actions.addAction(self._reclaim_action)
        self.review_queue = ReviewController(self)
        self.results.host_review(ReviewPage(self.review_queue))
        self.results.quick_actions.addAction(self.review_queue.open)
        self.results.quick_actions.addSeparator()
        self.more_tools = QMenu(self.results.quick_actions)
        for key in ("history", "compare", "tasks", "recent_actions"):
            self.results.dashboard.commands.addAction(self._actions[key])
        self.results.navigation.mode_changed.connect(self._apply_interface)
        self.results.tool_requested.connect(self._open_tool)
        self._apply_interface(self.results.navigation.profile.mode)
        self.analysis_status = AnalysisStatus(self)
        feed_for(self)  # the task list samples from now on, even before the task center opens
        self.results.host_tasks(TaskCenter(self, embedded=True))  # the task page of this workspace
        self.statusBar().addPermanentWidget(self.analysis_status)

    def _open_tool(self, key: str) -> None:
        """A navigation entry or overview card asked for a tool window; its action keeps every guard."""
        action = self.review_queue.open if key == "review" else self._actions.get(
            {"media": "media_distribution"}.get(key, key))
        if action is not None and action.isEnabled():
            action.trigger()

    def _apply_interface(self, mode: str) -> None:
        """Mirror existing commands without changing their permissions or file-operation scope."""
        results = self.results
        bar = results.quick_actions
        bar.removeAction(self.more_tools.menuAction())
        self.more_tools.clear()
        for key in layout_profiles.TOOLS:
            bar.removeAction(self._actions[key])
        custom = self.settings.value("quick_tools", "")
        for key, visible in layout_profiles.tools(custom, mode):
            if not visible:
                continue
            if not custom and mode == "standard" and key not in ("media_distribution", "problem_files"):
                self.more_tools.addAction(self._actions[key])
            else:
                bar.addAction(self._actions[key])
        if not self.more_tools.isEmpty():
            action = self.more_tools.menuAction()
            bar.addAction(action)
            bar.widgetForAction(action).setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for toolbar in (bar, results.dashboard.commands):
            for action in toolbar.actions():
                if not action.isSeparator():
                    toolbar.widgetForAction(action).setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        results.tree_columns.apply_mode(mode)
        results._render_dashboard()

    def _configure_actions(self) -> None:
        self._actions["check_updates"].setCheckable(True)
        self._actions["check_updates"].toggled.connect(self._updates.configure)
        self._actions["follow_changes"].setCheckable(True)
        self._actions["follow_changes"].setEnabled(follow_supported())
        self._actions["follow_changes"].toggled.connect(self._follow.configure)
        self._actions["background_monitor"].setEnabled(False)
        self._actions["folder_budgets"].setEnabled(False)
        self._actions["recurring"].setEnabled(False)
        self._actions["hidden"].setCheckable(True)
        self._actions["ask_admin"].setCheckable(True)
        self._actions["close_with_last_tab"].setCheckable(True)
        self._actions["gentle"].setCheckable(True)
        self._actions["low_memory"].setCheckable(True)
        self._actions["decimal_units"].setCheckable(True)
        self._actions["auto_cpu"].setCheckable(True)
        self._actions["mft_scan"].setCheckable(True)
        self._actions["mft_scan"].setVisible(elevation.supported())
        self._actions["capture_file_times"].setCheckable(True)
        self._actions["capture_file_times"].toggled.connect(
            lambda checked: self.settings.setValue("capture_file_times", checked))
        self._actions["capture_owners"].setCheckable(True)
        self._actions["capture_owners"].setVisible(elevation.supported())
        self._actions["capture_owners"].toggled.connect(
            lambda checked: self.settings.setValue("capture_owners", checked))
        self._actions["exact_allocation"].setCheckable(True)
        self._actions["exact_allocation"].setVisible(elevation.supported())
        self._actions["exact_allocation"].toggled.connect(
            lambda checked: self.settings.setValue("exact_allocation", checked))
        self._actions["count_hard_links"].setCheckable(True)
        self._actions["count_hard_links"].toggled.connect(
            lambda checked: self.settings.setValue("count_hard_links", checked))
        self._actions["elevate"].setVisible(elevation.can_elevate())
        self._actions["ask_admin"].setVisible(elevation.supported())
        self._actions["shell_integration"].setVisible(shell_integration.supported())
        self._actions["programs"].setVisible(elevation.supported())
        self._actions["leftovers"].setVisible(elevation.supported())

    def _appearance(self, view_menu):
        self.theme_menu, self.text_size_menu = (ThemeMenu(view_menu, self.settings),
                                                TextSizeMenu(view_menu, self.settings, self))
        self.interface_menu = self.results.navigation.mode_menu(view_menu)
        self.layout_action = view_menu.addAction("")
        self.layout_action.triggered.connect(lambda: manage_layouts(self))
        self.density_menu = DensityMenu(view_menu, self.settings)

    def _build_menus(self) -> None:
        """File, Edit, View, Tools, Options, Window and Help (UI plan #307).

        File held about 35 items, edits and seventeen tools among them, and View held scan settings; each
        item now sits in the menu its kind belongs to, with sections. Shortcuts are unchanged.
        """
        bar = self.menuBar()
        file_menu = bar.addMenu("")
        self._add_items(file_menu, ("open", "multi_scan", "open_csv", "rescan", "rescan_selected", "stop", "find"))
        export_menu = file_menu.addMenu("")
        self._add_items(export_menu, ("export_folders", "export_largest", "export_json", "export_chart_png",
                                      "export_chart_svg", "export_view_pdf", "export_list", "export_report_html",
                                      "export_report_page", "export_report_xlsx", "export_report_inventory"))
        self._add_items(file_menu, ("print_view", None, "compare", "live_compare", "history", "scan_overview",
                                    "remote_scan", "recurring", None, "elevate", None, "quit"))
        edit_menu = bar.addMenu("")
        self._add_items(edit_menu, ("rename", "trash", "permanent_delete", None))
        edit_menu.addAction(self._reclaim_action)
        edit_menu.addAction(self.review_queue.open)
        edit_menu.addAction(self.review_queue.clear)
        self._add_items(edit_menu, (None, "recent_actions"))
        view_menu = bar.addMenu("")
        self._add_items(view_menu, ("expand_all", "collapse_all", None, "volumes", "disks", "bins"))
        unit_menu = self._unit_menu(view_menu)
        language_menu = self._language_menu(view_menu)
        view_menu.addSeparator()
        self._appearance(view_menu)
        tools_menu = bar.addMenu("")
        self._add_items(tools_menu, ("media_distribution", "programs", "leftovers", "file_times", None,
                                     "git_history", "projects", "dev_tools", "virtual_disks", None,
                                     "special_files", "problem_files", None, "folder_budgets"))
        options_menu = bar.addMenu("")
        self._add_items(options_menu, (
            "settings", "shortcuts", None,
            "hidden", "exclusions", "scan_presets", "gentle", "low_memory", "scan_workers", "auto_cpu", "mft_scan",
            "exact_allocation", "count_hard_links", "capture_file_times", "capture_owners", None,
            "cleanup_policy", "follow_changes", "background_monitor", "tasks", "history_settings", "local_index",
            None, "ask_admin", "check_updates", "close_with_last_tab", "shell_integration"))
        window_menu = bar.addMenu("")  # the workspace adds its tab and template commands (``workspace._insert``)
        help_menu = bar.addMenu("")
        self._add_items(help_menu, ("palette", "help", "problem_report", "about"))
        self._menus = {"menu_file": file_menu, "menu_export": export_menu, "menu_edit": edit_menu,
                       "menu_view": view_menu, "menu_unit": unit_menu, "menu_language": language_menu,
                       "menu_tools": tools_menu, "menu_options": options_menu, "menu_window": window_menu,
                       "menu_help": help_menu}
        window_menu.menuAction().setVisible(False)

    def _add_items(self, menu: QMenu, keys: tuple[str | None, ...]) -> None:
        """Add the actions named by ``keys`` in order; None adds a separator."""
        for key in keys:
            if key is None:
                menu.addSeparator()
            else:
                menu.addAction(self._actions[key])

    def _unit_menu(self, view_menu: QMenu) -> QMenu:
        unit_menu = view_menu.addMenu("")
        units = QActionGroup(self)
        for unit in UNITS:
            action = unit_menu.addAction(unit)
            action.setCheckable(True)
            units.addAction(action)
            action.triggered.connect(lambda _checked=False, chosen=unit: self.set_unit(chosen))
            self._unit_actions[unit] = action
        unit_menu.addSeparator()
        unit_menu.addAction(self._actions["decimal_units"])
        return unit_menu

    def _language_menu(self, view_menu: QMenu) -> QMenu:
        language_menu = view_menu.addMenu("")
        languages = QActionGroup(self)
        for code, name in LANGUAGES.items():
            action = language_menu.addAction(name)
            action.setCheckable(True)
            languages.addAction(action)
            action.triggered.connect(lambda _checked=False, chosen=code: self.change_language(chosen))
            self._language_actions[code] = action
        return language_menu

    def _build_toolbar(self) -> None:
        self._scan_path = QPushButton()
        toolbar = _ScanToolbar(self.path_edit, self._scan_path)
        toolbar.setObjectName("main_toolbar")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(18, 18))
        self._paint_action_icons()
        toolbar.addAction(self._actions["open"])
        toolbar.addAction(self._actions["rescan"])  # Stop takes its place while a scan runs (_show_scan_command)
        self._toolbar = toolbar
        self.path_edit.setClearButtonEnabled(True)
        toolbar.addWidget(self.path_edit)
        self._scan_path.clicked.connect(self.start_prepared_scan)
        self.path_edit.returnPressed.connect(self._scan_path.click)
        self.path_edit.textChanged.connect(self._path_input_changed)
        self._scan_path.setProperty("role", "primary")
        toolbar.addWidget(self._scan_path)
        toolbar.addAction(self._actions["help"])
        self.addToolBar(toolbar)

    def _show_scan_command(self) -> None:
        """Show Stop where Rescan was while a scan runs, and Rescan again after it; focus stays in place."""
        running = self._worker is not None
        shown, other = (self._actions[key] for key in (("stop", "rescan") if running else ("rescan", "stop")))
        if shown in self._toolbar.actions():
            return
        focused = self._toolbar.widgetForAction(other).hasFocus()
        self._toolbar.insertAction(other, shown)
        self._toolbar.removeAction(other)
        if focused:
            self._toolbar.widgetForAction(shown).setFocus()

    def _paint_action_icons(self) -> None:
        """Draw the tool bar's line icons in the current palette's text colour."""
        for key, name in _ACTION_ICONS.items():
            self._actions[key].setIcon(palette_icon(name, self.palette()))

    def _update_path_button(self) -> None:
        ready = (self.capture_scan_scope() is not None and not self._prepared_errors
                 and not self.operation_busy and not self._closing)
        self._scan_path.setEnabled(ready)

    def _update_actions(self) -> None:
        self._update_folder_context()
        self._update_path_button()
        if self.operation_busy:
            self.pending_source_workers()
        if self._operations is not None:
            self._operations.refresh(self)
        # Actions in _WAIT_FOR_SCAN / _WAIT_FOR_OPERATION stay enabled while a scan or an operation runs, so
        # that using one says why it waits (_run_action) instead of a greyed item doing nothing.
        scanning = self._worker is not None or self.operation_busy
        self._actions["elevate"].setEnabled(not self._closing and not self._settings_dialogs)
        self._actions["scan_presets"].setEnabled(not self._closing and not self._settings_dialogs)
        self.welcome.presets.setEnabled(self._actions["scan_presets"].isEnabled() and not scanning)
        self._actions["recurring"].setEnabled(self._recurring_show is not None)
        self._actions["stop"].setEnabled(self._worker is not None)  # Esc and Stop end a scan, never a removal
        self._show_scan_command()
        for key in ("open", "multi_scan", "cleanup_policy", "live_compare", "volumes", "disks", "bins"):
            self._actions[key].setEnabled(True)
        self._actions["rescan"].setEnabled(bool(self._last_path or self._last_roots))
        # A running scan's live tree can be selected before there is an outcome: its actions explain the wait.
        self._update_result_actions(self.results.outcome is not None
                                    or scanning and self.results.tree_model.root is not None)
        self.welcome.scan_all.setEnabled(not scanning and bool(self.welcome.drive_rows))
        self._update_bin_buttons()
        self._update_refresh_notice()

    def _update_result_actions(self, shown: bool) -> None:
        """Enable the actions on the results on screen (``shown``); a running scan makes them explain instead."""
        for key in ("export_folders", "export_largest", "export_json", "export_chart_png", "find", "compare",
                    "print_view", "export_view_pdf", "special_files", "problem_files", "projects", "programs",
                    "leftovers", "expand_all", "collapse_all", "rescan_selected", "rename", "dev_tools",
                    "virtual_disks", "file_times", "media_distribution"):
            self._actions[key].setEnabled(shown)
        self._actions["export_chart_svg"].setEnabled(shown and self.results.charts.mode in SVG_MODES)
        for key in ("export_report_html", "export_report_page", "export_report_xlsx", "export_report_inventory"):
            self._actions[key].setEnabled(shown and not self._analysers)
        self._actions["export_list"].setEnabled(shown and self.results.current_list() is not None)
        outcome = self.results.outcome
        virtual = outcome is not None and outcome.result.root.path is None
        for key in ("trash", "permanent_delete", "history", "git_history"):
            self._actions[key].setEnabled(shown and not virtual)
        self._reclaim_action.setEnabled(shown and not virtual)
        self.review_queue.refresh()

    def _update_bin_buttons(self) -> None:
        ready = not self._closing and self._worker is None and not self.operation_busy
        idle = ready and not self._bin_labels.busy
        self.welcome.bin_refresh.setEnabled(idle)
        self.results.cleanup.bin_refresh.setEnabled(idle and self.results.outcome is not None)
        self.results.completion.set_actions(undo=ready and self._undo.available, rescan=ready)

    def refresh_bin_labels(self) -> None:
        """Refresh read-only drive totals off the GUI thread, retaining the current scan's scope."""
        if self._closing or self._worker is not None or self.operation_busy:
            return
        outcome = self.results.outcome
        self._bin_labels.refresh((outcome.result.root.path or "") if outcome is not None else "")

    def _bin_metadata_ready(self, rows: dict[str, TrashUsage], root: str) -> None:
        self.welcome.set_bin_metadata(rows)
        if self.results.outcome is not None:
            self.results.cleanup.set_bin_metadata(root, rows.get(bin_key(root)) if root else None)
