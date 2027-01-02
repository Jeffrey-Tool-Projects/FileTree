"""The main window: toolbar and menus around two pages (welcome, results; a scan fills the results live)."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QEvent, QObject, QPoint, QSettings, QSignalBlocker, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QLineEdit, QMainWindow, QMenu, QMessageBox, QStackedWidget, QWidget,
)

from je_file_tree.core.analysis import Summary
from je_file_tree.core.cleanup import CleanupGroup, DETAILS
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting, load_policy
from je_file_tree.core.copy_approval import CopyApproval
from je_file_tree.core.review_queue import ReviewPlan, Source
from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.formatting import (AUTO_UNIT, BINARY, DECIMAL, format_count, format_share, format_size,
                                         set_size_base)
from je_file_tree.core.hard_links import HardLinkPlan
from je_file_tree.core.node import Node, Outermost, folder_holding, outermost
from je_file_tree.core.operation_journal import JournalApproval, OperationJournal
from je_file_tree.core.operations import MoveResult, MoveSummary
from je_file_tree.core.permanent_delete import DeleteResult
from je_file_tree.core.protected import Protection, protected_places, protection_of
from je_file_tree.core.savings import Savings
from je_file_tree.core.system_files import ordinary_children, system_file
from je_file_tree.gui import elevation, file_actions, notices, shell_integration
from je_file_tree.gui.announce import announce
from je_file_tree.gui.bin_dialog import BinDialog
from je_file_tree.gui.bin_labels import BinLabels
from je_file_tree.gui.busy_notice import disabled_action, show_busy, show_notice
from je_file_tree.gui.trash_retry import TrashRetry
from je_file_tree.gui.operation_progress import OperationProgress
from je_file_tree.gui.change_watch import FollowChanges
from je_file_tree.gui.cleanup_review import CleanupReview
from je_file_tree.gui.clipboard_copy import copy_selected
from je_file_tree.gui.compression import CompressionDialog
from je_file_tree.gui.copy_dialog import CopyDialog
from je_file_tree.gui.duplicate_link_dialog import DuplicateLinksDialog
from je_file_tree.gui.entry_move_prompt import confirm_entry_move, name_answers
from je_file_tree.gui.entry_report import EntryReportDialog
from je_file_tree.gui.failed_dialog import FailedEntriesDialog
from je_file_tree.gui.folder_validation import FolderDrops
from je_file_tree.gui.elided_label import StatusLabel
from je_file_tree.gui.i18n import current_language, set_language, tr
from je_file_tree.gui.lazy_details import set_lazy_details
from je_file_tree.gui.live_refresh import LiveRefresh
from je_file_tree.gui.locale_font import apply_language_font
from je_file_tree.gui.namespace_dialog import NamespaceDialog
from je_file_tree.gui.organize_dialog import OrganizeDialog
from je_file_tree.gui.node_text import node_name
from je_file_tree.gui.operation_group import OperationGroup
from je_file_tree.gui.permanent_delete import (
    PermanentDeleteWorker,
    PermanentReportDialog,
    ReadOnlyChoice,
    confirm_permanent_delete,
    offers_read_only,
    permanent_question,
    refuse_managed,
    report_rows,
    report_summary,
)
from je_file_tree.gui.qt_translation import apply_qt_translation
from je_file_tree.gui.recent_actions import journal_folder
from je_file_tree.gui.recurring_review import RecurringReview
from je_file_tree.gui.results_view import CHART_TAB, ResultsView
from je_file_tree.gui.scan_preferences import ScanDefaults
from je_file_tree.gui.scan_worker import AnalyseWorker, CountWorker, ExportWorker, ScanWorker, wait_for
from je_file_tree.gui.scrolling_page import ScrollingPage
from je_file_tree.gui.shortcuts import WindowShortcuts
from je_file_tree.gui.skipped_dialog import SkippedEntriesDialog
from je_file_tree.gui.trash_undo import TrashUndo, report_restores
from je_file_tree.gui.trash_worker import TrashWorker
from je_file_tree.gui.undo_worker import UndoBatch
from je_file_tree.gui.welcome import WelcomePage
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.cleanup_hits import record_hits
from je_file_tree.gui.window_settings import (
    ASK_ADMIN_KEY,
    AUTO_CPU_KEY,
    LOW_MEMORY_KEY,
    CLEANUP_POLICY_KEY,
    CLOSE_WITH_LAST_TAB_KEY,
    MFT_SCAN_KEY,
    RESULTS_PAGE,
    SEARCHES_KEY,
    STATUS_TIMEOUT_MS,
    read_flag,
    saved_searches,
    saved_unit,
)
from je_file_tree.gui.task_sources import track_for
from je_file_tree.gui.worker_lifecycle import WorkerDialog, after_threads, queue_worker
from je_file_tree.gui.zip_dialog import ZipDialog
from je_file_tree.gui.window_dialogs import DialogActions
from je_file_tree.gui.window_exports import ExportActions
from je_file_tree.gui.window_menus import WindowMenus
from je_file_tree.gui.window_scans import ScanControls

_MAX_RECENT = 10
DECIMAL_UNITS_KEY = "decimal_units"  # count 1,000 bytes per KB, as macOS and WizTree's option do
_LISTED_NAMES = 8  # entries named in a Recycle Bin question; the rest are counted
_MAX_REFUSAL_NOTICE = 1024
# Actions that read or change the scanned entries wait for a running scan or source operation. They stay
# enabled meanwhile and, when used, say why they wait instead of doing nothing (gui.busy_notice).
_WAIT_FOR_SCAN = frozenset({
    "rescan", "rescan_selected", "rename", "open_csv", "volumes", "disks",
    "export_folders", "export_largest", "export_list", "export_json", "export_chart_png",
    "export_chart_svg", "print_view", "export_view_pdf", "export_report_html", "export_report_page",
    "export_report_xlsx", "export_report_inventory", "trash",
    "permanent_delete", "find", "compare", "special_files", "problem_files", "dev_tools", "live_compare",
    "git_history", "history",
    "recurring", "scan_presets", "projects", "programs", "leftovers", "virtual_disks", "file_times",
    "bins", "cleanup_policy", "media_distribution",
})
# These start a scan or a restart themselves, so only a running source operation makes them wait.
_WAIT_FOR_OPERATION = frozenset({"open", "multi_scan", "elevate"})
_CHART_SETTINGS = ("chart_mode", "treemap_levels", "treemap_colours", "tree_orientation")


@dataclass(frozen=True, slots=True)
class FolderContext:
    """A current loaded folder or the translation key explaining why none is available."""

    node: Node | None
    reason: str = ""


class _ScanClicks(QObject):
    """Disabled controls emit no clicked signal. Find the owning tab before explaining a blocked click."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (not isinstance(event, QMouseEvent) or event.type() != QEvent.Type.MouseButtonPress
                or event.button() != Qt.LeftButton or not isinstance(watched, QWidget)):
            return False
        action = disabled_action(watched, event)
        if not action:
            return False
        owner = watched
        while owner is not None and not isinstance(owner, MainWindow):
            if owner.isWindow() and not isinstance(owner, QMenu):
                return False
            owner = owner.parentWidget()
        if owner is None or not owner.scan_running or owner._closing:
            return False
        if isinstance(watched, QMenu):
            watched.close()
        results = owner.results
        if any(bar.isAncestorOf(watched) for bar in (results.contents.breadcrumbs, results.breadcrumbs,
                                                     results.scan_bar)):
            show_notice(owner, f"{action} · {tr('palette_unavailable')}", tr("templates_scanning"))
        else:
            show_busy(owner, action, scanning=True)
        return True


