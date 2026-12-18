"""Time offscreen media dialogs on real mixed formats. Requires PyAV for fixtures and local FFprobe."""

from __future__ import annotations

from argparse import ArgumentParser
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import time

import av
from PIL import Image
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QWidget

from je_file_tree.core.media_cache import MediaCache
from je_file_tree.core.media_distribution import Issue, MediaDistribution
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui import media_distribution as gui

_TIMEOUT = 60
_FILES = {".jpg": 120, ".png": 120, ".mp4": 12, ".ts": 4}
_DIMENSIONS = (256, 256)


def _video(path: Path, codec: str, container: str) -> None:
    with av.open(str(path), "w", format=container) as output:
        track = output.add_stream(codec, rate=25)
        track.width, track.height = _DIMENSIONS
        track.pix_fmt = "yuv420p"
        for i in range(25):
            frame = av.VideoFrame.from_image(Image.new("RGB", _DIMENSIONS, (i * 8, 0, 60)))
            output.mux(track.encode(frame))
        output.mux(track.encode())


def _fixtures(folder: Path) -> Node:
    for suffix, count in _FILES.items():
        path = folder / ("0" + suffix)
        if suffix in (".jpg", ".png"):
            Image.new("RGB", _DIMENSIONS, (46, 70, 144)).save(path)
        elif suffix == ".mp4":
            _video(path, "mpeg4", "mp4")
        else:
            _video(path, "mpeg2video", "mpegts")
        data = path.read_bytes()
        for i in range(1, count):
            (folder / f"{i}{suffix}").write_bytes(data)
    return scan(folder).root


def _read(parent: QWidget, root: Node, quick: bool, *, warm: bool) -> tuple[float, MediaDistribution]:
    dialog = gui.MediaDialog(root, "MB", partial=False, parent=parent)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        dialog.mode.setCurrentIndex(dialog.mode.findData(quick))
        dialog.readers.setCurrentIndex(dialog.readers.findData(4))
        dialog.show()
        QApplication.processEvents()
        start = time.perf_counter()
        dialog.read.click()
        while dialog.worker is not None:
            if time.perf_counter() - start > _TIMEOUT:
                raise TimeoutError("Media dialog did not finish")
            QApplication.processEvents()
            time.sleep(.001)
        QApplication.processEvents()
        dialog.repaint()
        elapsed = (time.perf_counter() - start) * 1000
        result = dialog.distribution
        deferred = _FILES[".ts"] if quick else 0
        read = sum(_FILES.values()) - deferred
        if (result is None or result.read != read or result.cached != (read if warm else 0)
                or {r.suffix: len(r.files) for r in result.formats} != _FILES):
            raise RuntimeError("Unexpected file counts. Check FFprobe availability and media formats.")
        for file in result.entries:
            if quick and file.node.name.endswith(".ts"):
                if file.issue != Issue.DEFERRED:
                    raise RuntimeError("Transport stream was not deferred")
            elif file.resolution != _DIMENSIONS:
                raise RuntimeError("Unexpected dimensions")
        return elapsed, result
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def measure(root: Node, rounds: int, modes: tuple[bool, ...] = (False, True)) -> None:
    parent = QWidget()
    samples = {quick: [] for quick in modes}
    formats: dict[bool, dict[str, list]] = {quick: {} for quick in modes}
    for number in range(rounds):
        for quick in (modes[::-1] if number % 2 else modes):
            gui._CACHE = MediaCache()
            first, cold = _read(parent, root, quick, warm=False)
            repeat, warm = _read(parent, root, quick, warm=True)
            if cold != warm:
                raise RuntimeError("Reopening changed media entries or totals")
            samples[quick].append((first, repeat))
            for report in cold.formats:
                formats[quick].setdefault(report.suffix, []).append(report)
    for quick, times in samples.items():
        cold_ms, warm_ms = zip(*times, strict=True)
        rank = ceil(.95 * rounds) - 1
        print(json.dumps(dict(quick=quick, files=_FILES, workers=4, cold_ms=median(cold_ms),
                              warm_ms=median(warm_ms), reduction=1 - median(warm_ms) / median(cold_ms),
                              cold_p95=sorted(cold_ms)[rank], warm_p95=sorted(warm_ms)[rank], samples_ms=times,
                              formats=_by_format(formats[quick]))))


def _by_format(reports: dict[str, list]) -> dict[str, dict]:
    """Per suffix over the first reads: files, attempts, successes and summed verification time.

    The time adds each file's last check and overlaps across the four readers (``FormatReport``).
    """
    table = {}
    for suffix, rounds in sorted(reports.items()):
        last = rounds[-1]
        table[suffix] = {"files": len(last.files), "attempts": last.attempts, "success": last.success,
                         "success_rate": round(last.success / last.attempts, 4) if last.attempts else None,
                         "summed_ms_median": round(median(r.elapsed_ns for r in rounds) / 1e6, 2)}
    return table


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--quick-only", action="store_true", help="skip the full mode, which needs FFprobe")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("At least one round is required")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    with TemporaryDirectory(prefix="FileTree-mixed-") as directory:
        measure(_fixtures(Path(directory)), args.rounds, (True,) if args.quick_only else (False, True))
