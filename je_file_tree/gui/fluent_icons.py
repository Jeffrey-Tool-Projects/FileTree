"""Line icons in the Fluent manner, drawn at run time in a palette colour (no image files).

Each icon is a list of strokes on a 24-unit grid; ``icon`` paints them with round caps at several
pixel sizes, in the given colour for normal use and a muted colour when disabled. Callers repaint
icons when the palette changes, so they always match the theme, high contrast included.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap

_SIZES = (16, 20, 24, 32, 40, 48)


def _lines(*points: tuple[float, float]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    return path


def _closed(*points: tuple[float, float]) -> QPainterPath:
    path = _lines(*points)
    path.closeSubpath()
    return path


def _circle(x: float, y: float, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), radius, radius)
    return path


def _rounded(left: float, top: float, right: float, bottom: float, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(left, top, right - left, bottom - top), radius, radius)
    return path


def _star(x: float, y: float, size: float) -> QPainterPath:
    inner = size * .28
    return _closed((x, y - size), (x + inner, y - inner), (x + size, y), (x + inner, y + inner),
                   (x, y + size), (x - inner, y + inner), (x - size, y), (x - inner, y - inner))


def _arrow(start: tuple[float, float], end: tuple[float, float]) -> list[QPainterPath]:
    direction = 1 if end[0] > start[0] else -1
    head = end[0] - 4 * direction
    return [_lines(start, end), _lines((head, end[1] - 4), end, (head, end[1] + 4))]


def _arc(left: float, top: float, right: float, bottom: float, start: float, span: float) -> QPainterPath:
    """Part of an ellipse; angles in degrees, counted anticlockwise from three o'clock as Qt does."""
    box = QRectF(left, top, right - left, bottom - top)
    path = QPainterPath()
    path.arcMoveTo(box, start)
    path.arcTo(box, start, span)
    return path


def _refresh() -> list[QPainterPath]:
    arc = QPainterPath()
    arc.arcMoveTo(QRectF(4.5, 4.5, 15, 15), 60)
    arc.arcTo(QRectF(4.5, 4.5, 15, 15), 60, 280)
    return [arc, _lines((15.5, 3.5), (15.8, 6.4), (12.8, 7.2))]


def _person() -> list[QPainterPath]:
    shoulders = QPainterPath(QPointF(5, 20.5))
    shoulders.cubicTo(QPointF(5, 13.5), QPointF(19, 13.5), QPointF(19, 20.5))
    return [_circle(12, 8, 3.8), shoulders]


def _page() -> list[QPainterPath]:
    """A sheet with its top right corner folded."""
    return [_closed((5.5, 3), (14, 3), (18.5, 7.5), (18.5, 21), (5.5, 21)), _lines((14, 3), (14, 7.5), (18.5, 7.5))]


