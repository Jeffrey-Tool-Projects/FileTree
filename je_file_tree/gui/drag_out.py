"""Drag selected entries out of a list to Explorer, Finder or a file manager, as copies only (WizTree 4.09).

Pressing an already selected row and moving past the system's drag distance starts the drag; a press on
an unselected row keeps selecting as before (Ctrl, Shift and drag-selecting rows still work). The drag
offers *Copy* only, so the receiving program can never move or remove anything FileTree shows. Only
scanned entries go (a snapshot and a path): archive members, "more rows" entries and file lists opened
from a CSV file are left out. This is an event filter rather than drag flags on the model, so the folder
tree's painting gains no per-cell call.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QDrag, QMouseEvent
from PySide6.QtWidgets import QAbstractItemView, QApplication

from je_file_tree.core.node import Node
from je_file_tree.gui.tree_model import NODE_ROLE


def dragged_nodes(view: QAbstractItemView) -> list[Node]:
    """The selected scanned entries of ``view``, once each, in selection order."""
    seen: dict[int, Node] = {}
    for index in view.selectionModel().selectedRows():
        node = index.data(NODE_ROLE)
        if isinstance(node, Node) and node.snapshot is not None and node.path:
            seen.setdefault(id(node), node)
    return list(seen.values())


def mime_for(nodes: list[Node]) -> QMimeData:
    """File references (``text/uri-list``) for ``nodes``."""
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(node.path) for node in nodes if node.path])
    return data


class DragOut(QObject):
    """Installed on one view's viewport; starts a copy-only drag of the selected entries."""

    def __init__(self, view: QAbstractItemView) -> None:
        # A child of the viewport, not of the view: the view's own event filters (the results view watches
        # its tree) must not see a ChildAdded before the view is ready.
        super().__init__(view.viewport())
        self.view = view
        self._pressed: QPoint | None = None
        view.viewport().installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt's name
        """Qt: remember a press on a selected row; turn a long enough move into a drag."""
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            index = self.view.indexAt(event.position().toPoint())
            selected = (event.button() == Qt.MouseButton.LeftButton and index.isValid()
                        and not event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                                     | Qt.KeyboardModifier.ShiftModifier)
                        and self.view.selectionModel().isSelected(index))
            self._pressed = event.position().toPoint() if selected else None
        elif kind == QEvent.Type.MouseButtonRelease:
            self._pressed = None
        elif kind == QEvent.Type.MouseMove and self._pressed is not None and isinstance(event, QMouseEvent):
            moved = (event.position().toPoint() - self._pressed).manhattanLength()
            if event.buttons() & Qt.MouseButton.LeftButton and moved >= QApplication.startDragDistance():
                self._pressed = None
                return self.start()
        return False

    def start(self) -> bool:
        """Drag the selected scanned entries as copies; whether there was anything to drag."""
        nodes = dragged_nodes(self.view)
        if not nodes:
            return False
        drag = QDrag(self.view)
        drag.setMimeData(mime_for(nodes))
        drag.exec(Qt.DropAction.CopyAction, Qt.DropAction.CopyAction)
        return True
