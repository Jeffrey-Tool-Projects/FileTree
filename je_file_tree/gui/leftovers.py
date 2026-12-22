"""The Programs tab's *Possible leftovers* page: folders uninstalled programs probably left behind.

The rows come from ``core.leftovers`` through the Programs tab's reader. The page only suggests: a
double-click shows the folder in the tree, and *Move to Recycle Bin…* hands exactly the selected,
still-scanned folders to ``MainWindow.move_to_trash``, which asks first and asks again for protected
folders. Nothing is removed from here directly.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTableView,
                               QVBoxLayout, QWidget)

from je_file_tree.core.formatting import AUTO_UNIT, format_count, format_size, format_time
from je_file_tree.core.leftovers import Leftover, Leftovers
from je_file_tree.core.node import Node
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.list_transfer import install_copy
from je_file_tree.gui.tables import SORT_ROLE, Column, TableProxy, _TableModel
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import NODE_ROLE

SIZE_COLUMN = 1
# Where a folder was found, by its Windows folder names: the same in every language.
PLACES = {"roaming": "AppData\\Roaming", "local": "AppData\\Local", "locallow": "AppData\\LocalLow",
          "user_programs": "AppData\\Local\\Programs", "programdata": "ProgramData",
          "program_files": "Program Files", "program_files_x86": "Program Files (x86)"}


def contents_text(row: Leftover) -> str:
    """What the folder holds that matters before removing it."""
    parts = [tr(key) for key, held in (("leftover_saves", row.holds_saves), ("leftover_programs", row.holds_programs))
             if held]
    return " · ".join(parts) or tr("leftover_data")


class LeftoversModel(_TableModel[Leftover]):
    """One row per suggested folder, the largest first."""

    def build_columns(self) -> Sequence[Column[Leftover]]:
        """Folder, size, place, newest change inside, what it holds, and the full path."""
        return (Column("leftover_folder", lambda row: row.node.name, lambda row: row.node.name.casefold()),
                Column("program_size", lambda row: format_size(row.node.size, self.unit),
                       lambda row: row.node.size, numeric=True),
                Column("leftover_place", lambda row: PLACES.get(row.place, row.place), lambda row: row.place),
                Column("leftover_newest", lambda row: format_time(row.newest) if row.newest > 0 else "",
                       lambda row: row.newest),
                Column("leftover_contents", contents_text, lambda row: (row.holds_saves, row.holds_programs)),
                Column("leftover_path", lambda row: row.node.path or "", lambda row: (row.node.path or "").casefold()))

    def extra_data(self, row: Leftover, role: int) -> Any:
        """The scanned folder for tree activation; its full path as the tooltip."""
        if role == NODE_ROLE:
            return row.node
        return row.node.path if role == Qt.ItemDataRole.ToolTipRole else None


class LeftoversPage(QWidget):
    """The suggested folders, a status line, the Recycle Bin button and the warning about guesses."""

    selected = Signal(object)
    review_requested = Signal(object)
    queue_requested = Signal(object)  # folders to add to the review queue (``Source.LEFTOVERS``)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._imported = False
        self.model = LeftoversModel(self)
        self.proxy = TableProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(SIZE_COLUMN, Qt.SortOrder.DescendingOrder)
        self.view.doubleClicked.connect(self._activate)
        for column, width in enumerate((220, 95, 170, 140, 170, 420)):
            self.view.setColumnWidth(column, text_scaled(width))
        install_copy(self.view)
        self.status, self.hint = QLabel(), QLabel()
        for label in (self.status, self.hint):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.trash_button = QPushButton()
        self.trash_button.clicked.connect(self._review)
        self.queue_button = QPushButton()
        self.queue_button.clicked.connect(self._queue)
        self.view.selectionModel().selectionChanged.connect(self._update_button)
        self.model.modelReset.connect(self._update_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        bar = QHBoxLayout()
        bar.addWidget(self.trash_button)
        bar.addWidget(self.queue_button)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(self.hint)
        self._result: Leftovers | None = None
        self._root: Node | None = None
        self._busy = False
        self.retranslate()

    def show_result(self, result: Leftovers | None, root: Node | None, *, imported: bool = False) -> None:
        """Show a finished reading (None: not read yet) for the scan ``root``; ``imported``: not checked."""
        self._result, self._root, self._imported = result, root, imported
        self.model.set_rows(result.rows if result is not None else [])
        self.retranslate()

    def set_busy(self, busy: bool) -> None:
        """Whether the Programs tab is reading; the status line says so."""
        self._busy = busy
        self.retranslate()

    def set_unit(self, unit: str = AUTO_UNIT) -> None:
        """Show sizes in ``unit``."""
        self.model.unit = unit
        self.model.refresh()
        self.retranslate()

    def selected_nodes(self) -> list[Node]:
        """The selected folders that are still part of the shown scan."""
        nodes = [index.data(NODE_ROLE) for index in self.view.selectionModel().selectedRows()]
        root = self._root
        return [node for node in nodes if isinstance(node, Node) and root is not None and node.is_in(root)]

    def retranslate(self) -> None:
        """Texts in the current language."""
        self.model.refresh()
        self.trash_button.setText(tr("leftover_trash"))
        self.queue_button.setText(tr("queue_add"))
        self.hint.setText(tr("leftover_hint"))
        self.status.setText(self._status_text())
        self._update_button()

    def _status_text(self) -> str:
        if self._busy:
            return tr("program_reading")
        if self._imported:
            return tr("leftover_imported")
        result = self._result
        if result is None:
            return tr("program_unread")
        if not result.available:
            return tr("leftover_unavailable")
        if not result.count:
            return tr("leftover_none")
        size = format_size(sum(row.node.size for row in result.rows), self.model.unit)
        return tr("leftover_summary", count=format_count(result.count), shown=format_count(len(result.rows)),
                  size=size)

    def _update_button(self) -> None:
        chosen = bool(self.selected_nodes())
        self.trash_button.setEnabled(chosen)
        self.queue_button.setEnabled(chosen)

    def _queue(self) -> None:
        nodes = self.selected_nodes()
        if nodes:
            self.queue_requested.emit(nodes)
            self.view.clearSelection()

    def _review(self) -> None:
        nodes = self.selected_nodes()
        if nodes:
            self.review_requested.emit(nodes)

    def _activate(self, index) -> None:
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self.selected.emit(node)
