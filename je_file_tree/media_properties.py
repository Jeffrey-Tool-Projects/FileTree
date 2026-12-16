"""Technical details on demand. Only bounded data from a guarded file descriptor reaches decoders."""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime
from fractions import Fraction
from io import BytesIO
import threading

from PIL import Image, ImageCms

from je_file_tree.core.archives import opened
from je_file_tree.core.media_distribution import MediaFile
from je_file_tree.core.media_info import VIDEO
from je_file_tree.core.node import Node
from je_file_tree.video_probe import inspect_streams

_IMAGE_PREFIX = 8 << 20


def _text(value) -> str:
    return " ".join(str(value or "").split())[:128]


def _main_video(stream: dict) -> bool:
    """Mirror the survey's V:0 selection while keeping audio streams for comparison."""
    flags = stream.get("disposition") or {}
    return stream.get("codec_type") == "video" and isinstance(flags, dict) and not any(
        flags.get(key) in (1, "1") for key in ("attached_pic", "timed_thumbnails", "still_image"))


def _video(data: dict) -> dict[str, str]:
    streams = [s for s in data.get("streams", []) if isinstance(s, dict)]
    video = next((s for s in streams if _main_video(s)), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    container = data.get("format") or {}
    if not isinstance(container, dict):
        container = {}
    transfer = video.get("color_transfer")
    result = {
        "video": _text(video.get("codec_name")),
        "audio": _text(audio.get("codec_name")),
        "colour": " ".join(_text(video.get(k)) for k in ("color_space", "color_primaries", "color_transfer")).strip(),
        "hdr": {"smpte2084": "PQ", "arib-std-b67": "HLG"}.get(transfer, ""),
    }
    for label, key, suffix in (("fps", "avg_frame_rate", ""), ("bitrate", "bit_rate", " bit/s"),
                               ("duration", "duration", " s")):
        try:
            number = Fraction(_text(video.get(key) or container.get(key)))
            if number > 0:
                result[label] = f"{float(number):.6g}{suffix}"
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
    return result


def photo_tags(node: Node) -> dict[str, str]:
    """Read a bounded prefix for opt-in grouping. Do not decode pixels or substitute edit time."""
    with opened(node) as stream:
        data = stream.read(1 << 20)
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG", "TIFF", "WEBP", "AVIF")) as image:
            exif = image.getexif()
            model = " ".join(_text(exif.get(key)) for key in (271, 272)).strip()
            original = _text(exif.get(36867) or exif.get_ifd(34665).get(36867))
    except (OSError, ValueError, TypeError, SyntaxError, IndexError, KeyError, OverflowError,
            Image.DecompressionBombError):
        return {}
    result = {"camera": model}
    if original:
        with suppress(ValueError):
            result["taken"] = datetime.strptime(original[:10], "%Y:%m:%d").date().isoformat()
    return result


def _picture(data: bytes) -> dict[str, str]:
    with Image.open(BytesIO(data), formats=("PNG", "GIF", "JPEG", "TIFF", "WEBP", "AVIF", "BMP")) as image:
        exif = image.getexif()
        taken = exif.get(36867) or exif.get_ifd(34665).get(36867) or exif.get(306)
        model = " ".join(_text(exif.get(key)) for key in (271, 272)).strip()
        result = {"camera": model, "taken": _text(taken),
                  "colour": image.mode + (" · ICC" if image.info.get("icc_profile") else ""),
                  "alpha": "+" if "A" in image.getbands() or "transparency" in image.info else "−"}
        if image.info.get("icc_profile"):
            result["colour"] += " · " + _text(ImageCms.getProfileName(BytesIO(image.info["icc_profile"])))
        if getattr(image, "is_animated", False):
            result["frames"] = str(image.n_frames)
        if image.info.get("cicp"):
            profile = image.info["cicp"]
            if isinstance(profile, bytes) and len(profile) > 1:
                result["hdr"] = {16: "PQ", 18: "HLG"}.get(profile[1], "")
        return result


def properties(entry: MediaFile, cancel: threading.Event) -> dict[str, str]:
    """A changed or unsupported source must never receive the prior item's properties."""
    with opened(entry.node) as stream:
        if entry.kind == VIDEO:
            values = _video(inspect_streams(stream, entry.node.size, cancel))
        else:
            values = _picture(stream.read(_IMAGE_PREFIX))
    if entry.resolution:
        ratio = Fraction(*entry.resolution)
        values["ratio"] = f"{ratio.numerator}∶{ratio.denominator}"
    return {key: value for key, value in values.items() if value}
