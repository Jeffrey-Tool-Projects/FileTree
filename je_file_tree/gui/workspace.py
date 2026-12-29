"""Independent concurrent scan windows embedded in owned, closable result tabs."""

from __future__ import annotations

import os

from PySide6.QtCore import QByteArray, QEvent, QSettings, QSize, QThread, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QTabWidget,
    QToolButton,
    QWidget,
)

from je_file_tree.gui.activity import ActivityDialog
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.elided_label import StatusLabel
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.locale_font import apply_language_font
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.operation_group import OperationGroup
from je_file_tree.gui.background_monitor import BackgroundMonitor
from je_file_tree.gui.folder_budget_dialog import BudgetFilter, FolderBudgetDialog
from je_file_tree.gui.folder_budget_store import FolderBudgetStore, display_error
from je_file_tree.gui.worker_lifecycle import after_threads
from je_file_tree.gui.startup_state import MAX_TABS, WorkspaceState
from je_file_tree.gui.scan_preferences import ScanDefaults
from je_file_tree.core.scanner import ScanOptions
from je_file_tree.gui.workspace_templates import ReplacementImpact, TabImpact, WorkspaceTemplate
from je_file_tree.gui.workspace_templates_dialog import WorkspaceTemplatesDialog
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.welcome import OpenReview
from je_file_tree.gui.window_settings import CLOSE_WITH_LAST_TAB_KEY, WELCOME_PAGE, read_flag

_MENU_PADDING = 22  # the style sheet's 10 px on both sides of a menu's title, and its spacing


