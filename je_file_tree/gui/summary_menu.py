"""The context menu of the File types and Age lists, whose rows are totals rather than scanned entries.

Both lists had no menu at all (UI plan #309): their rows could only be double-clicked. The menu offers the
same jump as the double-click, a copy of the selected rows and the File menu's list export.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QAbstractItemView, QMenu

from je_file_tree.gui.clipboard_copy import copy_selected
from je_file_tree.gui.i18n import tr


def show_summary_menu(view: QAbstractItemView, point: QPoint, *, open_key: str, open_row: Callable[[], None],
                      export: Callable[[], None], copy_from: QAbstractItemView | None = None) -> QMenu | None:
    """Offer the row's jump, Copy and Export for the row under ``point``; nothing here changes a file.

    ``copy_from``: the table whose rows and column titles are copied when ``view`` is its tiles.
    """
    index = view.indexAt(point)
    if not index.isValid():
        return None
    if not view.selectionModel().isSelected(index):
        view.selectionModel().setCurrentIndex(
            index, view.selectionModel().SelectionFlag.ClearAndSelect | view.selectionModel().SelectionFlag.Rows)
    menu = QMenu(view)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    menu.addAction(tr(open_key)).triggered.connect(open_row)
    menu.addAction(tr("summary_copy")).triggered.connect(lambda: copy_selected(copy_from or view))
    menu.addSeparator()
    menu.addAction(tr("action_export_list")).triggered.connect(export)
    menu.popup(view.viewport().mapToGlobal(point))
    return menu
