"""See what is in a drive's Recycle Bin or Trash: what was deleted, from where, how big and when.

Listing reads only the receipts, on a worker (``core.trash_items``). *Put back* restores the selected items to
where they were deleted from, after a question (``gui/put_back.py``); *Open the Recycle Bin* opens the system's
own window for whatever that refuses, and *Empty* stays in *Recycle Bins*.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QTableView, QVBoxLayout, QWidget,
)

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.bin_restore import available
from je_file_tree.core.formatting import format_count, format_size, format_time
from je_file_tree.core.trash_items import TrashItem, TrashListing, list_trash
from je_file_tree.gui import file_actions
from je_file_tree.gui.cards import CardSwitch, Tile
from je_file_tree.gui.entry_tiles import category_kind
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.put_back import PutBack, PutBackHost
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, Column, TableProxy, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.window_fit import fit_window


class TrashItemsModel(_TableModel[TrashItem]):
    """One row per deleted item."""

    def build_columns(self) -> Sequence[Column[TrashItem]]:
        """Name, original folder, size, deleted."""
        return (
            Column("column_name", lambda row: row.name, lambda row: row.name.casefold()),
            Column("trash_original", lambda row: _folder(row) or tr("size_unknown"), _folder),
            Column("column_size", self._size, lambda row: -1 if row.size is None else row.size, numeric=True),
            Column("trash_deleted", lambda row: format_time(row.deleted) if row.deleted else tr("size_unknown"),
                   lambda row: row.deleted or 0.0),
        )

    def extra_data(self, row: TrashItem, role: int) -> Any:
        """The original path as the tooltip."""
        return row.original or row.name if role == Qt.ItemDataRole.ToolTipRole else None

    def tile(self, row: TrashItem) -> Tile:
        """The item's kind icon, its name, where it came from, its size and when it was deleted."""
        name, tint = category_kind(category_of(extension_of(row.name)))
        when = format_time(row.deleted) if row.deleted else ""
        parts = (self._size(row), _folder(row), when)
        return Tile(name, tint, row.name, " · ".join(part for part in parts if part))

    def _size(self, row: TrashItem) -> str:
        return tr("size_unknown") if row.size is None else format_size(row.size, self.unit)


