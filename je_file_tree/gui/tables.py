"""Flat result lists: the largest files, space per file type, and the entries that could not be read."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from PySide6.QtCore import (
    QAbstractTableModel, QAbstractItemModel, QModelIndex, QObject, QPersistentModelIndex,
    QSortFilterProxyModel, Qt,
)
from PySide6.QtGui import QColor

from je_file_tree.core.advice import Advice, Adviser
from je_file_tree.core.analysis import AGES, AgeStat, ExtensionStat
from je_file_tree.core.compare import FolderChange
from je_file_tree.core.formatting import (
    AUTO_UNIT,
    format_change,
    format_count,
    format_share,
    format_size,
    format_time,
)
from je_file_tree.core.node import Node
from je_file_tree.gui import advice_text
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.reasons import problem_text
from je_file_tree.gui.age_colours import AGE_COLOURS, UNKNOWN_AGE_COLOUR
from je_file_tree.gui.cards import TILE_ROLE, Tile
from je_file_tree.gui.change_colours import CHANGE_COLOURS, GREW, NEW, SAME, SHRANK
from je_file_tree.gui.entry_tiles import WARNING_TINT, category_kind, entry_kind
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE

SORT_ROLE = Qt.ItemDataRole.UserRole + 10
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_LAYOUT_SIGNATURE = ("QList<QPersistentModelIndex>", "QAbstractItemModel::LayoutChangeHint")

Row = TypeVar("Row")


def comparable(value: Any) -> Any:
    """Use QString's UTF-16 order for text, including supplementary filename characters."""
    return value.encode("utf-16-be", "surrogatepass") if isinstance(value, str) else value


@dataclass(frozen=True, slots=True)
class Column(Generic[Row]):
    """One column of a table: its translated title key, the text it shows and the value it sorts by."""

    title_key: str
    text: Callable[[Row], str]
    sort_value: Callable[[Row], Any]
    numeric: bool = False
    icon: Callable[[Row], Any] | None = None  # a marker in front of the text
    tip: Callable[[Row], str | None] | None = None  # this cell's own tooltip, instead of the row's


