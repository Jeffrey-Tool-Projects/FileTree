"""Offer all matched rows independently of the capped, sortable search table."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMenu, QPushButton

from je_file_tree.core.content_search import ContentMatches
from je_file_tree.core.formatting import format_count
from je_file_tree.core.search import SearchResult
from je_file_tree.core.search_export import export_matches
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.report_output import choose_report, target_check
from je_file_tree.gui.scan_worker import ExportWorker, wait_for


class SearchExport(QPushButton):
    """Cancel an old export on edits or scan changes and suppress its delayed notifications."""

    def __init__(self):
        super().__init__()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)
        self.note.hide()
        self._worker: ExportWorker | None = None
        self._result: SearchResult | None = None
        self._first_hits: ContentMatches | None = None
        self._cancel = threading.Event()
        self.clicked.connect(self._clicked)
        self.retranslate()

    @property
    def running(self) -> bool:
        return self._worker is not None

    def retranslate(self) -> None:
        self.setText(tr("action_stop" if self.running else "search_export_all"))
        tip = tr("search_export_tip")
        if self._first_hits is not None:
            tip += "\n" + tr("contents_export_tip")
        self.setToolTip(tip)
        self.setEnabled(not self._cancel.is_set() if self.running else bool(self._result and self._result.count))
        self.setVisible(self.running or bool(self._result and self._result.count))  # nothing to export, no button

    def set_result(self, result: SearchResult, *, first_hits: ContentMatches | None = None) -> None:
        """Invalidate pending writes as soon as a different set of rows appears."""
        if result is not self._result:
            self._cancel.set()
            self.note.hide()
        self._result = result if result.rows is not None else None
        self._first_hits = first_hits if self._result is not None else None
        self.retranslate()

    def add_line_action(self, menu: QMenu) -> None:
        """Offer the full, numbered CSV only for this completed content search."""
        result, hits = self._result, self._first_hits
        if result is not None and result.count and hits is not None and not self.running:
            menu.addAction(tr("contents_export_locations")).triggered.connect(lambda: self._save(result, hits))

    def _clicked(self) -> None:
        if self.running:
            self._cancel.set()
            self.retranslate()
            return
        if self._result is not None:
            self._save(self._result)

    def _save(self, result: SearchResult, first_hits: ContentMatches | None = None) -> None:
        if self.running or result is not self._result:
            return
        title = tr("contents_export_locations" if first_hits is not None else "search_export_all")
        name = "matches-with-lines.csv" if first_hits is not None else "matches.csv"
        path, sources = choose_report(self, title, name, tr("csv_filter"))
        if not path or self.running or result is not self._result:
            return
        self._cancel = cancel = threading.Event()
        check = target_check(path, sources)
        self._worker = worker = ExportWorker(
            lambda: export_matches(result, check() or path, cancel, first_hits=first_hits), self)
        worker.done.connect(lambda count: self._report(result, tr("export_done", path=path, count=format_count(count))))
        worker.failed.connect(lambda reason: self._report(
            result, tr("search_export_stopped") if cancel.is_set() else tr("export_failed", reason=reason)))
        worker.finished.connect(self._finished)
        worker.finished.connect(worker.deleteLater)
        self._report(result, tr("export_running", path=path))
        self.retranslate()
        worker.start()

    def _report(self, result: SearchResult, text: str) -> None:
        if result is self._result:
            self.note.setText(text)
            self.note.show()

    def _finished(self) -> None:
        self._worker = None
        self.retranslate()

    def stop(self, *, wait: bool) -> None:
        self._result = None
        self._first_hits = None
        self._cancel.set()
        self.note.hide()
        self.retranslate()
        if wait and self._worker is not None:
            wait_for(self._worker)