class TrashItemsWorker(QThread):
    """List one bin away from the window; a stopped listing says nothing."""

    ready = Signal(object)

    def __init__(self, root: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.root, self.cancel = root, threading.Event()

    def run(self) -> None:
        """Read the receipts (``core.trash_items.list_trash``)."""
        listing = list_trash(self.root, cancel=self.cancel)
        if not self.cancel.is_set():
            self.ready.emit(listing)


class TrashContentsDialog(QDialog):
    """The items of one drive's bin, as cards or a table; it opens beside the window.

    With a ``host`` the selected items can be put back; without one, or where the system keeps no receipts that
    can be read (macOS), it only lists.
    """

    restored = Signal(object)  # the folders something came back into

    def __init__(self, roots: Sequence[str], current: str | None, unit: str, parent: QWidget | None = None, *,
                 host: PutBackHost | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("trash_view_title"))
        fit_window(self, 1100, 640)
        self._worker: TrashItemsWorker | None = None
        self._running: set[TrashItemsWorker] = set()
        self._listing = TrashListing((), True)
        self._note = ""  # what the last restore did, kept above the new list
        self.put_back = PutBack(host, self) if host is not None and available() else None
        self.model = TrashItemsModel(self)
        self.model.unit = unit
        self.proxy = TableProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.drive = QComboBox()
        for root in roots:
            self.drive.addItem(root, root)
        if current is not None and self.drive.findData(current) >= 0:
            self.drive.setCurrentIndex(self.drive.findData(current))
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText(tr("trash_view_filter"))
        self.filter.textChanged.connect(self.proxy.setFilterFixedString)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.view = self._table()
        self.cards = CardSwitch(self.view, "trash_items")
        self._layout()
        self.drive.currentIndexChanged.connect(lambda _index: self._other_drive())
        self.refresh()

    def _table(self) -> QTableView:
        view = QTableView()
        view.setModel(self.proxy)
        view.setSortingEnabled(True)
        view.sortByColumn(3, Qt.SortOrder.DescendingOrder)  # the latest deletions first
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.verticalHeader().setVisible(False)
        view.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 260), (2, 100), (3, 150)):
            view.setColumnWidth(column, text_scaled(width))
        install_copy(view)
        return view

    def _layout(self) -> None:
        self.refresh_button = refresh = QPushButton(tr("trash_view_refresh"))
        system = QPushButton(tr("trash_view_open_system"))
        refresh.clicked.connect(self._other_drive)
        system.clicked.connect(file_actions.open_system_trash)
        system.setToolTip(tr("trash_view_open_system_tip"))
        bar = QHBoxLayout()
        bar.addWidget(QLabel(tr("trash_view_drive")))
        bar.addWidget(self.drive)
        bar.addWidget(self.filter, 1)
        bar.addWidget(refresh)
        bar.addWidget(system)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.status)
        layout.addWidget(self.cards, 1)
        self.put_back_button, self.stop_button = QPushButton(tr("put_back_button")), QPushButton(tr("action_stop"))
        self.put_back_button.setToolTip(tr("put_back_tip"))
        actions = QHBoxLayout()
        for button in (self.put_back_button, self.stop_button):
            button.setAutoDefault(False)  # Enter in the filter must not start a restore
            button.setVisible(self.put_back is not None)
            actions.addWidget(button)
        actions.addWidget(close, 1)
        layout.addLayout(actions)
        if self.put_back is not None:
            self.put_back_button.clicked.connect(lambda: self.put_back.start(self.selected()))
            self.stop_button.clicked.connect(self.put_back.stop)
            self.put_back.changed.connect(self._put_back_changed)
            self.put_back.finished.connect(self._put_back_finished)
            self.view.selectionModel().selectionChanged.connect(lambda *_changed: self._buttons())
            self.model.modelReset.connect(self._buttons)
            self._buttons()

    def selected(self) -> list[TrashItem]:
        """The selected items, in the order the list shows them."""
        rows = sorted({index.row() for index in self.view.selectionModel().selectedIndexes()})
        items = (self.model.row_at(self.proxy.mapToSource(self.proxy.index(row, 0)).row()) for row in rows)
        return [item for item in items if item is not None]

    def pending_source_workers(self) -> tuple[QThread, ...]:
        """The owning window's readers, stopped: a restore waits for them (``worker_lifecycle.queue_worker``)."""
        provider = getattr(self.parent(), "pending_source_workers", None)
        return () if provider is None else provider()

    def _buttons(self) -> None:
        busy = self.put_back is not None and self.put_back.busy
        self.put_back_button.setEnabled(not busy and self._worker is None and self.view.selectionModel().hasSelection())
        self.stop_button.setEnabled(busy)
        for widget in (self.cards, self.drive, self.filter, self.refresh_button):
            widget.setEnabled(not busy)

    def _put_back_changed(self, text: str) -> None:
        """Say what is going on; an unwanted or ended restore leaves the list as it was, or its result."""
        self._buttons()
        if text:
            self._note = "" if self.put_back.busy else text
            self.status.setText(text)
        else:
            self._summary()

    def _put_back_finished(self, folders: list[str]) -> None:
        self.refresh()
        self.restored.emit(folders)

    def _other_drive(self) -> None:
        self._note = ""
        self.refresh()

    def refresh(self) -> None:
        """List the chosen drive's bin again (a listing still running is dropped)."""
        self._stop()
        root = self.drive.currentData()
        if not isinstance(root, str):
            return
        self.status.setText(tr("trash_view_reading", drive=root))
        worker = TrashItemsWorker(root, self)
        worker.ready.connect(lambda listing: worker is self._worker and self._show(listing))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        self._running.add(worker)
        self._buttons()
        worker.start()

    def _show(self, listing: TrashListing) -> None:
        self._worker, self._listing = None, listing
        self.model.set_rows(list(listing.items))
        self._summary()

    def _summary(self) -> None:
        listing, root = self._listing, self.drive.currentData()
        known = sum(item.size for item in listing.items if item.size is not None)
        parts = [self._note] if self._note else []
        parts.append(tr("trash_view_count", drive=root, count=format_count(len(listing.items)),
                        size=format_size(known, self.model.unit)))
        if listing.orphans:
            parts.append(tr("trash_view_orphans", count=format_count(listing.orphans)))
        if not listing.complete:
            parts.append(tr("trash_view_incomplete", reason=listing.error))
        self.status.setText(" ".join(parts))

    def _stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel.set()
        self._worker = None

    def shutdown(self, *, wait: bool = True) -> None:
        """Stop listing and start no restore; with ``wait``, until the workers have ended."""
        self._stop()
        if self.put_back is not None:
            self.put_back.shutdown(wait=wait)
        for worker in tuple(self._running):
            worker.cancel.set()
            if wait:
                wait_for(worker)

    def done(self, result: int) -> None:
        """Qt: stop listing before closing; an approved restore is shown to its end first."""
        if self.put_back is not None and self.put_back.restoring:
            return
        self.shutdown(wait=False)
        super().done(result)


def _folder(item: TrashItem) -> str:
    """The folder an item was deleted from, written as its receipt wrote it (Windows or POSIX)."""
    original = item.original.rstrip("\\/")
    cut = max(original.rfind("\\"), original.rfind("/"))
    return original[:cut] if cut > 0 else ""
