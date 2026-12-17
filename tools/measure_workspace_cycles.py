"""Exercise canceled scans, immediate restarts and media-page teardown on private files."""

import argparse
import json
import math
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import time

from PIL import Image
import psutil
from PySide6.QtCore import QEvent, QSettings
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from je_file_tree.gui.app import create_workspace
from je_file_tree.gui.media_distribution import MediaDialog
from tools.measure_workspace_soak import _handles, _wait


def _until(condition, stage):
    deadline = time.monotonic() + 30
    while not condition():
        if time.monotonic() >= deadline:
            raise TimeoutError(stage)
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        time.sleep(.001)


def _restart(window, source, target, *, resume):
    window.start_scan(str(source))
    worker = window._worker
    if worker is None or not worker.set_paused(True):
        raise RuntimeError("Scan did not enter the pauseable stage")
    cancelled = []
    worker.cancelled.connect(lambda _partial: cancelled.append(True))
    tree = window.results.tree_model
    _until(lambda: tree.live and tree.root is not None and tree.root.path == str(source), "live scan")
    if resume:
        window.pause_scan(False)
        _until(lambda: bool(tree.root.children), "first directory listing")
        if window._worker is not worker or not worker.isRunning():
            raise RuntimeError("Source finished before the cancel request")
    start = time.perf_counter()
    window.stop_scan()
    stop = time.perf_counter()
    window.start_scan(str(target))
    _until(lambda: not isValid(worker) or worker.wait(0), "canceled worker")
    joined = time.perf_counter()
    _until(lambda: window._worker is None and not window._scan_workers and not window._analysers
           and not window.results.cleanup.busy, "replacement scan")
    if len(cancelled) != 1 or window.results.outcome is None or window.results.outcome.partial:
        raise RuntimeError("Missing cancellation or replacement scan")
    return (stop - start) * 1000, (joined - start) * 1000


def _check(window, target, expected):
    result = window.results.outcome.result
    root = result.root
    if (result.errors or root is not window.results.tree_model.root or root.path != str(target)
            or root.file_count != len(expected) or root.size != sum(expected.values())
            or {node.name: node.size for node in root.children} != expected):
        raise RuntimeError("Missing entries or a stale scan result")


def _dialog(window):
    """Open the media page of the workspace, start a read, close the page while it reads.

    The page holds the scan while open (it sits in ``_path_dialogs``); closing it must cancel and join its
    reader, release the scan, return to the previous page and delete both the page and the reader.
    """
    results = window.results
    window.show_media_distribution()
    page = results.media_view()
    if (not isinstance(page, MediaDialog) or results.tabs.currentWidget() is not results.media_page
            or page not in window._path_dialogs or not window.operation_busy):
        raise RuntimeError("Media page did not open in the workspace holding the scan")
    page.read.click()
    reader = page.worker
    if reader is None:
        raise RuntimeError("Media page did not start its reader")
    page.reject()
    _until(lambda: page not in window._path_dialogs and results.media_view() is None, "media page close")
    _until(lambda: not isValid(page) and not isValid(reader), "media page and reader deletion")
    if window._path_dialogs or window.operation_busy or results.tabs.currentWidget() is results.media_page:
        raise RuntimeError("Media page did not release the scan and return to the previous page")


def _report(process, stops, joins, complete=False):
    rank = math.ceil(.95 * len(stops)) - 1
    print(json.dumps(dict(complete=complete, cycles=len(stops), cancelled=len(stops), dialogs=len(joins),
                          rss=process.memory_info().rss, handles=_handles(process), threads=process.num_threads(),
                          cancel_median_ms=median(stops), cancel_p95_ms=sorted(stops)[rank],
                          join_median_ms=median(joins), join_p95_ms=sorted(joins)[rank])), flush=True)


def measure(cycles):
    """Run in a separate process so the report includes actual thread and handle counts."""
    app = QApplication(["measure_workspace_cycles", "-platform", "offscreen"])
    app.setQuitOnLastWindowClosed(False)
    process = psutil.Process()
    stops, joins = [], []
    with TemporaryDirectory(prefix="FileTree-cycles-") as folder:
        directory = Path(folder)
        source, target = directory / "cancel", directory / "restart"
        source.mkdir()
        target.mkdir()
        # Leave enough pending folders for the UI to cancel even a warm native scan.
        for i in range(2048):
            (source / str(i)).mkdir()
        for i in range(64):
            Image.new("RGB", (32, 32)).save(target / f"{i}.png")
        expected = {path.name: path.stat().st_size for path in target.iterdir()}
        settings = QSettings(str(directory / "settings.ini"), QSettings.Format.IniFormat)
        for key, value in (("check_updates", False), ("history_enabled", False), ("language", "en")):
            settings.setValue(key, value)
        workspace = create_workspace(settings)
        workspace.show()
        window = workspace.current
        try:
            for i in range(cycles):
                stop, join = _restart(window, source, target, resume=bool(i % 2))
                _check(window, target, expected)
                _dialog(window)
                app.processEvents()
                _check(window, target, expected)
                stops.append(stop)
                joins.append(join)
                if i % 25 == 0 or i + 1 == cycles:
                    _report(process, stops, joins)
        finally:
            workspace.quit_application()
            _wait(lambda: workspace._close_ready, "workspace shutdown")
            app.sendPostedEvents(None, QEvent.DeferredDelete)
    _report(process, stops, joins, complete=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1000)
    args = parser.parse_args()
    if args.cycles < 1:
        parser.error("cycles must be positive")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    measure(args.cycles)
