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

from datetime import datetime, timedelta

import contextlib
import dataclasses
import html
import os
import time
from collections.abc import Mapping, Sequence

from PySide6.QtCore import (
    QByteArray, QDataStream, QEvent, QItemSelectionModel, QModelIndex, QObject, QPoint, QSettings,
    QSortFilterProxyModel, Qt, QTimer, Signal,
)
from PySide6.QtGui import QFont, QFontMetrics, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QPushButton,
    QScrollArea,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSplitter,
    QTableView,
    QTabWidget,
    QToolBar,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from je_file_tree.core.advice import Adviser
from je_file_tree.core.csv_import import IMPORTED_READER
from je_file_tree.core.analysis import (
    AGES,
    CATEGORIES,
    AgeStat,
    CategoryStat,
    ExtensionStat,
    Summary,
    age_of,
    category_stats,
    extension_of,
    subtract_ages,
    subtract_stats,
)
from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size
from je_file_tree.core.capacity import CapacityLedger
from je_file_tree.core.hidden_space import can_explain
from je_file_tree.core.hard_links import HardLinkPlan
from je_file_tree.core.node import Node
from je_file_tree.core.protected import protected_places
from je_file_tree.core.refresh import refreshed_errors
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.node_text import node_name, node_path
from je_file_tree.core.compare import SavedScan
from je_file_tree.core.native_scan import DISABLED, INCOMPATIBLE, MISSING, REFUSED
from je_file_tree.core.scanner import SLOW_LAYOUT, SLOW_OPTIONS, SLOW_VOLUME, ScanProgress, ScanResult
from je_file_tree.core.type_locations import TypeMatches
from je_file_tree.gui import advice_text, elevation
from je_file_tree.gui.changes_panel import ChangesPanel
from je_file_tree.gui.capacity_panel import CapacityPanel
from je_file_tree.gui.layout_profiles import LAUNCHERS, PAGES as _TAB_ICONS
from je_file_tree.gui.chart_panels import ModifiedPanel
from je_file_tree.gui.insight_charts import RingChart, Slice
from je_file_tree.gui.cards import CardSwitch, remember_card_modes
from je_file_tree.gui.age_colours import AGE_COLOURS, UNKNOWN_AGE_COLOUR
from je_file_tree.gui.change_colours import CHANGE_COLOURS, SAME
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS, palette_controller
from je_file_tree.gui.charts import MODES as CHART_MODES
from je_file_tree.gui.charts import SUNBURST, TREE, TREEMAP, ChartStack
from je_file_tree.gui.chart_legend import ChartLegend
from je_file_tree.gui.delegates import PathTailDelegate, ShareBarDelegate
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.breadcrumbs import Breadcrumbs
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from je_file_tree.gui.details_panel import DetailsPanel
from je_file_tree.gui.folder_contents import FolderContents, is_folder
from je_file_tree.gui.last_results import notice_text
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.refresh_notice import RefreshNotice
from je_file_tree.gui.scan_bar import ScanBar
from je_file_tree.gui.scan_dashboard import ScanDashboard
from je_file_tree.gui.result_navigation import AnalysisTabs, ResultNavigation
from je_file_tree.gui.result_header import ResultHeader
from je_file_tree.gui.result_overview import ResultOverview
from je_file_tree.gui.result_highlights import ResultHighlights
from je_file_tree.gui.cleanup_completion import CleanupCompletion
from je_file_tree.gui.scan_worker import LARGEST_FILES_LIMIT, AnalyseWorker, ScanOutcome, wait_for
from je_file_tree.gui.archives import ArchiveController
from je_file_tree.gui.problem_menu import show_problem_menu
from je_file_tree.gui.scrolling_page import ScrollingPage
from je_file_tree.gui.summary_menu import show_summary_menu
from je_file_tree.gui.search_panel import SearchPanel
from je_file_tree.gui.tables import (
    SORT_ROLE,
    AgeModel,
    ChangesModel,
    FileTypesModel,
    LargestFilesModel,
    ProblemsModel,
    TableProxy,
)
from je_file_tree.gui.text_scale import compact_rows, text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tree_model import (
    ADVICE,
    ALLOCATED,
    DRIVE_SHARE,
    FILES,
    FOLDERS,
    MODIFIED,
    NAME,
    NEWEST,
    NODE_ROLE,
    SHARE,
    SIZE,
    FolderTreeModel,
    MoreRows,
)
from je_file_tree.gui.tree_filter import TreeFilter
from je_file_tree.gui.treemap_widget import BY_AGE, BY_CHANGE, BY_FOLDER, BY_SIZE, COLOUR_MODES, LEVELS, SIZE_BANDS
from je_file_tree.gui.tree_diagram import ORIENTATIONS
from je_file_tree.gui.tree_columns import TreeColumns
from je_file_tree.gui.newest_column import NewestColumn
from je_file_tree.gui.drag_out import DragOut
from je_file_tree.gui.type_locations import TypeLocationsModel, TypeLocationsWorker
from je_file_tree.gui.ai_panel import AiPanel
from je_file_tree.gui.git_panel import GitPanel
from je_file_tree.gui.programs import ProgramsPanel
from je_file_tree.gui.users_panel import UsersPanel
from je_file_tree.gui.worker_lifecycle import retire_widget

_LARGEST_SIZE_COLUMN = 1
# Name starts at 250 px; extra columns use horizontal scrolling.
_TREE_COLUMN_WIDTHS = {SIZE: 75, ALLOCATED: 75, SHARE: 95, DRIVE_SHARE: 95, FILES: 55, FOLDERS: 65, MODIFIED: 120,
                       ADVICE: 155, NEWEST: 120}
_LARGEST_COLUMN_WIDTHS = {0: 165, 1: 80, 2: 104, 4: 112}
_LARGEST_FOLDER_COLUMN = 3
_HIGHLIGHT_FILES = 3
_CHANGE_COLUMN = 3
_PROBLEM_COLUMN_WIDTH = 220
_TYPES_SHARE_COLUMN = 3
_AGE_SHARE_COLUMN = 2
_COMPACT_NAVIGATION_WIDTH = 1000
_INFO_PANE_MINIMUM = 240
_TREE_PANE_MINIMUM = 196
_ANALYSIS_MINIMUM = 320
# The reasons ``ScanResult.slow_reason`` can give, each with a ``reader_slow_<reason>`` text.
_SLOW_REASONS = frozenset((MISSING, INCOMPATIBLE, REFUSED, DISABLED, SLOW_OPTIONS, SLOW_LAYOUT, SLOW_VOLUME))
_SPLITTER_MARKER = 0xFF  # the first word of every state ``QSplitter.saveState`` writes
CONTENTS_TAB = 0  # the open folder's entries, shown first like a file manager's list
CHART_TAB, LARGEST_TAB, SEARCH_TAB, CLEANUP_TAB, TYPES_TAB, AGE_TAB, CHANGES_TAB, PROBLEMS_TAB = range(1, 9)
USERS_TAB, PROGRAMS_TAB, AI_TAB, GIT_TAB, DASHBOARD_TAB, TASKS_TAB, HISTORY_TAB, MEDIA_TAB, REVIEW_TAB = range(9, 18)

# The first split of the left (tree and views), middle (contents or a view) and right (details) panes.
_PANE_SHARES = (.24, .54, .22)
_MAX_PANES = 16  # a saved splitter state claiming more panes is not one of this page's
_SETTLE_PASSES = 8  # event-loop passes a restored layout waits at most for the first display's width
_TREE_PANE_SLACK = 24  # the tree's frame and vertical scroll bar beside its name and size columns
SUGGESTIONS_PAGE, DUPLICATES_PAGE = range(2)  # the pages of the Clean up tab


