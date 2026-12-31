"""Keep comparison selections tied to visible folder paths, independent of sort and presentation."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QModelIndex
from PySide6.QtWidgets import QTableView

from je_file_tree.gui.tables import ChangesModel, TableSortProxy


def _direct(table: QTableView, model: ChangesModel) -> bool:
    view = table.model()
    return view is model or (type(view) is TableSortProxy and view.sourceModel() is model
                             and view.rowCount() == model.rowCount())


def _source_row(table: QTableView, model: ChangesModel, index: QModelIndex) -> int:
    return index.row() if table.model() is model else table.model().mapToSource(index).row()


def selected_change_paths(table: QTableView, model: ChangesModel) -> tuple[str, ...]:
    """Capture original paths, including removed folders, in the current sort order."""
    selection = table.selectionModel()
    # Both comparison tables delegate sorting to the source model.
    if _direct(table, model):
        last = table.model().columnCount() - 1
        parts = selection.selection()
        if all(part.left() == 0 and part.right() == last for part in parts):
            return tuple(model.paths_in_ranges([(part.top(), part.bottom() + 1) for part in parts]))
    indexes = sorted(selection.selectedRows(), key=lambda index: index.row())
    return tuple(row.path for index in indexes if (row := model.row_at(_source_row(table, model, index))))


def _paths(table: QTableView, model: ChangesModel) -> Iterator[str | None]:
    view = table.model()
    if _direct(table, model):
        yield from model.paths_in_ranges([(0, view.rowCount())])
    else:
        for i in range(view.rowCount()):
            row = model.row_at(_source_row(table, model, view.index(i, 0)))
            yield row.path if row is not None else None


@dataclass(frozen=True, slots=True)
class ChangeSelection:
    """Only restore selected rows still present in a new preview of the same comparison."""

    paths: tuple[str, ...] = ()
    current: str | None = None

    @classmethod
    def capture(cls, table: QTableView, model: ChangesModel) -> ChangeSelection:
        """Remember the active row separately from the rest of a selection."""
        paths = selected_change_paths(table, model)
        if not paths:
            return cls()
        current = model.row_at(_source_row(table, model, table.currentIndex()))
        return cls(paths, current.path if current is not None else None)

    def restore(self, table: QTableView, model: ChangesModel) -> QModelIndex | None:
        """Restore contiguous groups with one selection change and choose a surviving current row."""
        if not self.paths:
            return None
        view = table.model()
        wanted = set(self.paths)
        spans = QItemSelection()
        active = start = None
        last = view.columnCount() - 1
        # A final sentinel closes a selected group at the end of the list.
        for i, path in enumerate(chain(_paths(table, model), (None,))):
            if path in wanted:
                if start is None:
                    start = i
                if active is None or path == self.current:
                    active = view.index(i, 0)
                wanted.remove(path)
                if not wanted:
                    spans.select(view.index(start, 0), view.index(i, last))
                    break
            elif start is not None:
                spans.select(view.index(start, 0), view.index(i - 1, last))
                start = None
        if active is not None:
            selection = table.selectionModel()
            flags = QItemSelectionModel.SelectionFlag
            selection.select(spans, flags.ClearAndSelect)
            selection.setCurrentIndex(active, flags.NoUpdate)
        return active
