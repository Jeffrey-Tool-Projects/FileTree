"""Compact scan totals and coverage state, rendered from already captured values.

One widget in two forms: *inline*, a single line in the results header, and *interactive*, the figures that
open the overview page, where each one leads to the page that explains it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.gui.fluent_style import set_style_property
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.locale_font import BODY, DISPLAY, TITLE, emphasise
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller

_METRICS = ("size", "allocated", "files", "folders")
_COMPACT_WIDTH = 680
_STACKED_SPACING, _INLINE_SPACING, _INLINE_GAP = 0, 5, 16
_TONES = {"complete": "success", "partial": "caution", "live": "accent"}  # the state chip's colour


class ResultOverview(QWidget):
    """Display constant-time root counters; coverage never implies recoverable space."""

    problems_requested = Signal()
    metric_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, interactive: bool = False, inline: bool = False) -> None:
        super().__init__(parent)
        self._root: Node | None = None
        self._state = "empty"
        self._errors = 0
        self.unit = "auto"
        self.inline = inline
        self._brief = False
        self._columns = 0
        self._viewport_width: int | None = None
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setProperty("role", "chip")
        self.state.setWordWrap(not inline)  # a long incomplete-scan notice wraps inside a narrow page
        self.problems = QPushButton()
        self.problems.setProperty("role", "quiet")
        self.problems.clicked.connect(self.problems_requested)
        self.cards: list[QFrame] = []
        self.captions: list[QLabel] = []
        self.values: list[QLabel | QPushButton] = []
        self._grid = QGridLayout()
        for key in _METRICS:
            self._add_card(key, interactive)
        if inline:
            self._assemble_inline()
        else:
            self._assemble_grid()
        self._arrange()
        text_size_controller().changed.connect(self._arrange)
        self.retranslate()

    def _assemble_grid(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(self._grid)
        # The header above the page says the state; these stay for the page's own readers, off the layout.
        for widget in (self.state, self.problems):
            widget.setParent(self)
            widget.hide()

    def _assemble_inline(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_INLINE_GAP)
        first, *rest = self.cards
        for widget in (first, self.state, *rest, self.problems):
            layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)  # the chip keeps its own height
        layout.addStretch(1)

    def _add_card(self, key: str, interactive: bool) -> None:
        """One figure and its caption: side by side in the header, stacked on the overview."""
        card = QFrame()
        caption = QLabel()
        caption.setTextFormat(Qt.TextFormat.PlainText)
        caption.setObjectName("metric_caption")
        caption.setWordWrap(not self.inline)
        if interactive:
            value = QPushButton()
            value.setProperty("role", "list")
            value.setCursor(Qt.CursorShape.PointingHandCursor)
            value.clicked.connect(lambda: self.metric_requested.emit(key))
            caption.setIndent(11)  # over the text of the button below it, which has a 10 px padding
        else:
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        leading = key == "size"
        if leading and interactive:
            emphasise(value, DISPLAY)
        elif self.inline and not leading:
            emphasise(value, BODY)
        else:
            emphasise(value, TITLE)
        caption.setVisible(not (self.inline and leading))  # the header's size stands beside the folder's name
        column = QBoxLayout(QBoxLayout.Direction.LeftToRight if self.inline else QBoxLayout.Direction.TopToBottom, card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(_INLINE_SPACING if self.inline else _STACKED_SPACING)
        column.addWidget(caption)
        column.addWidget(value)
        self.cards.append(card)
        self.captions.append(caption)
        self.values.append(value)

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
        self.problems.setVisible(self.inline and self._errors > 0)
        root = self._root
        amounts = ((format_size(root.size, self.unit), format_size(root.allocated, self.unit),
                    format_count(root.file_count), format_count(root.dir_count)) if root is not None else ("—",) * 4)
        for key, card, caption, value, amount in zip(_METRICS, self.cards, self.captions, self.values, amounts,
                                                     strict=True):
            text = tr("overview_" + key)
            caption.setText(text)
            value.setText(amount)
            value.setAccessibleName(text)
            value.setAccessibleDescription(amount)
            card.setToolTip(f"{text}: {amount}" if self.inline else "")
        self.cards[1].setToolTip(tr("overview_allocation_hint"))
        self._arrange()

    def set_brief(self, brief: bool) -> None:
        """Keep only the state (and problems) of an inline line, for a page that shows the figures itself."""
        if brief != self._brief:
            self._brief = brief
            self._arrange()

    def fit_width(self, width: int) -> None:
        """Use the width the page offers, even if the previous arrangement needs more."""
        self._viewport_width = width
        self._arrange()

    def _arrange(self, _percent: int = 0) -> None:
        width = self.width() if self._viewport_width is None else self._viewport_width
        if self.inline:
            self._fit_line(width)
        else:
            self._fit_grid(width)

    def _fit_line(self, width: int) -> None:
        """Keep the size and the state; the other counts leave from the end when the line is too short.

        Nothing is lost: they are on the overview page and in the tooltip of what stays.
        """
        self.cards[0].setVisible(not self._brief)
        used = self.cards[0].sizeHint().width() + _INLINE_GAP + self.state.sizeHint().width()
        if self._errors > 0:
            used += _INLINE_GAP + self.problems.sizeHint().width()
        for card in self.cards[1:]:
            used += _INLINE_GAP + card.sizeHint().width()
            card.setVisible(used <= width and not self._brief)

    def _fit_grid(self, width: int) -> None:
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
