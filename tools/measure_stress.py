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
    args = parser.parse_args()
    if args.command == "synthetic":
        run_synthetic(args.nodes, args.per_folder)
    elif args.command == "documents":
        run_documents(args.documents, args.family, args.words)
    else:
        run_cycles(args.count)


if __name__ == "__main__":
    main()
