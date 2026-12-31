"""The tools, reviews and settings opened from the menus."""

from __future__ import annotations

import os
from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from je_file_tree import __version__
from je_file_tree.core.formatting import format_count
from je_file_tree.core.hidden_space import can_explain
from je_file_tree.core.history import ScanHistory
from je_file_tree.gui import folder_refresh, shell_integration
from je_file_tree.core.node import Node
from je_file_tree.gui.bin_dialog import BinDialog
from je_file_tree.gui.cache_report import CacheReportDialog
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog
from je_file_tree.gui.command_palette import CommandPalette, ShortcutsDialog
from je_file_tree.gui.dev_tools import DevToolsDialog
from je_file_tree.gui.diagnostics import ProblemNotice
from je_file_tree.gui.disks_dialog import DisksDialog
from je_file_tree.gui.exclusions_dialog import ExclusionsDialog
from je_file_tree.gui.file_times import FileTimesDialog
from je_file_tree.gui.git_history import GitHistoryDialog
from je_file_tree.gui.help_dialog import HelpDialog
from je_file_tree.gui.hidden_space_dialog import HiddenSpaceDialog
from je_file_tree.gui.history import HistoryDialog, HistorySettings, history_folder, history_limit
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.live_compare import LiveCompareDialog
from je_file_tree.gui.media_distribution import MediaDialog, MediaRefresh
from je_file_tree.gui.problem_files import ProblemFilesDialog
from je_file_tree.gui.problem_report import ProblemReportDialog
from je_file_tree.gui.projects import ProjectsDialog
from je_file_tree.gui.recent_actions import RecentActions, dispatch_request
from je_file_tree.gui.put_back import PutBackHost
from je_file_tree.gui.reclaim_dialog import ReclaimDialog, reclaim_sources
from je_file_tree.gui.remote_scan import RemoteScanDialog
from je_file_tree.gui.scan_overview import ScanOverviewDialog
from je_file_tree.gui.scan_presets import ScanPresetsDialog
from je_file_tree.gui.settings_dialog import SettingsDialog
from je_file_tree.gui.shell_dialog import ShellIntegrationDialog
from je_file_tree.gui.special_files import SpecialFilesDialog
from je_file_tree.gui.tree_expand import collapse_all, expand_below
from je_file_tree.gui.virtual_disks import VirtualDisksDialog
from je_file_tree.gui.volumes import VolumesDialog
from je_file_tree.gui.window_settings import CLEANUP_POLICY_KEY, RESULTS_PAGE, STATUS_TIMEOUT_MS


