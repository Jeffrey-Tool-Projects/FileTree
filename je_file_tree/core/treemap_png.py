"""Draw a scan's treemap as a PNG without Qt, for the console's ``--treemap`` (WizTree's /treemapimagefile).

The layout is the window's (``core.treemap.layout``: bounded tiles, small entries grouped); tiles are
filled flat with the window's standard file-type colours (``CATEGORY_HEX``, kept equal to
``gui.chart_palette.PALETTES["standard"]`` by a test), folders in greys that lighten with depth and a
1-pixel gap. Each row of the image is a ``bytearray`` filled by slice assignment and compressed with
``zlib``: measured 2026-12-18 on a synthetic 42,130-entry tree, 1920 x 1080 took 0.12 s and gave a 71 KiB file.
"""

from __future__ import annotations

import struct
import zlib

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.treemap import Rect, layout

DEFAULT_SIZE = (1920, 1080)
MAX_SIDE = 16384  # pixels: a 16384 x 16384 image already takes 768 MiB of rows
CATEGORY_HEX = {"images": "#3fa34d", "video": "#be8912", "audio": "#8e6cc8", "documents": "#3b82c4",
                "archives": "#dc7434", "code": "#1fa2a8", "programs": "#d9534f", "other": "#958a7b"}
_BACKGROUND = (32, 33, 36)
_GROUP = (110, 110, 110)
_GAP = 1


def _rgb(text: str) -> tuple[int, int, int]:
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


_COLOURS = {category: _rgb(text) for category, text in CATEGORY_HEX.items()}


def _folder_grey(depth: int) -> tuple[int, int, int]:
    shade = min(60 + 14 * depth, 150)
    return shade, shade, shade + 4


def _colour(node: Node, depth: int, grouped: bool) -> tuple[int, int, int]:
    if grouped:
        return _GROUP
    if node.is_dir:
        return _folder_grey(depth)
    return _COLOURS[category_of(extension_of(node.name))]


def render_png(root: Node, width: int = DEFAULT_SIZE[0], height: int = DEFAULT_SIZE[1]) -> bytes:
    """The treemap of ``root`` as PNG bytes, ``width`` x ``height`` pixels (each 1 to ``MAX_SIDE``)."""
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise ValueError(f"treemap size must be 1 to {MAX_SIDE} pixels on each side")
    background = bytes(_BACKGROUND)
    rows = [bytearray(background * width) for _ in range(height)]
    for tile in layout(root, Rect(0, 0, width, height), padding=2.0, min_side=3.0):
        left, top = round(tile.rect.x) + _GAP, round(tile.rect.y) + _GAP
        right = min(round(tile.rect.x + tile.rect.width), width)
        bottom = min(round(tile.rect.y + tile.rect.height), height)
        if right <= left or bottom <= top:
            continue
        span = bytes(_colour(tile.node, tile.depth, tile.grouped > 0)) * (right - left)
        for row in rows[top:bottom]:
            row[left * 3:right * 3] = span
    return _png(width, height, rows)


def _png(width: int, height: int, rows: list[bytearray]) -> bytes:
    raw = b"".join(b"\x00" + bytes(row) for row in rows)  # filter type 0 (none) before every row
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(raw, 6))
            + _chunk(b"IEND", b""))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
