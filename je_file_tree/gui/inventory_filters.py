"""Shared path and size controls for recorded project and tool inventories."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QBoxLayout, QComboBox, QLineEdit, QPushButton, QWidget

from je_file_tree.core.size_input import INPUT_LIMIT
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.search_ranges import UNITS, exact_bytes


class _FilterEdit(QLineEdit):
    def sizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Include the translated prompt even when it exceeds the font's average character width."""
        size = super().sizeHint()
        label = self.fontMetrics().horizontalAdvance(self.placeholderText())
        size.setWidth(max(size.width(), label + self.fontMetrics().height() * 2))
        return size


class InventoryFilters(QWidget):
    """Keep related controls together when a translated filter row needs to wrap."""

    changed = Signal()

    def __init__(self, parent: QWidget, path_key: str, size_key: str) -> None:
        super().__init__(parent)
        self.path = self._edit(path_key)
        self.minimum = self._edit(size_key)
        self.minimum.setMaxLength(INPUT_LIMIT)
        self.units = QComboBox()
        self.units.addItems(UNITS)
        self.units.setCurrentText("MiB")
        self.units.setAccessibleName(tr("project_unit"))
        self.units.currentIndexChanged.connect(self.changed)
        self._layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._controls: tuple[QWidget, ...] = ()
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.focus_path)

    def _edit(self, key: str) -> QLineEdit:
        edit = _FilterEdit()
        edit.setClearButtonEnabled(True)
        edit.setPlaceholderText(tr(key))
        edit.setAccessibleName(tr(key))
        edit.textChanged.connect(self.changed)
        return edit

    def arrange(self, selectors: tuple[QWidget, ...], ranking: tuple[QWidget, ...] = ()) -> None:
        """Group selectors with search, and ranking with the minimum size."""
        self.reset_button = QPushButton(tr("saved_reset"))
        self.reset_button.setAutoDefault(False)
        self.reset_button.clicked.connect(self.reset)
        selection = (self.path, *selectors)
        limits = (self.minimum, self.units, *ranking, self.reset_button)
        self._controls = selection + limits
        self._layout.addWidget(DialogRow(*selection, stretch=0, prefer_inline=True), 1)
        self._layout.addWidget(DialogRow(*limits, stretch=0, prefer_inline=True))

    def event(self, event: QEvent) -> bool:
        """Adapt to resizes and to changed hints such as an edit's newly visible clear button."""
        handled = super().event(event)
        if event.type() not in (QEvent.Type.Resize, QEvent.Type.LayoutRequest) or not self._controls:
            return handled
        required = sum(widget.sizeHint().width() for widget in self._controls)
        required += (len(self._controls) - 1) * self._layout.spacing()
        direction = QBoxLayout.Direction
        self._layout.setDirection(direction.TopToBottom if required > self.width() else direction.LeftToRight)
        return handled

    def focus_path(self) -> None:
        """Select the path filter for replacement."""
        self.path.setFocus()
        self.path.selectAll()

    def reset(self) -> None:
        """Restore the default path and byte threshold."""
        self.path.clear()
        self.minimum.clear()
        self.units.setCurrentText("MiB")

    def minimum_bytes(self) -> int:
        """Validate the minimum size without rounding fractional bytes."""
        return exact_bytes(self.minimum.text(), self.units.currentText()) or 0
