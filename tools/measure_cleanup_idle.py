"""Exercise the Qt cleanup panel with temporary files on the offscreen platform."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tracemalloc

from PySide6.QtCore import QEvent, QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication

from je_file_tree.core.refresh import refill
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_panel import CleanupPanel

_TIMEOUT = 30
_AGE = 90 * 86400


def _settle(panel: CleanupPanel) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while panel.busy or panel._running:
        if time.monotonic() >= deadline:
            raise RuntimeError("Cleanup did not settle")
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    if panel.proposal_summary is None:
        raise RuntimeError("Cleanup did not publish a result")


def _old_file(path: Path) -> None:
    path.write_bytes(b"soak")
    timestamp = time.time() - _AGE
    os.utime(path, (timestamp, timestamp))


def exercise(panel: CleanupPanel, folder: Path, seconds: int, interval: float) -> None:
    branch = folder / "changing"
    branch.mkdir()
    _old_file(folder / "stable.dmp")
    root = scan(folder).root
    child = next(node for node in root.children if node.name == branch.name)
    panel.set_root(root)
    _settle(panel)
    panel.tools.check_all()
    selected = panel._selected()
    if not selected:
        raise RuntimeError("Stable fixture missing")
    started = time.monotonic()
    tracemalloc.start()
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    iteration = 0
    while True:
        elapsed = time.monotonic() - started
        _check_idle(panel, selected)
        if iteration % 60 == 0 or elapsed >= seconds:
            current, peak = tracemalloc.get_traced_memory()
            print(json.dumps(dict(seconds=round(elapsed, 2), iterations=iteration, active=len(panel._running),
                                  python_bytes=current, peak_bytes=peak, complete=elapsed >= seconds)), flush=True)
        if elapsed >= seconds:
            return
        item = branch / "test.dmp"
        if iteration % 2:
            item.unlink()
        else:
            _old_file(item)
        if not panel.hold_results() or refill(child, scan(branch).root) is None:
            raise RuntimeError("Live refresh failed")
        panel.refresh(changed=(child,))
        _settle(panel)
        _check_idle(panel, selected)
        iteration += 1
        timer.start(max(1, int(min(interval, seconds - elapsed) * 1000)))
        loop.exec()


def _check_idle(panel, selected):
    if panel.busy or panel._running or panel._selected() != selected:
        raise RuntimeError("Idle state or stable check changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--interval", type=float, default=10)
    args = parser.parse_args()
    if args.seconds <= 0 or args.interval <= 0:
        parser.error("Duration and interval must be positive")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    view = CleanupPanel()
    view.setAttribute(Qt.WA_DontShowOnScreen)
    view.show()
    try:
        with TemporaryDirectory(prefix="FileTree-idle-") as directory:
            exercise(view, Path(directory), args.seconds, args.interval)
    finally:
        view.stop(wait=True)
        view.close()
