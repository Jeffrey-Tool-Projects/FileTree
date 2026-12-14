"""Read picture dimensions from bounded prefixes of an already verified file."""

from __future__ import annotations

from collections.abc import Callable
import io
import re
import struct
import threading
from typing import BinaryIO
from xml.parsers import expat

from PIL import Image

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_distribution import PictureHeaderLimitError
from je_file_tree.core.media_info import _boxes
from je_file_tree.core.preview import IMAGE_SUFFIXES

_PREFIXES = (64 << 10, 256 << 10, 1 << 20, 4 << 20)
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "TIFF", "BMP", "PSD", "AVIF")
_SUPPORTED = IMAGE_SUFFIXES | {".tif", ".tiff", ".psd", ".avif", ".svg", ".heic", ".heif"}
_LARGEST_SIDE = 1 << 20
_MAX_HEIF_ITEMS = 20_000
Dimensions = tuple[int, int]


def _valid(width: int, height: int) -> bool:
    return 0 < width <= _LARGEST_SIDE and 0 < height <= _LARGEST_SIDE


def _pillow(data: bytes) -> Dimensions | None:
    # Only allow header readers. ICO's Pillow plugin loads pixels during open, so leave it to Qt.
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            return image.size
    except Exception:  # noqa: BLE001 - plugins raise different exceptions on partial in-memory headers
        return None


class _RootFoundError(Exception):
    """Stop the XML parser before processing the contents of the drawing."""


def _svg(data: bytes) -> Dimensions | None:
    attrs: dict[str, str] = {}

    def root(name: str, values: dict[str, str]) -> None:
        if name.rsplit(":", 1)[-1] != "svg":
            raise ValueError("Invalid SVG root")
        attrs.update(values)
        raise _RootFoundError

    def reject_entity(*_args: object) -> None:
        raise ValueError("SVG entity declarations are not supported")

    parser = expat.ParserCreate()
    parser.EntityDeclHandler = reject_entity
    parser.StartElementHandler = root
    try:
        parser.Parse(data, False)
    except _RootFoundError:
        # A viewBox alone defines coordinates, not a pixel resolution.
        width = attrs.get("width", "").strip().removesuffix("px")
        height = attrs.get("height", "").strip().removesuffix("px")
        if all(re.fullmatch(r"[0-9]+(?:\.0+)?", value) for value in (width, height)):
            return int(width.split(".")[0]), int(height.split(".")[0])
        return None
    except expat.ExpatError as exc:
        raise ValueError("Invalid SVG header") from exc
    raise EOFError("Incomplete SVG root")


def _associations(data: bytes, primary: int) -> list[int]:
    """Return the one-based item properties of the primary HEIF image, ignoring thumbnail properties."""
    item_bytes = 4 if data[0] else 2
    property_bytes = 2 if data[3] & 1 else 1
    mask = (1 << (8 * property_bytes - 1)) - 1
    offset = 8
    for _ in range(min(_MAX_HEIF_ITEMS, struct.unpack_from(">I", data, 4)[0])):
        item = int.from_bytes(data[offset:offset + item_bytes], "big")
        offset += item_bytes
        count = data[offset]
        offset += 1
        end = offset + count * property_bytes
        if item == primary and end <= len(data):
            return [int.from_bytes(data[i:i + property_bytes], "big") & mask
                    for i in range(offset, end, property_bytes)]
        offset = end
    return []


def _heif(data: bytes) -> Dimensions | None:
    """Read encoded dimensions without requiring a HEVC decoder."""
    if data[4:8] != b"ftyp":
        return None
    try:
        meta = next(body for tag, body in _boxes(data) if tag == b"meta")
        items = dict(_boxes(meta[4:]))
        pitm = items[b"pitm"]
        primary = struct.unpack_from(">I" if pitm[0] else ">H", pitm, 4)[0]
        properties = dict(_boxes(items[b"iprp"]))
        indexes = set(_associations(properties[b"ipma"], primary))
        for index, (tag, body) in enumerate(_boxes(properties[b"ipco"]), start=1):
            if index in indexes and tag == b"ispe":
                return struct.unpack_from(">II", body, 4)
    except (IndexError, KeyError, StopIteration, ValueError, struct.error):
        return None
    return None


def _probe(data: bytes, suffix: str, picture: Callable[[bytes], Dimensions]) -> Dimensions | None:
    if suffix == ".svg":
        return _svg(data)
    result = picture(data)
    if _valid(*result):
        return result
    if suffix in (".heic", ".heif", ".avif"):
        result = _heif(data)
        if result is not None:
            return result
    return _pillow(data)


def probe_picture(stream: BinaryIO, size: int, suffix: str, cancel: threading.Event,
                  picture: Callable[[bytes], Dimensions]) -> Dimensions | None:
    """Probe a guarded stream without reopening it or asking an image reader to decode pixels."""
    if size < 0:
        raise ValueError("Invalid image size")
    data = b""
    for target in _PREFIXES:
        if cancel.is_set():
            raise ArchiveCancelledError
        data += stream.read(min(size, target) - len(data))
        if cancel.is_set():
            raise ArchiveCancelledError
        try:
            result = _probe(data, suffix, picture)
        except EOFError:
            if len(data) >= size:
                raise ValueError("Incomplete SVG root") from None
            continue
        if suffix == ".svg" and result is None:
            return None
        if cancel.is_set():
            raise ArchiveCancelledError
        if result is not None and _valid(*result):
            return result
        if suffix not in _SUPPORTED:
            return None
        if len(data) >= size:
            raise ValueError("Unrecognized picture header")
    raise PictureHeaderLimitError("Picture header exceeds the read budget")
