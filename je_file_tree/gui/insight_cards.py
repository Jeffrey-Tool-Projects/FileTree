"""The overview's eight cards as buttons: one click opens the page or tool behind each number."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QPushButton, QSizePolicy, QWidget

from je_file_tree.gui.i18n import tr
from je_file_tree.gui.overview_insights import CARDS, Insight, InsightSources, insights
from je_file_tree.gui.text_scale import text_scaled

_CARD_WIDTH = 190  # unscaled minimum card width; the grid uses as many columns as fit (1 to 4)
_MAX_COLUMNS = 4


class InsightCards(QWidget):
    """A grid of card buttons that reflows from four columns down to one on narrow windows."""

    target_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.buttons: dict[str, QPushButton] = {}
        self.items: dict[str, Insight] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(8)
        self._columns = 0
        for key in CARDS:
            button = QPushButton()
            button.setObjectName("insight_card")
            button.setProperty("role", "list")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            # Like the dashboard's folder buttons: long text must not widen the page (full text in the tooltip).
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            button.clicked.connect(lambda _checked=False, card=key: self._clicked(card))
            self.buttons[key] = button
        self._arrange()

    def show_insights(self, sources: InsightSources, unit: str) -> None:
        """Show every card's value and explanation; unknown values stay marked as unknown."""
        for item in insights(sources, unit, tr):
            self.items[item.key] = item
            button = self.buttons[item.key]
            title = tr(f"insight_{item.key}")
            # The explanation stays in the tooltip and accessible description: the list style fits two lines.
            button.setText(f"{title}\n{item.value}".replace("&", "&&"))
            hint = tr("insight_open", target=tr(f"insight_target_{item.target}"))
            button.setToolTip(f"{title}: {item.value} · {item.detail}\n{hint}")
            button.setAccessibleName(f"{title}: {item.value}")
            button.setAccessibleDescription(f"{item.detail}. {hint}")
            button.setEnabled(sources.root is not None)
        self._fit_heights()

    def _fit_heights(self) -> None:
        """Keep both lines of every card: the grid kept a one-line minimum and cut them to 36 of 45 px."""
        for button in self.buttons.values():
            button.setMinimumHeight(button.sizeHint().height())

    def changeEvent(self, event: QEvent) -> None:
        """Qt: a new font or style changes how tall two lines are."""
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and hasattr(self, "buttons"):
            self._fit_heights()

    def _clicked(self, key: str) -> None:
        item = self.items.get(key)
        if item is not None:
            self.target_requested.emit(item.target)

    def _arrange(self) -> None:
        width = max(1, self.width())
        columns = max(1, min(_MAX_COLUMNS, width // text_scaled(_CARD_WIDTH)))
        if columns == self._columns:
            return
        self._columns = columns
        for button in self.buttons.values():
            self._grid.removeWidget(button)
        for index, key in enumerate(CARDS):
            self._grid.addWidget(self.buttons[key], index // columns, index % columns)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: reflow the cards for the new width."""
        super().resizeEvent(event)
        self._arrange()
