"""A sort control for a list shown as tiles, where the table's clickable column titles are hidden.

The tiles share the table's model, so sorting the table reorders the tiles (UI plan #309: a list switched to
tiles could no longer be sorted at all).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHBoxLayout, QTableView, QToolButton, QWidget

from je_file_tree.gui.i18n import tr


class TileSort(QWidget):
    """A column choice and an order button that drive the table's own sort indicator."""

    def __init__(self, table: QAbstractItemView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.table = table
        self.column = QComboBox(self)
        self.column.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.order = QToolButton(self)
        self.order.setAutoRaise(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.column)
        layout.addWidget(self.order)
        self.column.activated.connect(lambda _index: self._apply(self._order()))
        self.order.clicked.connect(self._flip)
        if isinstance(table, QTableView):
            # A bound method, not a lambda: Qt drops it with this widget (see ``cards.CardSwitch``).
            table.horizontalHeader().sortIndicatorChanged.connect(self._indicator_changed)
        self.retranslate()

    def _indicator_changed(self, _section: int, _order: Qt.SortOrder) -> None:
        self.refresh()

    def available(self) -> bool:
        """Whether the list sorts at all: a sortable table with a model."""
        return (isinstance(self.table, QTableView) and self.table.isSortingEnabled()
                and self.table.model() is not None)

    def refresh(self) -> None:
        """List the visible columns and show the table's current sort."""
        if not self.available():
            return
        model, header = self.table.model(), self.table.horizontalHeader()
        self.column.blockSignals(True)
        try:
            self.column.clear()
            for section in range(model.columnCount()):
                if not header.isSectionHidden(section):
                    self.column.addItem(str(model.headerData(section, Qt.Orientation.Horizontal) or ""), section)
            self.column.setCurrentIndex(max(0, self.column.findData(header.sortIndicatorSection())))
        finally:
            self.column.blockSignals(False)
        self._show_order(self._order())

    def retranslate(self) -> None:
        """Re-read the tooltips and the column titles."""
        self.column.setToolTip(tr("tile_sort"))
        self.column.setAccessibleName(tr("tile_sort"))
        self.refresh()
        self._show_order(self._order())

    def _order(self) -> Qt.SortOrder:
        if isinstance(self.table, QTableView):
            return self.table.horizontalHeader().sortIndicatorOrder()
        return Qt.SortOrder.AscendingOrder

    def _show_order(self, order: Qt.SortOrder) -> None:
        ascending = order == Qt.SortOrder.AscendingOrder
        self.order.setText("↑" if ascending else "↓")
        name = tr("tile_sort_ascending" if ascending else "tile_sort_descending")
        self.order.setToolTip(name)
        self.order.setAccessibleName(name)

    def _apply(self, order: Qt.SortOrder) -> None:
        section = self.column.currentData()
        if isinstance(section, int) and isinstance(self.table, QTableView):
            self.table.sortByColumn(section, order)

    def _flip(self) -> None:
        descending = self._order() == Qt.SortOrder.AscendingOrder
        self._apply(Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder)
