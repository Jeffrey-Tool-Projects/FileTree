"""Contrast-based chart label ink, independent of the window's background theme."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

MIN_TEXT_CONTRAST = 4.5
_SRGB_LINEAR_BOUNDARY = 0.04045


def luminance(colour: QColor) -> float:
    """Relative sRGB luminance for an opaque colour."""
    channels = (colour.redF(), colour.greenF(), colour.blueF())
    linear = tuple(channel / 12.92 if channel <= _SRGB_LINEAR_BOUNDARY else ((channel + .055) / 1.055) ** 2.4
                   for channel in channels)
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def contrast(first: QColor, second: QColor) -> float:
    """Ratio between two opaque sRGB colours, from 1 to 21."""
    bright, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (bright + .05) / (dark + .05)


def blend(top: QColor, bottom: QColor, amount: float) -> QColor:
    """``top`` laid over ``bottom`` at ``amount`` opacity (0 gives ``bottom``, 1 gives ``top``)."""
    return QColor.fromRgbF(*(amount * a + (1 - amount) * b for a, b in
                             zip(top.getRgbF()[:3], bottom.getRgbF()[:3], strict=True)))


def readable_ink(background: QColor) -> QColor:
    """Choose the stronger of black/white text; flat opaque fills reach at least 4.5:1."""
    black, white = QColor('#000000'), QColor('#ffffff')
    return black if contrast(black, background) >= contrast(white, background) else white


def tonal_ramp(colour: QColor, surface: QColor, count: int, faintest: float = 2.0) -> list[QColor]:
    """``count`` tints of one hue over ``surface``, from ``colour`` down to a contrast of ``faintest``.

    The steps are even in contrast, not in opacity, so neighbours stay apart on light and dark surfaces and
    with any accent the user chose. For parts in order (largest first), never for unrelated categories.
    """
    strongest = contrast(colour, surface)
    ramp = []
    for step in range(count):
        wanted = strongest * (faintest / strongest) ** (step / max(count - 1, 1))
        low, high = 0.0, 1.0
        for _halving in range(12):  # contrast grows with the amount of ``colour`` laid over the surface
            middle = (low + high) / 2
            low, high = (middle, high) if contrast(blend(colour, surface, middle), surface) < wanted else (low, middle)
        ramp.append(blend(colour, surface, high))
    return ramp


def high_contrast() -> bool:
    """Whether the platform asks for high contrast (Qt 6.10+; older Qt cannot tell and answers no).

    Under it, colours FileTree chose itself (tile washes and tints) give way to the user's system colours.
    """
    accessibility = getattr(QGuiApplication.styleHints(), "accessibility", None)
    return accessibility is not None and accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast
