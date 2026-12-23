"""Below the search conditions: keep only the found files that contain a text."""

from __future__ import annotations

import heapq
import threading
import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from je_file_tree.core.content_search import BYTE_LIMIT, ContentMatches, search_contents
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.search import MatchRows, Query, SearchResult
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import LARGEST_FILES_LIMIT, wait_for
from je_file_tree.gui.task_scheduler import INVENTORIES

_PROGRESS_SECONDS = 0.1
_SHOWN_TEXT = 60


class ContentWorker(QThread):
    """Reads the files among ``nodes`` off the GUI thread; emits ``ready(ContentMatches)`` unless stopped first."""

    ready = Signal(object)
    progressed = Signal()

    def __init__(self, nodes: list[Node], text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._nodes, self.text = nodes, text
        self.cancel = threading.Event()
        self.base: SearchResult | None = None
        self.completed, self.total, self.folders = 0, 0, 0
        self._reported = 0.0

    def run(self) -> None:
        """Thread body: folders and links among the matches are not opened."""
        files = [node for node in self._nodes if not node.is_dir and not node.is_link]
        self.total, self.folders = len(files), len(self._nodes) - len(files)
        with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
            if not admitted:
                return
            matches = search_contents(files, self.text, cancel=self.cancel, progress=self._progress)
        if matches is not None and not self.cancel.is_set():
            self.ready.emit(matches)

    def _progress(self, done: int) -> None:
        self.completed, now = done, time.monotonic()
        if now - self._reported >= _PROGRESS_SECONDS:
            self._reported = now
            self.progressed.emit()


class ContentSearch(QWidget):
    """A text, a button that reads the found files, and what came of it.

    ``changed`` asks the owner to show ``narrowed`` of its result again. The files found stay chosen while the same
    search runs again (after a removal, or when changed folders are read), so the list does not fall back to
    everything while someone works through it; a different search forgets them.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.box = QLineEdit()
        self.box.setClearButtonEnabled(True)
        self.box.setMaxLength(1000)
        self.button, self.all_button = QPushButton(), QPushButton()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.box.returnPressed.connect(self.start)
        self.box.textChanged.connect(self._edited)
        self.button.clicked.connect(self._clicked)
        self.all_button.clicked.connect(self._show_all)
        row = QHBoxLayout()
        row.addWidget(self.box, 1)
        row.addWidget(self.button)
        row.addWidget(self.all_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.note)
        self._query: Query | None = None
        self._base: SearchResult | None = None
        self._worker: ContentWorker | None = None
        self._running: set[ContentWorker] = set()
        self._found: tuple[ContentWorker, ContentMatches] | None = None
        self._chosen: set[int] = set()  # ids of the files in ``_found``, which keeps them alive
        self._stopped = self._later = False
        self.retranslate()

    @property
    def worker(self) -> ContentWorker | None:
        """The running search of file contents, if any."""
        return self._worker

    def expect(self, query: Query | None) -> None:
        """Another search is about to run: forget what was found in the files of a different one."""
        self._base, previous, self._query = None, self._query, query
        if query is None or query != previous:
            self.reset()

    def narrowed(self, result: SearchResult) -> SearchResult:
        """``result``, or only its files that contain the text while such a list is shown."""
        if result is not self._base and self._found is not None:
            self._later = True
        self._base = result
        shown = result
        if self._found is not None and result.rows is not None:
            files = [node for node in result.rows.nodes if id(node) in self._chosen]
            shown = SearchResult(heapq.nlargest(LARGEST_FILES_LIMIT, files, key=lambda node: node.size), len(files),
                                 sum(node.size for node in files), MatchRows(files, bytearray(b"\1" * len(files))))
        self._refresh()
        return shown

    def start(self) -> None:
        """Read the files of the current search result, from the beginning."""
        text, base = self.box.text(), self._base
        if not text or base is None or base.rows is None or not base.count:
            return
        self.stop()
        self._stopped = False
        self._worker = worker = ContentWorker(base.rows.nodes, text, self)
        self._running.add(worker)
        worker.base = base
        worker.progressed.connect(self._refresh)
        worker.ready.connect(lambda matches: self._ready(worker, matches))
        worker.finished.connect(lambda: self._ended(worker))
        worker.finished.connect(worker.deleteLater)
        if self._found is not None:
            self._forget()
            self.changed.emit()
        self._refresh()
        worker.start()

    def stop(self, *, wait: bool = False) -> None:
        """Stop reading (``wait``: until the threads have ended); a finished list stays."""
        self._stopped = self._stopped or self._worker is not None
        self._worker = None
        for worker in list(self._running):
            worker.cancel.set()
            if wait:
                wait_for(worker)
        self._refresh()

    def reset(self) -> None:
        """Stop, and forget the files found; the typed text stays."""
        self.stop()
        self._stopped = False
        self._forget()
        self._refresh()

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self.box.setPlaceholderText(tr("contents_text"))
        self.box.setAccessibleName(tr("contents_text"))
        for widget in (self.box, self.button):
            widget.setToolTip(tr("contents_tip", size=format_size(BYTE_LIMIT)))
        self.all_button.setText(tr("contents_all"))
        self._refresh()

    def _forget(self) -> None:
        self._found, self._chosen, self._later = None, set(), False

    def _edited(self, text: str) -> None:
        if not text and self._found is not None:
            self._show_all()
        self._refresh()

    def _clicked(self) -> None:
        if self._worker is not None:
            self.stop()
        else:
            self.start()

    def _show_all(self) -> None:
        self.reset()
        self.changed.emit()

    def _ready(self, worker: ContentWorker, matches: ContentMatches) -> None:
        if worker is not self._worker:
            return  # stopped, or another text is being looked for
        self._worker = None
        self._found, self._chosen = (worker, matches), {id(node) for node in matches.files}
        self._later = worker.base is not self._base  # the tree changed while the files were read
        self.changed.emit()

    def _ended(self, worker: ContentWorker) -> None:
        self._running.discard(worker)
        if worker is self._worker:  # it ended by an error, without an answer: do not claim to be reading
            self._worker, self._stopped = None, True
            self._refresh()

    def _refresh(self) -> None:
        reading = self._worker is not None
        self.setVisible(reading or self._found is not None or bool(self._base and self._base.count))
        self.button.setText(tr("action_stop") if reading else tr("contents_find"))
        self.button.setEnabled(reading or bool(self.box.text()))
        self.all_button.setVisible(self._found is not None)
        text = self._note_text()
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _note_text(self) -> str:
        if self._worker is not None:
            worker = self._worker
            return tr("contents_running", done=format_count(worker.completed), total=format_count(worker.total))
        if self._found is None:
            return tr("contents_stopped") if self._stopped else ""
        worker, found = self._found
        count, total = format_count(len(found.files)), format_count(worker.total)
        text = worker.text if len(worker.text) <= _SHOWN_TEXT else worker.text[:_SHOWN_TEXT] + "…"
        parts = [tr("contents_found", found=count, total=total, text=text)]
        reasons = [tr("contents_" + key, count=format_count(getattr(found, key)))
                   for key in ("online", "binary", "unreadable") if getattr(found, key)]
        if reasons:
            parts.append(tr("contents_left_out", reasons=tr("contents_separator").join(reasons)))
        if found.shortened:
            parts.append(tr("contents_shortened", count=format_count(found.shortened), size=format_size(BYTE_LIMIT)))
        if worker.folders:
            parts.append(tr("contents_folders"))
        if self._later:
            parts.append(tr("contents_later"))
        return " ".join(parts)
