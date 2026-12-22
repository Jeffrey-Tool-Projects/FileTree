"""The overview's figures as cards: one click opens the page or tool behind each number."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.icon_tile import IconTile
from je_file_tree.gui.overview_insights import CARDS, Insight, InsightSources, insights
from je_file_tree.gui.text_scale import text_scaled

_CARD_WIDTH = 190  # unscaled minimum card width; the grid uses as many columns as fit (4, 2 or 1)
_COLUMNS = (4, 2, 1)
_WIDE = "cleanable"  # what most people came for: two cards wide, so the other six fill the rows evenly
# The scan's capacity is the figure and the strip above the cards, so it gets no card of its own.
SHOWN = (_WIDE, *(key for key in CARDS if key not in (_WIDE, "capacity")))
_LOOKS = {"cleanable": ("cleanup", semantic.CLEANUP), "duplicates": ("tiles", semantic.DUPLICATES),
          "media": ("image", semantic.MEDIA), "large": ("largest", semantic.LARGEST),
          "recent": ("age", semantic.DOWNLOADS), "anomalies": ("problems", semantic.DANGER),
          "review": ("details", semantic.REVIEW)}


class InsightCards(QWidget):
    """A grid of card buttons that reflows from four columns down to one on narrow windows."""

    target_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.buttons: dict[str, IconTile] = {}
        self.items: dict[str, Insight] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(8)
        self._columns = 0
        for key in SHOWN:
            button = IconTile(*_LOOKS[key], "", compact=True)
            button.setObjectName("insight_card")
            # Long text must not widen the page (full text in the tooltip).
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _checked=False, card=key: self._clicked(card))
            self.buttons[key] = button
        self._arrange()

    def show_insights(self, sources: InsightSources, unit: str) -> None:
        """Show every card's value and explanation; unknown values stay marked as unknown."""
        for item in insights(sources, unit, tr):
            self.items[item.key] = item
            button = self.buttons.get(item.key)
            if button is None:
                continue
            title = tr(f"insight_{item.key}")
            # The wide card has room for its explanation; on the others it stays in the tooltip and the
            # accessible description. An unknown value says why instead of showing a bare dash.
            caption = f"{title} · {item.detail}" if item.key == _WIDE and item.known else title
            button.set_texts(item.value if item.known else item.detail, caption)
            hint = tr("insight_open", target=tr(f"insight_target_{item.target}"))
            button.setToolTip(f"{title}: {item.value} · {item.detail}\n{hint}")
            button.setAccessibleName(f"{title}: {item.value}")
            button.setAccessibleDescription(f"{item.detail}. {hint}")
            button.setEnabled(sources.root is not None)

    def changeEvent(self, event: QEvent) -> None:
        """Qt: another text size fits another number of columns."""
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and self.buttons:
            self._arrange()

    def _clicked(self, key: str) -> None:
        item = self.items.get(key)
        if item is not None:
            self.target_requested.emit(item.target)

    def _arrange(self) -> None:
        width = max(1, self.width())
        columns = next((count for count in _COLUMNS if count * text_scaled(_CARD_WIDTH) <= width), 1)
        if columns == self._columns:
            return
        self._columns = columns
        for button in self.buttons.values():
            self._grid.removeWidget(button)
        cell = 0
        for key in SHOWN:
            span = min(2, columns) if key == _WIDE else 1
            self._grid.addWidget(self.buttons[key], cell // columns, cell % columns, 1, span)
            cell += span
        for column in range(max(_COLUMNS)):
            self._grid.setColumnStretch(column, int(column < columns))

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: reflow the cards for the new width."""
        super().resizeEvent(event)
        self._arrange()
