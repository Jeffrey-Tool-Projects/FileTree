"""Exercise an offscreen workspace and real filesystem notifications on a private temporary tree."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import psutil
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from je_file_tree.gui.app import create_workspace
from je_file_tree.gui.results_view import CLEANUP_TAB, DASHBOARD_TAB


_MIN_SAMPLES = 3
_MAX_INTERVAL = 3600


def _wait(predicate, description, timeout=60):
    deadline = time.monotonic() + timeout
    loop = QEventLoop()
    while not predicate():
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        QTimer.singleShot(50, loop.quit)
        loop.exec()


def _pause(seconds):
    loop = QEventLoop()
    QTimer.singleShot(max(1, round(seconds * 1000)), loop.quit)
    loop.exec()


def _fixture(directory):
    source = directory / "source"
    source.mkdir()
    for i in range(200):
        (source / f"{i}.bin").write_bytes(b"x" * 256)
    return source


def _ready(window, item, present):
    view = window.results
    if (window._worker is not None or window._analysers or view.outcome is None or view.cleanup.busy
            or window._follow.worker is None or not window._follow.worker.backend):
        return False
    root = view.outcome.result.root
    candidates = {Path(node.path) for group in view.cleanup.groups for node in group.nodes}
    return (root.file_count == 200 + int(present) and root.size == 200 * 256 + int(present) * 4096
            and candidates == ({item} if present else set()))


def _handles(process):
    return process.num_handles() if os.name == "nt" else process.num_fds()


def _exercise(workspace, source, seconds, interval, process):
    window = workspace.current
    item = source / "sample.dmp"
    window._actions["follow_changes"].setChecked(True)
    started = time.monotonic()
    iteration = 0
    peak = 0
    idle_cpu = None
    while True:
        present = bool(iteration % 2)
        tick = time.monotonic()
        if present:
            item.write_bytes(b"d" * 4096)
            os.utime(item, (1_600_000_000, 1_600_000_000))
        elif iteration:
            item.unlink()
        if iteration % 20 == 0:
            window.start_scan(str(source))
        _wait(lambda expected=present: _ready(window, item, expected), f"Timeout in cycle {iteration}")
        view = window.results
        view.tabs.setCurrentIndex(CLEANUP_TAB if present else DASHBOARD_TAB)
        _pause(0.15)
        if (not _ready(window, item, present) or workspace.grab().isNull()
                or view.tabs.currentIndex() != (CLEANUP_TAB if present else DASHBOARD_TAB)):
            raise RuntimeError(f"Unstable workspace at iteration {iteration}")
        elapsed = time.monotonic() - started
        iteration += 1
        rss = process.memory_info().rss
        peak = max(peak, rss)
        print(json.dumps(dict(seconds=round(elapsed, 2), iterations=iteration, present=present,
                              backend=window._follow.worker.backend, rss=rss, peak_sampled_rss=peak,
                              idle_cpu_percent=idle_cpu, handles=_handles(process),
                              threads=process.num_threads(), latency=round(time.monotonic() - tick, 3))), flush=True)
        if elapsed >= seconds and iteration >= _MIN_SAMPLES:
            return
        process.cpu_percent()
        _pause(min(interval, seconds - elapsed))
        idle_cpu = process.cpu_percent()


def measure(seconds, interval):
    """Return success only after the workspace has joined outstanding work and closed."""
    process = psutil.Process()
    print(json.dumps(dict(pid=os.getpid(), start=time.time(), duration=seconds, interval=interval)), flush=True)
    app = QApplication(["measure_workspace_soak", "-platform", "offscreen"])
    app.setQuitOnLastWindowClosed(False)
    if os.name == "nt":
        fonts = Path(os.environ["SYSTEMROOT"]) / "Fonts"
        for font in ("segoeui.ttf", "segoeuib.ttf", "msjh.ttc"):
            QFontDatabase.addApplicationFont(str(fonts / font))
        app.setFont(QFont("Segoe UI", 10))
    with TemporaryDirectory(prefix="FileTree-workspace-") as folder:
        directory = Path(folder)
        settings = QSettings(str(directory / "settings.ini"), QSettings.Format.IniFormat)
        for key, value in (("check_updates", False), ("history_enabled", False), ("language", "en")):
            settings.setValue(key, value)
        workspace = create_workspace(settings)
        workspace.resize(1280, 720)
        workspace.show()
        workspace.start_services()
        try:
            _exercise(workspace, _fixture(directory), seconds, interval, process)
        finally:
            workspace.quit_application()
            _wait(lambda: workspace._close_ready, "Workspace did not shut down")
    print(json.dumps(dict(complete=True)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--interval", type=int, default=10)
    args = parser.parse_args()
    if args.seconds < 1 or not 1 <= args.interval <= _MAX_INTERVAL:
        parser.error("Supply a positive duration and a polling interval from 1 to 3600 seconds")
    measure(args.seconds, args.interval)