_SHAPES: dict[str, Callable[[], list[QPainterPath]]] = {
    "chart": lambda: [_rounded(3.5, 4.5, 20.5, 19.5, 2.5), _lines((11, 4.5), (11, 19.5)), _lines((11, 12), (20.5, 12))],
    "largest": lambda: [_lines((4, 7), (20, 7)), _lines((4, 12), (15, 12)), _lines((4, 17), (10, 17))],
    "search": lambda: [_circle(10.5, 10.5, 6), _lines((15, 15), (20, 20))],
    "cleanup": lambda: [_star(10, 13, 7), _star(18.5, 5.5, 2.8)],
    "types": lambda: [_circle(12, 12, 8.5), _lines((12, 3.5), (12, 12), (19.4, 16.2))],
    "age": lambda: [_circle(12, 12, 8.5), _lines((12, 7), (12, 12), (15.5, 14))],
    "changes": lambda: [*_arrow((4, 8), (19, 8)), *_arrow((20, 16), (5, 16))],
    "problems": lambda: [_closed((12, 3.8), (21, 19.8), (3, 19.8)), _lines((12, 9.5), (12, 14)),
                         _circle(12, 17, .4)],
    "users": _person,
    "programs": lambda: [_rounded(4, 4, 11, 11, 1.5), _rounded(13, 4, 20, 11, 1.5),
                         _rounded(4, 13, 11, 20, 1.5), _rounded(13, 13, 20, 20, 1.5)],
    "ai": lambda: [_rounded(7, 7, 17, 17, 2), _circle(12, 12, 1.8),
                   _lines((10, 3.5), (10, 7)), _lines((14, 3.5), (14, 7)),
                   _lines((10, 17), (10, 20.5)), _lines((14, 17), (14, 20.5)),
                   _lines((3.5, 10), (7, 10)), _lines((3.5, 14), (7, 14)),
                   _lines((17, 10), (20.5, 10)), _lines((17, 14), (20.5, 14))],
    "git": lambda: [_circle(7.5, 6, 2.2), _circle(7.5, 18, 2.2), _circle(16.5, 9, 2.2),
                    _lines((7.5, 8.2), (7.5, 15.8)), _lines((16.5, 11.2), (16.5, 13.5), (7.5, 15.8))],
    "folder": lambda: [_closed((3.5, 6.5), (9.5, 6.5), (11.5, 8.5), (20.5, 8.5), (20.5, 18.5), (3.5, 18.5))],
    "refresh": _refresh,
    "stop": lambda: [_rounded(6.5, 6.5, 17.5, 17.5, 2)],
    "help": lambda: [_circle(12, 12, 8.5), _question(), _circle(12, 16.6, .4)],
    # Entry kinds, drawn large on the folder-contents tiles and the start page.
    "file": _page,
    "document": lambda: [*_page(), _lines((8.5, 12), (15.5, 12)), _lines((8.5, 15), (15.5, 15)),
                         _lines((8.5, 18), (12.5, 18))],
    "image": lambda: [_rounded(3.5, 5, 20.5, 19, 2.5), _lines((3.5, 16.5), (9, 11.5), (13, 15), (15.5, 12.5),
                                                              (20.5, 17)), _circle(15.5, 8.8, 1.5)],
    "video": lambda: [_rounded(3.5, 5.5, 20.5, 18.5, 2.5), _closed((10, 9), (15.5, 12), (10, 15))],
    "audio": lambda: [_circle(7.5, 17.5, 2.5), _circle(17, 15.5, 2.5), _lines((10, 17.5), (10, 6), (19.5, 4),
                                                                             (19.5, 15.5))],
    "archive": lambda: [_rounded(4.5, 3.5, 19.5, 20.5, 2), _lines((12, 3.5), (12, 6)), _lines((12, 8), (12, 10)),
                        _rounded(10, 12, 14, 16, 1)],
    "code": lambda: [_lines((8.5, 7), (3.5, 12), (8.5, 17)), _lines((15.5, 7), (20.5, 12), (15.5, 17)),
                     _lines((13.5, 5), (10.5, 19))],
    "program": lambda: [_rounded(3.5, 4.5, 20.5, 19.5, 2), _lines((3.5, 8.5), (20.5, 8.5)),
                        _lines((8, 12.5), (11, 15), (8, 17.5)), _lines((13, 17.5), (16.5, 17.5))],
    "drive": lambda: [_rounded(2.5, 7.5, 21.5, 16.5, 2.5), _lines((6, 12), (12, 12)), _circle(17.5, 12, .8)],
    "download": lambda: [_lines((12, 3.5), (12, 15)), _lines((7.5, 10.5), (12, 15), (16.5, 10.5)),
                         _lines((4.5, 19.5), (19.5, 19.5))],
    "desktop": lambda: [_rounded(3, 4.5, 21, 15.5, 2), _lines((12, 15.5), (12, 19.5)), _lines((8, 19.5), (16, 19.5))],
    "home": lambda: [_lines((3, 11.5), (12, 4), (21, 11.5)), _lines((5.5, 9.5), (5.5, 20), (18.5, 20), (18.5, 9.5)),
                     _lines((10, 20), (10, 14.5), (14, 14.5), (14, 20))],
    "tiles": lambda: [_rounded(3.5, 3.5, 10.5, 10.5, 1.5), _rounded(13.5, 3.5, 20.5, 10.5, 1.5),
                      _rounded(3.5, 13.5, 10.5, 20.5, 1.5), _rounded(13.5, 13.5, 20.5, 20.5, 1.5)],
    # The window's own controls: the page list, steps between pages, the side panes, more.
    "menu": lambda: [_lines((4.5, 7), (19.5, 7)), _lines((4.5, 12), (19.5, 12)), _lines((4.5, 17), (19.5, 17))],
    "back": lambda: [_lines((19.5, 12), (4.5, 12)), _lines((10.5, 6), (4.5, 12), (10.5, 18))],
    "forward": lambda: [_lines((4.5, 12), (19.5, 12)), _lines((13.5, 6), (19.5, 12), (13.5, 18))],
    "pane_tree": lambda: [_rounded(3.5, 5, 20.5, 19, 2.5), _lines((9.5, 5), (9.5, 19)), _lines((6, 9), (7, 9)),
                          _lines((6, 12), (7, 12))],
    "pane_details": lambda: [_rounded(3.5, 5, 20.5, 19, 2.5), _lines((14.5, 5), (14.5, 19)),
                             _lines((17, 9), (18, 9)), _lines((17, 12), (18, 12))],
    "more": lambda: [_circle(6, 12, .7), _circle(12, 12, .7), _circle(18, 12, .7)],
    "add": lambda: [_lines((12, 5), (12, 19)), _lines((5, 12), (19, 12))],
    "budget": lambda: [_arc(4, 5.5, 20, 21.5, 200, -220), _lines((12, 13.5), (16, 9.5)), _circle(12, 13.5, .7)],
    "details": lambda: [_lines((9, 6.5), (20.5, 6.5)), _lines((9, 12), (20.5, 12)), _lines((9, 17.5), (20.5, 17.5)),
                        _circle(4.8, 6.5, .6), _circle(4.8, 12, .6), _circle(4.8, 17.5, .6)],
}



