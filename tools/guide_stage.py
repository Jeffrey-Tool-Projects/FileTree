"""The hidden window for the feature videos: the stage of the introduction with every other page made up too.

Pages that would ask Windows, a disk, another computer or a file get their answer from ``guide_demo``. Every
window that opens is kept off the screen, whatever opens it, and dialogs are filmed and then closed as if
*Cancel* had been pressed.
"""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
import math
from pathlib import Path
import random
from types import ModuleType

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox, QWidget

from je_file_tree import duplicate_video
from je_file_tree.core import content_search, media_distribution as media_core
from je_file_tree.core.history import HistoryRead
from je_file_tree.core.node import Node
from je_file_tree.core.preview import BINARY, IMAGE, TEXT, Preview, decode
from je_file_tree.core.programs import FolderMeasure
from je_file_tree.core.remote_scan import RemoteProgress
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui import (
    autostart, bin_labels, disks_dialog, history, media_distribution, media_preview, preview_pane, programs,
    remote_scan, trash_view, volumes, window_dialogs,
)
from tools import guide_demo, intro_demo
from tools.intro_stage import Stage

_PICTURES = (".jpg", ".tif", ".mp4", ".mov", ".mkv")


class _KeepHidden(QObject):
    """Marks every window before Qt can put it on the screen."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt's name
        if event.type() == QEvent.Type.Polish and isinstance(watched, QWidget) and watched.isWindow():
            watched.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        return False


def landscape(name: str, size: tuple[int, int] = (1200, 800)) -> QImage:
    """A painted view of hills and water that stands for the picture or film ``name``."""
    rng = random.Random(name.replace(" (1)", ""))  # noqa: S311 - a made-up picture; copies look alike
    width, height = size
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    high, low, sun = rng.choice((("#2f6fb3", "#f6d9a8", "#fff3cf"), ("#4b3f72", "#f0977a", "#ffd9a0"),
                                 ("#5aa0c8", "#dff0ee", "#ffffff"), ("#23395d", "#e2a56b", "#ffe2b0")))
    sky = QLinearGradient(0, 0, 0, height * .62)
    sky.setColorAt(0, QColor(high))
    sky.setColorAt(1, QColor(low))
    painter.fillRect(image.rect(), sky)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(sun))
    radius = height * rng.uniform(.05, .08)
    painter.drawEllipse(QPointF(width * rng.uniform(.2, .8), height * rng.uniform(.2, .36)), radius, radius)
    for layer, colour in enumerate(("#6f8aa6", "#456480", "#2b4358")):
        base, swing, phase = height * (.46 + .08 * layer), height * (.13 - .03 * layer), rng.uniform(0, 6)
        line = [QPointF(x, base - swing * (math.sin(x / width * (5 + 2 * layer) + phase)
                                           + .45 * math.sin(x / width * (13 + 4 * layer) + 2 * phase)))
                for x in range(0, width + 12, 12)]
        painter.setBrush(QColor(colour))
        painter.drawPolygon(QPolygonF([QPointF(0, height), *line, QPointF(width, height)]))
    painter.fillRect(QRectF(0, height * .74, width, height * .26), QColor("#274d5f"))
    painter.setBrush(QColor(255, 255, 255, 34))
    for _ in range(26):
        painter.drawRect(QRectF(rng.uniform(0, width), height * rng.uniform(.76, .98), rng.uniform(30, 150), 3))
    painter.end()
    return image


def encoded(name: str) -> bytes:
    """The painted picture called ``name`` as a PNG file."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    landscape(name, (960, 640)).save(buffer, "PNG")
    return bytes(buffer.data())


def _text_sample(node: Node) -> BytesIO:
    """The two text search candidates. The filming process must never open the displayed path."""
    if not node.name.endswith(".txt") or node.name not in guide_demo.SEARCH_FILES:
        raise OSError("Unrecognised example text file")
    return BytesIO(guide_demo.SEARCH_FILES[node.name].ljust(node.size, b" "))


def _read_preview(node: Node, *_unused: object, encoding: str = "utf-8") -> Preview:
    """What the preview of a made-up file shows."""
    name = node.name.rpartition("\\")[2]
    if name.lower().endswith(_PICTURES):
        return Preview(IMAGE, data=encoded(name))
    sample = guide_demo.SEARCH_FILES.get(name, b"Preview")
    text = decode(sample, whole=True, encoding=encoding)
    return Preview(BINARY) if text is None else Preview(TEXT, text=text, more=node.size > len(sample))


