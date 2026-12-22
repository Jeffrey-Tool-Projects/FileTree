"""Check for cut-off text on the home page and every result page, and that the window comes back as left.

Stage 19 acceptance (``progress.md`` #170): a 1280×720 physical window at 100, 125, 150, 175, 200 and
250 % scale, in every language and the system, light, dark and high-contrast themes. Each scale runs in
its own process (``QT_SCALE_FACTOR`` must be set before Qt starts) on the offscreen platform with the
system fonts, throw-away settings and the in-memory demo tree.

A one-line label is cut off when its widest line needs more room than its contents rectangle; a button
when it got less width than its size hint, and a wrapping check box (``DialogCheckBox``) when it got less
height than its wrapped caption. Word-wrapped and rich-text labels and the middle-eliding path labels
(``ElidedLabel``) are skipped: they fit by design. Then, once per scale, a workspace is closed with
a chosen size, folder-tree split and Size column width and opened again from the same settings, which
must bring all three back. Prints one JSON line per case; the exit code counts failing cases.

    py -3 -m tools.verify_text_fit
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5)
THEMES = ("system", "light", "dark", "contrast")
PHYSICAL = (1280, 720)


def _environment(scale: float) -> dict[str, str]:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=str(scale))
    if sys.platform == "win32":
        env.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("WINDIR", r"C:\\Windows")) / "Fonts"))
    return env


def run_all() -> int:
    """Run every scale in a child process; the exit code counts failing cases."""
    failures = 0
    for scale in SCALES:
        # The same interpreter and module with a fixed argument list; no shell.
        result = subprocess.run([sys.executable, "-m", "tools.verify_text_fit", "--scale", str(scale)],  # noqa: S603
                                cwd=ROOT, env=_environment(scale), capture_output=True, text=True,
                                encoding="utf-8", check=False)
        sys.stdout.write(result.stdout)
        if result.returncode:
            sys.stdout.write(result.stderr[-2000:])
        failures += result.returncode
    return failures


def _settle(app, rounds: int = 6) -> None:
    for _ in range(rounds):
        app.processEvents()


def _wait(app, ready, limit: float = 30.0) -> None:
    deadline = time.monotonic() + limit
    while not ready():
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for the hidden workspace")
        app.processEvents()
        time.sleep(.01)


def _plain(text: str) -> str:
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


def cut_off(root) -> list[str]:
    """Visible one-line labels and buttons under ``root`` that got less width than their text needs."""
    from PySide6.QtCore import Qt  # noqa: PLC0415
    from PySide6.QtWidgets import QAbstractButton, QLabel  # noqa: PLC0415

    from je_file_tree.gui.dialog_cards import DialogCheckBox  # noqa: PLC0415
    from je_file_tree.gui.elided_label import ElidedLabel  # noqa: PLC0415
    from je_file_tree.gui.result_highlights import ElidedButton  # noqa: PLC0415

    found = []
    for widget in (*root.findChildren(QLabel), *root.findChildren(QAbstractButton)):
        text = _plain(widget.text())
        if not text.strip() or not widget.isVisibleTo(root) or widget.width() <= 0 or isinstance(widget, ElidedLabel):
            continue
        if isinstance(widget, ElidedButton) and widget.toolTip():
            continue  # shortened on purpose, with the whole text in its tooltip
        if isinstance(widget, DialogCheckBox):  # wraps its caption: it needs the height of the wrapped lines
            need, have = widget.heightForWidth(widget.width()), widget.height()
            if need > have + 1:
                found.append(f"{type(widget).__name__} {text[:40]!r} needs {need} px high, has {have} px")
            continue
        if isinstance(widget, QLabel):
            rich = widget.textFormat() == Qt.TextFormat.RichText or (
                widget.textFormat() == Qt.TextFormat.AutoText and "<" in text and ">" in text)
            if widget.wordWrap() or rich:
                continue
            need = max(widget.fontMetrics().horizontalAdvance(line) for line in text.splitlines())
            have = widget.contentsRect().width() - 2 * widget.margin() - max(widget.indent(), 0)
        else:
            need, have = widget.sizeHint().width(), widget.width()
        if need > have + 1:
            found.append(f"{type(widget).__name__} {text[:40]!r} needs {need} px, has {have} px")
    return found


def _pages(app, workspace) -> tuple[int, list[str]]:
    from je_file_tree.core.scanner import ScanResult  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import analyse  # noqa: PLC0415
    from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: PLC0415
    from tools.make_screenshots import demo_tree  # noqa: PLC0415

    window = workspace.current
    problems = [f"home: {item}" for item in cut_off(window.welcome)]
    results = window.results
    results.show_outcome(analyse(ScanResult(demo_tree(), [], 2.4)))
    window.pages.setCurrentIndex(RESULTS_PAGE)
    _wait(app, lambda: results.cleanup.proposal_summary is not None)
    pages = results.tabs.count()
    for index in range(pages):
        results.tabs.setCurrentIndex(index)
        _settle(app)
        name = results.tabs.tabText(index) or str(index)
        problems.extend(f"page {name}: {item}" for item in cut_off(results.tabs.currentWidget()))
        problems.extend(f"navigation on {name}: {item}" for item in cut_off(results.navigation))
    return pages, problems


def _open(settings, scale: float, *, sized: bool = True):
    from PySide6.QtCore import Qt  # noqa: PLC0415

    from je_file_tree.gui.app import create_workspace  # noqa: PLC0415

    workspace = create_workspace(settings)
    workspace.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    if sized:
        workspace.resize(round(PHYSICAL[0] / scale), round(PHYSICAL[1] / scale))
    workspace.show()
    return workspace


def _close(app, workspace) -> None:
    from PySide6.QtCore import QEvent  # noqa: PLC0415

    workspace.quit_application()
    _wait(app, lambda: workspace._close_ready)
    workspace.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _remembered(app, settings, scale: float) -> dict:
    """Close with a chosen size, split and Size column; reopen from the same settings and compare."""
    from je_file_tree.core.scanner import ScanResult  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import analyse  # noqa: PLC0415
    from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: PLC0415
    from tools.make_screenshots import demo_tree  # noqa: PLC0415

    def shown(workspace):
        window = workspace.current
        window.results.show_outcome(analyse(ScanResult(demo_tree(), [], 2.4)))
        window.pages.setCurrentIndex(RESULTS_PAGE)
        _settle(app, 12)
        return window.results

    # Within the screen: restoreGeometry clamps to it (the offscreen screen is 800 px wide).
    first = _open(settings, scale, sized=False)
    room = first.screen().availableGeometry()
    first.resize(room.width() - 40, room.height() - 40)
    results = shown(first)
    if not results.navigation.tree.isChecked():
        results.navigation.tree.click()  # the user's own choice, kept in the settings
        _settle(app)
    header = results.tree.header()
    total = sum(results.splitter.sizes())
    results.splitter.setSizes([round(total * .35), round(total * .65), 0])
    header.resizeSection(1, header.sectionSize(1) + 37)
    _settle(app)
    expected = (first.size().toTuple(), results.splitter.sizes()[0], header.sectionSize(1))
    _close(app, first)
    second = _open(settings, scale, sized=False)
    _settle(app)
    results = shown(second)
    actual = (second.size().toTuple(), results.splitter.sizes()[0], results.tree.header().sectionSize(1))
    _close(app, second)
    problems = []
    if actual[0] != expected[0]:
        problems.append(f"window size {actual[0]} instead of {expected[0]}")
    if abs(actual[1] - expected[1]) > 3:  # noqa: PLR2004 - kept as a share of the page, rounded
        problems.append(f"folder tree width {actual[1]} instead of {expected[1]}")
    if abs(actual[2] - expected[2]) > 2:  # noqa: PLR2004 - width stored at 100 % text size
        problems.append(f"Size column {actual[2]} instead of {expected[2]}")
    return {"scale": scale, "case": "restore", "expected": expected, "actual": actual, "problems": problems}


def run_scale(scale: float, language: str = "all") -> int:
    """Every language (or one) and theme at one scale, then the restore case; returns the failing cases."""
    from PySide6.QtCore import QSettings  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    sys.path.insert(0, str(ROOT))
    from je_file_tree.gui.i18n import LANGUAGES  # noqa: PLC0415

    languages = tuple(LANGUAGES) if language == "all" else (language,)
    app = QApplication.instance() or QApplication(["verify_text_fit"])
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        for code in languages:
            for theme in THEMES:
                settings = QSettings(str(Path(scratch) / f"{code}-{theme}.ini"), QSettings.Format.IniFormat)
                for key, value in (("language", code), ("theme", theme), ("navigation_motion", False),
                                   ("check_updates", False), ("history_enabled", False)):
                    settings.setValue(key, value)
                workspace = _open(settings, scale)
                _settle(app)
                logical = f"{workspace.width()}x{workspace.height()}"
                try:
                    pages, problems = _pages(app, workspace)
                finally:
                    _close(app, workspace)
                failures += bool(problems)
                print(json.dumps({"scale": scale, "language": code, "theme": theme, "logical": logical,
                                  "pages": pages, "problems": problems}, ensure_ascii=False), flush=True)
        settings = QSettings(str(Path(scratch) / "restore.ini"), QSettings.Format.IniFormat)
        for key, value in (("language", "en"), ("check_updates", False), ("history_enabled", False)):
            settings.setValue(key, value)
        restore = _remembered(app, settings, scale)
        failures += bool(restore["problems"])
        print(json.dumps(restore), flush=True)
    return failures


def main() -> int:
    """Without ``--scale`` run all scales in child processes; with it, check that one scale here."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=float)
    parser.add_argument("--language", default="all", help="with --scale: one language code, to split the work")
    args = parser.parse_args()
    return run_all() if args.scale is None else run_scale(args.scale, args.language)


if __name__ == "__main__":
    sys.exit(main())
