"""The Programs tab: installed programs and games with their sizes, read-only.

The list comes from the Windows uninstall registrations and recognised Steam/Epic manifests
(``core.programs``). A program whose folder the scan recorded shows the scanned total; any other
installation folder is measured on a worker thread, one folder after another, never following a link.
Uninstalling stays with Windows or the launcher: this tab only opens the fixed Windows settings page.
"""

from __future__ import annotations

from collections.abc import Sequence
import os
import sys
import threading
from typing import Any

from PySide6.QtCore import QModelIndex, QSignalBlocker, QSortFilterProxyModel, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QTableView, QTabWidget, QVBoxLayout, QWidget)

from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.programs import (FolderMeasure, Program, Programs, drive_of, installed_programs,
                                        measurable, measure_folder)
from je_file_tree.gui.cards import CardSwitch, Tile
from je_file_tree.gui.fold_note import FoldNote
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.leftovers import LeftoversPage
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 1
DRIVE_COLUMN = 2
_UNKNOWN_DRIVE = "__unknown__"


def location_key(location: str) -> str:
    """The form two spellings of one installation folder share."""
    return os.path.normcase(os.path.normpath(location)) if location else ""


PROGRAMS_TINT = semantic.DRIVE


class ProgramsModel(_TableModel[Program]):
    """One row per installation; its size comes from the scan, a measurement or the installer, in that order."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.measures: dict[str, FolderMeasure] = {}
        self.waiting: set[str] = set()  # folders still to be measured

    def build_columns(self) -> Sequence[Column[Program]]:
        """Name, best known size, drive and where size comes from, installer estimate, then details."""
        return (Column("program_name", lambda row: row.name, lambda row: row.name.casefold()),
                Column("program_size", self._size_text, self._sort_size, numeric=True),
                Column("program_drive", lambda row: drive_of(row.location) or tr("size_unknown"),
                       lambda row: drive_of(row.location) or "\uffff"),
                Column("program_basis", lambda row: tr("program_basis_" + self.basis(row)), self.basis),
                Column("program_reported", lambda row: _size(row.reported, self.unit),
                       lambda row: row.reported if row.reported is not None else -1, numeric=True),
                Column("program_version", lambda row: row.version, lambda row: row.version),
                Column("program_publisher", lambda row: row.publisher, lambda row: row.publisher),
                Column("program_source", lambda row: tr("program_" + row.source), lambda row: row.source),
                Column("program_location", lambda row: row.location or tr("size_unknown"), lambda row: row.location))

    def size_of(self, row: Program) -> int | None:
        """The scanned total, else the measured one, else what the installer reported, else unknown."""
        if row.node is not None:
            return row.node.size
        measure = self.measures.get(location_key(row.location))
        if measure is not None and (measure.files or measure.complete):
            return measure.size
        return row.reported

    def basis(self, row: Program) -> str:
        """Where ``size_of`` comes from, as a text key suffix."""
        if row.node is not None:
            return "scanned" if row.complete else "scanned_partial"
        key = location_key(row.location)
        measure = self.measures.get(key)
        if measure is not None and (measure.files or measure.complete):
            return "measured" if measure.complete else "measured_partial"
        if key in self.waiting:
            return "measuring"
        return "reported" if row.reported is not None else "unknown"

    def measured(self, key: str, measure: FolderMeasure) -> None:
        """Show one finished measurement in every row installed in that folder."""
        self.measures[key] = measure
        self.waiting.discard(key)
        self.refresh()

    def extra_data(self, row: Program, role: int) -> Any:
        """Expose only an exact nonlinked recorded folder for tree activation; the full path as the tooltip."""
        if role == NODE_ROLE:
            return row.node
        return row.location if role == Qt.ItemDataRole.ToolTipRole else None

    def _size_text(self, row: Program) -> str:
        return _size(self.size_of(row), self.unit)

    def _sort_size(self, row: Program) -> int:
        size = self.size_of(row)
        return -1 if size is None else size

    def tile(self, row: Program) -> Tile:
        """The program, its best known size, its drive and its publisher."""
        parts = (self._size_text(row), drive_of(row.location), row.publisher)
        return Tile("program", QColor(PROGRAMS_TINT), row.name, " · ".join(part for part in parts if part))


def _size(amount: int | None, unit: str) -> str:
    return tr("size_unknown") if amount is None else format_size(amount, unit)


class _ProgramsProxy(QSortFilterProxyModel):
    """Filter installed programs by both selected drive and name text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._drive = ""

    @property
    def drive(self) -> str:
        """Selected drive key (empty for all drives, ``_UNKNOWN_DRIVE`` for unknown locations)."""
        return self._drive

    def set_drive(self, drive: str) -> None:
        """Filter rows to one drive (or all when empty)."""
        if drive != self._drive:
            self._drive = drive
            self.invalidate()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:  # noqa: N802 - Qt's name
        """Qt: keep rows matching both the drive chooser and the name filter."""
        if not super().filterAcceptsRow(source_row, source_parent):
            return False
        if not self._drive:
            return True
        model = self.sourceModel()
        row = model.row_at(source_row) if isinstance(model, ProgramsModel) else None
        if row is None:
            return False
        key = drive_of(row.location) or _UNKNOWN_DRIVE
        return key == self._drive


