"""The review queue as a page of the workspace: see, trim and clear it, then open the guarded review.

The page only edits the list. Moving entries to the Recycle Bin still goes through
``ReviewController.review`` and ``MainWindow.move_to_trash``: the modal review, the protected-folder
question and the confirmation, with every entry checked again against the current tree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QTableView, QVBoxLayout, QWidget

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import Source
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled

if TYPE_CHECKING:
    from je_file_tree.gui.review_queue import ReviewController

_HEADERS = ("column_path", "column_size", "review_page_source", "review_page_state")
_Index = QModelIndex | QPersistentModelIndex


class QueueModel(QAbstractTableModel):
    """Queued entries in the order they were added."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows: list[tuple[Node, frozenset[Source], bool]] = []
        self.unit = "auto"

    def set_rows(self, rows: list[tuple[Node, frozenset[Source], bool]], unit: str) -> None:
        """Show ``rows`` (entry, where it was added from, changed since) with sizes in ``unit``."""
        self.beginResetModel()
        self.rows, self.unit = rows, unit
        self.endResetModel()

    def rowCount(self, parent: _Index | None = None) -> int:  # noqa: N802 - Qt override
        """Qt: queued entries."""
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent: _Index | None = None) -> int:  # noqa: N802 - Qt override
        """Qt: path, size, source and state."""
        return 0 if parent is not None and parent.isValid() else len(_HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation,  # noqa: N802 - Qt override
                   role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: translated column titles."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(_HEADERS[section]) if 0 <= section < len(_HEADERS) else None
        return None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole):
        """Qt: the text of one cell; the full path is also the tooltip."""
        if not index.isValid() or role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        node, sources, changed = self.rows[index.row()]
        match index.column():
            case 0:
                return node.path
            case 1:
                return format_size(node.size, self.unit)
            case 2:
                return ", ".join(sorted(tr(str(source)) for source in sources))
            case _:
                return tr("review_page_changed") if changed else ""


class ReviewPage(QWidget):
    """List the review queue of one scan tab and offer remove, clear and the guarded review."""

    def __init__(self, controller: ReviewController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.model = QueueModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)  # both the drive and the file name stay readable
        for column, width in enumerate((340, 90, 130)):
            self.table.setColumnWidth(column, text_scaled(width))
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        self.review = QPushButton()
        self.review.clicked.connect(controller.open.trigger)
        self.remove = QPushButton()
        self.remove.clicked.connect(self._remove_selected)
        self.clear = QPushButton()
        self.clear.clicked.connect(controller.clear.trigger)
        buttons = QHBoxLayout()
        for button in (self.review, self.remove, self.clear):
            buttons.addWidget(button)
        buttons.addStretch(1)
        self._empty = EmptyHint(self.table, lambda: tr("review_page_empty"))
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        controller.changed.connect(self.refresh)
        self.retranslate()

    def selected_nodes(self) -> list[Node]:
        """Entries selected in the list."""
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        return [self.model.rows[row][0] for row in rows if row < len(self.model.rows)]

    def _remove_selected(self) -> None:
        self.controller.remove(self.selected_nodes())

    def refresh(self) -> None:
        """Read the queue again (after it or the scan changed)."""
        queue = self.controller.queue
        rows = queue.entries() if queue else []
        self.model.set_rows(rows, self.controller.window.size_unit)
        if rows:
            size = format_size(sum(node.size for node, _sources, _changed in rows), self.model.unit)
            self.summary.setText(tr("review_page_summary", count=format_count(len(rows)), size=size))
        else:
            self.summary.setText("")
            self._empty.refresh()
        self.summary.setVisible(bool(rows))
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.review.setEnabled(self.controller.open.isEnabled())
        self.remove.setEnabled(bool(self.table.selectionModel().selectedRows()))
        self.clear.setEnabled(bool(self.model.rows))

    def retranslate(self) -> None:
        """Re-read every translated text."""
        self.review.setText(tr("review_page_review"))
        self.remove.setText(tr("review_page_remove"))
        self.clear.setText(tr("queue_clear"))
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(_HEADERS) - 1)
        self.refresh()
