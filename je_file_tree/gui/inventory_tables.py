"""Resizable inventory tables with room for controls on shorter screens."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QLabel, QSplitter, QTableView, QVBoxLayout, QWidget

from je_file_tree.gui.dialog_cards import stack_widgets
from je_file_tree.gui.text_scale import text_scaled


class InventorySplit(QSplitter):
    """Keep both inventories usable before the surrounding dialog starts scrolling."""

    def __init__(self, table: QTableView, panel: QWidget) -> None:
        super().__init__(Qt.Orientation.Vertical)
        self.addWidget(table)
        self.addWidget(panel)
        self.setChildrenCollapsible(False)
        self.setSizes([text_scaled(260), text_scaled(200)])

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Let a short window shrink the two tables before pushing the action row off screen."""
        hint = super().sizeHint()
        hint.setHeight(min(hint.height(), text_scaled(240)))
        return hint.expandedTo(self.minimumSizeHint())


class InventoryDetails(QWidget):
    """Reserve the actual wrapped caption height before the splitter shrinks the table."""

    def set_content(self, label: QLabel, table: QTableView) -> None:
        """Place a wrapped summary above the selected inventory's locations."""
        label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        stack_widgets(layout, (label, table), table)

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize) and self.layout() is not None:
            self.setMinimumHeight(max(0, self.layout().minimumHeightForWidth(self.width())))
        return handled


class PathTable(QTableView):
    """Put spare width into the path, keeping its tail readable at narrow widths."""

    def __init__(self) -> None:
        super().__init__()
        self._automatic = True
        self._sizing = False
        self.horizontalHeader().sectionResized.connect(self._remember_size)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Leave room for the heading, one complete row and the horizontal scrollbar."""
        hint = super().minimumSizeHint()
        row = self.verticalHeader().defaultSectionSize()
        bars = self.horizontalHeader().sizeHint().height() + self.horizontalScrollBar().sizeHint().height()
        hint.setHeight(max(hint.height(), 2 * self.frameWidth() + row + bars))
        return hint

    def _remember_size(self, column: int, _old: int, _new: int) -> None:
        if column == 0 and not self._sizing and self.isVisible():
            self._automatic = False

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt
        """Stop adjusting the path column once the user resizes it."""
        super().resizeEvent(event)
        header = self.horizontalHeader()
        if self._automatic and not self._sizing and header.count():
            self._sizing = True
            try:
                spare = self.viewport().width() - sum(header.sectionSize(i) for i in range(1, header.count()))
                self.setColumnWidth(0, max(text_scaled(200), header.sectionSizeHint(0), spare))
            finally:
                self._sizing = False