class ProgramsWorker(QThread):
    """Read registrations and small snapshot-guarded manifests off the GUI thread."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, root: Node, parent: QWidget, *, partial: bool = False, leftovers: bool = True) -> None:
        super().__init__(parent)
        self.root, self.partial, self.cancel = root, partial, threading.Event()
        self.leftovers = leftovers

    def run(self) -> None:
        """Discard canceled inventories and report unexpected OS/metadata failures visibly."""
        try:
            with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
                if not admitted:
                    return
                result = installed_programs(self.root, partial=self.partial, cancel=self.cancel,
                                            leftovers=self.leftovers)
        except (OSError, ValueError) as error:
            if not self.cancel.is_set():
                self.failed.emit(str(error))
            return
        if result is not None and not self.cancel.is_set():
            self.ready.emit(result)


class MeasureWorker(QThread):
    """Measure installation folders one after another; each total is reported as soon as it is known."""

    measured = Signal(str, object)

    def __init__(self, folders: Sequence[tuple[str, str]], parent: QWidget) -> None:
        super().__init__(parent)
        self.folders, self.cancel = list(folders), threading.Event()

    def run(self) -> None:
        """Stop between folders, or inside one between its subfolders, when cancelled."""
        for key, path in self.folders:
            measure = measure_folder(path, cancel=self.cancel)
            if measure is None or self.cancel.is_set():
                return
            self.measured.emit(key, measure)


class ProgramsPanel(QWidget):
    """Read when the tab is first shown; a new scan or a change to the results matches the folders again.

    Two pages: the installed programs, and the possible leftovers of uninstalled ones (``LeftoversPage``),
    both from one reading. ``review_requested`` carries leftover folders the user chose to remove.
    """

    selected = Signal(object)
    history_requested = Signal(object)
    review_requested = Signal(object)
    queue_requested = Signal(object)  # leftover folders for the review queue

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = ProgramsModel(self)
        self.proxy = _ProgramsProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.view = self._build_view()
        self.drive_filter = QComboBox()
        self.drive_filter.currentIndexChanged.connect(self._drive_changed)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.proxy.setFilterFixedString)
        self.leftovers = self._leftovers_page()
        self.status, self.hint = QLabel(), FoldNote()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.refresh_button, self.stop_button, self.os_button = QPushButton(), QPushButton(), QPushButton()
        self.refresh_button.clicked.connect(self.reload)
        self.stop_button.clicked.connect(self.stop)
        self.os_button.clicked.connect(self.open_uninstall_page)
        self.os_button.setVisible(sys.platform == "win32")
        bar = QHBoxLayout()
        bar.addWidget(self.drive_filter)
        bar.addWidget(self.filter, 1)
        for button in (self.refresh_button, self.stop_button, self.os_button):
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.status)
        self.cards = CardSwitch(self.view, "programs")
        self.history_button = QPushButton()
        self.history_button.setEnabled(False)
        self.history_button.clicked.connect(self._history)
        self.view.selectionModel().currentChanged.connect(self._history_state)
        self.model.modelReset.connect(self._history_state)
        self.pages = self._build_pages()
        layout.addWidget(self.pages, 1)
        self._root: Node | None = None
        self._partial = self._active = self._stale = False
        self.imported = False  # the shown results are an opened file list (``csv_import.IMPORTED_READER``)
        self._result: Programs | None = None
        self._failure = ""
        self._reader: ProgramsWorker | None = None
        self._measurer: MeasureWorker | None = None
        self._running: set[QThread] = set()
        self._measure_total = 0
        self.retranslate()

    def _build_pages(self) -> QTabWidget:
        installed = QWidget()
        installed_layout = QVBoxLayout(installed)
        installed_layout.setContentsMargins(0, 0, 0, 0)
        installed_layout.addWidget(self.cards, 1)
        installed_layout.addWidget(self.history_button, 0, Qt.AlignmentFlag.AlignLeft)
        installed_layout.addWidget(self.hint)
        pages = QTabWidget()
        pages.setDocumentMode(True)
        pages.addTab(installed, "")
        pages.addTab(self.leftovers, "")
        pages.currentChanged.connect(self._page_changed)
        return pages

    def _build_view(self) -> QTableView:
        view = QTableView()
        view.setModel(self.proxy)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSortingEnabled(True)
        view.sortByColumn(SIZE_COLUMN, Qt.SortOrder.DescendingOrder)
        view.doubleClicked.connect(self._activate)
        for column, width in enumerate((250, 105, 72, 160, 115, 120, 170, 130, 400)):
            view.setColumnWidth(column, text_scaled(width))
        install_copy(view)
        return view

    def _leftovers_page(self) -> LeftoversPage:
        page = LeftoversPage()
        page.selected.connect(self.selected)
        page.review_requested.connect(self.review_requested)
        page.queue_requested.connect(self.queue_requested)
        self.filter.textChanged.connect(page.proxy.setFilterFixedString)
        return page

    @property
    def busy(self) -> bool:
        """Whether the list is being read or folders are being measured."""
        return self._reader is not None or self._measurer is not None

    def set_root(self, root: Node | None, *, partial: bool = False) -> None:
        """A new scan: match the programs against it the next time the tab is shown."""
        self._root, self._partial = root, partial
        self.refresh()

    def set_active(self, active: bool) -> None:
        """Read on first showing; hiding the tab lets a running measurement go on."""
        self._active = active
        if active and self._stale:
            self._read()

    def refresh(self) -> None:
        """The results changed: match again when shown, keeping folders already measured."""
        self._stop_reader()
        self._stale = True
        if self._active:
            self._read()
        else:
            self.retranslate()

    def reload(self) -> None:
        """Read the list again and measure every unscanned folder afresh."""
        self.stop()
        self.model.measures.clear()
        self._stale = True
        self._read()

    def stop(self, *, wait: bool = False) -> None:
        """Cancel reading and measuring; with ``wait``, until the threads have ended."""
        self._stop_reader()
        if self._measurer is not None:
            self._measurer.cancel.set()
            self._measurer = None
        self.model.waiting.clear()
        if wait:
            for worker in self._running.copy():
                if isinstance(worker, (ProgramsWorker, MeasureWorker)):
                    worker.cancel.set()
                wait_for(worker)
        self.model.refresh()
        self.retranslate()

    def set_unit(self, unit: str = AUTO_UNIT) -> None:
        """Show sizes in ``unit``."""
        self.model.unit = unit
        self.model.refresh()
        self.leftovers.set_unit(unit)
        self.retranslate()

    def show_leftovers(self) -> None:
        """Turn to the possible-leftovers page."""
        self.pages.setCurrentWidget(self.leftovers)

    def open_uninstall_page(self) -> None:
        """Open only the fixed Apps & Features URI; never execute a registry-provided command."""
        if sys.platform == "win32" and not QDesktopServices.openUrl(QUrl("ms-settings:appsfeatures")):
            self.status.setText(tr("program_open_failed"))

    def retranslate(self) -> None:
        """Texts in the current language."""
        self.model.refresh()
        self._update_drives()
        self.drive_filter.setAccessibleName(tr("program_drive"))
        self.filter.setPlaceholderText(tr("program_filter"))
        self.filter.setAccessibleName(tr("program_filter"))
        self.refresh_button.setText(tr("program_refresh"))
        self.stop_button.setText(tr("action_stop"))
        self.os_button.setText(tr("program_uninstall_page"))
        self.history_button.setText(tr("action_history"))
        self.history_button.setToolTip(tr("action_history_tip"))
        self.refresh_button.setEnabled(not self.busy)
        self.stop_button.setEnabled(self.busy)
        self.hint.setText(tr("program_hint"))
        self.status.setText(self._status_text())
        self.pages.setTabText(0, tr("programs_page_installed"))
        self.pages.setTabText(1, tr("programs_page_leftovers"))
        self.leftovers.set_busy(self._reader is not None)
        self._page_changed(self.pages.currentIndex())

    def _page_changed(self, index: int) -> None:
        # The drive chooser and the summary line describe the installed programs only.
        installed = index == 0
        self.drive_filter.setVisible(installed)
        self.status.setVisible(installed)

    def _drive_changed(self, index: int) -> None:
        drive = self.drive_filter.itemData(index)
        self.proxy.set_drive(drive if isinstance(drive, str) else "")

    def _update_drives(self) -> None:
        rows = self.model.rows()
        counts: dict[str, int] = {}
        sizes: dict[str, int] = {}
        for row in rows:
            key = drive_of(row.location) or _UNKNOWN_DRIVE
            counts[key] = counts.get(key, 0) + 1
            size = self.model.size_of(row)
            if size is not None:
                sizes[key] = sizes.get(key, 0) + size
        wanted = self.proxy.drive
        with QSignalBlocker(self.drive_filter):
            self.drive_filter.clear()
            self.drive_filter.addItem(tr("program_drive_all", count=format_count(len(rows))), "")
            for key in sorted(k for k in counts if k != _UNKNOWN_DRIVE):
                size_text = format_size(sizes[key], self.model.unit) if key in sizes else tr("size_unknown")
                self.drive_filter.addItem(
                    tr("program_drive_item", drive=key, count=format_count(counts[key]), size=size_text), key)
            if _UNKNOWN_DRIVE in counts:
                self.drive_filter.addItem(
                    tr("program_drive_unknown", count=format_count(counts[_UNKNOWN_DRIVE])), _UNKNOWN_DRIVE)
            found = self.drive_filter.findData(wanted)
            self.drive_filter.setCurrentIndex(found if found >= 0 else 0)
        if found < 0 and wanted:
            self.proxy.set_drive("")

    def _status_text(self) -> str:
        if self._reader is not None:
            return tr("program_reading")
        if self._failure:
            return tr("program_failed", reason=self._failure)
        if self._result is None:
            return tr("program_unread")
        result = self._result
        text = tr("program_summary", shown=format_count(len(result.rows)), count=format_count(result.count),
                  issues=format_count(result.issues))
        if self._measurer is not None:
            done = self._measure_total - len(self.model.waiting)
            text += "\n" + tr("program_measuring", done=format_count(done), total=format_count(self._measure_total))
        return text

    def _read(self) -> None:
        self._stale = False
        self._failure = ""
        if self._root is None:
            self._result = None
            self.model.set_rows([])
            self.leftovers.show_result(None, None)
            self.retranslate()
            return
        worker = ProgramsWorker(self._root, self, partial=self._partial, leftovers=not self.imported)
        self._reader = worker
        self._running.add(worker)
        worker.ready.connect(lambda result: self._show(worker, result))
        worker.failed.connect(lambda reason: self._failed(worker, reason))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()
        self.retranslate()

    def _stop_reader(self) -> None:
        if self._reader is not None:
            self._reader.cancel.set()
            self._reader = None

    def _show(self, worker: ProgramsWorker, result: Programs) -> None:
        if worker is not self._reader or worker.cancel.is_set():
            return
        self._reader = None
        self._result = result
        self.model.set_rows(result.rows)
        self.leftovers.show_result(result.leftovers, self._root, imported=self.imported)
        self._measure(result.rows)
        self.retranslate()

    def _failed(self, worker: ProgramsWorker, reason: str) -> None:
        if worker is self._reader and not worker.cancel.is_set():
            self._reader = None
            self._failure = reason
            self.retranslate()

    def _measure(self, rows: Sequence[Program]) -> None:
        """Measure each installation folder the scan did not record, largest reported first, once."""
        folders: dict[str, str] = {}
        for row in sorted(rows, key=lambda row: -(row.reported or 0)):
            key = location_key(row.location)
            if row.node is None and measurable(row.location) and key not in self.model.measures:
                folders.setdefault(key, row.location)
        if self._measurer is not None:
            self._measurer.cancel.set()
            self._measurer = None
        self.model.waiting = set(folders)
        self._measure_total = len(folders)
        if not folders:
            return
        worker = MeasureWorker(list(folders.items()), self)
        self._measurer = worker
        self._running.add(worker)
        worker.measured.connect(lambda key, measure: self._measured(worker, key, measure))
        worker.finished.connect(lambda: self._finished(worker))
        worker.start()

    def _measured(self, worker: MeasureWorker, key: str, measure: FolderMeasure) -> None:
        if worker is self._measurer:
            self.model.measured(key, measure)
            self._update_drives()
            self.status.setText(self._status_text())

    def _finished(self, worker: QThread) -> None:
        self._running.discard(worker)
        if worker is self._reader:
            self._reader = None
        if worker is self._measurer:
            self._measurer = None
            self.model.waiting.clear()
            self.model.refresh()
        worker.deleteLater()
        self.retranslate()

    def _history_state(self) -> None:
        node = self.view.currentIndex().data(NODE_ROLE)
        self.history_button.setEnabled(isinstance(node, Node) and self._root is not None
                                       and self._root.path is not None and node.is_in(self._root))

    def _history(self) -> None:
        self._history_state()
        if self.history_button.isEnabled():
            self.history_requested.emit(self.view.currentIndex().data(NODE_ROLE))

    def _activate(self, index) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.selected.emit(node)
