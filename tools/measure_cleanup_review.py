"""Measure offscreen selection and review using generated candidates. Never dispatch file operations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QApplication

from je_file_tree.core.cleanup import DETAILS, CleanupGroup
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import Node, Outermost
from je_file_tree.core.snapshot import pack_snapshot
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_review import CleanupReview
from je_file_tree.gui.main_window import _movable, _partition_managed
from je_file_tree.gui.scan_worker import pace_workers


def candidates(path: Path, count: int) -> Node:
    root = Node(str(path), True, size=count, file_count=count, children=[])
    info = SimpleNamespace(st_mode=stat.S_IFREG, st_dev=1, st_size=1, st_mtime_ns=1, st_ctime_ns=1, st_nlink=1)
    for number in range(1, count + 1):
        info.st_ino = number
        root.children.append(Node(f"cache-{number}", False, size=1, file_count=1, allocated=4096,
                                  parent=root, snapshot=pack_snapshot(info)))
    return root


def _panel(root: Node) -> CleanupPanel:
    panel = CleanupPanel()
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.resize(1100, 650)
    panel._root = root
    panel._coverage = coverage_of(root)
    panel._groups = [CleanupGroup("browser_cache", root.children, root.size, DETAILS["browser_cache"])]
    return panel


def _wait_for_summary(app: QApplication, dialog: CleanupReview) -> None:
    """Wait in a blocking event loop, as the open dialog does, so paced workers are not held back."""
    deadline = perf_counter() + 120
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(2)
    poll.timeout.connect(lambda: loop.quit() if dialog.estimate is not None or perf_counter() > deadline else None)
    poll.start()
    if dialog.estimate is None:
        loop.exec()
    poll.stop()
    if dialog.estimate is None:
        raise TimeoutError("Review estimate did not complete")
    app.processEvents()


def _show_panel(app: QApplication, panel: CleanupPanel) -> None:
    panel._rebuild()
    panel.show()
    app.processEvents()
    panel.view.viewport().repaint()
    group = panel.model.index(0, 0)
    if not panel.view.visualRect(panel.model.index(0, 0, group)).intersects(panel.view.viewport().rect()):
        raise AssertionError("First candidate missing from viewport")


def measure(app: QApplication, root: Node) -> dict[str, float]:
    panel = _panel(root)
    selected = []
    panel.review_requested.connect(selected.extend)
    timings = {}
    dialog = None
    start = perf_counter()

    def mark(key: str) -> None:
        nonlocal start
        now = perf_counter()
        timings[key] = round((now - start) * 1000, 2)
        start = now

    try:
        _show_panel(app, panel)
        mark("first_ms")
        panel.tools.check_all()
        app.processEvents()
        mark("select_ms")
        panel.review.click()
        chosen = _movable(selected)
        mark("collect_ms")
        chosen, blocked = _partition_managed(chosen)
        if blocked:
            raise AssertionError("Temporary location contains managed paths")
        mark("managed_ms")
        reasons = panel.reasons_for(chosen)
        mark("reasons_ms")
        dialog = CleanupReview(Outermost(chosen), reasons, [], panel.unit, root, panel,
                               precheck=panel.allow_precheck)
        mark("build_ms")
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        app.processEvents()
        dialog.cards.active.viewport().repaint()
        mark("display_ms")
        _wait_for_summary(app, dialog)
        mark("wait_ms")
        stages = ("reasons_ms", "build_ms", "display_ms", "wait_ms")
        timings["summary_ms"] = round(sum(timings[k] for k in stages), 2)
        timings["review_ms"] = round(sum(timings[k] for k in ("collect_ms", "managed_ms", "summary_ms")), 2)
        if dialog.selected_nodes() != root.children or dialog.estimate.logical != root.size:
            raise AssertionError("Selection or estimate lost entries")
        if dialog.estimate.recoverable_max != 4096 * root.size:
            raise AssertionError("Unexpected allocation estimate")
        return timings
    finally:
        if dialog is not None:
            dialog.shutdown()
            dialog.close()
        panel.close()
        panel.deleteLater()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100_000)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if min(args.count, args.runs) < 1:
        parser.error("Counts must be positive")
    application = QApplication(["measure_cleanup_review", "-platform", "offscreen"])
    pace_workers()  # as app.main does: workers give way while the window handles events
    with TemporaryDirectory() as scratch:
        tree = candidates(Path(scratch), args.count)
        for iteration in range(args.runs):
            print(json.dumps({"rows": args.count, "run": iteration, **measure(application, tree)}), flush=True)
            application.sendPostedEvents(None, QEvent.DeferredDelete)