class DialogActions:
    """Part of ``MainWindow``: the tools, reviews and settings opened from the menus."""

    def show_virtual_disks(self) -> None:
        """Own virtual-disk reviews and rebuild the full captured root after attempted compaction."""
        if self._worker is not None or self.operation_busy or self.results.outcome is None:
            return
        outcome = self.results.outcome
        dialog = VirtualDisksDialog(outcome.result.root, self._unit, self, partial=outcome.partial,
                                    journal=self._journal if outcome.result.root.path is not None else None)
        dialog.selected.connect(self.results.select_node)
        dialog.execution_requested.connect(self._undo.expire)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            dialog.deleteLater()
            self._update_actions()
        if not self._closing and dialog.changed and self.results.outcome is outcome:
            self._drop_analysis()
            self.results.clear_capacity()
            self._bin_labels.refresh()
            self._mark_changed([outcome.result.root])
        elif self._trash_rescans:
            self._rescan_after_trash()

    def show_programs(self) -> None:
        """Open the Programs tab: installed programs and games with their sizes, read on a worker."""
        if self.results.outcome is not None:
            self.results.show_programs()

    def expand_tree(self) -> None:
        """Open every folder below the selected folder, or the whole tree, up to ``EXPAND_LIMIT`` folders."""
        if self.results.outcome is None:
            return
        node = self.results.selected_node()
        self.expand_folder(node if node is not None and node.is_dir else None)

    def expand_folder(self, node: Node | None) -> None:
        """Open every folder below ``node`` (the whole tree when None) in the folder tree, bounded."""
        tree = self.results.tree
        index = self.results.tree_filter.index_for(node) if node is not None else None
        if index is not None and not index.isValid():
            return  # no longer in the shown scan, or hidden by the tree's filter
        opened, whole = expand_below(tree, index)
        if not whole:
            self.statusBar().showMessage(tr("tree_expand_limited", count=format_count(opened)))

    def collapse_tree(self) -> None:
        """Close every folder of the folder tree."""
        collapse_all(self.results.tree)

    def show_leftovers(self) -> None:
        """Open the Programs tab on its page of possible leftovers of uninstalled programs."""
        if self.results.outcome is not None:
            self.results.show_programs()
            self.results.programs.show_leftovers()

    def configure_history(self) -> None:
        """Persist enable/cap changes only after OK; the running scan retains its captured configuration."""
        dialog = HistorySettings(self.settings, self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.settings.setValue("history_enabled", dialog.enabled.isChecked())
                self.settings.setValue("history_limit_mib", dialog.limit.value())
                self.settings.setValue("history_days", dialog.days.value())
        finally:
            dialog.deleteLater()

    def configure_scan_presets(self) -> None:
        """Manage named choices; loading changes inputs but never starts or replaces a scan."""
        if self._worker is not None or self.operation_busy or self._closing or self._settings_dialogs:
            return
        try:
            scope = self.capture_scan_scope()
            dialog = ScanPresetsDialog(self.settings, scope if isinstance(scope, str) else "",
                                       self.chosen_scan_options(), self)
        except (ValueError, TypeError, RecursionError):
            QMessageBox.warning(self, tr("action_scan_presets"), tr("presets_read_failed"))
            return
        self._settings_dialogs.add(dialog)
        self._update_actions()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.chosen is not None and not self._closing:
                self._apply_scan_preset(dialog.chosen)
        finally:
            dialog.shutdown()
            self._settings_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()

    def show_hidden_space(self) -> None:
        """Say where the space of a scanned drive went that is in no file."""
        outcome = self.results.outcome
        if (self._closing or self._worker is not None or self.operation_busy or outcome is None
                or not can_explain(outcome.result.root, outcome.capacity)):
            return
        dialog = HiddenSpaceDialog(outcome.result.root, outcome.capacity, self._unit, self)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()

    def show_cache_report(self) -> None:
        """Review scanned application data separately from reclaimable space."""
        outcome = self.results.outcome
        if self._closing or self._worker is not None or self.operation_busy or outcome is None:
            return
        partial = outcome.partial or outcome.capacity is None or not outcome.capacity.coverage.complete
        panel = self.results.cleanup
        if panel.busy:
            return
        dialog = CacheReportDialog(outcome.result.root, panel.groups, self._cleanup_policy, self._unit, partial, self)
        dialog.selected.connect(self.results.select_node)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            dialog.deleteLater()
            self._update_actions()

        if not accepted or self._closing or self.results.outcome is not outcome:
            return
        if dialog.focus_node is not None and dialog.focus_node.is_in(outcome.result.root):
            self.results.select_node(dialog.focus_node)
        elif dialog.requested and not panel.busy:
            visible = {node for group in panel.groups for node in group.nodes}
            if all(node in visible and node.is_in(outcome.result.root) for node in dialog.requested):
                self.move_to_trash(dialog.requested, review=True)

    def show_media_distribution(self) -> None:
        """Keep the scanned tree stable until the opt-in header reader has stopped."""
        self._media_survey()

    def _media_survey(self, changes: MediaRefresh | None = None) -> None:
        """Open the media page. While it is open it holds the scan: new scans and file operations wait."""
        outcome = self.results.outcome
        if self.results.media_view() is not None:
            self.pages.setCurrentIndex(RESULTS_PAGE)
            self.results.tabs.setCurrentWidget(self.results.media_page)
            return
        if self._closing or self._worker is not None or self.operation_busy or outcome is None:
            return
        partial = outcome.partial or outcome.capacity is None or not outcome.capacity.coverage.complete
        dialog = MediaDialog(outcome.result.root, self._unit, partial=partial, parent=self)
        dialog.setWindowFlags(Qt.WindowType.Widget)  # a page of the workspace, not a window
        self._path_dialogs.add(dialog)
        if changes is not None:
            dialog.resume_changes(changes)
        dialog.finished.connect(lambda result, dialog=dialog: self._media_closed(dialog, result))
        self.pages.setCurrentIndex(RESULTS_PAGE)
        self.results.host_media(dialog)
        self._update_actions()

    def _media_closed(self, dialog: MediaDialog, result: int) -> None:
        """The media page was closed: release the scan, then act on what it asked for."""
        if dialog not in self._path_dialogs:
            return  # already released
        accepted = result == QDialog.DialogCode.Accepted
        dialog.shutdown()
        self._path_dialogs.discard(dialog)
        self.results.release_media(dialog)
        dialog.deleteLater()
        self._update_actions()
        if not self._closing and self.results.tabs.currentWidget() is self.results.media_page:
            self.results.navigation.step(-1)  # Close returns to the last page
        if (plan := getattr(dialog, "requested_changes", None)) and self.results.tree_model.root is dialog.root:
            root = dialog.root

            def reopen() -> None:
                if self.results.tree_model.root is root and not self._closing:
                    self._media_survey(plan)

            if not self._closing:
                folder_refresh.refresh_folders(self, [(folder, False) for folder in plan.changes.folders],
                                               completed=reopen)
            return
        distribution = getattr(dialog, "distribution", None)
        if distribution is not None and not self._closing and self.results.tree_model.root is dialog.root:
            self.results.search.observed("media", distribution.entries)

        # Release the source reader before the normal protection review and confirmation.
        if accepted and dialog.requested_trash and not self._closing and self.results.tree_model.root is dialog.root:
            self.move_to_trash(dialog.requested_trash, review=True)

    def show_file_times(self) -> None:
        """Query optional recorded file dates on an owned worker, without opening scanned payloads."""
        if self._worker is not None or self.operation_busy or self.results.outcome is None:
            return
        outcome = self.results.outcome
        dialog = FileTimesDialog(outcome.result.root, self._unit, partial=outcome.partial, parent=self)
        dialog.selected.connect(self.results.select_node)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def _program_history(self, node: Node) -> None:
        outcome = self.results.outcome
        if outcome is not None and node.is_in(outcome.result.root):
            self.results.select_node(node)
            if self.results.selected_node() is node:
                self.show_history()

    def show_history(self) -> None:
        """Review local history for the full current root and reuse the Changes worker for comparison."""
        context = self.folder_context()
        if context.node is None:
            return
        root = self.results.outcome.result.root
        store = ScanHistory(history_folder(), max_bytes=history_limit(self.settings) * 1024 * 1024)
        folder = context.node
        relative = os.path.relpath(folder.path, root.path)
        dialog = HistoryDialog(store, root.path, self._unit, self.results.history_page,
                               folder="" if relative == "." else relative, loaded_root=root)
        dialog.setWindowFlags(Qt.WindowType.Widget)  # a page of the workspace, not a window
        dialog.compare_requested.connect(self.results.compare_saved)
        dialog.finished.connect(lambda _result: self.results.navigation.step(-1))  # Close returns to the last page
        self.results.host_history(dialog)

    def show_bins(self) -> None:
        """Review OS bin metadata and exact-scope emptying after two explicit questions."""
        if self._worker is not None or self.operation_busy:
            return
        dialog = BinDialog(self._unit, self, host=PutBackHost(self._journal, self._protected))
        requested: list[str] = []
        restored: set[str] = set()
        dialog.scan_requested.connect(requested.append)
        dialog.emptied.connect(self._bin_emptied)
        dialog.restored.connect(restored.update)
        self._path_dialogs.add(dialog)
        self._update_actions()
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._path_dialogs.discard(dialog)
            self._update_actions()
            dialog.deleteLater()
            self.refresh_bin_labels()
        if restored:
            self._tell_peers_of(restored)
            if not self._closing:
                self._bin_emptied("")  # the drive's figures changed the same way
                self._changed_elsewhere(restored)
        if requested and not self._closing:
            self.start_scan(requested[-1])

    def _bin_emptied(self, _root: str) -> None:
        self._drop_analysis()
        self.results.clear_capacity()

    def show_volumes(self) -> None:
        """Show mounted volumes and scan an explicitly activated root."""
        if self._worker is not None or self.operation_busy:
            return
        dialog = VolumesDialog(self._unit, self, settings=self.settings)
        dialog.reserve_changed.connect(self.welcome.refresh_drives)
        dialog.scan_requested.connect(self.start_scan)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def show_disks(self) -> None:
        """Show the physical disks, their health and partitions; nothing on a disk is changed."""
        if self._worker is not None or self.operation_busy:
            return
        dialog = DisksDialog(self._unit, self)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def edit_exclusions(self) -> None:
        """Edit the folders to skip while scanning; they apply from the next scan."""
        dialog = ExclusionsDialog(self.exclusions(), self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            patterns = dialog.patterns()
        finally:
            dialog.deleteLater()  # parented to the window: without this, every opening stays alive until it closes
        self.set_exclusions(patterns)
        self.statusBar().showMessage(tr("exclusions_saved", count=format_count(len(patterns))), STATUS_TIMEOUT_MS)

    def show_settings(self) -> None:
        """Every setting in one window; it changes them through the menu actions."""
        dialog = SettingsDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def edit_shortcuts(self) -> None:
        """Choose the keys of menu commands; every tab uses them."""
        dialog = ShortcutsDialog(self._shortcuts, self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def show_palette(self) -> None:
        """Find a menu command by typing and run it exactly as its menu entry would."""
        pages = (self.results.navigation.page_commands(lambda: self.pages.setCurrentIndex(RESULTS_PAGE))
                 if self.results.outcome is not None else [])
        dialog = CommandPalette(self.menuBar(), self, settings=self.settings, actions=self._actions, extra=pages)
        try:
            chosen = dialog.chosen if dialog.exec() == QDialog.DialogCode.Accepted else None
        finally:
            dialog.deleteLater()
        if chosen is not None:
            chosen.trigger()

    def edit_cleanup_policy(self) -> None:
        """Preview and save clean-up settings independently of scan exclusions."""
        self._edit_cleanup_exclusions(())

    def _edit_cleanup_exclusions(self, paths: tuple[str, ...]) -> None:
        if self._worker is not None or self.operation_busy:
            return
        dialog = CleanupPolicyDialog(self._cleanup_policy, self.results.tree_model.root, self._unit, self)
        try:
            dialog.show_hits(self.settings)
            if paths:
                dialog.propose_exclusions(paths)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._cleanup_policy = dialog.policy()
                self.settings.setValue(CLEANUP_POLICY_KEY, self._cleanup_policy.dumps())
                self.results.cleanup.set_policy(self._cleanup_policy)
                self.results.ai.set_policy(self._cleanup_policy)
                self.results.git.set_policy(self._cleanup_policy)
                self.statusBar().showMessage(tr("policy_saved"), STATUS_TIMEOUT_MS)
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def edit_shell_integration(self) -> None:
        """Keep the native settings worker and modal guard owned until every request joins."""
        if (self._closing or self._settings_dialogs or self.operation_busy
                or not shell_integration.supported()):
            return
        dialog = ShellIntegrationDialog(self)
        self._settings_dialogs.add(dialog)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._settings_dialogs.discard(dialog)
            dialog.deleteLater()

    def show_special_files(self) -> None:
        """Explain cloud and special file metadata without reading or downloading any contents."""
        outcome = self.results.outcome
        if outcome is None or self._worker is not None or self.operation_busy:
            return
        self._run_survey(SpecialFilesDialog(outcome.result.root, self._unit, parent=self,
                                            partial=outcome.partial or bool(outcome.result.errors)))

    def show_problem_files(self) -> None:
        """List empty files, dead links, long paths and unusable names among the scanned entries."""
        outcome = self.results.outcome
        if outcome is None or self._worker is not None or self.operation_busy:
            return
        self._run_survey(ProblemFilesDialog(outcome.result.root, self._unit, parent=self,
                                            partial=outcome.partial or bool(outcome.result.errors)))

    def show_remote_scan(self) -> None:
        """Measure a folder of another computer over SSH; its saved scan can then be compared."""
        dialog = RemoteScanDialog(self.settings, self._unit, self)
        chosen: list[str] = []
        dialog.compare_requested.connect(chosen.append)
        self._settings_dialogs.add(dialog)  # quitting from the tray ends the connection instead of waiting for it
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            self._settings_dialogs.discard(dialog)
            dialog.deleteLater()
        if chosen and not self._closing:
            self.show_scan_overview(chosen)

    def show_scan_overview(self, files: Sequence[str] = ()) -> None:
        """Put saved scans of several computers side by side; they grant no file operation here."""
        if self._closing:
            return
        dialog = ScanOverviewDialog(self._unit, self)
        self._settings_dialogs.add(dialog)
        try:
            dialog.add_files(files)
            dialog.exec()
        finally:
            dialog.shutdown()
            self._settings_dialogs.discard(dialog)
            dialog.deleteLater()

    def show_dev_tools(self) -> None:
        """Show what development tools keep in the scan and their own commands; nothing is run."""
        outcome = self.results.outcome
        if outcome is None or self._worker is not None or self.operation_busy:
            return
        coverage = outcome.capacity.coverage if outcome.capacity is not None else None
        self._run_survey(DevToolsDialog(outcome.result.root, self._unit, parent=self, coverage=coverage,
                                        partial=outcome.partial))

    def _run_survey(self, dialog: SpecialFilesDialog | ProblemFilesDialog | DevToolsDialog) -> None:
        dialog.selected.connect(self.results.select_node)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def compare_live_folders(self) -> None:
        """Choose two existing folders for an independent read-only comparison."""
        if self._worker is not None or self.operation_busy:
            return
        left = QFileDialog.getExistingDirectory(self, tr("compare_choose_left"), self._last_path or "")
        if not left:
            return
        right = QFileDialog.getExistingDirectory(self, tr("compare_choose_right"), left)
        if not right:
            return
        dialog = LiveCompareDialog((left, right), self._unit, self)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def show_git_history(self) -> None:
        """Inspect the selected working folder's largest reachable Git history objects."""
        outcome = self.results.outcome
        if outcome is None or self._worker is not None or self.operation_busy:
            return
        self.show_git_history_for(self.results.selected_node() or outcome.result.root)

    def show_git_history_for(self, node: Node) -> None:
        """Inspect ``node``'s working folder for its largest reachable Git history objects."""
        if self.results.outcome is None or self._worker is not None or self.operation_busy:
            return
        folder = node if node.is_dir else node.parent
        if folder is None or folder.path is None or folder.is_link:
            return
        if folder.name == ".git" and folder.parent is not None:
            folder = folder.parent
        dialog = GitHistoryDialog(folder.path, self._unit, self)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def show_projects(self) -> None:
        """Explain recorded project/generated bytes and review only current-policy eligible entries."""
        outcome = self.results.outcome
        if outcome is None or self._worker is not None or self.operation_busy:
            return
        coverage = outcome.capacity.coverage if outcome.capacity is not None else None
        dialog = ProjectsDialog(outcome.result.root, self._unit, self._cleanup_policy,
                                partial=outcome.partial, coverage=coverage, parent=self)
        dialog.selected.connect(self.results.select_node)
        dialog.review_requested.connect(lambda nodes: self.move_to_trash(nodes, review=True))
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def show_reclaim(self) -> None:
        """Plan how to free a chosen amount; the checked entries go only through ``move_to_trash``."""
        sources = reclaim_sources(self.results)
        if sources is None or sources.root.path is None or self._worker is not None or self.operation_busy:
            return
        dialog = ReclaimDialog(sources, self._unit, self)
        dialog.selected.connect(self.results.select_node)
        dialog.review_requested.connect(lambda nodes: self.move_to_trash(nodes, review=True))

        def refresh() -> None:
            dialog.update_sources(reclaim_sources(self.results))

        self.results.cleanup.summary_changed.connect(refresh)
        try:
            dialog.exec()
        finally:
            self.results.cleanup.summary_changed.disconnect(refresh)
            dialog.deleteLater()

    def show_help(self) -> None:
        """Open the how-to-use window beside the main window, without blocking it (UI plan #307).

        Read-only tools and help do not block the window; reviews that change files stay modal. A second
        request raises the open help window instead of opening another.
        """
        dialog = getattr(self, "_help_dialog", None)
        if dialog is None:
            dialog = HelpDialog(self, self.text_size_menu)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.destroyed.connect(lambda _object=None: setattr(self, "_help_dialog", None))
            self._help_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_recent_actions(self) -> None:
        """Show retained results. Only an explicit request goes back to the guarded operation path."""
        dialog = RecentActions(self._journal, self)
        dialog.enable_requests(self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                dispatch_request(self, dialog)
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def show_folder_budgets(self) -> None:
        """Open the shared manager even when no contextual folder is available."""
        if self._budget_show is None:
            return
        context = self.folder_context()
        self._budget_show(context.node.path if context.node is not None else "")

    def show_problem_report(self) -> None:
        """Open the recorded errors beside the window; looking at them ends the notice in the status bar."""
        if self._problem_notice is not None:
            self._problem_notice.hide()
        dialog = ProblemReportDialog(self.settings, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()

    def show_problem_notice(self, key: str) -> None:
        """Say in the status bar that a report is available; a later problem rewords the same line."""
        if self._problem_notice is None:
            self._problem_notice = ProblemNotice(self, key)
        self._problem_notice.key = key
        self._problem_notice.retranslate()
        self._problem_notice.show()

    def show_about(self) -> None:
        """Show the version."""
        QMessageBox.about(self, tr("action_about"), tr("about_text", version=__version__))
