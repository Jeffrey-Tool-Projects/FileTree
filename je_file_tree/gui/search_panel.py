"""The Search tab: find files and folders anywhere in the scan, by name and by conditions."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.name_regex import NameRegexError
from je_file_tree.core.node import Node
from je_file_tree.core.search import FILES, Query, SearchResult, accepts
from je_file_tree.core.search_logic import combine, is_expression
from je_file_tree.core.search_terms import Observations, TermError, dependencies
from je_file_tree.gui.cards import CardSwitch
from je_file_tree.gui.content_search import ContentSearch
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import SearchWorker, wait_for
from je_file_tree.gui.search_builder import SearchBuilder, fits_query
from je_file_tree.gui.search_export import SearchExport
from je_file_tree.gui.search_filters import SearchFilters
from je_file_tree.gui.search_conditions import SearchConditions
from je_file_tree.gui.tables import LargestFilesModel
from je_file_tree.gui.tree_model import NODE_ROLE

# Typing has to pause this long before a search starts. Searching a scan of 765,000 entries took
# 0.4-1.2 s (measured 2026-09-26), so it runs on a worker thread and a new search stops the one before.
SEARCH_DELAY_MS = 300


class SearchPanel(QWidget):
    """A search box, conditions, saved searches, a summary line and the matches, largest first.

    Each search runs on a ``SearchWorker``; only the latest one's result is shown. ``set_root(None)``
    disables the panel (while a scan runs); ``rerun`` searches again after the tree changed.
    ``saved_changed(dict)`` hands the saved searches (name: state) to whoever keeps the settings.
    """

    saved_changed = Signal(object)
    match_requested = Signal(object)

    def __init__(self, table: QTableView, model: LargestFilesModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.table = table
        if table.model() is None:
            table.setModel(model)
        self.table.setMinimumHeight(80)
        self.model = model
        self.box = QLineEdit()
        self.box.setClearButtonEnabled(True)
        self.filters = SearchFilters()
        self.filters.changed.connect(self.rerun)
        self.saved = QComboBox()
        self.saved.setMinimumContentsLength(12)
        self._saved_label = QLabel()
        self._save_button = QPushButton()
        self._delete_button = QPushButton()
        self._searches: dict[str, dict[str, Any]] = {}
        self.saved.activated.connect(lambda _index: self._load_saved())
        self._save_button.clicked.connect(self._ask_to_save)
        self._delete_button.clicked.connect(self.delete_saved)
        self.conditions_view = SearchConditions()
        self.conditions_view.remove_requested.connect(self.remove_condition)
        self.conditions_view.reset_requested.connect(self.clear_conditions)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.observations = Observations()
        self._term_error = False
        self._root: Node | None = None
        self._current: SearchWorker | None = None
        self._running: set[SearchWorker] = set()
        self._matches: SearchResult | None = None  # of the name and conditions, whatever the files contain
        self._result: SearchResult | None = None  # what the list shows
        self._regex_error = False
        self._validation_error = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SEARCH_DELAY_MS)
        self._timer.timeout.connect(self.rerun)
        self.box.textChanged.connect(self._edited)
        self.box.returnPressed.connect(self.rerun)
        self.export_all = SearchExport()
        self.contents = ContentSearch()
        self.contents.changed.connect(self._show_result)
        self.location = QPushButton()
        self.location.clicked.connect(self._open_match)
        self.table.selectionModel().selectionChanged.connect(self._update_location)
        self._build_layout()
        self.set_root(None)

    def _build_layout(self) -> None:
        saved_row = QHBoxLayout()
        for widget in (self._saved_label, self.saved, self._save_button, self._delete_button):
            saved_row.addWidget(widget)
        saved_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._name_row())
        layout.addWidget(self._filter_controls(saved_row))
        self.controls_scroll.hide()
        self.conditions_view.edit_requested.connect(self._show_controls)
        layout.addWidget(self.conditions_view)
        layout.addWidget(self.contents)
        layout.addWidget(DialogRow(self.summary, self.location, self.export_all, stretch=0))
        layout.addWidget(self.export_all.note)
        self.cards = CardSwitch(self.table, "search", empty_text=self.summary.text)
        self.cards.activate_on_return()
        self._table_hint = EmptyHint(self.table, self.summary.text)
        layout.addWidget(self.cards, 1)

    def _name_row(self) -> QHBoxLayout:
        """What most searches are: a name. It stays in place whether the filters are open or not."""
        row = QHBoxLayout()
        self.presets = QPushButton(tr("inline_add"))
        self.presets.setMenu(QMenu(self.presets))
        self._fill_presets()
        row.addWidget(self.box, 1)
        row.addWidget(self.presets)
        row.addWidget(self.conditions_view.edit)
        return row

    def _filter_controls(self, saved_row: QHBoxLayout) -> QScrollArea:
        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.addWidget(self.filters)
        controls_layout.addLayout(saved_row)
        self.controls_scroll = QScrollArea()
        self.controls_scroll.setWidgetResizable(True)
        self.controls_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.controls_scroll.setMinimumHeight(40)
        self.controls_scroll.setMaximumHeight(160)
        self.controls_scroll.setWidget(controls)
        return self.controls_scroll

    def _fill_presets(self) -> None:
        self.presets.setText(tr("inline_add"))
        menu = self.presets.menu()
        menu.clear()
        menu.addAction(tr("logic_build")).triggered.connect(self._build_expression)
        menu.addSeparator()
        labels = {"empty:true": tr("inline_empty"), "longpath:true": tr("inline_long")}
        for term in tr("inline_examples").split():
            label = f"{labels[term]} · {term}" if term in labels else term
            menu.addAction(label).triggered.connect(lambda _checked=False, value=term: self._append_term(value))

    def _build_expression(self) -> None:
        root, text = self._root, self.box.text()
        dialog = SearchBuilder(text, self.box.maxLength(), self)
        try:
            if (dialog.exec() and dialog.expression and self._root is root and self.box.text() == text
                    and not self.filters.state().get("regex")):
                self.box.setText(dialog.expression)
                self.box.setFocus()
                self.rerun()
        finally:
            dialog.deleteLater()

    def _append_term(self, value: str) -> None:
        base = self.box.text().strip()
        try:
            draft = combine(base, value) if is_expression(base) else f"{base} {value}".strip()
        except TermError:
            return
        if not fits_query(draft, self.box.maxLength()):
            return
        self.box.setText(draft)
        self.box.setFocus()
        self.rerun()

    def _show_controls(self, visible: bool) -> None:
        self.conditions_view.set_room(narrow=visible)
        self.controls_scroll.setVisible(visible)
        if visible:
            self.box.setFocus()

    def _edited(self, _text: str) -> None:
        self.stop()
        self.contents.expect(None)
        self._clear_result()
        self._validation_error = False
        self._update_summary()
        self._timer.start()

    def _clear_result(self) -> None:
        self._matches = self._result = None
        self.model.set_rows([])

    @property
    def busy(self) -> bool:
        """Whether a search is running whose result will be shown."""
        return self._current is not None or self.contents.refreshing

    def set_root(self, root: Node | None) -> None:
        """Search beneath ``root`` from now on (None: there is no scan to search, the box is disabled)."""
        self.observations = Observations()
        self._root = root
        self.contents.expect(None)
        for widget in (self.box, self.filters, self.saved, self._save_button, self._delete_button):
            widget.setEnabled(root is not None)
        self.rerun()

    def prepare(self, name: str, text: str, encoding: str) -> None:
        """Search metadata once. Leave any content search ready for an explicit Enter."""
        self.box.setText(name)
        self.filters.apply({"kind": FILES} if text else {})
        if text:
            self.contents.prepare(text, encoding)
        else:
            self.focus()

    def remove_condition(self, key: str) -> None:
        """Remove one active condition without changing scope or saved searches."""
        if key == "text":
            self.box.blockSignals(True)
            self.box.clear()
            self.box.blockSignals(False)
            self.rerun()
            self.conditions_view.edit.setFocus()
            return
        self.filters.remove_condition(key)
        (self.conditions_view.reset if self.conditions_view.reset.isEnabled() else self.conditions_view.edit).setFocus()

    def clear_conditions(self) -> None:
        """Reset only search input, preserving the scan, selection and saved queries."""
        self.box.blockSignals(True)
        self.box.clear()
        self.box.blockSignals(False)
        self.filters.apply({})
        self.conditions_view.edit.setFocus()

    def observed(self, source: str, rows) -> None:
        """Rerun dependent queries only when a different set of observations becomes available."""
        if self._root is None or getattr(self.observations, source) is rows:
            return
        self.observations = replace(self.observations, **{source: rows})
        if source in dependencies(self.box.text()) and not self.filters.state().get("regex"):
            self.rerun()

    def query(self) -> Query:
        """What the box and the conditions ask for."""
        return Query(text=self.box.text(), observations=self.observations, **self.filters.conditions())

    def set_saved(self, searches: Mapping[str, Any]) -> None:
        """Offer these saved searches (name: state); entries that are not a name and a mapping are left out."""
        self._searches = {name: dict(state) for name, state in searches.items()
                          if isinstance(name, str) and name and isinstance(state, Mapping)}
        self._fill_saved()

    def save(self, name: str) -> None:
        """Save the box and the conditions under ``name`` (replacing a search of that name)."""
        name = name.strip()
        if not name:
            return
        try:
            accepts(self.query(), time.time())
        except ValueError:
            self.rerun()
            return
        self._searches[name] = {"text": self.box.text(), **self.filters.state()}
        self._fill_saved(select=name)
        self.saved_changed.emit(dict(self._searches))

    def delete_saved(self) -> None:
        """Forget the saved search chosen in the list."""
        name = self.saved.currentData()
        if name in self._searches:
            del self._searches[name]
            self._fill_saved()
            self.saved_changed.emit(dict(self._searches))

    def rerun(self) -> None:
        """Search for what the box holds (after typing, Enter, or a change to the tree)."""
        self._stop_search(wait=False)
        self._clear_result()
        self._validation_error = self._term_error = False
        try:
            query = self.query()
            self.contents.expect(query)
            searchable = accepts(query, time.time()) is not None
        except TermError:
            self._validation_error = self._term_error = True
            self._update_summary()
            return
        except NameRegexError:
            self._validation_error = self._regex_error = True
            self._update_summary()
            return
        except ValueError:
            self._regex_error = False
            self._validation_error = True
            self._update_summary()
            return
        if (self._root is None or not searchable or
                (not query.regex and any(getattr(self.observations, key) is None for key in dependencies(query.text)))):
            self._update_summary()
            return
        worker = SearchWorker(self._root, query, self)
        worker.found.connect(lambda result: self._found(worker, result))
        worker.finished.connect(lambda: self._running.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._current = worker
        self._running.add(worker)
        self._update_summary()
        worker.start()

    def stop(self, *, wait: bool = False) -> None:
        """Cancel pending input and stop running searches; ``wait`` joins their threads."""
        self.contents.stop(wait=wait)
        self._stop_search(wait=wait)

    def _stop_search(self, *, wait: bool) -> None:
        self._timer.stop()
        self.export_all.stop(wait=wait)
        self._current = None
        for worker in list(self._running):
            worker.stop()
            if wait:
                wait_for(worker)

    def focus(self) -> None:
        """Put the cursor in the search box, its text selected."""
        self.box.setFocus()
        self.box.selectAll()

    def retranslate(self) -> None:
        """Re-read every translated text (and the sizes, after a change of unit)."""
        self._fill_presets()
        self.export_all.retranslate()
        self.contents.retranslate()
        self.box.setPlaceholderText(tr("search_placeholder"))
        self.box.setAccessibleName(tr("tab_search"))
        examples = tr("inline_examples") + "\n" + tr("logic_example")
        self.box.setToolTip(examples)
        self.box.setAccessibleDescription(examples)
        self.filters.retranslate()
        self._saved_label.setText(tr("search_saved"))
        self._saved_label.setBuddy(self.saved)
        self._save_button.setText(tr("search_save"))
        self._delete_button.setText(tr("search_delete"))
        self._fill_saved(select=self.saved.currentData())
        self.model.refresh()
        self._update_summary()

    def _fill_saved(self, select: str | None = None) -> None:
        self.saved.clear()
        self.saved.addItem(tr("search_saved_none"), None)
        for name in sorted(self._searches, key=str.casefold):
            self.saved.addItem(name, name)
        self.saved.setCurrentIndex(max(self.saved.findData(select), 0) if select else 0)
        self._delete_button.setEnabled(self._root is not None and bool(self._searches))

    def _load_saved(self) -> None:
        state = self._searches.get(self.saved.currentData())
        if state is None:
            return
        self.box.blockSignals(True)
        self.box.setText(str(state.get("text", "")))
        self.box.blockSignals(False)
        self.filters.apply(state)  # searches once, through filters.changed

    def _ask_to_save(self) -> None:
        name, accepted = QInputDialog.getText(self, tr("search_save_title"), tr("search_save_prompt"),
                                              text=self.saved.currentData() or "")
        if accepted:
            self.save(name)

    def _found(self, worker: SearchWorker, result: SearchResult) -> None:
        if worker is not self._current:
            return  # a newer search is running, or the panel was stopped
        self._current = None
        self._matches = result
        self._show_result()

    def _show_result(self) -> None:
        """List the matches, or only the files among them that contain the text looked for."""
        if self._matches is None:
            return
        self._result = result = self.contents.narrowed(self._matches)
        self.export_all.set_result(result, first_hits=self.contents.lines_for_export(result))
        self.model.set_rows(result.matches)
        self._update_summary()

    def selected_match(self) -> Node | None:
        """Only one actual content hit can locate a line, regardless of card mode or proxy order."""
        if self._result is None or self.contents.lines_for_export(self._result) is None:
            return None
        rows = self.table.selectionModel().selectedRows(0)
        if len(rows) == 1:
            node = rows[0].data(NODE_ROLE)
            if isinstance(node, Node) and self.contents.preview_query(node) is not None:
                return node
        return None

    def _location_target(self) -> Node | None:
        if (self._result is not None and self._result.count == 1 and self._result.matches
                and self.contents.lines_for_export(self._result) is not None):
            return self._result.matches[0]
        return self.selected_match()

    def _open_match(self) -> None:
        if (node := self._location_target()) is not None:
            self.match_requested.emit(node)

    def _update_location(self) -> None:
        if not self._result or not self._result.count or self.contents.lines_for_export(self._result) is None:
            self.location.hide()
            return
        node = self._location_target()
        query = self.contents.preview_query(node) if node is not None else None
        line = query.first_line if query is not None else None
        self.location.setText(tr("contents_line_details", line=format_count(line)) if line else tr("contents_pick_one"))
        self.location.setEnabled(bool(line))
        self.location.setToolTip(tr("contents_line_tip"))
        self.location.show()

    def _update_summary(self) -> None:
        self._update_location()
        self._save_button.setEnabled(self._root is not None and not self._validation_error)
        self.presets.setEnabled(self._root is not None and not self.filters.state().get("regex"))
        summary = self._summary_text()
        if not self._validation_error and not self.filters.state().get("regex"):
            needed = dependencies(self.box.text())
            missing = [tr("inline_" + key) for key in sorted(needed) if getattr(self.observations, key) is None]
            if missing:
                summary = tr("inline_missing", sources=", ".join(missing))
            elif needed:
                summary += " " + tr("inline_scope")
        self.summary.setText(summary)
        self.summary.setVisible(self.model.rowCount() > 0)  # an empty list says it in its middle
        self._table_hint.refresh()
        self.cards.refresh_hint()
        self.conditions_view.update_conditions(self.box.text(), self.filters.state(), self._root, self.model.unit)

    def _summary_text(self) -> str:
        if self._validation_error:
            if self._term_error:
                return tr("inline_invalid") + " " + tr("inline_examples") + "\n" + tr("logic_example")
            return tr("search_regex_invalid" if self._regex_error else "search_range_invalid")
        if self.busy:
            return tr("search_running")
        result = self._result
        if result is None:
            return tr("search_hint")
        if result.count == 0:
            return tr("search_none")
        text = tr("search_summary", count=format_count(result.count), size=format_size(result.size, self.model.unit))
        if result.count > len(result.matches):
            text += " " + tr("search_limited", shown=format_count(len(result.matches)))
        return text
