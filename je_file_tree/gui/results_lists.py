"""The results page's lists: the open folder, largest files, types, ages, problems and scope."""

from __future__ import annotations

from datetime import datetime, timedelta
from collections.abc import Sequence

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPoint, QSortFilterProxyModel
from PySide6.QtWidgets import QAbstractItemView, QApplication

from je_file_tree.core.analysis import age_of, AgeStat, extension_of, ExtensionStat, Summary
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.node_text import node_name, node_path
from je_file_tree.core.type_locations import TypeMatches
from je_file_tree.gui.insight_charts import Slice
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.folder_contents import is_folder
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import AnalyseWorker, LARGEST_FILES_LIMIT, wait_for
from je_file_tree.gui.problem_menu import show_problem_menu
from je_file_tree.gui.tree_model import MoreRows, NODE_ROLE
from je_file_tree.gui.type_locations import TypeLocationsWorker
from je_file_tree.gui.results_parts import (
    _selected_in, AGE_TAB, CONTENTS_TAB, LARGEST_TAB, PROGRAMS_TAB, TYPES_TAB,
)


class ResultsLists:
    """Part of ``ResultsView``: the open folder, largest files, types, ages, problems and the lists' scope."""

    def _contents_entry_changed(self, node: Node) -> None:
        """A row picked in the open folder's list is the selection everywhere, without opening it."""
        self._following = True
        try:
            self.select_node(node)
        finally:
            self._following = False

    def _contents_opened(self, folder: Node | None) -> None:
        """The tree follows the folder opened in the list (double-click, Up, the path or Back/Forward).

        Not while the list itself follows the tree: picking a file there opens its folder in the list,
        and the tree must keep the file selected.
        """
        if not self._following and folder is not None and self.selected_node() is not folder:
            self._following = True
            try:
                self.select_node(folder)
            finally:
                self._following = False

    def _contents_more(self, index: QModelIndex) -> None:
        """The open folder's *show more* row shows its next page, like the tree's."""
        entry = index.internalPointer()
        if isinstance(entry, MoreRows) and entry.parent is not None:
            first = self.tree_model.show_more(entry.parent)
            if first is not None:
                self.contents.select(first)
                self._contents_entry_changed(first)

    def _open_for(self, node: Node | None) -> None:
        """Open the folder the tree's selection is in (the folder itself), and point at the entry there."""
        if self._following or node is None:
            return
        folder = node if is_folder(node) else node.parent
        self._following = True
        try:
            self.contents.open(folder)
            if folder is not node:
                self.contents.select(node)
        finally:
            self._following = False

    def _show_more_rows(self, index: QModelIndex) -> None:
        """A click or Enter on a large folder's last row shows its next page and moves to the first new row."""
        entry = index.internalPointer() if index.isValid() else None
        if not isinstance(entry, MoreRows) or entry.parent is None:
            return
        first = self.tree_model.show_more(entry.parent)
        target = self.tree_filter.index_for(first) if first is not None else QModelIndex()
        if target.isValid():
            self.tree.selectionModel().setCurrentIndex(
                target, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)

    def _problem_menu(self, table: QAbstractItemView, point: QPoint) -> None:
        """The table's or its tiles' menu: both share the proxy and the selection."""
        index = table.indexAt(point)
        if not index.isValid():
            return
        proxy = table.model()
        rows = self.problems_model.rows()
        picked = sorted({proxy.mapToSource(item).row() for item in table.selectionModel().selectedIndexes()})
        clicked = proxy.mapToSource(index).row()
        if clicked not in picked:
            picked = [clicked]
        root = self._outcome.result.root if self._outcome is not None else None
        show_problem_menu(table, [rows[row][0] for row in picked], root, table.viewport().mapToGlobal(point),
                          show_node=self._show_problem_node, rescan=self.rescan_requested.emit)

    def _show_problem_node(self, node: Node) -> None:
        self.tabs.setCurrentIndex(CONTENTS_TAB)
        self.select_node(node)

    def _table_activated(self, table: QAbstractItemView, index: QModelIndex) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.select_node(node)

    def _menu_for(self, view: QAbstractItemView, point: QPoint) -> None:
        index = view.indexAt(point)
        node = index.data(NODE_ROLE) if index.isValid() else None
        if not isinstance(node, Node):
            return
        if view is self.tree:
            picked = self.tree_filter.selected_nodes()
        elif view is self.contents.active:
            picked = self.contents.selected_nodes()
        elif view.model() is self.changes_table.model():
            # A comparison selection can mix missing items, current folders and their parents.
            # Keep file actions scoped to the live entry under the pointer.
            picked = [node]
        else:
            picked = _selected_in(view)
        if not any(entry is node for entry in picked):
            picked = [node]
        self.menu_source = view  # the receiver runs its menu inside this call
        try:
            self.node_menu_requested.emit(node, picked, view.viewport().mapToGlobal(point))
        finally:
            self.menu_source = None

    def in_suggestions(self) -> bool:
        """Whether the open context menu or the keyboard is in the Clean up or duplicates list.

        Those lists hold FileTree's suggestions; permanent deletion is never offered from them.
        """
        lists = (self.cleanup.view, self.duplicates.view)
        return (self.menu_source in lists or any(view.hasFocus() for view in lists)
                or self.cleanup_pages.isAncestorOf(QApplication.focusWidget()))

    def _emit_menu(self, node: Node | None, point: QPoint) -> None:
        if node is not None:
            self.chart_menu_requested.emit(node, [node], point)

    def wait_for_lists(self, *, wait: bool = True) -> None:
        """Wait for list computations still running (before the window closes)."""
        self._stop_scope()
        self._stop_focused()
        self.modified_map.stop(wait=wait)
        self.newest.stop(wait=wait)
        self.clear_history(wait=wait)
        for worker in self._list_workers.copy():
            worker.stop()
        self.tree_filter.shutdown(wait=wait)
        self.archives.shutdown(wait=wait)
        if wait:
            for worker in self._list_workers.copy():
                wait_for(worker)

    def _show_lists(self, largest: Sequence[Node], extensions: Sequence[ExtensionStat],
                    ages: Sequence[AgeStat]) -> None:
        """Fill the three lists (largest files, types, ages), dropping a type or age focus."""
        self._stop_focused()
        self._largest_all = list(largest)
        self._focus = None
        self._focus_bar.hide()
        self.largest_model.set_rows(self._largest_all)
        self._largest_filter.setPlaceholderText(tr("largest_filter_capped", count=format_count(LARGEST_FILES_LIMIT))
                                                if self._largest_capped() else tr("largest_filter"))
        self.types_model.set_rows(extensions)
        self.age_model.set_rows(ages)
        self._update_texts()

    def _lists_root(self) -> Node | None:
        """The folder the three lists cover (None before the first scan)."""
        if self._scope is not None:
            return self._scope
        return self._outcome.result.root if self._outcome is not None else None

    def _selected_folder(self) -> Node | None:
        node = self.selected_node()
        if node is not None and (not node.is_dir or node.is_link):
            node = node.parent
        return node

    def _scope_toggled(self, on: bool) -> None:
        if on:
            self._rescope(force=True)
            return
        self._scope = None
        self._stop_scope()
        if self._outcome is not None:
            self._show_lists(self._outcome.largest, self._outcome.extensions, self._outcome.ages)

    def _rescope(self, *, force: bool = False) -> None:
        """Compute the three lists for the selected folder on a worker (with *Selected folder only* on)."""
        self._scope_timer.stop()
        outcome = self._outcome
        if outcome is None or not self._scope_button.isChecked():
            return
        folder = self._selected_folder() or outcome.result.root
        if folder is self._scope and not force:
            return
        self._stop_scope()
        self._scope = folder
        worker = AnalyseWorker(folder, self)
        worker.done.connect(lambda summary: worker is self._scope_worker and self._scope_ready(folder, summary))
        worker.finished.connect(lambda: self._list_workers.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._scope_worker = worker
        self._list_workers.add(worker)
        self._update_scope_button()
        worker.start()

    def _scope_ready(self, folder: Node, summary: Summary) -> None:
        self._scope_worker = None
        self._update_scope_button()
        outcome = self._outcome
        if (outcome is not None and self._scope_button.isChecked() and folder is self._scope
                and folder.is_in(outcome.result.root)):
            self._show_lists(summary.largest, summary.extensions, summary.ages)

    def _stop_scope(self) -> None:
        """Discard pending folder replies and timers without joining the retained worker."""
        self._scope_timer.stop()
        if self._scope_worker is not None:
            self._scope_worker.stop()
        self._scope_worker = None
        self._update_scope_button()  # no longer reading

    def _update_scope_button(self) -> None:
        """Shown on the three list tabs once there is a scan; names the folder while it is on."""
        tab = self.tabs.currentIndex()
        self._scope_button.setVisible(self._outcome is not None and tab in (LARGEST_TAB, TYPES_TAB, AGE_TAB))
        scope = self._scope
        on = self._scope_button.isChecked() and scope is not None
        text = tr("scope_folder_named", name=node_name(scope)) if on else tr("scope_folder")
        if on and self._scope_worker is not None:  # the lists still show the previous folder (UI plan #309)
            text = tr("scope_folder_reading", name=node_name(scope))
        self._scope_button.setText(text)
        self._scope_button.setToolTip(node_path(scope) if on else tr("scope_folder_tip"))

    def show_largest_of_type(self, extension: str) -> None:
        """List the largest files with this extension (an empty one: files without) on Largest files."""
        self._show_focused(("type", extension))

    def show_files_of_day(self, day: str) -> None:
        """List the largest files last changed on one local day (YYYY-MM-DD) on the Largest files tab."""
        self._show_focused(("day", day))

    def show_largest_of_age(self, age: str) -> None:
        """List the largest files last changed within this age group on the Largest files tab."""
        self._show_focused(("age", age))

    def show_programs(self) -> None:
        """Bring the Programs tab forward; it reads the installations the first time it is shown."""
        self.tabs.setCurrentIndex(PROGRAMS_TAB)

    def show_all_largest(self) -> None:
        """Go back to the largest files of all types and ages (in the scope the lists cover)."""
        self._stop_focused()
        self._focus = None
        self._focus_bar.hide()
        self.largest_model.set_rows(self._largest_all)

    def _show_focused(self, focus: tuple[str, str]) -> None:
        if self._lists_root() is None:
            return
        self._focus = focus
        self.largest_model.set_rows([])
        self._read_focused(focus)
        self._largest_filter.clear()
        self._focus_bar.show()
        self._update_texts()
        self.tabs.setCurrentIndex(LARGEST_TAB)

    def _read_focused(self, focus: tuple[str, str]) -> None:
        root = self._lists_root()
        if root is None:
            return
        self._stop_focused()
        kind, value = focus
        now = self._outcome.now if self._outcome else 0.0

        if kind == "day":
            start = datetime.strptime(value, "%Y-%m-%d").timestamp()
            end = (datetime.strptime(value, "%Y-%m-%d") + timedelta(days=1)).timestamp()

            def keep(node: Node) -> bool:
                return start <= node.modified < end
        else:
            def keep(node: Node) -> bool:
                return extension_of(node.name) == value if kind == "type" else age_of(node.modified, now) == value

        self._type_locations_pane.setVisible(focus[0] == 'type')
        worker = TypeLocationsWorker(root, keep, self)
        worker.done.connect(lambda matches: self._focused_ready(worker, matches))
        worker.finished.connect(lambda: self._list_workers.discard(worker))
        worker.finished.connect(worker.deleteLater)
        self._focus_worker = worker
        self._list_workers.add(worker)
        worker.start()

    def _stop_focused(self) -> None:
        if self._focus_worker is not None:
            self._focus_worker.stop()
        self._focus_worker = None
        self.type_locations_model.set_rows([])
        self._type_locations_pane.hide()

    def _focused_ready(self, worker: TypeLocationsWorker, matches: TypeMatches) -> None:
        if worker is not self._focus_worker or self._outcome is None:
            return
        self._focus_worker = None
        root = self._outcome.result.root
        if not worker.root.is_in(root):
            return
        self.largest_model.set_rows([node for node in matches.files if node.is_in(root)])
        self.type_locations_model.total = matches.total
        self.type_locations_model.set_rows([row for row in matches.folders if row.folder.is_in(root)])

    def _focus_text(self) -> str:
        kind, value = self._focus or ("", "")
        if kind == "age":
            return tr(f"age_{value}")
        if kind == "day":
            return value
        return value or tr("no_extension")

    def _type_activated(self, index: QModelIndex) -> None:
        stat = self.types_model.row_at(self._types_proxy.mapToSource(index).row())
        if stat is not None:
            self.show_largest_of_type(stat.extension)

    def _age_activated(self, proxy: QSortFilterProxyModel, index: QModelIndex) -> None:
        stat = self.age_model.row_at(proxy.mapToSource(index).row())
        if stat is not None:
            self.show_largest_of_age(stat.age)

    def _type_slice_chosen(self, category: str) -> None:
        """A ring slice filters the type list to that group, like choosing it in the group list."""
        position = self._types_combo.findData(category)
        if position >= 0:
            self._types_combo.setCurrentIndex(position)

    def _show_type_ring(self) -> None:
        outcome = self._outcome
        stats = (outcome.chart_categories or outcome.categories) if outcome is not None else ()
        unit = self.overview.unit
        slices = [Slice(stat.category, tr(f"category_{stat.category}"), stat.size,
                        CATEGORY_COLOURS.get(stat.category, semantic.NEUTRAL)) for stat in stats]
        self.type_ring.set_slices(slices, lambda part: tr("chart_type_slice", name=part.label,
                                                          size=format_size(part.value, unit)))

    def _types_category_changed(self, _position: int) -> None:
        self._types_proxy.category = self._types_combo.currentData() or ""
        self._types_proxy.invalidate()

    def _problems_empty_text(self) -> str:
        """Reassure only about a complete scan: a stopped one says what it has not read."""
        if self._outcome is None:
            return ""
        if self._problems_filter.text():
            return tr("search_none")
        return tr("problems_partial") if self._outcome.partial else tr("problems_none")

    def _types_empty_text(self) -> str:
        if self._outcome is not None and (self._types_filter.text() or self._types_proxy.category):
            return tr("search_none")
        return self._list_empty_text("types_none")

    def _lists_reading(self) -> bool:
        """Whether a worker is still filling the lists (a focus on one type or age, or a folder scope)."""
        return self._focus_worker is not None or self._scope_worker is not None

    def _list_empty_text(self, none_key: str) -> str:
        """One wording per state for the lists (UI plan #309): nothing scanned, reading, stopped, empty."""
        if self._outcome is None:
            return ""
        if self._lists_reading():
            return tr("list_reading")
        return tr("list_partial_none") if self._outcome.partial else tr(none_key)

    def _largest_capped(self) -> bool:
        """Whether the list stopped at its limit, so a file missing from it may still be in the scan."""
        return len(getattr(self, "_largest_all", ())) >= LARGEST_FILES_LIMIT

    def _search_whole_scan(self) -> None:
        """Carry the filter to Search, which reads every file of the scan (UI plan #309)."""
        text = self._largest_filter.text().strip()
        self.show_search()
        self.search.box.setText(text)
        self.search.rerun()

    def _largest_empty_text(self) -> str:
        if self._outcome is not None and self._lists_reading():
            return tr("list_reading")  # a focused list is empty until its worker answers: not "nothing matches"
        if self._largest_filter.text() and self._focus is None and self._largest_capped():
            return tr("largest_none_capped", count=format_count(LARGEST_FILES_LIMIT))
        if self._largest_filter.text() or self._focus is not None:
            return tr("search_none")
        return self._list_empty_text("largest_none")
