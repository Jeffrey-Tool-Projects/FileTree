"""Stress checks that need no real data: a synthetic tree of millions of nodes, and repeated window cycles.

``synthetic`` builds an in-memory tree (folders of ``--per-folder`` files, nothing on disk) and times the
whole-tree passes the window runs after a scan: summary, coverage, clean-up suggestions and the
modification heat map, with the process peak memory. ``cycles`` opens a hidden window (offscreen
platform, throw-away settings, a temporary folder it creates) and repeats opening and closing the task
center and media window, and starting then cancelling the clean-up analysis, checking that threads,
handles and memory return to their baseline. Each run prints one JSON line per measurement.

    py -3 -m tools.measure_stress synthetic --nodes 5000000
    py -3 -m tools.measure_stress cycles --count 1000
    py -3 -m tools.measure_stress documents --documents 50000 --family 1000
    py -3 -m tools.measure_stress media --pictures 100000 --videos 10000
    py -3 -m tools.measure_stress operations --nodes 500000

``operations`` shows a synthetic tree in a hidden window and times everyday actions from the request to
the end of the event processing it caused: every workspace page, opening a folder of the tree, sorting the
tree and the largest-files list, and filtering that list.

``media`` writes small JPEG and MP4 copies (PyAV and Pillow make the first of each) into a fresh temporary
folder, scans it and reads every file in quick mode twice with one shared media cache, then deletes the
folder. One media analysis reads at most ``MAX_FILES`` (100,000) files and reports ``limited`` beyond that.
FFprobe is not used, so video length and codecs stay unread exactly as in the window's quick mode.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from je_file_tree.core.analysis import summarise  # noqa: E402
from je_file_tree.core.cleanup import find_cleanup  # noqa: E402
from je_file_tree.core.coverage import coverage_of  # noqa: E402
from je_file_tree.core.heatmaps import modified_heatmap  # noqa: E402
from je_file_tree.core.node import Node  # noqa: E402

_NAMES = ("report.pdf", "photo.jpg", "clip.mp4", "notes.txt", "data.csv", "song.mp3", "setup.exe", "archive.zip")


def _peak() -> int:
    info = psutil.Process().memory_info()
    return getattr(info, "peak_wset", 0) or info.rss


def synthetic_tree(nodes: int, per_folder: int) -> Node:
    """A root with ``nodes`` file entries spread over folders; sizes and times vary deterministically."""
    root = Node("C:\\synthetic", True, children=[])
    now = time.time()
    folders = max(1, nodes // per_folder)
    made = 0
    for number in range(folders):
        folder = Node(f"folder{number:06d}", True, parent=root, modified=now, children=[])
        root.children.append(folder)
        count = min(per_folder, nodes - made)
        for index in range(count):
            size = (index * 7919 + number) % 5_000_000
            folder.children.append(Node(f"{index:05d}-{_NAMES[index % len(_NAMES)]}", False, size=size,
                                        file_count=1, modified=now - (index % 400) * 86400, allocated=size,
                                        parent=folder))
        folder.size = sum(child.size for child in folder.children)
        folder.allocated = folder.size
        folder.file_count = count
        made += count
    root.size = sum(child.size for child in root.children)
    root.allocated = root.size
    root.file_count = made
    root.dir_count = folders
    return root


def run_synthetic(nodes: int, per_folder: int) -> None:
    """Time each whole-tree pass on a synthetic tree."""
    start = time.perf_counter()
    root = synthetic_tree(nodes, per_folder)
    print(json.dumps({"step": "build", "nodes": nodes, "seconds": round(time.perf_counter() - start, 2),
                      "peak_mib": round(_peak() / 2**20)}), flush=True)
    cancel = threading.Event()
    for name, step in (("summary", lambda: summarise(root, 1000, cancel=cancel)),
                       ("coverage", lambda: coverage_of(root, cancel=cancel)),
                       ("cleanup", lambda: find_cleanup(root, cancel=cancel)),
                       ("heatmap", lambda: modified_heatmap(root, time.time(), cancel=cancel))):
        start = time.perf_counter()
        result = step()
        print(json.dumps({"step": name, "seconds": round(time.perf_counter() - start, 2),
                          "peak_mib": round(_peak() / 2**20), "ok": result is not None}), flush=True)


def run_documents(documents: int, family: int, words: int) -> None:
    """Group generated in-memory documents: ``family``-sized families of edited copies plus 1,001 identical ones."""
    from je_file_tree.core.similar_documents import _groups, sketch  # noqa: PLC0415

    root = Node("synthetic-documents", True, children=[])
    signatures = {}
    start = time.perf_counter()
    for number in range(documents):
        group = number // family
        text = [f"g{group}w{index}" for index in range(words)]
        text[number % words] = f"edit{number}"
        signatures[Node(f"d{number}.txt", False, size=words, parent=root)] = sketch(text, 4)
    same = [f"same{index}" for index in range(words)]
    for number in range(1001):
        signatures[Node(f"same{number}.txt", False, size=words, parent=root)] = sketch(same, 4)
    print(json.dumps({"step": "sketch", "documents": len(signatures), "seconds": round(time.perf_counter() - start, 2),
                      "peak_mib": round(_peak() / 2**20)}), flush=True)
    start = time.perf_counter()
    groups, limited = _groups(signatures, 0.8, threading.Event())
    sizes = sorted((len(group.files) for group in groups), reverse=True)
    print(json.dumps({"step": "group", "seconds": round(time.perf_counter() - start, 2), "groups": len(groups),
                      "largest": sizes[:3], "smallest": sizes[-1:] if sizes else [], "limited": limited,
                      "peak_mib": round(_peak() / 2**20)}), flush=True)


def _media_samples(folder: Path) -> tuple[bytes, bytes]:
    import av  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    picture = folder / "sample.jpg"
    Image.new("RGB", (64, 48), (46, 70, 144)).save(picture)
    video = folder / "sample.mp4"
    with av.open(str(video), "w", format="mp4") as output:
        track = output.add_stream("mpeg4", rate=25)
        track.width, track.height = 64, 48
        track.pix_fmt = "yuv420p"
        for number in range(5):
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 48), (number * 40, 0, 60)))
            output.mux(track.encode(frame))
        output.mux(track.encode())
    data = picture.read_bytes(), video.read_bytes()
    picture.unlink()
    video.unlink()
    return data


def run_media(pictures: int, videos: int, workers: int) -> None:
    """Quick-mode media reads of ``pictures`` JPEG and ``videos`` MP4 files, cold and then from the cache."""
    from collections import Counter  # noqa: PLC0415
    from functools import partial  # noqa: PLC0415

    from je_file_tree.core.media_cache import MediaCache  # noqa: PLC0415
    from je_file_tree.core.media_distribution import MediaReaders, media_distribution  # noqa: PLC0415
    from je_file_tree.core.scanner import scan  # noqa: PLC0415
    from je_file_tree.gui.media_distribution import picture_dimensions  # noqa: PLC0415
    from je_file_tree.picture_probe import probe_picture  # noqa: PLC0415
    from je_file_tree.video_probe import probe_video  # noqa: PLC0415

    with tempfile.TemporaryDirectory(prefix="filetree-media-stress-") as scratch:
        folder = Path(scratch)
        picture, video = _media_samples(folder)
        start = time.perf_counter()
        for number in range(pictures + videos):
            place = folder / f"set{number // 1000:04d}"
            if number % 1000 == 0:
                place.mkdir()
            (place / (f"p{number}.jpg" if number < pictures else f"v{number}.mp4")).write_bytes(
                picture if number < pictures else video)
        print(json.dumps({"step": "write", "pictures": pictures, "videos": videos,
                          "seconds": round(time.perf_counter() - start, 1)}), flush=True)
        root = scan(folder).root
        cache = MediaCache()
        readers = MediaReaders(partial(probe_picture, picture=picture_dimensions), probe_video, cache=cache,
                               workers=workers, quick=True)
        for step in ("cold", "warm"):
            start = time.perf_counter()
            result = media_distribution(root, readers, threading.Event())
            seconds = time.perf_counter() - start
            if result is None:
                raise RuntimeError("Media reading was cancelled")
            sized = sum(1 for entry in result.entries if entry.resolution is not None)
            print(json.dumps({"step": step, "seconds": round(seconds, 2), "files": len(result.entries),
                              "with_resolution": sized, "read": result.read, "cached": result.cached,
                              "skipped": result.skipped, "failed": result.failed, "limited": result.limited,
                              "issues": dict(Counter(str(entry.issue) for entry in result.entries if entry.issue)),
                              "peak_mib": round(_peak() / 2**20)}), flush=True)


def _timed(app, action) -> float:
    started = time.perf_counter()
    action()
    app.processEvents()
    return round((time.perf_counter() - started) * 1000, 1)


def _time_pages(app, results, timings: dict[str, list[float]]) -> None:
    from je_file_tree.gui.layout_profiles import PAGES  # noqa: PLC0415

    for index, page in enumerate(PAGES):
        if results.tabs.widget(index) is not None and results.tabs.isTabEnabled(index):
            timings.setdefault(f"page_{page}", []).append(
                _timed(app, lambda index=index: results.tabs.setCurrentIndex(index)))


def _time_tree(app, results, timings: dict[str, list[float]]) -> None:
    from PySide6.QtCore import Qt  # noqa: PLC0415

    from je_file_tree.gui.layout_profiles import PAGES  # noqa: PLC0415

    results.tabs.setCurrentIndex(PAGES.index("folder"))
    app.processEvents()
    tree = results.tree
    top = tree.model().index(0, 0)
    timings.setdefault("tree_open_root", []).append(_timed(app, lambda: tree.expand(top)))
    first = tree.model().index(0, 0, top)
    timings.setdefault("tree_open_folder", []).append(_timed(app, lambda: tree.expand(first)))
    for key, column, order in (("tree_sort_name", 0, Qt.SortOrder.AscendingOrder),
                               ("tree_sort_size", 1, Qt.SortOrder.DescendingOrder)):
        timings.setdefault(key, []).append(_timed(app, lambda c=column, o=order: tree.sortByColumn(c, o)))
    tree.collapse(first)
    tree.collapse(top)


def _time_largest(app, results, timings: dict[str, list[float]]) -> None:
    from PySide6.QtCore import Qt  # noqa: PLC0415

    from je_file_tree.gui.layout_profiles import PAGES  # noqa: PLC0415

    results.tabs.setCurrentIndex(PAGES.index("largest"))
    app.processEvents()
    table = results.largest_table
    for key, column, order in (("largest_sort_name", 0, Qt.SortOrder.AscendingOrder),
                               ("largest_sort_size", 1, Qt.SortOrder.DescendingOrder)):
        timings.setdefault(key, []).append(_timed(app, lambda c=column, o=order: table.sortByColumn(c, o)))
    for key, text in (("largest_filter", "photo"), ("largest_filter_clear", "")):
        timings.setdefault(key, []).append(_timed(app, lambda text=text: results._largest_filter.setText(text)))


def run_operations(nodes: int, per_folder: int, repeats: int) -> None:
    """Median milliseconds of everyday window actions on a ``nodes``-entry synthetic tree."""
    from statistics import median  # noqa: PLC0415

    from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    from je_file_tree.core.scanner import ScanResult  # noqa: PLC0415
    from je_file_tree.gui.app import create_window  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import analyse, pace_workers  # noqa: PLC0415

    app = QApplication.instance() or QApplication(["measure_stress"])
    pace_workers()
    with tempfile.TemporaryDirectory() as scratch:
        settings = QSettings(str(Path(scratch) / "settings.ini"), QSettings.Format.IniFormat)
        window = create_window(settings)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.resize(1600, 900)
        window.show()
        results = window.results
        results.tool_requested.disconnect(window._open_tool)  # tool windows are not opened here
        root = synthetic_tree(nodes, per_folder)
        results.show_outcome(analyse(ScanResult(root)))
        deadline = time.monotonic() + 120
        while results.cleanup.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        timings: dict[str, list[float]] = {}
        for _ in range(repeats):
            _time_pages(app, results, timings)
            _time_tree(app, results, timings)
            _time_largest(app, results, timings)
        for key, values in timings.items():
            print(json.dumps({"step": key, "nodes": nodes, "median_ms": round(median(values), 1),
                              "max_ms": max(values)}), flush=True)
        window.close()
        deadline = time.monotonic() + 60
        while not window._close_ready and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _process_counts() -> dict[str, int]:
    process = psutil.Process()
    handles = process.num_handles() if hasattr(process, "num_handles") else process.num_fds()
    return {"threads": process.num_threads(), "handles": handles, "rss_mib": round(process.memory_info().rss / 2**20)}


def run_cycles(count: int) -> None:
    """Open/close dialogs and cancel/restart the clean-up analysis ``count`` times each."""
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    from je_file_tree.core.scanner import scan  # noqa: PLC0415
    from je_file_tree.gui.app import create_window  # noqa: PLC0415
    from je_file_tree.gui.media_distribution import MediaDialog  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import analyse, pace_workers  # noqa: PLC0415
    from je_file_tree.gui.task_center import TaskCenter  # noqa: PLC0415

    app = QApplication.instance() or QApplication(["measure_stress"])
    pace_workers()
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch) / "source"
        (folder / "AppData" / "Local" / "Temp").mkdir(parents=True)
        for number in range(50):
            (folder / f"file{number}.txt").write_bytes(b"x" * number)
        settings = QSettings(str(Path(scratch) / "settings.ini"), QSettings.Format.IniFormat)
        window = create_window(settings)
        window.results.show_outcome(analyse(scan(folder)))

        def settle(predicate=lambda: True, limit: float = 30.0) -> None:
            deadline = time.monotonic() + limit
            while not predicate() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.001)
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        panel = window.results.cleanup
        settle(lambda: not panel.busy)
        baseline = _process_counts()
        print(json.dumps({"step": "baseline", **baseline}), flush=True)
        start = time.perf_counter()
        for _ in range(count):
            for dialog in (TaskCenter(window), MediaDialog(window.results.outcome.result.root, "auto",
                                                           partial=False, parent=window)):
                dialog.show()
                app.processEvents()
                dialog.close()
                dialog.deleteLater()
            settle()
        print(json.dumps({"step": "dialogs", "cycles": count, "seconds": round(time.perf_counter() - start, 1),
                          **_process_counts()}), flush=True)
        start = time.perf_counter()
        for _ in range(count):
            panel.refresh(interactive=True)
            panel.cancel_analysis()
            settle(lambda: panel._current is None)
        settle(lambda: not panel.busy)
        panel.refresh(interactive=True)
        settle(lambda: not panel.busy, 60)
        print(json.dumps({"step": "cancel_restart", "cycles": count,
                          "seconds": round(time.perf_counter() - start, 1), "finished": panel.proposal_summary
                          is not None, **_process_counts()}), flush=True)
        window.close()
        settle(lambda: window._close_ready, 60)
        window.deleteLater()
        settle()


def main() -> None:
    """Parse the command line and run one check."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    synthetic = sub.add_parser("synthetic")
    synthetic.add_argument("--nodes", type=int, default=5_000_000)
    synthetic.add_argument("--per-folder", type=int, default=1000)
    cycles = sub.add_parser("cycles")
    cycles.add_argument("--count", type=int, default=1000)
    documents = sub.add_parser("documents")
    documents.add_argument("--documents", type=int, default=50_000)
    documents.add_argument("--family", type=int, default=1000)
    documents.add_argument("--words", type=int, default=120)
    operations = sub.add_parser("operations")
    operations.add_argument("--nodes", type=int, default=500_000)
    operations.add_argument("--per-folder", type=int, default=1000)
    operations.add_argument("--repeats", type=int, default=5)
    media = sub.add_parser("media")
    media.add_argument("--pictures", type=int, default=100_000)
    media.add_argument("--videos", type=int, default=10_000)
    media.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.command == "synthetic":
        run_synthetic(args.nodes, args.per_folder)
    elif args.command == "documents":
        run_documents(args.documents, args.family, args.words)
    elif args.command == "operations":
        run_operations(args.nodes, args.per_folder, args.repeats)
    elif args.command == "media":
        run_media(args.pictures, args.videos, args.workers)
    else:
        run_cycles(args.count)


if __name__ == "__main__":
    main()
