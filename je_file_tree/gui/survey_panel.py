"""Shared lazy sidebar survey panel, proxy and worker for read-only in-memory tree inventories."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QModelIndex, QSignalBlocker, QSortFilterProxyModel, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QTableView, QVBoxLayout,
    QWidget,
)

from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.formatting import AUTO_UNIT
from je_file_tree.core.node import Node
from je_file_tree.gui.cards import CardSwitch
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE


class SurveyProxy(QSortFilterProxyModel):
    """Filter survey rows by a kind selector and a case-insensitive text box."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = ""
        self._text = ""

    def set_kind(self, kind: str) -> None:
        """Restrict to one entry kind, or empty for all."""
        if kind != self._kind:
            self._kind = kind
            self.invalidate()

    def set_text(self, text: str) -> None:
        """Case-insensitive substring filter."""
        folded = text.strip().casefold()
        if folded != self._text:
            self._text = folded
            self.invalidate()


class SurveyWorker(QThread):
    """Run a read-only in-memory survey function off the GUI thread."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, survey_fn: Callable[..., Any], root: Node, policy: CleanupPolicy,
                 partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self._survey_fn = survey_fn
        self.root, self.policy, self.partial = root, policy, partial
        self.cancel = threading.Event()

    def run(self) -> None:
        """Emit only a complete, uncanceled summary, or why it could not be read."""
        try:
            with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
                if not admitted:
                    return
                result = self._survey_fn(self.root, policy=self.policy, partial=self.partial, cancel=self.cancel)
        except (OSError, ValueError, RuntimeError) as error:
            # Without this the panel fell back to its start-up hint, as if nothing had been read yet.
            if not self.cancel.is_set():
                self.failed.emit(str(error) or type(error).__name__)
            return
        if result is not None and not self.cancel.is_set():
            self.ready.emit(result)


class SurveyPanel(QWidget):
    """Base lazy sidebar table panel with kind/text filters, review trigger and policy button."""

    selected = Signal(object)
    review_requested = Signal(object)
    policy_requested = Signal()

    def __init__(self, model: _TableModel[Any], proxy: SurveyProxy, survey_fn: Callable[..., Any],
                 *, sort_column: int, column_widths: Sequence[int],
                 extra_buttons: Sequence[QPushButton] = (), parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self.proxy = proxy
        self._survey_fn = survey_fn
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.view = self._build_view(sort_column, column_widths)
        self.kind_filter = QComboBox()
        self.kind_filter.currentIndexChanged.connect(self._kind_changed)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.proxy.set_text)
        self.review_button, self.policy_button = QPushButton(), QPushButton()
        self.retry_button = QPushButton()
        self.retry_button.hide()
        self.retry_button.clicked.connect(self.refresh)
        self.review_button.clicked.connect(self.review_stale)
        self.policy_button.clicked.connect(self.policy_requested)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar = QHBoxLayout()
        bar.addWidget(self.kind_filter)
        bar.addWidget(self.filter, 1)
        bar.addWidget(self.retry_button)
        bar.addWidget(self.review_button)
        for button in extra_buttons:
            bar.addWidget(button)
        bar.addWidget(self.policy_button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.status)
        self.cards = CardSwitch(self.view, type(self).__name__.lower(), empty_text=self._empty_text)
        self._table_hint = EmptyHint(self.view, self._empty_text)
        layout.addWidget(self.cards, 1)
        self._root: Node | None = None
        self._policy = CleanupPolicy()
        self._partial = self._active = self._stale = False
        self._summary: Any = None
        self._failure: str | None = None  # why the last reading failed, shown with a Try again button
        self._current: SurveyWorker | None = None
        self._running: set[SurveyWorker] = set()

    def _empty_text(self) -> str:
        """Why the list is empty: the filter hides every row, or what the status line would have said."""
        return tr("search_none") if self.model.rowCount() else self.status.text()

    def show_status(self, text: str) -> None:
        """One place for the state: above the rows, or in the middle of the list while there are none."""
        self.status.setText(text)
        self.status.setVisible(self.model.rowCount() > 0)
        self._table_hint.refresh()
        self.cards.refresh_hint()

    def _build_view(self, sort_column: int, widths: Sequence[int]) -> QTableView:
        view = QTableView()
        view.setModel(self.proxy)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSortingEnabled(True)
        view.sortByColumn(sort_column, Qt.SortOrder.DescendingOrder)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.doubleClicked.connect(self._activate)
        for column, width in enumerate(widths):
            view.setColumnWidth(column, text_scaled(width))
        install_copy(view)
        return view

    @property
    def busy(self) -> bool:
        """Whether a survey is currently running."""
        return self._current is not None

    def set_root(self, root: Node | None, *, partial: bool = False) -> None:
        """Attach a new scan root; surveys only when the tab is shown."""
        self._root, self._partial = root, partial
        self.refresh()

    def set_policy(self, policy: CleanupPolicy) -> None:
        """Apply updated clean-up policy ages/exclusions to review eligibility."""
        self._policy = policy
        self.refresh()

    def set_active(self, active: bool) -> None:
        """Run the survey on first showing; do nothing while hidden."""
        self._active = active
        if active and self._stale:
            self._start()

    def refresh(self) -> None:
        """Mark results stale and re-survey immediately only when visible."""
        self.stop()
        self._summary = None
        self._failure = None
        self.model.set_rows([])
        self._stale = True
        if self._active:
            self._start()
        else:
            self.retranslate()

    def stop(self, *, wait: bool = False) -> None:
        """Cancel running surveys; with ``wait``, join their threads before close."""
        self._current = None
        for worker in self._running.copy():
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def set_unit(self, unit: str = AUTO_UNIT) -> None:
        """Display sizes in ``unit``."""
        self.model.unit = unit
        self.model.refresh()
        self.retranslate()

    def review_stale(self) -> None:
        """Send policy-eligible reviewable entries to the central review queue."""
        if self._summary is None or self._current is not None:
            return
        nodes = [entry.node for entry in self._summary.rows if entry.reviewable]
        if nodes:
            self.review_requested.emit(nodes)

    def _populate_kinds(self, items: Sequence[tuple[str, str]]) -> None:
        wanted = self.kind_filter.currentData() or ""
        with QSignalBlocker(self.kind_filter):
            self.kind_filter.clear()
            for key, label in items:
                self.kind_filter.addItem(label, key)
            index = self.kind_filter.findData(wanted)
            self.kind_filter.setCurrentIndex(index if index >= 0 else 0)

    def _kind_changed(self, index: int) -> None:
        kind = self.kind_filter.itemData(index)
        self.proxy.set_kind(kind if isinstance(kind, str) else "")

    def _retranslate_common(self, filter_key: str, review_key: str,
                            kinds: Sequence[tuple[str, str]]) -> None:
        self.model.refresh()
        self._populate_kinds(kinds)
        self.filter.setPlaceholderText(tr(filter_key))
        self.filter.setAccessibleName(tr(filter_key))  # a placeholder alone is not read as the field's name
        self.kind_filter.setAccessibleName(tr("survey_kind_filter"))
        self.review_button.setText(tr(review_key))
        self.policy_button.setText(tr("action_cleanup_policy"))
        self.policy_button.setToolTip(tr("action_cleanup_policy_tip"))
        self.retry_button.setText(tr("survey_retry"))
        self.retry_button.setVisible(self._failure is not None and self._current is None)

    def failure_text(self) -> str | None:
        """Why the last reading failed, translated; None when it did not."""
        return None if self._failure is None else tr("survey_failed", reason=self._failure)

    def retranslate(self) -> None:
        """Subclasses refresh translated strings and button states."""

    def _start(self) -> None:
        self._stale = False
        if self._root is None:
            self.retranslate()
            return
        worker = SurveyWorker(self._survey_fn, self._root, self._policy, self._partial, self)
        self._current = worker
        self._running.add(worker)
        worker.ready.connect(lambda summary: self._show(worker, summary))
        worker.failed.connect(lambda reason: self._failed(worker, reason))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()
        self.retranslate()

    def _show(self, worker: SurveyWorker, summary: Any) -> None:
        if worker is not self._current or worker.cancel.is_set():
            return
        self._current = None
        self._summary = summary
        self.model.set_rows(summary.rows)
        self.retranslate()

    def _failed(self, worker: SurveyWorker, reason: str) -> None:
        if worker is not self._current or worker.cancel.is_set():
            return
        self._current = None
        self._failure = reason
        self.retranslate()

    def _finished(self, worker: SurveyWorker) -> None:
        self._running.discard(worker)
        if worker is self._current:
            self._current = None
        worker.deleteLater()
        self.retranslate()

    def _activate(self, index: QModelIndex) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.selected.emit(node)
