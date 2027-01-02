"""Cancellable CSV export from a recorded inventory, with workspace comparison inputs protected."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QPushButton, QWidget
from shiboken6 import isValid

from je_file_tree.core.dev_tools import ToolUse
from je_file_tree.core.export import ReportTarget
from je_file_tree.core.formatting import format_count
from je_file_tree.core.inventory_csv import write_locations, write_projects, write_stores
from je_file_tree.core.projects import ProjectInventory, ProjectQuery, Projects
from je_file_tree.gui.elided_label import ElidedLabel
from je_file_tree.gui.entry_report import literal_tooltip
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.report_output import ReportInputs, checked_report, choose_report
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.worker_lifecycle import retire_worker

WriteInventory = Callable[[ReportTarget, threading.Event], int | None]


def project_writer(source: ProjectInventory, query: ProjectQuery, result: Projects) -> WriteInventory:
    """Reuse complete previews, or stream the same query over recorded nodes when the preview was bounded."""
    def write(target: ReportTarget, cancel: threading.Event) -> int | None:
        if result.matched == len(result.rows):
            return write_projects(result.rows, target, scan_complete=not result.incomplete, cancel=cancel)
        if result.index is not None:
            rows = (row for _sequence, row in result.index.matching(query, cancel))
            return write_projects(rows, target, scan_complete=not result.incomplete, cancel=cancel)
        saved = source.collect(query=query, limit=1, csv=target, cancel=cancel)
        return saved.matched if saved is not None else None
    return write


def project_locations_writer(source: ProjectInventory, query: ProjectQuery, result: Projects) -> WriteInventory:
    """Write every contributing path exactly once, including those omitted by either preview limit."""
    def write(target: ReportTarget, cancel: threading.Event) -> int | None:
        captured = sum(len(row.locations) for row in result.rows if row.included_in_totals)
        if captured == result.totals.location_count:
            return write_locations(result.rows, target, scan_complete=not result.incomplete, cancel=cancel)
        full = replace(source, location_limit=0)
        saved = full.collect(query=query, limit=1, locations_csv=target, cancel=cancel)
        return saved.totals.location_count if saved is not None else None
    return write


def store_writer(uses: list[ToolUse], *, partial: bool, incomplete: bool) -> WriteInventory:
    """Capture all locations, independent of the dialog's current tool selection."""
    def write(target: ReportTarget, cancel: threading.Event) -> int | None:
        return write_stores(uses, target, scan_complete=not incomplete, partial=partial, cancel=cancel)
    return write


class _Writer(QThread):
    def __init__(self, write: WriteInventory, target: str, sources: ReportInputs, parent: QWidget) -> None:
        super().__init__(parent)
        self.target, self.sources, self.write = target, sources, write
        self.cancel = threading.Event()
        self.error = ""
        self.count: int | None = None
        self._message = tr("overview_scans_output")
        self._missing = tr("report_source_unavailable")

    def run(self) -> None:
        """Validate destinations on the worker and publish only a completed CSV."""
        try:
            checked = checked_report(self.target, self.sources, message=self._message, source_message=self._missing)
            if not self.cancel.is_set():
                self.count = self.write(checked, self.cancel)
        except (ValueError, OSError) as error:
            self.error = str(error)


class InventoryExport(QPushButton):
    """Save all matches behind a preview or stop the active write, with a separate status line."""

    busy_changed = Signal(bool)

    def __init__(self, title_key: str, filename: str, parent: QWidget) -> None:
        super().__init__(tr(title_key), parent)
        self.setAutoDefault(False)
        self.setEnabled(False)
        self.notice = ElidedLabel(parent)
        self.notice.hide()
        self._owner, self._title, self._filename = parent, self.text(), filename
        self._closed = False
        self._peer_busy = False
        self._write: WriteInventory | None = None
        self.worker: _Writer | None = None
        self.clicked.connect(self._clicked)

    def offer(self, write: WriteInventory | None) -> None:
        """Bind a writer with the exact query behind the current preview."""
        self._write = write
        if self.worker is None:
            self.setEnabled(write is not None and not self._closed and not self._peer_busy)
            self.notice.hide()

    def set_peer_busy(self, busy: bool) -> None:
        """Avoid overlapping file writes when two exports share a dialog."""
        self._peer_busy = busy
        if self.worker is None:
            self.setEnabled(not busy and self._write is not None and not self._closed)
        if busy:
            self.notice.hide()

    def _progress(self, text: str) -> None:
        self.notice.setText(" ".join(text.splitlines()))
        self.notice.setToolTip(literal_tooltip(text))
        self.notice.show()

    def _clicked(self) -> None:
        if self.worker is not None:
            self.worker.cancel.set()
            self.setEnabled(False)
            return
        write = self._write
        if self._closed or self._peer_busy or write is None:
            return
        target, sources = choose_report(self._owner, self._title, self._filename, tr("csv_filter"))
        if (not target or not isValid(self) or self._closed or self._peer_busy
                or self._write is not write or self.worker is not None):
            return
        self.worker = _Writer(write, target, sources, self)
        self.worker.finished.connect(self._finished)
        self.setText(tr("action_stop"))
        self._progress(tr("export_running", path=os.path.normpath(target)))
        self.busy_changed.emit(True)
        self.worker.start()

    def _finished(self) -> None:
        worker = self.worker
        if self._closed or worker is None:
            return
        self.worker = None
        self.setEnabled(self._write is not None)
        self.setText(self._title)
        if worker.count is not None:
            self._progress(tr("export_done", count=format_count(worker.count), path=os.path.normpath(worker.target)))
        elif worker.error:
            self._progress(tr("export_failed", reason=worker.error))
        else:
            self._progress(tr("saved_stopped"))
        retire_worker(worker, self)
        self.busy_changed.emit(False)

    def shutdown(self, *, wait: bool) -> None:
        """Ignore late file selections and cancel any unfinished publication before the owner closes."""
        self._closed = True
        self._write = None
        if self.worker is not None:
            self.worker.cancel.set()
            if wait:
                wait_for(self.worker)
