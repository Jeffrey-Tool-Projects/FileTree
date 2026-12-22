"""How removal advice (``core.advice``) is worded and coloured in lists, highlights and details."""

from __future__ import annotations

import sys

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from je_file_tree.core.advice import LOW, MANAGED, PENDING, PERSONAL, PROTECTED, REVIEW, Advice
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.gui.chart_palette import COLOUR_BLIND, STANDARD
from je_file_tree.gui.cleanup_text import explanation, title
from je_file_tree.gui.i18n import tr

# Mid-tone inks with at least 3:1 on the light and the dark surface; the label always says the same. The
# colour-blind set (Settings → colour-blind chart colours) follows Okabe and Ito: no red/green pair.
ADVICE_PALETTES = {
    STANDARD: {LOW: "#2e9e5b", REVIEW: "#bd8500", PERSONAL: "#6f7682", PROTECTED: "#d64545",
               MANAGED: "#8e5bd6", PENDING: "#90959e"},
    COLOUR_BLIND: {LOW: "#0f78b8", REVIEW: "#b88700", PERSONAL: "#6f7682", PROTECTED: "#d55e00",
                   MANAGED: "#8c6bb1", PENDING: "#90959e"},
}
ADVICE_COLOURS = ADVICE_PALETTES[STANDARD]
# A shape per answer, so it never rests on colour alone (UI review, U-20261219-09).
SHAPES = {LOW: "circle", REVIEW: "triangle", PERSONAL: "square", PROTECTED: "octagon", MANAGED: "diamond",
          PENDING: "ring"}
_DOT, _CANVAS, _SCALE = 10, 16, 2
_icons: dict[tuple[str, str], QIcon] = {}


def label(advice: Advice) -> str:
    """The short answer shown in a cell."""
    return tr(f"advice_{advice.kind}")


def reason(advice: Advice) -> str:
    """Why: the rule's evidence or the protected place, as a full sentence."""
    if advice.group is not None:
        return (f"{title(advice.group.key)} — {tr(f'advice_{advice.kind}_tip')}\n"
                + explanation(advice.group.key, advice.group.details))
    if advice.protection is not None:
        return tr("advice_protected_tip", reason=tr(f"protected_{advice.protection.reason}"))
    return tr(f"advice_{advice.kind}_tip")


def summary(advice: Advice) -> str:
    """The answer and its reason on one line (tooltips, details)."""
    return tr("advice_summary", label=label(advice), reason=reason(advice))


def tree_label(advice: Advice, contained: tuple[int, int, tuple[str, ...]] | None, unit: str) -> str:
    """Concise folder-tree mark: the matched rule name, a protection notice or a contained summary."""
    if advice.group is not None:
        return title(advice.group.key)
    if advice.kind in (PROTECTED, MANAGED):
        return label(advice)
    if advice.kind == PERSONAL and contained is not None:
        count, size, _keys = contained
        return tr("tree_contains_cleanup", count=format_count(count), size=format_size(size, unit))
    return ""


def tree_icon(advice: Advice) -> QIcon | None:
    """Coloured marker for flagged, protected or OS-managed entries in the folder tree."""
    if advice.group is not None or advice.kind in (PROTECTED, MANAGED):
        return dot(advice.kind)
    return None


def tree_tooltip(advice: Advice, contained: tuple[int, int, tuple[str, ...]] | None, unit: str) -> str:
    """Full hover explanation for a folder-tree advice cell."""
    if advice.group is not None or advice.kind in (PROTECTED, MANAGED):
        return summary(advice)
    if advice.kind == PERSONAL and contained is not None:
        count, size, keys = contained
        groups = ", ".join(title(key) for key in keys[:4])
        return tr("tree_contains_cleanup_tip", count=format_count(count), size=format_size(size, unit), groups=groups)
    return summary(advice)


def _palette() -> str:
    app = QApplication.instance()
    controller = getattr(app, "_filetree_palette_controller", None) if app is not None else None
    return controller.choice if controller is not None else STANDARD


def colour(kind: str) -> str:
    """The ink of ``kind`` in the chart palette in use (standard or colour-blind)."""
    return ADVICE_PALETTES[_palette()][kind]


def legend() -> list[tuple[str, str]]:
    """Colour and label of every answer a finished scan can give on this platform."""
    kinds = [LOW, REVIEW, PERSONAL, PROTECTED] + ([MANAGED] if sys.platform == "win32" else [])
    return [(colour(kind), tr(f"advice_{kind}")) for kind in kinds]


def _shape(kind: str) -> QPainterPath:
    path, box = QPainterPath(), QRectF((_CANVAS - _DOT) / 2, (_CANVAS - _DOT) / 2, _DOT, _DOT)
    centre, radius = box.center(), _DOT / 2
    shape = SHAPES.get(kind, "circle")
    if shape in ("circle", "ring"):
        path.addEllipse(box)
    elif shape == "square":
        path.addRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 1.5, 1.5)
    else:
        corners = {"triangle": (3, -90.0), "diamond": (4, -90.0), "octagon": (8, -22.5)}[shape]
        points = [QPointF(centre.x() + radius * math.cos(math.radians(corners[1] + 360 * i / corners[0])),
                          centre.y() + radius * math.sin(math.radians(corners[1] + 360 * i / corners[0])))
                  for i in range(corners[0])]
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)
        path.closeSubpath()
    return path


def dot(kind: str) -> QIcon:
    """The marker of ``kind``: its own shape in its colour (drawn once, at twice the size for sharp scaling)."""
    key = (kind, _palette())
    icon = _icons.get(key)
    if icon is None:
        pixmap = QPixmap(_CANVAS * _SCALE, _CANVAS * _SCALE)
        pixmap.setDevicePixelRatio(_SCALE)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(colour(kind))
        if SHAPES.get(kind) == "ring":
            painter.setPen(QPen(ink, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
        painter.drawPath(_shape(kind))
        painter.end()
        icon = _icons[key] = QIcon(pixmap)
    return icon
