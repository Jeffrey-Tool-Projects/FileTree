"""Pages, sizes and small widgets shared by the modules of the results page."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QDataStream, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QTableView, QTreeView, QVBoxLayout,
    QWidget,
)

from je_file_tree.core.node import Node
from je_file_tree.core.native_scan import DISABLED, INCOMPATIBLE, MISSING, REFUSED
from je_file_tree.core.scanner import SLOW_LAYOUT, SLOW_OPTIONS, SLOW_VOLUME
from je_file_tree.gui.cards import CardSwitch
from je_file_tree.gui.charts import ChartStack
from je_file_tree.gui.cleanup_tools import CleanupModel
from je_file_tree.gui.delegates import ShareBarDelegate
from je_file_tree.gui.tables import FileTypesModel, TableProxy
from je_file_tree.gui.text_scale import compact_rows, text_scaled
from je_file_tree.gui.tree_model import (
    ADVICE, ALLOCATED, DRIVE_SHARE, FILES, FOLDERS, MODIFIED, NEWEST, NODE_ROLE, SHARE, SIZE,
)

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
    """Include checked cleanup entries even when their rows have yet to load."""
    if isinstance(model := view.model(), CleanupModel):
        return model.panel._selected()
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
