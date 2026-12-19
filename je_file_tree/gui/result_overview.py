"""Compact scan totals and coverage state, rendered from already captured values."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.gui.fluent_style import set_style_property
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.locale_font import TITLE, emphasise
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller

_METRICS = ("size", "allocated", "files", "folders")
_COMPACT_WIDTH = 680
_STACKED_SPACING = 2
_TONES = {"complete": "success", "partial": "caution", "live": "accent"}  # the state chip's colour


class ResultOverview(QWidget):
    """Display constant-time root counters; coverage never implies recoverable space."""

    problems_requested = Signal()
    metric_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, interactive: bool = False) -> None:
        super().__init__(parent)
        self._root: Node | None = None
        self._state = "empty"
        self._errors = 0
        self.unit = "auto"
        self._columns = 0
        self._viewport_width: int | None = None
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setProperty("role", "chip")
        self.state.setWordWrap(True)  # a long incomplete-scan notice wraps inside the narrow details pane
        self.problems = QPushButton()
        self.problems.clicked.connect(self.problems_requested)
        self.cards: list[QFrame] = []
        self.captions: list[QLabel] = []
        self.values: list[QLabel | QPushButton] = []
        self._card_layouts: list[QVBoxLayout] = []
        self._grid = QGridLayout()
        for key in _METRICS:
            self._add_card(key, interactive)
        row = QHBoxLayout()
        row.addWidget(self.state)
        row.addStretch(1)
        row.addWidget(self.problems)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(row)
        layout.addLayout(self._grid)
        self._arrange()
        text_size_controller().changed.connect(self._arrange)
        self.retranslate()

    def _add_card(self, key: str, interactive: bool) -> None:
        card = QFrame()
        card.setObjectName("scan_metric")
        caption = QLabel()
        caption.setTextFormat(Qt.TextFormat.PlainText)
        caption.setObjectName("metric_caption")
        caption.setWordWrap(True)
        if interactive:
            value = QPushButton()
            value.setProperty("role", "list")
            value.setCursor(Qt.CursorShape.PointingHandCursor)
            value.clicked.connect(lambda: self.metric_requested.emit(key))
        else:
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        emphasise(value, TITLE)
        column = QVBoxLayout(card)
        column.setContentsMargins(14, 8, 14, 10)
        column.setSpacing(_STACKED_SPACING)
        column.addWidget(caption)
        column.addWidget(value)
        self.cards.append(card)
        self.captions.append(caption)
        self.values.append(value)
        self._card_layouts.append(column)

    def show_totals(self, root: Node | None, state: str, errors: int = 0) -> None:
        """Show a recorded root and explicit empty/live/complete/partial state without filesystem calls."""
        self._root, self._state, self._errors = root, state, errors
        self.retranslate()

    def retranslate(self) -> None:
        """Refresh values and their accessible labels using the current language."""
        self.state.setText(tr("overview_" + self._state))
        set_style_property(self.state, "tone", _TONES.get(self._state, ""))
        self.state.setToolTip(tr("overview_coverage_hint"))
        self.problems.setText(tr("overview_problems", count=format_count(self._errors)))
        self.problems.setVisible(self._errors > 0)
        root = self._root
        amounts = ((format_size(root.size, self.unit), format_size(root.allocated, self.unit),
                    format_count(root.file_count), format_count(root.dir_count)) if root is not None else ("—",) * 4)
        for key, caption, value, amount in zip(_METRICS, self.captions, self.values, amounts, strict=True):
            text = tr("overview_" + key)
            caption.setText(text)
            value.setText(amount)
            value.setAccessibleName(text)
            value.setAccessibleDescription(amount)
        self.cards[1].setToolTip(tr("overview_allocation_hint"))
        self._arrange()

    def fit_width(self, width: int) -> None:
        """Use the viewport's available space, even if the previous grid widened its scroll body."""
        self._viewport_width = width
        self._arrange()

    def _arrange(self, _percent: int = 0) -> None:
        width = self.width() if self._viewport_width is None else self._viewport_width
        minima = [card.minimumSizeHint().width() for card in self.cards]
        spacing = self._grid.horizontalSpacing()
        if width >= max(text_scaled(_COMPACT_WIDTH), sum(minima) + 3 * spacing):
            columns = 4
        elif width >= max(minima[::2]) + max(minima[1::2]) + spacing:
            columns = 2
        else:
            columns = 1
        if columns == self._columns:
            return
        self._columns = columns
        if not self._grid.count():
            for index, card in enumerate(self.cards):
                self._grid.addWidget(card, index // columns, index % columns)
        else:
            items = [self._grid.takeAt(0) for _ in self.cards]
            for index, item in enumerate(items):
                self._grid.addItem(item, index // columns, index % columns)
        for column in range(4):
            self._grid.setColumnStretch(column, int(column < columns))

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: keep counters readable in a narrow window."""
        super().resizeEvent(event)
        self._arrange()