class _TableModel(QAbstractTableModel, Generic[Row]):
    """A read-only table over a list of rows."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[Row] = []
        self._filter_texts: dict[int, str] = {}  # row ordinal -> case-folded display text of every column
        self._order: Sequence[int] = range(0)
        self._sort_column = -1
        self._sort_order = Qt.SortOrder.AscendingOrder
        self.unit = AUTO_UNIT
        self._columns = self.build_columns()

    def build_columns(self) -> Sequence[Column[Row]]:
        """The columns of this table (called once)."""
        raise NotImplementedError

    def columns(self) -> Sequence[Column[Row]]:
        """The columns of this table."""
        return self._columns

    def set_rows(self, rows: Sequence[Row]) -> None:
        """Replace the rows."""
        self.beginResetModel()
        self._filter_texts = {}
        self._rows = list(rows)
        self._order = self._sorted_order(self._sort_column, self._sort_order, range(len(self._rows)))
        self.endResetModel()

    def rows(self) -> list[Row]:
        """A copy of the rows, in model order."""
        return [self._rows[row] for row in self._order]

    def row_at(self, row: int) -> Row | None:
        """The row object at ``row`` (None when out of range)."""
        return self._rows[self._order[row]] if 0 <= row < len(self._rows) else None

    def _sorted_order(self, column: int, order: Qt.SortOrder, rows: Sequence[int]) -> Sequence[int]:
        if column < 0:
            return range(len(self._rows))
        value = self._columns[column].sort_value
        def key(row: int) -> Any:
            return comparable(value(self._rows[row]))
        return sorted(rows, key=key, reverse=order == Qt.SortOrder.DescendingOrder)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        """Order captured rows with one key evaluation each, retaining persistent cells.

        Native Windows: Qt sorting 20,000 problem rows took 1.75 s. Keep Qt's filtering,
        but avoid its repeated Python data calls for every comparison (U-20261016-19).
        """
        if not -1 <= column < len(self._columns):
            return
        self._sort_column, self._sort_order = column, order
        self._apply_order(self._sorted_order(column, order, self._order))

    def _apply_order(self, replacement: Sequence[int]) -> None:
        """Install a completed row order while preserving selected cells and persistent indexes."""
        if replacement is self._order or list(replacement) == list(self._order):
            return
        hint = QAbstractItemModel.LayoutChangeHint.VerticalSortHint
        self.layoutAboutToBeChanged[_LAYOUT_SIGNATURE].emit([], hint)
        persistent = self.persistentIndexList()
        ordinals = [self._order[index.row()] for index in persistent]
        wanted = set(ordinals)
        positions = {ordinal: row for row, ordinal in enumerate(replacement) if ordinal in wanted}
        self._order = replacement
        self.changePersistentIndexList(persistent, [
            self.index(positions[ordinal], index.column())
            for index, ordinal in zip(persistent, ordinals, strict=True)
        ])
        self.layoutChanged[_LAYOUT_SIGNATURE].emit([], hint)

    def refresh(self) -> None:
        """Repaint every cell and header (after a unit or language change)."""
        self._filter_texts = {}
        if self._sort_column >= 0:
            self.sort(self._sort_column, self._sort_order)
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, self.columnCount() - 1))
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)

    def filter_text(self, row: int) -> str:
        """Every column's display text of model row ``row``, case-folded; cached until rows, unit or language change.

        Native Windows: Qt's own any-column filter called ``data`` for each of 4,000 cells and took up to
        94 ms per keystroke over the 1,000 largest files (U-20261017-74).
        """
        ordinal = self._order[row]
        text = self._filter_texts.get(ordinal)
        if text is None:
            item = self._rows[ordinal]
            text = "\x1f".join(column.text(item) for column in self._columns).casefold()
            self._filter_texts[ordinal] = text
        return text

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        """Qt: the number of rows."""
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        """Qt: the number of columns."""
        return 0 if parent.isValid() else len(self.columns())

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt: the translated column titles."""
        columns = self.columns()
        if orientation != Qt.Orientation.Horizontal or not 0 <= section < len(columns):
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return tr(columns[section].title_key)
        if role == Qt.ItemDataRole.TextAlignmentRole and columns[section].numeric:
            return _RIGHT
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        """Qt: what a cell shows."""
        row = self.row_at(index.row())
        if row is None or not index.isValid():
            return None
        column = self.columns()[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(row)
        if role == SORT_ROLE:
            return column.sort_value(row)
        if role == TILE_ROLE:
            return self.tile(row)
        if role == Qt.ItemDataRole.TextAlignmentRole and column.numeric:
            return _RIGHT
        return self._cell_data(column, row, role)

    def _cell_data(self, column: Column[Row], row: Row, role: int) -> Any:
        """A column's own marker or tooltip, else what the whole row answers (``extra_data``)."""
        if role == Qt.ItemDataRole.DecorationRole and column.icon is not None:
            return column.icon(row)
        if role == Qt.ItemDataRole.ToolTipRole and column.tip is not None:
            return column.tip(row)
        return self.extra_data(row, role)

    def extra_data(self, row: Row, role: int) -> Any:
        """Other roles a table supports (tooltips, the node behind a row...)."""
        return None

    def tile(self, _row: Row) -> Tile | None:
        """The card a row shows in a tiles view (None: its first columns, ``cards.RowTileDelegate``)."""
        return None


class TableSortProxy(QSortFilterProxyModel):
    """Let Qt map rows and the source table maintain their order."""

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        """Delegate result sorting without Qt comparing Python cell values repeatedly."""
        model = self.sourceModel()
        if isinstance(model, _TableModel):
            model.sort(column, order)
        else:
            super().sort(column, order)


class TableProxy(TableSortProxy):
    """Filter a captured result table while its source owns stable row sorting."""

    _needle: str | None = None

    def setFilterFixedString(self, pattern: str) -> None:  # noqa: N802 - Qt slot
        """Qt: filter on any column containing ``pattern``, matched against the source's cached row text."""
        self._needle = pattern.casefold()
        super().setFilterFixedString(pattern)

    def setFilterRegularExpression(self, pattern: object) -> None:  # noqa: N802 - Qt slot
        """Qt: any other filter kind uses Qt's own matching."""
        self._needle = None
        super().setFilterRegularExpression(pattern)

    def setFilterWildcard(self, pattern: str) -> None:  # noqa: N802 - Qt slot
        """Qt: any other filter kind uses Qt's own matching."""
        self._needle = None
        super().setFilterWildcard(pattern)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex | QPersistentModelIndex) -> bool:
        """Qt: one cached-text match per row instead of a ``data`` call for every cell."""
        model = self.sourceModel()
        needle = self._needle
        if (needle is None or not isinstance(model, _TableModel) or self.filterKeyColumn() != -1
                or source_parent.isValid()):
            return super().filterAcceptsRow(source_row, source_parent)
        return not needle or needle in model.filter_text(source_row)


