"""File → Compare computers: saved scans side by side, with a CSV or HTML report; never any file operation."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker, QThread, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.compare import ComparisonCancelledError, SavedScanError
from je_file_tree.core.export import ReportTargetError, export_table_csv
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.report import Report, ReportCancelledError, ReportTable, check_cancel, write_html
from je_file_tree.core.scan_overview import (
    DEFAULT_DEPTH,
    MAX_LABEL,
    MAX_SCANS,
    ImportedScan,
    Overview,
    OverviewRow,
    configured_input_root,
    import_scan,
    overview,
    unique_label,
)
from je_file_tree.gui.changes_panel import saved_time
from je_file_tree.gui.delegates import PathTailDelegate
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.report_output import ReportInputs, ReportSourceError, checked_report, choose_report
from je_file_tree.gui.saved_changes import ComparisonStatus, SavedChangesDialog
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.tables import Column, _TableModel, display_path
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.worker_lifecycle import WorkerDialog

_LOG = logging.getLogger(__name__)
_MAX_DEPTH = 50


def local_argument(name: str) -> str | None:
    """Accept a native local path from a startup argument without probing the disk."""
    if (not name or name.startswith("-") or name.replace("\\", "/").startswith("//") or "\0" in name
            or (not Path(name).drive and QUrl(name).scheme())):
        return None
    path = Path(name).absolute()
    if not path.is_absolute() or str(path).replace("\\", "/").startswith("//"):
        return None
    return str(path)


def startup_files(arguments: Sequence[str]) -> tuple[str, ...] | None:
    """Return ordered local snapshots, an empty tuple for an invalid request, or None for normal startup."""
    option = "--open-scans"
    if not any(arg.partition("=")[0] == option for arg in arguments):
        return None
    words = [arg for arg in arguments if arg != "--portable"]
    if words[0] != option or not 1 <= len(words) - 1 <= MAX_SCANS:
        return ()
    urls = []
    for name in words[1:]:
        path = local_argument(name)
        if path is None or not name.casefold().endswith(".json"):
            return ()
        urls.append(QUrl.fromLocalFile(path))
    return tuple(_dropped_files(urls))


def _dropped_files(urls: Sequence[QUrl]) -> list[str]:
    """Accept a whole selection of local JSON paths. The import worker checks the files."""
    files = []
    for url in urls:
        if (not url.isValid() or url.scheme() != "file" or not url.isLocalFile()
                or url.authority() or url.hasQuery() or url.hasFragment()):
            return []
        name = url.toLocalFile()
        path = Path(name)
        if (not path.is_absolute() or name.replace("\\", "/").startswith("//")
                or "\0" in name or not name.casefold().endswith(".json")):
            return []
        files.append(str(path))
    return files


@dataclass(frozen=True, slots=True)
class _Selection:
    """A file waiting to be read. One named on the command line must lie in the configured input folder."""

    file: str
    startup: bool = False

    def read(self, cancel: threading.Event) -> ImportedScan:
        """Check the setting on the worker: its folder may be on a slow drive."""
        try:
            root = configured_input_root() if self.startup else None
        except ValueError as error:
            raise SavedScanError(str(error)) from error
        return import_scan(self.file, cancel=cancel, input_root=root)


class OverviewWorker(QThread):
    """Read new files, then put every scan side by side."""

    def __init__(self, scans: Sequence[ImportedScan], files: Sequence[_Selection], depth: int,
                 parent: QWidget) -> None:
        super().__init__(parent)
        self.scans, self.files, self.depth = list(scans), list(files), depth
        self.failed: list[str] = []
        self.error: str | None = None
        self.result: Overview | None = None
        self.cancel = threading.Event()
        self.superseded = threading.Event()

    def run(self) -> None:
        """Finish accepted imports even when a change makes this calculation obsolete."""
        for selection in self.files:
            if self.cancel.is_set():
                return
            try:
                imported = selection.read(self.cancel)
                label = unique_label(imported.label, [scan.label for scan in self.scans])
                self.scans.append(replace(imported, label=label))
            except ComparisonCancelledError:
                return
            except Exception as error:  # noqa: BLE001 - isolate one failed import from the remaining selections
                if not isinstance(error, (OSError, SavedScanError)):
                    _LOG.exception("Unexpected saved scan import failure")
                self.failed.append(f"{selection.file}: {str(error) or type(error).__name__}")
        if self.scans and not self.superseded.is_set():
            try:
                self.result = overview(self.scans, depth=self.depth, cancel=self.superseded)
            except ComparisonCancelledError:
                return
            except Exception as error:  # noqa: BLE001 - return the loaded scans even if aggregation failed
                if not isinstance(error, (OSError, SavedScanError)):
                    _LOG.exception("Unexpected scan overview failure")
                self.error = str(error) or type(error).__name__


def _header(scans: Sequence[ImportedScan]) -> tuple[str, ...]:
    return (tr("column_folder"), *(scan.label for scan in scans), tr("overview_scans_spread"))


def _total(item: ImportedScan, unit: str) -> str:
    return tr("history_incomplete") if item.scan.partial else format_size(item.scan.size, unit)


def _size_text(line: OverviewRow, column: int, size: int | None, unit: str, unknown: str) -> str:
    if size is not None:
        return format_size(size, unit)
    return unknown if column == len(line.sizes) or column in line.unknown_columns else "—"


class _OverviewWriter(QThread):
    """Save the displayed overview using the labels and unit captured at selection."""

    def __init__(self, result: Overview, kind: str, target: str, sources: ReportInputs,
                 unit: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.result, self.kind, self.target, self.unit = result, kind, target, unit
        self.sources = sources + tuple(item.source for item in result.scans if item.source is not None)
        self.cancel = threading.Event()
        self.saved = False
        self.blocked_key: str | None = None
        self.error: str | None = None
        self.header = _header(result.scans)
        self.title, self.note = tr("action_scan_overview"), tr("overview_scans_hint")
        self.folders, self.total, self.unknown = tr("column_folders"), tr("overview_scans_total"), tr("size_unknown")
        self.scans = ReportTable(
            tr("overview_scans_list"),
            (tr("overview_scans_label"), tr("column_path"), tr("history_time"), tr("column_size")),
            tuple((item.label, item.scan.root or tr("multi_roots"), saved_time(item.scan.saved), _total(item, unit))
                  for item in result.scans), len(result.scans))

    def run(self) -> None:
        """Check the destination and publish only a complete, uncancelled report."""
        try:
            check_cancel(self.cancel)
            output = checked_report(self.target, self.sources)
            if self.kind == "csv":
                rows = ([line.path, *("" if size is None else str(size) for size in (*line.sizes, line.spread))]
                        for line in self.result.rows)
                export_table_csv(self.header, rows, output, cancel=self.cancel)
            else:
                write_html(self._report(), [], output, cancel=self.cancel)
        except ReportCancelledError:
            return
        except ReportSourceError:
            self.blocked_key = "report_source_unavailable"
        except ReportTargetError:
            self.blocked_key = "overview_scans_output"
        except OSError as error:
            if not self.cancel.is_set():
                self.error = str(error) or type(error).__name__
        except Exception as error:  # noqa: BLE001 - terminal GUI boundary for unexpected writer failures
            _LOG.exception("Unexpected overview export failure")
            self.error = str(error) or type(error).__name__
        else:
            self.saved = True

    def _report(self) -> Report:
        rows = []
        for line in self.result.rows:
            check_cancel(self.cancel)
            sizes = (_size_text(line, column, size, self.unit, self.unknown)
                     for column, size in enumerate((*line.sizes, line.spread)))
            rows.append((line.path or self.total, *sizes))
        folders = ReportTable(self.folders, self.header, tuple(rows), self.result.count)
        return Report(self.title, self.note, (self.scans, folders))


def _size_column(index: int, unit: str, unknown: str) -> Column[OverviewRow]:
    def amount(row: OverviewRow) -> int | None:
        return row.sizes[index] if index < len(row.sizes) else row.spread

    def text(row: OverviewRow) -> str:
        return _size_text(row, index, amount(row), unit, unknown)

    def sort_value(row: OverviewRow) -> int:
        size = amount(row)
        return -1 if size is None else size

    return Column("column_size", text, sort_value, numeric=True, tip=text)


class _OverviewModel(_TableModel[OverviewRow]):
    """Format visible cells on demand. Building 18,000 items took over 300 ms on Windows."""

    def __init__(self, scans: Sequence[ImportedScan], rows: Sequence[OverviewRow], unit: str, parent: QWidget) -> None:
        self._scans = tuple(item.scan for item in scans)
        self._labels = tuple(map(display_path, _header(scans))) if scans else ()
        self._size_unit = unit
        super().__init__(parent)
        self.set_rows(rows)

    def build_columns(self) -> Sequence[Column[OverviewRow]]:
        """One path, each computer's recorded size and the difference."""
        if not self._scans:
            return ()
        total, unknown = tr("overview_scans_total"), tr("size_unknown")

        def name(row: OverviewRow) -> str:
            return display_path(row.path) if row.path else total

        return (Column("column_folder", name, lambda row: row.path or total, tip=name),
                *(_size_column(i, self._size_unit, unknown) for i in range(len(self._scans) + 1)))

    def capture_display_row(self, row: int) -> list[str]:
        """Format one row in display order. A 1,000 × 18 pilot cut median copy time from 1.11 s to 0.30 s."""
        item = self.row_at(row)
        if item is None:
            return [""] * self.columnCount()
        return [column.text(item) for column in self.columns()]

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Show full computer labels and the sorted row's folder on hover."""
        if orientation == Qt.Orientation.Vertical:
            if role == Qt.ItemDataRole.DisplayRole:
                return str(section + 1)
            if role == Qt.ItemDataRole.ToolTipRole:
                return self.index(section, 0).data(role)
        if (orientation == Qt.Orientation.Horizontal and 0 <= section < len(self._labels)
                and role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole)):
            return self._labels[section]
        return super().headerData(section, orientation, role)

    def sort_column(self, column: int, scans: Sequence[ImportedScan]) -> int:
        """Follow the selected scan across renames, even when the same file was added twice."""
        if not scans or column < 0:
            return -1
        if column == 0:
            return 0
        if column == len(self._scans) + 1:
            return len(scans) + 1
        selected = self._scans[column - 1]
        return next((i for i, item in enumerate(scans, 1) if item.scan is selected), -1)


