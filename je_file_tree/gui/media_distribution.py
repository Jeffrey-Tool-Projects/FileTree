"""An opt-in, cancellable view of picture and video resolution and file-size distributions."""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QBuffer, QIODevice, Qt, Signal, QThread
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QAbstractItemView, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QTableView, QTabWidget, QWidget,
)

from je_file_tree.core.formatting import format_count, format_share, format_size
from je_file_tree.core.media_distribution import (
    MAX_FILES, MAX_RESOLUTIONS, SIZE_LIMITS, MediaBucket, MediaDistribution, media_distribution,
)
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import DialogCards, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog, after_threads, queue_worker


def picture_dimensions(data: bytes) -> tuple[int, int]:
    """Ask the same Qt reader as Preview for the encoded size without requesting decoded pixels."""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    return size.width(), size.height()


class MediaWorker(QThread):
    progress = Signal(int, int)

    def __init__(self, root: Node, parent: QWidget) -> None:
        super().__init__(parent)
        self.root = root
        self.cancel = threading.Event()
        self.result: MediaDistribution | None = None
        self._next = 0.0

    def run(self) -> None:
        self.result = media_distribution(self.root, picture_dimensions, self.cancel, self._progress)

    def _progress(self, read: int, skipped: int) -> None:
        now = time.monotonic()
        if not self.cancel.is_set() and now >= self._next:
            self._next = now + .2
            self.progress.emit(read, skipped)


class DistributionModel(_TableModel[MediaBucket]):
    def __init__(self, title: str, unit: str, parent: QWidget):
        self.title = title
        self.total = 0
        super().__init__(parent)
        self.unit = unit

    @staticmethod
    def _label(row: MediaBucket) -> str:
        value = row.value
        if isinstance(value, tuple):
            return f"{value[0]} × {value[1]}"
        low = 0 if not value else SIZE_LIMITS[value - 1]
        if value == len(SIZE_LIMITS):
            return f"≥ {format_size(low)}"
        return f"{format_size(low)} – < {format_size(SIZE_LIMITS[value])}"

    def _share(self, row: MediaBucket) -> float:
        return row.size / self.total if self.total else 0.0

    def build_columns(self) -> tuple[Column[MediaBucket], ...]:
        return (Column("column_type", lambda row: tr("category_" + row.kind), lambda row: row.kind),
                Column(self.title, self._label, lambda row: row.value),
                Column("column_files", lambda row: format_count(row.count), lambda row: row.count, numeric=True),
                Column("column_size", lambda row: format_size(row.size, self.unit), lambda row: row.size, numeric=True),
                Column("column_share_total", lambda row: format_share(self._share(row)), self._share, numeric=True))


class MediaDialog(WorkerDialog):
    """The dialog owns its source reader until a nonblocking join. Opening it never reads any files."""

    def __init__(self, root: Node, unit: str, *, partial: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_media_distribution"))
        fit_window(self, 880, 560)
        self.root, self.unit, self.partial = root, unit, partial
        self._closed = False
        self.worker: MediaWorker | None = None
        self.tabs = QTabWidget()
        self.resolutions = self._tab("distribution_resolution")
        self.sizes = self._tab("distribution_band")
        self.status = QLabel()
        self.status.setWordWrap(True)
        hint = QLabel(tr("distribution_hint"))
        hint.setWordWrap(True)
        self.read = QPushButton(tr("distribution_start"))
        self.read.setAutoDefault(False)
        self.read.clicked.connect(self._start)
        self.stop = QPushButton(tr("action_stop"))
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self._stop)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.read)
        row.addWidget(self.stop)
        row.addWidget(close, 1)
        layout = dialog_body(self)
        layout.addWidget(hint)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.status)
        layout.addLayout(row)

    def _tab(self, key: str) -> DistributionModel:
        model = DistributionModel(key, self.unit, self)
        table = QTableView()
        table.setModel(model)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSortingEnabled(True)
        table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((140, 240, 105, 150, 120)):
            table.setColumnWidth(column, text_scaled(width))
        install_copy(table)
        cards = DialogCards(table, key, "video", (0, 1), (2, 3, 4))
        cards.tiles.setAccessibleName(tr(key))
        self.tabs.addTab(cards, tr(key))
        return model

    def _start(self) -> None:
        if self.worker is not None or self._closed:
            return
        self.read.setEnabled(False)
        self.stop.setEnabled(True)
        self.status.setText(tr("media_running", read="0", skipped="0"))
        for model in (self.resolutions, self.sizes):
            model.set_rows(())
        worker = self.worker = MediaWorker(self.root, self)
        worker.progress.connect(self._progress)
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._finish(worker), self))
        queue_worker(worker, lambda: not self._closed and not worker.cancel.is_set(), self,
                     discarded=lambda: self._finish(worker))

    def _progress(self, read: int, skipped: int) -> None:
        if not self._closed and self.worker is not None and not self.worker.cancel.is_set():
            self.status.setText(tr("media_running", read=format_count(read), skipped=format_count(skipped)))

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.cancel.set()
            self.stop.setEnabled(False)

    def _finish(self, worker: MediaWorker) -> None:
        worker.deleteLater()
        self.worker = None
        if self._closed:
            return
        self.read.setEnabled(True)
        self.stop.setEnabled(False)
        result = worker.result
        if worker.cancel.is_set():
            self.status.setText(tr("namespace_reason_cancelled"))
            return
        if result is None:
            self.status.setText(tr("distribution_failed"))
            return
        total = sum(row.size for row in result.sizes)
        self.resolutions.total = self.sizes.total = total
        self.resolutions.set_rows(result.resolutions)
        self.sizes.set_rows(result.sizes)
        text = [tr("distribution_summary", read=format_count(result.read), size=format_size(total, self.unit),
                   skipped=format_count(result.skipped))]
        if result.limited:
            text.append(tr("distribution_limit", count=format_count(MAX_FILES)))
        if result.truncated:
            text.append(tr("search_limited", shown=format_count(MAX_RESOLUTIONS)))
        if self.partial:
            text.append(tr("special_partial"))
        self.status.setText(" ".join(text))

    def shutdown(self, *, wait: bool = True) -> None:
        self._closed = True
        self._stop()
        if wait and self.worker is not None:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        if not self.defer_done(result):
            self.shutdown()
            super().done(result)