class MainWindow(ScanControls, ExportActions, DialogActions, WindowMenus, QMainWindow):
    """The FileTree window."""

    _retry: TrashRetry | None = None  # made on first use (``trash_retry``)

    shutdown_finished = Signal()
    scan_scope_changed = Signal()
    scan_activity_changed = Signal()
    size_unit_changed = Signal(str)

    def __init__(self, settings: QSettings | None = None, *, operations: OperationGroup | None = None) -> None:
        super().__init__()
        self._operations = operations
        self._close_all: Callable[[], object] | None = None
        self._background_settings: Callable[[], object] | None = None
        self._background_pause: Callable[..., tuple[QThread, ...]] | None = None
        self._recurring_show: Callable[[], object] | None = None
        self._language_changed: Callable[[], object] = self.retranslate
        self.settings = settings if settings is not None else QSettings()
        self._journal = OperationJournal(journal_folder())
        self._init_scan_state()
        self._init_operation_workers()
        # Read-only reports (``_reports``) open beside the window and serialize nothing.
        self._path_dialogs, self._settings_dialogs, self._reports = (set[QDialog](), set[WorkerDialog](),
                                                                     set[EntryReportDialog]())
        self._closing, self._close_waiting, self._close_ready = False, False, False
        self._analyser: AnalyseWorker | CountWorker | None = None
        self._analysers: set[AnalyseWorker | CountWorker] = set()
        self._exports: set[ExportWorker] = set()
        self._protected = protected_places()  # system and program folders: ask twice before moving them
        self._last_path, self._last_roots = "", ()
        self._unit = saved_unit(self.settings)
        self.welcome = WelcomePage(settings=self.settings)
        self.results = ResultsView(settings=self.settings)
        self._follow = FollowChanges(self)
        self._undo = TrashUndo(self)
        self._bin_labels = BinLabels(self)
        self._bin_labels.ready.connect(self._bin_metadata_ready)
        self._bin_labels.busy_changed.connect(lambda _busy: self._update_bin_buttons())
        # The stack is put in the window first and each page goes in once: every reparenting restyles the
        # whole moved subtree, and building bottom-up moved the results page three times per window
        # (2026-12-12: 54 test windows spent 4.3 s in setCentralWidget alone).
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(self.welcome)
        scrolled = ScrollingPage(self.results, self.pages)
        self.pages.addWidget(scrolled)
        self._live_timer = LiveRefresh(self.results.refresh_live, self)  # spaced by its cost (U-20261118-01)
        self.path_edit = QLineEdit()
        self._actions: dict[str, QAction] = {}
        self._menus: dict[str, QMenu] = {}
        self._unit_actions: dict[str, QAction] = {}
        self._language_actions: dict[str, QAction] = {}
        self._build_actions()
        self._build_menus()
        self._shortcuts = WindowShortcuts(self._actions, self.settings, self)
        self._build_toolbar()
        self._connect()
        self.setAcceptDrops(True)
        fit_window(self, 1240, 800)
        self._restore()
        self.retranslate()
        self._update_actions()
        self._restore_cleanup_policy()

    def _init_operation_workers(self) -> None:
        # Several removals may run together, on entries that do not overlap (``_already_removing``).
        self._trash_workers: list[TrashWorker] = []
        self._delete_workers: list[PermanentDeleteWorker] = []
        self.selection_status = StatusLabel(self)  # the selection, beside (not instead of) status messages
        self.statusBar().addWidget(self.selection_status, 1)
        self._progress = OperationProgress(self)  # a running move or delete, with its Stop button
        self._progress.stop_requested.connect(self.stop_operations)
        self.statusBar().addPermanentWidget(self._progress)
        self._unreported: list[Callable[[], object]] = []  # noticed while closing, shown before the window goes

    def _init_scan_state(self) -> None:
        app = QApplication.instance()
        if app.findChild(_ScanClicks, options=Qt.FindDirectChildrenOnly) is None:
            app.installEventFilter(_ScanClicks(app))
        self._budget_store = None
        self._budget_show = None
        self._prepared_scope: str | tuple[str, ...] | None = None
        self._has_prepared_scope = False
        self._prepared_errors: tuple[str, ...] = ()
        self._restart_arguments: Callable[[], list[str]] | None = None
        self._scan_defaults: ScanDefaults | None = None
        self._worker: ScanWorker | None = None
        self._home_target = ""
        self._scan_workers: set[ScanWorker] = set()
        self._pending_scan: ScanWorker | None = None
        self._folder_drops = FolderDrops(self)
        # Folders whose files an operation changed after they were scanned. They are read again when the
        # user asks (the notice above the results), or by themselves only while Follow changes is on.
        self._trash_rescans: list[Node] = []
        self._rescanning: tuple[Node, bool] | None = None  # the changed folder a refresh reads now; exact allocation
        self._exact_rescans: set[Node] = set()  # of those, the ones to read with per-file allocation
        self._refreshing = False  # the user asked for the changed folders: go through all of them

    def _record_cleanup_hits(self, keys: tuple[str, ...], observed: float) -> None:
        record_hits(self.settings, keys, observed)

    def _restore_cleanup_policy(self) -> None:
        self._cleanup_policy = CleanupPolicy()
        if self.settings.contains(CLEANUP_POLICY_KEY):
            try:
                self._cleanup_policy = load_policy(self.settings.value(CLEANUP_POLICY_KEY))
            except (ValueError, RecursionError):
                self._cleanup_policy = CleanupPolicy(tuple(RuleSetting(key, False, int(details.minimum_age))
                                                           for key, details in DETAILS.items()))
                self.statusBar().showMessage(tr("policy_saved_invalid"))
        self.results.cleanup.set_policy(self._cleanup_policy)
        self.results.ai.set_policy(self._cleanup_policy)
        self.results.git.set_policy(self._cleanup_policy)

    def quit_application(self) -> None:
        """Close the containing workspace, or this standalone integration window."""
        if self._close_all is None:
            self.close()
        else:
            self._close_all()

    def configure_background(self) -> None:
        """Open the owning workspace's explicit preferences; standalone integrations remain passive."""
        if self._background_settings is not None:
            self._background_settings()

    def show_recurring(self) -> None:
        """Open the workspace's dated observations, including before a foreground result exists."""
        if self._recurring_show is not None:
            self._recurring_show()

    @property
    def _trash_worker(self) -> TrashWorker | None:
        """The latest Recycle Bin move still running, or None."""
        return self._trash_workers[-1] if self._trash_workers else None

    @_trash_worker.setter
    def _trash_worker(self, worker: TrashWorker | None) -> None:
        self._trash_workers = [] if worker is None else [worker]

    @property
    def _delete_worker(self) -> PermanentDeleteWorker | None:
        """The latest permanent deletion still running, or None."""
        return self._delete_workers[-1] if self._delete_workers else None

    @_delete_worker.setter
    def _delete_worker(self, worker: PermanentDeleteWorker | None) -> None:
        self._delete_workers = [] if worker is None else [worker]

    @property
    def local_operation_busy(self) -> bool:
        """Whether this tab owns Trash, permanent deletion, restoration or a source-operation review."""
        return bool(self._trash_workers or self._delete_workers) or self.local_exclusive_busy

    @property
    def local_exclusive_busy(self) -> bool:
        """Whether this tab runs an operation that nothing may join: a restoration or an open review."""
        return self._undo.busy or bool(self._path_dialogs)

    @property
    def operation_busy(self) -> bool:
        """Serialize source mutations across this window and any result-tab peers."""
        return self.local_operation_busy or self._operations is not None and self._operations.busy

    @property
    def removal_blocked(self) -> bool:
        """Whether a new removal has to wait: a scan here, or a restoration or review in any tab.

        Other removals do not make it wait; only entries they are removing are refused (``_already_removing``).
        """
        peers = self._operations.windows if self._operations is not None else (self,)
        outcome = self.results.outcome
        # Counting hard links, a finished removal's plan reads the whole tree: one removal at a time then.
        counting = outcome is not None and outcome.result.hard_links is not None
        return (self._worker is not None or counting and bool(self._trash_workers or self._delete_workers)
                or any(window.local_exclusive_busy for window in (self, *peers)))

    def _resume_following(self) -> None:
        """Follow changes again once this tab's last removal has ended."""
        if not self._trash_workers and not self._delete_workers:
            self._follow.resume()

    def removing_paths(self) -> list[str]:
        """The entries this tab's running removals are removing, as compared paths."""
        workers = (*self._trash_workers, *self._delete_workers)
        return [os.path.normcase(node.path) for worker in workers for node in worker.nodes if node.path]

    def pending_source_workers(self) -> tuple[QThread, ...]:
        """Quiesce native readers without joining on the GUI thread; queued operations wait for them."""
        windows = ((self,) if self._operations is None or not self.operation_busy
                   else tuple(self._operations.windows))
        readers = tuple(worker for window in windows if not window._closing
                        for worker in window._quiesce_source_readers())
        return (*readers, *self.findChildren(QThread))

    def _quiesce_source_readers(self) -> tuple[QThread, ...]:
        background = self._background_pause(wait=False) if self._background_pause is not None else ()
        following = self._follow.quiesce(wait=False)
        self.results.search.contents.stop()  # an operation would wait for every file it still has to read
        return (*background, *following)

    # --- scanning ---------------------------------------------------------

    # --- entry actions ----------------------------------------------------

    def show_menu_for(self, node: Node, picked: Sequence[Node], point: QPoint, *, chart: bool = False) -> None:
        """Pop up the menu of things to do with ``node``; its *Move to Recycle Bin* takes all of ``picked``."""
        if node.path is None:
            self._show_in_chart(node)
            return
        menu = QMenu(self)
        if len(picked) > 1:
            source = self.results.menu_source
            if source is not None:
                menu.addAction(tr("interface_copy_rows")).triggered.connect(lambda: copy_selected(source))
        else:
            self._add_single_entries(menu, node)
        self._add_search_location_entry(menu, picked)
        virtual = self.results.outcome is not None and self.results.outcome.result.root.path is None
        movable = [] if virtual else [entry for entry in _movable(picked) if system_file(entry.path) is None]
        if movable:
            menu.addSeparator()
            if self._worker is None and not self.operation_busy:
                self._add_move_entries(menu, picked, movable)
                self._add_queue_entry(menu, movable)
            text = tr("action_trash") if len(movable) == 1 else tr("action_trash_many",
                                                                    count=format_count(len(movable)))
            review = self.results.in_suggestions()
            menu.addAction(text).triggered.connect(lambda: self.move_to_trash(movable, review=review))
            if not self.results.in_suggestions():  # never from FileTree's Clean up or duplicate suggestions
                text = tr("permanent_delete") if len(movable) == 1 else tr("permanent_menu_many",
                                                                            count=format_count(len(movable)))
                menu.addAction(text).triggered.connect(lambda: self.delete_permanently(movable))
        if chart:
            menu.addSeparator()
            for key in ("export_chart_png", "export_chart_svg"):
                menu.addAction(self._actions[key])
        menu.exec(point)
        menu.deleteLater()

    def _add_search_location_entry(self, menu: QMenu, picked: Sequence[Node]) -> None:
        view = self.results.menu_source
        if view is None or view.model() is not self.results.search_table.model():
            return
        paths = self.results.search.contents.match_locations(picked)
        if paths:
            menu.addAction(tr("contents_copy_locations")).triggered.connect(
                lambda: file_actions.copy_path("\n".join(f"{path}:{line}" for path, line in paths)))
            self.results.search.export_all.add_line_action(menu)

    def _queue_compared(self, nodes: list[Node]) -> None:
        """Copies sent from the comparison window; the queue rechecks them against the verified groups."""
        if self.results.duplicates.verified_groups:
            self.review_queue.add(nodes, Source.DUPLICATES)

    def _add_queue_entry(self, menu: QMenu, nodes: list[Node]) -> None:
        view = self.results.menu_source
        cleanup = self.results.cleanup
        if view is cleanup.view and cleanup.model.nodes_available and not cleanup.busy:
            menu.addAction(tr("queue_add")).triggered.connect(lambda: self.review_queue.add(nodes, Source.CLEANUP))
        elif view is self.results.duplicates.view and self.results.duplicates.verified_groups:
            menu.addAction(tr("queue_add")).triggered.connect(
                lambda: self.review_queue.add(nodes, Source.DUPLICATES))

    def _add_single_entries(self, menu: QMenu, node: Node) -> None:
        path = node.path  # as it is now: a refresh while the menu is open can detach the node, and its path with it
        entries: list[tuple[str, Callable[[], object]]] = [
            ("menu_open_item", lambda: file_actions.open_path(path)),
            ("menu_reveal", lambda: file_actions.reveal_in_file_manager(path)),
            ("menu_copy_path", lambda: file_actions.copy_path(path)),
        ]
        if shell_integration.supported():
            entries.append(("menu_properties", lambda: self.show_properties(path)))
        if self.results.archives.busy(node):
            entries.append(("archive_stop", lambda: self.results.archives.stop(node)))
        if node.is_dir and not node.is_link:
            entries.append(("menu_show_chart", lambda: self._show_in_chart(node)))
            if self.results.menu_source is self.results.tree and node.children:
                entries.append(("menu_expand_below", lambda: self.expand_folder(node)))
            entries.append(("menu_rescan_here", lambda: self._explain_busy(tr("menu_rescan_here"))
                            or self.rescan_folder(node)))
            entries.append(("menu_scan_here", lambda: self.start_scan(path)))
            if (elevation.supported() and self._worker is None and not self.operation_busy
                    and self.results.outcome is not None and self.results.outcome.result.root.path is not None):
                entries.append(("menu_compression", lambda: self.show_compression(node)))
        for key, handler in entries:
            menu.addAction(tr(key)).triggered.connect(handler)

    def _add_move_entries(self, menu: QMenu, picked: Sequence[Node], movable: Sequence[Node]) -> None:
        menu.addAction(tr("menu_move_folder")).triggered.connect(lambda: self.show_namespace(picked))
        menu.addAction(tr("batch_copy")).triggered.connect(lambda: self.show_copy(picked, copy_only=True))
        menu.addAction(tr("menu_rename")).triggered.connect(lambda: self.show_namespace(picked, rename=True))
        menu.addAction(tr("menu_organize")).triggered.connect(lambda: self.show_namespace(picked, organize=True))
        if any(entry.is_dir and not entry.is_link for entry in movable):
            menu.addAction(tr("menu_move_drive")).triggered.connect(lambda: self.show_copy(picked))
        if len(movable) == 1 and movable[0].is_dir and not movable[0].is_link:
            menu.addAction(tr("menu_zip")).triggered.connect(lambda: self.show_zip(movable[0]))

    def show_properties(self, path: str) -> None:
        """Open the selected entry's Windows Properties, reporting shell failures."""
        if not shell_integration.show_properties(path, int(self.winId())):
            QMessageBox.warning(self, tr("menu_properties"), tr("properties_failed", path=path))

    def show_namespace(self, nodes: Sequence[Node], *, rename: bool = False, organize: bool = False) -> None:
        """Review real selected entries; join operations and refresh the current affected scan scope."""
        outcome = self.results.outcome
        if (outcome is None or self._path_dialogs or self._worker is not None or self.operation_busy
                or not nodes
                or any(node.parent is None or not node.is_in(outcome.result.root) for node in nodes)):
            return
        root = outcome.result.root
        if root.path is None:
            return
        dialog = (OrganizeDialog(root, nodes, self._unit, self, self.settings) if organize
                  else NamespaceDialog(root, nodes, self._unit, self, rename=rename))
        self._undo.expire()
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
            QTimer.singleShot(0, self._rescan_after_trash)
        if not self._closing and dialog.changed and self.results.outcome is outcome:
            self._drop_analysis()
            self.results.clear_capacity()
            self._bin_labels.refresh()
            self._mark_changed([root])

    def show_zip(self, node: Node) -> None:
        """Archive one folder; moving the original goes through the ordinary Recycle Bin questions."""
        outcome = self.results.outcome
        if (outcome is None or self._path_dialogs or self._worker is not None or self.operation_busy
                or node.parent is None or not node.is_in(outcome.result.root) or outcome.result.root.path is None):
            return
        target, _ = QFileDialog.getSaveFileName(self, tr("zip_title"), f"{node.path}.zip", tr("zip_filter"),
                                                options=QFileDialog.Option.DontConfirmOverwrite)
        if not target:
            return
        dialog = ZipDialog(outcome.result.root, node, target, self._unit, self)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
        if self._closing or self.results.outcome is not outcome:
            return
        if dialog.move_requested and (dialog.proof is None or not dialog.proof.unchanged()):
            QMessageBox.warning(self, tr("zip_title"), tr("zip_lost"))
        elif dialog.move_requested:
            self.move_to_trash([node])
        holder = folder_holding(outcome.result.root, target) if dialog.proof is not None else None
        if holder is not None:  # last: with Follow changes on, this reads the folder again
            self._mark_changed([holder])

    def show_copy(self, nodes: Sequence[Node], *, copy_only: bool = False) -> None:
        """Review copied folders, join the copy worker, then use ordinary protected-folder Trash approval."""
        outcome = self.results.outcome
        if (outcome is None or self._path_dialogs or self._worker is not None or self.operation_busy
                or not nodes
                or any(node.parent is None or not node.is_in(outcome.result.root) for node in nodes)):
            return
        root = outcome.result.root
        if root.path is None:
            return
        dialog = (CopyDialog(root, nodes, self._unit, self, copy_only=True) if copy_only
                  else CopyDialog(root, nodes, self._unit, self))
        self._undo.expire()
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
            QTimer.singleShot(0, self._rescan_after_trash)
        if self._closing or not dialog.changed or self.results.outcome is not outcome:
            return
        self._drop_analysis()
        self.results.clear_capacity()
        self._bin_labels.refresh()
        if not copy_only and dialog.finish_requested and dialog.approval is not None:
            self.move_to_trash([proof.item.node for proof in dialog.approval.proofs], copies=dialog.approval)
        self._mark_changed([root])

    def show_duplicate_links(self, groups: Sequence[DuplicateGroup]) -> None:
        """Serialize reviewed exact-file linking and rebuild the full root after any attempted operation."""
        outcome = self.results.outcome
        panel = self.results.duplicates
        if (outcome is None or self._worker is not None or self.operation_busy or not groups
                or any(group not in panel.link_groups for group in groups)):
            return
        root = outcome.result.root
        if root.path is None:
            return
        if any(group.kept is None or any(not node.is_in(root) for node in group.files) for group in groups):
            return
        panel.stop()
        self._undo.expire()
        dialog = DuplicateLinksDialog(root, groups, self._journal, self)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
            QTimer.singleShot(0, self._rescan_after_trash)
        if not self._closing and dialog.changed and self.results.outcome is outcome:
            self._drop_analysis()
            self.results.clear_capacity()
            self._bin_labels.refresh()
            self._mark_changed([root])

    def show_compression(self, node: Node) -> None:
        """Review/confirm scoped native operations, then rescan with per-file allocation if attempted."""
        outcome = self.results.outcome
        if (not elevation.supported() or self._worker is not None or self.operation_busy
                or outcome is None or outcome.result.root.path is None or not node.is_dir or node.is_link
                or not node.is_in(outcome.result.root)):
            return
        dialog = CompressionDialog(node, self._unit, self, partial=outcome.partial)
        dialog.selected.connect(self.results.select_node)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
        if dialog.changed:
            self._mark_changed([node], exact=True)

    def _without_managed(self, nodes: list[Node]) -> list[Node]:
        # 10k managed refusals: the old full warning label took 5.14 s to display.
        allowed, blocked = _partition_managed(nodes)
        if blocked:
            self._show_skipped([(node, "system_managed") for node in blocked])
        return allowed

    def _show_skipped(self, skipped: Sequence[tuple[Node, str]]) -> None:
        """Keep small notices familiar; show every large refusal in a lazy read-only table."""
        if len(skipped) <= _LISTED_NAMES:
            lines = "\n".join(f"{node.path}: {tr(f'trash_skip_{reason}')}" for node, reason in skipped)
            text = tr("trash_skipped", names=lines)
            if len(text) <= _MAX_REFUSAL_NOTICE and "<" not in text and ">" not in text:
                notices.warn(self, tr("result_skipped_title"), text)  # a result, named as one (UI plan #308)
                return
        self._show_entry_report(SkippedEntriesDialog(skipped, self))

    def _show_entry_report(self, dialog: EntryReportDialog) -> None:
        """Open a complete read-only report beside the window, owned until the user closes it.

        It asks nothing and approves nothing, so the window and its actions stay usable meanwhile; an
        open report is only shut down with the window (its clipboard capture is canceled).
        """
        self._reports.add(dialog)

        def closed(_result: int = 0) -> None:
            if dialog in self._reports:
                self._reports.discard(dialog)
                dialog.deleteLater()

        dialog.finished.connect(closed)
        if not notices.present(dialog):  # shown modally: it has been closed already
            closed()

    def move_to_trash(self, nodes: Sequence[Node], *, copies: CopyApproval | None = None,  # noqa: PLR0913
                      proposal: RecurringReview | None = None, staged: ReviewPlan | None = None,
                      review: bool = False) -> None:
        """Ask once, then move ``nodes`` to the Recycle Bin / Trash and take them out of the results.

        An entry inside another of ``nodes`` goes along with its folder; the scanned folder itself is
        never moved. Entries the system refuses to move stay, and are named in a warning.
        """
        chosen = _movable(nodes)
        root = self.results.tree_model.root
        if (not chosen or root is None or root.path is None
                or self._already_removing(chosen)  # the same entries again: say so, nothing else
                or self._explain_busy(tr("action_trash"), removal=True)  # a scan or restoration runs: say so
                or self.removal_blocked
                or copies is not None and not copies.matches(root, chosen)
                or proposal is not None and (not proposal.matches(root, chosen)
                                            or not self._proposal_current(proposal))):
            return
        chosen = self._without_managed(chosen)
        if self._closing:
            return
        reasons = self.results.cleanup.reasons_for(chosen) if proposal is None else proposal.reasons
        reviewed: list[Savings] = []
        # Several entries a suggestion tool chose (``review``) get the same review table as rule matches: a
        # Yes/No naming at most 8 of them was the lightest look for the riskiest picks (UI review, U-20261219-09).
        if chosen and (reasons or staged is not None or review and len(chosen) > 1):
            chosen = self._review_cleanup(chosen, reasons, root, reviewed, staged, picked=review)
        if not chosen or proposal is not None and not self._proposal_current(proposal):
            return
        approvals = {node: protection_of(node.path, self._protected) for node in chosen}
        if not self._confirm_protected(chosen):
            return
        answer = self._confirm_copy_trash(chosen, copies) if copies is not None else confirm_entry_move(
            self, tr("trash_confirm_title"), self._trash_question(chosen))
        if answer != QMessageBox.StandardButton.Yes or proposal is not None and not self._proposal_current(proposal):
            return
        stale = staged is not None and not self.review_queue.matches(staged, chosen)
        if stale or self.removal_blocked or self.results.tree_model.root is not root:
            self._show_skipped([(node, "queue_stale" if stale else "outside") for node in chosen])
            return
        if not self._already_removing(chosen):  # another removal of these may have started meanwhile
            audit = self._review_audit(chosen, reasons, staged)
            self._start_trash(root, chosen, approvals, audit, copies, proposal, reviewed[0] if reviewed else None)

    def _review_audit(self, chosen: list[Node], reasons: dict[Node, CleanupGroup],
                      staged: ReviewPlan | None) -> JournalApproval:
        explanations = {node: f"cleanup:{reasons[node].key}" for node in chosen if node in reasons}
        origins = {node: tuple(sorted(staged.sources[node])) for node in chosen} if staged else {}
        return JournalApproval(self._journal, explanations, origins)

    def _start_trash(self, root: Node, chosen: list[Node], approvals: dict[Node, Protection | None],
                     audit: JournalApproval, copies: CopyApproval | None,
                     proposal: RecurringReview | None, estimate: Savings | None) -> None:
        """Start the approved Recycle Bin move of ``chosen``, beside any other removal running."""
        if self.results.duplicates.running:
            self.results.duplicates.stop()
        decisions = self.results.duplicates.decisions_for(chosen)
        # 20k captured duplicate members: repeated selected-list searches took 1.55 s.
        selected = set(chosen)
        audit.reasons.update((node, "duplicates") for group in decisions for node in group.files if node in selected)
        worker = TrashWorker(root, chosen, self._protected, approvals, self, decisions=decisions, audit=audit)
        worker.whole_similar = self.results.duplicates.whole_similar_groups(chosen)
        worker.reviewed_estimate = estimate
        if self.results.outcome is not None:
            worker.summary_now = self.results.outcome.now
        worker.proposal_context = proposal.report.context if proposal is not None else None
        worker.proposal_check = (lambda: proposal.store.status(proposal.report)) if proposal is not None else None
        if copies is not None:
            worker.copy_approval = CopyApproval(tuple(proof for proof in copies.proofs if proof.item.node in selected),
                                                copies.redirect)
        self._undo.expire()
        worker.allow_undo = True
        worker.done.connect(lambda result: after_threads((worker,), lambda: self._trash_finished(result, worker),
                                                         self))
        worker.progressed.connect(lambda count: worker in self._trash_workers and self._progress.move(worker, count))
        beside = (*self._trash_workers, *self._delete_workers)
        self._trash_workers.append(worker)
        track_for(self, worker, tr("action_trash"), target=format_count(len(chosen)))
        self._update_actions()  # the results stay usable; actions that would change them wait
        self.statusBar().showMessage(tr("trash_running"))
        self._progress.track(worker, "operation_trash_progress", len(chosen))
        queue_worker(worker, lambda: not self._closing and worker in self._trash_workers
                     and not worker._cancel.is_set(), self, lambda: self._discard_trash(worker), alongside=beside)

    @property
    def trash_retry(self) -> TrashRetry:
        """Rescans and asks again for entries a Recycle Bin move kept because they changed (made on first use)."""
        if self._retry is None:
            self._retry = TrashRetry(self)
        return self._retry

    def _close_reports(self, *, wait: bool) -> None:
        """Closing: cancel the open reports' clipboard capture and close them."""
        for report in tuple(self._reports):
            report.shutdown(wait=wait)
            report.close()

    def _already_removing(self, chosen: Sequence[Node]) -> bool:
        """Whether some of ``chosen`` are being moved or deleted right now; if so, say so and do nothing.

        Asking to remove entries a running batch is already removing (pressing Delete twice, say) used to
        look like a hang. Nothing is queued: the running batch removes them, and its report follows.
        """
        peers = self._operations.windows if self._operations is not None else (self,)
        running = [path for window in {self, *peers} for path in window.removing_paths()]
        if not running:
            return False
        again = [node for node in chosen if node.path and _overlaps(os.path.normcase(node.path), running)]
        if not again:
            return False
        show_notice(self, tr("remove_already_running", count=format_count(len(again))), tr("trash_confirm_title"))
        return True

    def _discard_trash(self, worker: TrashWorker) -> None:
        if worker in self._trash_workers and not self._closing:
            worker.result = MoveResult()
            self._trash_finished(worker.result, worker)

    def delete_permanently(self, nodes: Sequence[Node]) -> None:
        """Ask, every time, then permanently delete exactly the approved ``nodes``: the only way in.

        Windows-managed entries are refused before any question. System and program folders get the
        protected-folder question first; then one question, No by default, names the entries, their
        count and size and says it cannot be undone. A declined or closed question deletes nothing.
        The worker removes only the approved entries and what the scan recorded inside approved
        folders, rechecking each against its scan record; no setting or batch skips the question.
        """
        chosen = _movable(nodes)
        root = self.results.tree_model.root
        if (not chosen or root is None or root.path is None
                or self._already_removing(chosen)  # the same entries again: say so, nothing else
                or self._explain_busy(tr("permanent_delete"), removal=True)  # a scan or restoration runs: say so
                or self.removal_blocked or self._closing):
            return
        managed = {node for node in chosen if system_file(node.path) is not None}
        if managed:
            refuse_managed(self, [node for node in chosen if node in managed])
            chosen = [node for node in chosen if node not in managed]
        if not chosen or self._closing:
            return
        approvals = {node: protection_of(node.path, self._protected) for node in chosen}
        if not self._confirm_protected(chosen, "permanent_protected_question"):
            return
        read_only = ReadOnlyChoice(offers_read_only(chosen))  # never ticked beforehand
        answer = confirm_permanent_delete(self, tr("permanent_title"), permanent_question(chosen, self._unit),
                                          read_only)
        if answer != QMessageBox.StandardButton.Yes or self._closing:
            return
        if self.removal_blocked or self.results.tree_model.root is not root:
            self._show_entry_report(PermanentReportDialog([(node.path, tr("permanent_skip_outside"))
                                                           for node in chosen], tr("permanent_title"), self))
            return
        if self._already_removing(chosen):  # started while the question was open
            return
        if self.results.duplicates.running:
            self.results.duplicates.stop()
        worker = PermanentDeleteWorker(root, chosen, self._protected, approvals, self._journal, self)
        worker.read_only = read_only.allowed
        if self.results.outcome is not None:
            worker.summary_now = self.results.outcome.now
        self._undo.expire()
        worker.progressed.connect(lambda count: worker in self._delete_workers and not self._closing
                                  and self._delete_progressed(worker, count))
        worker.done.connect(lambda result: after_threads((worker,), lambda: self._delete_finished(worker, result),
                                                         self))
        beside = (*self._trash_workers, *self._delete_workers)
        self._delete_workers.append(worker)
        track_for(self, worker, tr("task_delete_permanently"), target=format_count(len(chosen)), irreversible=True)
        self._update_actions()  # the results stay usable; actions that would change them wait
        self.statusBar().showMessage(tr("permanent_running", count=format_count(0)))
        self._progress.track(worker, "operation_delete_progress", sum(_entries(node) for node in chosen))
        queue_worker(worker, lambda: not self._closing and worker in self._delete_workers and not worker.cancelled,
                     self, lambda: self._discard_delete(worker), alongside=beside)

    def _delete_progressed(self, worker: PermanentDeleteWorker, count: int) -> None:
        self.statusBar().showMessage(tr("permanent_running", count=format_count(count)))
        self._progress.move(worker, count)

    def _stop_delete(self, *, wait: bool) -> None:
        """Closing: stop each deletion after the entry being removed; with ``wait``, until it has ended."""
        for worker in tuple(self._delete_workers):
            worker.cancel(discard_results=True)
            if not wait:
                continue
            wait_for(worker)
            self._delete_workers.remove(worker)
            result = worker.result
            if result is not None:
                self._unreported.append(lambda worker=worker, result=result: self._report_delete(worker, result))

    def _report_delete(self, worker: PermanentDeleteWorker, result: DeleteResult) -> None:
        """Every refusal, failure and unrecorded outcome stays visible."""
        rows = report_rows(result)
        if rows:
            self._show_entry_report(PermanentReportDialog(rows, report_summary(result, self._unit), self))
        if worker.journal_errors:
            notices.warn(self, tr("action_recent_actions"),
                         tr("journal_write_failed", reason="\n".join(worker.journal_errors)))

    def _discard_delete(self, worker: PermanentDeleteWorker) -> None:
        """A batch stopped before it started deleted nothing; report every entry as left in place."""
        if worker in self._delete_workers and not self._closing:
            self._delete_finished(worker, DeleteResult(refused=[(node.path, "cancelled") for node in worker.nodes]))

    def _delete_finished(self, worker: PermanentDeleteWorker, result: DeleteResult) -> None:
        """Show what happened (every refusal and failure stays visible) and take the removals out of the results."""
        if worker not in self._delete_workers:
            return
        worker.deleteLater()
        self._delete_workers.remove(worker)
        self._progress.end(worker)
        self.refresh_bin_labels()
        if self._closing:
            self._unreported.append(lambda: self._report_delete(worker, result))
            return
        self.results.setEnabled(True)
        self._update_actions()
        changed = [*result.parents, *result.kept]  # captured before the removals leave the tree
        shown = False  # whether the results already show everything this batch did
        if result.removed and self._drop_removed(result.removed, worker.removed_summary, worker.counted_plan):
            shown = not (result.failed or result.refused or result.kept)
        self._report_delete(worker, result)
        self.statusBar().showMessage(report_summary(result, self._unit), STATUS_TIMEOUT_MS)
        announce(self, report_summary(result, self._unit))
        self._update_actions()
        self._resume_following()  # the results show the removals; anything else is offered just below
        self._tell_peers(changed)
        if not shown:
            self._mark_changed(result.parents)

    def _drop_removed(self, nodes: Sequence[Node], removed: Summary | None, counted: HardLinkPlan | None) -> bool:
        """Take moved or deleted entries out of the results in place; False when only a rescan can show it.

        A scan counting hard links needs the worker's plan too: a name left alone of its group counts in
        full again. Its counted chart categories then follow from a summary on a worker.
        """
        self._drop_analysis()
        outcome = self.results.outcome
        counting = outcome is not None and outcome.result.hard_links is not None
        if outcome is None or removed is None or removed.now != outcome.now or (counting and counted is None):
            return False
        self.results.forget(nodes, removed=removed, counted=counted if counting else None)
        if counting:
            self._start_analysis(outcome.result.root, with_capacity=False)
        return True

    def _tell_peers(self, folders: Iterable[Node]) -> None:
        """After a Trash move, permanent delete or Undo here, other tabs offer only the folders it changed.

        Their readers were stopped for the operation like this tab's; without this each tab following
        changes read its whole root again afterwards, and a tab not following showed old sizes silently.
        """
        self._tell_peers_of({path for folder in folders if (path := folder.path) is not None})

    def _tell_peers_of(self, paths: Iterable[str]) -> None:
        """The same for folders known by their paths, whether or not this tab shows them."""
        if self._operations is None:
            return
        for window in self._operations.windows:
            if window is not self and not window._closing:
                window._changed_elsewhere(paths)

    def _changed_elsewhere(self, paths: Iterable[str]) -> None:
        """Another tab changed entries in the folders ``paths``: follow on, and offer the folders here."""
        self._resume_following()
        outcome = self.results.outcome
        if outcome is None:
            return
        found = [folder for path in paths if (folder := folder_holding(outcome.result.root, path)) is not None]
        if found:
            self._mark_changed(found)

    def _proposal_current(self, proposal: RecurringReview) -> bool:
        status = proposal.check()
        if status is None:
            return True
        QMessageBox.warning(self, tr("action_recurring"), tr("recurring_refused",
                            status=tr("recurring_status_" + status)))
        return False

    def _confirm_copy_trash(self, nodes: list[Node], copies: CopyApproval) -> QMessageBox.StandardButton:
        selected = set(nodes)
        question = QMessageBox(QMessageBox.Icon.Question, tr("trash_confirm_title"), "",
                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        question.setTextFormat(Qt.TextFormat.PlainText)
        question.setText(self._trash_question(nodes) + "\n\n" + tr("copy_trash_confirm")
                         + ("\n\n" + tr("copy_redirect") if copies.redirect else ""))
        items = [proof.item for proof in copies.proofs if proof.item.node in selected]
        if items:
            set_lazy_details(question, lambda: "\n\n".join(f"{item.source}\n→ {item.destination}" for item in items))
        name_answers(question, tr("action_trash"), reversible=False)  # the originals of a verified copy
        return question.exec()

    def _review_cleanup(self, nodes: list[Node], reasons: dict[Node, CleanupGroup], root: Node,  # noqa: PLR0913
                        reviewed: list[Savings], staged: ReviewPlan | None = None, *, picked: bool = False
                        ) -> list[Node]:
        # ``nodes`` came from ``_movable`` and the managed-path filter: already outermost. Entries the user
        # picked in a tool or queued on purpose open checked (manual-review rules stay unchecked); before,
        # the queue opened with nothing checked and had to be chosen again (UI review, U-20261219-09).
        dialog = CleanupReview(Outermost(nodes), reasons, self._protected, self._unit, root, self,
                               precheck=picked or staged is not None or self.results.cleanup.allow_precheck)
        if staged is not None:
            dialog.show_queue(staged, self.review_queue.remove)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return []
            if dialog.estimate is not None:
                reviewed.append(dialog.estimate)
            return dialog.selected_nodes()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()

    def _trash_finished(self, result: MoveResult, worker: TrashWorker | None = None) -> None:
        self.review_queue.remove(result.moved)
        worker = worker if worker is not None else self._trash_worker
        if worker is not None:
            worker.deleteLater()
            if worker in self._trash_workers:
                self._trash_workers.remove(worker)
            self._progress.end(worker)
        if not self._trash_workers and not self._delete_workers:
            self._progress.finish()
        self.refresh_bin_labels()
        if self._closing:
            self._unreported.append(lambda: self._report_trash(result))
            return
        self.results.setEnabled(True)
        self._update_actions()
        moved, failed = result.moved, result.failed
        summary = result.summary or MoveSummary(len(moved), len(result.skipped), len(failed),
                                               sum(node.size for node in moved),
                                               journal_errors=len(result.journal_errors),
                                               copy_errors=len(result.copy_errors))
        moved_size = format_size(summary.moved_bytes, self._unit)
        outcome = self.results.outcome
        self.results.completion.show_summary(summary, outcome.result.root if outcome is not None else None,
                                             outcome.capacity if outcome is not None else None,
                                             estimate=worker.reviewed_estimate if worker is not None else None,
                                             observation=worker.observation if worker is not None else None,
                                             failed=failed)
        changed = [*(node.parent for node in moved if node.parent is not None), *result.parents]
        shown = False  # whether the results already show everything this batch did
        if moved and self._drop_removed(moved, worker.removed_summary if worker is not None else None,
                                        worker.counted_plan if worker is not None else None):
            shown = not (failed or result.skipped or result.copy_errors)
        self._report_trash(result, skipped=True)
        done = tr("trash_batch_done", moved=format_count(len(moved)), skipped=format_count(len(result.skipped)),
                  failed=format_count(len(failed)), size=moved_size)
        unavailable = self._undo.offer(worker)
        self.statusBar().showMessage(done + ("\n" + unavailable if unavailable else ""), STATUS_TIMEOUT_MS)
        announce(self, done)
        self._update_actions()
        self._resume_following()  # the results show the moves; anything else is offered just below
        self._tell_peers(changed)
        if not shown:
            self._mark_changed(result.parents)

    def _report_trash(self, result: MoveResult | None, *, skipped: bool = False) -> None:
        """Failed moves, unrecorded outcomes and copies that could not be finished."""
        if result is None:
            return
        self._show_failed(result)
        changed = [node for node, reason in result.skipped if reason == "changed"]
        others = [(node, reason) for node, reason in result.skipped if reason != "changed"]
        if skipped and others:
            self._show_skipped(others)
        if skipped and changed:
            self.trash_retry.offer(changed)  # they changed since the scan: rescan and ask again, if wanted
        if result.journal_errors:
            notices.warn(self, tr("action_recent_actions"),
                         tr("journal_write_failed", reason="\n".join(result.journal_errors)))
        self._report_copy_errors(result)

    def _show_failed(self, result: MoveResult) -> None:
        """Keep brief warnings; retain all large/limited diagnostic details in a lazy report."""
        failed = result.failed
        if not failed:
            return
        reports = (result.holders.get(node) for node in failed)
        brief = len(failed) <= _LISTED_NAMES and all(
            report is None or (not report.error and len(report.holders) <= _LISTED_NAMES) for report in reports)
        if brief:
            message = (tr("trash_failed", name=failed[0].name) if len(failed) == 1 else
                       tr("trash_failed_many", count=format_count(len(failed)), names=self._name_lines(failed)))
            text = message + self._holder_lines(result)
            if len(text) <= _MAX_REFUSAL_NOTICE and "<" not in text and ">" not in text:
                notices.warn(self, tr("result_not_moved_title"), text)
                return
        # 1k failures: the old 431k-character label took 2.10 s and omitted query errors.
        self._show_entry_report(FailedEntriesDialog(failed, result.holders, self))

    def _report_copy_errors(self, result: MoveResult | None) -> None:
        if result is not None and result.copy_errors:
            report = QMessageBox(QMessageBox.Icon.Warning, tr("menu_move_drive"), "",
                                 QMessageBox.StandardButton.Ok, self)
            report.setTextFormat(Qt.TextFormat.PlainText)
            report.setText(tr("copy_errors"))
            errors = list(result.copy_errors)
            set_lazy_details(report, lambda: "\n\n".join(
                tr("copy_" + phase + "_failed", source=source, destination=destination, reason=reason)
                for source, destination, phase, reason in errors))
            report.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            notices.present(report)

    def _holder_lines(self, result: MoveResult) -> str:
        lines = []
        for node, report in result.holders.items():
            if report.holders:
                names = ", ".join(tr("trash_holder", name=holder.name, pid=str(holder.pid))
                                  for holder in report.holders[:_LISTED_NAMES])
                lines.append(tr("trash_holders", path=node.path, programs=names))
            if report.incomplete or report.error:
                lines.append(tr("trash_holders_limited", path=node.path))
        return "\n\n" + "\n".join(lines) if lines else ""

    def _rescan_after_trash(self) -> None:
        """Read the next changed folder again, once the user asked (or while Follow changes is on).

        Until then the folders only stay on offer in the notice: a scan the user did not ask for kept
        the window busy after every operation, and again after the next dialog was closed.
        """
        if not self._trash_rescans:
            self._refreshing = False
        self._update_refresh_notice()
        if not self._refreshing and not self._follow.enabled:
            return
        if (self._closing or self.operation_busy or self._worker is not None
                or self._undo.available or not self._trash_rescans):
            return
        node = self._trash_rescans.pop(0)
        exact = node in self._exact_rescans
        self._exact_rescans.discard(node)
        root = self.results.tree_model.root
        if root is not None and node.is_in(root):
            self._rescanning = node, exact
            if exact:
                self.rescan_folder(node, exact_allocation=True)
            else:
                self.rescan_folder(node)
        if self._worker is None:
            self._rescanning = None
        if self._worker is None:
            if self._trash_rescans:
                QTimer.singleShot(0, self._rescan_after_trash)
            else:
                self._refreshing = False
                self._update_refresh_notice()

    def _confirm_protected(self, nodes: list[Node], question_key: str = "protected_question") -> bool:
        """The first of two questions when system or program folders are among ``nodes``: True to go on."""
        guarded = [(node, found) for node in nodes if (found := protection_of(node.path, self._protected)) is not None]
        if not guarded:
            return True
        lines = [f"• {node.path} — {tr(f'protected_{found.reason}')}" for node, found in guarded[:_LISTED_NAMES]]
        if len(guarded) > _LISTED_NAMES:
            lines.append(tr("trash_more", count=format_count(len(guarded) - _LISTED_NAMES)))
        question = tr(question_key, count=format_count(len(guarded)), names="\n".join(lines))
        answer = confirm_entry_move(self, tr("protected_title"), question, protected=True)
        return answer == QMessageBox.StandardButton.Yes

    def _trash_question(self, nodes: list[Node]) -> str:
        size = format_size(sum(node.size for node in nodes), self._unit)
        if len(nodes) == 1:
            question = tr("trash_confirm", name=nodes[0].name, size=size)
        else:
            question = tr("trash_confirm_many", count=format_count(len(nodes)), size=size,
                          names=self._name_lines(nodes))
        return question + self._kept_lines(nodes)

    def _kept_lines(self, nodes: list[Node]) -> str:
        """Name the copy each moved duplicate leaves behind; the question listed only what goes (UI plan #308)."""
        chosen = set(nodes)
        kept = [group.kept for group in self.results.duplicates.decisions_for(nodes)
                if group.kept is not None and group.kept not in chosen]
        if not kept:
            return ""
        lines = [f"• {node.path or node.name}" for node in kept[:_LISTED_NAMES]]
        if len(kept) > _LISTED_NAMES:
            lines.append(tr("trash_more", count=format_count(len(kept) - _LISTED_NAMES)))
        return "\n\n" + tr("trash_keeping") + "\n" + "\n".join(lines)

    def _name_lines(self, nodes: list[Node]) -> str:
        """The biggest of ``nodes`` one per line with their sizes, then how many more there are."""
        ordered = sorted(nodes, key=lambda node: node.size, reverse=True)
        lines = [f"• {node.name} ({format_size(node.size, self._unit)})" for node in ordered[:_LISTED_NAMES]]
        if len(ordered) > _LISTED_NAMES:
            lines.append(tr("trash_more", count=format_count(len(ordered) - _LISTED_NAMES)))
        return "\n".join(lines)

    def _show_in_chart(self, node: Node) -> None:
        self.results.charts.set_view_root(node)
        self.results.tabs.setCurrentIndex(CHART_TAB)

    def _find(self) -> None:
        if self.pages.currentIndex() == RESULTS_PAGE and self.results.outcome is not None:
            self.results.show_search()

    def _run_action(self, key: str, run: Callable[[], object]) -> None:
        """Run a menu action, or say why it waits for the running scan or operation (``_WAIT_FOR_SCAN``)."""
        waits = key in _WAIT_FOR_SCAN or key in _WAIT_FOR_OPERATION
        if waits and self._explain_busy(self._actions[key].text(), scan=key in _WAIT_FOR_SCAN):
            return
        run()

    def _explain_busy(self, action: str, *, scan: bool = True, removal: bool = False) -> bool:
        """Whether ``action`` has to wait (a scan, with ``scan``, or a source operation); if so, say so.

        A ``removal`` waits only for a scan, a restoration or a review: other removals may run alongside.
        """
        if self._closing:
            return False
        scanning = scan and self._worker is not None
        busy = self.removal_blocked if removal else self.operation_busy
        if not scanning and not busy:
            return False
        show_busy(self, action, scanning=scanning)
        return True

    def rescan_selected(self) -> None:
        """Rescan the selected folder, or the folder of the selected file (WizTree's Ctrl+F5)."""
        node = self.results.selected_node() if self.pages.currentIndex() == RESULTS_PAGE else None
        folder = node if node is not None and node.is_dir and not node.is_link else (
            node.parent if node is not None else None)
        if folder is not None and not self._explain_busy(tr("menu_rescan_here")):
            self.rescan_folder(folder)

    def rename_selected(self) -> None:
        """Open the reviewed rename for the selected entries (F2), as the right-click *Rename…* does."""
        if self.pages.currentIndex() != RESULTS_PAGE or self.results.outcome is None:
            return
        picked = self.results.focused_selection() or self.results.selected_nodes()  # no list focused: the tree's
        virtual = self.results.outcome.result.root.path is None
        movable = [] if virtual else [entry for entry in _movable(picked) if system_file(entry.path) is None]
        if movable and self._worker is None and not self.operation_busy:
            self.show_namespace(picked, rename=True)

    def _trash_selected(self) -> None:
        if self.pages.currentIndex() == RESULTS_PAGE:
            self.move_to_trash(self.results.focused_selection(), review=self.results.in_suggestions())

    def _delete_selected(self) -> None:
        if self.pages.currentIndex() != RESULTS_PAGE:
            return
        if self.results.in_suggestions():  # the user picks what to delete; FileTree's suggestions never feed it
            self.statusBar().showMessage(tr("permanent_not_suggestions"), STATUS_TIMEOUT_MS)
            return
        self.delete_permanently(self.results.focused_selection())

    def _selection_changed(self, node: Node | None) -> None:
        if self._worker is not None and self.results.tree_model.live:
            self._worker.focus.folder = node if node is not None and node.is_dir else None
        self._update_folder_context()
        # The selection has its own label: as a status message it replaced "Exported…" or "Scan stopped" and was
        # sent again on every live refresh (UI plan #307). Messages still show over it while they last.
        picked = self.results.selected_nodes()
        if len(picked) > 1:
            size = format_size(sum(entry.size for entry in outermost(picked)), self._unit)
            self.selection_status.setText(tr("status_selected_many", count=format_count(len(picked)), size=size))
        elif node is None:
            self.selection_status.setText("")
        elif node.parent is None:
            self.selection_status.setText(tr("status_selected_root", name=node_name(node),
                                             size=format_size(node.size, self._unit)))
        else:
            self.selection_status.setText(tr("status_selected", name=node_name(node),
                                             size=format_size(node.size, self._unit),
                                             share=format_share(node.share_of_parent())))

    # --- export -----------------------------------------------------------

    # --- settings, language, units ----------------------------------------

    @property
    def size_unit(self) -> str:
        """The unit sizes are shown in."""
        return self._unit

    def set_decimal_units(self, decimal: bool) -> None:
        """Count 1,000 bytes per KB (as macOS) or 1,024 (as Windows) everywhere, remember it and redraw."""
        set_size_base(DECIMAL if decimal else BINARY)
        self.settings.setValue(DECIMAL_UNITS_KEY, decimal)
        self.set_unit(self._unit)

    def set_unit(self, unit: str) -> None:
        """Show sizes in ``unit`` and remember it."""
        self._unit = unit
        self.settings.setValue("unit", unit)
        self.results.set_unit(unit)
        self.welcome.set_unit(unit)
        self._unit_actions[unit].setChecked(True)
        self.size_unit_changed.emit(unit)

    def change_language(self, code: str) -> None:
        """Switch every text to another language and remember it."""
        set_language(code)
        apply_qt_translation(code)
        self.settings.setValue("language", code)
        self._language_changed()

    def retranslate(self) -> None:
        """Re-read every translated text."""
        apply_language_font(current_language())
        self.setWindowTitle(tr("app_title_admin") if elevation.is_elevated() else tr("app_title"))
        for key, action in self._actions.items():
            text = key if key.startswith("permanent_") else f"action_{key}"
            action.setText(tr(text))
            action.setToolTip(tr(f"{text}_tip"))
            action.setStatusTip(tr(f"{text}_tip"))
        self._reclaim_action.setText(tr("reclaim_action"))
        self.review_queue.refresh()
        self._reclaim_action.setToolTip(tr("reclaim_action_tip"))
        self._reclaim_action.setStatusTip(tr("reclaim_action_tip"))
        if elevation.supported() and not elevation.compiled():
            for key in ("elevate", "ask_admin"):
                tip = tr(f"action_{key}_tip") + "\n" + tr("elevate_python_tip")
                self._actions[key].setToolTip(tip)
                self._actions[key].setStatusTip(tip)
        for key, menu in self._menus.items():
            menu.setTitle(tr(key))
        for unit, action in self._unit_actions.items():
            action.setText(tr("unit_auto") if unit == AUTO_UNIT else unit)
        self.path_edit.setPlaceholderText(tr("path_placeholder"))
        self._render_scan_scope()
        self.path_edit.setAccessibleName(tr("overview_path"))
        self._scan_path.setText(tr("overview_scan_path"))
        self._scan_path.setToolTip(tr("overview_scan_path_tip"))
        self.welcome.retranslate()
        self.results.retranslate()
        if (media := self.results.media_view()) is not None and hasattr(media, "retranslate"):
            media.retranslate()  # an open media page follows the language like the other pages
        self.theme_menu.retranslate()
        self.text_size_menu.retranslate()
        self.layout_action.setText(tr("layout_manage"))
        self.density_menu.retranslate()
        self.interface_menu.setTitle(tr("interface_mode"))
        self.more_tools.setTitle(tr("toolbar_more"))
        self.analysis_status.refresh()
        self._undo.retranslate()
        self._progress.retranslate()
        self._updates.retranslate()
        if self._problem_notice is not None:
            self._problem_notice.retranslate()
        self._follow.retranslate()
        self._language_actions[current_language()].setChecked(True)

    def _remember(self, path: str) -> None:
        recent = [path, *(folder for folder in self._recent() if os.path.normcase(folder) != os.path.normcase(path))]
        self.settings.setValue("recent", recent[:_MAX_RECENT])
        self.welcome.set_recent(recent)

    def _recent(self) -> list[str]:
        value = self.settings.value("recent", [])
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value] if isinstance(value, list) else []

    def _restore(self) -> None:
        geometry = self.settings.value("geometry")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        splitter = self.settings.value("splitter")
        if isinstance(splitter, QByteArray):
            self.results.restore_splitter(splitter)
        self._actions["hidden"].setChecked(read_flag(self.settings, "include_hidden", True))
        self._actions["ask_admin"].setChecked(read_flag(self.settings, ASK_ADMIN_KEY, False))
        self._actions["gentle"].setChecked(read_flag(self.settings, "gentle_scan", False))
        self._actions["low_memory"].setChecked(read_flag(self.settings, LOW_MEMORY_KEY, False))
        self.set_low_memory(self._actions["low_memory"].isChecked())
        self._actions["close_with_last_tab"].setChecked(read_flag(self.settings, CLOSE_WITH_LAST_TAB_KEY, False))
        self._actions["auto_cpu"].setChecked(read_flag(self.settings, AUTO_CPU_KEY, True))
        self._actions["mft_scan"].setChecked(read_flag(self.settings, MFT_SCAN_KEY, True))
        with QSignalBlocker(self._actions["check_updates"]):
            self._actions["check_updates"].setChecked(self._updates.enabled())
        self._actions["capture_file_times"].setChecked(read_flag(self.settings, "capture_file_times", False))
        self._actions["capture_owners"].setChecked(read_flag(self.settings, "capture_owners", False))
        self._actions["exact_allocation"].setChecked(read_flag(self.settings, "exact_allocation", False))
        self._actions["count_hard_links"].setChecked(read_flag(self.settings, "count_hard_links", False))
        self._actions["follow_changes"].setChecked(read_flag(self.settings, "follow_changes", False))
        decimal = read_flag(self.settings, DECIMAL_UNITS_KEY, False)
        with QSignalBlocker(self._actions["decimal_units"]):
            self._actions["decimal_units"].setChecked(decimal)
        set_size_base(DECIMAL if decimal else BINARY)
        self._unit_actions[self._unit].setChecked(True)
        self.results.set_unit(self._unit)
        self.welcome.set_unit(self._unit)
        self.welcome.set_recent(self._recent())

    def closeEvent(self, event: QCloseEvent) -> None:
        """Cancel first; retain the window until zero-time joins permit safe destruction."""
        if self._close_ready:
            super().closeEvent(event)
            return
        if self._close_waiting:
            event.ignore()
            return
        self._close_waiting = True
        self._closing = True
        self.setEnabled(False)
        self.statusBar().showMessage(tr("closing_workers"))
        self._shutdown(wait=False)
        workers = tuple(self.findChildren(QThread))
        if all(worker.wait(0) for worker in workers):
            self._finish_close()
            super().closeEvent(event)
            return
        event.ignore()
        after_threads(workers, self._resume_close, self)

    def _resume_close(self) -> None:
        self._finish_close()
        self.close()

    def _finish_close(self) -> None:
        self._shutdown(wait=True)
        while self._unreported:
            self._unreported.pop(0)()
        self._close_ready = True
        self.shutdown_finished.emit()

    def _keep_bin_reports(self, reason: str, restored: UndoBatch | None) -> None:
        """What an emptying or a restore ended with while the window was closing."""
        if reason:
            self._unreported.append(lambda: self._report_bin(reason))
        if restored is not None:
            self._unreported.append(lambda: report_restores(restored, self))

    def _report_bin(self, reason: str) -> None:
        report = QMessageBox(QMessageBox.Icon.Warning, tr("bin_empty"), "", QMessageBox.StandardButton.Ok, self)
        report.setTextFormat(Qt.TextFormat.PlainText)
        report.setText(tr("bin_failed", reason=reason))
        report.exec()

    def _shutdown(self, *, wait: bool) -> None:
        """Invalidate all replies; optional joins are used only after the closing fence has completed."""
        self._closing = True
        self._forget_changed()
        self._update_folder_context()
        self._live_timer.stop()
        self._folder_drops.shutdown(wait=wait)
        self.welcome.shutdown(wait=wait)
        self._follow.shutdown(wait=wait)
        self._updates.shutdown(wait=wait)
        self._undo.shutdown(wait=wait)
        self._close_reports(wait=wait)
        for dialog in (*self._path_dialogs, *self._settings_dialogs):
            dialog.shutdown(wait=wait)
            if wait:
                if isinstance(dialog, BinDialog):
                    self._keep_bin_reports(dialog.last_error, dialog.unreported)
                dialog.reject()
        self._bin_labels.shutdown(wait=wait)
        for worker in tuple(self._trash_workers):
            worker.cancel(discard_results=True)
            if wait:
                wait_for(worker)
                self._trash_workers.remove(worker)
                self._unreported.append(lambda worker=worker: self._report_trash(worker.result))
        self._stop_delete(wait=wait)
        self.stop_scan(wait=wait)
        for worker in self._scan_workers.copy():
            worker.cancel()
            if wait:
                wait_for(worker)
        self.results.search.stop(wait=wait)
        self.results.duplicates.stop(wait=wait)
        self.results.cleanup.stop(wait=wait)
        self.results.users.stop(wait=wait)
        self.results.programs.stop(wait=wait)
        self.csv_opener.stop(wait=wait)
        self.results.ai.stop(wait=wait)
        self.results.git.stop(wait=wait)
        self.results.changes.stop(wait=wait)
        self.results.details.stop(wait=wait)
        self.results.wait_for_lists(wait=wait)
        for capture in self._captures.copy():
            capture.cancel()
        if not wait:
            return
        for worker in self._analysers.copy():
            worker.stop()  # read-only and its answer is no longer wanted: a closing window only joins it
            wait_for(worker)
        for worker in self._exports.copy():  # a file being written is finished, never left half-written
            wait_for(worker)
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("splitter", self.results.splitter_state())
        if self._scan_defaults is None:
            self.settings.setValue("include_hidden", self._actions["hidden"].isChecked())

    # --- drag and drop ----------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Qt: accept a folder reference as Copy so the source must keep its files.

        A drag that starts in FileTree itself (``drag_out``) is not a request to scan: it is ignored here.
        """
        if (event.source() is None and event.possibleActions() & Qt.DropAction.CopyAction
                and _drop_paths(event.mimeData().urls())):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """Qt: scan a copied folder reference, never acknowledge a source-removing Move."""
        paths = _drop_paths(event.mimeData().urls()) if event.source() is None else []
        if paths and event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self._folder_drops.request(paths)
        else:
            event.ignore()

    # --- building ---------------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: repaint action icons when the theme (palette) changes."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_actions"):
            self._paint_action_icons()

    def _connect(self) -> None:
        self._connect_welcome()
        self.results.tabs.currentChanged.connect(self._clear_home_target)
        self.results.contents.trash_requested.connect(self.move_to_trash)
        self.results.details.history_requested.connect(self.show_history)
        self.results.programs.history_requested.connect(self._program_history)
        self.results.programs.review_requested.connect(lambda nodes: self.move_to_trash(nodes, review=True))
        self.results.programs.queue_requested.connect(lambda nodes: self.review_queue.add(nodes, Source.LEFTOVERS))
        self.results.details.budget_requested.connect(self._show_context_budget)
        self.results.completion.records_requested.connect(self.show_recent_actions)
        self.results.completion.undo_requested.connect(self._undo.undo)
        self.results.completion.rescan_requested.connect(self.start_scan)
        self._undo.timer.timeout.connect(self._update_actions)
        self.results.duplicates.link_requested.connect(self.show_duplicate_links)
        self.results.duplicates.queue_requested.connect(self._queue_compared)
        self.results.cleanup.review_requested.connect(self.move_to_trash)
        self.results.cleanup.reclaim_requested.connect(self.show_reclaim)
        self.results.cleanup.policy_requested.connect(self.edit_cleanup_policy)
        self.results.cleanup.rules_matched.connect(self._record_cleanup_hits)
        self.results.cleanup.exclusions_requested.connect(self._edit_cleanup_exclusions)
        self.results.cleanup.cache_report_requested.connect(self.show_cache_report)
        self.results.capacity.explain_requested.connect(self.show_hidden_space)
        self.results.ai.review_requested.connect(self.move_to_trash)
        self.results.ai.policy_requested.connect(self.edit_cleanup_policy)
        self.results.git.review_requested.connect(self.move_to_trash)
        self.results.git.policy_requested.connect(self.edit_cleanup_policy)
        self.results.git.history_requested.connect(self.show_git_history_for)
        self.results.cleanup.bin_refresh_requested.connect(self.refresh_bin_labels)
        self.results.cleanup.bins_requested.connect(self.show_bins)
        self.results.refresh_notice.requested.connect(self.refresh_changed)
        self.results.scan_bar.stop_requested.connect(self.stop_scan)
        self.results.scan_bar.pause_requested.connect(self.pause_scan)
        self.results.node_menu_requested.connect(self.show_menu_for)
        self.results.rescan_requested.connect(self.rescan_folder)
        self.results.export_list_requested.connect(self.export_list)
        self.results.changes.html.requested.connect(self.export_changes)
        self.results.chart_menu_requested.connect(lambda node, picked, point:
                                                  self.show_menu_for(node, picked, point, chart=True))
        self.results.apply_chart_settings({key: self.settings.value(key) for key in _CHART_SETTINGS
                                           if self.settings.contains(key)})
        self.results.chart_setting_changed.connect(self.settings.setValue)
        self.results.search.set_saved(saved_searches(self.settings))
        self.results.search.saved_changed.connect(
            lambda searches: self.settings.setValue(SEARCHES_KEY, json.dumps(searches, ensure_ascii=False)))
        self.results.compare_failed.connect(
            lambda reason: QMessageBox.warning(self, tr("compare_title"), tr("compare_failed", reason=reason)))
        self.results.changes.busy_changed.connect(lambda _busy: self._update_actions())
        self.results.selection_changed.connect(self._selection_changed)
        self.results.charts.mode_changed.connect(lambda _mode: self._update_actions())
        self.results.tabs.currentChanged.connect(lambda _tab: self._update_actions())
        self.results.elevate_requested.connect(self.restart_as_admin)

    def _connect_welcome(self) -> None:
        self.welcome.drives_changed.connect(self._update_actions)
        self.welcome.choose_folder_requested.connect(self.choose_folder)
        self.welcome.shortcut_requested.connect(self.choose_analysis)
        self.welcome.scan_requested.connect(self.start_scan)
        self.welcome.presets_requested.connect(self.configure_scan_presets)
        self.welcome.scan_all_requested.connect(self.scan_all_drives)
        self.welcome.overview_requested.connect(self.show_volumes)
        self.welcome.bins_requested.connect(self.show_bins)
        self.welcome.bin_refresh_requested.connect(self.refresh_bin_labels)

    # --- dialogs ----------------------------------------------------------

    def folder_context(self) -> FolderContext:
        """Resolve current selection against its owning scan without walking source descendants."""
        if self._closing or self._worker is not None or self.operation_busy:
            return FolderContext(None, "folder_context_closing" if self._closing else "folder_context_busy")
        outcome = self.results.outcome
        if outcome is None:
            return FolderContext(None, "folder_context_empty")
        root = outcome.result.root
        if root.path is None:
            return FolderContext(None, "folder_context_virtual")
        selected = self.results.selected_node() or root
        if not selected.is_in(root) or selected.is_link:
            return FolderContext(None, "folder_context_link" if selected.is_link else "folder_context_stale")
        folder = selected if selected.is_dir else selected.parent
        if folder is None or folder.is_link or folder.path is None:
            return FolderContext(None, "folder_context_stale")
        return FolderContext(folder)

    def _update_folder_context(self) -> None:
        context = self.folder_context()
        self.results.details.set_folder_context(context.node.path if context.node is not None else "",
                                               context.reason, budget_available=self._budget_show is not None)

    def _show_context_budget(self) -> None:
        context = self.folder_context()
        if context.node is not None and self._budget_show is not None:
            self._budget_show(context.node.path)


def _drop_paths(urls: list) -> tuple[str, ...]:
    return tuple(os.path.normpath(url.toLocalFile()) for url in urls if url.isLocalFile() and url.toLocalFile())


def _entries(node: Node) -> int:
    """How many entries deleting ``node`` removes, as the scan recorded them (itself included)."""
    return 1 + node.file_count + node.dir_count if node.is_dir and not node.is_link else 1


def _overlaps(path: str, running: Sequence[str]) -> bool:
    """Whether the compared ``path`` is, holds or lies inside one of the ``running`` paths."""
    for other in running:
        inside, holds = path.startswith(other.rstrip(os.sep) + os.sep), other.startswith(path.rstrip(os.sep) + os.sep)
        if path == other or inside or holds:
            return True
    return False


def _ancestry(node: Node) -> Iterator[Node]:
    """``node`` and every folder above it, nearest first."""
    current: Node | None = node
    while current is not None:
        yield current
        current = current.parent


def _partition_managed(nodes: list[Node]) -> tuple[list[Node], list[Node]]:
    """Separate system-managed entries before presenting a review or confirmation."""
    blocked, allowed = [], []
    previous = None
    plain = None
    for node in nodes:
        parent = node.parent
        if parent is not previous:
            previous, plain = parent, None
        elif parent is not None and plain is None:
            plain = ordinary_children(parent.path)
        name = node.name
        if plain and name not in ("", ".", "..") and "\\" not in name and "/" not in name and ":" not in name:
            allowed.append(node)
        elif system_file(node.path) is not None:
            # A refusal in this sibling run rules out sharing any decision for the rest of it.
            plain = False
            blocked.append(node)
        else:
            allowed.append(node)
    return allowed, blocked


def _movable(nodes: Sequence[Node]) -> list[Node]:
    """What moving ``nodes`` to the Recycle Bin really moves: the outermost entries, never the scanned folder."""
    return outermost([node for node in nodes if node.parent is not None])