class ScanOverviewDialog(WorkerDialog):
    """Add, name and remove saved scans; the table and the reports show recorded sizes only."""

    def __init__(self, unit: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_scan_overview"))
        self.setAcceptDrops(True)
        fit_window(self, 1100, 620)
        self.unit, self._closed = unit, False
        self._scans: list[ImportedScan] = []
        self._shown_scans: tuple[ImportedScan, ...] = ()
        self._shown_depth = DEFAULT_DEPTH
        self._pending: list[_Selection] = []
        self._failed: list[str] = []
        self._limited = False
        self._overview: Overview | None = None
        self._current: OverviewWorker | _OverviewWriter | None = None
        self._running: set[OverviewWorker | _OverviewWriter] = set()
        self.list = QListWidget()
        self.list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.list.setAccessibleName(tr("overview_scans_list"))
        self.list.currentRowChanged.connect(lambda _row: self._update_buttons())
        self.add, self.rename, self.remove = (QPushButton(tr(f"overview_scans_{key}"))
                                              for key in ("add", "rename", "remove"))
        self.add.clicked.connect(self._choose_files)
        self.rename.clicked.connect(self._rename)
        self.remove.clicked.connect(self._remove)
        self.depth = QSpinBox()
        self.depth.setRange(1, _MAX_DEPTH)
        self.depth.setValue(DEFAULT_DEPTH)
        self.depth.setPrefix(tr("overview_scans_depth") + " ")
        self.depth.valueChanged.connect(self._refresh)
        self.table = QTableView()
        self.table.setModel(_OverviewModel((), (), unit, self.table))
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.horizontalHeader().setTextElideMode(Qt.TextElideMode.ElideLeft)
        self.table.setItemDelegateForColumn(0, PathTailDelegate(self.table))
        self.table.horizontalScrollBar().rangeChanged.connect(self._constrain_path)
        text_size_controller().changed.connect(self._fit_path)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setTabKeyNavigation(False)
        install_copy(self.table)
        self.status = ComparisonStatus()
        self.status.setText(tr("overview_scans_empty"))
        self.changes = QPushButton(tr("saved_changes"))
        self.changes.clicked.connect(self._show_changes)
        self.csv, self.html = QPushButton(tr("overview_scans_csv")), QPushButton(tr("overview_scans_html"))
        self.csv.clicked.connect(lambda: self._export("csv"))
        self.html.clicked.connect(lambda: self._export("html"))
        self._assemble()
        self._update_buttons()

    def _assemble(self) -> None:
        hint = QLabel(tr("overview_scans_hint"))
        hint.setWordWrap(True)
        for button in (self.add, self.rename, self.remove):
            button.setAutoDefault(False)
        edit = QHBoxLayout()
        edit.addWidget(self.rename)
        edit.addWidget(self.remove)
        side = QVBoxLayout()
        side.addWidget(self.add)
        side.addLayout(edit)
        side.addWidget(self.depth)
        top = QHBoxLayout()
        top.addWidget(self.list, 1)
        top.addLayout(side)
        self.stop = QPushButton(tr("action_stop"))
        self.stop.clicked.connect(self._stop)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        summary = QHBoxLayout()
        summary.addWidget(self.status, 1)
        self.changes.setAutoDefault(False)
        summary.addWidget(self.changes)
        bottom = QHBoxLayout()
        for button in (self.csv, self.html, self.stop):
            button.setAutoDefault(False)
            bottom.addWidget(button)
        bottom.addWidget(close, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addLayout(summary)
        layout.addLayout(bottom)
        QWidget.setTabOrder(close.button(QDialogButtonBox.StandardButton.Close), self.status)

    # --- scans ----------------------------------------------------------------

    def _accept_drop(self, event: QDropEvent) -> list[str]:
        if (not self._closed and self.add.isEnabled() and event.source() is None
                and event.possibleActions() & Qt.DropAction.CopyAction):
            files = _dropped_files(event.mimeData().urls())
            if files:
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
                return files
        event.ignore()
        return []

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accept references to saved scans as copies."""
        self._accept_drop(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        """Keep the copy action even when a modifier proposes moving the files."""
        self._accept_drop(event)

    def dropEvent(self, event: QDropEvent) -> None:
        """Queue the files if the dialog can still accept the drop."""
        if files := self._accept_drop(event):
            self.add_files(files)

    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr("overview_scans_add"), "", tr("json_filter"))
        self.add_files(files)

    def _room(self) -> int:
        # Reserve every accepted position until the batch (including its errors) is displayed.
        reading = len(self._current.files) if isinstance(self._current, OverviewWorker) else 0
        return MAX_SCANS - len(self._scans) - len(self._failed) - reading - len(self._pending)

    def _can_load(self) -> bool:
        worker = self._current
        return not self._closed and (worker is None or
                                     isinstance(worker, OverviewWorker) and not worker.cancel.is_set())

    def add_files(self, files: Sequence[str], *, startup: bool = False) -> None:
        """Queue only new selections, preserving their order and explicit duplicates.

        ``startup`` marks files named on the command line, which ``FILETREE_SCAN_INPUT_ROOT`` limits.
        """
        if not files or not self._can_load():
            return
        room = self._room()
        if not room and self._current is None:
            self.status.setText(tr("overview_scans_limit", limit=str(MAX_SCANS)))
            return
        if len(files) > room:
            self._limited = True
        if room:
            self._pending.extend(_Selection(file, startup) for file in files[:room])
            self._refresh()

    def _rename(self) -> None:
        row = self.list.currentRow()
        if not 0 <= row < len(self._scans):
            return
        current = display_path(self._scans[row].label)
        label, accepted = QInputDialog.getText(self, tr("overview_scans_rename"), tr("overview_scans_label"),
                                               text=current)
        others = [scan.label for index, scan in enumerate(self._scans) if index != row]
        if not self._closed and accepted and label != current and label.strip():
            self._scans[row] = replace(self._scans[row], label=unique_label(label[:MAX_LABEL], others))
            self._refresh()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._scans):
            del self._scans[row]
            self._refresh()

    def _refresh(self) -> None:
        if not self._can_load():
            return
        if self._current is not None:
            self._current.superseded.set()
            self._update_buttons()
            return
        worker = OverviewWorker(self._scans, self._pending, self.depth.value(), self)
        self._pending.clear()
        self._start(worker, tr("overview_scans_reading"))

    def _start(self, worker: OverviewWorker | _OverviewWriter, status: str) -> None:
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(self._ready if isinstance(worker, OverviewWorker) else self._export_done)
        worker.finished.connect(worker.deleteLater)
        self._current = worker
        self._running.add(worker)
        self.status.setText(status)
        self._update_buttons()
        worker.start()

    def _stop(self) -> None:
        worker = self._current
        if worker is None:
            return
        worker.cancel.set()
        if isinstance(worker, OverviewWorker):
            worker.superseded.set()
            self._pending.clear()
            self._failed.clear()
            self._limited = False
        self.status.setText(tr("saved_stopping"))
        self._update_buttons()

    def _ready(self) -> None:
        worker = self._current
        if self._closed or not isinstance(worker, OverviewWorker):
            return
        self._current = None
        if worker.cancel.is_set():
            self._scans = list(self._shown_scans)
            with QSignalBlocker(self.depth):
                self.depth.setValue(self._shown_depth)
            self.status.setText(tr("saved_stopped"))
            self._update_buttons()
            return
        self._scans = worker.scans
        self._failed.extend(worker.failed)
        if worker.superseded.is_set():
            self._refresh()
            return
        self._overview = result = worker.result
        self._fill()
        parts = []
        if self._limited:
            parts.append(tr("overview_scans_limit", limit=str(MAX_SCANS)))
        if self._failed:
            parts.append(tr("overview_scans_failed"))
            parts.extend(self._failed)
        if result is not None:
            parts.append(tr("overview_scans_summary", shown=format_count(len(result.rows)),
                            count=format_count(result.count)))
            if result.depth < worker.depth:
                parts.append(tr("changes_depth", depth=str(result.depth)))
        elif worker.error is not None:
            parts.append(tr("compare_error", reason=worker.error))
        elif not self._failed:
            parts.append(tr("overview_scans_empty"))
        if any(item.scan.partial for item in self._scans):
            parts.append(tr("compare_incomplete"))
        self._failed.clear()
        self._limited = False
        self.status.setText("\n".join(parts))
        self._update_buttons()

    # --- the table and reports ---------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:
        """Lower the minimum before the text size controller shrinks the user's columns."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "table"):
            header = self.table.horizontalHeader()
            header.setMinimumSectionSize(min(header.minimumSectionSize(), text_scaled(96)))

    def _fit_path(self) -> None:
        header = self.table.horizontalHeader()
        if header.count():
            header.setMinimumSectionSize(text_scaled(96))
            header.resizeSection(0, header.minimumSectionSize())
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

    def _constrain_path(self, _minimum: int, maximum: int) -> None:
        # Qt can keep the old stretched width when the size columns alone exceed the viewport.
        header = self.table.horizontalHeader()
        if maximum and header.count() and header.sectionSize(0) > header.minimumSectionSize():
            header.resizeSection(0, header.minimumSectionSize())

    def _fill(self) -> None:
        self._shown_scans = tuple(self._scans)
        self._shown_depth = self.depth.value()
        row = self.list.currentRow()
        self.list.clear()
        for scan in self._scans:
            item = QListWidgetItem(tr("overview_scans_item", label=display_path(scan.label),
                                      saved=saved_time(scan.scan.saved), size=_total(scan, self.unit)))
            item.setToolTip(display_path(scan.scan.root or tr("multi_roots")))
            self.list.addItem(item)
        self.list.setCurrentRow(min(row, len(self._scans) - 1))
        rows = self._overview.rows if self._overview is not None else ()
        previous, selection = self.table.model(), self.table.selectionModel()
        header = self.table.horizontalHeader()
        column = previous.sort_column(header.sortIndicatorSection(), self._scans)
        order = header.sortIndicatorOrder()
        self.table.setModel(_OverviewModel(self._scans, rows, self.unit, self.table))
        self.table.sortByColumn(column, order)
        width = max(text_scaled(101), self.table.fontMetrics().horizontalAdvance("1,023.9 MB") + text_scaled(8))
        for index in range(max(1, previous.columnCount()), header.count()):
            header.resizeSection(index, width)
        self._fit_path()
        selection.deleteLater()
        previous.deleteLater()

    def _show_changes(self) -> None:
        if self._closed or not self.changes.isEnabled():
            return
        dialog = SavedChangesDialog(self._scans, self.unit, self)
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()

    def _export(self, kind: str) -> None:
        result = self._overview
        if self._closed or self._current is not None or result is None:
            return
        target, sources = choose_report(self, tr(f"overview_scans_{kind}"), f"computers.{kind}", tr(f"{kind}_filter"))
        if self._closed or self._current is not None or self._overview is not result or not target:
            return
        worker = _OverviewWriter(result, kind, target, sources, self.unit, self)
        self._start(worker, tr("export_running", path=os.path.normpath(target)))

    def _export_done(self) -> None:
        worker = self._current
        if self._closed or not isinstance(worker, _OverviewWriter):
            return
        self._current = None
        self._update_buttons()
        if worker.saved:
            self.status.setText(tr("export_done", count=format_count(len(worker.result.rows)),
                                   path=os.path.normpath(worker.target)))
        elif not worker.cancel.is_set() and (worker.blocked_key or worker.error is not None):
            message = tr(worker.blocked_key) if worker.blocked_key else tr("export_failed", reason=worker.error)
            self.status.setText(message)
            QMessageBox.warning(self, tr("export_title"), message)
        else:
            self.status.setText(tr("saved_stopped"))

    def _update_buttons(self) -> None:
        chosen = 0 <= self.list.currentRow() < len(self._scans)
        idle = self._current is None
        can_load = self._can_load()
        self.stop.setVisible(not idle)
        self.stop.setEnabled(self._current is not None and not self._current.cancel.is_set())
        self.list.setEnabled(can_load)
        self.depth.setEnabled(can_load)
        self.add.setEnabled(can_load and self._room() > 0)
        self.rename.setEnabled(chosen and idle)
        self.remove.setEnabled(chosen and idle)
        self.changes.setEnabled(idle and len(self._scans) > 1)
        for button in (self.csv, self.html):
            button.setEnabled(idle and self._overview is not None)

    # --- closing ----------------------------------------------------------------

    def shutdown(self, *, wait: bool = True) -> None:
        """Invalidate queued replies and join every owned worker."""
        self._closed, self._current = True, None
        self._pending.clear()
        self.shutdown_dialogs(wait=wait)
        for worker in self._running.copy():
            worker.cancel.set()
            if isinstance(worker, OverviewWorker):
                worker.superseded.set()
            if wait:
                wait_for(worker)

    def done(self, result: int) -> None:
        """Join background work before closing."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
