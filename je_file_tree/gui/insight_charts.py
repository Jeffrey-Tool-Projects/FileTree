"""A heat map and a ring chart: hover for value and share, click to choose, export as PNG or SVG.

Both paint only from the values they were given (no filesystem work) and draw the same picture into an
SVG generator for vector export. Colour is never the only signal: every cell and slice has a tooltip
and an accessible description with its value, and the keyboard moves through cells and slices.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import atan2, degrees, hypot

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QImage, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import QMenu, QMessageBox, QToolTip, QWidget

from je_file_tree.core.formatting import format_share
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.colours import blend
from je_file_tree.gui.graphics_export import save_graphic
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.report_output import choose_report, report_owner

_LABEL_WIDTH = 140
_HEADER = 18
_POSITIVE, _NEGATIVE = QColor(semantic.CHANGE_UP), QColor(semantic.CHANGE_DOWN)  # the change colours used elsewhere


def _say_empty(painter: QPainter, size: QSize, widget: QWidget) -> None:
    """Write the chart's empty sentence where its picture would be."""
    painter.setPen(widget.palette().placeholderText().color())
    painter.drawText(QRect(QPoint(), size), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, tr("chart_empty"))


class _Exportable(QWidget):
    """Right-click (or the context-menu key) saves the chart as PNG or SVG."""

    def draw(self, painter: QPainter, size: QSize) -> None:
        """Paint the chart into ``painter`` at ``size``; used for the screen and for both exports."""
        raise NotImplementedError

    def paintEvent(self, event: QPaintEvent) -> None:
        """Qt: paint the chart."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(painter, self.size())
        painter.end()

    def svg(self) -> bytes:
        """The chart as SVG paths and text."""
        data = QByteArray()
        buffer = QBuffer(data)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(buffer.errorString())
        generator = QSvgGenerator()
        generator.setOutputDevice(buffer)
        generator.setSize(self.size())
        generator.setViewBox(QRect(QPoint(), self.size()))
        painter = QPainter(generator)
        try:
            self.draw(painter, self.size())
        finally:
            painter.end()
            buffer.close()
        return bytes(data)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Qt: offer the two exports."""
        menu = QMenu(self)
        menu.addAction(tr("chart_save_png"), lambda: self._save("png"))
        menu.addAction(tr("chart_save_svg"), lambda: self._save("svg"))
        menu.exec(event.globalPos())

    def _save(self, kind: str) -> None:
        owner = report_owner(self)
        file, sources = choose_report(self, tr(f"chart_save_{kind}"), f"chart.{kind}", f"{kind.upper()} (*.{kind})")
        if not file:
            return
        try:
            graphic = self.png() if kind == "png" else self.svg()
            owner = report_owner(self) or owner
            if owner is None:
                save_graphic(file, graphic)
            else:
                owner.export_graphic(file, graphic, sources)
        except OSError as error:
            QMessageBox.warning(self, tr(f"chart_save_{kind}"), tr("export_failed", reason=str(error)))

    def png(self) -> QImage:
        """The chart as an image of the widget's size."""
        return self.grab().toImage()


@dataclass(frozen=True, slots=True)
class HeatmapData:
    """Rows × columns of values; None is unknown. ``diverging`` colours negative and positive apart."""

    rows: tuple[str, ...]
    columns: tuple[str, ...]
    values: tuple[tuple[int | None, ...], ...]
    describe: Callable[[int, int, int | None], str]
    diverging: bool = False


