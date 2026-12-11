"""Entries drawn as cards with a large kind icon, the way a file manager's *Tiles* view shows a folder.

A tile reads only what the folder tree's model already answers for the row (its display texts, its
advice dot, its share of the folder): it walks nothing and asks the disk nothing, so a folder of
thousands of entries scrolls as fast as the list.
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from je_file_tree.core.analysis import category_of, extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import EXCLUDED
from je_file_tree.gui.chart_palette import CATEGORY_COLOURS
from je_file_tree.gui.fluent_icons import icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.tree_model import ADVICE, FILES, FOLDERS, MODIFIED, NODE_ROLE, SHARE, SHARE_ROLE, SIZE

TILE_WIDTH, TILE_HEIGHT, TILE_GAP = 236, 76, 8
_BADGE = 44  # the tinted square behind the kind icon
_GLYPH = 28
_RADIUS = 8
FOLDER_TINT = "#e3a21a"  # a file manager's folder yellow, readable on light and dark cards
_WARNING_TINT = "#d13438"
_CATEGORY_ICONS = {"images": "image", "video": "video", "audio": "audio", "documents": "document",
                   "archives": "archive", "code": "code", "programs": "program"}

ModelIndex = QModelIndex | QPersistentModelIndex


def tile_size() -> QSize:
    """One tile at the chosen text size, without the gap around it."""
    return QSize(text_scaled(TILE_WIDTH), text_scaled(TILE_HEIGHT))


def entry_kind(node: Node) -> tuple[str, QColor | None]:
    """The icon name and tint of an entry: a folder, a file by its type group, or a problem.

    ``None`` as the tint means the text colour (links and entries of unknown kind keep it quiet).
    """
    if node.error and node.error != EXCLUDED:
        return "problems", QColor(_WARNING_TINT)
    if node.is_dir and not node.is_link:
        return "folder", QColor(FOLDER_TINT)
    if node.is_link:
        return "file", None
    category = category_of(extension_of(node.name))
    name = _CATEGORY_ICONS.get(category, "file")
    return name, QColor(CATEGORY_COLOURS[category]) if name != "file" else None


def paint_badge(painter: QPainter, rect: QRect, name: str, tint: QColor, *, enabled: bool = True) -> None:
    """A rounded square washed in ``tint`` with the named icon drawn in it, as tiles and start cards use."""
    wash = QColor(tint)
    wash.setAlphaF(.18 if enabled else .08)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(wash)
    painter.drawRoundedRect(QRectF(rect), _RADIUS, _RADIUS)
    side = min(rect.width(), rect.height()) * _GLYPH // _BADGE
    glyph = QRect(0, 0, side, side)
    glyph.moveCenter(rect.center())
    mode = QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled
    icon(name, tint, _muted(tint)).paint(painter, glyph, Qt.AlignmentFlag.AlignCenter, mode)
    painter.restore()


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
        palette = option.palette
        card = QRect(option.rect).adjusted(2, 2, -2, -2)
        state = option.state
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_card(painter, card, palette, state)
        node = index.data(NODE_ROLE)
        if isinstance(node, Node):
            self._paint_entry(painter, card, palette, index, node)
        else:
            painter.setPen(palette.color(QPalette.ColorRole.Link))
            painter.drawText(card.adjusted(12, 0, -12, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
        painter.restore()

    @staticmethod
    def _paint_card(painter: QPainter, card: QRect, palette: QPalette, state: QStyle.StateFlag) -> None:
        base = palette.color(QPalette.ColorRole.Base)
        highlight = palette.color(QPalette.ColorRole.Highlight)
        fill, edge = base, palette.color(QPalette.ColorRole.Mid)
        if state & QStyle.StateFlag.State_Selected:
            fill, edge = blend(base, highlight, .28), highlight
        elif state & QStyle.StateFlag.State_MouseOver:
            fill = blend(base, palette.color(QPalette.ColorRole.Text), .06)
        painter.setPen(edge)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(card).adjusted(.5, .5, -.5, -.5), _RADIUS, _RADIUS)
        if state & QStyle.StateFlag.State_HasFocus:
            pen = painter.pen()
            pen.setColor(palette.color(QPalette.ColorRole.Text))
            pen.setWidthF(1.5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(card).adjusted(1.5, 1.5, -1.5, -1.5), _RADIUS - 1, _RADIUS - 1)

    def _paint_entry(self, painter: QPainter, card: QRect, palette: QPalette, index: ModelIndex,
                     node: Node) -> None:
        text = palette.color(QPalette.ColorRole.Text)
        quiet = palette.color(QPalette.ColorRole.PlaceholderText)
        enabled = node.error != EXCLUDED
        badge_side = text_scaled(_BADGE)
        badge = QRect(card.left() + 10, card.top() + (card.height() - badge_side) // 2, badge_side, badge_side)
        name, tint = entry_kind(node)
        paint_badge(painter, badge, name, tint or quiet, enabled=enabled)
        left = badge.right() + 10
        right = card.right() - 10
        dot = _sibling(index, ADVICE).data(Qt.ItemDataRole.DecorationRole)
        if isinstance(dot, QIcon) and not dot.isNull():
            side = text_scaled(12)
            dot.paint(painter, QRect(right - side, card.top() + 8, side, side))
            right -= side + 4
        metrics = painter.fontMetrics()
        line = metrics.height()
        top = card.top() + (card.height() - 3 * line - 2) // 2
        regular = QFont(painter.font())
        bold = QFont(regular)
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(text if enabled else quiet)
        title = painter.fontMetrics().elidedText(str(index.data(Qt.ItemDataRole.DisplayRole) or node.name),
                                                 Qt.TextElideMode.ElideMiddle, right - left)
        painter.drawText(QRect(left, top, right - left, line), Qt.AlignmentFlag.AlignVCenter, title)
        painter.setFont(regular)
        painter.setPen(quiet)
        caption = metrics.elidedText(_caption(index, node), Qt.TextElideMode.ElideRight, card.right() - 10 - left)
        painter.drawText(QRect(left, top + line, card.right() - 10 - left, line), Qt.AlignmentFlag.AlignVCenter,
                         caption)
        self._paint_share(painter, QRect(left, top + 2 * line + 2, card.right() - 10 - left, line), palette, index)

    @staticmethod
    def _paint_share(painter: QPainter, room: QRect, palette: QPalette, index: ModelIndex) -> None:
        share = index.data(SHARE_ROLE)
        if not isinstance(share, (int, float)):
            return
        label = str(_sibling(index, SHARE).data(Qt.ItemDataRole.DisplayRole) or "")
        width = painter.fontMetrics().horizontalAdvance(label) + 6 if label else 0
        track = QRectF(room.left(), room.center().y() - 2, max(room.width() - width, 0), 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.color(QPalette.ColorRole.Mid))
        painter.drawRoundedRect(track, 2, 2)
        painter.setBrush(palette.color(QPalette.ColorRole.Highlight))
        filled = QRectF(track)
        filled.setWidth(track.width() * max(0.0, min(1.0, float(share))))
        if filled.width() > 0:
            painter.drawRoundedRect(filled, 2, 2)
        if label:
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(QRect(room.right() - width + 6, room.top(), width, room.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)


def _caption(index: ModelIndex, node: Node) -> str:
    """Size, then the counts of a folder or the last change of a file, as the tree's columns write them."""
    size = str(_sibling(index, SIZE).data(Qt.ItemDataRole.DisplayRole) or "")
    if node.is_dir and not node.is_link:
        files = str(_sibling(index, FILES).data(Qt.ItemDataRole.DisplayRole) or "")
        folders = str(_sibling(index, FOLDERS).data(Qt.ItemDataRole.DisplayRole) or "")
        if node.file_count and node.dir_count:
            detail = tr("tile_counts", files=files, folders=folders)
        elif node.dir_count:
            detail = tr("tile_folders", folders=folders)
        else:
            detail = tr("tile_files", files=files) if files else ""
    else:
        detail = str(_sibling(index, MODIFIED).data(Qt.ItemDataRole.DisplayRole) or "")
    return " · ".join(part for part in (size, detail) if part)


def _sibling(index: ModelIndex, column: int) -> QModelIndex:
    return index.model().index(index.row(), column, index.parent())


def blend(base: QColor, other: QColor, amount: float) -> QColor:
    """``base`` moved ``amount`` (0 to 1) of the way towards ``other``."""
    return QColor(round(base.red() + (other.red() - base.red()) * amount),
                  round(base.green() + (other.green() - base.green()) * amount),
                  round(base.blue() + (other.blue() - base.blue()) * amount))


def _muted(colour: QColor) -> QColor:
    muted = QColor(colour)
    muted.setAlphaF(.45)
    return muted
