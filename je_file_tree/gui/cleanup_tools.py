"""A presentation-only filter and batch selection surface over the cleanup proposals."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QModelIndex, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QMenu, QSizePolicy, QToolButton

from je_file_tree.core.cleanup import CleanupGroup, CleanupRisk
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.gui.cleanup_text import title
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.grouped_list import GroupedListModel, ModelIndex
from je_file_tree.gui.i18n import tr

_DEFERRED = 3
_PROTECTED = 5
_FILTERS = (None, CleanupRisk.LOW, CleanupRisk.MANUAL, None, CleanupRisk.CONFIRM, CleanupRisk.PROTECTED)
_ORDER = {risk: i for i, risk in enumerate(CleanupRisk)}
_RISK_ORDER = 2
_MINIMUMS = ((1 << 20, "1 MiB"), (10 << 20, "10 MiB"), (100 << 20, "100 MiB"), (1 << 30, "1 GiB"))

if TYPE_CHECKING:
    from je_file_tree.core.node import Node
    from je_file_tree.gui.cleanup_panel import CleanupPanel


def _matching(nodes: list[Node], text: str) -> list[Node]:
    """Reuse parent matches for plain words. Building 100k sibling paths took 130 ms on Windows."""
    if "/" in text or "\\" in text:
        return [node for node in nodes if text in (node.path or node.name).casefold()]
    parents: dict[Node | None, bool] = {None: False}
    result = []
    for node in nodes:
        parent = node.parent
        if parent not in parents:
            parents[parent] = text in (parent.path or "").casefold()
        if parents[parent] or text in node.name.casefold():
            result.append(node)
    return result


class CleanupModel(GroupedListModel):
    """Derive table and card checks from the same row selection used by review.

    A long group starts with a small batch and loads more as its members scroll into view.
    Showing one 500,000-member group took 3.7 s before the first line was drawn: Qt lays out
    every exposed line (Windows, offscreen, ``tools/measure_cleanup_review``, U-20261217-61).
    Checks on members not loaded yet are kept per group in ``tails``: a whole-group check covers
    them, and they stay checked only while the group's last loaded member does.
    """

    # Windows Qt offscreen, 100k checked, 75% matched in details (U-20261229-19).
    # Starting at 1k cut median search to paint from 150.74 to 88.61 ms over five alternating pairs.
    initial_batch_rows = 1000
    batch_rows = 4000
    # Broad dataChanged ranges between group captions make Qt revisit intervening members (U-20261017-21).
    capture_invalidated = Signal()

    def __init__(self, panel: CleanupPanel) -> None:
        super().__init__(panel)
        self.panel = panel
        self.totals: dict[int, tuple[int, int]] = {}
        self.tails: set[int] = set()
        self._tail_sizes: dict[tuple[int, int], int] = {}
        self._extending_checks = False

    def set_groups(self, *args, **kwargs) -> None:
        """Forget checks of hidden members along with the captured groups."""
        self.tails = set()
        self._tail_sizes = {}
        super().set_groups(*args, **kwargs)

    def mark_tail(self, row: int, selected: bool) -> None:
        """Prepare the tail before building the range of loaded rows to select or invert."""
        if selected and row not in self.tails and self.hidden_count(row):
            parent = self.index(row, 0)
            shown = self.rowCount(parent)
            if self.panel.view.selectionModel().isSelected(self.index(shown - 1, 0, parent)):
                # Inverting must leave a checked last row. Selecting all must change at least one Qt row.
                self.expose(row, shown + 1)
        if selected and self.hidden_count(row):
            self.tails.add(row)
        else:
            self.tails.discard(row)

    def canFetchMore(self, parent: ModelIndex) -> bool:
        """Qt: selecting new rows can synchronously request the next batch."""
        return not self._extending_checks and super().canFetchMore(parent)

    def rows_exposed(self, row: int, first: int, end: int) -> None:
        """Newly loaded members of a checked tail arrive checked."""
        if row in self.tails:
            parent = self.index(row, 0)
            rows = QItemSelection(self.index(first, 0, parent), self.index(end - 1, self.columnCount() - 1, parent))
            if not self.hidden_count(row):
                self.tails.discard(row)
            # At 2k entries with 200 per batch, this cut nested loads from 5–6 levels to one (U-20261229-19).
            self._extending_checks = True
            try:
                self.panel.view.selectionModel().select(rows, QItemSelectionModel.Select)
            finally:
                self._extending_checks = False

    def prune_tails(self) -> None:
        """Clearing a group's last loaded member (or the whole selection) also clears its hidden members."""
        selection = self.panel.view.selectionModel()
        for row in list(self.tails):
            shown = self.rowCount(self.index(row, 0))
            if not self.hidden_count(row) or not shown or not selection.isSelected(
                    self.index(shown - 1, 0, self.index(row, 0))):
                self.tails.discard(row)

    def tail_total(self, row: int) -> tuple[int, int]:
        """Count and logical size of the hidden members of group ``row``."""
        hidden = self.hidden_count(row)
        if not hidden:
            return 0, 0
        key = (row, hidden)
        if key not in self._tail_sizes:
            self._tail_sizes[key] = sum(node.size for node in self._groups[row].nodes[-hidden:])
        return hidden, self._tail_sizes[key]

    def tail_nodes(self, row: int) -> tuple[Node, ...]:
        """The checked hidden members of group ``row``, empty unless its tail is checked."""
        hidden = self.hidden_count(row)
        return self._groups[row].nodes[-hidden:] if row in self.tails and hidden else ()

    def capture_tail_rows(self, index: QModelIndex, selected: bool) -> Iterator[list[str]]:
        """Continue after the last loaded member without loading more rows into the view."""
        row = index.internalId() - 1
        if row < 0 or index.row() + 1 != self._shown[row]:
            return
        if selected and (row not in self.tails or not self.nodes_available):
            return
        group = self._groups[row]
        columns = range(self.columnCount())
        for position in range(self._shown[row], len(group.nodes)):
            yield [self._text(group.nodes[position], column, group.kept) for column in columns]

    def initially_expanded(self, row: int) -> bool:
        """Skip layout of closed groups even when expansion was delayed until tab activation."""
        listed = self.panel._listed
        return row >= len(listed) or listed[row].key not in self.panel.selection.collapsed

    def flags(self, index):
        """Allow keyboard inspection without selecting protected and deferred entries."""
        flags = super().flags(index)
        return flags if self.nodes_available else flags & ~Qt.ItemIsSelectable

    def data(self, index, role=Qt.DisplayRole):
        """Show a partial check for a partly selected group and the selected logical bytes."""
        if not index.isValid() or index.column() != 0:
            return super().data(index, role)
        if role == Qt.CheckStateRole:
            if index.internalId():
                selected = self.panel.view.selectionModel().isSelected(index)
                return Qt.Checked if selected else Qt.Unchecked
            count = self.totals.get(index.row(), (0, 0))[0]
            if not count:
                return Qt.Unchecked
            return Qt.Checked if count == self.member_count(index.row()) else Qt.PartiallyChecked
        value = super().data(index, role)
        if role == Qt.DisplayRole and not index.internalId():
            if not self.panel.view.cards and index.row() < len(self.panel.view.risks):
                value += " · " + tr(f"cleanup_risk_{self.panel.view.risks[index.row()]}")
            if index.row() in self.totals:
                return f"{value} · {self.caption(*self.totals[index.row()])}"
        return value

    def caption(self, count: int, size: int) -> str:
        """Format selected logical size without promising immediate disk savings."""
        return tr("clean_count", count=format_count(count), size=format_size(size, self.panel.unit))