class HeatmapWidget(_Exportable):
    """Cells coloured by value; hover shows the value and its share of the total, click emits the cell."""

    cell_chosen = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.data: HeatmapData | None = None
        self.current = (0, 0)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(140)

    def set_data(self, data: HeatmapData | None) -> None:
        """Show ``data`` (None clears the chart)."""
        self.data = data
        self.current = (0, 0)
        self._describe()
        self.update()

    def total(self) -> int:
        """Sum of absolute known values, the base of every share."""
        if self.data is None:
            return 0
        return sum(abs(value) for row in self.data.values for value in row if value is not None)

    def _grid(self, size: QSize) -> tuple[float, float]:
        data = self.data
        columns = max(1, len(data.columns)) if data else 1
        rows = max(1, len(data.rows)) if data else 1
        return (max(1.0, (size.width() - _LABEL_WIDTH) / columns), max(1.0, (size.height() - _HEADER) / rows))

    def cell_at(self, point: QPointF) -> tuple[int, int] | None:
        """The (row, column) under ``point``, if any."""
        if self.data is None:
            return None
        width, height = self._grid(self.size())
        column, row = int((point.x() - _LABEL_WIDTH) // width), int((point.y() - _HEADER) // height)
        if point.x() < _LABEL_WIDTH or point.y() < _HEADER:
            return None
        return (row, column) if 0 <= row < len(self.data.rows) and 0 <= column < len(self.data.columns) else None

    def colour(self, value: int | None) -> QColor:
        """The cell colour: neutral for unknown, sequential or diverging by magnitude."""
        base = self.palette().base().color()
        if value is None:
            return self.palette().mid().color()
        peak = max((abs(v) for row in self.data.values for v in row if v is not None), default=0) or 1
        if self.data.diverging:
            return blend(_POSITIVE if value > 0 else _NEGATIVE, base, max(0.0, min(1.0, abs(value) / peak)))
        return blend(self.palette().highlight().color(), base, max(0.0, min(1.0, value / peak)))

    def draw(self, painter: QPainter, size: QSize) -> None:
        """Paint labels and cells."""
        painter.fillRect(QRect(QPoint(), size), self.palette().window())
        data = self.data
        if data is None:
            _say_empty(painter, size, self)
            return
        width, height = self._grid(size)
        painter.setPen(self.palette().text().color())
        for row, label in enumerate(data.rows):
            painter.drawText(QRectF(0, _HEADER + row * height, _LABEL_WIDTH - 4, height),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                             painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideMiddle, _LABEL_WIDTH - 8))
        step = max(1, int(60 // width))
        for column in range(0, len(data.columns), step):
            painter.drawText(QRectF(_LABEL_WIDTH + column * width, 0, width * step, _HEADER),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), data.columns[column])
        for row, values in enumerate(data.values):
            for column, value in enumerate(values):
                rect = QRectF(_LABEL_WIDTH + column * width + 1, _HEADER + row * height + 1, width - 2, height - 2)
                painter.fillRect(rect, self.colour(value))
        if self.hasFocus():
            row, column = self.current
            painter.setPen(QPen(self.palette().text().color(), 2))
            painter.drawRect(QRectF(_LABEL_WIDTH + column * width, _HEADER + row * height, width, height))

    def text(self, row: int, column: int) -> str:
        """The cell's description and its share of the total."""
        value = self.data.values[row][column]
        text = self.data.describe(row, column, value)
        total = self.total()
        if value is not None and total:
            text += " · " + tr("chart_share", share=format_share(abs(value) / total))
        return text

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Qt: show the hovered cell."""
        cell = self.cell_at(event.position())
        if cell is not None:
            QToolTip.showText(event.globalPosition().toPoint(), self.text(*cell), self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Qt: choose the clicked cell."""
        cell = self.cell_at(event.position())
        if cell is not None and event.button() == Qt.MouseButton.LeftButton:
            self.current = cell
            self._describe()
            self.update()
            self.cell_chosen.emit(*cell)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Qt: arrows move between cells, Enter chooses one."""
        if self.data is None:
            super().keyPressEvent(event)
            return
        row, column = self.current
        moves = {Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0)}
        if event.key() in moves:
            down, right = moves[event.key()]
            self.current = (max(0, min(len(self.data.rows) - 1, row + down)),
                            max(0, min(len(self.data.columns) - 1, column + right)))
            self._describe()
            self.update()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.cell_chosen.emit(row, column)
        else:
            super().keyPressEvent(event)

    def _describe(self) -> None:
        if self.data is None or not self.data.rows or not self.data.columns:
            self.setAccessibleDescription(tr("chart_empty"))
            return
        self.setAccessibleDescription(self.text(*self.current))


@dataclass(frozen=True, slots=True)
class Slice:
    """One ring segment."""

    key: str
    label: str
    value: int
    colour: str


class RingChart(_Exportable):
    """Slices of a total, largest first; hover shows the share, click emits the slice key."""

    slice_chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.slices: tuple[Slice, ...] = ()
        self.describe: Callable[[Slice], str] = lambda part: part.label
        self.current = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(180, 180)

    def set_slices(self, slices: Sequence[Slice], describe: Callable[[Slice], str]) -> None:
        """Show positive slices, largest first."""
        self.slices = tuple(sorted((part for part in slices if part.value > 0), key=lambda part: -part.value))
        self.describe = describe
        self.current = 0
        self.setAccessibleDescription(self.text(0) if self.slices else tr("chart_empty"))
        self.update()

    def _ring(self, size: QSize) -> QRectF:
        side = min(size.width(), size.height()) - 16
        return QRectF((size.width() - side) / 2, (size.height() - side) / 2, side, side)

    def draw(self, painter: QPainter, size: QSize) -> None:
        """Paint the ring with a hole in the middle."""
        painter.fillRect(QRect(QPoint(), size), self.palette().window())
        total = sum(part.value for part in self.slices)
        if not total:
            _say_empty(painter, size, self)  # a blank square read as a chart still loading (UI plan #309)
            return
        ring = self._ring(size)
        start = 90 * 16
        for index, part in enumerate(self.slices):
            span = -round(360 * 16 * part.value / total)
            painter.setBrush(QColor(part.colour))
            painter.setPen(QPen(self.palette().window().color(), 3 if index == self.current and self.hasFocus() else 1))
            painter.drawPie(ring, start, span)
            start += span
        hole = ring.adjusted(ring.width() * .3, ring.height() * .3, -ring.width() * .3, -ring.height() * .3)
        painter.setBrush(self.palette().window())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(hole)

    def slice_at(self, point: QPointF) -> int | None:
        """The slice index under ``point`` (the hole and the corners have none)."""
        ring = self._ring(self.size())
        centre = ring.center()
        dx, dy = point.x() - centre.x(), centre.y() - point.y()
        distance = hypot(dx, dy)
        if not self.slices or distance > ring.width() / 2 or distance < ring.width() * .2:
            return None
        angle = (90 - degrees(atan2(dy, dx))) % 360  # clockwise from the top, like the drawing
        total = sum(part.value for part in self.slices)
        reached = 0.0
        for index, part in enumerate(self.slices):
            reached += 360 * part.value / total
            if angle < reached:
                return index
        return len(self.slices) - 1

    def text(self, index: int) -> str:
        """The slice's description and its share."""
        part = self.slices[index]
        total = sum(other.value for other in self.slices)
        return f"{self.describe(part)} · {tr('chart_share', share=format_share(part.value / total))}"

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Qt: show the hovered slice."""
        index = self.slice_at(event.position())
        if index is None:
            QToolTip.hideText()
        else:
            QToolTip.showText(event.globalPosition().toPoint(), self.text(index), self)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Qt: choose the clicked slice."""
        index = self.slice_at(event.position())
        if index is not None and event.button() == Qt.MouseButton.LeftButton:
            self.current = index
            self.setAccessibleDescription(self.text(index))
            self.update()
            self.slice_chosen.emit(self.slices[index].key)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Qt: arrows move between slices, Enter chooses one."""
        if not self.slices:
            super().keyPressEvent(event)
            return
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Up):
            step = 1 if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down) else -1
            self.current = (self.current + step) % len(self.slices)
            self.setAccessibleDescription(self.text(self.current))
            self.update()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.slice_chosen.emit(self.slices[self.current].key)
        else:
            super().keyPressEvent(event)
