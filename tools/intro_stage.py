"""The hidden FileTree window that the introduction video and its pictures are taken from.

It is the real window, driven by real clicks, over the made-up folder of ``intro_demo``. Everything that
would show or touch this machine is replaced first: drives, common folders, the accent colour, the storage
folder and the removal worker. The window is never shown on the screen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import sys
import time

from PySide6.QtCore import QPoint, QPointF, QRect, QSettings, QStandardPaths, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication, QDialog, QMessageBox, QWidget

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from je_file_tree.core import capacity  # noqa: E402
from je_file_tree.core.scanner import ScanResult  # noqa: E402
from je_file_tree.gui import duplicate_savings_worker, elevation, main_window, welcome  # noqa: E402
from je_file_tree.gui.app import create_workspace  # noqa: E402
from je_file_tree.gui.cleanup_review import CleanupReview  # noqa: E402
from je_file_tree.gui.scan_worker import analyse  # noqa: E402
from je_file_tree.gui.themes import ACCENT_KEY  # noqa: E402
from je_file_tree.gui.window_settings import RESULTS_PAGE  # noqa: E402
from tools import intro_demo as demo  # noqa: E402

WIDTH, HEIGHT = 1280, 720  # the window in Qt's own units; the pictures have ``SCALE`` times as many pixels
SCALE = 2
ACCENT = "#0f6cbd"
_PLACE_FOLDERS = {"place_home": "", "place_desktop": "Desktop", "place_documents": "Documents",
                  "place_downloads": "Downloads", "place_pictures": "Pictures", "place_music": "Music",
                  "place_videos": "Videos"}


class _Drive:
    """One made-up volume with the few answers the home page asks a ``QStorageInfo`` for."""

    def __init__(self, root: str, name: str, total: int, free: int) -> None:
        self._values = root, name, total, free

    def rootPath(self) -> str:  # noqa: N802 - Qt's name
        return self._values[0]

    def displayName(self) -> str:  # noqa: N802 - Qt's name
        return self._values[1]

    def bytesTotal(self) -> int:  # noqa: N802 - Qt's name
        return self._values[2]

    def bytesAvailable(self) -> int:  # noqa: N802 - Qt's name
        return self._values[3]

    def fileSystemType(self) -> bytes:  # noqa: N802 - Qt's name
        return b"NTFS"


def _refuse_removal(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("The introduction never removes anything")


def _isolate() -> None:
    """Replace every answer that would come from this machine."""
    QStandardPaths.setTestModeEnabled(True)
    drives = [_Drive("C:/", "Windows", demo.DISK_TOTAL, demo.DISK_FREE),
              _Drive("D:/", "Data", 2000 * demo.GB, 1240 * demo.GB)]
    places = welcome.common_places()
    welcome.drives = lambda: list(drives)
    welcome.volume_token = lambda volume: volume.rootPath()
    welcome.storage_kind = lambda _root, **_known: "ssd"
    welcome.common_places = lambda: [
        (key, "\\".join(filter(None, (demo.HOME, _PLACE_FOLDERS[key]))), icon, tint)
        for key, _path, icon, tint in places]
    capacity._usage = lambda _path: (demo.DISK_TOTAL, demo.DISK_TOTAL - demo.DISK_FREE, demo.DISK_FREE, 0)
    elevation.is_elevated = lambda: False  # the title would name how this very process was started
    duplicate_savings_worker.check_group = lambda *_group, **_options: None  # the copies exist only in memory
    for name in ("TrashWorker", "PermanentDeleteWorker"):
        if not hasattr(main_window, name):
            raise RuntimeError(f"main_window.{name} was renamed: update the guard that keeps the filming harmless")
        setattr(main_window, name, _refuse_removal)


class Stage:
    """The window, its made-up data and the few hands the film needs: wait, point, click and photograph."""

    def __init__(self, language: str, scratch: Path) -> None:
        self.app = QApplication.instance() or QApplication([])
        _isolate()
        settings = QSettings(str(scratch / "settings.ini"), QSettings.Format.IniFormat)
        for key, value in (("language", language), ("theme", "light"), (ACCENT_KEY, ACCENT), ("check_updates", False)):
            settings.setValue(key, value)
        self.now = time.time()
        self.errors: list[tuple[str, str]] = []  # what the scan could not read
        self.demo = self.make_demo()
        self.workspace = create_workspace(settings)
        self.workspace.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.workspace.resize(WIDTH, HEIGHT)
        self.workspace.show()
        self.wait(1.2)

    def make_demo(self) -> demo.Demo:
        """The folder the window shows; another film may bring its own and replace what its pages ask for."""
        return demo.build(self.now)

    @property
    def window(self) -> main_window.MainWindow:
        """The scan window in the open tab."""
        return self.workspace.current

    @property
    def results(self) -> QWidget:
        """The results page of the scan window."""
        return self.window.results

    def wait(self, seconds: float) -> None:
        """Let the window work for ``seconds``."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(.004)

    def until(self, ready: Callable[[], bool], what: str, seconds: float = 30) -> None:
        """Wait for ``ready``; a film that would show an unfinished window stops here instead."""
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                raise TimeoutError(f"Still waiting for {what}")
            self.wait(.03)

    def picture(self, widget: QWidget | None = None) -> QImage:
        """What the window (or ``widget``) looks like now."""
        image = (widget or self.workspace).grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(1)
        return image

    def spot(self, widget: QWidget, at: QPoint | None = None, top: QWidget | None = None) -> QPointF:
        """The middle of ``widget`` (or its point ``at``) in the coordinates of the window or dialog ``top``."""
        return QPointF(widget.mapTo(top or self.workspace, at if at is not None else widget.rect().center()))

    def row(self, view: QAbstractItemView, row: int, column: int = 0) -> QPoint:
        """The middle of a top-level cell of ``view``, in its viewport."""
        index = view.model().index(row, column, view.rootIndex())
        view.scrollTo(index)
        return view.visualRect(index).center()

    def click(self, widget: QWidget, at: QPoint | None = None, *, double: bool = False) -> None:
        """A real left click on ``widget``."""
        press = QTest.mouseDClick if double else QTest.mouseClick
        press(widget, Qt.MouseButton.LeftButton, pos=at if at is not None else widget.rect().center())
        self.wait(.05)

    def show_results(self) -> None:
        """Finish the made-up scan and wait for the clean-up suggestions."""
        self.results.show_outcome(analyse(ScanResult(self.demo.root, list(self.errors), 2.4)))
        self.window.pages.setCurrentIndex(RESULTS_PAGE)
        self.window.path_edit.setText(self.demo.root.name)
        self.until(lambda: self.results.cleanup.proposal_summary is not None, "the clean-up suggestions")
        self.wait(.4)

    def area(self, widget: QWidget) -> QRect:
        """Where ``widget`` lies in the window."""
        return QRect(widget.mapTo(self.workspace, QPoint(0, 0)), widget.size())

    def close(self) -> None:
        """Close the window and wait until its workers have ended."""
        self.workspace.close()
        self.until(lambda: self.workspace._close_ready, "the window to close")
        self.workspace.deleteLater()

    def film_dialogs(self, review: Callable[[QDialog], None], question: Callable[[QDialog], None]) -> None:
        """Film the clean-up review and the last question in place of waiting for a person.

        The review is accepted, which only opens the question; the question is always answered No.
        """
        def show(dialog: QDialog) -> None:
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            dialog.show()
            self.wait(.6)

        def run_review(dialog: CleanupReview) -> int:
            show(dialog)
            review(dialog)
            dialog.accept()
            return QDialog.DialogCode.Accepted

        def run_question(dialog: QMessageBox) -> int:
            dialog.setOption(QMessageBox.Option.DontUseNativeDialog, True)
            show(dialog)
            question(dialog)
            dialog.reject()
            return QMessageBox.StandardButton.No

        CleanupReview.exec = run_review
        QMessageBox.exec = run_question
