"""Read picture dimensions from bounded prefixes of an already verified file."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import io
import math
import re
import struct
import threading
from typing import BinaryIO
from xml.parsers import expat
import zlib

from PIL import Image

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_distribution import (
    MalformedImageError,
    PictureHeaderLimitError,
    UnrecognizedImageError,
    VectorCanvas,
)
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
    # Only allow header readers. ICO's Pillow plugin loads pixels during open, so inspect its directory separately.
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            return image.size
    except Exception:  # noqa: BLE001 - plugins raise different exceptions on partial in-memory headers
        return None


class _RootFoundError(Exception):
    """Stop the XML parser before processing the contents of the drawing."""


_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_LENGTH = re.compile(rf"({_NUMBER})(px|%|em|ex|rem|ch|cm|mm|q|in|pt|pc|vw|vh|vmin|vmax)?", re.I | re.ASCII)
_MAX_LENGTH = 64
_VIEW_BOX_FIELDS = 4


def _length(value: str) -> tuple[str, int | None]:
    value = value.strip()
    match = _LENGTH.fullmatch(value) if len(value) <= _MAX_LENGTH else None
    if not match:
        return "", None
    try:
        number = Decimal(match[1])
    except InvalidOperation:
        return "", None
    if not math.isfinite(number) or number < 0:
        return "", None
    if (match[2] or "").lower() in ("", "px") and 0 < number <= _LARGEST_SIDE and number == int(number):
        return value, int(number)
    return value, None


def _view_box(value: str) -> tuple[float, float, float, float] | None:
    if len(value) > _VIEW_BOX_FIELDS * _MAX_LENGTH:
        return None
    parts = re.split(r"\s*,\s*|\s+", value.strip())
    if len(parts) != _VIEW_BOX_FIELDS or not all(re.fullmatch(_NUMBER, part) for part in parts):
        return None
    x, y, width, height = map(float, parts)
    if width > 0 and height > 0 and all(map(math.isfinite, (x, y, width, height))):
        return x, y, width, height
    return None


def _svg(data: bytes) -> VectorCanvas:
    attrs: dict[str, str] = {}

    def root(name: str, values: dict[str, str]) -> None:
        if name.rsplit(":", 1)[-1] != "svg":
            raise UnrecognizedImageError("Invalid SVG root")
        attrs.update(values)
        raise _RootFoundError

    def reject_entity(*_args: object) -> None:
        raise UnrecognizedImageError("SVG entity declarations are not supported")

    parser = expat.ParserCreate()
    parser.EntityDeclHandler = reject_entity
    parser.StartElementHandler = root
    try:
        parser.Parse(data, False)
    except _RootFoundError:
        width, w = _length(attrs.get("width", ""))
        height, h = _length(attrs.get("height", ""))
        return VectorCanvas(width, height, _view_box(attrs.get("viewBox", "")), (w, h) if w and h else None)
    except UnrecognizedImageError:
        raise
    except (LookupError, ValueError) as exc:
        raise UnrecognizedImageError("Unsupported SVG encoding") from exc
    except expat.ExpatError as exc:
        raise MalformedImageError("Invalid SVG header") from exc
    raise EOFError("Incomplete SVG root")


_PNG = b"\x89PNG\r\n\x1a\n"
_ICO = b"\0\0\1\0"
_IHDR_PAYLOAD = 13
_IHDR = struct.Struct(">I4sIIBBBBBI")
_ENTRY = struct.Struct("<BBBBHHII")
_DIB = struct.Struct("<IiiHH")


def _png(data: bytes) -> Dimensions:
    if len(data) < len(_PNG) + _IHDR.size:
        raise MalformedImageError("Truncated PNG header")
    length, tag, w, h, bits, color, compression, filtering, interlace, crc = _IHDR.unpack_from(data, len(_PNG))
    depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
    if (length != _IHDR_PAYLOAD or tag != b"IHDR" or crc != zlib.crc32(data[12:29]) or bits not in depths.get(color, ())
            or compression or filtering or interlace > 1 or not (w and h)):
        raise MalformedImageError("Invalid PNG header")
    return w, h


def _icon(data: bytes, size: int) -> Dimensions:
    """Inspect the largest ICO entry without loading pixels or trusting the directory alone."""
    count = int.from_bytes(data[4:6], "little")
    end = 6 + count * _ENTRY.size
    if not count or end > size:
        raise MalformedImageError("Invalid icon directory")
    if end > len(data):
        raise EOFError
    entries = []
    for w, h, _, reserved, planes, _, length, offset in _ENTRY.iter_unpack(data[6:end]):
        if reserved or planes > 1 or offset < end or length < _DIB.size or offset + length > size:
            raise MalformedImageError("Invalid icon entry")
        entries.append((w or 256, h or 256, offset, length))
    w, h, offset, length = max(entries, key=lambda entry: entry[0] * entry[1])
    header = data[offset:offset + min(length, len(_PNG) + _IHDR.size)]
    if len(header) < min(length, len(_PNG) + _IHDR.size):
        raise EOFError
    if header.startswith(_PNG):
        if _png(header) == (w, h):
            return w, h
    else:
        dib, width, height, planes, bits = _DIB.unpack_from(header)
        if (dib in (40, 52, 56, 108, 124) and dib < length and planes == 1
                and bits in (1, 4, 8, 16, 24, 32) and (width, height) == (w, h * 2)):
            return w, h
    raise MalformedImageError("Invalid icon image")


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


def _probe(data: bytes, size: int, suffix: str,
           picture: Callable[[bytes], Dimensions]) -> Dimensions | VectorCanvas | None:
    if suffix == ".svg":
        return _svg(data)
    result = picture(data)
    if _valid(*result):
        return result
    if suffix in (".heic", ".heif", ".avif"):
        result = _heif(data)
        if result is not None:
            return result
    if data.startswith(_ICO):
        return _icon(data, size)
    result = _pillow(data)
    if data.startswith(_PNG) and (result is None or not _valid(*result)):
        return _png(data)
    return result


def probe_picture(stream: BinaryIO, size: int, suffix: str, cancel: threading.Event,
                  picture: Callable[[bytes], Dimensions]) -> Dimensions | VectorCanvas | None:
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
            result = _probe(data, size, suffix, picture)
        except EOFError:
            if len(data) >= size:
                raise MalformedImageError("Incomplete image header") from None
            continue
        if cancel.is_set():
            raise ArchiveCancelledError
        if isinstance(result, VectorCanvas) or (result is not None and _valid(*result)):
            return result
        if suffix not in _SUPPORTED:
            return None
        if len(data) >= size:
            raise UnrecognizedImageError("Unrecognized picture header")
    raise PictureHeaderLimitError("Picture header exceeds the read budget")


def animation_hint(stream: BinaryIO, suffix: str) -> bool:
    """Detect explicit animation markers in bounded headers without decoding frames."""
    if suffix not in (".png", ".apng", ".gif", ".webp"):
        return False
    try:
        stream.seek(0)
        data = stream.read(_PREFIXES[0])
        if suffix == ".webp":
            return data[8:16] == b"WEBPVP8X" and bool(data[20] & 2)
        if suffix == ".gif":
            with Image.open(io.BytesIO(data), formats=("GIF",)) as image:
                return image.is_animated
        # Only inspect PNG chunk headers before the first image. Compressed data can contain arbitrary bytes.
        offset = 8
        while offset + 12 <= len(data):
            length, kind = struct.unpack_from(">I4s", data, offset)
            if kind == b"IDAT":
                break
            if kind == b"acTL":
                return length == struct.calcsize(">II") and int.from_bytes(data[offset + 8:offset + 12], "big") > 1
            offset += length + 12
    except Exception:  # noqa: BLE001 - optional header hint must not discard a valid measured size
        return False
    return False
