"""The open folder's entries, the way a file manager lists a folder, sized by the scan on screen.

The list is a second view of the folder tree's own model (``FolderTreeModel``): it never copies the
tree, its rows are created lazily like the tree's, and a large folder's *show more* row works the same.
Selecting a row selects that entry everywhere (``ResultsView``), so the context menu, the details pane
and every confirmation stay the ones the tree already uses.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QBoxLayout, QToolButton, QTreeView, QVBoxLayout, QWidget

from je_file_tree.core.node import Node
from je_file_tree.gui.breadcrumbs import Breadcrumbs
from je_file_tree.gui.delegates import ShareBarDelegate
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.node_text import node_path
from je_file_tree.gui.tree_model import DRIVE_SHARE, NODE_ROLE, SHARE, FolderTreeModel, MoreRows

_OPEN_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


def is_folder(node: Node | None) -> bool:
    """Whether ``node`` can be opened as a folder (a link to a folder is listed, never followed)."""
    return node is not None and node.is_dir and not node.is_link


class FolderContents(QWidget):
    """Lists one folder's entries; double-click or Enter opens a folder, Backspace goes up.

    ``opened(folder)``: the list now shows ``folder`` (``None`` when there is no scan).
    ``entry_changed(node)``: the row under the cursor changed to ``node``.
    ``entry_activated(node)``: a file was double-clicked or had Enter pressed on it.
    ``more_requested(index)``: the *show more* row of a large folder was activated.
    ``menu_requested(point)``: a context menu was asked for at ``point`` in the list.
    """

    opened = Signal(object)
    entry_changed = Signal(object)
    entry_activated = Signal(object)
    more_requested = Signal(QModelIndex)
    menu_requested = Signal(QPoint)

    def __init__(self, model: FolderTreeModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self._folder: Node | None = None
        self.up = QToolButton()
        self.up.setArrowType(Qt.ArrowType.UpArrow)
        self.up.setAutoRaise(True)
        self.up.clicked.connect(self.go_up)
        self.breadcrumbs = Breadcrumbs()
        self.breadcrumbs.navigate.connect(self.open)
        bar = self.breadcrumbs.layout()
        if isinstance(bar, QBoxLayout):
            bar.insertWidget(2, self.up)  # Back, Forward, Up, then the path
        self.view = self._build_view()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self.breadcrumbs)
        layout.addWidget(self.view, 1)
        model.modelReset.connect(self._model_reset)
        self.retranslate()

    def _build_view(self) -> QTreeView:
        view = QTreeView()
        view.setObjectName("folder_contents")
        view.setModel(self.model)
        view.setRootIsDecorated(False)
        view.setItemsExpandable(False)
        view.setExpandsOnDoubleClick(False)
        view.setUniformRowHeights(True)
        view.setAlternatingRowColors(True)
        view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        view.setItemDelegateForColumn(SHARE, ShareBarDelegate(view))
        view.setItemDelegateForColumn(DRIVE_SHARE, ShareBarDelegate(view))
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(self.menu_requested)
        view.doubleClicked.connect(self._activate)
        view.clicked.connect(self._clicked)
        view.selectionModel().currentChanged.connect(self._current_changed)
        view.installEventFilter(self)
        return view

    @property
    def folder(self) -> Node | None:
        """The folder listed."""
        return self._folder

    def set_root(self, root: Node | None) -> None:
        """Bind the Back/Forward history to a new scan (a resumed live root keeps its visits)."""
        self.breadcrumbs.set_root(root)
        if root is None:
            self._show(None)

    def open(self, folder: Node | None) -> None:
        """List ``folder``'s entries; a file or an entry outside the scan lists nothing new."""
        root = self.model.root
        if folder is not None and (not is_folder(folder) or root is None or not folder.is_in(root)):
            return
        if folder is self._folder and self._shown(folder):
            return
        self._show(folder)
        self.breadcrumbs.visit(folder)
        self.opened.emit(folder)

    def go_up(self) -> None:
        """Open the folder above the one listed."""
        folder = self._folder
        if folder is not None and folder.parent is not None:
            self.open(folder.parent)

    def select(self, node: Node | None) -> None:
        """Put the cursor on ``node`` when it is listed here, without opening anything."""
        index = self.model.index_for(node) if node is not None else QModelIndex()
        selection = self.view.selectionModel()
        if not index.isValid() or index.parent() != self.view.rootIndex():
            selection.clearSelection()
            return
        if self.view.currentIndex() != index:
            selection.blockSignals(True)
            try:
                selection.setCurrentIndex(index, selection.SelectionFlag.ClearAndSelect
                                          | selection.SelectionFlag.Rows)
            finally:
                selection.blockSignals(False)
            self.view.viewport().update()
        self.view.scrollTo(index)

    def follow(self) -> None:
        """List the folder again after its rows changed (a rescan, a removal, a refreshed branch).

        A folder that left the scan gives way to its nearest ancestor still in it.
        """
        folder = self._folder
        root = self.model.root
        while folder is not None and (root is None or not folder.is_in(root)):
            folder = folder.parent
        if folder is None and root is not None:
            folder = root
        self.breadcrumbs.history.prune()
        self._show(folder)
        self.breadcrumbs.visit(folder)

    def retranslate(self) -> None:
        """Re-read the translated texts."""
        self.up.setToolTip(tr("contents_up_tip"))
        self.up.setAccessibleName(tr("contents_up"))
        self.view.setAccessibleName(tr("contents_list"))
        self.breadcrumbs.retranslate()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Qt: Enter opens the folder under the cursor and Backspace goes up, like a file manager."""
        if watched is self.view and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() in _OPEN_KEYS and not event.modifiers():
                self._activate(self.view.currentIndex())
                return True
            if event.key() == Qt.Key.Key_Backspace and not event.modifiers():
                self.go_up()
                return True
        return super().eventFilter(watched, event)

    def _show(self, folder: Node | None) -> None:
        self._folder = folder
        index = self.model.index_for(folder) if folder is not None else QModelIndex()
        self.view.setRootIndex(index)
        self.view.setEnabled(folder is not None)
        self.up.setEnabled(folder is not None and folder.parent is not None)
        self.up.setToolTip(tr("contents_up_tip") if folder is None or folder.parent is None
                           else tr("contents_up_to", path=node_path(folder.parent)))

    def _shown(self, folder: Node) -> bool:
        return self.view.rootIndex() == self.model.index_for(folder)

    def _model_reset(self) -> None:
        if self.model.root is None:
            self._show(None)

    def _clicked(self, index: QModelIndex) -> None:
        if isinstance(index.internalPointer(), MoreRows):
            self.more_requested.emit(index)

    def _activate(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        if isinstance(index.internalPointer(), MoreRows):
            self.more_requested.emit(index)
            return
        node = index.data(NODE_ROLE)
        if is_folder(node):
            self.open(node)
        elif isinstance(node, Node):
            self.entry_activated.emit(node)

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        node = current.data(NODE_ROLE) if current.isValid() else None
        if isinstance(node, Node):
            self.entry_changed.emit(node)