class _FileTypesProxy(TableProxy):
    """Filters the file-type rows to one group."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.category = ""

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """Qt: keep a row when no group is chosen or it belongs to the chosen one."""
        if not super().filterAcceptsRow(source_row, source_parent):  # the typed filter
            return False
        if not self.category:
            return True
        model = self.sourceModel()
        stat = model.row_at(source_row) if isinstance(model, FileTypesModel) else None
        return stat is not None and stat.category == self.category


class ResultsView(QWidget):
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
        self.search_model = LargestFilesModel(self)
        self.search_table, _ = self._build_entries_table(self.search_model)
        self.search = SearchPanel(self.search_table, self.search_model)
        self._build_cleanup_panels()
        self.changes_model = ChangesModel(self)
        self.changes_table, _ = self._build_table(self.changes_model, _CHANGE_COLUMN)
        self.changes = ChangesPanel(self.changes_table, self.changes_model)
        self._reveal_changes = False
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

    # --- public API -------------------------------------------------------

    @property
    def outcome(self) -> ScanOutcome | None:
        """The scan shown."""
        return self._outcome

    @property
    def adviser(self) -> Adviser:
        """The removal advice for the scan shown (``ready`` once its clean-up suggestions are known)."""
        return self._adviser

    def splitter_state(self) -> QByteArray:
        """The layout to save: the sizes the visible panes are shown at, so its shares are the ones seen.

        A ``QSplitter`` state holds the sizes last asked for, which the layout may have narrowed; a hidden
        pane keeps the size it will come back with.
        """
        if self._splitter_initialized:
            asked = _pane_sizes(self.splitter.saveState())
            shown = self.splitter.sizes()
            if len(asked) == len(shown):
                self.splitter.setSizes([asked[pane] if self.splitter.widget(pane).isHidden() else size
                                        for pane, size in enumerate(shown)])
        return self.splitter.saveState()

    def restore_splitter(self, state: QByteArray) -> bool:
        """Restore a valid saved layout without first-display defaults replacing it; keep every pane available.

        A layout saved with another number of panes (the two-pane page before the file-manager layout)
        is refused, so the first display divides the page afresh.
        """
        sizes = _pane_sizes(state)
        restored = len(sizes) == len(_PANE_SHARES) and self.splitter.restoreState(state)
        sizes = tuple(max(size, 0) for size in sizes)
        if restored and sum(sizes) > 0:
            # Kept as shares and applied at the first display: restored as pixels, a window narrower than
            # the one that saved them (another screen, a clamped geometry) took the whole difference from
            # the stretching middle pane, and the tree's share grew.
            self._restored_shares = tuple(size / sum(sizes) for size in sizes)
        self.splitter.setChildrenCollapsible(False)
        return restored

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
        self.changes.set_root(root)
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
        for view in (self.contents.view, self.contents.tiles, self.largest_table, self.search_table,
                     self.duplicates.view,
                     self.cleanup.view, self.ai.view, self.git.view):
            if view.hasFocus():
                return _selected_in(view)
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
        """Compare the scan on screen with the saved scan ``file``; the Changes tab comes forward with the result."""
        self._reveal_changes = True
        self.changes.open(file)

    def compare_saved(self, saved: SavedScan) -> None:
        """Reuse the Changes tab for a local-history snapshot already loaded on its owned worker."""
        self._reveal_changes = True
        self.changes.compare_saved(saved)

    def show_search(self) -> None:
        """Bring the Search tab forward with the cursor in its box."""
        self.tabs.setCurrentIndex(SEARCH_TAB)
        self.search.focus()

    def current_list(self) -> QAbstractItemView | None:
        """The active result list, including filtered/sorted and grouped model order."""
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

    # --- building ---------------------------------------------------------

    def _build_cleanup_panels(self) -> None:
        self.completion = CleanupCompletion()
        self.refresh_notice = RefreshNotice()
        self.older_notice = _notice_label()  # that an earlier result is on screen; above everything, never folded away
        self.highlights = ResultHighlights()
        self.duplicates = DuplicatesPanel()
        self.cleanup = CleanupPanel()
        self.cleanup.summary_changed.connect(lambda: self.highlights.show_cleanup(self.cleanup.display_summary))
        self.cleanup.summary_changed.connect(self._refresh_advice)
        self.highlights.folder_requested.connect(self.select_node)
        self.highlights.file_requested.connect(self.select_node)
        self.highlights.cleanup_requested.connect(self._show_cleanup_highlight)
        self.highlights.problems_requested.connect(lambda: self.tabs.setCurrentIndex(PROBLEMS_TAB))
        self.users = UsersPanel()
        self.programs = ProgramsPanel()
        self.programs.selected.connect(self.select_node)
        self.ai = AiPanel()
        self.ai.selected.connect(self.select_node)
        self.git = GitPanel()
        self.git.selected.connect(self.select_node)
        self.cleanup_pages = QTabWidget()
        self._advice_legend = ChartLegend()
        self._places = protected_places()
        self._adviser = Adviser(self._places)
        self._advice_groups: object = None  # the clean-up result the adviser was built from
        for model in (self.largest_model, self.search_model):
            model.set_adviser(self._adviser)
        self.tree_model.set_adviser(self._adviser)
        self.details.set_adviser(self._adviser)

    def _build_scope_switch(self) -> None:
        self._scope: Node | None = None  # the folder the three lists cover; None: the whole scan
        self._scope_button = QToolButton()
        self._scope_timer = QTimer(self)
        self._scope_worker: AnalyseWorker | None = None
        self._list_workers: set[AnalyseWorker | TypeLocationsWorker] = set()
        self._focus_worker: TypeLocationsWorker | None = None

    def _build_chart_controls(self) -> None:
        self.charts = ChartStack()
        self._chart_buttons = {mode: QToolButton() for mode in CHART_MODES}
        self._chart_group = QButtonGroup(self)
        self._levels_label = QLabel()
        self._levels_combo = QComboBox()
        self._colours_label = QLabel()
        self._colours_combo = QComboBox()
        self._tree_orientation_label = QLabel()
        self._tree_orientation_combo = QComboBox()

    def _build_tree(self, settings: QSettings | None) -> QTreeView:
        self.details = DetailsPanel(settings, self)
        self.selection_changed.connect(lambda node: self.details.set_node(
            node, live=self.tree_model.live, now=self._outcome.now if self._outcome is not None else None))
        tree = QTreeView()
        tree.setModel(self.tree_model)
        tree.setUniformRowHeights(True)
        tree.setSortingEnabled(True)
        tree.sortByColumn(SIZE, Qt.SortOrder.DescendingOrder)
        tree.setAlternatingRowColors(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tree.setItemDelegateForColumn(SHARE, ShareBarDelegate(tree))
        tree.setItemDelegateForColumn(DRIVE_SHARE, ShareBarDelegate(tree))
        tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tree.customContextMenuRequested.connect(lambda point: self._menu_for(tree, point))
        tree.clicked.connect(self._show_more_rows)
        tree.activated.connect(self._show_more_rows)
        tree.installEventFilter(self)  # Return on macOS edits instead of activating: handle it everywhere
        _shape_columns(tree)
        self.tree_columns = TreeColumns(tree, settings)
        tree.selectionModel().currentChanged.connect(self._tree_current_changed)
        tree.selectionModel().selectionChanged.connect(lambda *_: self.selection_changed.emit(self.selected_node()))
        self.tree_filter = TreeFilter(tree, self.tree_model, self)
        self.tree_filter.selection_model_changed.connect(self._connect_tree_selection)
        DragOut(tree)
        return tree

    def _build_contents(self, settings: QSettings | None) -> FolderContents:
        """The open folder's tiles and list: the tree's model and columns, sorted the way the tree is."""
        contents = FolderContents(self.tree_model, settings=settings)
        view = contents.view
        _shape_columns(view)
        self.tree_columns.add_view(view)
        DragOut(view)
        self.newest = NewestColumn(self.tree_model, self.tree_columns.views, self)
        self.tree_columns.listeners.append(self.newest.schedule)
        header = view.header()
        header.setSortIndicator(SIZE, Qt.SortOrder.DescendingOrder)
        view.setSortingEnabled(True)
        for source, target in ((self.tree.header(), header), (header, self.tree.header())):
            source.sortIndicatorChanged.connect(
                lambda column, order, shown=target: _show_sort(shown, column, order))
        contents.entry_changed.connect(self._contents_entry_changed)
        contents.opened.connect(self._contents_opened)
        contents.entry_activated.connect(self.select_node)
        contents.more_requested.connect(self._contents_more)
        contents.menu_requested.connect(self._menu_for)
        self._following = False  # the tree is being moved to the list's entry: do not open it again
        return contents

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

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Track the available viewport, even while the results page overflows it."""
        if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
                and self._history_click(watched, event.button())):
            return True
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self._responsive_layout()
        if watched is self.tree.viewport() and event.type() == QEvent.Type.Resize:
            self._fit_tree_name()
        if (watched is self.tree and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            current = self.tree.currentIndex()
            if current.isValid() and isinstance(current.internalPointer(), MoreRows):
                self._show_more_rows(current)
                return True
        return super().eventFilter(watched, event)

    def _fit_tree_name(self) -> None:
        """Let the tree's name column fill the pane up to the size, so no column is cut in half.

        Only while the column still has a width given here: one the user dragged is left alone. The other
        columns follow after the size, as the header's menu offers them.
        """
        header = self.tree.header()
        if not self.tree.isVisible() or header.sectionSize(NAME) not in (self._tree_name_width, text_scaled(250)):
            return
        room = self.tree.viewport().width() - (0 if header.isSectionHidden(SIZE) else header.sectionSize(SIZE))
        self._tree_name_width = max(text_scaled(110), room)
        header.resizeSection(NAME, self._tree_name_width)

    def _history_click(self, watched: QObject, button: Qt.MouseButton) -> bool:
        if button not in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
            return False
        if self.tabs.currentIndex() == CONTENTS_TAB:
            history, target = self.contents.breadcrumbs, self.contents.active.viewport()
        elif self.tabs.currentIndex() == CHART_TAB:
            history, target = self.breadcrumbs, self.charts.current_chart()
        else:
            return False
        if watched is not self.tree.viewport() and watched is not target:
            return False
        history.step(-1 if button == Qt.MouseButton.BackButton else 1)
        return True

    def _connect_tree_selection(self) -> None:
        self.tree.selectionModel().currentChanged.connect(self._tree_current_changed)
        self.tree.selectionModel().selectionChanged.connect(
            lambda *_: self.selection_changed.emit(self.selected_node()))

    def _build_entries_table(self, model: LargestFilesModel) -> tuple[QTableView, QSortFilterProxyModel]:
        """A list of entries (name, size, folder, modified) in which several rows can be selected."""
        table, proxy = self._build_table(model, _LARGEST_SIZE_COLUMN)
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        for column, width in _LARGEST_COLUMN_WIDTHS.items():
            table.setColumnWidth(column, text_scaled(width))
        header.setSectionResizeMode(_LARGEST_FOLDER_COLUMN, QHeaderView.ResizeMode.Stretch)
        table.setTextElideMode(Qt.TextElideMode.ElideMiddle)  # names keep their extension
        table.setItemDelegateForColumn(_LARGEST_FOLDER_COLUMN, PathTailDelegate(table))  # the nearest folders
        table.setItemDelegateForColumn(_LARGEST_SIZE_COLUMN, ShareBarDelegate(table))  # beside the biggest row
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        DragOut(table)
        return table, proxy

    def _build_table(self, model: LargestFilesModel | ProblemsModel | ChangesModel,
                     size_column: int) -> tuple[QTableView, QSortFilterProxyModel]:
        proxy = TableProxy(self)
        proxy.setSourceModel(model)
        proxy.setSortRole(SORT_ROLE)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(-1)
        table = _table(proxy)
        table.sortByColumn(size_column, Qt.SortOrder.DescendingOrder if size_column else Qt.SortOrder.AscendingOrder)
        table.customContextMenuRequested.connect(lambda point: self._menu_for(table, point))
        table.doubleClicked.connect(lambda index: self._table_activated(table, index))
        return table, proxy

    def _retranslate_filters(self) -> None:
        self._largest_filter.setPlaceholderText(tr("largest_filter_capped", count=format_count(LARGEST_FILES_LIMIT))
                                                if self._largest_capped() else tr("largest_filter"))
        self._largest_search.setText(tr("largest_search_all"))
        self._largest_filter.setAccessibleName(tr("largest_filter"))
        self._types_combo.setAccessibleName(tr("types_group_filter"))
        for field, key in self._filter_fields:
            field.setPlaceholderText(tr(key))
            field.setAccessibleName(tr(key))

    def _filter_field(self, proxy: QSortFilterProxyModel, key: str) -> QLineEdit:
        """One filter box per list, the same everywhere: placeholder, clear button, every column (UI plan #309)."""
        field = QLineEdit()
        field.setClearButtonEnabled(True)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(-1)
        field.textChanged.connect(proxy.setFilterFixedString)
        field.textChanged.connect(lambda _text: self._update_texts())
        if not hasattr(self, "_filter_fields"):  # the lists are built in their own order
            self._filter_fields: list[tuple[QLineEdit, str]] = []
        self._filter_fields.append((field, key))
        return field

    def _build_problems_table(self) -> QTableView:
        table, proxy = self._build_table(self.problems_model, 0)
        self._problems_filter = self._filter_field(proxy, "problems_filter")
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(1, text_scaled(_PROBLEM_COLUMN_WIDTH))
        table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)  # copy many paths at once
        table.customContextMenuRequested.connect(lambda point: self._problem_menu(table, point))
        return table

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

    def _build_age_table(self) -> QTableView:
        proxy = TableProxy(self)
        proxy.setSourceModel(self.age_model)
        proxy.setSortRole(SORT_ROLE)
        table = _table(proxy)
        _stretch_share(table, _AGE_SHARE_COLUMN)
        table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        table.customContextMenuRequested.connect(lambda point: show_summary_menu(
            table, point, open_key="summary_open_age",
            open_row=lambda: self._age_activated(proxy, table.currentIndex()), export=self.export_list_requested.emit))
        table.doubleClicked.connect(lambda index: self._age_activated(proxy, index))
        return table

    def _build_types_table(self) -> QTableView:
        self._types_proxy.setSourceModel(self.types_model)
        self._types_proxy.setSortRole(SORT_ROLE)
        table = _table(self._types_proxy)
        _stretch_share(table, _TYPES_SHARE_COLUMN)
        table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        table.customContextMenuRequested.connect(lambda point: show_summary_menu(
            table, point, open_key="summary_open_type", open_row=lambda: self._type_activated(table.currentIndex()),
            export=self.export_list_requested.emit))
        table.doubleClicked.connect(self._type_activated)
        self._types_combo.currentIndexChanged.connect(self._types_category_changed)
        self._types_filter = self._filter_field(self._types_proxy, "types_filter")
        return table

    def _assemble_scope_switch(self) -> None:
        """*Selected folder only*, in the tab bar's corner: the three lists follow the tree's selection."""
        self._scope_button.setCheckable(True)
        self._scope_button.toggled.connect(self._scope_toggled)
        self._scope_button.toggled.connect(lambda _on: self._update_scope_button())
        self.tabs.currentChanged.connect(lambda _index: self._update_scope_button())
        self._scope_timer.setSingleShot(True)
        self._scope_timer.setInterval(250)
        self._scope_timer.timeout.connect(self._rescope)

    def _assemble_chart_tab(self) -> None:
        """The Chart tab: the path and view buttons, the treemap options, the charts and the legend."""
        self._treemap_up.clicked.connect(self.charts.zoom_out)
        self.breadcrumbs.navigate.connect(self.charts.set_view_root)
        # The Up, Back, Forward and ancestor buttons take no focus of their own: hand it to the chart, so
        # that Enter (into a folder) and Backspace (up) go on there and never reach the path box at the
        # top, where Enter scanned the whole root again (U-20261119-01).
        self._treemap_up.clicked.connect(self.focus_chart)
        self.breadcrumbs.back.clicked.connect(self.focus_chart)
        self.breadcrumbs.forward.clicked.connect(self.focus_chart)
        self.breadcrumbs.navigate.connect(lambda _node: self.focus_chart())
        self.charts.node_clicked.connect(self._treemap_clicked)
        self.charts.view_root_changed.connect(self._treemap_root_changed)
        self.charts.context_menu_requested.connect(self._emit_menu)

        for mode, button in self._chart_buttons.items():
            button.setCheckable(True)
            button.setAutoRaise(True)
            self._chart_group.addButton(button)
            button.clicked.connect(lambda _checked=False, chosen=mode: self._choose_chart(chosen))
        self._chart_buttons[self.charts.mode].setChecked(True)
        chart_bar = _row(self._treemap_up, self.breadcrumbs)
        chart_bar.layout().setStretch(1, 1)
        for button in self._chart_buttons.values():
            chart_bar.layout().addWidget(button)
        for label, combo in ((self._levels_label, self._levels_combo), (self._colours_label, self._colours_combo),
                             (self._tree_orientation_label, self._tree_orientation_combo)):
            label.setBuddy(combo)  # the visible caption names the choice for screen readers (UI plan #311)
        self._treemap_options = _row(self._levels_label, self._levels_combo, self._colours_label, self._colours_combo)
        self._tree_options = _row(self._tree_orientation_label, self._tree_orientation_combo)
        self._levels_combo.currentIndexChanged.connect(lambda _index: self._choose_levels())
        self._colours_combo.currentIndexChanged.connect(lambda _index: self._choose_colours())
        self._tree_orientation_combo.currentIndexChanged.connect(lambda _index: self._choose_tree_orientation())
        self.tabs.addTab(_column(chart_bar, self._treemap_options, self._tree_options, self.charts, self._legend), "")
        self._update_chart_controls()

    def _assemble(self) -> None:
        self._largest_filter.setClearButtonEnabled(True)
        self._largest_filter.textChanged.connect(self._largest_proxy.setFilterFixedString)
        self.tabs.addTab(self.contents, "")
        self._assemble_chart_tab()
        self._show_all.clicked.connect(self.show_all_largest)
        self._legend.chosen.connect(self.show_largest_of_age)  # an age entry opens its files
        self._focus_bar.hide()
        self.tabs.addTab(_column(self._focus_bar, self._largest_filter_row(), self._advice_legend,
                                 self._build_type_locations()), "")
        self.tabs.addTab(self.search, "")
        self.cleanup_pages.addTab(self.cleanup, "")
        self.cleanup_pages.addTab(self.duplicates, "")
        self.tabs.addTab(self.cleanup_pages, "")
        for view in (self.cleanup.view, self.duplicates.view):
            view.customContextMenuRequested.connect(lambda point, view=view: self._menu_for(view, point))
            view.doubleClicked.connect(lambda index, view=view: self._table_activated(view, index))
        self._assemble_type_and_age_pages()
        self._problems_hint.setWordWrap(True)
        self._elevate_button.clicked.connect(self.elevate_requested)
        self.tabs.addTab(self.changes, "")
        self._assemble_scope_switch()
        self.tabs.setTabVisible(CHANGES_TAB, False)  # until a saved scan is opened
        self.changes.shown.connect(self._changes_shown)
        self.changes.failed.connect(self._compare_failed)
        self._problems_bar = _row(self._problems_hint, self._elevate_button)
        self.problems_cards = CardSwitch(self.problems_table, "problems", empty_text=self._problems_empty_text)
        self.problems_cards.menu_requested.connect(self._problem_menu)
        self.tabs.addTab(_column(self._problems_bar, self._problems_filter, self.problems_cards), "")
        self._empty_hints = (EmptyHint(self.problems_table, self._problems_empty_text),
                             EmptyHint(self.largest_table, self._largest_empty_text),
                             EmptyHint(self.types_table, self._types_empty_text))
        for cards in (self.largest_cards, self.search.cards, self.changes.cards, self.problems_cards,
                      self.ai.cards, self.git.cards):
            cards.menu_requested.connect(self._menu_for)
        self._assemble_lazy_tabs()
        self._assemble_dashboard()
        for view in (self.tree, self.contents.view, self.contents.tiles, self.largest_table, self.search_table,
                     self.types_table, self.age_table, self.changes_table, self.problems_table, self.cleanup.view,
                     self.duplicates.view, self.type_locations_table):
            install_copy(view)  # the Programs tab installs its own

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 6)
        layout.setSpacing(8)
        layout.addWidget(self.scan_bar)
        layout.addWidget(self.refresh_notice)
        layout.addWidget(self.older_notice)
        layout.addWidget(self.completion)
        self._assemble_metrics(layout)
        self._assemble_header()
        self._assemble_navigation(layout)

    def _assemble_header(self) -> None:
        """The line above the pages: the scan's name and totals, the quick actions and the space strip."""
        self.quick_actions = QToolBar()
        self.quick_actions.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.smart_cleanup = self.quick_actions.addAction("")
        self.smart_cleanup.triggered.connect(self._show_cleanup_highlight)
        self.show_duplicates = self.quick_actions.addAction("")
        self.show_duplicates.triggered.connect(lambda: self._open_cleanup_page(DUPLICATES_PAGE))
        self.show_dashboard = self.quick_actions.addAction("")
        self.show_dashboard.triggered.connect(lambda: self.tabs.setCurrentIndex(DASHBOARD_TAB))
        # The overview and duplicates are sidebar entries of their own; the bar keeps the actions (UI plan #307).
        for duplicate in (self.show_duplicates, self.show_dashboard):
            duplicate.setVisible(False)
        self.quick_actions.hide()
        self.header = ResultHeader(self.overview, self.quick_actions)
        self.header.strip.entry_requested.connect(self._strip_entry)
        self.selection_changed.connect(self.header.strip.mark)

    def _assemble_dashboard(self) -> None:
        self.dashboard = ScanDashboard(self)
        self.tabs.addTab(self.dashboard, "")
        self.dashboard.summary.problems_requested.connect(lambda: self.tabs.setCurrentIndex(PROBLEMS_TAB))
        self.dashboard.summary.metric_requested.connect(self._open_metric)
        self.dashboard.folder_requested.connect(self._dashboard_folder)
        self.dashboard.cards.target_requested.connect(self.open_target)
        self.cleanup.summary_changed.connect(self._render_dashboard)
        self.tabs.currentChanged.connect(self._analysis_page_changed)

    def _assemble_metrics(self, layout: QVBoxLayout) -> None:
        self.metrics = QLabel()
        self.metrics.setWordWrap(True)
        self.metrics.setTextFormat(Qt.PlainText)
        self.metrics.hide()
        layout.addWidget(self.metrics)
        self.cleanup.summary_changed.connect(lambda: self.search.observed(
            "cleanup", self.cleanup.groups if self.cleanup.proposal_summary is not None else None))
        self.duplicates.summary_changed.connect(lambda: self.search.observed(
            "duplicates", self.duplicates.verified_groups))
        self.cleanup.summary_changed.connect(self._update_metrics)
        self.duplicates.summary_changed.connect(self._update_metrics)

    def _assemble_lazy_tabs(self) -> None:
        """The tabs that read only while shown: Users, Programs, AI and Git."""
        for index, panel in ((USERS_TAB, self.users), (PROGRAMS_TAB, self.programs),
                             (AI_TAB, self.ai), (GIT_TAB, self.git)):
            panel.layout().setContentsMargins(0, 0, 0, 0)  # every page starts at the same edge
            self.tabs.addTab(panel, "")
            self.tabs.currentChanged.connect(lambda current, tab=index, widget=panel: widget.set_active(current == tab))
        for view in (self.ai.view, self.git.view):
            view.customContextMenuRequested.connect(lambda point, widget=view: self._menu_for(widget, point))

    def _assemble_navigation(self, layout: QVBoxLayout) -> None:
        """Navigation rail beside three resizable panes for folders, analysis and details.

        The empty panes are attached first and the large parts (every analysis page, the tree, the
        details) go into them last: each reparenting restyles the whole moved subtree, and building
        bottom-up moved the analysis pages three times per window.
        """
        self.tabs.setObjectName("result_pages")  # no frame of its own: every list and card on a page has one
        self.tabs.tabBar().hide()
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._add_hosted_pages()
        self.navigation = ResultNavigation(self.tabs, icons=_TAB_ICONS, settings=self._navigation_settings,
                                           launchers=LAUNCHERS)
        self.navigation.launch_requested.connect(self.open_target)
        self.cleanup_pages.currentChanged.connect(lambda page: self.navigation.show_part(
            CLEANUP_TAB, "duplicates" if page == DUPLICATES_PAGE else None))
        self._analysis_hint = QLabel()
        self._analysis_hint.setWordWrap(True)
        self._analysis_hint.setTextFormat(Qt.TextFormat.PlainText)
        self._analysis_hint.setProperty("role", "caption")
        splitter = self._assemble_panes(layout)
        self._fill_navigation_pane()
        self._fill_info_pane()
        for target in (self.tree.viewport(), self.contents.view.viewport(), self.contents.tiles.viewport(),
                       self.charts.treemap, self.charts.bars, self.charts.sunburst, self.charts.tree):
            target.installEventFilter(self)
        self.overview.problems_requested.connect(lambda: self.tabs.setCurrentIndex(PROBLEMS_TAB))
        self.tabs.currentChanged.connect(self._responsive_layout)
        self.navigation.width_changed.connect(self._responsive_layout)
        splitter.splitterMoved.connect(lambda _position, _index: self._fit_tree_name())
        self._responsive_layout()
        text_size_controller().changed.connect(self._responsive_layout)
        palette_controller().changed.connect(self._palette_changed)

    def _add_hosted_pages(self) -> None:
        """The pages whose content comes from elsewhere: tasks, scan history, media and the review list."""
        self.tasks_page = QWidget()  # the window puts its task center here (``host_tasks``)
        self.tasks_page.setLayout(QVBoxLayout())
        self.tasks_page.layout().setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.tasks_page, "")  # TASKS_TAB
        self.history_page = QWidget()  # the scan history of the selected folder (``host_history``)
        self.history_page.setLayout(QVBoxLayout())
        self.history_page.layout().setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.history_page, "")  # HISTORY_TAB
        self._build_media_page()  # MEDIA_TAB, then REVIEW_TAB, the last page
        self.tabs.currentChanged.connect(self._history_shown)

    def _assemble_panes(self, layout: QVBoxLayout) -> QSplitter:
        """The page list at full height, and beside it the header over the three resizable panes."""
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._panes = QHBoxLayout()
        layout.addLayout(self._panes, 1)
        self._panes.setSpacing(10)
        self._panes.addWidget(self.navigation)
        body = QVBoxLayout()
        body.setSpacing(8)
        body.addWidget(self.header)
        body.addWidget(splitter, 1)
        self._panes.addLayout(body, 1)
        self.header.host_switches((self.navigation.tree, self.navigation.details))
        self._left = QWidget()
        center = QWidget()
        self._analysis = ScrollingPage(center)
        self.info_pane = QScrollArea()
        for pane in (self._left, self._analysis, self.info_pane):
            splitter.addWidget(pane)
        splitter.setChildrenCollapsible(False)
        for pane, stretch in enumerate((0, 1, 0)):  # a wider window widens the open folder's list
            splitter.setStretchFactor(pane, stretch)
        self._splitter_initialized = False
        self._tree_name_width = 0  # the last width ``_fit_tree_name`` gave the tree's name column
        self._restored_shares: tuple[float, ...] | None = None  # a saved layout, applied at the first display
        self.splitter = splitter
        column = QVBoxLayout(center)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self._scope_button, 0, Qt.AlignmentFlag.AlignRight)
        column.addWidget(self.tabs, 1)
        return splitter

    def _fill_navigation_pane(self) -> None:
        """Keep the tree and details independently available from the navigation rail."""
        column = QVBoxLayout(self._left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.tree_filter.line)
        column.addWidget(self.tree, 1)
        self._pane_choices: dict[QToolButton, bool] = {}
        self._pane_auto = []
        for button, pane in ((self.navigation.tree, self._left), (self.navigation.details, self.info_pane)):
            if self._navigation_settings is not None:
                choice = self._navigation_settings.value(self._pane_key(button))
                if choice in ("show", "hide"):
                    self._pane_choices[button] = choice == "show"
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
            action = button.addAction(tr("pane_auto"))
            action.triggered.connect(lambda _checked=False, source=button: self._choose_pane(source, None))
            self._pane_auto.append(action)
            button.toggled.connect(pane.setVisible)
            button.clicked.connect(lambda checked, source=button: self._choose_pane(source, checked))

    def _pane_key(self, button: QToolButton) -> str:
        return "panes/tree" if button is self.navigation.tree else "panes/details"

    def _choose_pane(self, button: QToolButton, checked: bool | None) -> None:
        if checked is None:
            self._pane_choices.pop(button, None)
            if self._navigation_settings is not None:
                self._navigation_settings.remove(self._pane_key(button))
        else:
            self._pane_choices[button] = checked
            if self._navigation_settings is not None:
                self._navigation_settings.setValue(self._pane_key(button), "show" if checked else "hide")
        self._responsive_layout()

    def _fill_info_pane(self) -> None:
        """The selection's details first, then what stands out in the scan and its capacity; it scrolls.

        The scan's totals are in the header above every page, so the pane no longer repeats them.
        """
        pane = self.info_pane
        pane.setWidgetResizable(True)
        pane.setFrameShape(QScrollArea.Shape.NoFrame)
        pane.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        pane.setMinimumWidth(text_scaled(_INFO_PANE_MINIMUM))
        body = QWidget()
        body.setObjectName("details_pane")
        pane.setWidget(body)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 4, 0)
        column.setSpacing(10)
        self.summary.setWordWrap(True)
        self.reader_notice = QLabel()  # why a Windows scan read its folders the slow way, when it did
        self.reader_notice.setWordWrap(True)
        self.reader_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.reader_notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.reader_notice.setProperty("role", "notice")
        self.reader_notice.hide()
        self.saved_notice = _notice_label()  # that a kept result was opened, and when it was scanned
        for widget in (self.saved_notice, self.reader_notice, self.details, self.highlights, self.capacity,
                       self.summary):
            column.addWidget(widget)
        column.addWidget(self._analysis_hint)
        column.addStretch(1)
        # Tab goes down the pane in the order it is read: the selection's details, then the highlights.
        previous: QWidget = self.tree
        for widget in (child for child in self.details.findChildren(QWidget)
                       if child.focusPolicy() & Qt.FocusPolicy.TabFocus):
            QWidget.setTabOrder(previous, widget)
            previous = widget

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: another theme draws the clean-up icon in its own text colour."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "smart_cleanup"):
            self.smart_cleanup.setIcon(palette_icon("cleanup", self.palette()))

    def _palette_changed(self, _name: str) -> None:
        self.charts.invalidate()
        self._show_legend()

    def _responsive_layout(self) -> None:
        """Reserve space for the open view, folding details first unless the user chose otherwise."""
        viewport = self.parentWidget()
        width = viewport.width() if viewport is not None else self.width()
        compact = width < text_scaled(_COMPACT_NAVIGATION_WIDTH)
        if compact != self.navigation.compact:
            direction = QHBoxLayout.Direction
            self._panes.setDirection(direction.TopToBottom if compact else direction.LeftToRight)
            self.navigation.set_compact(compact)
            if compact:
                self.navigation.take_switches()
            else:
                self.header.host_switches((self.navigation.tree, self.navigation.details))
        margins = self.layout().contentsMargins()
        room = width - margins.left() - margins.right()
        if not compact:
            room -= self.navigation.width() + self._panes.spacing()
        tree, details = self.navigation.tree, self.navigation.details
        handle = self.splitter.handleWidth()
        info_width = min(text_scaled(_INFO_PANE_MINIMUM), max(0, room // 2))
        self.info_pane.setMinimumWidth(info_width)
        if self._pane_choices.get(details):
            room -= info_width + handle
        reserved = self._left.minimumSizeHint().width() + handle if self._pane_choices.get(tree) else 0
        minimum = text_scaled(_ANALYSIS_MINIMUM)
        self._analysis.setMinimumWidth(max(0, min(room - reserved, minimum)))
        room -= max(minimum, self._analysis.widget().minimumSizeHint().width())
        tree_width = text_scaled(_TREE_PANE_MINIMUM) + handle
        dashboard = self.tabs.currentIndex() == DASHBOARD_TAB
        self.header.show_figures(not dashboard)  # the overview opens with the same figures and strip, large
        tree.setChecked(self._pane_choices.get(tree, room >= tree_width and not (dashboard and compact)))
        if tree.isChecked():
            room -= tree_width
        # The details pane repeats the scan's totals: shown by default beside the folder views only, so the
        # other pages get the width (UI plan #307). A pane the user opened or closed keeps that choice.
        folder_view = self.tabs.currentIndex() in (CONTENTS_TAB, CHART_TAB)
        details.setChecked(self._pane_choices.get(details, folder_view and room >= info_width + handle))

    def _update_overview(self) -> None:
        self._update_metrics()
        self._render_dashboard()
        outcome = self._outcome
        root = outcome.result.root if outcome is not None else self.tree_model.root
        if outcome is not None:
            state = "partial" if outcome.partial or outcome.result.errors else "complete"
        else:
            state = "live" if self.scan_bar.isVisibleTo(self) else "empty"
        self.overview.show_totals(root, state, len(outcome.result.errors) if outcome else 0)
        self.header.show_scan(root)
        folders = outcome.top_folders if outcome is not None else None
        if root is not None and folders is not None:
            folders = tuple(node for node in folders if node.parent is root)
        coverage = outcome.capacity.coverage if outcome is not None and outcome.capacity is not None else None
        self.highlights.show_scan(folders, state, coverage)
        files = tuple(outcome.largest[:_HIGHLIGHT_FILES]) if outcome is not None else ()
        self.highlights.show_files(files, self._adviser)
        self._analysis_hint.setText(tr("overview_live_hint" if outcome is None else "overview_result_hint"))

    def _analysis_page_changed(self) -> None:
        # Keep a page chosen during the scan, including a return to Contents.
        self._initial_page_pending = False
        self._render_dashboard()

    def _render_dashboard(self) -> None:
        if self.tabs.currentIndex() == DASHBOARD_TAB:
            self.dashboard.render()

    def _open_metric(self, key: str) -> None:
        if self._outcome is None:
            return
        if key == "allocated":
            self.capacity.details.click()
        elif key == "folders":
            self._dashboard_folder(self._outcome.result.root)
        elif key == "size":
            self.tabs.setCurrentIndex(CHART_TAB)
        elif key == "files":
            self.show_all_largest()
            self.tabs.setCurrentIndex(LARGEST_TAB)

    def host_tasks(self, center: QWidget) -> None:
        """Show the window's task center as the task page of this workspace."""
        self.tasks_page.layout().addWidget(center)

    def host_history(self, dialog: QWidget) -> None:
        """Show ``dialog`` (a HistoryDialog made a widget) as the history page, replacing an older one."""
        self.clear_history()
        self.history_page.layout().addWidget(dialog)
        self.tabs.setCurrentWidget(self.history_page)

    def history_view(self) -> QWidget | None:
        """The history shown on the history page, if any."""
        layout = self.history_page.layout()
        return layout.itemAt(0).widget() if layout.count() else None

    def clear_history(self, *, wait: bool = True) -> None:
        """Stop and remove the hosted history (a new scan or closing the window).

        Without ``wait`` its canceled reader may still be busy; the hidden view then stays until that has ended.
        """
        view = self.history_view()
        if view is not None:
            view.shutdown(wait=wait)
            self.history_page.layout().removeWidget(view)
            view.hide()
            retire_widget(view, self)

    def _history_shown(self, index: int) -> None:
        if index == HISTORY_TAB and self.history_view() is None:
            self.tool_requested.emit("history")  # the window builds it for the selected folder
        # The media page holds scans and file operations while open, so only its own button opens it: passing
        # through the page from the navigation no longer locked scanning (UI review, U-20261219-09).

    def _build_media_page(self) -> None:
        """The media page and, after it, the review queue page."""
        self.media_page = QWidget()  # pictures and videos of the scan (``host_media``)
        self.media_page.setLayout(QVBoxLayout())
        self.media_page.layout().setContentsMargins(0, 0, 0, 0)
        self.media_waiting = QWidget()  # what the page does, and the button that opens it
        intro = QVBoxLayout(self.media_waiting)
        intro.addStretch(1)
        self._media_intro = QLabel()
        self._media_intro.setWordWrap(True)
        self._media_intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.media_open = QPushButton()
        self.media_open.clicked.connect(lambda: self.tool_requested.emit("media"))
        intro.addWidget(self._media_intro)
        intro.addWidget(self.media_open, 0, Qt.AlignmentFlag.AlignHCenter)
        intro.addStretch(2)
        self.media_page.layout().addWidget(self.media_waiting)
        self.tabs.addTab(self.media_page, "")
        self.review_page = QWidget()  # the window puts its review queue page here (``host_review``)
        self.review_page.setLayout(QVBoxLayout())
        self.review_page.layout().setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.review_page, "")

    def host_review(self, page: QWidget) -> None:
        """Show the window's review queue page (``gui/review_page.ReviewPage``) as a page of this workspace."""
        self.review_page.layout().addWidget(page)

    def review_view(self) -> QWidget | None:
        """The hosted review queue page, if any."""
        layout = self.review_page.layout()
        return layout.itemAt(0).widget() if layout.count() else None

    def host_media(self, dialog: QWidget) -> None:
        """Show ``dialog`` (a MediaDialog made a widget) as the media page; the window releases it on close."""
        self.media_waiting.hide()
        self.media_page.layout().addWidget(dialog)
        self.tabs.setCurrentWidget(self.media_page)

    def media_view(self) -> QWidget | None:
        """The media survey shown on the media page, if any."""
        layout = self.media_page.layout()
        return next((layout.itemAt(i).widget() for i in range(layout.count())
                     if layout.itemAt(i).widget() is not self.media_waiting), None)

    def release_media(self, dialog: QWidget) -> None:
        """Remove a closed media survey from its page (the window has already stopped it)."""
        self.media_page.layout().removeWidget(dialog)
        dialog.hide()
        self.media_waiting.show()

    def open_target(self, key: str) -> None:
        """Open a result page by key, the duplicate sub-page, or ask the window to open a tool."""
        if key in _TAB_ICONS:
            self.tabs.setCurrentIndex(_TAB_ICONS.index(key))
            if key == "media" and self.media_view() is None:
                self.tool_requested.emit("media")  # asked for by name (an overview card): open it in one click
            elif key == "cleanup":
                self.cleanup_pages.setCurrentIndex(SUGGESTIONS_PAGE)
        elif key == "duplicates":
            self.tabs.setCurrentIndex(CLEANUP_TAB)
            self.cleanup_pages.setCurrentWidget(self.duplicates)
        else:
            self.tool_requested.emit(key)

    def _strip_entry(self, node: Node) -> None:
        """A part of the space strip opens its entry where the page can show it, else in the folder's list."""
        if self.tabs.currentIndex() == CHART_TAB:
            self.charts.set_view_root(node if is_folder(node) else node.parent)
        else:
            self.tabs.setCurrentIndex(CONTENTS_TAB)
        self.select_node(node)

    def _dashboard_folder(self, folder: Node) -> None:
        self.tabs.setCurrentIndex(CONTENTS_TAB)
        self.select_node(folder)

    def _update_metrics(self) -> None:
        """Keep logical proposals and duplicates distinct from volume capacity."""
        outcome = self._outcome
        # The text line repeated the overview's numbers (and called problems "issues"): it stays hidden, its
        # text kept for reading aloud and exports only (UI plan #307).
        self.metrics.hide()
        if outcome is None:
            return
        capacity = outcome.capacity
        proposals = self.cleanup.display_summary

        def amount(value: int | None) -> str:
            return format_size(value, self._unit) if value is not None else "—"

        self.metrics.setText(tr("clean_metrics", used=amount(capacity.used if capacity else None),
                                free=amount(capacity.free if capacity else None),
                                cleanup=amount(proposals[1] if proposals else None),
                                copies=amount(self.duplicates.extra_bytes),
                                errors=format_count(len(outcome.result.errors))))

    def _refresh_advice(self) -> None:
        """Answer *can it go?* again once the clean-up suggestions of the scan on screen changed.

        Building the adviser reads the suggested entries only (no tree walk); an unchanged result is
        skipped, since the panel also announces unit and language changes.
        """
        groups = self.cleanup.groups if self.cleanup.proposal_summary is not None else None
        if groups is self._advice_groups and self._adviser.ready == (groups is not None):
            return
        self._advice_groups = groups
        self._adviser = Adviser(self._places, groups)
        for model in (self.largest_model, self.search_model):
            model.set_adviser(self._adviser)
        self.tree_model.set_adviser(self._adviser)
        self.details.set_adviser(self._adviser)
        self._update_overview()

    def _show_cleanup_highlight(self) -> None:
        self._open_cleanup_page(SUGGESTIONS_PAGE)

    def _open_cleanup_page(self, page: int) -> None:
        self.tabs.setCurrentIndex(CLEANUP_TAB)
        self.cleanup_pages.setCurrentIndex(page)

    def _build_type_locations(self) -> QWidget:
        self.type_locations_model = TypeLocationsModel(self)
        self.type_locations_table, _ = self._build_table(self.type_locations_model, 1)
        header = self.type_locations_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 95), (2, 60), (3, 80)):
            self.type_locations_table.setColumnWidth(column, text_scaled(width))
        self.type_locations_table.setItemDelegateForColumn(0, PathTailDelegate(self.type_locations_table))
        self._type_locations_label = QLabel()
        self._type_locations_pane = _column(self._type_locations_label, self.type_locations_table)
        self._type_locations_pane.hide()
        self.largest_cards = CardSwitch(self.largest_table, "largest", empty_text=self._largest_empty_text)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.largest_cards)
        splitter.addWidget(self._type_locations_pane)
        splitter.setSizes([300, 150])
        return splitter

    def _tree_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        node = current.data(NODE_ROLE) if current.isValid() else None
        self._open_for(node if isinstance(node, Node) else None)
        self.charts.set_selected(node)
        self.selection_changed.emit(node)
        if self._scope_button.isChecked():
            self._scope_timer.start()  # moving through the tree with the arrow keys recomputes once, at the end

    def _choose_chart(self, mode: str) -> None:
        self.set_chart_mode(mode)
        self.chart_setting_changed.emit("chart_mode", mode)

    def _choose_levels(self) -> None:
        levels = self._levels_combo.currentData()
        if levels is not None and levels != self.charts.treemap.levels:
            self.charts.treemap.set_levels(int(levels))
            self.chart_setting_changed.emit("treemap_levels", int(levels))

    def _choose_colours(self) -> None:
        mode = self._colours_combo.currentData()
        if mode is not None and mode != self.charts.treemap.colour_mode:
            self.charts.set_colour_mode(str(mode))
            self.chart_setting_changed.emit("treemap_colours", str(mode))
            self._update_chart_controls()
            self._update_texts()

    def _choose_tree_orientation(self) -> None:
        orientation = self._tree_orientation_combo.currentData()
        if orientation is not None and orientation != self.charts.tree.orientation:
            self.charts.tree.set_orientation(str(orientation))
            self.chart_setting_changed.emit("tree_orientation", str(orientation))

    def _update_chart_controls(self) -> None:
        """Show shared colour choices for treemap/sunburst, and the matching legend."""
        treemap_on_screen = self.charts.mode == TREEMAP
        self._treemap_options.setVisible(self.charts.mode in (TREEMAP, SUNBURST))
        self._levels_label.setVisible(treemap_on_screen)
        self._levels_combo.setVisible(treemap_on_screen)
        self._tree_options.setVisible(self.charts.mode == TREE)
        by_folder = self.charts.mode == TREE or (self.charts.mode in (TREEMAP, SUNBURST)
                                                  and self.charts.treemap.colour_mode == BY_FOLDER)
        self._legend.setVisible(not by_folder)
        self._show_legend()

    def _compare_failed(self, reason: str) -> None:
        self._render_dashboard()
        self._reveal_changes = False  # nothing new is coming to be revealed
        self.compare_failed.emit(reason)

    def _changes_shown(self, shown: bool) -> None:
        self._render_dashboard()
        self.charts.set_changes(self.changes.changes)
        self._show_legend()
        self.tabs.setTabVisible(CHANGES_TAB, shown)
        self.navigation.refresh()
        if shown and self._reveal_changes:
            self.tabs.setCurrentIndex(CHANGES_TAB)
        self._reveal_changes = False

    def _treemap_clicked(self, node: Node) -> None:
        self.select_node(node)

    def _treemap_root_changed(self, node: Node | None) -> None:
        self.breadcrumbs.visit(node)
        self._treemap_up.setEnabled(node is not None and node.parent is not None)

    def _table_activated(self, table: QAbstractItemView, index: QModelIndex) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.select_node(node)

    def _menu_for(self, view: QAbstractItemView, point: QPoint) -> None:
        index = view.indexAt(point)
        node = index.data(NODE_ROLE) if index.isValid() else None
        if not isinstance(node, Node):
            return
        picked = self.tree_filter.selected_nodes() if view is self.tree else _selected_in(view)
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

    def _assemble_type_and_age_pages(self) -> None:
        """The type list under its ring chart, and the age list above the modification heat map."""
        self.types_cards = CardSwitch(self.types_table, "types", corner=self._types_combo,
                                      empty_text=self._types_empty_text)
        self.type_ring = RingChart()
        self.type_ring.setAccessibleName(tr("chart_types_title"))
        self.type_ring.slice_chosen.connect(self._type_slice_chosen)
        self.tabs.addTab(_column(self.type_ring, self._types_filter, self.types_cards), "")
        self.age_cards = CardSwitch(self.age_table, "age")
        for cards, key in ((self.types_cards, "summary_open_type"), (self.age_cards, "summary_open_age")):
            cards.menu_requested.connect(  # the tiles share the table's model, selection and menu
                lambda view, point, cards=cards, key=key: show_summary_menu(
                    view, point, open_key=key, open_row=lambda: cards.table.doubleClicked.emit(view.currentIndex()),
                    export=self.export_list_requested.emit, copy_from=cards.table))
        self.modified_map = ModifiedPanel()
        self.modified_map.day_chosen.connect(self.show_files_of_day)
        self.tabs.addTab(_column(self.age_cards, self.modified_map), "")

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

    # --- texts ------------------------------------------------------------

    def _fill_types_combo(self) -> None:
        current = self._types_combo.currentData()
        self._types_combo.blockSignals(True)
        self._types_combo.clear()
        self._types_combo.addItem(tr("types_all"), "")
        for category in CATEGORIES:
            self._types_combo.addItem(tr(f"category_{category}"), category)
        position = self._types_combo.findData(current) if current else 0
        self._types_combo.setCurrentIndex(max(0, position))
        self._types_combo.blockSignals(False)

    def _update_texts(self) -> None:
        self._update_scope_button()
        errors = len(self._outcome.result.errors) if self._outcome else 0
        titles = ("tab_contents", "tab_chart", "tab_largest", "tab_search", "tab_cleanup", "tab_types", "tab_age",
                  "tab_changes")
        for position, key in enumerate(titles):
            self.tabs.setTabText(position, tr(key))
        self.cleanup_pages.setTabText(SUGGESTIONS_PAGE, tr("cleanup_suggestions"))
        self.cleanup_pages.setTabText(DUPLICATES_PAGE, tr("tab_duplicates"))
        self.tabs.setTabText(PROBLEMS_TAB, tr("tab_problems_count", count=errors) if errors else tr("tab_problems"))
        self.tabs.setTabText(USERS_TAB, tr("tab_users"))
        self.tabs.setTabText(PROGRAMS_TAB, tr("tab_programs"))
        self.tabs.setTabText(AI_TAB, tr("tab_ai"))
        self.tabs.setTabText(GIT_TAB, tr("tab_git"))
        self.tabs.setTabText(DASHBOARD_TAB, tr("interface_overview"))
        self.tabs.setTabText(TASKS_TAB, tr("action_tasks").rstrip("….").rstrip("…"))
        self.tabs.setTabText(HISTORY_TAB, tr("action_history").rstrip("….").rstrip("…"))
        self.tabs.setTabText(MEDIA_TAB, tr("action_media_distribution").rstrip("….").rstrip("…"))
        self.tabs.setTabText(REVIEW_TAB, tr("nav_review"))
        if (review := self.review_view()) is not None:
            review.retranslate()
        self._media_intro.setText(tr("media_page_waiting"))
        self.media_open.setText(tr("media_page_open"))
        self.navigation.refresh()
        self._focus_label.setText(tr("largest_focus", what=self._focus_text()) if self._focus else "")
        self._problems_bar.setVisible(bool(errors) and elevation.can_elevate())
        self._show_legend()
        self.summary.setText(self._summary_text())
        self._update_reader_notice()
        older = self._outcome is not None and not self._outcome.current
        for label, wanted in ((self.older_notice, older), (self.saved_notice, not older)):
            label.setText(notice_text(self._outcome) if wanted else "")
            label.setVisible(bool(label.text()))
        self._update_overview()
        for hint in self._empty_hints:
            hint.refresh()
        for cards in (self.problems_cards, self.largest_cards, self.types_cards):  # ages always list five rows
            cards.refresh_hint()

    def _update_reader_notice(self) -> None:
        """Say when a scan read its folders in Python although a faster reader exists, and why.

        The reason is recorded by the scan (``ScanResult.slow_reason``): nothing is asked of the disk here.
        """
        result = self._outcome.result if self._outcome is not None else None
        reason = result.slow_reason if result is not None else ""
        if reason not in _SLOW_REASONS or result is None:
            self.reader_notice.hide()
            return
        why = tr(f"reader_slow_{reason}", detail=result.slow_detail)
        self.reader_notice.setText(tr("reader_slow", why=why))
        self.reader_notice.setToolTip(result.slow_detail)
        self.reader_notice.show()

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

    def _largest_filter_row(self) -> QWidget:
        """The filter and, while it holds text, a button that carries it to Search over the whole scan."""
        self._largest_search = QPushButton()  # the list holds only the largest files (UI plan #309)
        self._largest_search.hide()
        self._largest_filter.textChanged.connect(lambda text: self._largest_search.setVisible(bool(text.strip())))
        self._largest_search.clicked.connect(self._search_whole_scan)
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._largest_filter, 1)
        layout.addWidget(self._largest_search)
        return box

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

    def _summary_text(self) -> str:
        outcome = self._outcome
        root = outcome.result.root if outcome is not None else self.tree_model.root
        if root is None:
            return ""
        self.summary.setToolTip(node_path(root))
        values = {"path": html.escape(self._fitting_path(node_path(root))),
                  "size": format_size(root.size, self._unit),
                  "allocated": format_size(root.allocated, self._unit), "files": format_count(root.file_count),
                  "folders": format_count(root.dir_count)}
        if outcome is None:
            return tr("summary_live", **values)
        key = "summary_partial" if outcome.partial else "summary"
        text = tr(key, time=format_duration(outcome.result.elapsed), **values)
        if root.path is None:
            text += "<br>" + html.escape(tr("multi_hint"))
        if outcome.result.hard_links is not None:
            info = outcome.result.hard_links
            text += "<br>" + tr("hard_links_summary", size=format_size(root.accounted_size, self._unit),
                                allocated=format_size(root.accounted_allocated, self._unit),
                                aliases=format_count(info.aliases),
                                unknown=format_count(info.unknown))
        return text

    def _fitting_path(self, path: str) -> str:
        """``path`` shortened in the middle to half the summary line's width (it is shown in bold)."""
        font = QFont(self.summary.font())
        font.setBold(True)
        room = max(self.summary.width() // 2, 160)
        return QFontMetrics(font).elidedText(path, Qt.TextElideMode.ElideMiddle, room)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: fit the scanned path in the summary line again."""
        super().resizeEvent(event)
        self.summary.setText(self._summary_text())
        if hasattr(self, "navigation"):
            self._responsive_layout()

    def showEvent(self, event: QShowEvent) -> None:
        """Qt: allocate the first split using the actual available width; later user adjustments persist."""
        super().showEvent(event)
        if self.parentWidget() is not None:
            self.parentWidget().installEventFilter(self)
        self._responsive_layout()
        QTimer.singleShot(0, self._initialize_splitter)

    def _initialize_splitter(self) -> None:
        if self._splitter_initialized or not self.isVisible():
            return
        if self._restored_shares is not None and self._apply_shares(_SETTLE_PASSES, None):
            return
        self._splitter_initialized = True
        width = self.splitter.width()
        # The tree keeps its names and sizes readable; the open folder's tiles take what is left.
        readable = self.tree.columnWidth(0) + self.tree.columnWidth(SIZE) + text_scaled(_TREE_PANE_SLACK)
        left = max(round(width * _PANE_SHARES[0]), min(readable, width * 2 // 5))
        right = round(width * _PANE_SHARES[2])
        self.splitter.setSizes([left, max(width - left - right, 0), right])

    def _apply_shares(self, passes: int, width: int | None) -> bool:
        """Divide the panes as the saved layout did, again each pass until the page's width settles.

        The first display can still change the width once or twice; applied once, the middle pane alone
        took that change. False when no visible pane has a saved share.
        """
        if self._splitter_initialized or not self.isVisible():
            return True
        shown = [share if not self.splitter.widget(pane).isHidden() else 0.0
                 for pane, share in enumerate(self._restored_shares or ())]
        if sum(shown) <= 0:  # a hidden pane keeps no width; the others share it as they did
            return False
        space = sum(self.splitter.sizes()) or self.splitter.width()  # the panes' own width, without handles
        self.splitter.setSizes([round(space * share / sum(shown)) for share in shown])
        if passes <= 0 or self.splitter.width() == width:
            self._splitter_initialized = True
        else:
            current = self.splitter.width()
            QTimer.singleShot(0, lambda: self._apply_shares(passes - 1, current))
        return True

    def _show_legend(self) -> None:
        """The chart's legend; by age its entries open the largest files of that age (UI plan #309)."""
        self._legend.set_items(self._legend_items())
        by_age = self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_AGE
        self._legend.set_keys([*AGES, ""] if by_age else ())

    def _legend_items(self) -> list[tuple[str, str]]:
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_AGE:
            self._legend.setToolTip(tr("age_colour_tip"))
            return ([(AGE_COLOURS[age], tr(f"age_{age}")) for age in AGES]
                    + [(UNKNOWN_AGE_COLOUR, tr("age_colour_unknown"))])
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_SIZE:
            self._legend.setToolTip(tr("size_colour_tip"))
            labels = []
            low = 0
            for limit, colour in SIZE_BANDS:
                text = (tr("size_band_below", size=format_size(limit, self._unit)) if low == 0 else
                        tr("size_band_above", size=format_size(low, self._unit)) if limit is None else
                        f"{format_size(low, self._unit)} – {format_size(limit, self._unit)}")
                labels.append((colour, text))
                low = limit or low
            return labels
        if self.charts.mode in (TREEMAP, SUNBURST) and self.charts.treemap.colour_mode == BY_CHANGE:
            self._legend.setToolTip(tr("change_colour_tip"))
            if self.changes.saved is None:
                return [(CHANGE_COLOURS[SAME], tr("change_colour_none"))]
            return [(colour, tr(f"change_colour_{kind}")) for kind, colour in CHANGE_COLOURS.items()]
        self._legend.setToolTip("")
        sizes = {stat.category: stat.size for stat in self._categories}
        parts = []
        for category in CATEGORIES:
            size = sizes.get(category)
            if size is None:
                continue
            colour = CATEGORY_COLOURS[category]
            label = f"{tr(f'category_{category}')} ({format_size(size, self._unit)})"
            parts.append((colour, label))
        return parts


def _shape_columns(view: QTreeView) -> None:
    """The tree's column widths and order (advice beside the size), shared by the open folder's list."""
    header = view.header()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(40)
    for column, width in _TREE_COLUMN_WIDTHS.items():
        view.setColumnWidth(column, text_scaled(width))
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
    view.setColumnWidth(0, text_scaled(250))
    header.moveSection(header.visualIndex(ADVICE), 2)


def _stretch_share(table: QTableView, column: int) -> None:
    """Draw ``column`` as share bars and give it the spare width, which a count at the end only leaves empty."""
    table.setItemDelegateForColumn(column, ShareBarDelegate(table))
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)


