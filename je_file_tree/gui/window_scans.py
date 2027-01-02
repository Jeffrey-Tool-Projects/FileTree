"""Choosing folders, starting, stopping and repeating scans, and the settings they use."""

from __future__ import annotations

import os
import threading
from collections.abc import Sequence
from dataclasses import replace
from functools import cached_property

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from je_file_tree.core.analysis import Summary
from je_file_tree.core.csv_import import IMPORTED_READER
from je_file_tree.gui.announce import announce
from je_file_tree.gui.csv_open import CsvOpener
from je_file_tree.gui.node_text import node_name
from je_file_tree.gui.taskbar_progress import PAUSED, TaskbarProgress, drive_used
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.gui.index_options import configured_index
from je_file_tree.core.hard_links import HardLinkPlan
from je_file_tree.core.low_memory import icon_budget, inventory_slots, limit_scan
from je_file_tree.core.node import Node, outermost
from je_file_tree.core.scanner import DEFAULT_WORKERS, ScanOptions, ScanProgress
from je_file_tree.gui import folder_refresh, last_results
from je_file_tree.gui import portable
from je_file_tree.gui.elevation_dialog import ElevationDialog
from je_file_tree.gui.folder_budget_store import display_error
from je_file_tree.gui.history import configured_history
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.media_gallery import set_icon_budget
from je_file_tree.gui.multi_scan import MultiScanDialog
from je_file_tree.gui.reasons import problem_text
from je_file_tree.gui.results_view import LARGEST_TAB
from je_file_tree.gui.scan_preferences import MAX_SCAN_WORKERS as _MAX_SCAN_WORKERS, SCAN_FLAGS, ScanDefaults
from je_file_tree.gui.scan_presets import ScanPreset
from je_file_tree.gui.scan_worker import AnalyseWorker, CountWorker, ScanOutcome, ScanWorker, wait_for
from je_file_tree.gui.startup_search import SearchLaunch
from je_file_tree.gui.startup_state import WorkspaceState
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.gui.window_settings import (
    EXCLUSIONS_KEY,
    LOW_MEMORY_KEY,
    RESULTS_PAGE,
    SCAN_WORKERS_KEY,
    STATUS_TIMEOUT_MS,
    WELCOME_PAGE,
    exclusion_patterns,
    read_workers,
)
from je_file_tree.gui.worker_lifecycle import after_threads, queue_worker