class ScanWorkspace(QMainWindow):
    """Keep each tab's tree, worker, filters and history separate; serialize source mutations."""

    def __init__(self, settings: QSettings, first: MainWindow) -> None:
        super().__init__()
        self.settings = settings
        self.operations = OperationGroup()
        self._scan_defaults: ScanDefaults | None = None
        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("workspace_tabs")
        self.tabs.setDocumentMode(True)  # the tabs are the window: no frame around it
        self.tabs.setMinimumWidth(320)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._activated)
        self.tabs.tabBar().tabMoved.connect(self._refresh_template_impact)
        self.setCentralWidget(self.tabs)
        self._closing, self._services = False, False
        self._force_close = False
        self._close_ready = False
        self._replacement: WorkspaceState | None = None
        self._replacement_report: tuple[tuple[str, ...], ...] = ()
        self._templates_dialog: WorkspaceTemplatesDialog | None = None
        self._init_budgets(settings)
        self.background = BackgroundMonitor(self)
        self.new_button = QToolButton(self)
        self.new_button.clicked.connect(lambda _checked=False: self.add_tab())
        self.templates_action = QAction(self)
        self.templates_action.triggered.connect(self.show_templates)
        self.templates_button = QToolButton(self)
        self.templates_button.setDefaultAction(self.templates_action)
        self._build_corner()
        text_size_controller().changed.connect(self._fit_controls)
        self.new_action = QAction(self)
        self.new_action.setShortcut(QKeySequence("Ctrl+T"))
        self.new_action.triggered.connect(lambda _checked=False: self.add_tab())
        self.addAction(self.new_action)
        self.close_action = QAction(self)
        self.close_action.setShortcut(QKeySequence("Ctrl+W"))
        self.close_action.triggered.connect(lambda: self.close_tab(self.tabs.currentIndex()))
        self.addAction(self.close_action)
        fit_window(self, 1100, 760)
        geometry = self.settings.value("workspace_geometry")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        self._insert(first)
        self.retranslate()
        self._dock_status()
        self._dock_controls()

    def _build_corner(self) -> None:
        """The workspace's own buttons in one row, wherever ``_dock_controls`` puts them."""
        self._corner_icons()
        self.corner = QWidget(self)
        controls = QHBoxLayout(self.corner)
        controls.setContentsMargins(0, 0, 6, 0)
        controls.setSpacing(2)
        for button in (self.templates_button, self.budget_button, self.new_button):
            controls.addWidget(button)
        self._corner_bar: QMenuBar | None = None  # the active tab's menu bar, while it holds the controls

    def _dock_controls(self) -> None:
        """Keep the workspace's buttons at the end of the active tab's menu bar, and hide a lone tab.

        A strip with one tab and three buttons cost a whole line above the menus (2026-12-22). A menu bar
        the system draws itself (macOS, some Linux desktops) has no room for widgets: there the buttons stay
        beside the tabs and the strip stays shown.
        """
        if not self.tabs.count():
            return
        bar = self.current.menuBar()
        native = bar.isNativeMenuBar()
        self.tabs.setTabBarAutoHide(not native)
        # A hidden strip must not take the keyboard focus: Tab stopped there and never went on.
        strip = native or self.tabs.count() > 1
        self.tabs.setFocusPolicy(Qt.FocusPolicy.TabFocus if strip else Qt.FocusPolicy.NoFocus)
        if native:
            if self.tabs.cornerWidget(Qt.Corner.TopRightCorner) is not self.corner:
                self.tabs.setCornerWidget(self.corner, Qt.Corner.TopRightCorner)
        elif bar is not self._corner_bar:
            self._release_controls()
            bar.setCornerWidget(self.corner, Qt.Corner.TopRightCorner)
            self._corner_bar = bar
        self.corner.show()
        self._fit_controls()

    def _release_controls(self) -> None:
        """Take the buttons back from the menu bar that holds them, before its tab goes away."""
        if self._corner_bar is not None:
            self._corner_bar.setCornerWidget(None, Qt.Corner.TopRightCorner)
            self._corner_bar = None
            self.corner.setParent(self)

    def _menus_width(self) -> int:
        """The room the active tab's menus take in the bar the controls share with them."""
        if self._corner_bar is None:
            return max(180, self.tabs.tabBar().minimumSizeHint().width())
        metrics = self._corner_bar.fontMetrics()
        return 12 + sum(metrics.horizontalAdvance(action.text().replace("&", "")) + _MENU_PADDING
                        for action in self._corner_bar.actions() if action.isVisible())

    def _fit_controls(self) -> None:
        buttons = (self.templates_button, self.budget_button)
        space = self.width() - self._menus_width()
        new = self.new_action.text()
        new_width = self.new_button.fontMetrics().horizontalAdvance(new) + 24
        size = min(28, text_scaled(18))
        self.new_button.setText(new if new_width + 2 * (size + 24) <= space else "+")
        width = new_width + sum(b.fontMetrics().horizontalAdvance(b.text()) + 24 for b in buttons)
        style = Qt.ToolButtonStyle
        for button in buttons:
            button.setIconSize(QSize(size, size))
            button.setToolButtonStyle(style.ToolButtonIconOnly if width > space else style.ToolButtonTextOnly)
        self._fit_counts()

    def _fit_counts(self) -> None:
        buttons = (self.budget_over, self.budget_unknown)
        needed = sum(b.fontMetrics().horizontalAdvance(b.accessibleName() + "  ") + 16 for b in buttons)
        for button in buttons:
            label = button.accessibleName() if needed + 100 <= self.width() else button.property("short_count")
            button.setText(label)

    def _corner_icons(self) -> None:
        self.templates_action.setIcon(palette_icon("tiles", self.palette()))
        self.budget_action.setIcon(palette_icon("budget", self.palette()))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_controls()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "templates_button"):
            self._corner_icons()

    def _init_budgets(self, settings: QSettings) -> None:
        self.budgets = FolderBudgetStore(settings, self)
        self._budget_dialog: FolderBudgetDialog | None = None
        # One status bar: the budget counts sit in the active tab's own bar (``_dock_status``), and the
        # workspace's second bar below it is hidden (UI plan #307).
        self.statusBar().hide()
        self.budget_label = StatusLabel(self)
        self.budget_over = QToolButton(self)
        self.budget_unknown = QToolButton(self)
        for button, status in ((self.budget_over, "over"), (self.budget_unknown, "unknown")):
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda _checked=False, chosen=status: self.show_budgets(status_filter=chosen))
        self.budgets.changed.connect(self._budget_status)
        self.budget_action = QAction(self)
        self.budget_action.triggered.connect(lambda _checked=False: self.show_budgets())
        self.budget_button = QToolButton(self)
        self.budget_button.setDefaultAction(self.budget_action)

    @property
    def current(self) -> MainWindow:
        """The active tab; an open workspace always retains at least one tab."""
        return self.tabs.currentWidget()

    def _insert(self, window: MainWindow) -> None:
        window_menu = window._menus["menu_window"]
        for action in (self.new_action, self.close_action, None, self.templates_action,
                       self.background.activity_action):
            if action is None:
                window_menu.addSeparator()
            else:
                window_menu.addAction(action)
        window_menu.menuAction().setVisible(True)
        window._budget_store = self.budgets
        window._budget_show = self.show_budgets
        window._actions["folder_budgets"].setEnabled(True)
        window._operations = self.operations
        window._scan_defaults = self._scan_defaults
        window._close_all = self.quit_application
        window._restart_arguments = self.restart_arguments
        window._background_settings = self.background.configure_dialog
        window._background_pause = self.background.quiesce
        window._recurring_show = self.background.show_proposals
        window.welcome.bind_proposals(lambda: tuple(self.background.reports.values()), self.background.show_proposals)
        window.welcome.review_requested.connect(self._show_tab_review)
        window.results.cleanup.summary_changed.connect(self._refresh_home_reviews)
        window._actions["background_monitor"].setEnabled(True)
        window._language_changed = self.retranslate
        window.setWindowFlags(Qt.WindowType.Widget)
        self.operations.windows.append(window)
        window.shutdown_finished.connect(lambda: QTimer.singleShot(0, self, lambda: self._remove_closed_tab(window)))
        window.path_edit.textChanged.connect(lambda: self._label(window))
        window.scan_scope_changed.connect(lambda: self._label(window))
        window.scan_activity_changed.connect(self._refresh_template_impact)
        window.scan_activity_changed.connect(self._refresh_home_reviews)
        window.size_unit_changed.connect(lambda _unit: self._budget_unit())
        window.results.tree_model.modelReset.connect(lambda: self._label(window))
        self.tabs.setCurrentIndex(self.tabs.addTab(window, tr("workspace_empty")))
        self._label(window)
        self.new_button.setEnabled(self.tabs.count() < MAX_TABS)
        self.operations.refresh(window)

    def restore_scan_preferences(self, options: tuple[ScanOptions, ...]) -> None:
        """Share imported process defaults while retaining each tab's independent checked flags."""
        self._scan_defaults = ScanDefaults(options[0].workers, options[0].exclude)
        for index, preferences in enumerate(options):
            self.tabs.widget(index).restore_scan_preferences(preferences, self._scan_defaults)

    def restart_arguments(self) -> list[str]:
        """Capture live tabs in visual order; restart performs fresh scans of their explicit roots."""
        windows = [self.tabs.widget(index) for index in range(self.tabs.count())
                   if not self.tabs.widget(index)._closing]
        scopes = tuple(window.capture_restart_scope() for window in windows)
        active = windows.index(self.current) if self.current in windows else 0
        return WorkspaceState(scopes, active, tuple(window.chosen_scan_options() for window in windows)).arguments()

    def add_tab(self, folder: str | None = None) -> MainWindow | None:
        """Create a separate result/worker owner, bounded to sixteen simultaneous tabs."""
        if self._closing or self._replacement is not None or self.tabs.count() >= MAX_TABS:
            return None
        window = MainWindow(self.settings, operations=self.operations)
        self._insert(window)
        if folder:
            window.start_scan(folder)
        return window

    def _label(self, window: MainWindow) -> None:
        index = self.tabs.indexOf(window)
        if index < 0:
            return
        path = window.path_edit.text()
        title = os.path.basename(os.path.normpath(path)) or path if path else tr("workspace_empty")
        scope = window.capture_scan_scope()
        if isinstance(scope, tuple):
            title = tr("multi_roots")
        self.tabs.setTabText(index, title.replace("&", "&&"))
        self.tabs.setTabToolTip(index, "\n".join(scope) if isinstance(scope, tuple) else path)
        self._refresh_template_impact()

    def _dock_status(self) -> None:
        """Move the budget counts into the active tab's status bar, the only one shown."""
        if not self.tabs.count():
            return
        bar = self.current.statusBar()
        for widget in (self.budget_label, self.budget_over, self.budget_unknown):
            if widget.parent() is not bar:
                bar.addPermanentWidget(widget)
        self._budget_status()

    def _activated(self, _index: int) -> None:
        self._dock_status()
        self._dock_controls()
        if self.tabs.count() and not self._closing and self._replacement is None:
            self.current._update_actions()
            self._budget_unit()
            self._refresh_home_reviews()
        self._refresh_template_impact()

    def _refresh_home_reviews(self) -> None:
        if (self._closing or self._replacement is not None or self.tabs.currentIndex() < 0
                or self.current.pages.currentIndex() != WELCOME_PAGE):
            return
        rows = []
        for window in self.operations.windows:
            if window._closing or window._worker is not None or window.results.outcome is None:
                continue
            summary = window.results.cleanup.proposal_summary
            root = window.results.outcome.result.root.path
            if root and summary and summary[0]:
                rows.append(OpenReview(id(window), root, *summary))
        active = sum(w._worker is not None and not w._closing for w in self.operations.windows)
        self.current.welcome.set_open_reviews(tuple(rows), active)

    def _show_tab_review(self, row: OpenReview) -> None:
        if self._closing or self._replacement is not None or self.operations.busy:
            return
        for window in self.operations.windows:
            if (id(window) == row.tab and not window._closing and window._worker is None
                    and window.results.outcome is not None and window.results.outcome.result.root.path == row.path):
                self.tabs.setCurrentWidget(window)
                window.results.highlights.cleanup_requested.emit()
                return
        self._refresh_home_reviews()

    def _budget_unit(self) -> None:
        if self._budget_dialog is not None and self.current is not None:
            self._budget_dialog.set_unit(self.current._unit)

    def close_tab(self, index: int) -> None:
        """Cancel only this tab; keep its ownership until its asynchronous shutdown completes.

        Closing the last tab leaves FileTree open on an empty start page (a fresh tab takes its place;
        an empty, idle one simply stays), unless *Close FileTree with its last tab* is on.
        """
        if self._closing or self._replacement is not None or not 0 <= index < self.tabs.count():
            return
        window = self.tabs.widget(index)
        if self.tabs.count() == 1:
            if read_flag(self.settings, CLOSE_WITH_LAST_TAB_KEY, False):
                self.close()
                return
            if _blank(window) or self.add_tab() is None:
                return
        window.close()

    def _remove_closed_tab(self, window: MainWindow) -> None:
        if self._closing:
            return
        index = self.tabs.indexOf(window)
        if index < 0 or not window._close_ready:
            return
        if self._corner_bar is window.menuBar():
            self._release_controls()  # the next active tab takes them; the last one must not destroy them
        self.tabs.removeTab(index)
        self._dock_controls()
        self.operations.windows.remove(window)
        self._refresh_home_reviews()
        self._refresh_template_impact()
        window.deleteLater()
        if self._replacement is not None:
            if not self.operations.windows:
                self._install_template()
            return
        self.new_button.setEnabled(True)
        self.operations.refresh(self.current)
        if self._services:
            self.current._updates.start()

    def capture_template_state(self) -> WorkspaceState:
        """Snapshot visual tab order, edited next inputs and transient scan choices."""
        windows = [self.tabs.widget(index) for index in range(self.tabs.count())]
        return WorkspaceState(tuple(window.capture_scan_scope() for window in windows),
                              self.tabs.currentIndex(), tuple(window.chosen_scan_options() for window in windows))

    def show_templates(self) -> None:
        """Preview metadata without changing current scans; replacement requires its explicit action."""
        if self._closing or self._replacement is not None or self.operations.busy or self._templates_dialog is not None:
            return
        try:
            dialog = WorkspaceTemplatesDialog(self.settings, self.capture_template_state(), self)
        except ValueError:
            QMessageBox.warning(self, tr("workspace_templates"), tr("templates_invalid"))
            return
        self._templates_dialog = dialog
        self._refresh_template_impact()
        dialog.replacement_requested.connect(self._refresh_template_impact)
        dialog.finished.connect(lambda result: self._templates_finished(dialog, result))
        dialog.open()

    def replacement_impact(self) -> ReplacementImpact:
        """Read live tab ownership, including queued scans, without inspecting the filesystem."""
        return ReplacementImpact(tuple(TabImpact(
            self.tabs.tabText(index).replace("&&", "&"), window.capture_scan_scope(),
            index == self.tabs.currentIndex(), window._worker is not None,
            window.results.outcome is not None,
        ) for index in range(self.tabs.count()) for window in (self.tabs.widget(index),)))

    def _refresh_template_impact(self) -> None:
        if self._templates_dialog is not None:
            self._templates_dialog.set_replacement_impact(self.replacement_impact())

    def show_budgets(self, selected_path: str = "", status_filter: BudgetFilter = "all") -> None:
        """Show one workspace manager; its rows are the persisted alert surface."""
        if self._closing:
            return
        if self._budget_dialog is not None:
            if selected_path:
                self._budget_dialog.select_path(selected_path)
            else:
                self._budget_dialog.set_filter(status_filter)
            return
        dialog = FolderBudgetDialog(self.budgets, self, selected_path=selected_path, unit=self.current._unit,
                                    status_filter=status_filter)
        self._budget_dialog = dialog
        dialog.finished.connect(lambda _result: self._budget_finished(dialog))
        dialog.open()

    def _budget_finished(self, dialog: FolderBudgetDialog) -> None:
        self._budget_dialog = None
        dialog.deleteLater()

    def _budget_status(self) -> None:
        self.budget_label.setText(tr("budget_save_error", reason=display_error(self.budgets.error))
                                 if self.budgets.error else "")
        self.budget_label.setToolTip(self.budget_label.text())
        over = sum(row.status == "over" for row in self.budgets.rows)
        unknown = sum(row.status in ("unknown", "waiting") for row in self.budgets.rows)
        for button in (self.budget_over, self.budget_unknown):
            button.setVisible(bool(self.budgets.rows))  # "0 over limit · 0 unknown" without budgets was noise
        for button, status, count in ((self.budget_over, "over", over), (self.budget_unknown, "unknown", unknown)):
            button.setAccessibleName(tr("budget_count_" + status, count=count))
            button.setProperty("short_count", f"{'!' if status == 'over' else '?'} {count}")
            button.setToolTip(tr("budget_filter_" + status))
        self._fit_counts()

    def _templates_finished(self, dialog: WorkspaceTemplatesDialog, result: int) -> None:
        state, report = dialog.chosen, dialog.report
        self._templates_dialog = None
        dialog.deleteLater()
        if result == QDialog.DialogCode.Accepted and state is not None and report is not None:
            self.replace_template(state, report)

    def replace_template(self, state: WorkspaceState, report: tuple[tuple[str, ...], ...]) -> bool:
        """Retire owned tabs asynchronously before installing checked, idle next-scan inputs."""
        if self._closing or self._replacement is not None or self.operations.busy:
            return False
        WorkspaceTemplate("replacement", state)
        if len(report) != len(state.tabs):
            raise ValueError("Incomplete workspace validation")
        for scope, issues in zip(state.tabs, report, strict=True):
            count = len(scope) if isinstance(scope, tuple) else int(scope is not None)
            if len(issues) != count or not all(isinstance(issue, str) for issue in issues):
                raise ValueError("Incomplete root validation")
        self._replacement, self._replacement_report = state, report
        self.tabs.setEnabled(False)
        self.new_action.setEnabled(False)
        self.close_action.setEnabled(False)
        self.templates_action.setEnabled(False)
        self.background.quiesce(wait=False)
        for window in tuple(self.operations.windows):
            window.close()
        return True

    def _install_template(self) -> None:
        after_threads(tuple(self.background.findChildren(QThread)), self._finish_install_template, self)

    def _finish_install_template(self) -> None:
        state, report = self._replacement, self._replacement_report
        if state is None or self._closing:
            return
        for scope, issues in zip(state.tabs, report, strict=True):
            window = MainWindow(self.settings, operations=self.operations)
            self._insert(window)
            roots = scope if isinstance(scope, tuple) else (scope,) if scope else ()
            errors = tuple(f"{root}: {reason}" for root, reason in zip(roots, issues, strict=True) if reason)
            window.prepare_scan_scope(scope, errors)
            self._label(window)
        if state.options is not None:
            self.restore_scan_preferences(state.options)
        self.tabs.setCurrentIndex(state.active)
        self._replacement = None
        self._replacement_report = ()
        self.tabs.setEnabled(True)
        self.new_action.setEnabled(True)
        self.close_action.setEnabled(True)
        self.templates_action.setEnabled(True)
        self.current._update_actions()
        if self._services:
            self.current._updates.start()

    def start_services(self) -> None:
        """Schedule application services only after the actual application has shown the workspace."""
        self._services = True
        self.current._updates.start()
        self.background.start()

    def retranslate(self) -> None:
        """Language is application-wide; translate every result tab and the workspace controls."""
        apply_language_font(current_language())
        self.templates_action.setText(tr("workspace_templates"))
        self.budget_action.setText(tr("budget_title"))
        self.new_action.setText(tr("workspace_new"))
        self.new_button.setAccessibleName(tr("workspace_new"))
        self.new_button.setToolTip(tr("workspace_new_tip"))
        for button in (self.templates_button, self.budget_button):
            button.setAccessibleName(button.text())
            button.setToolTip(button.text())
        self._fit_controls()
        self.close_action.setText(tr("workspace_close"))
        for window in self.operations.windows:
            window.retranslate()
            self._label(window)
        if self.tabs.count():
            self.setWindowTitle(self.current.windowTitle())
        self.background.retranslate()
        if self._budget_dialog is not None:
            self._budget_dialog.retranslate()
        self._budget_status()

    def quit_application(self) -> None:
        """Explicit Quit always exits, independently of the opt-in close-to-tray preference."""
        self._force_close = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Keep Qt events running while all owned tabs and background services retire."""
        if self._close_ready:
            super().closeEvent(event)
            return
        if self._closing:
            event.ignore()
            return
        if not self._force_close and self.background.can_hide:
            self.hide()
            event.ignore()
            return
        self._closing = True
        self._replacement = None
        for dialog in self.findChildren(ActivityDialog, options=Qt.FindChildOption.FindDirectChildrenOnly):
            dialog.reject()
        if self._templates_dialog is not None:
            self._templates_dialog.reject()
        if self._budget_dialog is not None:
            self._budget_dialog.reject()
        self.setEnabled(False)
        if self.tabs.count():
            self.current.statusBar().showMessage(tr("closing_workers"))
        self.background.shutdown(wait=False)
        for window in tuple(self.operations.windows):
            window.close()
        event.ignore()
        after_threads(tuple(self.findChildren(QThread)), lambda: QTimer.singleShot(0, self, self._finish_close), self)

    def _finish_close(self) -> None:
        if any(not window._close_ready for window in self.operations.windows):
            QTimer.singleShot(10, self, self._finish_close)
            return
        self.background.shutdown()
        self.settings.setValue("workspace_geometry", self.saveGeometry())
        self._close_ready = True
        hidden = not self.isVisible()
        self.close()
        if hidden:  # in the tray: closing a hidden window does not count as closing the last one, so nothing would end
            QApplication.quit()


def _blank(window: MainWindow) -> bool:
    """Whether a tab shows the empty start page with nothing typed, scanned or running."""
    return (window.pages.currentIndex() == WELCOME_PAGE and window.results.outcome is None
            and window._worker is None and not window.path_edit.text().strip())
