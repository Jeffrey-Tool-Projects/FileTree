"""Below the search conditions: keep only the found files that contain a text."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, QThread, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from je_file_tree.core.content_search import BYTE_LIMIT, ENCODINGS, ContentMatches, search_contents
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.search import Query, SearchResult, file_candidates, file_result
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.preview_lines import PreviewQuery
from je_file_tree.gui.scan_worker import LARGEST_FILES_LIMIT, wait_for
from je_file_tree.gui.task_scheduler import INVENTORIES

CONTENT_TEXT_LIMIT = 1000
_PROGRESS_SECONDS = 0.1
_SHOWN_TEXT = 60


class _ContentRow(DialogRow):
    """Wrap between the query and the actions before wrapping either group."""

    def __init__(self, box: QLineEdit, encoding: QComboBox, start: QPushButton, clear: QPushButton) -> None:
        self._controls = (box, encoding, start, clear)
        super().__init__(DialogRow(box, encoding, stretch=0), DialogRow(start, clear), stretch=0)

    def _sizes(self) -> list[QSize]:
        return [widget.sizeHint() for widget in self._controls if not widget.isHidden()]


@dataclass(frozen=True, slots=True)
class _Reading:
    """The answer to a content check survives follow-up name searches without retaining the worker."""

    text: str
    encoding: str
    total: int
    folders: int
    matches: ContentMatches


class ContentWorker(QThread):
    """Read candidate files, or apply a previous reading to a changed list without reopening files."""

    ready = Signal(object)
    progressed = Signal()

    def __init__(self, nodes: list[Node], text: str, parent: QWidget, *, encoding: str = "auto",
                 previous: _Reading | None = None) -> None:
        super().__init__(parent)
        self._nodes, self.text, self.encoding = nodes, text, encoding
        self.previous = previous
        self.cancel = threading.Event()
        self.base: SearchResult | None = None
        self.prepared: SearchResult | None = None
        self.lines: dict[Node, int] = {}
        self.completed, self.total, self.folders = 0, 0, 0
        self._reported = 0.0

    def run(self) -> None:
        """Stop while counting, reading or ranking, even before the first file is opened."""
        with INVENTORIES.slot(self.cancel, interactive=True) as admitted:
            if not admitted:
                return
            if self.previous is None:
                # Two passes report the exact file count without a second list (3 KiB vs 2.5 MiB at 300k rows).
                self.total = sum(1 for _ in file_candidates(self._nodes, self.cancel))
                if self.cancel.is_set():
                    return
                self.folders = len(self._nodes) - self.total
                matches = search_contents(file_candidates(self._nodes, self.cancel), self.text,
                                          cancel=self.cancel, progress=self._progress, encoding=self.encoding,
                                          capture="lines")
            else:
                matches = self.previous.matches
            if matches is None or self.cancel.is_set():
                return
            # Ranking 300,000 ascending matches on the main thread delayed a repaint by about 0.5 s.
            self.prepared = file_result(matches.files, LARGEST_FILES_LIMIT, self.cancel,
                                        within=self._nodes if self.previous is not None else None)
            if self.prepared is not None:
                self.lines = matches.lines_for(self.prepared.matches, self.cancel)
        if self.prepared is not None and not self.cancel.is_set():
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
    preview_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.box = QLineEdit()
        self.box.setClearButtonEnabled(True)
        self.box.setMaxLength(CONTENT_TEXT_LIMIT)
        self.encoding = QComboBox()
        self.encoding.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for code in ENCODINGS:
            self.encoding.addItem("", code)
        self.button, self.all_button = QPushButton(), QPushButton()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumWidth(1)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.box.returnPressed.connect(self.start)
        self.box.textChanged.connect(self._edited)
        self.encoding.currentIndexChanged.connect(self._edited)
        self.button.clicked.connect(self._clicked)
        self.all_button.clicked.connect(self._show_all)
        row = _ContentRow(self.box, self.encoding, self.button, self.all_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(row)
        layout.addWidget(self.note)
        self._query: Query | None = None
        self._base: SearchResult | None = None
        self._worker: ContentWorker | None = None
        self._running: set[ContentWorker] = set()
        self._found: _Reading | None = None
        self._shown: SearchResult | None = None
        self._lines: dict[Node, int] = {}
        self._stopped = self._later = self._draft = False
        self.retranslate()

    def event(self, event: QEvent) -> bool:
        """Reserve the height the result actually needs after the controls wrap or a label changes."""
        handled = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            if self._found and event.type() == QEvent.Type.Resize:
                self.note.setText(self._note_text())
            height = 0 if self.note.isHidden() else self.note.heightForWidth(self.width())
            if height != self.note.minimumHeight():
                self.note.setMinimumHeight(max(0, height))
        return handled

    @property
    def worker(self) -> ContentWorker | None:
        """The running search of file contents, if any."""
        return self._worker

    @property
    def refreshing(self) -> bool:
        """Whether the last reading is being applied to a changed tree."""
        return self._worker is not None and self._worker.previous is not None

    def preview_query(self, node: Node) -> PreviewQuery | None:
        """Only visible results of a completed search pass their first match to Details."""
        reading = self._found
        if reading is not None and self._shown is not None and node in self._shown.matches:
            return PreviewQuery(reading.text, reading.encoding, self._lines.get(node))
        return None

    def lines_for_export(self, result: SearchResult) -> ContentMatches | None:
        """Only the current, fully prepared result can reuse these first hits."""
        return self._found.matches if self._found is not None and result is self._shown else None

    def match_locations(self, nodes: Sequence[Node]) -> list[tuple[str, int]]:
        """Freeze paths before the context menu opens. A refresh can detach nodes during menu.exec()."""
        locations = []
        for node in nodes:
            line = self._lines.get(node)
            if line is None or (path := node.path) is None:
                return []
            locations.append((path, line))
        return locations

    def _set_shown(self, result: SearchResult | None, lines: dict[Node, int] | None = None) -> None:
        if result is not self._shown:
            self._shown = result
            self._lines = lines if lines and result is not None else {}
            self.preview_changed.emit()

    def expect(self, query: Query | None) -> None:
        """Another search is about to run: forget what was found in the files of a different one."""
        self._base, previous, self._query = None, self._query, query
        self._set_shown(None)
        if query is None or query != previous:
            self.reset()

    def narrowed(self, result: SearchResult) -> SearchResult:
        """Return the prepared rows, or hide both the list and CSV export while updating them."""
        if result is not self._base and self._found is not None:
            self._later = True
            self._set_shown(None)
        self._base = result
        shown = result
        if self._found is not None and result.rows is not None:
            if self._shown is None and (self._worker is None or self._worker.base is not result):
                if self._worker is not None:
                    self._worker.cancel.set()
                self._launch(result, self._found)
            shown = self._shown or SearchResult([], 0, 0)
        self._refresh()
        return shown

    def prepare(self, text: str, encoding: str) -> None:
        """Show the caller's draft, even while the name search is still pending."""
        self.encoding.setCurrentIndex(self.encoding.findData(encoding))
        self.box.setText(text)
        self._draft = True
        self._refresh()
        self.box.setFocus()

    def start(self) -> None:
        """Read the files of the current search result, from the beginning."""
        base = self._base
        if not self.box.text() or base is None or base.rows is None or not base.count:
            return
        self.stop()
        self._stopped = self._draft = False
        if self._found is not None:
            self._forget()
            self.changed.emit()
        self._launch(base)
        self._refresh()

    def _launch(self, base: SearchResult, previous: _Reading | None = None) -> None:
        if base.rows is None:
            raise ValueError("Content search requires captured rows")
        self._worker = worker = ContentWorker(base.rows.nodes, self.box.text(), self,
                                              encoding=self.encoding.currentData(), previous=previous)
        self._running.add(worker)
        worker.base = base
        worker.progressed.connect(self._refresh)
        worker.ready.connect(lambda matches: self._ready(worker, matches))
        worker.finished.connect(lambda: self._ended(worker))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def stop(self, *, wait: bool = False) -> None:
        """Stop pending work. A completed filter stays unless its refresh was interrupted."""
        updating = self.refreshing
        self._stopped = self._stopped or self._worker is not None
        self._worker = None
        for worker in list(self._running):
            worker.cancel.set()
            if wait:
                wait_for(worker)
        if updating:
            self._forget()
            self.changed.emit()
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
        self.encoding.setAccessibleName(tr("contents_encoding_name"))
        self.encoding.setToolTip(tr("contents_encoding_help"))
        for index, code in enumerate(ENCODINGS):
            self.encoding.setItemText(index, tr("contents_encoding_" + code.replace("-", "_")))
        self.all_button.setText(tr("contents_all"))
        self._refresh()

    def _forget(self) -> None:
        self._found, self._later = None, False
        self._set_shown(None)

    def _edited(self) -> None:
        # A new term or encoding invalidates the previous selection, including the CSV export.
        if not self.box.text():
            self._draft = False
        narrowed = self._found is not None
        if narrowed or self._worker is not None or self._stopped:
            self.reset()
            if narrowed:
                self.changed.emit()
        else:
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
        self._found = worker.previous or _Reading(worker.text, worker.encoding, worker.total, worker.folders, matches)
        same = worker.base is self._base
        self._set_shown(worker.prepared if same else None, worker.lines)
        self._later = worker.previous is not None or not same
        self.changed.emit()

    def _ended(self, worker: ContentWorker) -> None:
        self._running.discard(worker)
        if worker is self._worker:  # no answer, for example after a read error
            self.stop()

    def _refresh(self) -> None:
        reading = self._worker is not None
        ready = bool(self._base and self._base.count)
        self.setVisible(reading or self._found is not None or ready or self._draft)
        self.button.setText(tr("action_stop") if reading else tr("contents_find"))
        self.button.setEnabled(reading or (ready and bool(self.box.text())))
        self.all_button.setVisible(self._found is not None)
        text = self._note_text()
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _note_text(self) -> str:
        if self.refreshing:
            return tr("search_running")
        if self._worker is not None:
            worker = self._worker
            return tr("contents_running", done=format_count(worker.completed), total=format_count(worker.total))
        if self._found is None:
            if self._draft and self._base and self._base.count:
                return tr("contents_prepared")
            return tr("contents_stopped") if self._stopped else ""
        reading, found = self._found, self._found.matches
        count, total = format_count(len(found.files)), format_count(reading.total)
        metrics = self.note.fontMetrics()
        room = min(self.width() - 3 * metrics.height(), _SHOWN_TEXT * metrics.averageCharWidth())
        text = metrics.elidedText(reading.text, Qt.TextElideMode.ElideMiddle, max(room, 1))
        parts = [tr("contents_found", found=count, total=total, text=text)]
        reasons = [tr("contents_" + key, count=format_count(getattr(found, key)))
                   for key in ("online", "binary", "unreadable") if getattr(found, key)]
        if reasons:
            parts.append(tr("contents_left_out", reasons=tr("contents_separator").join(reasons)))
        if reading.encoding != "auto":
            parts.append(tr("contents_encoding_used", encoding=self.encoding.currentText()))
            if found.unreadable:
                parts.append(tr("contents_encoding_error"))
        if found.shortened:
            parts.append(tr("contents_shortened", count=format_count(found.shortened), size=format_size(BYTE_LIMIT)))
        if reading.folders:
            parts.append(tr("contents_folders"))
        if self._later:
            parts.append(tr("contents_later"))
        return " ".join(parts)
