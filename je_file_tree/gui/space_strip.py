"""The space strip: one bar that shows what a folder's space is made of, largest entry first.

It is a treemap flattened to a line. Tall, on the overview, its parts carry their names; thin, above the
result pages, it marks the part the selected entry lies in, so the strip also says *where you are* in the
scan. Every part can be pointed at, reached with the arrow keys and opened with a click or Enter.

The parts take tints of one hue in size order (``tonal_ramp``); everything else is neutral. A two-pixel gap
separates them, and names and amounts are text, so no part is told apart by its colour alone.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFocusEvent, QHelpEvent, QIcon, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPalette, QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_share, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.space_parts import MOST_PARTS, SpacePart, part_of, space_parts
from je_file_tree.gui.colours import blend, readable_ink, tonal_ramp
from je_file_tree.gui.fluent_style import FOCUS
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled

GAP = 2  # surface colour between two parts
_TALL, _THIN, _THIN_MARKED = 30, 6, 10
_ROOM = 3  # around the bar, for the focus ring
_CORNER = 4
_TEXT_PADDING = 8
_SMALLEST_PART = 4  # pixels: a part keeps enough width to be seen and pointed at
_HOVER = .16
_SWATCH = 12


class SpaceStrip(QWidget):
    """A folder's largest entries side by side. ``entry_requested(node)`` asks to open one of them."""

    entry_requested = Signal(object)
    recoloured = Signal()  # another palette reached the strip: ``swatch`` gives other colours now

    def __init__(self, parent: QWidget | None = None, *, tall: bool = False) -> None:
        super().__init__(parent)
        self.tall, self.unit = tall, AUTO_UNIT
        self.parts: tuple[SpacePart, ...] = ()
        self._root: Node | None = None
        self._read: tuple[object, ...] = ()  # what the parts were read from; unchanged, they are kept
        self._marked: Node | None = None
        self._hovered = -1
        self._focused = 0
        self._wanted = True
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def set_root(self, root: Node | None) -> None:
        """Show the parts of ``root``; asked again for an unchanged folder, it reads nothing."""
        read = (id(root), root.size, len(root.children)) if root is not None else ()
        if read == self._read and root is self._root:
            return
        self._root, self._read = root, read
        self.parts = space_parts(root)
        self._hovered, self._focused = -1, min(self._focused, max(len(self.parts) - 1, 0))
        self.retranslate()

    def mark(self, node: Node | None) -> None:
        """Mark the part ``node`` lies in (the selected entry); the folder itself marks nothing."""
        marked = part_of(self._root, node)
        if marked is not self._marked:
            self._marked = marked
            self.update()

    def set_wanted(self, wanted: bool) -> None:
        """Whether the page has a place for the strip; without parts it stays hidden either way."""
        self._wanted = wanted
        self.setVisible(wanted and bool(self.parts))

    def set_unit(self, unit: str) -> None:
        """Show amounts in ``unit``."""
        self.unit = unit
        self.retranslate()

    def retranslate(self) -> None:
        """Re-read the accessible texts and repaint."""
        self.setAccessibleName(tr("strip_name"))
        self.setAccessibleDescription("; ".join(self.describe(part) for part in self.parts))
        self.setVisible(self._wanted and bool(self.parts))
        self.update()

    def label(self, part: SpacePart) -> str:
        """The part's name: the entry's own, or how many smaller entries it stands for."""
        return part.node.name if part.node is not None else tr("strip_rest", count=format_count(part.count))

    def describe(self, part: SpacePart) -> str:
        """The part in one line: name, size and share."""
        return f"{self.label(part)}, {format_size(part.size, self.unit)}, {format_share(part.share)}"

    def colours(self) -> list[QColor]:
        """One fill per part in the current palette: tints of the accent, and a neutral rest."""
        palette = self.palette()
        surface = palette.color(QPalette.ColorRole.Base)
        ramp = tonal_ramp(palette.color(QPalette.ColorRole.Highlight), surface, MOST_PARTS)
        rest = palette.color(QPalette.ColorRole.Midlight)
        return [rest if part.node is None else ramp[number] for number, part in enumerate(self.parts)]

    def swatch(self, number: int) -> QIcon:
        """A small square in the colour of part ``number``, for a list that names the parts."""
        side = text_scaled(_SWATCH)
        pixmap = QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        colours = self.colours()
        if number < len(colours):
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colours[number])
            painter.drawRoundedRect(QRectF(0, 0, side, side), 3, 3)
            painter.end()
        return QIcon(pixmap)

    def boxes(self) -> list[QRectF]:
        """Where each part is drawn; widths follow the sizes, with a smallest width that stays visible."""
        if not self.parts:
            return []
        room = self.width() - 2 * _ROOM - GAP * (len(self.parts) - 1)
        widths = [max(_SMALLEST_PART, room * part.share) for part in self.parts]
        widest = max(range(len(widths)), key=widths.__getitem__)
        widths[widest] = max(_SMALLEST_PART, widths[widest] + room - sum(widths))  # it pays for the small ones
        boxes, left = [], float(_ROOM)
        for part, width in zip(self.parts, widths, strict=True):
            height = self._height(part)
            boxes.append(QRectF(left, (self.height() - height) / 2, width, height))
            left += width + GAP
        return boxes if not self.isRightToLeft() else [
            QRectF(self.width() - box.right(), box.top(), box.width(), box.height()) for box in boxes]

    def _height(self, part: SpacePart) -> int:
        if self.tall:
            return self.height() - 2 * _ROOM
        return _THIN_MARKED if part.node is not None and part.node is self._marked else _THIN

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Qt: as tall as its text, or as its thickest part."""
        height = max(text_scaled(_TALL), self.fontMetrics().height() + 10) if self.tall else _THIN_MARKED
        return QSize(text_scaled(240), height + 2 * _ROOM)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Qt: any width; the names give way before the parts do."""
        return QSize(0, self.sizeHint().height())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the parts, the names that fit whole, and the ring of the part with the keyboard."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        boxes, colours = self.boxes(), self.colours()
        text = self.palette().color(QPalette.ColorRole.Text)
        for number, (part, box, colour) in enumerate(zip(self.parts, boxes, colours, strict=True)):
            fill = blend(text, colour, _HOVER) if number == self._hovered else colour
            radius = _CORNER if self.tall else box.height() / 2
            path = QPainterPath()
            path.addRoundedRect(box, min(radius, box.width() / 2), min(radius, box.height() / 2))
            painter.fillPath(path, fill)
            if self.tall:
                self._paint_label(painter, box, part, fill)
        if self.hasFocus() and self._focused < len(boxes):
            painter.setPen(QPen(text, FOCUS))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            inset = FOCUS / 2 + .5
            painter.drawRoundedRect(boxes[self._focused].adjusted(-inset, -inset, inset, inset),
                                    _CORNER + 1, _CORNER + 1)
        painter.end()

    def _paint_label(self, painter: QPainter, box: QRectF, part: SpacePart, fill: QColor) -> None:
        """Name and share, the name alone, or nothing: a text is never cut inside its part."""
        name, share = self.label(part), format_share(part.share)
        room = box.width() - 2 * _TEXT_PADDING
        metrics = painter.fontMetrics()
        text = next((text for text in (f"{name}  {share}", name, share) if metrics.horizontalAdvance(text) <= room), "")
        if text:
            painter.setPen(readable_ink(fill))
            painter.drawText(box.adjusted(_TEXT_PADDING, 0, -_TEXT_PADDING, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def part_at(self, point: QPointF) -> int:
        """The part at ``point``, counting the whole height of the strip and the gap after each part; or -1."""
        for number, box in enumerate(self.boxes()):
            if box.left() - GAP / 2 <= point.x() <= box.right() + GAP / 2:
                return number
        return -1

    def _open(self, number: int) -> None:
        if 0 <= number < len(self.parts):
            part = self.parts[number]
            self.entry_requested.emit(part.node if part.node is not None else self._root)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: light the part under the pointer."""
        self._hover(self.part_at(event.position()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: a click opens the part it was released on."""
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            number = self.part_at(event.position())
            self._focused = max(number, 0)
            self._open(number)
        super().mouseReleaseEvent(event)

    def _hover(self, number: int) -> None:
        if number != self._hovered:
            self._hovered = number
            self.setCursor(Qt.CursorShape.PointingHandCursor if number >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the arrows, Home and End walk the parts; Enter and Space open one."""
        last = len(self.parts) - 1
        steps = {Qt.Key.Key_Left: self._focused - 1, Qt.Key.Key_Right: self._focused + 1,
                 Qt.Key.Key_Home: 0, Qt.Key.Key_End: last}
        if event.key() in steps and last >= 0:
            self._focused = max(0, min(last, steps[event.key()]))
            self._say_focused()
            self.update()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._open(self._focused)
        else:
            super().keyPressEvent(event)

    def _say_focused(self) -> None:
        """Name the part with the keyboard, for screen readers and beside the strip for everyone else."""
        if self._focused < len(self.parts):
            text = self.describe(self.parts[self._focused])
            self.setAccessibleName(f"{tr('strip_name')}: {text}")
            box = self.boxes()[self._focused]
            QToolTip.showText(self.mapToGlobal(box.bottomLeft().toPoint()), escape(text), self)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: say which part has the keyboard."""
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._say_focused()

    def event(self, event: QEvent) -> bool:
        """Qt: a tooltip per part, and no lit part once the pointer has left."""
        if event.type() == QEvent.Type.Leave:
            self._hover(-1)
        elif event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            number = self.part_at(QPointF(event.pos()))
            if number >= 0:
                part = self.parts[number]
                QToolTip.showText(event.globalPos(), f"{escape(self.describe(part))}<br>{escape(tr('strip_open'))}",
                                  self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: another font changes the height, another palette the fills."""
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.PaletteChange):
            self.updateGeometry()
            self.update()
        if event.type() == QEvent.Type.PaletteChange:
            self.recoloured.emit()
