"""Pillow-backed image signatures/thumbnails outside the standard-library-only core."""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime
import threading
from collections.abc import Callable

from PIL.ExifTags import Base, IFD
from PIL import Image, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import opened
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import (
    DEFAULT_DISTANCE, MAX_VARIANT_DISTANCE, Capture, MediaQuality, PhotoSearchCancelledError, PhotoSignature,
    SimilarPhotoResult, check_cancel, group_bursts, group_similar,
)
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.picture_probe import _NEW_SUBFILE_TYPE, RAW_SUFFIXES

_MAX_TAG_LENGTH = 128
MAX_SOURCE_BYTES = 128 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_PHOTOS = 100_000
MAX_THUMBNAILS = 1000
MAX_VARIANT_IMAGES = 5000
THUMBNAIL_SIZE = (80, 80)
HASH_SIZE = (9, 8)
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "TIFF", "BMP", "ICO", "DIB", "PPM", "PSD", "TGA", "AVIF")
_READ_ERRORS = (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError)
PhotoProgress = Callable[[int, int], None]


def _capture(exif: Image.Exif) -> Capture:
    """Require original camera time. Never substitute file or EXIF modification dates."""
    nested = exif.get_ifd(IFD.Exif)

    def field(key: Base) -> str:
        text = nested.get(key, exif.get(key, ""))
        if not isinstance(text, str) or len(text) > _MAX_TAG_LENGTH:
            raise ValueError("Invalid EXIF field")
        return " ".join(text.rstrip("\x00").split())

    model = field(Base.Model)
    camera = f"{field(Base.Make)} {model}".strip()
    original = field(Base.DateTimeOriginal)
    fraction = field(Base.SubsecTimeOriginal)
    offset = field(Base.OffsetTimeOriginal)
    if not model or not re.fullmatch(r"[0-9]{4}:[0-9]{2}:[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", original):
        raise ValueError("Missing camera model or original timestamp")
    if offset and not re.fullmatch(r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", offset):
        raise ValueError("Invalid EXIF offset")
    if fraction and not re.fullmatch(r"[0-9]+", fraction):
        raise ValueError("Invalid EXIF fractional seconds")
    taken = datetime.strptime(original, "%Y:%m:%d %H:%M:%S")
    serial = field(Base.BodySerialNumber)
    body = hashlib.blake2b(serial.encode(), digest_size=16).digest() if serial else b""
    return Capture(camera, taken.replace(microsecond=int(fraction[:6].ljust(6, "0"))), offset, body)


def _image(node: Node, cancel: threading.Event | None, *, bursts: bool = False) -> tuple[int, bytes, MediaQuality]:
    check_cancel(cancel)
    if node.size > MAX_SOURCE_BYTES:
        raise OSError("Image exceeds the 128 MiB source limit")
    try:
        return _decode(node, cancel, bursts=bursts)
    except PhotoSearchCancelledError:
        raise
    except Exception as error:  # noqa: BLE001 - decoders raise anything over damage (AVIF: RuntimeError, SyntaxError)
        raise OSError(f"The image could not be decoded: {error}") from error


def _decode(node: Node, cancel: threading.Event | None, *, bursts: bool = False) -> tuple[int, bytes, MediaQuality]:
    with opened(node) as stream, Image.open(stream, formats=_FORMATS) as original:
        if original.width * original.height > MAX_PIXELS:
            raise OSError("Image exceeds the 40 million pixel limit")
        exif = original.getexif()
        capture = _capture(exif) if bursts else None
        width, height, tags = original.width, original.height, len(exif)
        if extension_of(node.name) in RAW_SUFFIXES and original.format == "TIFF" and original.tag_v2.get(
                _NEW_SUBFILE_TYPE, 0) & 1:
            width = height = 0  # a camera raw's embedded preview: the photo's own size is unknown
        image_format = original.format or ""
        original.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        image = ImageOps.exif_transpose(original).convert("RGB")
        check_cancel(cancel)
        quality = MediaQuality(width, height, tags, detail_score(image), image_format=image_format, capture=capture)
        value = _difference(image)
        target = io.BytesIO()
        image.save(target, format="PNG")
        result = value, target.getvalue(), quality
    check_cancel(cancel)
    return result


def detail_score(image: Image.Image) -> int:
    """Mean edge strength in a fixed preview, excluding synthetic border pixels. Noise can raise it."""
    small = image.convert("L").resize((64, 64), Image.Resampling.LANCZOS)
    edges = small.filter(ImageFilter.FIND_EDGES).crop((1, 1, 63, 63))
    return round(ImageStat.Stat(edges).mean[0] * 10)


def _difference(image: Image.Image) -> int:
    pixels = image.convert("L").resize(HASH_SIZE, Image.Resampling.LANCZOS).tobytes()
    value = 0
    for row in range(8):
        for column in range(8):
            i = row * 9 + column
            value = (value << 1) | (pixels[i] > pixels[i + 1])
    return value


def _variants(thumbnail: bytes, original: int, cancel: threading.Event | None) -> tuple[int, ...]:
    """Use only our own bounded PNG, without opening the scanned item again."""
    values = {original: None}
    turns = (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_270)
    with Image.open(io.BytesIO(thumbnail)) as picture:
        gray = picture.convert("L")
        for fraction in (1, 0.9, 0.8, 0.75, 0.65):
            check_cancel(cancel)
            dx, dy = (round(side * (1 - fraction) / 2) for side in gray.size)
            crop = gray.crop((dx, dy, gray.width - dx, gray.height - dy))
            values[_difference(crop)] = None
            for turn in turns:
                values[_difference(crop.transpose(turn))] = None
    del values[original]
    return tuple(values)


def find_similar_photos(root: Node, *, min_size: int = 1024 * 1024, distance: int = DEFAULT_DISTANCE,
                       cancel: threading.Event | None = None, variants: bool = False,
                       bursts: bool = False, progress: PhotoProgress | None = None) -> SimilarPhotoResult:
    """Decode only recorded image types on a worker; retain at most 1,000 display thumbnails.

    Refuse changed/link/cloud sources, cap candidate count/source bytes/pixels, use first animation
    frame with EXIF orientation and report failures. Stop waits through the current decoder call.
    """
    group_similar([], distance, cancel=cancel)  # Validate before reading any source.
    if bursts and variants:
        raise ValueError("Choose one photo comparison mode")
    if variants and distance > MAX_VARIANT_DISTANCE:
        raise ValueError("Variant comparison supports a distance of up to six bits")
    if min_size < 1:
        raise ValueError("Minimum image size must be positive")
    signatures, identities, quality = [], set(), {}
    skipped, limited = 0, False
    for node in root.iter_files():
        check_cancel(cancel)
        give_way()
        if node.size < min_size or extension_of(node.name) not in CATEGORY_EXTENSIONS["images"]:
            continue
        if len(signatures) + skipped >= (MAX_VARIANT_IMAGES if variants else MAX_PHOTOS):
            limited = True
            break
        if node.snapshot is not None:
            identity = unpack_snapshot(node.snapshot).identity
            if identity[1] and identity in identities:
                continue
        else:
            identity = (0, 0)
        try:
            value, thumbnail, quality[node] = _image(node, cancel, bursts=bursts)
            alternatives = _variants(thumbnail, value, cancel) if variants else ()
        except _READ_ERRORS:
            skipped += 1
        else:
            identities.add(identity)
            signatures.append(PhotoSignature(node, value, alternatives))
        if progress is not None:
            progress(len(signatures), skipped)
    groups = (group_bursts(signatures, quality, distance, cancel) if bursts else
              group_similar(signatures, distance, cancel=cancel))
    thumbnails, failed = _thumbnails(groups, cancel)
    check_cancel(cancel)
    return SimilarPhotoResult(groups, len(signatures), skipped + failed, distance, thumbnails, limited, quality)


def _thumbnails(groups, cancel: threading.Event | None) -> tuple[dict[Node, bytes], int]:
    thumbnails: dict[Node, bytes] = {}
    attempts, skipped = 0, 0
    for group in groups:
        for node in group.files:
            if attempts == MAX_THUMBNAILS:
                break
            attempts += 1
            try:
                _value, thumbnails[node], _quality = _image(node, cancel)
            except _READ_ERRORS:
                skipped += 1
        if attempts == MAX_THUMBNAILS:
            break
    return thumbnails, skipped