class CleanupTools(DialogRow):
    """Keep the full policy result separate from the displayed rows."""

    def __init__(self, panel: CleanupPanel) -> None:
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.kind = QComboBox()
        self.minimum = QComboBox()
        self.order = QComboBox()
        for combo in (self.kind, self.minimum, self.order):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.reset = QToolButton()
        self.reset.setFocusPolicy(Qt.StrongFocus)
        self.bulk = QToolButton()
        self.bulk.setPopupMode(QToolButton.InstantPopup)
        self.bulk.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.total = QLabel()
        self.total.setWordWrap(True)
        super().__init__(DialogRow(self.search, self.kind, stretch=0),
                         DialogRow(self.minimum, self.order, self.bulk, stretch=0), stretch=0)
        self.panel = panel
        self.menu = QMenu(self.bulk)
        self.bulk.setMenu(self.menu)
        self.search.textChanged.connect(panel.refilter)
        self.kind.currentIndexChanged.connect(panel.refilter)
        self.minimum.currentIndexChanged.connect(panel.refilter)
        self.order.currentIndexChanged.connect(panel.refilter)
        self.reset.clicked.connect(self._reset)

    def _sizes(self) -> list[QSize]:
        """Wrap between groups first. Measure their controls even if an inner row is already stacked."""
        return [control.sizeHint() for control in (self.search, self.kind, self.minimum, self.order, self.bulk)]

    @property
    def filtered(self) -> bool:
        """Sorting alone does not restrict which entries are shown."""
        return bool(self.search.text().strip() or self.kind.currentIndex() > 0 or self.minimum.currentData())

    def _reset(self) -> None:
        if self.panel.busy:
            return
        with QSignalBlocker(self.search), QSignalBlocker(self.kind), QSignalBlocker(self.minimum):
            self.search.clear()
            self.kind.setCurrentIndex(0)
            self.minimum.setCurrentIndex(0)
        self.panel.refilter()
        self.search.setFocus()

    def update_controls(self) -> None:
        """Keep the reset button on the status line in step with the filters above it."""
        self.setEnabled(not self.panel.busy)
        self.reset.setEnabled(not self.panel.busy)
        self.reset.setVisible(self.filtered)
        self.kind.setToolTip(self.kind.currentData(Qt.ToolTipRole) or self.kind.currentText())

    def translate(self) -> None:
        """Change captions without resetting the active filter."""
        self.search.setPlaceholderText(tr("clean_search"))
        self.search.setAccessibleName(tr("clean_search"))
        self.reset.setText(tr("saved_reset"))
        self.bulk.setText(tr("clean_bulk"))
        with QSignalBlocker(self.minimum):
            index = max(0, self.minimum.currentIndex())
            self.minimum.clear()
            self.minimum.addItem(tr("duplicates_any_size"), 0)
            for size, label in _MINIMUMS:
                self.minimum.addItem(tr("clean_at_least", size=label), size)
            self.minimum.setCurrentIndex(index)
            self.minimum.setAccessibleName(tr("clean_minimum"))
            self.minimum.setToolTip(tr("clean_minimum"))
        for combo, keys in ((self.kind, ("clean_all", "review_risk_low", "clean_manual",
                                        "clean_deferred", "clean_rebuild", "clean_protected")),
                            (self.order, ("clean_order_size", "clean_order_date", "clean_order_risk"))):
            with QSignalBlocker(combo):
                index = max(0, combo.currentIndex())
                combo.clear()
                combo.addItems([tr(key) for key in keys])
                combo.setCurrentIndex(index)
                combo.setAccessibleName(tr(keys[0]))
        for index, risk in enumerate(_FILTERS):
            if risk:
                self.kind.setItemData(index, tr(f"cleanup_risk_{risk}"), Qt.ToolTipRole)
        self.menu.clear()
        for key, callback in (("cleanup_select_all", self.check_all), ("review_deselect_all", self.clear),
                              ("queue_add", self.panel.queue_selection),
                              ("clean_clear_hidden", self.clear_hidden),
                              ("clean_only_low", self.low), ("clean_invert", self.invert),
                              ("clean_open", self.panel.view.expandAll), ("clean_close", self.panel.view.collapseAll),
                              ("clean_excluded", self.panel.policy_requested.emit)):
            action = self.menu.addAction(tr(key))
            action.triggered.connect(lambda _checked=False, run=callback: run())

    @property
    def deferred(self) -> bool:
        """Deferred rows are read-only until restored."""
        return self.kind.currentIndex() == _DEFERRED

    @property
    def protected(self) -> bool:
        """System and account boundaries take precedence over cleanup rules."""
        return self.kind.currentIndex() == _PROTECTED

    @property
    def read_only(self) -> bool:
        """Hide file operation roles when inspecting protected or deferred entries."""
        return self.deferred or self.protected

    def visible(self, groups: list[CleanupGroup]) -> list[CleanupGroup]:
        """Filter paths before bulk selection, keeping every original reason for manual reviews."""
        text = self.search.text().casefold().strip()
        kind = self.kind.currentIndex()
        order = self.order.currentIndex()
        minimum = self.minimum.currentData()
        if not text and not kind and not minimum and not order:
            return groups
        shown = []
        for group in groups:
            if _FILTERS[kind] and group.details.level != _FILTERS[kind]:
                continue
            nodes = group.nodes
            if self.deferred:
                nodes = [node for node in nodes if node in self.panel._deferred]
            if minimum:
                nodes = [node for node in nodes if node.size >= minimum]
            if text and text not in title(group.key).casefold():
                nodes = _matching(nodes, text)
            if nodes:
                if order == 1:
                    nodes = sorted(nodes, key=lambda n: n.modified)
                shown.append(replace(group, nodes=nodes, size=sum(n.size for n in nodes)))
        if order == 1:
            return sorted(shown, key=lambda group: group.nodes[0].modified)
        if order == _RISK_ORDER:
            return sorted(shown, key=lambda group: (_ORDER[group.details.level], -group.size))
        return sorted(shown, key=lambda group: -group.size)

    def selection_changed(self) -> None:
        """Use contiguous ranges for large selections instead of materialising every Qt index."""
        totals = {}
        model = self.panel.model
        model.prune_tails()
        for span in self.panel.view.selectionModel().selection() if not self.read_only else ():
            row = span.parent().row()
            if span.left() or not 0 <= row < len(self.panel._listed):
                continue
            group = self.panel._listed[row]
            count, size = totals.get(row, (0, 0))
            subtotal = group.size if span.height() == len(group.nodes) else sum(
                group.nodes[i].size for i in range(span.top(), min(span.bottom() + 1, len(group.nodes))))
            totals[row] = (count + span.height(), size + subtotal)
        for row in model.tails if not self.read_only else ():
            count, size = totals.get(row, (0, 0))
            hidden, subtotal = model.tail_total(row)
            totals[row] = (count + hidden, size + subtotal)
        if model.totals != totals:
            model.totals = totals
            model.capture_invalidated.emit()
        caption = model.caption(sum(n for n, _ in totals.values()), sum(s for _, s in totals.values()))
        if self.panel.selection.hidden:
            caption += " · " + tr("clean_hidden", count=format_count(len(self.panel.selection.hidden)))
        self.total.setText(caption)
        self.panel.view.viewport().update()

    def _select(self, *, low=False, inverse=False) -> None:
        if self.panel.busy or self.read_only:
            return
        model = self.panel.model
        selection = QItemSelection()
        for row, group in enumerate(self.panel._listed):
            include = not low or group.details.risk == "low"
            model.mark_tail(row, include and (not inverse or row not in model.tails))
            if include:
                parent = model.index(row, 0)
                last = model.index(model.rowCount(parent) - 1, model.columnCount() - 1, parent)
                selection.select(model.index(0, 0, parent), last)
        selected = self.panel.view.selectionModel()
        if inverse:
            # Qt Toggle on disjoint tree parents can report inconsistent selectedRows().
            selection.merge(selected.selection(), QItemSelectionModel.Deselect)
        selected.select(selection, QItemSelectionModel.ClearAndSelect)

    def check_all(self) -> None:
        """Select all visible entries without starting review."""
        self._select()

    def clear(self) -> None:
        """Clear the visible selection."""
        self.panel.view.clearSelection()

    def clear_hidden(self) -> None:
        """Forget checks outside the current filter without changing visible selections."""
        if not self.panel.busy:
            self.panel.selection.hidden.clear()
            self.selection_changed()

    def invert(self) -> None:
        """Toggle visible entries."""
        self._select(inverse=True)

    def low(self) -> None:
        """Select only low-risk entries."""
        self._select(low=True)
