"""Building the results page: the tree, the lists, their pages and the three panes."""

from __future__ import annotations

from PySide6.QtCore import QSettings, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSplitter, QTableView, QTabWidget, QToolBar, QToolButton, QTreeView, QVBoxLayout, QWidget,
)

from je_file_tree.core.advice import Adviser
from je_file_tree.core.analysis import CATEGORIES
from je_file_tree.core.formatting import format_count
from je_file_tree.core.node import Node
from je_file_tree.core.protected import protected_places
from je_file_tree.gui.layout_profiles import LAUNCHERS, PAGES as _TAB_ICONS
from je_file_tree.gui.chart_panels import ModifiedPanel
from je_file_tree.gui.insight_charts import RingChart
from je_file_tree.gui.cards import CardSwitch
from je_file_tree.gui.chart_palette import palette_controller
from je_file_tree.gui.charts import MODES as CHART_MODES
from je_file_tree.gui.charts import ChartStack
from je_file_tree.gui.chart_legend import ChartLegend
from je_file_tree.gui.delegates import PathTailDelegate, ShareBarDelegate
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from je_file_tree.gui.details_panel import DetailsPanel
from je_file_tree.gui.folder_contents import FolderContents
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.refresh_notice import RefreshNotice
from je_file_tree.gui.scan_dashboard import ScanDashboard
from je_file_tree.gui.result_navigation import ResultNavigation
from je_file_tree.gui.result_header import ResultHeader
from je_file_tree.gui.result_highlights import ResultHighlights
from je_file_tree.gui.cleanup_completion import CleanupCompletion
from je_file_tree.gui.scan_worker import AnalyseWorker, LARGEST_FILES_LIMIT
from je_file_tree.gui.scrolling_page import ScrollingPage
from je_file_tree.gui.summary_menu import show_summary_menu
from je_file_tree.gui.tables import (
    ChangesModel, LargestFilesModel, ProblemsModel, SORT_ROLE, TableProxy, TableSortProxy,
)
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tree_model import DRIVE_SHARE, SHARE, SIZE
from je_file_tree.gui.tree_filter import TreeFilter
from je_file_tree.gui.tree_columns import TreeColumns
from je_file_tree.gui.newest_column import NewestColumn
from je_file_tree.gui.drag_out import DragOut
from je_file_tree.gui.type_locations import TypeLocationsModel, TypeLocationsWorker
from je_file_tree.gui.ai_panel import AiPanel
from je_file_tree.gui.git_panel import GitPanel
from je_file_tree.gui.programs import ProgramsPanel
from je_file_tree.gui.users_panel import UsersPanel
from je_file_tree.gui.results_parts import (
    _AGE_SHARE_COLUMN, _column, _INFO_PANE_MINIMUM, _LARGEST_COLUMN_WIDTHS, _LARGEST_FOLDER_COLUMN,
    _LARGEST_SIZE_COLUMN, _notice_label, _PROBLEM_COLUMN_WIDTH, _row, _shape_columns, _show_sort, _stretch_share,
    _table, _TYPES_SHARE_COLUMN, AI_TAB, CHANGES_TAB, CLEANUP_TAB, DASHBOARD_TAB, DUPLICATES_PAGE, GIT_TAB,
    PROBLEMS_TAB, PROGRAMS_TAB, USERS_TAB,
)


class ResultsBuilding:
    """Part of ``ResultsView``: building the results page: the tree, the lists, their pages and the three panes."""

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
        # Qt's row map without per-row Python text checks cut the median time to restore
        # 100,000 change cards from 1.50 s to 0.11 s in five trials (U-20261228-21).
        proxy = TableSortProxy(self) if isinstance(model, ChangesModel) else TableProxy(self)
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
        host = self.tree.window()
        for widget in (child for child in self.details.findChildren(QWidget)
                       if child.focusPolicy() & Qt.FocusPolicy.TabFocus and child.window() is host):
            # The encoding combo's popup has a separate focus chain.
            QWidget.setTabOrder(previous, widget)
            previous = widget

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
