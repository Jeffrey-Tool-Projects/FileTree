"""Prefer installed Japanese/Korean UI fonts, at the chosen text size, preserving the user's base style."""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget

from je_file_tree.gui.text_scale import scaled_font, text_scale

_FAMILIES = {
    "ja": {"win32": ("Yu Gothic UI", "Yu Gothic", "Meiryo"),
           "darwin": ("Hiragino Sans", "Hiragino Kaku Gothic ProN"),
           "other": ("Noto Sans CJK JP", "Noto Sans JP")},
    "ko": {"win32": ("Malgun Gothic",), "darwin": ("Apple SD Gothic Neo", "AppleGothic"),
           "other": ("Noto Sans CJK KR", "Noto Sans KR")},
    # Without a family of their own, Chinese texts took Qt's fallback, which can pick a Japanese face and
    # draw Japanese shapes of shared characters (UI plan #310).
    "zh-TW": {"win32": ("Microsoft JhengHei UI", "Microsoft JhengHei"), "darwin": ("PingFang TC",),
              "other": ("Noto Sans CJK TC", "Noto Sans TC")},
    "zh-CN": {"win32": ("Microsoft YaHei UI", "Microsoft YaHei"), "darwin": ("PingFang SC",),
              "other": ("Noto Sans CJK SC", "Noto Sans SC")},
}


def language_font(language: str, base: QFont) -> QFont:
    """Copy base and choose an installed locale family, preserving size/style and fallback otherwise.

    No font is downloaded or installed. Other languages restore the captured base font; changing
    Japanese/Korean never makes the previous locale's family the new default for another language.
    """
    font = QFont(base)
    candidates = _FAMILIES.get(language, {})
    available = set(QFontDatabase.families())
    for family in (*candidates.get(sys.platform, ()), *candidates.get("other", ())):
        if family in available:
            font.setFamily(family)
            break
    return font


_EMPHASIS = "_filetree_emphasis"  # widget property: the size factor of its bold application font
# The type scale, as factors of the application font (UI plan #310): the home title, the figures of a
# result, and bold body text for headings and captions. Every bold text takes one of these.
DISPLAY, TITLE, BODY = 1.8, 1.45, 1.0


def emphasise(widget: QWidget, scale: float = BODY) -> None:
    """Show ``widget`` in a bold copy of the application font, ``scale`` times its size, kept in step.

    A widget with a font of its own does not follow later application-font changes on every platform
    (macOS keeps its family), so ``apply_language_font`` re-applies this font to every marked widget.
    """
    widget.setProperty(_EMPHASIS, float(scale))
    widget.setFont(_emphasis_font(scale))


def _emphasis_font(scale: float) -> QFont:
    font = scaled_font(QApplication.font(), scale)
    font.setBold(True)
    return font


def apply_language_font(language: str) -> QFont:
    """Make the language's font, at the chosen text size, the application font.

    Both start from the base font captured on first use, so sizes never multiply up.

    Application-wide, so every widget gets it, including ones created later (legend labels, dialogs):
    once a style sheet is active Qt no longer passes a window's font on to children created after it.
    """
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise RuntimeError("a QApplication is required")
    base = getattr(app, "_filetree_base_font", None)
    if base is None:
        base = QFont(app.font())
        app._filetree_base_font = base
    font = scaled_font(language_font(language, base), text_scale())
    if font != app.font():
        app.setFont(font)
        for widget in QApplication.allWidgets():
            scale = widget.property(_EMPHASIS)
            if scale is not None:
                widget.setFont(_emphasis_font(float(scale)))
    return font
