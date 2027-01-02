"""Animated examples for the guide, including operations we never perform while filming."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter

from tools.guide_text import CAPTIONS, EXAMPLES, LANGUAGE
from tools.intro_film import H, INK, SOFT, STAGE, W, draw_line, ease, font


def example(painter: QPainter, now: float, name: str) -> None:
    """Bring in three rows, then let the viewer read all of them."""
    gradient = QLinearGradient(0, 0, W, H)
    gradient.setColorAt(0, QColor("#102c42"))
    gradient.setColorAt(1, QColor("#10182f"))
    painter.fillRect(QRectF(0, 0, W, STAGE + 14), gradient)
    mint = QColor("#64efd1")
    bold = QFont.Weight.Bold
    draw_line(painter, QPointF(184, 129), "FileTree    /    功能圖解", font(LANGUAGE, 32, bold), mint)
    draw_line(painter, QPointF(178, 243), CAPTIONS[name][0], font(LANGUAGE, 70, bold), INK)
    for i, (key, value) in enumerate(EXAMPLES[name]):
        t = ease(min(1., max(0., (now - .12 - i * .45) / .55)))
        y = 324 + i * 181 + 35 * (1 - t)
        painter.setOpacity(t)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#203a53"))
        painter.drawRoundedRect(QRectF(180, y, 1560, 151), 18, 18)
        colour = QColor(("#64efd1", "#8ebdff", "#ffd087")[i])
        draw_line(painter, QPointF(229, y + 92), f"0{i+1}", font("en", 46, bold), colour)
        draw_line(painter, QPointF(345, y + 91), key, font(LANGUAGE, 42, bold), INK, 468)
        draw_line(painter, QPointF(855, y + 91), value, font(LANGUAGE, 42), SOFT, 834)
    painter.setOpacity(1)
