"""Regenerate the README screenshots: ``py -3 tools/make_screenshots.py``.

The window shows a made-up home folder built in memory (nothing is read from
disk), so the pictures are the same on every machine and show no real paths.
Writes ``docs/images/main_window_<language>.png`` for every language.
With ``QT_QPA_PLATFORM=offscreen`` (no window at all) on Windows, Qt finds no fonts by itself; the
tool then points ``QT_QPA_FONTDIR`` at the system font folder so the text is drawn.
"""

from __future__ import annotations

import os
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"))

from PySide6.QtCore import QAbstractAnimation, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from je_file_tree.core.node import Node  # noqa: E402
from je_file_tree.core.scanner import ScanResult  # noqa: E402
from je_file_tree.gui.app import create_workspace  # noqa: E402
from je_file_tree.gui.i18n import LANGUAGES  # noqa: E402
from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: E402
from je_file_tree.gui.scan_worker import analyse  # noqa: E402

OUTPUT = ROOT / "docs" / "images"
MB = 1024 * 1024
_FOLDERS = {
    "Artifacts": [("api-142.zip", 4200), ("web-142.7z", 1900), ("symbols.zip", 850)],
    "Tools": [("data.vhdx", 3800), ("test.db", 2100), ("build.exe", 180), ("compiler.dll", 95)],
    "Fixtures": [("sandbox.img", 720), ("dataset.zip", 1450), ("schema.sql", 25), ("test.db", 310)],
    "Captures": [(f"test_{number:04d}.jpg", 6) for number in range(60)] + [("baseline.png", 140)],
    "Cache": [(f"package-{number:02d}.tgz", 32) for number in range(30)],
    "Docs": [("report.docx", 3), ("capacity.xlsx", 2), ("spec.pdf", 48), ("notes.txt", 1)],
    "Projects": [("build.log", 12), ("main.py", 1), ("data.json", 64), ("backup.7z", 900)],
}


def demo_tree() -> Node:
    """An engineer's home folder with sample build outputs and test data."""
    rng = random.Random(7)  # noqa: S311 - made-up sizes for a picture, not security
    root = Node("C:\\Users\\demo", True, children=[])
    for folder_name, files in _FOLDERS.items():
        folder = Node(folder_name, True, children=[], parent=root)
        root.children.append(folder)
        for name, megabytes in files:
            size = int(megabytes * MB * rng.uniform(0.8, 1.2))
            folder.children.append(Node(name, False, size=size, allocated=-(-size // 4096) * 4096, file_count=1,
                                        modified=1_780_000_000 + rng.randint(0, 9_000_000), parent=folder))
    _add_up(root)
    return root


def _add_up(root: Node) -> None:
    for folder in root.children:
        folder.size = sum(child.size for child in folder.children)
        folder.allocated = sum(child.allocated for child in folder.children)
        folder.file_count = len(folder.children)
        folder.modified = max(child.modified for child in folder.children)
        folder.children.sort(key=lambda node: -node.size)
    root.size = sum(folder.size for folder in root.children)
    root.allocated = sum(folder.allocated for folder in root.children)
    root.file_count = sum(folder.file_count for folder in root.children)
    root.dir_count = len(root.children)
    root.modified = max(folder.modified for folder in root.children)
    root.children.sort(key=lambda node: -node.size)


def main() -> None:
    """Render one screenshot per language."""
    app = QApplication.instance() or QApplication([])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    scratch = tempfile.TemporaryDirectory()  # throw-away settings, never the user's own
    for language in LANGUAGES:
        settings = QSettings(str(Path(scratch.name) / f"{language}.ini"), QSettings.Format.IniFormat)
        settings.setValue("language", language)
        settings.setValue("theme", "light")  # the pictures must not follow this machine's system theme
        settings.setValue("check_updates", False)
        window = create_workspace(settings)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.resize(1200, 800)
        window.show()
        window.current.results.show_outcome(analyse(ScanResult(demo_tree(), [], 2.4)))
        window.current.pages.setCurrentIndex(RESULTS_PAGE)
        window.current.path_edit.setText("C:\\Users\\demo")
        deadline = time.monotonic() + 30  # the removal advice follows the clean-up analysis
        while window.current.results.cleanup.proposal_summary is None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        if window.current.results.cleanup.proposal_summary is None:
            raise RuntimeError("The clean-up analysis did not finish in time")
        # The path field's clear button fades in on Qt's animation timer. Processing
        # events a fixed number of times can capture a different opacity on each run.
        for animation in window.current.path_edit.findChildren(QAbstractAnimation):
            if animation.totalDuration() > 0:
                animation.setCurrentTime(animation.totalDuration())
        app.processEvents()
        picture = OUTPUT / f"main_window_{language}.png"
        if not window.grab().save(str(picture)):
            raise RuntimeError(f"{picture} could not be written")
        window.close()
        deadline = time.monotonic() + 30
        while not window._close_ready:
            if time.monotonic() >= deadline:
                raise RuntimeError("Screenshot workspace shutdown timed out")
            app.processEvents()
            time.sleep(.01)
        window.deleteLater()


if __name__ == "__main__":
    main()
