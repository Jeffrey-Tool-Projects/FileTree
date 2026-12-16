"""Collect explicit selections in one scan tab and submit them to its guarded Trash flow."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction

from je_file_tree.core.formatting import format_count
from je_file_tree.core.review_queue import ReviewPlan, ReviewQueue, Source
from je_file_tree.gui.i18n import tr


class ReviewController(QObject):
    changed = Signal()  # the queue or what may be done with it changed (the review page reads it again)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.queue: ReviewQueue | None = None
        self.open = QAction(self)
        self.clear = QAction(self)
        self.open.triggered.connect(self.review)
        self.clear.triggered.connect(self.reset)
        window.results.tree_model.modelReset.connect(self.refresh)
        window.results.tree_model.branch_refreshed.connect(self._invalidate_branch)
        window.results.cleanup.queue_requested.connect(lambda nodes: self.add(nodes, Source.CLEANUP))
        self.refresh()

    def _invalidate_branch(self, folder):
        if self.queue:
            self.queue.invalidate_branch(folder)

    def refresh(self):
        root = self.window.results.tree_model.root
        if self.queue is not None and self.queue.root is not root:
            self.queue = None
        count = len(self.queue) if self.queue else 0
        self.open.setText(tr("queue_open", count=format_count(count)))
        self.clear.setText(tr("queue_clear"))
        for action in (self.open, self.clear):
            action.setVisible(bool(count))
            action.setEnabled(bool(count) and not self.window._closing and self.window._worker is None)
        self.changed.emit()

    def reset(self):
        self.queue = None
        self.refresh()

    def remove(self, nodes):
        if self.queue and nodes:
            self.queue.remove(nodes)
            self.refresh()

    def _groups(self):
        return self.window.results.duplicates.verified_groups or ()

    def add(self, nodes, source: Source):
        owner = self.window
        root = owner.results.tree_model.root
        if (owner._closing or owner._worker is not None or root is None or root.path is None
                or owner.results.outcome is None or root is not owner.results.outcome.result.root):
            return
        if self.queue is None or self.queue.root is not root:
            self.queue = ReviewQueue(root)
        rejected = self.queue.add(nodes, source, self._groups())
        self.refresh()
        owner.statusBar().showMessage(tr("queue_status", count=format_count(len(self.queue)),
                                         skipped=format_count(rejected)), 6000)

    def _plan(self) -> ReviewPlan:
        cleanup = {node for group in self.window.results.cleanup.groups for node in group.nodes}
        return self.queue.plan(self._groups(), cleanup=cleanup)

    def matches(self, plan: ReviewPlan, nodes) -> bool:
        results = self.window.results
        if (not self.queue or results.tree_model.root is not self.queue.root or self.window._closing
                or results.duplicates.running or results.cleanup.busy):
            return False
        current = self._plan()
        return all(node in plan.sources and plan.sources[node] == current.sources.get(node) for node in nodes)

    def review(self):
        owner = self.window
        self.refresh()
        if (not self.queue or not self.open.isEnabled() or owner.operation_busy
                or owner.results.duplicates.running or owner.results.cleanup.busy):
            if self.queue:
                owner.statusBar().showMessage(tr("queue_wait"), 5000)
            return
        plan = self._plan()
        if plan.rejected:
            self.queue.discard_rejected(plan)
            self.refresh()
            owner._show_skipped([(node, "queue_stale") for node in plan.rejected])
        if plan.sources and not owner._closing and (not plan.rejected or self.matches(plan, plan.sources)):
            owner.move_to_trash(list(plan.sources), staged=plan)
