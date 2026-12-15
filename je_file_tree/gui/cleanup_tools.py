"""A presentation-only filter and batch selection surface over the cleanup proposals."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QMenu, QToolButton

from je_file_tree.core.cleanup import CleanupGroup
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.gui.cleanup_text import title
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.grouped_list import GroupedListModel
from je_file_tree.gui.i18n import tr

_DEFERRED = 3
_RISK_ORDER = 2

if TYPE_CHECKING:
    from je_file_tree.gui.cleanup_panel import CleanupPanel


class CleanupModel(GroupedListModel):
    """Derive table and card checks from the same row selection used by review."""

    def __init__(self, panel: CleanupPanel) -> None:
        super().__init__(panel)
        self.panel = panel
        self.totals: dict[int, tuple[int, int]] = {}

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
            return Qt.Checked if count == self.rowCount(index) else Qt.PartiallyChecked
        value = super().data(index, role)
        if role == Qt.DisplayRole and not index.internalId() and index.row() in self.totals:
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
        self.order = QComboBox()
        self.bulk = QToolButton()
        self.bulk.setPopupMode(QToolButton.InstantPopup)
        self.total = QLabel()
        super().__init__(self.search, self.kind, self.order, self.bulk, stretch=0)
        self.panel = panel
        self.menu = QMenu(self.bulk)
        self.bulk.setMenu(self.menu)
        self.search.textChanged.connect(panel.refilter)
        self.kind.currentIndexChanged.connect(panel.refilter)
        self.order.currentIndexChanged.connect(panel.refilter)

    def translate(self) -> None:
        """Change captions without resetting the active filter."""
        self.search.setPlaceholderText(tr("clean_search"))
        self.search.setAccessibleName(tr("clean_search"))
        self.bulk.setText(tr("clean_bulk"))
        for combo, keys in ((self.kind, ("clean_all", "cleanup_risk_low", "cleanup_risk_manual", "clean_deferred")),
                            (self.order, ("clean_order_size", "clean_order_date", "clean_order_risk"))):
            with QSignalBlocker(combo):
                index = max(0, combo.currentIndex())
                combo.clear()
                combo.addItems([tr(key) for key in keys])
                combo.setCurrentIndex(index)
                combo.setAccessibleName(tr(keys[0]))
        self.menu.clear()
        for key, callback in (("cleanup_select_all", self.check_all), ("review_deselect_all", self.clear),
                              ("clean_only_low", self.low), ("clean_invert", self.invert),
                              ("clean_open", self.panel.view.expandAll), ("clean_close", self.panel.view.collapseAll),
                              ("clean_excluded", self.panel.policy_requested.emit)):
            action = self.menu.addAction(tr(key))
            action.triggered.connect(lambda _checked=False, run=callback: run())

    @property
    def deferred(self) -> bool:
        """Deferred rows are read-only until restored."""
        return self.kind.currentIndex() == _DEFERRED

    def visible(self, groups: list[CleanupGroup]) -> list[CleanupGroup]:
        """Filter paths before bulk selection, keeping every original reason for manual reviews."""
        text = self.search.text().casefold().strip()
        kind = self.kind.currentIndex()
        order = self.order.currentIndex()
        if not text and kind == 0 and not order:
            return groups
        shown = []
        for group in groups:
            if kind in (1, 2) and group.details.risk != ("low" if kind == 1 else "manual"):
                continue
            nodes = group.nodes
            if self.deferred:
                nodes = [node for node in nodes if node in self.panel._deferred]
            if text and text not in title(group.key).casefold():
                nodes = [node for node in nodes if text in (node.path or node.name).casefold()]
            if nodes:
                if order == 1:
                    nodes = sorted(nodes, key=lambda n: n.modified)
                shown.append(replace(group, nodes=nodes, size=sum(n.size for n in nodes)))
        if order == 1:
            return sorted(shown, key=lambda group: group.nodes[0].modified)
        return sorted(shown, key=lambda group: (order == _RISK_ORDER and group.details.risk != "low", -group.size))

    def selection_changed(self) -> None:
        """Use contiguous ranges for large selections instead of materialising every Qt index."""
        totals = {}
        for span in self.panel.view.selectionModel().selection():
            row = span.parent().row()
            if span.left() or not 0 <= row < len(self.panel._listed):
                continue
            group = self.panel._listed[row]
            count, size = totals.get(row, (0, 0))
            subtotal = group.size if span.height() == len(group.nodes) else sum(
                group.nodes[i].size for i in range(span.top(), min(span.bottom() + 1, len(group.nodes))))
            totals[row] = (count + span.height(), size + subtotal)
        model = self.panel.model
        model.totals = totals
        self.total.setText(model.caption(sum(n for n, _ in totals.values()), sum(s for _, s in totals.values())))
        self.panel.view.viewport().update()

    def _select(self, *, low=False, inverse=False) -> None:
        if self.panel.busy or self.deferred:
            return
        model = self.panel.model
        selection = QItemSelection()
        for row, group in enumerate(self.panel._listed):
            if not low or group.details.risk == "low":
                parent = model.index(row, 0)
                last = model.index(len(group.nodes) - 1, model.columnCount() - 1, parent)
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

    def invert(self) -> None:
        """Toggle visible entries."""
        self._select(inverse=True)

    def low(self) -> None:
        """Select only low-risk entries."""
        self._select(low=True)