class LargestFilesModel(_TableModel[Node]):
    """The largest files of the scan: how big each is beside the biggest, and whether it can go."""

    def __init__(self, parent: QObject | None = None) -> None:
        self._largest = 0
        self._adviser: Adviser | None = None
        super().__init__(parent)

    def set_rows(self, rows: Sequence[Node]) -> None:
        """Replace the rows; the size bars are relative to the biggest of them."""
        self._largest = max((node.size for node in rows), default=0)
        super().set_rows(rows)

    def set_adviser(self, adviser: Adviser | None) -> None:
        """Answer *can it go?* from ``adviser`` (None: the column stays empty)."""
        self._adviser = adviser
        self.refresh()

    def build_columns(self) -> Sequence[Column[Node]]:
        """Name, size, removal advice, folder, modified."""
        return (
            Column("column_name", lambda node: node.name, lambda node: node.name.lower()),
            Column("column_size", lambda node: format_size(node.size, self.unit), lambda node: node.size,
                   numeric=True),
            Column("column_advice", lambda node: self._advice(node, advice_text.label, ""),
                   lambda node: self._advice(node, lambda advice: advice.rank, -1),
                   icon=lambda node: self._advice(node, lambda advice: advice_text.dot(advice.kind), None),
                   tip=lambda node: self._advice(node, advice_text.summary, None)),
            Column("column_folder", _folder_of, _folder_of),
            Column("column_modified", lambda node: format_time(node.modified), lambda node: node.modified),
        )

    def extra_data(self, row: Node, role: int) -> Any:
        """The node itself, its full path as the tooltip and its size beside the biggest row's, for the bar."""
        if role == NODE_ROLE:
            return row
        if role == Qt.ItemDataRole.ToolTipRole:
            return row.path
        if role == SHARE_ROLE:
            return row.size / self._largest if self._largest > 0 else 0.0
        return None

    def tile(self, row: Node) -> Tile:
        """The file's kind icon, name, size and folder, a bar beside the biggest and its advice dot."""
        name, tint = entry_kind(row)
        dot = self._advice(row, lambda advice: advice_text.dot(advice.kind), None)
        answer = self._advice(row, advice_text.label, "")  # the dot's meaning in words, not by colour alone
        return Tile(name, tint, row.name, " · ".join(part for part in (format_size(row.size, self.unit), answer,
                                                                      _folder_of(row)) if part),
                    row.size / self._largest if self._largest > 0 else 0.0, dot=dot)

    def _advice(self, node: Node, show: Callable[[Advice], Any], missing: Any) -> Any:
        return missing if self._adviser is None else show(self._adviser.advice(node))


def display_path(path: str) -> str:
    """Show lone surrogates as in CSV before Qt can drop them from the name."""
    return path if path.isascii() else path.encode("utf-8", "backslashreplace").decode("utf-8")


class ChangesModel(_TableModel[FolderChange]):
    """How each folder changed since a saved scan: its size then and now."""

    def paths_in_ranges(self, ranges: Sequence[tuple[int, int]]) -> Iterator[str]:
        """Take paths in visible order from non-overlapping, half-open row ranges."""
        # For 100,000 selected changes on Windows this took 15 ms. Asking Qt to
        # construct an index for every selected row took 1.25 s.
        rows, order = self._rows, self._order
        return (rows[order[i]].path for start, end in sorted(ranges) for i in range(start, end))

    def build_columns(self) -> Sequence[Column[FolderChange]]:
        """Folder, before, now, change."""
        return (
            Column("column_folder", _change_folder, lambda change: change.path.lower()),
            Column("column_before", lambda change: self._size_or(change.before, "changes_new"),
                   lambda change: -1 if change.before is None else change.before, numeric=True),
            Column("column_now", lambda change: self._size_or(change.after, "changes_gone"),
                   lambda change: -1 if change.after is None else change.after, numeric=True),
            Column("column_change", lambda change: format_change(change.change, self.unit),
                   lambda change: change.change, numeric=True),
        )

    def extra_data(self, row: FolderChange, role: int) -> Any:
        """The folder's node (None when it is gone), and its path as the tooltip."""
        if role == NODE_ROLE:
            return row.node
        if role == Qt.ItemDataRole.ToolTipRole:
            path = row.node.path if row.node is not None else row.path
            return display_path(path) if path is not None else None
        return None

    def _size_or(self, size: int | None, missing_key: str) -> str:
        return tr(missing_key) if size is None else format_size(size, self.unit)

    def tile(self, row: FolderChange) -> Tile:
        """The folder, its size then and now, and the change in the colour the charts give it."""
        kind = NEW if row.before is None else SHRANK if row.change < 0 else GREW if row.change > 0 else SAME
        caption = f"{self._size_or(row.before, 'changes_new')} → {self._size_or(row.after, 'changes_gone')}"
        return Tile("changes", QColor(CHANGE_COLOURS[kind]), _change_folder(row),
                    f"{caption} · {format_change(row.change, self.unit)}")