class ScanControls:
    """Part of ``MainWindow``: choosing folders, starting, stopping and repeating scans, and the settings they use."""

    def start_scan(self, path: str, *, exact_allocation: bool = False, fresh: bool = False) -> None:
        """Scan ``path`` (stopping a scan already running); ``fresh`` reads all of it even with a kept result."""
        if self.operation_busy or self._path_dialogs or self._closing:
            return
        self._undo.expire()
        self._forget_changed()
        path = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
        self._begin_scan(path, exact_allocation=exact_allocation, fresh=fresh)

    def start_search(self, request: SearchLaunch) -> None:
        """Apply an editable query only to the folder scan it requested."""
        if self._worker is None:
            self.start_scan(request.folder)
            if self._worker is not None:
                self._home_target = request

    def start_scan_roots(self, paths: tuple[str, ...], *, exact_allocation: bool = False) -> None:
        """Scan an immutable explicit root list; the virtual root never acquires source authority."""
        if self.operation_busy or self._closing or not paths:
            return
        self._begin_scan(tuple(paths), exact_allocation=exact_allocation)

    def capture_scan_scope(self) -> str | tuple[str, ...] | None:
        """Return next-scan input independently of roots belonging to existing results."""
        return self._prepared_scope

    def capture_restart_scope(self) -> str | tuple[str, ...] | None:
        """Prefer explicit next input, including blank; retain result scopes for untouched integrations."""
        if self._has_prepared_scope:
            return self.capture_scan_scope()
        return self._last_roots or self._last_path or None

    def prepare_scan_scope(self, scope: str | tuple[str, ...] | None,
                           errors: tuple[str, ...] = ()) -> None:
        """Stage exact inputs without scanning or changing existing results."""
        if self._prepared_errors:
            self.statusBar().clearMessage()
        self._prepared_scope, self._prepared_errors = scope, errors
        self._has_prepared_scope = True
        self._render_scan_scope()
        self.scan_scope_changed.emit()
        if errors:
            self.statusBar().showMessage("\n".join(errors))

    def _render_scan_scope(self) -> None:
        scope = self.capture_scan_scope()
        self.path_edit.blockSignals(True)
        self.path_edit.setText(tr("multi_roots") if isinstance(scope, tuple) else scope or "")
        self.path_edit.blockSignals(False)
        roots = scope if isinstance(scope, tuple) else (scope,) if scope else ()
        self.path_edit.setToolTip("\n".join((*roots, *self._prepared_errors)))
        self._update_path_button()

    def _path_input_changed(self) -> None:
        if self._prepared_errors:
            self.statusBar().clearMessage()
        self._has_prepared_scope = True
        self._prepared_scope = self.path_edit.text().strip() or None
        self._prepared_errors = ()
        self._update_path_button()

    def start_prepared_scan(self) -> None:
        """Start the exact staged single or combined scope only on explicit request."""
        scope = self.capture_scan_scope()
        if self._prepared_errors or scope is None:
            return
        if isinstance(scope, tuple):
            self.start_scan_roots(scope)
        else:
            self.start_scan(scope)

    def scan_all_drives(self) -> None:
        """Capture the currently ready mounted roots once; discovery does not grant mutation authority."""
        self.start_scan_roots(tuple(volume.root for volume in self.welcome.drive_rows))

    def choose_roots(self) -> None:
        """Start a combined scan only after accepting an owned explicit-folder list."""
        if self.operation_busy or self._closing:
            return
        dialog = MultiScanDialog(self)
        self._path_dialogs.add(dialog)
        self._update_actions()
        roots = ()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                roots = dialog.roots
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
        if roots:
            self.start_scan_roots(roots)

    def _begin_scan(self, path: str | tuple[str, ...], *, exact_allocation: bool = False,
                    fresh: bool = False) -> None:
        self._clear_home_target()
        self._folder_drops.cancel()
        if (opener := self.__dict__.get("csv_opener")) is not None:
            opener.stop()  # a file list still being read must not replace this scan when it is done
        background = self._background_pause(wait=False) if self._background_pause is not None else ()
        following = self._follow.stop(clear=True, wait=False)
        self._undo.expire()
        self._forget_changed()
        previous = self._worker
        if previous is not None:
            # A scan displaced here never reports back (its signals no longer reach the window), so a pending
            # *Rescan and try again* waiting for it ends now instead of acting after this unrelated scan.
            # A retry starts its own whole scans only while no worker runs (``rescan_folder``).
            self._retry_rescanned(succeeded=False)
            previous.cancel()
            if previous is self._pending_scan:
                previous.deleteLater()
        self._bin_labels.stop()
        self._drop_analysis()
        self._last_roots = path if isinstance(path, tuple) else ()
        self._last_path = path if isinstance(path, str) else ""
        self.prepare_scan_scope(path)
        self._scan_problems = []
        ticket = None
        if self._budget_store is not None:
            try:
                ticket = self._budget_store.ticket()
            except (OSError, ValueError) as error:
                self._scan_problem(tr("budget_save_error", reason=display_error(str(error))))
        options = self._scan_options(exact_allocation=exact_allocation)
        worker = ScanWorker(path, options, self, history=configured_history(self.settings), budget_ticket=ticket)
        worker.kept_scan = last_results.kept_scan(self.settings, path, options, fresh=fresh)
        worker.index_config = configured_index(self)
        self._connect_scan(worker, path)
        self._worker = worker
        self._pending_scan = worker
        current = self.results.outcome
        same_scope = self._follow.enabled and current is not None and current.result.root.path == path
        self.results.begin_scan(keep_cleanup=same_scope)
        self.scan_activity_changed.emit()
        self.pages.setCurrentIndex(RESULTS_PAGE)
        self._leave_path_box()
        self._update_actions()
        self._live_timer.start()
        after_threads((*self._scan_workers, *background, *following), lambda: self._dispatch_scan(worker), self)

    def _connect_scan(self, worker: ScanWorker, path: str | tuple[str, ...]) -> None:
        """Show what a whole scan reports, for as long as it is this window's scan."""
        worker.older.connect(lambda outcome: self._is_current(worker) and last_results.show_older(self, outcome))
        if worker.index_config:
            worker.index_preview.connect(lambda data: self._is_current(worker) and self.statusBar().showMessage(
                tr("index_preview", files=format_count(data.files), size=format_size(data.size)), STATUS_TIMEOUT_MS))
        # Signals of a worker that was replaced (a new scan started while it was
        # stopping) arrive late and must not touch the window any more.
        worker.started.connect(lambda root: self._is_current(worker) and not last_results.showing_older(self)
                               and self.results.show_live_root(root))
        worker.progressed.connect(
            lambda progress: self._is_current(worker) and self.results.show_progress(progress))
        self._show_taskbar(worker, path)
        worker.succeeded.connect(lambda outcome: self._is_current(worker) and self._scan_succeeded(outcome))
        worker.failed.connect(lambda reason: self._is_current(worker) and self._scan_failed(reason))
        worker.cancelled.connect(lambda outcome: self._is_current(worker) and self._scan_cancelled(outcome))
        worker.analysing.connect(lambda: self._is_current(worker) and self.results.scan_bar.analysing())
        worker.history_failed.connect(lambda reason: self._is_current(worker) and not self._closing
                                      and self._scan_problem(tr("history_save_failed", reason=reason)))
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._release_scan(worker), self))

    def _leave_path_box(self) -> None:
        """Move keyboard focus from the path box (or the start page) to the results of a new scan.

        Focus stayed in the path box after Enter started a scan, so a later Enter meant for the chart
        or the tree scanned the whole root again and Backspace edited the path (U-20261119-01).
        """
        focused = self.focusWidget()  # the window's own focus, also while another program is active
        if (focused is None or focused is self.path_edit or focused is self._scan_path
                or self.welcome.isAncestorOf(focused)):
            self.results.focus_results()

    def _dispatch_scan(self, worker: ScanWorker) -> None:
        if self._closing or worker is not self._worker or worker is not self._pending_scan:
            return
        if self._background_pause is not None:
            self._background_pause()
        self._pending_scan = None
        self._scan_workers.add(worker)
        worker.start()

    def _release_scan(self, worker: ScanWorker) -> None:
        if self._closing and self._worker is worker:
            self._worker = None
            self.scan_activity_changed.emit()
        self._scan_workers.discard(worker)
        worker.deleteLater()

    def stop_operations(self) -> None:
        """The progress bar's Stop: skip what a running restore or removal has not reached yet.

        Separate from ``stop_scan`` (Esc, the toolbar's Stop): those say they stop the scan, and once
        cancelled every running removal as well when no scan ran (UI review, U-20261219-09).
        """
        if self._undo.busy:
            self._undo.worker.cancel()
            return
        for removal in (*self._trash_workers, *self._delete_workers):
            removal.cancel()

    def stop_scan(self, *, wait: bool = False) -> None:
        """Ask the running scan (if any) to stop; with ``wait``, until it has. Removals are left running."""
        worker = self._worker
        if worker is None:
            return
        self._clear_home_target()  # a pending worker may never signal cancellation
        worker.cancel()
        self.results.scan_bar.stopping()
        if worker is self._pending_scan:
            self._pending_scan = self._worker = None
            self.scan_activity_changed.emit()
            worker.deleteLater()
            self._live_timer.stop()
            self._back_from_scan()
            return
        if wait:
            wait_for(worker)
            self._worker = None
            self.scan_activity_changed.emit()
            self._live_timer.stop()

    def _is_current(self, worker: ScanWorker) -> bool:
        return not self._closing and worker is self._worker

    def pause_scan(self, paused: bool) -> None:
        """Pause or resume the current folder scan while live refreshes keep running."""
        worker = self._worker
        if worker is None:
            return
        if not worker.set_paused(paused):
            self.results.scan_bar.analysing()  # past reading: nothing to pause, so the taskbar keeps moving
            self.taskbar.moving()
        elif paused:
            self.taskbar.paused()
        else:
            self.taskbar.moving()

    @cached_property
    def taskbar(self) -> TaskbarProgress:
        """This window's taskbar button progress (Windows only; elsewhere it does nothing)."""
        return TaskbarProgress(self)

    def _show_taskbar(self, worker: ScanWorker, path: str | tuple[str, ...]) -> None:
        """Mirror the scan's progress on the taskbar: a percentage of a whole drive's used space, else moving."""
        used: list[int | None] = [None]
        if isinstance(path, str):
            def measure() -> None:
                used[0] = drive_used(path)

            # One OS call, but on a share or mapped drive it waits out SMB timeouts of tens of seconds, which
            # froze the window before the scan began (code review, U-20261219-06). Its answer is only read
            # here, and a thread still waiting when the window closes touches nothing.
            threading.Thread(target=measure, name="taskbar-drive-used", daemon=True).start()
        self.taskbar.moving()

        def progressed(progress: ScanProgress) -> None:
            if self._is_current(worker) and self.taskbar.state != PAUSED:
                total = used[0]
                if total is None:
                    self.taskbar.moving()
                else:
                    self.taskbar.show(progress.size, total)

        worker.progressed.connect(progressed)

    @cached_property
    def csv_opener(self) -> CsvOpener:
        """The reader of exported file lists (*File → Open CSV file list…*)."""
        return CsvOpener(self)

    def open_csv_list(self) -> None:
        """Ask for an exported file list (WizTree or FileTree CSV) and show it read-only."""
        self.csv_opener.choose()

    @property
    def scan_running(self) -> bool:
        """Whether a scan (of the whole selection or of one folder) is running in this window."""
        return self._worker is not None

    def show_imported(self, outcome: ScanOutcome) -> Node:
        """Show a file list read from a CSV file (``gui.csv_open``); return its root. Nothing to rescan."""
        self._last_path, self._last_roots = "", ()
        self.results.show_outcome(outcome)
        self.scan_activity_changed.emit()
        self.pages.setCurrentIndex(RESULTS_PAGE)
        self._update_actions()
        return outcome.result.root

    def rescan(self) -> None:
        """Scan the last folder again."""
        if self._last_roots:
            self.start_scan_roots(self._last_roots)
        elif self._last_path:
            self.start_scan(self._last_path, fresh=True)

    def _scan_succeeded(self, outcome: ScanOutcome) -> None:
        target = self._home_target
        self._scan_ended()
        if self._budget_store is not None and outcome.budget_batch is not None:
            try:
                self._budget_store.publish(outcome.budget_batch)
            except (OSError, ValueError) as error:
                self._scan_problem(tr("budget_save_error", reason=display_error(str(error))))
        selected = last_results.path_to_keep(self)
        self.results.show_outcome(outcome)
        self.scan_activity_changed.emit()
        self.pages.setCurrentIndex(RESULTS_PAGE)
        root = outcome.result.root
        last_results.select_again(self, root, selected)
        for source in root.children if root.path is None else (root,):
            if source.snapshot is not None:
                self._remember(source.path)
        self._update_actions()
        announce(self, tr("announce_scan_done", name=node_name(root), size=format_size(root.size, self._unit),
                          files=format_count(root.file_count)))

        self._show_scan_notes(outcome)
        self._follow.adopt(root)
        self._retry_rescanned(succeeded=True)
        if isinstance(target, SearchLaunch):
            self.results.show_search()
            self.results.search.prepare(target.name, target.text, target.encoding)
        elif target == "smart_cleanup":
            self.results.smart_cleanup.trigger()
        elif target == "tab_duplicates":
            self.results.show_duplicates.trigger()
        elif target == "tab_largest":
            self.results.tabs.setCurrentIndex(LARGEST_TAB)
        elif target == "action_media_distribution" and (self.isWindow() or self.isVisibleTo(self.window())):
            self.show_media_distribution()

    def _scan_failed(self, reason: str, path: str | None = None) -> None:
        self._retry_rescanned(succeeded=False)
        self._scan_ended()
        self._back_from_scan()
        path = path or (tr("multi_roots") if self._last_roots else self._last_path)
        QMessageBox.warning(self, tr("scan_failed_title"), tr("scan_failed", path=path, reason=reason))

    def _scan_cancelled(self, outcome: ScanOutcome | None) -> None:
        self._retry_rescanned(succeeded=False)
        self._scan_ended()
        if outcome is None or last_results.showing_older(self):  # a whole earlier result beats part of a new one
            self._back_from_scan()
            self.statusBar().showMessage(tr("scan_cancelled"), STATUS_TIMEOUT_MS)
            return
        self.results.show_outcome(outcome)
        self.scan_activity_changed.emit()
        self._update_actions()
        self.statusBar().showMessage(tr("scan_stopped_partial"), STATUS_TIMEOUT_MS)
        if outcome.result.warnings:
            self.statusBar().showMessage(tr("scan_priority_warning", reason="; ".join(
                problem_text(reason) for reason in outcome.result.warnings)))

    def _scan_ended(self) -> None:
        self.taskbar.clear()
        self._clear_home_target()
        self._worker = None
        self.scan_activity_changed.emit()
        self._live_timer.stop()
        if self._trash_rescans:
            QTimer.singleShot(0, self._rescan_after_trash)
        else:
            self._refreshing = False

    def _back_from_scan(self) -> None:
        self.results.end_scan()
        self.pages.setCurrentIndex(RESULTS_PAGE if self.results.outcome is not None else WELCOME_PAGE)
        self._update_actions()

    def rescan_folder(self, node: Node, *, exact_allocation: bool = False) -> None:
        """Scan one folder again and swap it into the results (the whole scan when it is the root)."""
        if (self._worker is not None or self.operation_busy or self.results.outcome is None
                or not node.is_in(self.results.outcome.result.root)
                or self.results.outcome.result.reader == IMPORTED_READER):  # a file list: nothing to read again
            return
        # The scan waits for the window's readers, except Follow changes: its feed reads nothing of the tree
        # and keeps reporting while the folder is read, until the feed armed after it takes over.
        paused = self._background_pause(wait=False) if self._background_pause is not None else ()
        self._follow.hold()
        self._undo.expire()
        if self.results.outcome.result.root.path is None:
            roots = tuple(child.path for child in self.results.outcome.result.root.children)
            self.start_scan_roots(roots, exact_allocation=exact_allocation)
            return
        if (self.results.outcome.result.hard_links is not None) != self._actions["count_hard_links"].isChecked():
            # Counting hard links was turned on or off since this scan: only a whole scan counts every name.
            root = self.results.outcome.result.root
            self._forget_changed()
            self.start_scan(root.path, exact_allocation=exact_allocation, fresh=True)
            return
        if node.parent is None:
            self.start_scan(node.path, exact_allocation=exact_allocation, fresh=True)
            return
        self._drop_analysis()
        # One folder of a finished scan is listed, never taken from the file table on disk, which can be
        # a few seconds behind what an operation has just changed. Hard links are counted afterwards over
        # the whole tree (_branch_rescanned), since a name inside the folder can share data with one outside.
        options = replace(self._scan_options(exact_allocation=exact_allocation), mft=False, count_hard_links=False)
        worker = ScanWorker(node.path, options, self)
        before = node.size
        worker.progressed.connect(
            lambda progress: self._is_current(worker) and self.results.scan_bar.show_progress(progress))
        worker.succeeded.connect(
            lambda outcome: self._is_current(worker) and self._branch_rescanned(node, outcome, before))
        worker.failed.connect(lambda reason: self._is_current(worker) and self._branch_failed(reason, node))
        worker.cancelled.connect(lambda _outcome: self._is_current(worker) and self._branch_cancelled())
        worker.analysing.connect(lambda: self._is_current(worker) and self.results.scan_bar.analysing())
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._release_scan(worker), self))
        self._worker = worker
        self.scan_activity_changed.emit()
        self._scan_workers.add(worker)
        self.results.scan_bar.start()
        self._update_actions()
        queue_worker(worker, lambda: not self._closing and self._worker is worker and not worker._cancel.is_set(),
                     self, lambda: self._discard_branch(worker), readers=paused)

    def refresh_folders(self, chosen: list[tuple[Node, bool]]) -> None:
        """Read again only what Follow changes found changed (``gui/folder_refresh.py``)."""
        folder_refresh.refresh_folders(self, chosen)

    def _discard_branch(self, worker: ScanWorker) -> None:
        if worker is self._worker:
            if self._closing:
                self._worker = None
                self.scan_activity_changed.emit()
            else:
                self._branch_cancelled()
        self._release_scan(worker)

    def _branch_rescanned(self, old: Node, outcome: ScanOutcome, before: int) -> None:
        self._rescanning = None
        self._scan_ended()
        self.results.scan_bar.hide()
        new = self.results.replace_branch(old, outcome.result)
        self._update_actions()
        self.statusBar().showMessage(tr("rescan_done", name=new.name, before=format_size(before, self._unit),
                                        after=format_size(new.size, self._unit)), STATUS_TIMEOUT_MS)
        root = self.results.tree_model.root
        self._start_analysis(root, with_capacity=True, count=self.results.outcome.result.hard_links is not None)
        self._follow.adopt(root)
        if outcome.result.warnings:
            self.statusBar().showMessage(tr("scan_priority_warning", reason="; ".join(
                problem_text(reason) for reason in outcome.result.warnings)))
        self._retry_rescanned(succeeded=True)

    def _start_analysis(self, root: Node, *, with_capacity: bool, count: bool = False) -> None:
        """Summarise the changed tree on a worker; with ``count``, plan its counted hard-link totals first.

        A later tree change drops ``_analyser``, so an answer for an older tree is ignored.
        """
        worker: AnalyseWorker | CountWorker
        if count:
            worker = CountWorker(root, self)
            worker.ready.connect(lambda plan: not self._closing and self._analyser is worker
                                 and self.results.tree_model.root is root and self._counted(root, plan, with_capacity))
        else:
            worker = AnalyseWorker(root, self, partial=self.results.outcome.partial, with_capacity=with_capacity)
            worker.capacity_ready.connect(lambda ledger: not self._closing and self.results.tree_model.root is root
                                          and self._analyser is worker and self.results.set_capacity(ledger))
            worker.done.connect(lambda summary: not self._closing and self._analyser is worker
                                and self._summary_ready(summary))
        worker.finished.connect(lambda: self._analysis_ended(worker))
        worker.finished.connect(worker.deleteLater)
        self._analyser = worker
        self._analysers.add(worker)
        worker.start()
        self._update_actions()

    def _drop_analysis(self) -> None:
        """Forget the current analysis and stop it: its answer is for a tree that just changed.

        Both workers only read the tree, so a stopped one leaves nothing half-done; without the stop it
        went on over the whole tree, and closing the window or a later removal waited for it.
        """
        worker, self._analyser = self._analyser, None
        if worker is not None:
            worker.stop()

    def _analysis_ended(self, worker: AnalyseWorker | CountWorker) -> None:
        """Reports wait for the analysis: their actions follow it."""
        self._analysers.discard(worker)
        if not self._closing:
            self._update_actions()

    def _counted(self, root: Node, plan: HardLinkPlan, with_capacity: bool) -> None:
        self.results.apply_counted(plan)
        self._start_analysis(root, with_capacity=with_capacity)  # the counted chart categories follow

    def _summary_ready(self, summary: Summary) -> None:
        self.results.apply_summary(summary)

    def _show_scan_notes(self, outcome: ScanOutcome) -> None:
        """Index changes, then warnings, then failures: each later line takes the status bar from the earlier."""
        root = outcome.result.root
        kept = last_results.enabled(self.settings)
        if root.path and self.settings.value(last_results.RESUME_KEY) == "yes" and (
                kept or outcome.indexed and configured_index(self)):
            self.settings.setValue(last_results.ROOT_KEY, root.path)
        if outcome.saved is not None:
            self.statusBar().showMessage(last_results.notice_text(outcome), STATUS_TIMEOUT_MS)
        elif outcome.indexed and root.path and configured_index(self) and (delta := outcome.index_changes):
            self.statusBar().showMessage(tr("index_changes", added=format_count(delta.added),
                                            modified=format_count(delta.modified),
                                            removed=format_count(delta.removed)), STATUS_TIMEOUT_MS)
        if outcome.result.warnings:
            self.statusBar().showMessage(tr("scan_priority_warning", reason="; ".join(
                problem_text(reason) for reason in outcome.result.warnings)))
        if problems := getattr(self, "_scan_problems", ()):
            # Shown again once the results are up: showing them selects the root, whose status line
            # would otherwise replace a failure to save history or budgets before it was ever painted.
            self.statusBar().showMessage("; ".join(problems))

    def _scan_problem(self, text: str) -> None:
        """Show a failure beside the running scan and keep it for the finished scan's status line."""
        self._scan_problems.append(text)
        self.statusBar().showMessage(text)
        announce(self, text, urgent=True)

    def _retry_rescanned(self, *, succeeded: bool) -> None:
        """Tell a pending *Rescan and try again* (``gui/trash_retry.py``) that its folder rescan ended."""
        retry = getattr(self, "_retry", None)
        if retry is not None:
            retry.rescanned(succeeded)

    def _branch_cancelled(self) -> None:
        self._retry_rescanned(succeeded=False)
        self._refreshing = False  # stopping one folder stops the rest of a requested refresh: they stay on offer
        self._scan_ended()
        self._put_back()
        self.results.scan_bar.hide()
        self._update_actions()
        self.statusBar().showMessage(tr("scan_cancelled"), STATUS_TIMEOUT_MS)
        self._follow.resume()  # the results did not change: follow them on

    def _branch_failed(self, reason: str, node: Node) -> None:
        self._retry_rescanned(succeeded=False)
        self._refreshing = False
        refreshed, self._rescanning = self._rescanning, None
        self._scan_failed(reason, node.path)
        if refreshed is not None and self._follow.enabled and node.parent is not None:
            self._follow.retry([(node.parent, False)])  # its folder shows whether it is still there
        elif refreshed is not None:
            self._offer_again(*refreshed)
        self._follow.resume()

    def _put_back(self) -> None:
        """A changed folder whose refresh was stopped was not read: it is still to be refreshed."""
        refreshed, self._rescanning = self._rescanning, None
        if refreshed is None:
            return
        if self._follow.enabled:
            self._follow.retry([(refreshed[0], True)])
        else:
            self._offer_again(*refreshed)

    def _offer_again(self, node: Node, exact: bool) -> None:
        root = self.results.tree_model.root
        if root is None or not node.is_in(root):
            return
        self._trash_rescans = outermost((node, *self._trash_rescans))
        if exact:
            self._exact_rescans.add(node)
        self._update_refresh_notice()

    def _mark_changed(self, nodes: Sequence[Node], *, exact: bool = False) -> None:
        """Remember that an operation changed files in ``nodes``: offered for a rescan, never scanned unasked."""
        root = self.results.tree_model.root
        if root is None or self._closing:
            return
        self._trash_rescans = outermost(node for node in (*self._trash_rescans, *nodes) if node.is_in(root))
        if exact:
            self._exact_rescans.update(nodes)
        self._update_refresh_notice()
        QTimer.singleShot(0, self._rescan_after_trash)

    def _forget_changed(self) -> None:
        """Drop the changed folders on offer: a whole scan replaces them, or the window is closing."""
        self._trash_rescans.clear()
        self._exact_rescans.clear()
        self._rescanning = None
        self._refreshing = False
        self._update_refresh_notice()

    def _update_refresh_notice(self) -> None:
        offered = self.results.outcome is not None and not self._follow.enabled and not self._closing
        ready = self._worker is None and not self.operation_busy
        self.results.refresh_notice.show_pending(len(self._trash_rescans) if offered else 0, enabled=ready)

    def refresh_changed(self) -> None:
        """Rescan the folders changed since they were scanned, because the user asked for it."""
        if self._closing or self.operation_busy or self._worker is not None or not self._trash_rescans:
            return
        self._undo.expire()
        self._refreshing = True
        self._rescan_after_trash()

    def _apply_scan_preset(self, preset: ScanPreset) -> None:
        options = preset.options
        keys = ("include_hidden", "gentle_scan", "capture_file_times", "capture_owners",
                "exact_allocation", "count_hard_links")
        for (action, field), key in zip(SCAN_FLAGS, keys, strict=True):
            with QSignalBlocker(self._actions[action]):
                self._actions[action].setChecked(getattr(options, field))
            self.settings.setValue(key, getattr(options, field))
        self.settings.setValue(SCAN_WORKERS_KEY, options.workers)
        self.settings.setValue(EXCLUSIONS_KEY, list(options.exclude))
        if self._scan_defaults is not None:
            self._scan_defaults.workers, self._scan_defaults.exclude = options.workers, options.exclude
        self.path_edit.setText(preset.path)
        self.statusBar().showMessage(tr("presets_loaded", name=preset.name), STATUS_TIMEOUT_MS)

    def _clear_home_target(self) -> None:
        self._home_target = ""

    def choose_analysis(self, target: str) -> None:
        """Apply a shortcut only to this scan, unless the user switches pages first."""
        if target not in self.welcome.shortcuts or self._worker or self._closing or self.operation_busy:
            return
        folder = QFileDialog.getExistingDirectory(self, tr(target), self._last_path or os.path.expanduser("~"))
        if folder and not self._worker and not self._closing:
            self.start_scan(folder)
            if self._worker is not None:
                self._home_target = target

    def choose_folder(self) -> None:
        """Ask for a folder and scan it."""
        start = self._last_path or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, tr("choose_folder_title"), start)
        if folder:
            self.start_scan(folder)

    def restart_as_admin(self) -> None:
        """Start FileTree again as administrator (scanning the same folder) and close this copy.

        When the prompt is declined, this copy keeps running and says so.
        """
        if self._closing or self._settings_dialogs or self.operation_busy:
            return
        try:
            arguments = (self._restart_arguments() if self._restart_arguments is not None
                         else WorkspaceState((self.capture_restart_scope(),),
                                             options=(self.chosen_scan_options(),)).arguments())
        except ValueError as error:
            self.statusBar().showMessage(tr("elevate_failed", reason=str(error)), STATUS_TIMEOUT_MS)
            return
        if portable.enabled():
            arguments = ["--portable", *arguments]
        dialog = ElevationDialog(arguments, self)
        self._settings_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._settings_dialogs.discard(dialog)
            dialog.deleteLater()
            if not self._closing:
                self._update_actions()
        if self._closing:
            return
        if dialog.worker.started_copy:
            self.quit_application()
        else:
            message = (tr("elevate_failed", reason=dialog.worker.error) if dialog.worker.error is not None
                       else tr("elevate_declined"))
            self.statusBar().showMessage(message, STATUS_TIMEOUT_MS)

    def set_exclusions(self, patterns: list[str]) -> None:
        """Skip ``patterns`` from the next scan on, and remember them."""
        if self._scan_defaults is not None:
            self._scan_defaults.exclude = tuple(patterns)
        self.settings.setValue(EXCLUSIONS_KEY, patterns)

    def exclusions(self) -> list[str]:
        """The folder name patterns and folder paths that scans skip (the ``exclusions`` setting)."""
        if self._scan_defaults is not None:
            return list(self._scan_defaults.exclude)
        return exclusion_patterns(self.settings.value(EXCLUSIONS_KEY, []))

    def restore_scan_preferences(self, options: ScanOptions, defaults: ScanDefaults) -> None:
        """Apply captured choices without emitting preference writes or starting any operation."""
        self._scan_defaults = defaults
        for action, field in SCAN_FLAGS:
            with QSignalBlocker(self._actions[action]):
                self._actions[action].setChecked(getattr(options, field))

    def _scan_options(self, *, exact_allocation: bool = False) -> ScanOptions:
        options = self.chosen_scan_options(exact_allocation=exact_allocation)
        return limit_scan(options) if self._actions["low_memory"].isChecked() else options

    def set_low_memory(self, enabled: bool) -> None:
        """Remember low-memory mode and apply it to whole-tree readers and thumbnail caches now."""
        self.settings.setValue(LOW_MEMORY_KEY, enabled)
        INVENTORIES.resize(inventory_slots(enabled))
        set_icon_budget(icon_budget(enabled))

    def chosen_scan_options(self, *, exact_allocation: bool = False) -> ScanOptions:
        """The user's own scan choices, before low-memory mode limits them; presets and restarts keep these."""
        return ScanOptions(include_hidden=self._actions["hidden"].isChecked(), exclude=tuple(self.exclusions()),
                           gentle=self._actions["gentle"].isChecked(),
                           workers=(self._scan_defaults.workers if self._scan_defaults is not None
                                    else read_workers(self.settings)),
                           file_times=self._actions["capture_file_times"].isChecked(),
                           windows_owners=self._actions["capture_owners"].isChecked(),
                           exact_windows_allocation=exact_allocation or self._actions["exact_allocation"].isChecked(),
                           count_hard_links=self._actions["count_hard_links"].isChecked(),
                           adaptive=self._actions["auto_cpu"].isChecked(),
                           mft=self._actions["mft_scan"].isChecked())

    def configure_workers(self) -> None:
        """Persist bounded concurrency for new scans and branch rescans, leaving running workers alone."""
        value, accepted = QInputDialog.getInt(self, tr("action_scan_workers"),
                                             tr("workers_prompt", default=DEFAULT_WORKERS),
                                             self.chosen_scan_options().workers, 1, _MAX_SCAN_WORKERS, 1)
        if accepted:
            self.set_workers(value)

    def set_workers(self, value: int) -> None:
        """Read with ``value`` threads from the next scan on, and remember it."""
        if self._scan_defaults is not None:
            self._scan_defaults.workers = value
        self.settings.setValue(SCAN_WORKERS_KEY, value)

    def choose_saved_scan(self) -> None:
        """Ask for a saved scan (a Folder tree JSON export) and compare the scan on screen with it."""
        if self.results.outcome is None or self._worker is not None:
            return
        start = str(self.settings.value("export_dir", os.path.expanduser("~")))
        file, _ = QFileDialog.getOpenFileName(self, tr("compare_title"), start, tr("json_filter"))
        if file:
            self.results.compare_with(file)
