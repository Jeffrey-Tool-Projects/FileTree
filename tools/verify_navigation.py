"""Check the result navigation and dashboard in hidden Qt windows at the requested device scale."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import time

from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtWidgets import QApplication

from je_file_tree.core.scanner import ScanResult
from je_file_tree.gui.app import create_workspace
from je_file_tree.gui.i18n import LANGUAGES
from je_file_tree.gui.results_view import LARGEST_TAB
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.text_scale import text_percent
from je_file_tree.gui.window_settings import RESULTS_PAGE
from tools.make_screenshots import demo_tree


def _wait(app, ready) -> None:
    deadline = time.monotonic() + 30
    while not ready():
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for the hidden workspace")
        app.processEvents()
        time.sleep(.01)


def _check_fit(workspace, width, height, points) -> None:
    font = workspace.current.path_edit.font().pointSizeF()
    if (workspace.width(), workspace.height()) != (width, height) or abs(font - points) > .01:  # noqa: PLR2004
        raise RuntimeError(f"Expected {width} × {height} and {points} pt, got {workspace.size()} and {font} pt")


def _check(app: QApplication, settings: QSettings, scale: float) -> None:
    workspace = create_workspace(settings)
    workspace.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window = workspace.current
    results = window.results
    nav = results.navigation
    try:
        workspace.resize(1200, 800)
        workspace.show()
        app.processEvents()
        if abs(workspace.devicePixelRatioF() - scale) > .01:  # noqa: PLR2004
            raise RuntimeError(f"Actual Qt scale is {workspace.devicePixelRatioF()}, expected {scale}")
        if not window.welcome.customize.isVisible() or not window.welcome.growth.isVisible():
            raise RuntimeError("Missing dashboard controls")
        results.show_outcome(analyse(ScanResult(demo_tree(), [], 2.4)))
        window.pages.setCurrentIndex(RESULTS_PAGE)
        _wait(app, lambda: results.cleanup.proposal_summary is not None)
        nav.list.setCurrentRow(LARGEST_TAB)
        nav.fold.click()
        baseline = app.font().pointSizeF()
        for width, height, expected, compact in ((1320, 760, 100, False), (640, 480, 90, True),
                                                 (1600, 900, 125, False), (840, 680, 90, True),
                                                 (1320, 760, 100, False)):
            workspace.resize(width, height)
            _wait(app, lambda target=expected: text_percent() == target)
            _check_fit(workspace, width, height, baseline * expected / 100)
            for _ in range(4):
                app.processEvents()
            visible = nav.combo if compact else nav.list
            if (not visible.isVisible() or nav.compact != compact or results.tabs.currentIndex() != LARGEST_TAB
                    or not nav.list.item(LARGEST_TAB).data(Qt.ItemDataRole.AccessibleTextRole)):
                raise RuntimeError(f"Navigation state lost at {workspace.width()} px")
            for widget in (visible, nav.tree, nav.details):
                if not widget.accessibleName() or not nav.rect().contains(widget.geometry()):
                    raise RuntimeError(f"Navigation control clipped at {width} px: {widget.geometry()}")
            if workspace.grab().isNull():
                raise RuntimeError("Could not render workspace")
        for button, pane in ((nav.tree, results.tree), (nav.details, results.info_pane)):
            button.click()
            if pane.isVisible():
                raise RuntimeError("Pane did not collapse")
            button.click()
            if not pane.isVisible():
                raise RuntimeError("Pane did not reopen")
    finally:
        workspace.quit_application()
        _wait(app, lambda: workspace._close_ready)
        workspace.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", type=float, required=True)
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as scratch:
        for language in LANGUAGES:
            for theme in ("system", "light", "dark", "contrast"):
                path = Path(scratch) / f"{language}-{theme}.ini"
                settings = QSettings(str(path), QSettings.Format.IniFormat)
                settings.setValue("language", language)
                settings.setValue("theme", theme)
                settings.setValue("navigation_motion", False)
                settings.setValue("check_updates", False)
                _check(app, settings, args.scale)
                print(language, theme, args.scale, "PASS", flush=True)


if __name__ == "__main__":
    main()
