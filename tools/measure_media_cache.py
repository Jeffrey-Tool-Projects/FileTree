"""Measure verified PNG cache reuse in fresh workers with private temporary data."""

from __future__ import annotations

from argparse import ArgumentParser
from functools import partial
import json
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import threading
import time

from PySide6.QtGui import QImage

from je_file_tree.core.media_cache import IndexedMediaCache, MediaCache
from je_file_tree.core.media_distribution import MediaDistribution, MediaReaders, media_distribution
from je_file_tree.core.node import Node
from je_file_tree.core.scan_index import IndexConfig, open_index
from je_file_tree.core.scanner import scan
from je_file_tree.gui.media_distribution import picture_dimensions
from je_file_tree.picture_probe import animation_hint, probe_picture

_COUNT = 256
_WIDTH = 256


def _pass(root: Node, config: IndexConfig, workers: int, animation: bool,
          expected: int) -> tuple[float, MediaDistribution]:
    with open_index(config) as index:
        if index is None:
            raise RuntimeError("Index unavailable")
        readers = MediaReaders(partial(probe_picture, picture=picture_dimensions), None,
                               IndexedMediaCache(index, MediaCache()), workers=workers,
                               animation=animation_hint if animation else None)
        stop = threading.Event()
        started = time.perf_counter()
        result = media_distribution(root, readers, stop)
        elapsed_ms = (time.perf_counter() - started) * 1000
        if (result is None or result.cached != expected or result.read != _COUNT
                or any(file.resolution != (_WIDTH, _WIDTH) for file in result.entries)):
            raise RuntimeError("Unexpected cache hit count or image metadata")
        report, = result.formats
        if (report.suffix, report.success, report.attempts, report.cached) != (".png", _COUNT, _COUNT, expected):
            raise RuntimeError("Unexpected per-format diagnostics")
        return elapsed_ms, result


def measure(directory: Path, rounds: int, animation: bool) -> None:
    photos = directory / "photos"
    photos.mkdir()
    picture = QImage(_WIDTH, _WIDTH, QImage.Format_RGB32)
    picture.fill(0xff121212)
    for number in range(_COUNT):
        if not picture.save(str(photos / f"{number}.png")):
            raise RuntimeError("PNG encoding unavailable")
    root = scan(photos).root
    samples = {1: [], 4: []}
    for number in range(rounds):
        for workers, times in samples.items():
            config = IndexConfig(directory / f"trial-{number}-{workers}.sqlite")
            first, cold = _pass(root, config, workers, animation, 0)
            repeat, warm = _pass(root, config, workers, animation, _COUNT)
            if cold != warm:
                raise RuntimeError("Warm cache changed media entries, classifications or totals")
            times.append((first, repeat))
    for workers, times in samples.items():
        first, repeat = (median(series) for series in zip(*times, strict=True))
        rank = ceil(0.95 * len(times)) - 1
        cold_p95, warm_p95 = (sorted(series)[rank] for series in zip(*times, strict=True))
        print(json.dumps(dict(workers=workers, files=_COUNT, animation=animation, first_ms=first,
                              first_p95_ms=cold_p95, repeat_p95_ms=warm_p95,
                              repeat_ms=repeat, reduction=1 - repeat / first, samples_ms=times)))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--animation", action="store_true", help="Include the GUI animation check on fresh reads")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("At least one round is required")
    with TemporaryDirectory(prefix="FileTree-probes-") as folder:
        measure(Path(folder), args.rounds, args.animation)