def _pane_count(state: QByteArray) -> int:
    """The number of panes a saved ``QSplitter`` state holds sizes for (0 when it is not one)."""
    return len(_pane_sizes(state))


def _pane_sizes(state: QByteArray) -> tuple[int, ...]:
    """The pane sizes a saved ``QSplitter`` state holds (none when it is not one).

    Read from the state itself: a splitter not yet laid out reports sizes of its own, not the restored ones.
    """
    stream = QDataStream(state)
    stream.setVersion(QDataStream.Version.Qt_5_0)
    marker, version, count = stream.readInt32(), stream.readInt32(), stream.readUInt32()
    if stream.status() != QDataStream.Status.Ok or marker != _SPLITTER_MARKER or version < 0 or count > _MAX_PANES:
        return ()
    sizes = tuple(stream.readInt32() for _pane in range(count))  # -1: a pane Qt has not sized yet
    return sizes if stream.status() == QDataStream.Status.Ok else ()


def _show_sort(view_header: QHeaderView, column: int, order: Qt.SortOrder) -> None:
    """Show the shared model's new order in the other view's header without sorting it a second time."""
    if (view_header.sortIndicatorSection(), view_header.sortIndicatorOrder()) != (column, order):
        view_header.blockSignals(True)
        try:
            view_header.setSortIndicator(column, order)
        finally:
            view_header.blockSignals(False)
        view_header.viewport().update()


