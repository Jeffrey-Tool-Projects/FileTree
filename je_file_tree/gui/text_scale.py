"""The chosen interface text size, as plain values every widget can lay itself out by.

The choice itself (menu, saving, applying it to open windows) is in ``text_size``; this module only
holds it, so layout code can ask without depending on the menu.
"""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QTableView

TEXT_SIZES = (90, 100, 110, 125, 150, 175, 200)  # per cent of the system's own text size
DEFAULT_TEXT_SIZE = 100
AUTO_TEXT_SIZE = 0
TEXT_CHOICES = (AUTO_TEXT_SIZE, *TEXT_SIZES)
_COMPACT_ROWS = "_filetree_compact_rows"  # widget property: rows as tall as one line of text
_ROW_PADDING = 6
_COMPACT_WIDTH, _COMPACT_HEIGHT = 960, 560
_REFERENCE_WIDTH, _REFERENCE_HEIGHT = 1200, 720

_state = {"percent": DEFAULT_TEXT_SIZE}


def adaptive_percent(width: int, height: int) -> int:
    """Choose a readable step using the available logical pixels. Qt already accounts for DPI."""
    if width < _COMPACT_WIDTH or height < _COMPACT_HEIGHT:
        return TEXT_SIZES[0]
    room = min(width / _REFERENCE_WIDTH, height / _REFERENCE_HEIGHT)
    return max(size for size in TEXT_SIZES if size <= max(1.0, room) * 100)


def read_text_choice(value: object) -> int:
    """The registry stores numbers as strings. Discard malformed or unsupported settings."""
    for choice in TEXT_CHOICES:
        if str(value) == str(choice):
            return choice
    return DEFAULT_TEXT_SIZE


def text_percent() -> int:
    """The text size in use, in per cent of the system's."""
    return _state["percent"]


def set_text_percent(percent: int) -> None:
    """Record the text size; anything that is not offered means the default."""
    _state["percent"] = percent if percent in TEXT_SIZES else DEFAULT_TEXT_SIZE


def text_scale() -> float:
    """The factor text is drawn at: 1.0 is the system's size."""
    return text_percent() / 100


def text_scaled(pixels: float) -> int:
    """``pixels`` chosen for text of the system's size (a column width, say) at the size in use."""
    return round(pixels * text_scale())


def scaled_font(font: QFont, factor: float) -> QFont:
    """A copy of ``font`` at ``factor`` times its size, whichever unit that size is given in."""
    scaled = QFont(font)
    if font.pointSizeF() > 0:
        scaled.setPointSizeF(font.pointSizeF() * factor)
    elif font.pixelSize() > 0:
        scaled.setPixelSize(max(1, round(font.pixelSize() * factor)))
    return scaled


def set_density(mode: str) -> None:
    """Change table padding without shrinking the text."""
    _state["padding"] = {"compact": 2, "standard": _ROW_PADDING, "roomy": 14}[mode]


def line_height(table: QTableView) -> int:
    """The height of a row of ``table`` holding one line of text."""
    return table.fontMetrics().height() + _state.get("padding", _ROW_PADDING)


def compact_rows(table: QTableView) -> None:
    """Give ``table`` rows as tall as one line of text, also after the text size changes."""
    table.setProperty(_COMPACT_ROWS, True)
    table.verticalHeader().setDefaultSectionSize(line_height(table))


def fit_rows(table: QTableView) -> None:
    """Follow a changed text size: compact rows exactly, any other rows only when text no longer fits."""
    rows, needed = table.verticalHeader(), line_height(table)
    if table.property(_COMPACT_ROWS) or rows.defaultSectionSize() < needed:
        rows.setDefaultSectionSize(needed)