def _question() -> QPainterPath:
    path = QPainterPath(QPointF(9.4, 9.6))
    path.cubicTo(QPointF(9.4, 6.4), QPointF(14.8, 6.4), QPointF(14.6, 9.6))
    path.cubicTo(QPointF(14.4, 11.6), QPointF(12, 11.6), QPointF(12, 13.8))
    return path


NAMES = tuple(_SHAPES)


_DRAWN: dict[tuple[str, int, int], QIcon] = {}  # one per icon and palette; a theme change adds a few more


def icon(name: str, colour: QColor, disabled: QColor | None = None) -> QIcon:
    """The named line icon in ``colour`` (and ``disabled`` for the disabled state).

    Drawn once per colour pair: the result navigation asks for every page's icon each time its texts
    are updated, and drawing them all took about 100 ms, after every Follow changes refresh too
    (U-20261120-02).
    """
    disabled = disabled or colour
    key = (name, colour.rgba(), disabled.rgba())
    drawn = _DRAWN.get(key)
    if drawn is None:
        strokes = _SHAPES[name]()
        drawn = QIcon()
        for mode, ink in ((QIcon.Mode.Normal, colour), (QIcon.Mode.Disabled, disabled)):
            for size in _SIZES:
                drawn.addPixmap(_render(strokes, ink, size), mode)
        _DRAWN[key] = drawn
    return drawn


def palette_icon(name: str, palette: QPalette) -> QIcon:
    """The named icon in the palette's text colour, muted when disabled."""
    return icon(name, palette.color(QPalette.ColorRole.WindowText),
                palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText))


def _render(strokes: list[QPainterPath], ink: QColor, size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    painter.setPen(QPen(ink, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for stroke in strokes:
        painter.drawPath(stroke)
    painter.end()
    return pixmap