def _selected_in(view: QAbstractItemView) -> list[Node]:
    """The entries of the rows selected in ``view``."""
    nodes = (index.data(NODE_ROLE) for index in view.selectionModel().selectedRows(0))
    return [node for node in nodes if isinstance(node, Node)]


def _is_within(node: Node, branch: Node) -> bool:
    """Whether ``node`` is ``branch`` or lies beneath it."""
    current: Node | None = node
    while current is not None:
        if current is branch:
            return True
        current = current.parent
    return False


def _table(model: QSortFilterProxyModel) -> QTableView:
    table = QTableView()
    table.setModel(model)
    table.setSortingEnabled(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.verticalHeader().setVisible(False)
    compact_rows(table)
    table.horizontalHeader().setStretchLastSection(True)
    table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    return table


def _notice_label() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty("role", "notice")
    label.hide()
    return label


def _summary_label() -> QLabel:
    """The line over the tree; the scanned path in it is shortened to fit (``_summary_text``), so a long
    one never widens the window."""
    label = QLabel()
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


def _fill_combo(combo: QComboBox, items: list[tuple[str, object]], current: object) -> None:
    """Replace a combo box's items (text, data) without signalling, keeping ``current`` selected."""
    combo.blockSignals(True)
    combo.clear()
    for text, data in items:
        combo.addItem(text, data)
    combo.blockSignals(False)
    _select_data(combo, current)


def _select_data(combo: QComboBox, data: object) -> None:
    combo.blockSignals(True)
    combo.setCurrentIndex(max(0, combo.findData(data)))
    combo.blockSignals(False)


def _row(*widgets: QWidget) -> QWidget:
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch(1)
    return box


def _column(*widgets: QWidget) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 4, 0, 0)
    for widget in widgets:
        layout.addWidget(widget, 1 if isinstance(widget, (QTableView, ChartStack, CardSwitch)) else 0)
    return box
