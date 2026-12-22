"""Scanned entries as cards: the icon and colour of an entry's kind, and the folder tree's rows as tiles.

A tile reads only what the folder tree's model already answers for the row (its display texts, its
advice dot, its share of the folder): it walks nothing and asks the disk nothing, so a folder of
thousands of entries scrolls as fast as the list.
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette
from PySide6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem, QWidget

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import EXCLUDED
from je_file_tree.gui import semantic_colours as semantic
from je_file_tree.gui.cards import Tile, paint_card, paint_tile, tile_size
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tree_model import ADVICE, FILES, FOLDERS, MODIFIED, NODE_ROLE, SHARE, SHARE_ROLE, SIZE

FOLDER_TINT = semantic.FOLDER
WARNING_TINT = semantic.DANGER
CATEGORY_ICONS = {"images": "image", "video": "video", "audio": "audio", "documents": "document",
                  "archives": "archive", "code": "code", "programs": "program"}

ModelIndex = QModelIndex | QPersistentModelIndex


def entry_kind(node: Node) -> tuple[str, QColor | None]:
    """The icon name and tint of an entry: a folder, a file by its type group, or a problem.

    ``None`` as the tint means the text colour (links and entries of unknown kind keep it quiet).
    """
    if node.error and node.error != EXCLUDED:
        return "problems", QColor(WARNING_TINT)
    if node.is_dir and not node.is_link:
        return "folder", QColor(FOLDER_TINT)
    if node.is_link:
        return "file", None
    return category_kind(category_of(extension_of(node.name)))


def category_kind(category: str) -> tuple[str, QColor | None]:
    """The icon name and tint of a file-type group (other files: a plain sheet in the text colour)."""
    name = CATEGORY_ICONS.get(category, "file")
    return name, QColor(CATEGORY_COLOURS[category]) if name != "file" else None


class EntryTileDelegate(QStyledItemDelegate):
    """Paint a folder-tree row as a card: kind badge, name, size and counts, share bar, advice dot."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.width = tile_size().width()  # the view widens the tiles to fill its rows

    def sizeHint(self, _option: QStyleOptionViewItem, _index: ModelIndex) -> QSize:  # noqa: N802 - Qt's name
        """Qt: every tile has the same size (the view lays them out in a uniform grid)."""
        return QSize(self.width, tile_size().height())

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: ModelIndex) -> None:
        """Qt: draw the card of ``index`` (a *show more* row is a quiet card naming how many follow)."""
        card = QRect(option.rect).adjusted(2, 2, -2, -2)
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            paint_tile(painter, card, option.palette, option.state, entry_tile(index, node))
            return
        paint_card(painter, card, option.palette, option.state)
        painter.save()
        painter.setPen(option.palette.color(QPalette.ColorRole.Link))
        painter.drawText(card.adjusted(12, 0, -12, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                         str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
        painter.restore()


def entry_tile(index: ModelIndex, node: Node) -> Tile:
    """The card of a folder-tree row, from the texts and values its model already answers."""
    name, tint = entry_kind(node)
    share = index.data(SHARE_ROLE)
    dot = _sibling(index, ADVICE).data(Qt.ItemDataRole.DecorationRole)
    return Tile(name, tint, str(index.data(Qt.ItemDataRole.DisplayRole) or node.name), _caption(index, node),
                float(share) if isinstance(share, (int, float)) else None,
                str(_sibling(index, SHARE).data(Qt.ItemDataRole.DisplayRole) or ""),
                dot if isinstance(dot, QIcon) else None, node.error != EXCLUDED)


def _caption(index: ModelIndex, node: Node) -> str:
    """Size, then the counts of a folder or the last change of a file, as the tree's columns write them."""
    size = str(_sibling(index, SIZE).data(Qt.ItemDataRole.DisplayRole) or "")
    if node.is_dir and not node.is_link:
        files = str(_sibling(index, FILES).data(Qt.ItemDataRole.DisplayRole) or "")
        folders = str(_sibling(index, FOLDERS).data(Qt.ItemDataRole.DisplayRole) or "")
        detail = counts_text(node.file_count, node.dir_count, files, folders)
    else:
        detail = str(_sibling(index, MODIFIED).data(Qt.ItemDataRole.DisplayRole) or "")
    return " · ".join(part for part in (size, detail) if part)


def counts_text(file_count: int, dir_count: int, files: str, folders: str) -> str:
    """"3 files, 2 folders", leaving out a count that is zero."""
    if file_count and dir_count:
        return tr("tile_counts", files=files, folders=folders)
    if dir_count:
        return tr("tile_folders", folders=folders)
    return tr("tile_files", files=files) if file_count else ""


def _sibling(index: ModelIndex, column: int) -> QModelIndex:
    return index.model().index(index.row(), column, index.parent())