class FileTypesModel(_TableModel[ExtensionStat]):
    """Space taken per extension."""

    def __init__(self, parent: QObject | None = None) -> None:
        self._total = 0
        super().__init__(parent)

    def set_rows(self, rows: Sequence[ExtensionStat]) -> None:
        """Replace the rows; shares are relative to their sum."""
        self._total = sum(stat.size for stat in rows)
        super().set_rows(rows)

    def build_columns(self) -> Sequence[Column[ExtensionStat]]:
        """Extension, type, size, share, files."""
        return (
            Column("column_extension", _extension_text, lambda stat: stat.extension),
            Column("column_type", lambda stat: tr(f"category_{stat.category}"), lambda stat: stat.category),
            Column("column_size", lambda stat: format_size(stat.size, self.unit), lambda stat: stat.size,
                   numeric=True),
            Column("column_share_total", lambda stat: format_share(self._share(stat)), lambda stat: stat.size,
                   numeric=True),
            Column("column_files", lambda stat: format_count(stat.count), lambda stat: stat.count, numeric=True),
        )

    def extra_data(self, row: ExtensionStat, role: int) -> Any:
        """The share of the total, for the bar."""
        if role == SHARE_ROLE:
            return self._share(row)
        return None

    def _share(self, stat: ExtensionStat) -> float:
        return stat.size / self._total if self._total else 0.0

    def tile(self, row: ExtensionStat) -> Tile:
        """The extension in its type group's icon and colour, its size and file count, its share."""
        name, tint = category_kind(row.category)
        caption = f"{tr(f'category_{row.category}')} · {format_size(row.size, self.unit)} · " + tr(
            "tile_files", files=format_count(row.count))
        return Tile(name, tint, _extension_text(row), caption, self._share(row), format_share(self._share(row)))


class AgeModel(_TableModel[AgeStat]):
    """Space taken per age group (time since files last changed)."""

    def __init__(self, parent: QObject | None = None) -> None:
        self._total = 0
        super().__init__(parent)

    def set_rows(self, rows: Sequence[AgeStat]) -> None:
        """Replace the rows; shares are relative to their sum."""
        self._total = sum(stat.size for stat in rows)
        super().set_rows(rows)

    def build_columns(self) -> Sequence[Column[AgeStat]]:
        """Age group, size, share, files."""
        return (
            Column("column_age", lambda stat: tr(f"age_{stat.age}"), lambda stat: AGES.index(stat.age)),
            Column("column_size", lambda stat: format_size(stat.size, self.unit), lambda stat: stat.size,
                   numeric=True),
            Column("column_share_total", lambda stat: format_share(self._share(stat)), lambda stat: stat.size,
                   numeric=True),
            Column("column_files", lambda stat: format_count(stat.count), lambda stat: stat.count, numeric=True),
        )

    def extra_data(self, row: AgeStat, role: int) -> Any:
        """The share of the total, for the bar."""
        if role == SHARE_ROLE:
            return self._share(row)
        return None

    def _share(self, stat: AgeStat) -> float:
        return stat.size / self._total if self._total else 0.0

    def tile(self, row: AgeStat) -> Tile:
        """The age group in the colour the age charts use, its size and file count, its share."""
        caption = f"{format_size(row.size, self.unit)} · " + tr("tile_files", files=format_count(row.count))
        return Tile("age", QColor(AGE_COLOURS.get(row.age, UNKNOWN_AGE_COLOUR)), tr(f"age_{row.age}"), caption,
                    self._share(row), format_share(self._share(row)))


class ProblemsModel(_TableModel[tuple[str, str]]):
    """Entries that could not be read, with the reason."""

    def build_columns(self) -> Sequence[Column[tuple[str, str]]]:
        """Path, problem."""
        return (
            Column("column_path", lambda row: row[0], lambda row: row[0].lower()),
            Column("column_problem", lambda row: problem_text(row[1]), lambda row: row[1]),
        )

    def extra_data(self, row: tuple[str, str], role: int) -> Any:
        """The full path as the tooltip."""
        return row[0] if role == Qt.ItemDataRole.ToolTipRole else None

    def tile(self, row: tuple[str, str]) -> Tile:
        """The unreadable entry's name over its folder, with what went wrong."""
        name = os.path.basename(row[0].rstrip("\\/")) or row[0]
        return Tile("problems", QColor(WARNING_TINT), name, f"{problem_text(row[1])} · {os.path.dirname(row[0])}")


def _change_folder(change: FolderChange) -> str:
    return display_path(change.path.replace("/", os.sep)) if change.path else tr("changes_whole_scan")


def _folder_of(node: Node) -> str:
    return os.path.dirname(node.path)


def _extension_text(stat: ExtensionStat) -> str:
    return stat.extension or tr("no_extension")
