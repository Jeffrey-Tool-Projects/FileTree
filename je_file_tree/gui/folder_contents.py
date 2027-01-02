"""The open folder's entries, the way a file manager shows a folder, sized by the scan on screen.

*Tiles* (the default) draws each entry as a card with a large kind icon; *Details* lists them with the
folder tree's columns. Both are views of the folder tree's own model (``FolderTreeModel``): they never
copy the tree, their rows are created lazily like the tree's, and a large folder's *show more* row works
the same.
Selecting a row selects that entry everywhere (``ResultsView``), so the context menu, the details pane
and every confirmation stay the ones the tree already uses.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, QSettings, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QButtonGroup, QListView, QStackedWidget, QStyle, QToolButton, QTreeView,
    QVBoxLayout, QWidget,
)

from je_file_tree.core.formatting import format_count
from je_file_tree.core.node import Node
from je_file_tree.gui.breadcrumbs import Breadcrumbs
from je_file_tree.gui.delegates import ShareBarDelegate
from je_file_tree.gui.cards import DETAILS, TILES, fit_tiles
from je_file_tree.gui.entry_tiles import EntryTileDelegate
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.node_text import node_path
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tree_model import DRIVE_SHARE, NODE_ROLE, SHARE, FolderTreeModel, MoreRows

_OPEN_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_MODE_SETTING = "contents_view"


def is_folder(node: Node | None) -> bool:
    """Whether ``node`` can be opened as a folder (a link to a folder is listed, never followed)."""
    return node is not None and node.is_dir and not node.is_link


class FolderContents(QWidget):
    """Lists one folder's entries; double-click or Enter opens a folder, Backspace goes up.

    ``opened(folder)``: the list now shows ``folder`` (``None`` when there is no scan).
    ``entry_changed(node)``: the row under the cursor changed to ``node``.
    ``entry_activated(node)``: a file was double-clicked or had Enter pressed on it.
    ``more_requested(index)``: the *show more* row of a large folder was activated.
    ``menu_requested(view, point)``: a context menu was asked for at ``point`` in ``view``.
    """

    opened = Signal(object)
    entry_changed = Signal(object)
    entry_activated = Signal(object)
    more_requested = Signal(QModelIndex)
    menu_requested = Signal(object, QPoint)
    trash_requested = Signal(object)

    def __init__(self, model: FolderTreeModel, parent: QWidget | None = None, *,
                 settings: QSettings | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self._settings = settings
        self._folder: Node | None = None
        self.up = QToolButton()
        self.up.setArrowType(Qt.ArrowType.UpArrow)
        self.up.setAutoRaise(True)
        self.up.clicked.connect(self.go_up)
        self.trash = QToolButton()
        self.trash.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.trash.setAutoRaise(True)
        self.trash.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon))
        self.trash.clicked.connect(self._request_trash)
        self.breadcrumbs = Breadcrumbs()
        self.breadcrumbs.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.breadcrumbs.navigate.connect(self.open)
        bar = self.breadcrumbs.layout()
        if isinstance(bar, QBoxLayout):
            bar.insertWidget(2, self.up)  # Back, Forward, Up, then the path
            bar.addWidget(self.trash)
        self.view = self._build_view()
        self.tiles = self._build_tiles()
        selection = self.view.selectionModel()
        self.tiles.setSelectionModel(selection)
        selection.currentChanged.connect(self._current_changed)
        selection.selectionChanged.connect(self._update_trash)
        layout = QVBoxLayout(self)  # the containers first, the views last: each moves once
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self.breadcrumbs)
        self._pages = QStackedWidget(self)
        layout.addWidget(self._pages, 1)
        self._pages.addWidget(self.tiles)
        self._pages.addWidget(self.view)
        self._build_modes()
        model.modelReset.connect(self._model_reset)
        saved = str(settings.value(_MODE_SETTING, TILES)) if settings is not None else TILES
        self.set_mode(saved if saved in (TILES, DETAILS) else TILES)
        text_size_controller().changed.connect(self._text_size_changed)  # bound: dropped with this widget
        self.retranslate()

    @property
    def mode(self) -> str:
        """``TILES`` or ``DETAILS``: how the entries are shown."""
        return TILES if self._pages.currentWidget() is self.tiles else DETAILS

    @property
    def active(self) -> QAbstractItemView:
        """The view on screen (the tiles or the details list)."""
        return self.tiles if self.mode == TILES else self.view

    def set_mode(self, mode: str) -> None:
        """Show the entries as tiles or as a details list, keeping the selection and the cursor."""
        shown = self.tiles if mode == TILES else self.view
        self.breadcrumbs.setFocusProxy(shown)
        self._pages.setCurrentWidget(shown)
        self._mode_buttons[TILES if shown is self.tiles else DETAILS].setChecked(True)
        if shown.currentIndex().isValid():
            shown.scrollTo(shown.currentIndex().siblingAtColumn(0))
        if self._settings is not None:
            self._settings.setValue(_MODE_SETTING, self.mode)

    def _build_modes(self) -> None:
        self._mode_buttons = {TILES: QToolButton(), DETAILS: QToolButton()}
        group = QButtonGroup(self)
        bar = self.breadcrumbs.layout()
        for mode, button in self._mode_buttons.items():
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIconSize(QSize(18, 18))
            group.addButton(button)
            button.clicked.connect(lambda _checked=False, chosen=mode: self.set_mode(chosen))
            if isinstance(bar, QBoxLayout):
                bar.addWidget(button)

    def _build_tiles(self) -> QListView:
        tiles = QListView()
        tiles.setObjectName("entry_tiles")
        tiles.setModel(self.model)
        tiles.setViewMode(QListView.ViewMode.IconMode)
        tiles.setFlow(QListView.Flow.LeftToRight)
        tiles.setWrapping(True)
        tiles.setResizeMode(QListView.ResizeMode.Adjust)
        tiles.setMovement(QListView.Movement.Static)
        tiles.setUniformItemSizes(True)  # thousands of entries lay out without measuring each
        tiles.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tiles.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tiles.setSelectionRectVisible(True)
        tiles.setMouseTracking(True)  # the card under the pointer lights up
        tiles.setItemDelegate(EntryTileDelegate(tiles))
        tiles.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._connect(tiles)
        self._fit_tiles(tiles)
        return tiles

    def _text_size_changed(self, _percent: int) -> None:
        self._fit_tiles()

    def _fit_tiles(self, tiles: QListView | None = None) -> None:
        """Fill each row of tiles, widening them to share the spare room (``cards.fit_tiles``)."""
        fit_tiles(tiles or self.tiles)

    def _connect(self, view: QAbstractItemView) -> None:
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(lambda point, source=view: self.menu_requested.emit(source, point))
        view.doubleClicked.connect(self._activate)
        view.clicked.connect(self._clicked)
        view.installEventFilter(self)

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
        self._connect(view)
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
        selection = self.active.selectionModel()
        if not index.isValid() or index.parent() != self.active.rootIndex():
            selection.clear()
            return
        with QSignalBlocker(self):
            selection.setCurrentIndex(index, selection.SelectionFlag.ClearAndSelect | selection.SelectionFlag.Rows)
        self.active.scrollTo(index)

    def selected_nodes(self) -> list[Node]:
        """Return selected entries in the open folder, excluding display-only rows."""
        if self._folder is None:
            return []
        nodes = (index.data(NODE_ROLE) for index in self.active.selectionModel().selectedRows(0))
        return [node for node in nodes if isinstance(node, Node) and node.parent is self._folder]

    def _update_trash(self) -> None:
        count = len(self.selected_nodes())
        self.trash.setVisible(count > 1 and self.model.root is not None and self.model.root.path is not None)
        label = tr("action_trash_many", count=format_count(count))
        self.trash.setText(format_count(count))
        self.trash.setToolTip(label)
        self.trash.setAccessibleName(label)

    def _request_trash(self) -> None:
        picked = self.selected_nodes()
        if len(picked) > 1:
            self.trash_requested.emit(picked)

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
        self.tiles.setAccessibleName(tr("contents_list"))
        self._update_trash()
        for mode, button in self._mode_buttons.items():
            button.setToolTip(tr(f"contents_{mode}"))
            button.setAccessibleName(tr(f"contents_{mode}"))
        self._paint_icons()
        self.breadcrumbs.retranslate()

    def _paint_icons(self) -> None:
        for mode, button in self._mode_buttons.items():
            button.setIcon(palette_icon(mode, self.palette()))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: redraw the Tiles/Details icons in the new palette's text colour."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_mode_buttons"):
            self._paint_icons()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Qt: Enter opens the folder under the cursor and Backspace goes up, like a file manager."""
        if watched is self.tiles and event.type() == QEvent.Type.Resize:
            self._fit_tiles()
        if (watched in (self.view, self.tiles) and event.type() == QEvent.Type.KeyPress
                and isinstance(event, QKeyEvent) and isinstance(watched, QAbstractItemView)):
            if event.key() in _OPEN_KEYS and not event.modifiers():
                self._activate(watched.currentIndex())
                return True
            if event.key() == Qt.Key.Key_Backspace and not event.modifiers():
                self.go_up()
                return True
        return super().eventFilter(watched, event)

    def _show(self, folder: Node | None) -> None:
        if folder is not self._folder:
            self.active.selectionModel().clear()
        self._folder = folder
        index = self.model.index_for(folder) if folder is not None else QModelIndex()
        for view in (self.tiles, self.view):
            view.setRootIndex(index)
            view.setEnabled(folder is not None)
        self.up.setEnabled(folder is not None and folder.parent is not None)
        self.up.setToolTip(tr("contents_up_tip") if folder is None or folder.parent is None
                           else tr("contents_up_to", path=node_path(folder.parent)))

    def _shown(self, folder: Node) -> bool:
        return self.view.rootIndex() == self.model.index_for(folder)

    def _model_reset(self) -> None:
        self._update_trash()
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
