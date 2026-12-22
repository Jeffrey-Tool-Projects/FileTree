"""Pictures of the introduction as small PNG files. Needs ``numpy``, so only the filming imports it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

_PICTURE_W = 1920
_CLEAR, _CORNER = 255, 128  # palette number of the clear corners; the grey and the opacity where they begin


def save_picture(image: QImage, target: Path) -> None:
    """Write a picture with 255 colours and clear corners: about a third of the size of a true-colour file."""
    small = image.scaledToWidth(_PICTURE_W, Qt.TransformationMode.SmoothTransformation)
    small = small.convertToFormat(QImage.Format.Format_RGBA8888)
    pixels = np.frombuffer(small.constBits(), np.uint8).reshape(small.height(), small.bytesPerLine() // 4, 4)
    pixels = pixels[:, :small.width()].astype(np.uint16)
    alpha = pixels[..., 3:]
    colours = ((pixels[..., :3] * alpha + _CORNER * (255 - alpha)) // 255).astype(np.uint8)
    numbers, palette = few_colours(colours.reshape(-1, 3), _CLEAR)
    numbers[alpha.reshape(-1) < _CORNER] = _CLEAR
    picture = Image.fromarray(numbers.reshape(colours.shape[:2]), "P")
    # All 256 entries, or Pillow leaves the clear one out of the transparency table.
    picture.putpalette(palette.tobytes().ljust(256 * 3, bytes([_CORNER])))
    picture.save(target, optimize=True, transparency=_CLEAR)


def few_colours(pixels: np.ndarray, limit: int, common: int = 96) -> tuple[np.ndarray, np.ndarray]:
    """The number of each pixel's colour in a palette of at most ``limit``, and that palette.

    The ``common`` most frequent colours are kept exactly; the others are the ones farthest from anything
    chosen so far. Pillow's median cut follows area alone and turned small marks, such as the green dot of
    "Cleanable" and the icon in the title bar, grey (measured 2026-12-22: same size, no colour off by more
    than 36 of 255).
    """
    codes = (pixels[:, 0].astype(np.uint32) << 16) | (pixels[:, 1].astype(np.uint32) << 8) | pixels[:, 2]
    found, place, count = np.unique(codes, return_inverse=True, return_counts=True)
    colours = np.stack([found >> 16, found >> 8 & 255, found & 255], axis=1).astype(np.float32)
    weight = np.sqrt(np.minimum(count, 400))
    distance, nearest = np.full(len(found), np.inf, np.float32), np.zeros(len(found), np.uint8)
    chosen: list[int] = []
    frequent = np.argsort(-count)[:min(common, limit)]
    while len(chosen) < min(limit, len(found)):
        pick = int(frequent[len(chosen)]) if len(chosen) < len(frequent) else int(np.argmax(distance * weight))
        apart = ((colours - colours[pick]) ** 2).sum(axis=1)
        closer = apart < distance
        distance[closer], nearest[closer] = apart[closer], len(chosen)
        chosen.append(pick)
    return nearest[place], colours[chosen].astype(np.uint8)
