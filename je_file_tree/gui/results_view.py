"""The results page, laid out like a file manager: the folder tree and the views on the left, the open
folder's entries (or the chosen analysis view) in the middle, and the scan's totals, highlights and the
selection's details in a pane on the right.

Selecting an entry anywhere selects it everywhere: in the tree (expanding the
folders above it), in the open folder's list, and outlined in the treemap. While a scan runs, the page
already shows its tree (``show_live_root``) under a progress bar and is
refreshed about once a second (``refresh_live``); the lists that need the whole
tree (largest files, file types) fill in when the scan ends.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import time
from collections.abc import Mapping, Sequence

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPoint, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QLabel, QLineEdit, QPushButton, QToolButton, QWidget,
)

from je_file_tree.core.advice import Adviser
from je_file_tree.core.csv_import import IMPORTED_READER
from je_file_tree.core.analysis import category_stats, CategoryStat, subtract_ages, subtract_stats, Summary
from je_file_tree.core.formatting import AUTO_UNIT
from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.hidden_space import can_explain
from je_file_tree.core.hard_links import HardLinkPlan
from je_file_tree.core.node import Node
from je_file_tree.core.refresh import refreshed_errors
from je_file_tree.core.compare import SavedScan
from je_file_tree.core.scanner import ScanProgress, ScanResult
from je_file_tree.gui import advice_text
from je_file_tree.gui.changes_panel import ChangesPanel
from je_file_tree.gui.capacity_panel import CapacityPanel
from je_file_tree.gui.cards import remember_card_modes
from je_file_tree.gui.chart_legend import ChartLegend
from je_file_tree.gui.breadcrumbs import Breadcrumbs
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_bar import ScanBar
from je_file_tree.gui.result_navigation import AnalysisTabs
from je_file_tree.gui.result_overview import ResultOverview
from je_file_tree.gui.scan_worker import ScanOutcome
from je_file_tree.gui.archives import ArchiveController
from je_file_tree.gui.search_panel import SearchPanel
from je_file_tree.gui.tables import AgeModel, ChangesModel, FileTypesModel, LargestFilesModel, ProblemsModel
from je_file_tree.gui.tree_model import FolderTreeModel, NODE_ROLE
from je_file_tree.gui.treemap_widget import COLOUR_MODES, LEVELS
from je_file_tree.gui.tree_diagram import ORIENTATIONS
from je_file_tree.gui.results_build import ResultsBuilding
from je_file_tree.gui.results_lists import ResultsLists
from je_file_tree.gui.results_panes import ResultsPanes
from je_file_tree.gui.results_summary import ResultsSummary
from je_file_tree.gui.results_parts import (
    _CHANGE_COLUMN, _FileTypesProxy, _fill_combo, _is_within, _row, _select_data, _selected_in, _summary_label,
    AGE_TAB, AI_TAB, CHANGES_TAB, CHART_TAB, CLEANUP_TAB, CONTENTS_TAB, DASHBOARD_TAB, DUPLICATES_PAGE, GIT_TAB,
    HISTORY_TAB, LARGEST_TAB, MEDIA_TAB, PROBLEMS_TAB, PROGRAMS_TAB, REVIEW_TAB, SEARCH_TAB, SUGGESTIONS_PAGE,
    TASKS_TAB, TYPES_TAB, USERS_TAB,
)

# The page numbers are part of this module's interface: the window, tools and tests choose pages by them.
__all__ = [
    "AGE_TAB", "AI_TAB", "CHANGES_TAB", "CHART_TAB", "CLEANUP_TAB", "CONTENTS_TAB", "DASHBOARD_TAB",
    "DUPLICATES_PAGE", "GIT_TAB", "HISTORY_TAB", "LARGEST_TAB", "MEDIA_TAB", "PROBLEMS_TAB", "PROGRAMS_TAB",
    "ResultsView", "REVIEW_TAB", "SEARCH_TAB", "SUGGESTIONS_PAGE", "TASKS_TAB", "TYPES_TAB", "USERS_TAB",
]


class ResultsView(ResultsBuilding, ResultsLists, ResultsPanes, ResultsSummary, QWidget):
    """Shows one scan; asks the window for a context menu with ``node_menu_requested``.

    ``node_menu_requested(node, picked, point)``: ``node`` is the entry under the mouse, ``picked`` the
    entries a *Move to Recycle Bin* in that menu acts on (the selection when ``node`` is part of it).
    """

    node_menu_requested = Signal(object, object, QPoint)
    chart_menu_requested = Signal(object, object, QPoint)
    selection_changed = Signal(object)
    elevate_requested = Signal()
    compare_failed = Signal(str)
    _unit = AUTO_UNIT
    chart_setting_changed = Signal(str, object)  # a setting key and its new value
    tool_requested = Signal(str)  # a navigation or overview entry asks for a tool window
    rescan_requested = Signal(object)  # a folder named by a Problems row should be read again
    export_list_requested = Signal()  # a list's menu asks for File → Export → Current list
    menu_source: QAbstractItemView | None = None  # the list whose context menu is open, while it is

    def __init__(self, parent: QWidget | None = None, *, settings: QSettings | None = None) -> None:
        super().__init__(parent)
        if settings is not None:
            remember_card_modes(settings)  # every list's Tiles/Details choice is kept with the window's
        self.tree_model = FolderTreeModel(self)
        self.archives = ArchiveController(self.tree_model, self)
        self.largest_model = LargestFilesModel(self)
        self.types_model = FileTypesModel(self)
        self.problems_model = ProblemsModel(self)
        self.age_model = AgeModel(self)
        self._largest_all: list[Node] = []
        self._focus: tuple[str, str] | None = None  # ("type" | "age", value) the largest list shows
        self._categories: list[CategoryStat] = []
        self._outcome: ScanOutcome | None = None
        self._initial_page_pending = True

        self.scan_bar = ScanBar()
        self._live_ticks = 0
        self.summary = _summary_label()
        self.overview = ResultOverview(inline=True)
        self.capacity = CapacityPanel()
        self._navigation_settings = settings
        self.tree = self._build_tree(settings)
        self.contents = self._build_contents(settings)
        self._build_chart_controls()
        self._treemap_up = QToolButton()
        self.breadcrumbs = Breadcrumbs()
        self._legend = ChartLegend()
        self._largest_filter = QLineEdit()
        self._focus_label = QLabel()
        self._show_all = QPushButton()
        self._focus_bar = _row(self._focus_label, self._show_all)
        self.largest_table, self._largest_proxy = self._build_entries_table(self.largest_model)
        self._build_search()
        self._build_cleanup_panels()
        self.changes_model = ChangesModel(self)
        self.changes_table, _ = self._build_table(self.changes_model, _CHANGE_COLUMN)
        self.changes = ChangesPanel(self.changes_table, self.changes_model)
        self._before_changes = self._comparison_request_tab = CONTENTS_TAB
        self._types_combo = QComboBox()
        self._types_proxy = _FileTypesProxy(self)
        self.types_table = self._build_types_table()
        self.age_table = self._build_age_table()
        self.problems_table = self._build_problems_table()
        self._problems_hint = QLabel()
        self._elevate_button = QPushButton()
        self.tabs = AnalysisTabs()
        self._build_scope_switch()
        self._assemble()
        self.retranslate()

    def _build_search(self) -> None:
        self.search_model = LargestFilesModel(self)
        self.search_table, _ = self._build_entries_table(self.search_model)
        self.search = SearchPanel(self.search_table, self.search_model)
        self.search_table.selectionModel().selectionChanged.connect(self._follow_search_match)
        self.search_table.clicked.connect(self._follow_search_match)
        self.search_table.activated.connect(self._activate_search_match)
        self.search.match_requested.connect(self._open_search_match)
        self.details.preview.query_for = self.search.contents.preview_query
        self.search.contents.preview_changed.connect(self.details.preview.refresh_search)

    def _follow_search_match(self) -> None:
        """Keep one explicitly selected hit in sync without changing an existing tree filter."""
        if self.tabs.currentIndex() != SEARCH_TAB:
            return
        node = self.search.selected_match()
        if node is None or self.selected_node() is node:
            return
        if self.tree_filter.line.text() and not self.tree_filter.index_for(node).isValid():
            return
        self.select_node(node)

    def _activate_search_match(self, index: QModelIndex) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node) and node is self.search.selected_match():
            self._open_search_match(node)

    def _open_search_match(self, node: Node) -> None:
        """Show the chosen file's line number, keeping the independent preview switch intact."""
        if self.tabs.currentIndex() != SEARCH_TAB or self.search.contents.preview_query(node) is None:
            return
        if self.selected_node() is not node:
            self.select_node(node)
        if self.selected_node() is not node:
            return
        if not self.navigation.details.isChecked():
            self.navigation.details.click()
        self.details.toggle.setChecked(True)
        self.details.preview.focus_match()

    @property
    def outcome(self) -> ScanOutcome | None:
        """The scan shown."""
        return self._outcome

    @property
    def adviser(self) -> Adviser:
        """The removal advice for the scan shown (``ready`` once its clean-up suggestions are known)."""
        return self._adviser

    def begin_scan(self, *, keep_cleanup: bool = False) -> None:
        """Clear the page for a new scan and show the progress bar."""
        self._stop_scope()
        self._scope = None
        self._scope_button.setChecked(False)
        self._outcome = None
        self.quick_actions.hide()
        self.breadcrumbs.set_root(None)
        self.contents.set_root(None)
        self.details.set_node(None)
        self._stop_focused()
        self._focus = None  # the lists are emptied below: a type or age focus of the old scan ends with them
        self._focus_bar.hide()
        self.charts.set_age_reference(time.time())
        self.capacity.set_ledger(None)
        self.search.set_root(None)
        self.duplicates.set_root(None)
        if not keep_cleanup or not self.cleanup.hold_results():
            self.cleanup.set_root(None)
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.set_root(None)
        self.changes.set_root(None)
        self.charts.set_changes(())
        self._live_ticks = 0
        self.tree_model.set_root(None)
        for model in (self.largest_model, self.types_model, self.problems_model, self.age_model):
            model.set_rows([])
        self._largest_all = []
        self._focus = None
        self._categories = []
        self.charts.set_view_root(None)
        self.scan_bar.start()
        self._update_texts()

    def show_live_root(self, root: Node) -> None:
        """Show the tree a running scan is filling in."""
        self.tree_model.set_root(root, live=True)
        self.breadcrumbs.set_root(root)
        self.contents.set_root(root)
        self.tree.expand(self.tree_filter.index_for(root))
        self.charts.set_view_root(root)
        self.select_node(root)
        self._update_texts()

    def refresh_live(self) -> None:
        """Show what the running scan added since the last call (the treemap every third call)."""
        if not self.tree_model.live:
            return
        self._live_ticks += 1
        self.tree_model.refresh()
        self.tree.viewport().update()  # file rows' shares of their growing parents; repainted on screen only
        self._update_overview()
        if self._live_ticks % 3 == 0:
            self.charts.invalidate()
        self.selection_changed.emit(self.selected_node())  # its size has grown too

    def show_progress(self, progress: ScanProgress) -> None:
        """Show the running scan's latest counts in the bar and the summary line."""
        self.scan_bar.show_progress(progress)
        if self._outcome is None:
            self.summary.setText(self._summary_text())
            self._update_overview()

    def end_scan(self) -> None:
        """Hide the progress bar (the scan ended without a result to show)."""
        self.scan_bar.hide()
        if self._outcome is None:
            self.cleanup.set_root(None)
            self.tree_model.set_root(None)
            self.contents.set_root(None)
            self.charts.set_view_root(None)
        self._update_overview()

    def show_outcome(self, outcome: ScanOutcome) -> None:
        """Show a finished (or stopped) scan; folders opened while it ran stay open."""
        self._stop_scope()
        self._outcome = outcome
        self.clear_history(wait=False)  # it described the previous scan
        self._show_type_ring()
        self.modified_map.set_root(outcome.result.root, self.overview.unit)
        profile = self.navigation.profile
        if self._initial_page_pending:
            self._initial_page_pending = False
            if "home" not in profile.hidden and self.tabs.currentIndex() == CONTENTS_TAB:
                self.tabs.setCurrentIndex(DASHBOARD_TAB)
        self.quick_actions.show()
        self.charts.set_age_reference(outcome.now)
        root = outcome.result.root
        self.completion.observe(root, outcome.capacity)
        self.scan_bar.hide()
        if self.tree_model.root is root:
            self.tree_model.finish_live()
        else:
            self.tree_model.set_root(root)
            self.tree.expand(self.tree_filter.index_for(root))
        self.capacity.set_ledger(outcome.capacity, explainable=can_explain(root, outcome.capacity))
        self.breadcrumbs.set_root(root)
        self.contents.set_root(root)
        self.tree_model.set_drive_total(outcome.capacity.total if outcome.capacity is not None else None)
        self._scope = None
        self._scope_button.setChecked(False)
        self._show_lists(outcome.largest, outcome.extensions, outcome.ages)
        self.problems_model.set_rows(outcome.result.errors)
        self._categories = outcome.chart_categories if outcome.chart_categories is not None else outcome.categories
        view_root = self.charts.view_root
        self.charts.set_view_root(view_root if view_root is not None and view_root.is_in(root) else root)
        if self.selected_node() is None:
            self.select_node(root)
        self.contents.follow()
        self.search.set_root(root)
        self.duplicates.set_root(root)
        self.cleanup.set_root(root, partial=outcome.partial)
        # An opened file list may come from another computer: never compare it with the programs here.
        self.programs.imported = outcome.result.reader == IMPORTED_READER
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.set_root(root, partial=outcome.partial)
        self.changes.set_root(root, partial=outcome.partial)
        self._update_texts()
        self.selection_changed.emit(self.selected_node())  # its size is final now

    def replace_branch(self, old: Node, fresh: ScanResult) -> Node:
        """Put a rescan of the folder ``old`` in its place; returns the new node.

        The tree, the treemap, the problems and the summary change at once; the
        lists that need the whole tree follow with ``apply_summary``.
        """
        self._stop_focused()
        self.capacity.set_ledger(None)
        self.tree_model.set_drive_total(None)
        new = fresh.root
        view_root = self.charts.view_root
        inside_old = view_root is not None and _is_within(view_root, old)
        prefix = old.path.rstrip("\\/") + os.sep
        self.tree_model.replace(old, new)
        if self._outcome is not None:
            errors = self._outcome.result.errors
            errors[:] = [error for error in errors if error[0] != old.path and not error[0].startswith(prefix)]
            errors.extend(fresh.errors)
            self._outcome = dataclasses.replace(self._outcome, capacity=None, top_folders=None)
            self.problems_model.set_rows(errors)
        self.charts.set_view_root(new if inside_old else view_root)
        self.contents.follow()
        self.search.rerun()
        self.duplicates.prune()
        self.cleanup.refresh()
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.refresh()
        self.changes.refresh()
        self._update_texts()
        self.selection_changed.emit(self.selected_node())
        return new

    def refill_folders(self, listings: list[tuple[Node, ScanResult]]) -> list[Node]:
        """Put fresh listings of changed folders in place; returns the folders that could not take theirs.

        Each folder stays the same node with the subfolders it kept (``core/refresh.py``), so the view
        keeps its place, expanded folders and selection there. The rest follows as after ``replace_branch``.
        """
        self._stop_focused()
        self.capacity.set_ledger(None)
        self.tree_model.set_drive_total(None)
        view_root = self.charts.view_root
        holder = next((node for node, _ in reversed(listings)
                       if view_root is not None and _is_within(view_root, node)), None)
        self.cleanup.hold_results()
        done = self.tree_model.refill(listings)
        if self._outcome is not None:
            errors = self._outcome.result.errors
            for folder, fresh, kept in done:
                errors[:] = refreshed_errors(errors, folder.path, kept, fresh.errors)
            self._outcome = dataclasses.replace(self._outcome, capacity=None, top_folders=None)
            self.problems_model.set_rows(errors)
        root = self.tree_model.root
        if view_root is not None and root is not None and not view_root.is_in(root):
            view_root = holder
        self.charts.set_view_root(view_root)
        self.charts.invalidate()
        self.contents.follow()
        self.search.rerun()
        self.duplicates.prune()
        self.cleanup.refresh(changed=tuple(folder for folder, _, _ in done))
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.refresh()
        self.changes.refresh()
        self._update_texts()
        self.selection_changed.emit(self.selected_node())
        refilled = {id(folder) for folder, _, _ in done}
        return [node for node, _ in listings if id(node) not in refilled and root is not None and node.is_in(root)]

    def apply_counted(self, plan: HardLinkPlan) -> None:
        """Show counted totals planned for the whole tree after a branch rescan (``plan_hard_links``)."""
        outcome = self._outcome
        if outcome is None or outcome.result.hard_links is None:
            return
        self.tree_model.apply_counted(plan)
        outcome.result.hard_links = plan.accounting
        self.charts.invalidate()
        self._update_texts()

    def set_capacity(self, capacity: CapacityLedger) -> None:
        """Show a refreshed whole-tree ledger computed after a branch rescan."""
        if self._outcome is not None:
            self._outcome = dataclasses.replace(self._outcome, capacity=capacity)
            self.completion.observe(self._outcome.result.root, capacity)
            self.capacity.set_ledger(capacity, explainable=can_explain(self._outcome.result.root, capacity))
            self.tree_model.set_drive_total(capacity.total)
            self._update_overview()

    def clear_capacity(self) -> None:
        """Discard an old capacity ledger after an external OS-bin operation."""
        self.capacity.set_ledger(None)
        self.tree_model.set_drive_total(None)
        if self._outcome is not None:
            self._outcome = dataclasses.replace(self._outcome, capacity=None)
            self._update_overview()

    def apply_summary(self, summary: Summary) -> None:
        """Show recomputed largest files and per-type and per-age totals for the tree on screen."""
        outcome = self._outcome
        if outcome is None:
            return
        root = outcome.result.root
        largest = [node for node in summary.largest if node.is_in(root)]
        self._outcome = dataclasses.replace(outcome, largest=largest, extensions=summary.extensions,
                                            categories=category_stats(summary.extensions), ages=summary.ages,
                                            now=summary.now, chart_categories=summary.counted_categories,
                                            top_folders=summary.top_folders)
        self._update_overview()
        self._categories = (summary.counted_categories if summary.counted_categories is not None
                            else self._outcome.categories)
        self.charts.set_age_reference(summary.now)
        if self._scope is None:
            self._show_lists(largest, summary.extensions, summary.ages)
        else:
            self._rescope(force=True)

    def set_unit(self, unit: str) -> None:
        """Show sizes in ``unit``."""
        self._unit = self.scan_bar.unit = unit
        self.scan_bar.retranslate()
        self.overview.unit = unit
        self.header.strip.set_unit(unit)
        self.highlights.unit = unit
        self.completion.unit = unit
        self.completion.retranslate()
        self.overview.retranslate()
        self.tree_model.set_unit(unit)
        self.capacity.unit = unit
        self.capacity.retranslate()
        for model in (self.largest_model, self.types_model, self.age_model, self.search_model, self.changes_model):
            model.unit = unit
            model.refresh()
        self.search.retranslate()
        self.duplicates.set_unit(unit)
        self.cleanup.set_unit(unit)
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.set_unit(unit)
        self.charts.set_unit(unit)
        self.details.unit = unit
        self.details.retranslate()
        self.type_locations_model.unit = unit
        self.type_locations_model.refresh()
        if (review := self.review_view()) is not None:
            review.refresh()
        self.changes.retranslate()
        self.breadcrumbs.retranslate()
        self._update_texts()

    def selected_node(self) -> Node | None:
        """The entry the tree's cursor is on."""
        index = self.tree.currentIndex()
        return index.data(NODE_ROLE) if index.isValid() else None

    def selected_nodes(self) -> list[Node]:
        """Every entry selected in the tree (Ctrl+click and Shift+click pick several)."""
        return self.tree_filter.selected_nodes()

    def focus_chart(self) -> None:
        """Give keyboard focus to the chart on screen, where its navigation keys work."""
        self.charts.current_chart().setFocus(Qt.FocusReason.OtherFocusReason)

    def focus_results(self) -> None:
        """Focus the tree or its replacement control when the window is narrow."""
        target = self.navigation.tree if self._left.isHidden() else self.tree
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    def focused_selection(self) -> list[Node]:
        """The entries selected where the keyboard is: the open folder's, largest-files, search or duplicates
        list, else the tree."""
        if self.contents.isAncestorOf(QApplication.focusWidget()):
            return self.contents.selected_nodes()
        for view in (self.largest_table, self.search_table,
                     self.duplicates.view,
                     self.cleanup.view, self.ai.view, self.git.view):
            if view.hasFocus():
                return _selected_in(view)
        if self.tabs.currentIndex() == CHANGES_TAB and self.changes.isAncestorOf(QApplication.focusWidget()):
            return []
        if self.tabs.currentIndex() == DASHBOARD_TAB and not self.tree.hasFocus():
            return []
        if (self.cleanup_pages.isAncestorOf(QApplication.focusWidget())
                or self.isVisible() and self._left.isHidden()):
            return []
        return self.tree_filter.selected_nodes()

    def set_chart_mode(self, mode: str) -> None:
        """Show a chart mode; ignore unknown values."""
        if mode in self._chart_buttons:
            self.charts.set_mode(mode)
            self._chart_buttons[mode].setChecked(True)
            self._update_chart_controls()

    def apply_chart_settings(self, values: Mapping[str, object]) -> None:
        """Restore chart settings; ignore invalid saved values."""
        self.set_chart_mode(str(values.get("chart_mode", "")))
        treemap = self.charts.treemap
        with contextlib.suppress(ValueError):  # a hand-edited setting that is not a number: keep the default
            treemap.set_levels(int(str(values.get("treemap_levels", treemap.levels))))
        self.charts.set_colour_mode(str(values.get("treemap_colours", treemap.colour_mode)))
        self.charts.tree.set_orientation(str(values.get("tree_orientation", self.charts.tree.orientation)))
        _select_data(self._levels_combo, treemap.levels)
        _select_data(self._colours_combo, treemap.colour_mode)
        _select_data(self._tree_orientation_combo, self.charts.tree.orientation)
        self._update_chart_controls()

    def compare_with(self, file: str) -> None:
        """Open Changes while comparing the current scan with the saved file."""
        self.changes.open(file)
        self._show_comparison()

    def compare_saved(self, saved: SavedScan) -> None:
        """Reuse the Changes tab for a local-history snapshot already loaded on its owned worker."""
        self.changes.compare_saved(saved)
        self._show_comparison()

    def show_search(self) -> None:
        """Bring the Search tab forward with the cursor in its box."""
        self.tabs.setCurrentIndex(SEARCH_TAB)
        self.search.focus()

    def current_list(self) -> QAbstractItemView | None:
        """The active result list, including filtered/sorted and grouped model order."""
        if self.tabs.currentIndex() == CHANGES_TAB and self.changes.busy:
            return None
        largest = self.type_locations_table if self.type_locations_table.hasFocus() else self.largest_table
        lists = {CONTENTS_TAB: self.contents.active, LARGEST_TAB: largest,
                 SEARCH_TAB: self.search_table, TYPES_TAB: self.types_table,
                 AGE_TAB: self.age_table, CHANGES_TAB: self.changes_table, PROBLEMS_TAB: self.problems_table,
                 USERS_TAB: self.users.view, PROGRAMS_TAB: self.programs.view,
                 AI_TAB: self.ai.view, GIT_TAB: self.git.view,
                 CLEANUP_TAB: self.cleanup.view if self.cleanup_pages.currentIndex() == SUGGESTIONS_PAGE
                 else self.duplicates.view}
        return lists.get(self.tabs.currentIndex())

    def advice_arriving(self, view: QAbstractItemView) -> bool:
        """Whether ``view`` shows removal advice that the running clean-up analysis is about to change."""
        return (view in (self.largest_table, self.search_table) and self.cleanup.busy
                and not self._adviser.ready)

    def select_node(self, node: Node) -> None:
        """Select ``node`` in the tree (expanding its folders), and outline it in the treemap."""
        index = self.tree_filter.reveal(node)
        if not index.isValid():
            return
        parent = index.parent()
        while parent.isValid():
            self.tree.expand(parent)
            parent = parent.parent()
        self.tree.selectionModel().setCurrentIndex(
            index, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
        self.tree.scrollTo(index)

    def forget(self, nodes: Sequence[Node], *, removed: Summary, counted: HardLinkPlan | None = None) -> None:
        """Apply worker-prepared named totals instead of recomputing removed-subtree statistics.

        Nodes must be disjoint; ``removed`` must use this outcome's frozen age reference. A mismatched
        reference is refused before any view changes; the operation owner must refresh from a rescan.
        A scan counting hard links needs ``counted``, planned without ``nodes`` (``plan_hard_links``);
        its counted chart categories follow with ``apply_summary``.
        """
        outcome = self._outcome
        if outcome is None:
            return
        if removed.now != outcome.now:
            raise ValueError("Removed statistics use a different scan age reference")
        if (outcome.result.hard_links is None) != (counted is None):
            raise ValueError("Counted totals must be planned exactly when the scan counts hard links")
        self._stop_focused()
        self.capacity.set_ledger(None)
        view_root = self.charts.view_root
        extensions = subtract_stats(outcome.extensions, removed.extensions)
        ages = subtract_ages(outcome.ages, removed.ages)
        if counted is not None:
            self.tree_model.apply_counted(counted)  # planned for the tree without ``nodes``
            outcome.result.hard_links = counted.accounting
        self.tree_model.remove_many(nodes)
        root = outcome.result.root
        self._outcome = dataclasses.replace(outcome, extensions=extensions, ages=ages,
                                            categories=category_stats(extensions),
                                            largest=[file for file in outcome.largest if file.is_in(root)],
                                            capacity=None, top_folders=None)
        self._categories = self._outcome.categories
        if self._scope is None:
            self._largest_all = [file for file in self._largest_all if file.is_in(root)]
            self.largest_model.set_rows([file for file in self.largest_model.rows() if file.is_in(root)])
            self.types_model.set_rows(extensions)
            self.age_model.set_rows(ages)
        else:
            self._rescope(force=True)
        if view_root is not None and not view_root.is_in(root):
            view_root = root
        self.charts.set_view_root(view_root)
        self.contents.follow()
        self.search.rerun()
        self.duplicates.prune()
        self.cleanup.refresh()
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.refresh()
        self.changes.refresh()
        if self._focus is not None:
            self._read_focused(self._focus)
        self._update_texts()
        self.charts.set_selected(self.selected_node())
        self.selection_changed.emit(self.selected_node())  # Qt says nothing when the selected row itself goes

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self.tree_model.retranslate()
        self.tree_filter.retranslate()
        self.charts.retranslate()
        self.capacity.retranslate()
        self.highlights.retranslate()
        for action in self._pane_auto:
            action.setText(tr("pane_auto"))
        self.quick_actions.setAccessibleName(tr("overview_navigation"))
        self.smart_cleanup.setText(tr("smart_cleanup"))
        self.smart_cleanup.setToolTip(tr("highlights_cleanup_hint"))
        self.smart_cleanup.setIcon(palette_icon("cleanup", self.palette()))
        self.show_duplicates.setText(tr("tab_duplicates"))
        self.show_dashboard.setText(tr("interface_overview"))
        self.completion.retranslate()
        for model in (self.largest_model, self.types_model, self.problems_model, self.age_model):
            model.refresh()
        self._show_all.setText(tr("largest_show_all"))
        self.types_table.setToolTip(tr("list_files_tip"))
        self.age_table.setToolTip(tr("list_files_tip"))
        self.scan_bar.retranslate()
        self.refresh_notice.retranslate()
        self._treemap_up.setText(tr("treemap_up"))
        self.details.retranslate()
        self._treemap_up.setToolTip(tr("treemap_up_tip"))
        for mode, button in self._chart_buttons.items():
            button.setText(tr(f"chart_{mode}"))
            button.setToolTip(tr(f"chart_{mode}_tip"))
        self._levels_label.setText(tr("treemap_levels"))
        self._colours_label.setText(tr("treemap_colours"))
        _fill_combo(self._levels_combo, [(tr("treemap_levels_all") if levels == LEVELS[-1] else str(levels), levels)
                                         for levels in LEVELS], self.charts.treemap.levels)
        _fill_combo(self._colours_combo, [(tr(f"treemap_colours_{mode}"), mode) for mode in COLOUR_MODES],
                    self.charts.treemap.colour_mode)
        self._tree_orientation_label.setText(tr("tree_orientation"))
        _fill_combo(self._tree_orientation_combo,
                    [(tr(f"tree_orientation_{mode}"), mode) for mode in ORIENTATIONS],
                    self.charts.tree.orientation)
        self._retranslate_filters()
        self._advice_legend.set_items(advice_text.legend())
        self._advice_legend.setToolTip(tr("advice_legend_tip"))
        self._type_locations_label.setText(tr('type_locations_title'))
        self._type_locations_label.setToolTip(tr('type_locations_tip'))
        self.type_locations_model.refresh()
        self.search.retranslate()
        self.duplicates.retranslate()
        self.cleanup.retranslate()
        for panel in (self.users, self.programs, self.ai, self.git):
            panel.retranslate()
        self.changes.retranslate()
        self.breadcrumbs.retranslate()
        self.contents.retranslate()
        self._problems_hint.setText(tr("problems_hint"))
        self._elevate_button.setText(tr("action_elevate"))
        self._elevate_button.setToolTip(tr("action_elevate_tip"))
        self._fill_types_combo()
        self._update_texts()
