"""Keep each chart legend entry intact while wrapping between entries."""

from __future__ import annotations

import html
from collections.abc import Sequence

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QLabel, QLayout, QLayoutItem, QSizePolicy, QWidget


class ChartLegend(QWidget):
    """A small flowing set of nonwrapping labels, with ordinary text and accessible names.

    Do not insert U+2060 to prevent CJK line breaks: native Windows measurements after
    warming the base font took 387.6–536.8 ms for a label containing that character,
    versus 0.07–0.43 ms for ordinary/nonbreaking-space/rich-text labels (2026-10-16).
    Keeping each entry in its own label preserves wrapping without that font fallback.
    """

    chosen = Signal(str)  # the key of a clickable entry (``set_keys``)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._flow = _LegendLayout(self)
        self._items: tuple[tuple[str, str], ...] = ()
        self._labels: list[QLabel] = []
        self._keys: tuple[str, ...] = ()

    def set_keys(self, keys: Sequence[str]) -> None:
        """Make the entries clickable, one key per entry in order; an empty key leaves its entry plain.

        A click or Enter on an entry emits ``chosen`` with its key (UI plan #309: the age legend opens the
        largest files of that age, like a row of the Age list).
        """
        self._keys = tuple(keys)
        for index, label in enumerate(self._labels):
            key = self._keys[index] if index < len(self._keys) else ""
            label.setProperty("legend_key", key)
            label.setCursor(Qt.CursorShape.PointingHandCursor if key else Qt.CursorShape.ArrowCursor)
            label.setFocusPolicy(Qt.FocusPolicy.TabFocus if key else Qt.FocusPolicy.NoFocus)

    def set_items(self, items: Sequence[tuple[str, str]]) -> None:
        """Show color/text pairs in order; unchanged entries retain their existing widgets."""
        values = tuple(items)
        if values == self._items:
            return
        while (item := self._flow.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._items = values
        self._labels = []
        for colour, text in values:
            label = _Entry(self)
            label.chosen.connect(self.chosen)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setText(f'<span style="color:{html.escape(colour, quote=True)}">&#9632;</span> {html.escape(text)}')
            label.setAccessibleName(text)
            label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self._flow.addWidget(label)
            label.show()
            self._labels.append(label)
        self.set_keys(())
        self.updateGeometry()

    def labels(self) -> tuple[QLabel, ...]:
        """The current ordered entry labels, excluding retired widgets awaiting deletion."""
        return tuple(self._labels)


class _Entry(QLabel):
    """One legend entry; a keyed one reports clicks and Enter/Space itself.

    Its own handlers, not an event filter on the legend: a filter is still called while a closing window
    destroys its labels, and a Python filter reached half-destroyed widgets (Windows heap corruption on CI,
    2026-12-20).
    """

    chosen = Signal(str)

    def _choose(self) -> bool:
        key = self.property("legend_key")
        if key:
            self.chosen.emit(str(key))
        return bool(key)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: a click chooses a keyed entry."""
        if not (event.button() == Qt.MouseButton.LeftButton and self._choose()):
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: Enter or Space chooses a keyed entry."""
        if not (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._choose()):
            super().keyPressEvent(event)


class _LegendLayout(QLayout):
    """Lay out a bounded set of legend labels without splitting any entry."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self._entries: list[QLayoutItem] = []
        self._horizontal_gap = 12
        self._vertical_gap = 4

    def addItem(self, item: QLayoutItem) -> None:
        """Qt: append one item and invalidate cached geometry."""
        self._entries.append(item)
        self.invalidate()

    def count(self) -> int:
        """Qt: number of entry widgets."""
        return len(self._entries)

    def itemAt(self, index: int) -> QLayoutItem | None:
        """Qt: the entry at an index, or None when outside the layout."""
        return self._entries[index] if 0 <= index < len(self._entries) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        """Qt: remove an entry without destroying its widget."""
        if not 0 <= index < len(self._entries):
            return None
        item = self._entries.pop(index)
        self.invalidate()
        return item

    def expandingDirections(self) -> Qt.Orientation:
        """Qt: labels retain their natural size."""
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        """Qt: additional rows are needed when the pane narrows."""
        return True

    def heightForWidth(self, width: int) -> int:
        """Qt: calculate the height without changing widget geometry."""
        return self._arrange(QRect(0, 0, width, 0), measure=True)

    def minimumSize(self) -> QSize:
        """Qt: reserve enough width for the longest complete entry."""
        size = QSize(0, 0)
        for item in self._entries:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def sizeHint(self) -> QSize:
        """Qt: let available width determine wrapping."""
        return self.minimumSize()

    def setGeometry(self, rect: QRect) -> None:
        """Qt: position entries using the same wrapping as heightForWidth."""
        super().setGeometry(rect)
        self._arrange(rect, measure=False)

    def _arrange(self, rect: QRect, *, measure: bool) -> int:
        margins = self.contentsMargins()
        content = rect.marginsRemoved(margins)
        x, y, row_height = content.x(), content.y(), 0
        for item in self._entries:
            size = item.sizeHint()
            if x > content.x() and x + size.width() > content.x() + content.width():
                x = content.x()
                y += row_height + self._vertical_gap
                row_height = 0
            if not measure:
                item.setGeometry(QRect(QPoint(x, y), size))
            x += size.width() + self._horizontal_gap
            row_height = max(row_height, size.height())
        return y + row_height + margins.bottom() - rect.y()
