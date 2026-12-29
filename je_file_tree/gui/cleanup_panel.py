"""The Clean up tab's suggestions: groups of places whose contents can usually go, found after every scan."""

from __future__ import annotations

from dataclasses import replace
from html import escape
from pathlib import Path
import time

from PySide6.QtCore import QDir, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPaintEvent, QPainter
from PySide6.QtWidgets import (
    QBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from je_file_tree.core.cleanup import CleanupGroup, GroupReasons
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.cleanup_risk import PathDecisions
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.incremental_cleanup import CleanupAnalysis
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui import grouped_list
from je_file_tree.gui.activity_row import ActivityRow
from je_file_tree.gui.group_cards import GroupActions
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.cleanup_refresh import CleanupRefresh, CleanupSelection, selected_entries
from je_file_tree.gui.cleanup_tools import CleanupModel, CleanupTools
from je_file_tree.gui.cleanup_text import candidate_details, explanation, title
from je_file_tree.gui.bin_labels import bin_caption
from je_file_tree.gui.scan_worker import CleanupWorker, wait_for
from je_file_tree.gui.tree_model import NODE_ROLE


class _BinTotals(QLabel):
    """Wrap the status, shortening only the drive path and optional OS error when necessary."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self._root = self._summary = self._error = ""

    def set_snapshot(self, root: str, usage: TrashUsage | None, unit: str) -> None:
        """Keep the original plain text available to accessibility tools and on hover."""
        text = bin_caption(root, usage, unit)
        self._root = QDir.toNativeSeparators(root)
        error = usage.error if root and usage and not usage.complete else ""
        self._summary = text.removesuffix("\n" + error)
        self._error = " ".join(error.splitlines())
        self.setText(text)
        self.setAccessibleName(text)
        details = "<br>".join(escape(text).splitlines())
        self.setToolTip(f"<p>{details}</p><p>{escape(tr('bin_labels_hint'))}</p>")

    def _display(self, width: int) -> str:
        if not self._root:
            return self._summary
        metrics = self.fontMetrics()
        root = metrics.elidedText(" ".join(self._root.splitlines()), Qt.ElideMiddle, max(1, width // 2))
        summary = self._summary.replace(self._root, root, 1)
        if self._error:
            summary += "\n" + metrics.elidedText(self._error, Qt.ElideRight, max(1, width))
        return summary

    def caption_width(self) -> int:
        """Measure only the status line for sharing space, never for sizing the window."""
        return self.fontMetrics().horizontalAdvance(self._summary)

    def sizeHint(self) -> QSize:
        """Do not let a long path or an OS error enlarge the window."""
        return self.minimumSizeHint()

    def minimumSizeHint(self) -> QSize:
        return QSize(self.fontMetrics().height() * 4, self.fontMetrics().height())

    def heightForWidth(self, width: int) -> int:
        return self.fontMetrics().boundingRect(0, 0, width, 0, Qt.TextWordWrap, self._display(width)).height()

    def paintEvent(self, event: QPaintEvent) -> None:
        with QPainter(self) as painter:
            painter.setPen(self.palette().color(self.foregroundRole()))
            flags = int(Qt.AlignVCenter) | int(Qt.TextWordWrap)
            painter.drawText(self.contentsRect(), flags, self._display(self.width()))


class _CleanupTotals(QHBoxLayout):
    """Share one line when both captions fit, otherwise give the selection its own row."""

    def __init__(self, total: QLabel, bins: _BinTotals, refresh: QPushButton) -> None:
        super().__init__()
        self._total, self._bins, self._refresh = total, bins, refresh
        total.setMinimumWidth(1)
        self.addWidget(total)
        self._bin_row = QHBoxLayout()
        self._bin_row.addWidget(bins, 1)
        self._bin_row.addWidget(refresh)
        self.addLayout(self._bin_row, 1)

    def setGeometry(self, rect: QRect) -> None:
        """Avoid a tall strip of words when even the bin label and button barely fit."""
        room = rect.width() - self._refresh.sizeHint().width() - self._bin_row.spacing()
        selected = self._total.fontMetrics().horizontalAdvance(self._total.text())
        direction = QBoxLayout.Direction
        stacked = selected + self.spacing() + self._bins.caption_width() > room
        narrow = stacked and room < self._bins.fontMetrics().height() * 7
        if stacked != self._total.wordWrap():
            self._total.setWordWrap(stacked)
        self._bin_row.setDirection(direction.TopToBottom if narrow else direction.LeftToRight)
        self.setDirection(direction.TopToBottom if stacked else direction.LeftToRight)
        super().setGeometry(rect)


class CleanupPanel(QWidget):
    """The suggestions of ``core.cleanup``, one group per kind, with buttons to select them for Delete.

    A ``CleanupWorker`` finds them when a scan is shown (``set_root``) and again after the tree
    changed (``refresh``); only the latest search is shown.
    """

    review_requested = Signal(object)
    queue_requested = Signal(object)
    bins_requested = Signal()
    bin_refresh_requested = Signal()
    summary_changed = Signal()
    rules_matched = Signal(object, float)
    live_refresh_finished = Signal()
    reclaim_requested = Signal()
    policy_requested = Signal()
    exclusions_requested = Signal(object)
    cache_report_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.unit = AUTO_UNIT
        self.model = CleanupModel(self)
        self.view = grouped_list.build_view(self.model)
        grouped_list.open_groups_when_shown(self.view)  # the tab is usually hidden when suggestions arrive
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        # a long line would otherwise claim its whole width and squeeze the folder tree beside the tabs
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.coverage_banner = QLabel()
        self.coverage_banner.setWordWrap(True)
        self.coverage_banner.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._coverage: Coverage | None = None
        self._partial = False
        self._policy = CleanupPolicy()
        self.select_all, self.select_group = QPushButton(), QPushButton()
        self.review, self.defer, self.restore = QPushButton(), QPushButton(), QPushButton()
        self.review.clicked.connect(self.review_selection)
        self.defer.clicked.connect(self.defer_selection)
        self.restore.clicked.connect(self.restore_deferred)
        self.exclude, self.exclude_profile, self.cache_report = QPushButton(), QPushButton(), QPushButton()
        self.exclude.clicked.connect(self._exclude_selected)
        self.exclude_profile.clicked.connect(self._exclude_profile)
        self.cache_report.clicked.connect(self.cache_report_requested)
        self.bins, self.reclaim, self.policy_button = QPushButton(), QPushButton(), QPushButton()
        self.bins.clicked.connect(self.bins_requested)
        self.reclaim.clicked.connect(self.reclaim_requested)
        self.policy_button.clicked.connect(self.policy_requested)
        self.bin_refresh = QPushButton()
        self.bin_refresh.clicked.connect(self.bin_refresh_requested)
        self.bin_totals = _BinTotals()
        self._bin_root, self._bin_usage = "", None
        self.select_all.clicked.connect(self.select_all_entries)
        self.select_group.clicked.connect(self.select_current_group)
        self.view.selectionModel().currentChanged.connect(lambda _current, _previous: self._group_button())
        self._root: Node | None = None
        self._groups: list[CleanupGroup] = []
        self._listed: list[CleanupGroup] = []
        self._original: list[CleanupGroup] | None = None
        self._deferred: set[Node] = set()
        self._analysis: CleanupAnalysis | None = None
        self._live: CleanupRefresh | None = None
        self._current: CleanupWorker | None = None
        self._running: set[CleanupWorker] = set()
        self._assemble()
        self.retranslate()
        self._rebuild()

    def _remember_expansion(self, index: QModelIndex, expanded: bool) -> None:
        if not index.isValid() or index.internalId() or index.row() >= len(self._listed):
            return
        key = self._listed[index.row()].key
        if expanded:
            self.selection.collapsed.discard(key)
        else:
            self.selection.collapsed.add(key)

    def _assemble(self) -> None:
        self.selection = CleanupSelection()
        self.view.expanded.connect(lambda index: self._remember_expansion(index, True))
        self.view.collapsed.connect(lambda index: self._remember_expansion(index, False))
        self._protected: list[CleanupGroup] = []
        self._decisions: PathDecisions | None = None
        self.tools = CleanupTools(self)
        self.view.cleanup_checks = True
        self.view.check_all_requested.connect(self.tools.check_all)
        self.actions = GroupActions(self.view, "cleanup", (self.review, self.select_group, self.select_all,
                                    self.defer, self.restore, self.exclude, self.exclude_profile, self.reclaim,
                                    self.policy_button, self.cache_report, self.bins), inline=3)
        self.review.setProperty("role", "primary")  # the one action the page leads with
        self.view.selectionModel().selectionChanged.connect(self._selection_actions)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self.actions)
        layout.addWidget(self.tools)
        summary = QHBoxLayout()
        summary.setSpacing(2)
        summary.addWidget(self.status, 1)
        summary.addWidget(self.tools.reset)
        layout.addLayout(summary)
        layout.addWidget(self.coverage_banner)
        layout.addLayout(_CleanupTotals(self.tools.total, self.bin_totals, self.bin_refresh))
        layout.addWidget(self.view, 3)
        self.activity = ActivityRow()
        layout.addWidget(self.activity)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setMinimumHeight(0)
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        layout.addWidget(self.details, 1)
        self.view.selectionModel().currentChanged.connect(self._inspect)

    def _inspect(self) -> None:
        """Inspect on focus without submitting, checking or opening a source path."""
        current = self.view.currentIndex()
        row = current.parent().row()
        if self.busy or not 0 <= row < len(self._listed) or not 0 <= current.row() < len(self._listed[row].nodes):
            self.activity.inspect()
            self.details.clear()
            self.details.hide()
            return
        group = self._listed[row]
        node = group.nodes[current.row()]
        self.activity.inspect(node, group.key)
        self.details.setPlainText(candidate_details(node, group.key, group.details, self.unit))
        self.details.setMaximumHeight(self.details.fontMetrics().lineSpacing() * 5 + 12)
        self.details.setVisible(True)

    @property
    def groups(self) -> list[CleanupGroup]:
        """The groups on screen, the largest first."""
        return [] if self._live else self._groups

    @property
    def busy(self) -> bool:
        """Whether a search for suggestions is running whose result will be shown."""
        return self._current is not None or self._live is not None

    @property
    def analysis_current(self) -> bool:
        """Whether redundant watch notifications can skip age and policy analysis."""
        data = self._analysis
        return data is not None and data.policy == self._policy and data.observed <= time.time() < data.expires

    @property
    def proposal_summary(self) -> tuple[int, int] | None:
        """Captured proposal count/bytes, or None until this root has a completed analysis."""
        return None if self.busy else self.display_summary

    @property
    def display_summary(self) -> tuple[int, int] | None:
        """Last completed totals for display only, including during live updates."""
        if self._root is None or self._coverage is None:
            return None
        return sum(len(group.nodes) for group in self._groups), sum(group.size for group in self._groups)

    def hold_results(self) -> bool:
        """Keep visible rows inert until fresh suggestions replace them."""
        self.stop()
        if self._live is None and self._coverage is not None:
            self._live = CleanupRefresh(self.view, self._listed, self.selection, self._deferred, self._groups)
            self.model.nodes_available = False
            self.model.capture_invalidated.emit()
            self._update_status()
        return self._live is not None

    def set_root(self, root: Node | None, *, partial: bool = False) -> None:
        """Only a held scan of the same location may reuse the previous view state."""
        if root is None or self._root is None or root.path != self._root.path:
            self._live = None
        self._root = root
        self._partial = partial
        self.set_bin_metadata("", None)
        self.refresh()

    def refresh(self, *, changed: tuple[Node, ...] | None = None, interactive: bool = False) -> None:
        """Start a fresh analysis, preserving rows only during a follow-changes publication."""
        self.stop()
        previous, self._analysis = self._analysis, None
        if self._live is None:
            self.model.nodes_available = True
            self._original = None
            self._deferred.clear()
            self.selection = CleanupSelection()
            self._decisions = None
            self._protected.clear()
            self._groups = []
            self._coverage = None
            self._rebuild()
        if self._root is None:
            return
        worker = CleanupWorker(self._root, self, policy=self._policy,
                               previous=previous if changed is not None else None, changed=changed)
        worker.decisions = self._decisions
        worker.interactive = interactive
        worker.failed.connect(lambda reason: self._failed(worker, reason))
        worker.done.connect(lambda groups, coverage: self._show(worker, groups, coverage))
        worker.finished.connect(lambda: self._finished(worker))
        self._current = worker
        self._running.add(worker)
        self._update_status()
        worker.start()

    def _finished(self, worker: CleanupWorker) -> None:
        self._running.discard(worker)
        worker.deleteLater()

    def set_bin_metadata(self, root: str, usage: TrashUsage | None) -> None:
        """Show the scanned drive's independently queried bin metadata, outside cleanup suggestions."""
        self._bin_root, self._bin_usage = root, usage
        self.bin_totals.set_snapshot(root, usage, self.unit)

    def set_policy(self, policy: CleanupPolicy) -> None:
        """Apply settings only to proposals; the scan and its accounting remain unchanged."""
        self._policy = policy
        self.refresh(changed=())

    def stop(self, *, wait: bool = False) -> None:
        """Stop the searches still running; with ``wait``, until their threads have ended."""
        self.activity.reset(wait=wait)
        self._current = None
        for worker in self._running.copy():
            worker.stop()
            if wait:
                wait_for(worker)

    def _failed(self, worker: CleanupWorker, reason: str) -> None:
        if worker is self._current:
            self.cancel_analysis()
            self.status.setText(tr("task_failure", reason=reason))

    def cancel_analysis(self) -> None:
        """Withdraw provisional results without losing the root needed for a manual restart."""
        if self._current is None:
            return
        self.stop()
        self._live = self._coverage = self._analysis = self._original = None
        self.model.nodes_available = True
        self._deferred.clear()
        self.selection = CleanupSelection()
        self._decisions = None
        self._protected.clear()
        self._groups = []
        self._rebuild()

    def _selection_actions(self) -> None:
        self.tools.selection_changed()
        selected = bool(self.model.totals) and not self.tools.read_only
        self.review.setEnabled(selected and self._root is not None and self._root.path is not None and not self.busy)
        self.defer.setEnabled(selected and not self.busy)
        self.exclude.setEnabled(not self.busy and selected and any(
            span.parent().isValid() for span in self.view.selectionModel().selection()))
        self.exclude_profile.setEnabled(self.exclude.isEnabled() and self._profile_path() is not None)
        self.restore.setEnabled(bool(self._deferred) and not self.busy)
        self.restore.setText(tr("group_restore", count=format_count(len(self._deferred))))

    def _selected(self) -> list[Node]:
        return selected_entries(self.view, self._listed)

    def _profile_path(self) -> str | None:
        """Derive a profile only from a recognized per-profile cache, never a shared shader cache."""
        selection = self.view.selectionModel().selection()
        if self.model.tails or len(selection) != 1 or selection[0].height() != 1:
            return None
        group = selection[0].parent().row()
        if not 0 <= group < len(self._listed) or self._listed[group].key not in {"browser_cache", "offline_cache"}:
            return None
        node = selection[0].topLeft().data(NODE_ROLE)
        if node is None or not (path := node.path):
            return None
        cache = Path(path)
        leaf, parent = cache.name.casefold(), cache.parent.name.casefold()
        profile = cache.parent.parent.name.casefold()
        if ((leaf, parent) == ("cachestorage", "service worker")
                or ((leaf, parent) == ("cache", "shared dictionary")
                    and (profile == "default" or profile.startswith("profile ")))):
            return str(cache.parent.parent)
        if leaf in {"cache", "code cache", "gpucache", "cache2"}:
            return str(cache.parent)
        return None

    def _exclude_selected(self) -> None:
        if self.exclude.isEnabled() and (paths := tuple(node.path for node in self._selected() if node.path)):
            self.exclusions_requested.emit(paths)

    def _exclude_profile(self) -> None:
        if self.exclude_profile.isEnabled() and (profile := self._profile_path()):
            self.exclusions_requested.emit((profile,))

    def review_selection(self) -> None:
        """Submit only selected files to the existing review and confirmation flow."""
        if self.review.isEnabled() and (nodes := self._selected()):
            self.review_requested.emit(nodes)

    def queue_selection(self) -> None:
        """Add only the visible, actionable checks to the current tab's queue."""
        if self.review.isEnabled() and (nodes := self._selected()):
            self.queue_requested.emit(nodes)

    def defer_selection(self) -> None:
        """Hide suggestions for this analysis only. Preserve their reasons for manual operations."""
        if not self.defer.isEnabled() or not (nodes := self._selected()):
            return
        if self._original is None:
            self._original = self._groups
        self._deferred.update(nodes)
        self._groups = self._visible_groups(self._groups)
        self._rebuild()

    def _visible_groups(self, groups: list[CleanupGroup]) -> list[CleanupGroup]:
        if not self._deferred:
            return groups
        visible = []
        for group in groups:
            remaining = [node for node in group.nodes if node not in self._deferred]
            if remaining:
                visible.append(replace(group, nodes=remaining, size=sum(node.size for node in remaining)))
        return visible

    def restore_deferred(self) -> None:
        """Restore the captured groups, without selecting or approving any files."""
        if not self.busy and self._original is not None:
            self._groups, self._original = self._original, None
            self._deferred.clear()
            if self.tools.deferred:
                self.tools.kind.setCurrentIndex(0)
            else:
                self.refilter()

    @property
    def allow_precheck(self) -> bool:
        """Only a completed survey with full coverage may precheck low-risk suggestions."""
        return not self.busy and not self._partial and self._coverage is not None and self._coverage.complete

    def select_all_entries(self) -> None:
        """Send all displayed suggestions to review, including those that require a manual check."""
        if self.select_all.isEnabled():
            self.tools.check_all()
            self.view.setFocus()
            self.review_requested.emit([node for group in self._listed for node in group.nodes])

    def select_current_group(self) -> None:
        """Select the entries of the group the cursor is in."""
        if not self.select_group.isEnabled():
            return
        index = self.view.currentIndex()
        if not index.isValid():
            return
        group = index.parent() if index.parent().isValid() else index
        self.model.tails.intersection_update({group.row()})
        self.model.mark_tail(group.row(), True)
        grouped_list.select_group(self.model, self.view, group.row())
        self.review_requested.emit(self._listed[group.row()].nodes)

    def reasons_for(self, nodes: list[Node]) -> GroupReasons:
        """Rule keys of current suggestions in a proposed batch, including mixed manual selections."""
        return GroupReasons.for_batch(nodes, self._original or self._groups)

    def set_unit(self, unit: str) -> None:
        """Show sizes in ``unit``."""
        format_size(0, unit)
        self.unit = unit
        self.set_bin_metadata(self._bin_root, self._bin_usage)
        self.model.set_unit(unit)
        self.model.set_group_labels(self._group_labels())
        self._update_status()

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self.activity.retranslate()
        self.tools.translate()
        self.details.setAccessibleName(tr("review_details_label"))
        self.select_all.setText(tr("clean_send_all"))
        self.select_all.setToolTip(tr("cleanup_select_all_tip"))
        self.review.setText(tr("group_review_selection"))
        self.defer.setText(tr("group_later"))
        self.defer.setToolTip(tr("group_later_tip"))
        self.exclude.setText(tr("group_exclude"))
        self.exclude_profile.setText(tr("group_exclude_profile"))
        self.exclude_profile.setToolTip(tr("group_exclude_profile_tip"))
        self.cache_report.setText(tr("cache_report"))
        self.select_group.setText(tr("cleanup_select_group"))
        self.bins.setText(tr("action_bins"))
        self.reclaim.setText(tr("reclaim_action"))
        self.reclaim.setToolTip(tr("reclaim_action_tip"))
        self.policy_button.setText(tr("action_cleanup_policy"))
        self.policy_button.setToolTip(tr("action_cleanup_policy_tip"))
        self.bin_refresh.setText(tr("bin_labels_refresh"))
        self.bin_refresh.setToolTip(tr("bin_labels_hint"))
        self.set_bin_metadata(self._bin_root, self._bin_usage)
        self.model.retranslate()
        if not self.busy and self.tools.search.text().strip() and self._filtered_groups() != self._listed:
            self.refilter()
        else:
            self.model.set_group_labels(self._group_labels())
            self._update_status()
        self.actions.retranslate()

    def _show(self, worker: CleanupWorker, groups: list[CleanupGroup], coverage: Coverage) -> None:
        if worker is not self._current:
            return
        self._current = None
        self._analysis = worker.analysis
        if self._analysis is not None and not self._partial and coverage.complete and groups:
            self.rules_matched.emit(tuple(group.key for group in groups if group.nodes), self._analysis.observed)
        self._protected = worker.scope.protected if worker.scope else []
        self._decisions = worker.scope.decisions if worker.scope else None
        state, self._live = self._live, None
        self._coverage = coverage
        self.model.nodes_available = True
        if state is not None:
            self._deferred = state.deferred_nodes(groups)
            self._original = groups if self._deferred else None
            groups = self._visible_groups(groups)
            if (not self.tools.read_only and self._groups == groups
                    and self.tools.visible(groups) == self._listed
                    and state.selection_matches(self.view, self._listed, self.selection, groups)):
                self.view.viewport().update()
                self._update_status()
                self.live_refresh_finished.emit()
                return
        self._groups = groups
        self._rebuild()
        if state is not None:
            self._restore_checks(state)
            self.live_refresh_finished.emit()

    def refilter(self) -> None:
        """Keep hidden checks separate so no filtered-out row can enter review."""
        if self.busy:
            return
        state = CleanupRefresh(self.view, self._listed, self.selection)
        self._rebuild()
        self._restore_checks(state)

    def _restore_checks(self, state: CleanupRefresh) -> None:
        state.restore(self.view, self._listed, self.selection, self._groups)
        self._selection_actions()
        self._inspect()

    def _filtered_groups(self) -> list[CleanupGroup]:
        source = self._original or [] if self.tools.deferred else self._groups
        if self.tools.protected:
            source = self._protected
        return self.tools.visible(source)

    def _rebuild(self) -> None:
        self._listed = self._filtered_groups()
        self.model.nodes_available = not self.tools.read_only and self._live is None
        self.model.totals.clear()
        labels = self._group_labels()
        groups = [(title, group.nodes) for group, (title, _tip) in zip(self._listed, labels, strict=True)]
        grouped_list.fill(self.model, self.view, groups, self.unit, tips=[tip for _title, tip in labels])
        self._update_status()

    def _group_labels(self) -> list[tuple[str, str]]:
        self.view.risks = tuple(group.details.level for group in self._listed)
        return [(tr("cleanup_group", title=title(group.key), count=format_count(len(group.nodes)),
                    size=format_size(group.size, self.unit)), explanation(group.key, group.details))
                for group in self._listed]

    def _update_status(self) -> None:
        self.tools.update_controls()
        self._inspect()
        has_entries = (bool(self._listed) and self.model.nodes_available and not self.busy
                       and self._root is not None and self._root.path is not None)
        self.select_all.setEnabled(has_entries)
        self.select_group.setEnabled(has_entries)
        self._selection_actions()
        self.reclaim.setEnabled(self._root is not None and self._root.path is not None and not self.busy)
        self.cache_report.setEnabled(self._root is not None and not self.busy)
        self._group_button()
        self.status.setText(self._status_text())
        coverage = self._coverage
        complete = coverage is not None and coverage.complete and not self._partial
        # A complete scan's coverage line only said "everything was read": it moves to the status tooltip and
        # the line shows only when something was skipped, denied or pending (UI plan #308).
        self.coverage_banner.setVisible(coverage is not None and not complete)
        self.status.setToolTip("")
        if coverage is not None:
            key = "coverage_complete" if complete else "coverage_partial"
            text = tr(key, size=format_size(coverage.known_bytes, self.unit),
                      known=format_count(coverage.known_folders), skipped=format_count(coverage.skipped_folders),
                      denied=format_count(coverage.inaccessible_folders),
                      pending=format_count(coverage.pending_folders))
            self.coverage_banner.setText(text)
            if complete:
                self.status.setToolTip(text)
        self.summary_changed.emit()

    def _group_button(self) -> None:
        index = self.view.currentIndex()
        row = index.parent().row() if index.parent().isValid() else index.row()
        manual = 0 <= row < len(self._listed) and self._listed[row].details.risk == "manual"
        self.select_group.setText(tr("cleanup_review_manual" if manual else "cleanup_select_group"))
        self.actions.fit()

    def _status_text(self) -> str:
        if self.busy and self._live is None:
            return tr("cleanup_running")
        if self._root is None:
            return tr("cleanup_hint")
        if self._coverage is None:
            return tr("task_cancelled")
        return self._suggestion_status()

    def _suggestion_status(self) -> str:
        if self.tools.filtered:
            if not self._listed:
                return tr("clean_no_matches")
            count = sum(len(group.nodes) for group in self._listed)
            size = sum(group.size for group in self._listed)
            return tr("clean_inspection" if self.tools.read_only else "clean_matches",
                      count=format_count(count), size=format_size(size, self.unit))
        if self._protected and not self._groups:
            count = sum(len(group.nodes) for group in self._protected)
            return tr("clean_protected_count", count=format_count(count))
        if not self._groups:
            return tr("cleanup_none")
        size = format_size(sum(group.size for group in self._groups), self.unit)
        return tr("cleanup_summary", size=size, groups=format_count(len(self._groups)))
