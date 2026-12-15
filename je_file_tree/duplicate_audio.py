"""Compare bounded audio samples by coarse spectral shape. No file operations or exact proofs."""

from __future__ import annotations

import cmath
from collections.abc import Callable
import math
import struct
import threading

from je_file_tree.core.analysis import CATEGORY_EXTENSIONS, extension_of
from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import (
    PhotoSearchCancelledError, PhotoSignature, SimilarPhotoResult, check_cancel, group_similar,
)
from je_file_tree.core.snapshot import unpack_snapshot
from je_file_tree.duplicate_video import audio_sample

_MAX_FILES = 10_000
_WINDOW = 256
_SEGMENTS = 8
_MIN_SAMPLES = _WINDOW * _SEGMENTS
_MIN_ACTIVE = 4
_TAPER = tuple(math.sin(math.pi * n / (_WINDOW - 1)) ** 2 for n in range(_WINDOW))
_TWIDDLES = tuple(cmath.exp(-2j * math.pi * k / _WINDOW) for k in range(_WINDOW // 2))
# Signs of the first eight cosine coefficients. Ignoring DC makes gain changes comparatively harmless.
_WEIGHTS = tuple(tuple(math.cos(math.pi * k * (i + 0.5) / (_WINDOW // 2)) for i in range(_WINDOW // 2))
                 for k in range(1, 9))


def _fft(values: list[complex]) -> list[complex]:
    if len(values) == 1:
        return values
    even = _fft(values[::2])
    odd = _fft(values[1::2])
    rotated = [b * _TWIDDLES[i * (_WINDOW // len(values))] for i, b in enumerate(odd)]
    return ([a + b for a, b in zip(even, rotated, strict=True)]
            + [a - b for a, b in zip(even, rotated, strict=True)])


def fingerprint(data: bytes, cancel: threading.Event) -> int | None:
    """Summarise eight evenly spaced intervals of 4 kHz PCM, rejecting short or silent samples."""
    samples = len(data) // 2
    if samples < _MIN_SAMPLES or len(data) % 2:
        return None
    pcm = struct.unpack(f"<{samples}h", data)
    width = samples // _SEGMENTS
    signature = active = 0
    for block in range(_SEGMENTS):
        check_cancel(cancel)
        energy = [0.0] * (_WINDOW // 2)
        for step in (1, 2, 3):
            start = block * width + (width - _WINDOW) * step // 4
            spectrum = _fft([pcm[start + i] * gain for i, gain in enumerate(_TAPER)])
            for i in range(1, len(energy)):
                energy[i] += abs(spectrum[i]) ** 2
        if sum(energy) < _WINDOW ** 2:
            signature <<= 8
            continue
        active += 1
        for weights in _WEIGHTS:
            coefficient = sum(value * weight for value, weight in zip(energy, weights, strict=True))
            signature = (signature << 1) | (coefficient > 0)
    return signature if active >= _MIN_ACTIVE else None


def similar_audio(root: Node, minimum: int, distance: int, cancel: threading.Event,
                  progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Read each captured audio identity at most once, limiting work even if a decoder is missing."""
    signatures, seen = [], set()
    skipped, limited = 0, False
    for node in root.iter_files():
        check_cancel(cancel)
        give_way()
        if node.error or node.size < minimum or extension_of(node.name) not in CATEGORY_EXTENSIONS["audio"]:
            continue
        if len(signatures) + skipped >= _MAX_FILES:
            limited = True
            break
        if node.snapshot:
            identity = unpack_snapshot(node.snapshot).identity
            if identity[1] and identity in seen:
                continue
            seen.add(identity)
        try:
            value = fingerprint(audio_sample(node, cancel), cancel)
        except ArchiveCancelledError as error:
            raise PhotoSearchCancelledError from error
        if value is None:
            skipped += 1
        else:
            signatures.append(PhotoSignature(node, value))
        progress(len(signatures), skipped)
    groups = group_similar(signatures, distance, cancel=cancel)
    return SimilarPhotoResult(groups, len(signatures), skipped, distance, limited=limited)
