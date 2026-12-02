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

from PySide6.QtCore import QSortFilterProxyModel, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
                               QTableView, QVBoxLayout, QWidget)

from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.programs import FolderMeasure, Program, Programs, installed_programs, measurable, measure_folder
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import SORT_ROLE, Column, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 1


def location_key(location: str) -> str:
    """The form two spellings of one installation folder share."""
    return os.path.normcase(os.path.normpath(location)) if location else ""


class ProgramsModel(_TableModel[Program]):
    """One row per installation; its size comes from the scan, a measurement or the installer, in that order."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.measures: dict[str, FolderMeasure] = {}
        self.waiting: set[str] = set()  # folders still to be measured

    def build_columns(self) -> Sequence[Column[Program]]:
        """Name, best known size and where it comes from, the installer's estimate, then the details."""
        return (Column("program_name", lambda row: row.name, lambda row: row.name.casefold()),
                Column("program_size", self._size_text, self._sort_size, numeric=True),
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


def _size(amount: int | None, unit: str) -> str:
    return tr("size_unknown") if amount is None else format_size(amount, unit)


class ProgramsWorker(QThread):
    """Read registrations and small snapshot-guarded manifests off the GUI thread."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, root: Node, parent: QWidget, *, partial: bool = False) -> None:
        super().__init__(parent)
        self.root, self.partial, self.cancel = root, partial, threading.Event()

    def run(self) -> None:
        """Discard canceled inventories and report unexpected OS/metadata failures visibly."""
        try:
            result = installed_programs(self.root, partial=self.partial, cancel=self.cancel)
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
    """Read when the tab is first shown; a new scan or a change to the results matches the folders again."""

    selected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = ProgramsModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(SIZE_COLUMN, Qt.SortOrder.DescendingOrder)
        self.view.doubleClicked.connect(self._activate)
        for column, width in enumerate((260, 110, 170, 120, 130, 180, 140, 420)):
            self.view.setColumnWidth(column, text_scaled(width))
        install_copy(self.view)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.proxy.setFilterFixedString)
        self.status, self.hint = QLabel(), QLabel()
        for label in (self.status, self.hint):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.refresh_button, self.stop_button, self.os_button = QPushButton(), QPushButton(), QPushButton()
        self.refresh_button.clicked.connect(self.reload)
        self.stop_button.clicked.connect(self.stop)
        self.os_button.clicked.connect(self.open_uninstall_page)
        self.os_button.setVisible(sys.platform == "win32")
        bar = QHBoxLayout()
        bar.addWidget(self.filter, 1)
        for button in (self.refresh_button, self.stop_button, self.os_button):
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.hint)
        self._root: Node | None = None
        self._partial = self._active = self._stale = False
        self._result: Programs | None = None
        self._failure = ""
        self._reader: ProgramsWorker | None = None
        self._measurer: MeasureWorker | None = None
        self._running: set[QThread] = set()
        self._measure_total = 0
        self.retranslate()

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
        self.retranslate()

    def open_uninstall_page(self) -> None:
        """Open only the fixed Apps & Features URI; never execute a registry-provided command."""
        if sys.platform == "win32" and not QDesktopServices.openUrl(QUrl("ms-settings:appsfeatures")):
            self.status.setText(tr("program_open_failed"))

    def retranslate(self) -> None:
        """Texts in the current language."""
        self.model.refresh()
        self.filter.setPlaceholderText(tr("program_filter"))
        self.refresh_button.setText(tr("program_refresh"))
        self.stop_button.setText(tr("action_stop"))
        self.os_button.setText(tr("program_uninstall_page"))
        self.refresh_button.setEnabled(not self.busy)
        self.stop_button.setEnabled(self.busy)
        self.hint.setText(tr("program_hint"))
        self.status.setText(self._status_text())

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
            self.retranslate()
            return
        worker = ProgramsWorker(self._root, self, partial=self._partial)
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

    def _activate(self, index) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.selected.emit(node)
