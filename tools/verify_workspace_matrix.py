"""Check the workspace at 1280×720 to 3840×2160, at 100/125/150/200% scale, in every language, with no window.

Each scale runs in its own process (``QT_SCALE_FACTOR`` must be set before Qt starts) on the offscreen
platform with the system fonts, using throw-away settings and the in-memory demo tree. For every physical
resolution the window is sized to the matching logical size and the check fails when a navigation control
(page list or compact chooser, Back, Forward, pane buttons) leaves the navigation column, an overview
card's title or value is cut off (in width or in height), or the task page cannot be shown and drawn. Prints
one JSON line per case.

``--native`` renders through the real windowing platform instead (Windows' own fonts, DPI handling and
window sizing), still with ``WA_DontShowOnScreen`` so nothing appears on the desktop; each row then also
records the device pixel ratio Qt used.

    py -3 -m tools.verify_workspace_matrix
    py -3 -m tools.verify_workspace_matrix --native
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCALES = (1.0, 1.25, 1.5, 2.0)
RESOLUTIONS = ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160))


def _environment(scale: float, *, native: bool = False) -> dict[str, str]:
    env = dict(os.environ, QT_SCALE_FACTOR=str(scale))
    if native:
        env.pop("QT_QPA_PLATFORM", None)  # the platform's own plugin
        return env
    env["QT_QPA_PLATFORM"] = "offscreen"
    if sys.platform == "win32":
        env.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("WINDIR", r"C:\\Windows")) / "Fonts"))
    return env


def run_all(*, native: bool = False) -> int:
    """Run every scale in a child process; the exit code counts failing cases."""
    failures = 0
    for scale in SCALES:
        # The same interpreter and module with a fixed argument list; no shell.
        result = subprocess.run([sys.executable, "-m", "tools.verify_workspace_matrix", "--scale", str(scale)],  # noqa: S603
                                cwd=ROOT, env=_environment(scale, native=native), capture_output=True, text=True,
                                check=False)
        sys.stdout.write(result.stdout)
        if result.returncode:
            sys.stdout.write(result.stderr[-2000:])
        failures += result.returncode
    return failures


def _wait(app, ready, limit: float = 30.0) -> None:
    deadline = time.monotonic() + limit
    while not ready():
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for the hidden workspace")
        app.processEvents()
        time.sleep(.01)


def _clipped_cards(cards) -> list[str]:
    from PySide6.QtGui import QFont, QFontMetrics  # noqa: PLC0415

    clipped = []
    for key, button in cards.buttons.items():
        bold = QFont(button.font())
        bold.setBold(True)
        # The figure must fit beside the badge; a caption may be shortened, its tooltip has the whole text.
        room = button.width() - button.sizeHint().height() - 20
        if QFontMetrics(bold).horizontalAdvance(button.title) > room or button.height() < button.sizeHint().height():
            clipped.append(key)
    return clipped


def _check(app, workspace, scale: float, width: int, height: int) -> dict:
    from PySide6.QtCore import Qt  # noqa: PLC0415

    from je_file_tree.gui.results_view import DASHBOARD_TAB, TASKS_TAB  # noqa: PLC0415

    window = workspace.current
    results = window.results
    nav = results.navigation
    workspace.resize(round(width / scale), round(height / scale))
    for _ in range(6):
        app.processEvents()
    results.tabs.setCurrentIndex(DASHBOARD_TAB)
    for _ in range(6):
        app.processEvents()
    results.dashboard.render()
    problems = []
    controls = (nav.combo,) if nav.compact else (nav.list, nav.back, nav.forward)
    for widget, column in (*((control, nav) for control in controls), (nav.tree, results), (nav.details, results)):
        place = widget.rect().translated(widget.mapTo(column, widget.rect().topLeft()))
        if not widget.isVisible() or not column.rect().contains(place):  # the pane switches are in the header
            problems.append(f"navigation control outside its column: {widget.accessibleName()}")
    if clipped := _clipped_cards(results.dashboard.cards):
        problems.append("cut-off overview cards: " + ", ".join(clipped))
    results.tabs.setCurrentIndex(TASKS_TAB)
    for _ in range(4):
        app.processEvents()
    if results.tabs.currentWidget() is not results.tasks_page or not results.tasks_page.isVisible():
        problems.append("task page not shown")
    if workspace.grab().isNull():
        problems.append("workspace could not be drawn")
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    return {"scale": scale, "resolution": f"{width}x{height}", "logical": f"{workspace.width()}x{workspace.height()}",
            "platform": app.platformName(), "ratio": workspace.devicePixelRatioF(), "compact": nav.compact,
            "problems": problems}


def run_scale(scale: float) -> int:
    """Every language and resolution at one scale; returns the number of failing cases."""
    from PySide6.QtCore import QEvent, QSettings, Qt  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    sys.path.insert(0, str(ROOT))
    from je_file_tree.core.scanner import ScanResult  # noqa: PLC0415
    from je_file_tree.gui.app import create_workspace  # noqa: PLC0415
    from je_file_tree.gui.i18n import LANGUAGES  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import analyse  # noqa: PLC0415
    from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: PLC0415
    from tools.make_screenshots import demo_tree  # noqa: PLC0415

    app = QApplication.instance() or QApplication(["verify_workspace_matrix"])
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        for language in LANGUAGES:
            settings = QSettings(str(Path(scratch) / f"{language}.ini"), QSettings.Format.IniFormat)
            for key, value in (("language", language), ("navigation_motion", False), ("check_updates", False),
                               ("history_enabled", False)):
                settings.setValue(key, value)
            workspace = create_workspace(settings)
            workspace.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            workspace.show()
            results = workspace.current.results
            results.show_outcome(analyse(ScanResult(demo_tree(), [], 2.4)))
            workspace.current.pages.setCurrentIndex(RESULTS_PAGE)
            _wait(app, lambda results=results: results.cleanup.proposal_summary is not None)
            try:
                for width, height in RESOLUTIONS:
                    row = {"language": language, **_check(app, workspace, scale, width, height)}
                    failures += bool(row["problems"])
                    print(json.dumps(row, ensure_ascii=False), flush=True)
            finally:
                workspace.quit_application()
                _wait(app, lambda workspace=workspace: workspace._close_ready)
                workspace.deleteLater()
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return failures


def main() -> None:
    """Run one scale (child process) or all of them."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", type=float)
    parser.add_argument("--native", action="store_true", help="render through the real windowing platform")
    args = parser.parse_args()
    sys.exit(min(255, run_scale(args.scale) if args.scale else run_all(native=args.native)))


if __name__ == "__main__":
    main()
