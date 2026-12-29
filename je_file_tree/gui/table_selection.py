"""Selection in flat tables where every cell is selectable."""

from collections.abc import Iterator

from PySide6.QtCore import QItemSelectionModel


def iter_selected_rows(selection: QItemSelectionModel) -> Iterator[int]:
    """Yield complete rows in Qt selection order, letting Qt combine split column ranges."""
    # Windows Qt offscreen, 10k media rows, six alternating pairs (U-20261229-22).
    # Reading a full range took 0.74 ms vs 710.89 ms for selectedRows checking every cell.
    spans = selection.selection()
    if not spans:
        return
    last = selection.model().columnCount() - 1
    if any(not span.isValid() or span.left() != 0 or span.right() != last for span in spans):
        yield from (index.row() for index in selection.selectedRows())
        return
    for span in spans:
        yield from range(span.top(), span.bottom() + 1)


def has_selected_rows(selection: QItemSelectionModel) -> bool:
    """Whether at least one complete row is highlighted, including row zero."""
    # Enabling Remove for 10k highlighted rows used to query 40k cell flags (U-20261229-25).
    return next(iter_selected_rows(selection), None) is not None
