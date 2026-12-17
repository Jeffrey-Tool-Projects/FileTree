"""One explicit media preview per request, bound to the current selection and snapshot."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel, QWidget

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_distribution import MediaFile
from je_file_tree.core.media_info import VIDEO
from je_file_tree.core.preview import IMAGE, read_preview
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.preview_pane import decode_picture
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.worker_lifecycle import after_threads, queue_worker


class _Thumbnail(QThread):
    def __init__(self, entry: MediaFile, parent: QWidget) -> None:
        super().__init__(parent)
        self.entry = entry
        self.cancel = threading.Event()
        self.image: QImage | None = None

    def run(self) -> None:
        try:
            if self.entry.kind == VIDEO:
                from je_file_tree.duplicate_video import video_thumbnail  # noqa: PLC0415 - optional video decoder

                data = video_thumbnail(self.entry.node, self.cancel)
            else:
                preview = read_preview(self.entry.node, {}, self.cancel)
                data = preview.data if preview.kind == IMAGE else None
            if data and not self.cancel.is_set():
                self.image = decode_picture(data)
        except (OSError, ValueError, ImportError, ArchiveCancelledError):
            self.image = None


class MediaPreview(QLabel):
    """Ignore late thumbnails after navigation, re-filtering or closing the media survey."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAccessibleName(tr("preview_show"))
        self._current: _Thumbnail | None = None
        self.hide()

    def request(self, entry: MediaFile) -> None:
        """Start a bounded read after earlier requests have exited."""
        self.stop()
        self.setText(tr("preview_reading"))
        self.show()
        pending = tuple(self.findChildren(_Thumbnail))
        worker = self._current = _Thumbnail(entry, self)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._finish(worker), self))
        queue_worker(worker, lambda: worker is self._current, self,
                     discarded=worker.deleteLater, readers=pending)

    def _finish(self, worker: _Thumbnail) -> None:
        worker.deleteLater()
        if worker is not self._current:
            return
        self._current = None
        if worker.image is not None:
            self.setPixmap(QPixmap.fromImage(worker.image))
        else:
            self.setText(tr("media_survey_no_video_preview" if worker.entry.kind == VIDEO else "preview_failed"))

    def stop(self, *, wait: bool = False) -> None:
        """Cancel the active preview and hide the image immediately."""
        if self._current is not None:
            self._current.cancel.set()
            self._current = None
        self.clear()
        self.hide()
        if wait:
            for worker in self.findChildren(_Thumbnail):
                wait_for(worker)
