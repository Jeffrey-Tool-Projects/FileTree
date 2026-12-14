"""An opt-in, cancellable view of picture and video resolution and file-size distributions."""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QBuffer, QIODevice, Qt, Signal, QThread
from PySide6.QtGui import QImageReader, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialogButtonBox, QLabel, QPushButton, QTableView, QTabWidget, QWidget,
)

from je_file_tree.core.formatting import format_count, format_share, format_size, format_time
from je_file_tree.core.media_distribution import (
    MAX_FILES, MAX_RESOLUTIONS, SIZE_LIMITS, MediaBucket, MediaDistribution, MediaFile, media_distribution,
)
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import DialogCards, DialogRow, dialog_body
from je_file_tree.gui.elided_label import ElidedLabel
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


class MediaFilesModel(_TableModel[MediaFile]):
    """Keep the original scanned node attached to the row through every sort."""

    def build_columns(self) -> tuple[Column[MediaFile], ...]:
        return (
            Column("column_name", lambda f: f.node.name, lambda f: f.node.name.casefold()),
            Column("column_size", lambda f: format_size(f.node.size, self.unit), lambda f: f.node.size, numeric=True),
            Column("distribution_resolution", lambda f: f"{f.resolution[0]} × {f.resolution[1]}",
                   lambda f: f.resolution),
            Column("column_modified", lambda f: format_time(f.node.modified), lambda f: f.node.modified),
            Column("column_path", lambda f: f.node.path or "", lambda f: f.node.path or "", tip=lambda f: f.node.path),
        )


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
        self.requested_trash: list[Node] = []
        self.details = QPushButton(tr("distribution_files"))
        self.details.setEnabled(False)
        self.details.clicked.connect(self._open_files)
        self.tabs.currentChanged.connect(self._update_details)
        self.details.setAutoDefault(False)
        self.back = QPushButton(tr("distribution_back"))
        self.back.setAutoDefault(False)
        self.back.clicked.connect(self._back)
        self.trash = QPushButton(tr("action_trash"))
        self.trash.setAutoDefault(False)
        self.trash.setEnabled(False)
        self.trash.clicked.connect(self._request_trash)
        self._build_file_table()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.hint = QLabel(tr("distribution_hint"))
        self.hint.setWordWrap(True)
        self.path = ElidedLabel()
        self.path.hide()
        self.selection = QLabel()
        self.selection.setWordWrap(True)
        self.read = QPushButton(tr("distribution_start"))
        self.read.setAutoDefault(False)
        self.read.clicked.connect(self._start)
        self.stop = QPushButton(tr("action_stop"))
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self._stop)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout = dialog_body(self)
        layout.addWidget(self.hint)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.file_table, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.path)
        layout.addWidget(self.selection)
        layout.addWidget(DialogRow(self.read, self.stop, self.details, self.back, self.trash, close, stretch=5))
        self._show_details(False)

    def _build_file_table(self) -> None:
        self.files = MediaFilesModel(self)
        self.files.unit = self.unit
        self.file_table = QTableView()
        self.file_table.setAccessibleName(tr("distribution_files"))
        self.file_table.setModel(self.files)
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_table.setSortingEnabled(True)
        self.file_table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((220, 110, 130, 160, 420)):
            self.file_table.setColumnWidth(column, text_scaled(width))
        install_copy(self.file_table)
        self.file_table.selectionModel().selectionChanged.connect(self._selection_changed)
        delete = QShortcut(QKeySequence.StandardKey.Delete, self.file_table)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self.trash.click)

    def _tab(self, key: str) -> DistributionModel:
        model = DistributionModel(key, self.unit, self)
        table = QTableView()
        table.setModel(model)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSortingEnabled(True)
        table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        for column, width in enumerate((140, 240, 105, 150, 120)):
            table.setColumnWidth(column, text_scaled(width))
        install_copy(table)
        cards = DialogCards(table, key, "video", (0, 1), (2, 3, 4))
        cards.tiles.setAccessibleName(tr(key))
        table.selectionModel().selectionChanged.connect(self._update_details)
        table.activated.connect(self._open_files)
        self.tabs.addTab(cards, tr(key))
        return model

    def _show_details(self, visible: bool) -> None:
        for widget in (self.tabs, self.status, self.details, self.read, self.stop):
            widget.setVisible(not visible)
        for widget in (self.file_table, self.selection, self.back, self.trash):
            widget.setVisible(visible)

    def _update_details(self) -> None:
        table = self.tabs.currentWidget().table
        self.details.setEnabled(self.worker is None and table.selectionModel().hasSelection())

    def _open_files(self) -> None:
        table = self.tabs.currentWidget().table
        indexes = table.selectionModel().selectedIndexes()
        if self.worker is not None or not indexes:
            return
        bucket = table.model().row_at(indexes[0].row())
        label = f"{tr('category_' + bucket.kind)} · {DistributionModel._label(bucket)}"
        self.hint.setText(tr("details_bucket", label=label,
                             count=format_count(bucket.count), size=format_size(bucket.size, self.unit)))
        self.files.set_rows(bucket.files)
        self._show_details(True)
        self._selection_changed()
        self.file_table.setFocus()

    def _back(self) -> None:
        self.files.set_rows(())
        self.path.hide()
        self.trash.setEnabled(False)
        self.hint.setText(tr("distribution_hint"))
        self._show_details(False)
        self.tabs.currentWidget().table.setFocus()

    def _selected_files(self) -> list[MediaFile]:
        return [self.files.row_at(index.row()) for index in self.file_table.selectionModel().selectedRows()]

    def _selection_changed(self) -> None:
        entries = self._selected_files()
        self.trash.setEnabled(bool(entries) and self.root.path is not None)
        self.path.setVisible(len(entries) == 1)
        if len(entries) == 1:
            entry = entries[0]
            self.path.setText(entry.node.path or entry.node.name)
            width, height = entry.resolution
            self.selection.setText(f"{width} × {height} · {format_size(entry.node.size, self.unit)}"
                                   f" · {format_time(entry.node.modified)}")
        else:
            total = sum(entry.node.size for entry in entries)
            self.selection.setText(tr("status_selected_many", count=format_count(len(entries)),
                                      size=format_size(total, self.unit)))

    def _request_trash(self) -> None:
        if self._closed or self.worker is not None or self.file_table.isHidden() or self.root.path is None:
            return
        self.requested_trash = [entry.node for entry in self._selected_files()]
        if self.requested_trash:
            self.accept()

    def _start(self) -> None:
        if self.worker is not None or self._closed:
            return
        self.details.setEnabled(False)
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