class GuideStage(Stage):
    """The window with every page filled, and the means to film its dialogs and menus."""

    data: ModuleType = guide_demo  # the made-up answers; another film may bring its own

    def __init__(self, language: str, scratch: Path) -> None:
        self.scratch = scratch
        self._filming: Callable[[QDialog], None] | None = None
        super().__init__(language, scratch)

    def make_demo(self) -> intro_demo.Demo:
        """The larger folder; from here on no page can ask this machine."""
        self._hidden = _KeepHidden()
        self.app.installEventFilter(self._hidden)
        made = self.data.build(self.now)
        self._replace_file_readers()
        self._replace_system_queries()
        self._replace_history(made)
        self._catch_dialogs()
        return made

    def _replace_file_readers(self) -> None:
        now = self.now
        programs.installed_programs = lambda root, **_options: self.data.programs(root, now)
        programs.measure_folder = lambda path, **_options: FolderMeasure(self.data.reported_size(path), 240, True)
        media_distribution.refresh_video_probe = lambda: None
        media_distribution.reader_count = lambda *_arguments: 4
        media_distribution.media_distribution = lambda root, _readers, cancel, *_progress, **_options: (
            self.data.media_result(root, media_core._group, cancel))
        content_search.opened = _text_sample
        for module in (preview_pane, media_preview):
            module.read_preview = _read_preview
        duplicate_video.video_thumbnail = lambda node, *_options: encoded(node.name)

    def _replace_system_queries(self) -> None:
        now = self.now
        empty = TrashUsage(0, 0, True)

        def survey(worker: volumes.VolumesWorker) -> None:
            rows = [volumes.Volume(root, name, "NTFS", total, total - free, free, 4096, trash, volume_id=root)
                    for root, name, total, free, trash in (
                        ("C:/", "Windows", intro_demo.DISK_TOTAL, intro_demo.DISK_FREE, self.data.TRASH),
                        ("D:/", "Data", 2000 * intro_demo.GB, 1240 * intro_demo.GB, empty),
                        ("E:/", "Backup", 4000 * intro_demo.GB, 1870 * intro_demo.GB, empty))]
            worker.ready.emit(self.data.forecasts(rows, now) if worker.store is not None else rows, len(rows), None)

        volumes.VolumesWorker.run = survey
        trash_view.list_trash = lambda root, **_options: self.data.trash_listing(now, root)
        bin_labels.trash_usage = lambda root, **_options: self.data.TRASH if root[:1] == "C" else empty
        window_dialogs.DisksDialog = lambda unit, parent: disks_dialog.DisksDialog(unit, parent,
                                                                                   provider=self.data.disks)
        autostart.registration = lambda: autostart.Registration(False, "")

        def measure(worker: remote_scan.RemoteScanWorker) -> None:
            result = self.data.remote_result(self.demo.root)
            for step in (.2, .5, .8):
                worker.progressed.emit(RemoteProgress(*(round(value * step) for value in (
                    result.progress.folders, result.progress.files, result.progress.bytes)), 0))
                worker.msleep(180)
            worker.succeeded.emit(result)

        remote_scan.RemoteScanWorker.run = measure

    def _replace_history(self, made: intro_demo.Demo) -> None:
        trend = self.data.history(self.now, made.root)

        def read(worker: history.HistoryWorker) -> None:
            if worker.entry is not None:
                worker.ready.emit(self.data.saved_scan(made, self.now))
            elif worker.query is not None:
                worker.ready.emit(trend)
            else:
                worker.ready.emit(HistoryRead([point.entry for point in trend.points], len(trend.points), 0))

        history.HistoryWorker.run = read

    # --- dialogs and menus ----------------------------------------------------

    def _catch_dialogs(self) -> None:
        """No dialog may wait for a person: each is filmed by whoever opened it and then cancelled."""
        def run(dialog: QDialog) -> int:
            filming, self._filming = self._filming, None
            if filming is None:
                raise RuntimeError(f"Nobody films the dialog {dialog.windowTitle()!r}")
            dialog.show()
            self.wait(.4)
            filming(dialog)
            dialog.reject()
            return QDialog.DialogCode.Rejected

        def refuse(dialog: QMessageBox) -> int:
            raise RuntimeError(f"An unexpected question: {dialog.text()}")

        QDialog.exec = run
        QMessageBox.exec = refuse

    def dialog(self, opener: Callable[[], object], filming: Callable[[QDialog], None]) -> None:
        """Open a dialog with ``opener`` and film it; it is an error when none opens."""
        self._filming = filming
        opener()
        if self._filming is not None:
            raise RuntimeError("The dialog to film never opened")

    def menu_picture(self, menu: QMenu, label: str) -> tuple[QImage, QRect]:
        """The open ``menu`` with the entry ``label`` marked, and the place of that entry within the picture.

        By its text: a menu that is filled when it opens replaces its entries.
        """
        menu.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        menu.ensurePolished()
        menu.popup(QPoint(0, 0))
        self.wait(.05)
        entry = next(action for action in menu.actions() if action.text() == label)
        menu.setActiveAction(entry)
        image, place = self.picture(menu), menu.actionGeometry(entry)
        menu.close()
        self.wait(.02)
        return image, place
