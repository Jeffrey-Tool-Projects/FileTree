"""Opt-in, bounded video comparison at a shared time or keyframe ordinal."""

from __future__ import annotations

from dataclasses import replace
import math
import threading

from PySide6.QtCore import QSignalBlocker, QThread, QTimer, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLabel, QSlider, QVBoxLayout, QWidget

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.node import Node
from je_file_tree.duplicate_video import frame_at, keyframes
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tree_model import NODE_ROLE

_MAX_SECONDS = 30 * 86400
_TIME = 1
_MAX_TICKS = (1 << 31) - 1


class _Frames(QThread):
    """Read each visible source only once per request, away from the GUI thread."""

    def __init__(self, parent, nodes: list[Node], mode: int, offset: int):
        super().__init__(parent)
        self.nodes = [replace(node, name=node.path, parent=None) for node in nodes]
        self.mode, self.offset = mode, offset
        self.cancel = threading.Event()
        self.images = []

    def run(self) -> None:
        try:
            for node in self.nodes:
                if self.cancel.is_set():
                    return
                self.images.append(self._read(node))
        except ArchiveCancelledError:
            return

    def _read(self, node: Node) -> QImage:
        if self.mode == _TIME:
            image = frame_at(node, self.cancel, self.offset)
        else:
            samples = keyframes(node, self.cancel)
            index = self.mode - 2
            image = samples[index] if index < len(samples) else None
        if image is None:
            return QImage()
        return QImage(image.tobytes(), image.width, image.height, image.width * 3, QImage.Format_RGB888).copy()


class VideoTimeline(QWidget):
    """Coalesce slider changes behind at most one active decoder per comparison."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.worker = None
        self.targets = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self._start)
        self.mode = QComboBox()
        self.mode.setAccessibleName(tr("dupe_time"))
        self.mode.addItems([tr("dupe_still"), tr("dupe_time"), *(tr("dupe_key", n=i) for i in range(1, 4))])
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName(tr("dupe_time"))
        self.seconds = QDoubleSpinBox()
        self.seconds.setAccessibleName(tr("dupe_time"))
        self.seconds.setSuffix(" s")
        self.seconds.setDecimals(3)
        self.seconds.setSingleStep(0.1)
        self.seconds.setKeyboardTracking(False)
        durations = [q.video_seconds for q in dialog.quality.values()]
        limit = max((d for d in durations if d and 0 < d <= _MAX_SECONDS), default=60)
        self._set_limit(math.ceil(limit * 1000))
        self.seconds.setRange(0, _MAX_SECONDS if not all(durations) else limit)
        self.hint = QLabel(tr("dupe_prefix"))
        self.hint.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(DialogRow(self.mode, self.slider, self.seconds, stretch=1))
        layout.addWidget(self.hint)
        self.slider.valueChanged.connect(self._slide)
        self.seconds.valueChanged.connect(self._seek)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def _set_limit(self, milliseconds: int) -> None:
        self.limit_ms = milliseconds
        self.tick_ms = max(1, math.ceil(milliseconds / _MAX_TICKS))
        self.slider.setRange(0, math.ceil(milliseconds / self.tick_ms))

    def _slide(self, value: int) -> None:
        self.seconds.setValue(min(value * self.tick_ms, self.limit_ms) / 1000)

    def offset_ms(self) -> int:
        """Keep precise spin-box input even when the slider needs larger ticks."""
        return round(self.seconds.value() * 1000)

    def _seek(self) -> None:
        offset = self.offset_ms()
        with QSignalBlocker(self.slider):
            if offset > self.limit_ms:
                self._set_limit(offset)
            self.slider.setValue(round(offset / self.tick_ms))
        self.refresh()

    def refresh(self) -> None:
        self.stop(wait=False)
        mode = self.mode.currentIndex()
        self.slider.setVisible(mode == _TIME)
        self.seconds.setVisible(mode == _TIME)
        self.hint.setText(tr("dupe_seek" if mode == _TIME else "dupe_prefix"))
        self.hint.setVisible(bool(mode))
        for member in self.dialog.members:
            node = member.index().data(NODE_ROLE)
            active = bool(mode and node and not member.isHidden())
            member.set_video(active)
            if active:
                duration = self.dialog.quality[node].video_seconds
                if mode == _TIME and duration and self.seconds.value() >= duration:
                    member.frame.setText(tr("dupe_ended"))
                else:
                    member.frame.setText(tr("preview_reading"))
                    self.targets.append((member, node))
        if self.targets:
            self.timer.start()

    def _start(self) -> None:
        if self.worker or not self.targets or not self.dialog.group.isValid():
            return
        nodes = [node for _, node in self.targets]
        self.worker = _Frames(self, nodes, self.mode.currentIndex(), self.offset_ms())
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _finished(self) -> None:
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if worker.cancel.is_set():
            if not self.timer.isActive():
                self._start()
            return
        for (member, node), image in zip(self.targets, worker.images, strict=True):
            if member.index().data(NODE_ROLE) is node:
                if image.isNull():
                    member.frame.setText(tr("dupe_no_frame"))
                else:
                    member.picture = QPixmap.fromImage(image)
                    member.zoom(self.dialog.zoom.value())

    def stop(self, *, wait: bool) -> None:
        self.timer.stop()
        self.targets = []
        if self.worker:
            self.worker.cancel.set()
            if wait:
                self.worker.wait()
