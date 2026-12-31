"""The optional preview under Details: a picture, the beginning of a text or an archive's members."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSettings, QSignalBlocker, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QComboBox, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from je_file_tree.archive_formats import rar_members, seven_zip_members
from je_file_tree.core.archives import ArchiveCancelledError, zip_members
from je_file_tree.core.formatting import AUTO_UNIT, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.preview import (
    ARCHIVE, BINARY, IMAGE, TEXT, Preview, PreviewError, read_match_preview, read_preview,
)
from je_file_tree.core.text_encoding import ENCODINGS
from je_file_tree.gui.dialog_cards import DialogCheckBox
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.preview_lines import PreviewLines, PreviewQuery
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.scrolling_page import reveal_control

PREVIEW_KEY = "details_preview"
_READERS = {".zip": zip_members, ".7z": seven_zip_members, ".rar": rar_members}
_PICTURE = QSize(480, 300)
_ALLOCATION_MIB = 128
_DELAY_MS = 250


def decode_picture(data: bytes) -> QImage:
    """Decode a picture no larger than the pane needs, within a memory limit; raises when it cannot be."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAllocationLimit(_ALLOCATION_MIB)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and (size.width() > _PICTURE.width() or size.height() > _PICTURE.height()):
        reader.setScaledSize(size.scaled(_PICTURE, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise PreviewError(reader.errorString())
    return image


class PreviewWorker(QThread):
    """Read and decode one preview off the GUI thread."""

    ready = Signal(object, object)
    failed = Signal()

    def __init__(self, node: Node, parent: QWidget, *, encoding: str = "utf-8",
                 excerpt: PreviewQuery | None = None) -> None:
        super().__init__(parent)
        self.encoding = encoding
        self.excerpt = excerpt
        self.captured = replace(node, name=node.path, parent=None)
        self.cancel = threading.Event()

    def run(self) -> None:
        """Emit the preview and its decoded picture, or that there is none."""
        try:
            query = self.excerpt
            if query is not None and query.first_line is not None:
                preview = read_match_preview(self.captured, query.text, query.first_line, self.cancel,
                                             encoding=query.encoding)
            else:
                preview = read_preview(self.captured, _READERS, self.cancel, encoding=self.encoding)
            image = decode_picture(preview.data) if preview.kind == IMAGE else None
        except ArchiveCancelledError:
            return
        except (OSError, ValueError, ImportError):
            if not self.cancel.is_set():
                self.failed.emit()
            return
        if not self.cancel.is_set():
            self.ready.emit(preview, image)


class FittedPicture(QLabel):
    """A picture shrunk to the width there is and never enlarged, so it cannot push the text beside it out."""

    def __init__(self) -> None:
        super().__init__()
        self._whole = QPixmap()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setPixmap(self, pixmap: QPixmap) -> None:  # noqa: N802 - Qt's name
        """Qt: show ``pixmap``, no wider than the label."""
        self._whole = pixmap
        self._fit()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: fit the picture to the new width."""
        super().resizeEvent(event)
        if not self._whole.isNull() and not self.pixmap().isNull():
            self._fit()

    def _fit(self) -> None:
        width = min(self._whole.width(), max(1, self.width()))
        if self.pixmap().width() != width or self.pixmap().isNull():
            super().setPixmap(self._whole if width == self._whole.width() else
                              self._whole.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation))


class PreviewPane(QWidget):
    """Reads nothing until it is turned on; then one selected file at a time, after a short pause."""

    def __init__(self, settings: QSettings | None = None, parent: QWidget | None = None, *,
                 picture: QLabel | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.unit = AUTO_UNIT
        self._node: Node | None = None
        self._active = False
        self.query_for: Callable[[Node], PreviewQuery | None] | None = None
        self._manual = False
        self._retrying = False
        self._deferred_head = False
        self._preview: Preview | None = None
        self._excerpt: PreviewQuery | None = None
        self._status = "preview_none"
        self._current: PreviewWorker | None = None
        self._running: set[PreviewWorker] = set()
        self.enabled = DialogCheckBox(tr("preview_show"))
        self.enabled.setChecked(settings is not None and settings.value(PREVIEW_KEY, False, type=bool))
        self.enabled.toggled.connect(self._toggled)
        self.encoding = QComboBox()
        self.encoding.setMinimumContentsLength(4)
        self.encoding.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for code in ENCODINGS:
            if code != "auto":
                self.encoding.addItem("", code)
        self.encoding.currentIndexChanged.connect(self._retry)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setProperty("role", "caption")
        self.picture = picture if picture is not None else FittedPicture()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(140)
        self.lines = PreviewLines(self.text)
        self.jump = QPushButton()
        self.jump.clicked.connect(self._toggle_excerpt)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.enabled, self.status, self.encoding, self.lines, self.jump, self.picture, self.text):
            layout.addWidget(widget)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DELAY_MS)
        self._timer.timeout.connect(self._start)
        self.retranslate()
        self._show()

    def set_node(self, node: Node | None, *, active: bool) -> None:
        """Follow the selection; ``active`` is whether the pane is on screen with a finished scan."""
        self.stop()
        self._retrying = False
        if node is not self._node:
            self._manual = False
        self._node, self._active, self._preview = node, active, None
        self._excerpt = None
        self._status = "preview_none"
        self.picture.clear()
        self._show()
        if active and self.enabled.isChecked() and self._previewable():
            if not self._manual:
                with QSignalBlocker(self.encoding):
                    self.encoding.setCurrentIndex(max(0, self.encoding.findData(self._query().encoding)))
            self._status = "preview_reading"
            self._show()
            self._timer.start()

    def _query(self) -> PreviewQuery:
        if self.query_for and self._node is not None:
            hint = self.query_for(self._node)
            if hint is not None:
                return hint
        return PreviewQuery()

    def focus_match(self) -> None:
        """Focus the relevant control when the user explicitly asks for a result's details."""
        target = self.enabled
        if self.lines.shows_first_hit:
            target = self.text
        elif not self.jump.isHidden():
            target = self.jump
        target.setFocus()
        QTimer.singleShot(0, self, self._reveal_match)

    def _reveal_match(self) -> None:
        """Expose the result through both scroll areas while the user is still here."""
        if not self.isVisible() or self.window().focusWidget() not in (self.enabled, self.jump, self.text):
            return
        if not self._active or self._query().first_line is None:
            return
        if self.lines.shows_first_hit:
            reveal_control(self.text.viewport())  # expose context on both sides of the cursor
        elif not self.jump.isHidden():
            reveal_control(self.jump)
        elif not self.lines.isHidden():
            reveal_control(self.lines)
        else:
            reveal_control(self.enabled)

    def refresh_search(self) -> None:
        """A new search may include an already selected file. Never start a hidden or disabled read."""
        if not self._active or self._node is None:
            return
        query = self._query()
        if self._excerpt is not None and self._excerpt != query:
            self._return_to_start()
            return
        encoding = "utf-8" if query.encoding == "auto" else query.encoding
        reading = self._timer.isActive() or self._current is not None
        switch = (bool(query.text) and not self._manual and self.enabled.isChecked()
                  and (reading or not self.encoding.isHidden()) and self.encoding.currentData() != encoding)
        if switch and self.isVisible():
            self.set_node(self._node, active=True)
        else:
            # A later search may switch back to the current encoding before the tab is shown.
            # Keep any missing head queued if an obsolete excerpt has already been dropped.
            if self._preview is not None or reading:
                self._deferred_head = switch
            self._show()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt's name
        """Recheck the same selection with the latest query when returning to a hidden tab."""
        super().showEvent(event)
        if self._deferred_head:
            self.set_node(self._node, active=self._active)

    def _return_to_start(self) -> None:
        if self.isVisible():
            self.set_node(self._node, active=self._active)
        else:
            self.stop()
            self._preview = self._excerpt = None
            self._deferred_head = True
            self._status = "preview_none"
            self._show()

    def _toggle_excerpt(self) -> None:
        """Only an explicit click may read beyond the regular preview limit."""
        if self.jump.isHidden() or not self._active or not self.enabled.isChecked():
            return
        if self._excerpt is not None:
            self._return_to_start()
            return
        query = self._query()
        if not query.text or query.first_line is None or not self._previewable():
            return
        self.stop()
        self._excerpt = query
        self._preview, self._status = None, "preview_reading"
        self._show()
        self._start()

    def _previewable(self) -> bool:
        node = self._node
        return (node is not None and not node.is_dir and not node.is_link and node.error is None
                and node.snapshot is not None and node.path is not None)

    def _toggled(self, enabled: bool) -> None:
        if self._settings is not None:
            self._settings.setValue(PREVIEW_KEY, enabled)
        self.set_node(self._node, active=self._active)

    def _retry(self) -> None:
        """Keep the selector usable during a retry. Recheck the recorded file on every new read."""
        if self.encoding.isHidden() or not self._active or not self.enabled.isChecked():
            return
        self.stop()
        self._manual = self._retrying = True
        self._preview, self._status = None, "preview_reading"
        self._show()
        self._timer.start()

    def _start(self) -> None:
        if self._node is None or not self._active or not self.enabled.isChecked() or not self._previewable():
            return
        worker = PreviewWorker(self._node, self, encoding=self.encoding.currentData(), excerpt=self._excerpt)
        worker.ready.connect(lambda preview, image: self._ready(worker, preview, image))
        worker.failed.connect(lambda: self._failed(worker))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._current = worker
        self._running.add(worker)
        worker.start()

    def _ready(self, worker: PreviewWorker, preview: Preview, image: QImage | None) -> None:
        if worker is not self._current:
            return
        if worker.excerpt is not None and worker.excerpt != self._query():
            self._return_to_start()
            return
        self._retrying = False
        self._current, self._preview = None, preview
        if image is not None:
            self.picture.setPixmap(QPixmap.fromImage(image))
        self._status = ("preview_excerpt" if worker.excerpt is not None else
                        "preview_try_encoding" if preview.kind == BINARY and preview.signature is None else
                        "preview_binary" if preview.kind == BINARY else
                        "preview_more" if preview.more else "preview_whole")
        self._show()
        if self._query().first_line is not None:
            QTimer.singleShot(0, self, self._reveal_match)

    def _failed(self, worker: PreviewWorker) -> None:
        if worker is self._current:
            self._current = None
            self._retrying = False
            self._status = "preview_failed"
            self._show()

    def _show(self) -> None:
        on, preview = self.enabled.isChecked(), self._preview
        self.status.setVisible(on)
        message = tr(self._status)
        if preview is not None and preview.signature is not None:
            code = tr("contents_encoding_" + preview.signature.replace("-", "_"))
            message = f"{code} (BOM) · {message}"
        self.status.setText(message)
        can_switch = preview is not None and preview.kind in (TEXT, BINARY) and preview.signature is None
        self.encoding.setVisible(on and self._excerpt is None and (self._retrying or can_switch))
        self.picture.setVisible(on and preview is not None and preview.kind == IMAGE)
        body = ""
        if preview is not None and preview.kind == ARCHIVE:
            body = "\n".join(f"{format_size(size, self.unit):>12}  {path}" for path, size in preview.lines)
        elif preview is not None:
            body = preview.text
        self.text.setVisible(on and bool(body))
        query = self._query() if self._active else PreviewQuery()
        term = query.text if on and preview is not None and preview.kind == TEXT else ""
        first = query.first_line if not on or (preview is not None and preview.kind in (TEXT, BINARY)) else None
        self.lines.display(body if on else "", term, first_line=first,
                           start_line=preview.start_line if preview is not None else 1)
        focused = self._excerpt is not None
        self.jump.setText(tr("preview_beginning" if focused else "preview_jump"))
        self.jump.setToolTip(tr("preview_beginning_tip" if focused else "preview_jump_tip"))
        self.jump.setVisible(on and (focused or bool(first and query.text and not self.lines.shows_first_hit)))

    def retranslate(self) -> None:
        """Re-read the texts, keeping what is shown."""
        self.enabled.setText(tr("preview_show"))
        self.enabled.setToolTip(tr("preview_show_tip"))
        self.encoding.setAccessibleName(tr("preview_encoding"))
        self.encoding.setToolTip(tr("preview_encoding_tip"))
        for index in range(self.encoding.count()):
            self.encoding.setItemText(index, tr("contents_encoding_" + self.encoding.itemData(index).replace("-", "_")))
        self.lines.retranslate()
        self.text.setAccessibleName(tr("preview_show"))
        self.picture.setAccessibleName(tr("preview_show"))
        self._show()

    def stop(self, *, wait: bool = False) -> None:
        """Drop the pending or running read; ``wait`` joins its thread."""
        self._timer.stop()
        self._deferred_head = False
        self._current = None
        for worker in list(self._running):
            worker.cancel.set()
            if wait:
                wait_for(worker)
