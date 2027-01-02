"""Cards with large tinted icons: one look for every list in FileTree, as a file manager's *Tiles* view.

A list keeps its table (or tree) for sorting and columns and gains a tile view beside it
(``CardSwitch``). The tile view shows the same model through the same selection model, so selecting,
double-clicking, the context menu, Ctrl+C and every confirmation stay the table's own. A model says
what a row's card shows through ``TILE_ROLE`` (a ``Tile``); a model without it gets its first column
as the title and the next ones as the caption.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import (
    QEvent, QModelIndex, QObject, QPersistentModelIndex, QPoint, QRect, QRectF, QSettings, QSize, Qt, Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QHBoxLayout, QListView, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QToolButton, QVBoxLayout, QWidget,
)

from je_file_tree.gui.colours import blend, high_contrast
from je_file_tree.gui.empty_hint import EmptyHint
from je_file_tree.gui.fluent_icons import icon, palette_icon
from je_file_tree.gui.fluent_style import CARD_RADIUS, FOCUS
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller
from je_file_tree.gui.tile_sort import TileSort

TILE_ROLE = Qt.ItemDataRole.UserRole + 40
TILE_WIDTH, TILE_HEIGHT, TILE_GAP = 236, 76, 8
TILES, DETAILS = "tiles", "details"
_BADGE, _GLYPH, _RADIUS = 44, 28, CARD_RADIUS
_CAPTION_COLUMNS = 3  # a model without tiles: its first column titles the card, the next ones caption it

ModelIndex = QModelIndex | QPersistentModelIndex
_MODES: list[QSettings] = []  # where each list keeps its Tiles/Details choice (the window's settings)


def remember_card_modes(settings: QSettings) -> None:
    """Keep every list's Tiles/Details choice in ``settings`` (the window's own)."""
    _MODES[:] = [settings]


def card_settings() -> QSettings | None:
    """The window's preference store, also used by grouped card views."""
    return _MODES[0] if _MODES else None


@dataclass(frozen=True, slots=True)
class Tile:
    """What one card shows. ``tint`` None means the quiet text colour; ``share`` None draws no bar."""

    icon: str
    tint: QColor | None
    title: str
    caption: str = ""
    share: float | None = None
    share_text: str = ""
    dot: QIcon | None = None
    enabled: bool = True


def tile_size() -> QSize:
    """The smallest tile at the chosen text size, without the gap around it."""
    height = max(text_scaled(TILE_HEIGHT), QFontMetrics(QApplication.font()).height() * 3 + 12)
    return QSize(text_scaled(TILE_WIDTH), height)


def paint_badge(painter: QPainter, rect: QRect, name: str, tint: QColor, *, enabled: bool = True) -> None:
    """A rounded square washed in ``tint`` with the named icon drawn in it.

    Under the platform's high contrast the wash and tint give way to the system's text colour, outlined, so
    the user's own contrast colours apply (UI plan #311).
    """
    wash = QColor(tint)
    wash.setAlphaF(.18 if enabled else .08)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    if high_contrast():
        tint = QApplication.palette().color(QPalette.ColorRole.WindowText)
        wash = QColor(Qt.GlobalColor.transparent)
        painter.setPen(tint)
    painter.setBrush(wash)
    painter.drawRoundedRect(QRectF(rect), _RADIUS, _RADIUS)
    side = min(rect.width(), rect.height()) * _GLYPH // _BADGE
    glyph = QRect(0, 0, side, side)
    glyph.moveCenter(rect.center())
    muted = QColor(tint)
    muted.setAlphaF(.45)
    mode = QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled
    icon(name, tint, muted).paint(painter, glyph, Qt.AlignmentFlag.AlignCenter, mode)
    painter.restore()


def paint_card(painter: QPainter, card: QRect, palette: QPalette, state: QStyle.StateFlag) -> None:
    """The card surface: lit under the pointer, tinted and edged when selected, outlined with focus."""
    base = palette.color(QPalette.ColorRole.Base)
    highlight = palette.color(QPalette.ColorRole.Highlight)
    # Card edges only group, so they take the quiet divider colour; 3:1 edges are for controls you type in or
    # press. Under the platform's own palette (high contrast) that role is the system's strong edge instead.
    fill, edge = base, palette.color(QPalette.ColorRole.Mid if high_contrast() else QPalette.ColorRole.Midlight)
    if state & QStyle.StateFlag.State_Selected:
        fill, edge = blend(highlight, base, .28), highlight
    elif state & QStyle.StateFlag.State_MouseOver:
        fill = blend(palette.color(QPalette.ColorRole.Text), base, .06)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(edge)
    painter.setBrush(fill)
    painter.drawRoundedRect(QRectF(card).adjusted(.5, .5, -.5, -.5), _RADIUS, _RADIUS)
    if state & QStyle.StateFlag.State_HasFocus:  # the stylesheet's ring width, drawn inside the edge
        pen = painter.pen()
        pen.setColor(palette.color(QPalette.ColorRole.Text))
        pen.setWidthF(FOCUS)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = 1 + FOCUS / 2
        painter.drawRoundedRect(QRectF(card).adjusted(inset, inset, -inset, -inset), _RADIUS - 1, _RADIUS - 1)
    painter.restore()


def paint_tile(painter: QPainter, card: QRect, palette: QPalette, state: QStyle.StateFlag, tile: Tile) -> None:
    """A whole card: surface, badge, bold title, quiet caption, share bar and advice dot."""
    paint_card(painter, card, palette, state)
    text = palette.color(QPalette.ColorRole.Text)
    quiet = palette.color(QPalette.ColorRole.PlaceholderText)
    painter.save()
    left, right = card.left() + 10, card.right() - 10
    side = min(text_scaled(_BADGE), card.width() // 5)
    if right - left - side >= painter.fontMetrics().horizontalAdvance("100.0 %") + 16:
        badge = QRect(left, card.top() + (card.height() - side) // 2, side, side)
        paint_badge(painter, badge, tile.icon, tile.tint or quiet, enabled=tile.enabled)
        left = badge.right() + 10
    if tile.dot is not None and not tile.dot.isNull():
        dot = text_scaled(12)
        tile.dot.paint(painter, QRect(right - dot, card.top() + 8, dot, dot))
    title_right = right - (text_scaled(16) if tile.dot is not None else 0)
    regular = QFont(painter.font())
    bold = QFont(regular)
    bold.setBold(True)
    line = painter.fontMetrics().height()
    rows = 1 + bool(tile.caption) + (tile.share is not None)
    top = card.top() + (card.height() - rows * line - 2) // 2
    painter.setFont(bold)
    painter.setPen(text if tile.enabled else quiet)
    painter.drawText(QRect(left, top, title_right - left, line), Qt.AlignmentFlag.AlignVCenter,
                     painter.fontMetrics().elidedText(tile.title, Qt.TextElideMode.ElideMiddle, title_right - left))
    painter.setFont(regular)
    if tile.caption:
        top += line
        painter.setPen(quiet)
        painter.drawText(QRect(left, top, right - left, line), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(tile.caption, Qt.TextElideMode.ElideRight, right - left))
    if tile.share is not None:
        _paint_share(painter, QRect(left, top + line + 2, right - left, line), palette, tile)
    painter.restore()


def _paint_share(painter: QPainter, room: QRect, palette: QPalette, tile: Tile) -> None:
    label = tile.share_text
    width = painter.fontMetrics().horizontalAdvance(label) + 6 if label else 0
    track = QRectF(room.left(), room.center().y() - 2, max(room.width() - width, 0), 4)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(palette.color(QPalette.ColorRole.Midlight))
    painter.drawRoundedRect(track, 2, 2)
    filled = QRectF(track)
    filled.setWidth(track.width() * max(0.0, min(1.0, float(tile.share or 0.0))))
    if filled.width() > 0:
        painter.setBrush(tile.tint or palette.color(QPalette.ColorRole.Highlight))
        painter.drawRoundedRect(filled, 2, 2)
    if label:
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(QRect(room.right() - width + 6, room.top(), width, room.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)


class RowTileDelegate(QStyledItemDelegate):
    """Paint a row as a card from its ``TILE_ROLE`` (or its first columns when the model has none)."""

    def __init__(self, parent: QWidget | None = None, *, icon_name: str = "details") -> None:
        super().__init__(parent)
        self.width = tile_size().width()  # the view widens the tiles to fill its rows
        self.icon_name = icon_name  # the badge of rows whose model draws no tiles of its own

    def sizeHint(self, _option: QStyleOptionViewItem, _index: ModelIndex) -> QSize:  # noqa: N802 - Qt's name
        """Qt: every tile has the same size (the view lays them out in a uniform grid)."""
        return QSize(self.width, tile_size().height())

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: ModelIndex) -> None:
        """Qt: draw the row's card."""
        card = QRect(option.rect).adjusted(2, 2, -2, -2)
        tile = self.tile(index)
        if tile is None:
            paint_card(painter, card, option.palette, option.state)
            painter.save()
            painter.setPen(option.palette.color(QPalette.ColorRole.Link))
            painter.drawText(card.adjusted(12, 0, -12, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
            painter.restore()
            return
        paint_tile(painter, card, option.palette, option.state, tile)

    def tile(self, index: ModelIndex) -> Tile | None:
        """The card of ``index``'s row; None draws a quiet card with the row's text only."""
        tile = index.data(TILE_ROLE)
        if isinstance(tile, Tile):
            return tile
        model = index.model()
        texts = [str(model.index(index.row(), column, index.parent()).data() or "")
                 for column in range(min(model.columnCount(index.parent()), 1 + _CAPTION_COLUMNS))]
        if not texts or not texts[0]:
            return None
        return Tile(self.icon_name, None, texts[0], " · ".join(text for text in texts[1:] if text))


TABLE_FIRST = frozenset({"largest", "problems", "types", "age"})  # lists that open as tables


class CardSwitch(QWidget):
    """A list shown as tiles (by default) or as its own table, with a switch remembered per list.

    ``table`` keeps its model, selection model, columns, sorting and every connection; the tiles view
    shares the model and the selection model, forwards clicks, double-clicks and Enter to the table's
    signals, and stands in for it as its focus proxy, so ``table.hasFocus()`` still says whether the
    list has the keyboard. ``menu_requested(view, point)``: a context menu was asked for on the tiles.
    """

    menu_requested = Signal(object, QPoint)
    mode_changed = Signal(str)

    def __init__(self, table: QAbstractItemView, key: str, parent: QWidget | None = None, *,
                 settings: QSettings | None = None, delegate: QStyledItemDelegate | None = None,
                 corner: QWidget | None = None, empty_text: Callable[[], str] | None = None) -> None:
        super().__init__(parent)
        self.table, self._key = table, f"card_view/{key}"
        self._settings = settings if settings is not None else card_settings()
        self._delegate = delegate
        self._empty_text = empty_text
        self._tiles: QAbstractItemView | None = None
        self._activate_on_return = False
        self.empty_hint: EmptyHint | None = None  # the tiles' own "nothing here" sentence, once built
        # Children are made with their parent and the table goes in last: every reparenting restyles the
        # whole moved subtree, which made each switch cost 5.6 ms (offscreen, 2026-12-12).
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(2)
        layout.addLayout(bar)
        self._layout = layout
        if corner is not None:
            bar.addWidget(corner, 1)
        else:
            bar.addStretch(1)
        self.sort = TileSort(table, self)  # tiles hide the column titles the table sorts by
        self.sort.hide()
        bar.addWidget(self.sort)
        self.buttons = {TILES: QToolButton(self), DETAILS: QToolButton(self)}
        group = QButtonGroup(self)
        for mode, button in self.buttons.items():
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIconSize(QSize(18, 18))
            group.addButton(button)
            button.clicked.connect(lambda _checked=False, chosen=mode: self.set_mode(chosen))
            bar.addWidget(button)
        layout.addWidget(table, 1)  # the tiles go beside it when built; one of the two is shown
        # Lists read row by row (largest files, problems, types, ages) start as tables (UI plan #309); a
        # remembered choice still wins.
        default = DETAILS if key in TABLE_FIRST else TILES
        saved = str(self._settings.value(self._key, default)) if self._settings is not None else default
        self._mode = saved if saved in (TILES, DETAILS) else default
        self.buttons[self._mode].setChecked(True)
        # A bound method, not a lambda: Qt drops the connection when this switch is destroyed, while a
        # lambda would keep reaching deleted tiles after every window closes (CI, 2026-12-11).
        text_size_controller().changed.connect(self._text_size_changed)
        self.retranslate()

    @property
    def tiles(self) -> QAbstractItemView:
        """The tiles view, built the first time it is needed.

        Most lists are never opened in a session, and every widget a window holds is restyled at each
        theme change: building ten tile views up front made a window 32 % slower to open (892 against
        675 ms, offscreen, 2026-12-12) and pushed CI past its time limits.
        """
        if self._tiles is None:
            self._tiles = self._build_tiles(self._delegate or RowTileDelegate())
            self._tiles.hide()
            self._layout.insertWidget(1, self._tiles, 1)
            QWidget.setTabOrder(self.table, self._tiles)
            if self._empty_text is not None:
                self.empty_hint = EmptyHint(self._tiles, self._empty_text)
            if self._mode == TILES:
                self._show_mode()
        return self._tiles

    def _build_tiles(self, delegate: QStyledItemDelegate) -> QAbstractItemView:
        tiles = QListView()
        tiles.setViewMode(QListView.ViewMode.IconMode)
        tiles.setFlow(QListView.Flow.LeftToRight)
        tiles.setWrapping(True)
        tiles.setResizeMode(QListView.ResizeMode.Adjust)
        tiles.setMovement(QListView.Movement.Static)
        tiles.setUniformItemSizes(True)  # thousands of rows lay out without measuring each
        self._connect_tiles(tiles, delegate)
        return tiles

    def _connect_tiles(self, tiles: QAbstractItemView, delegate: QStyledItemDelegate) -> None:
        table = self.table
        tiles.setObjectName("card_tiles")
        tiles.setSelectionMode(table.selectionMode())
        tiles.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tiles.setMouseTracking(True)
        tiles.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        tiles.setItemDelegate(delegate)
        tiles.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tiles.customContextMenuRequested.connect(lambda point: self.menu_requested.emit(tiles, point))
        tiles.clicked.connect(table.clicked.emit)
        tiles.doubleClicked.connect(table.doubleClicked.emit)
        tiles.activated.connect(table.activated.emit)
        tiles.installEventFilter(self)
        from je_file_tree.gui.clipboard_copy import install_copy  # noqa: PLC0415 - a GUI service, loaded late
        install_copy(tiles, source=table)  # Ctrl+C copies the table's rows with their column titles
        self._bind(tiles)

    def bind(self) -> None:
        """Show the table's model in the tiles once the table has a model (``_bind``)."""
        if self._tiles is not None:
            self._bind(self._tiles)

    def _bind(self, tiles: QAbstractItemView) -> None:
        """Share the table's model and selection model, once the table has them.

        A table may be handed over before its model is set (a panel fills it later); Qt crashes when a
        view is given a selection model that does not exist, so binding waits for one.
        """
        model, selection = self.table.model(), self.table.selectionModel()
        if model is None or selection is None or tiles.selectionModel() is selection:
            return
        tiles.setModel(model)
        tiles.setSelectionModel(selection)  # one selection: menus and actions read the table's
        for signal in (model.modelReset, model.rowsInserted, model.rowsRemoved, model.layoutChanged):
            signal.connect(self._show_sort)
        self._show_sort()

    def _show_sort(self, *_args: object) -> None:
        """Offer the order only beside tiles there are; nothing is counted but the rows themselves."""
        model = self.table.model()
        wanted = self._mode == TILES and self.sort.available() and model.rowCount() > 0
        if wanted and self.sort.isHidden():
            self.sort.refresh()
        self.sort.setVisible(wanted)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: build the tiles the first time they come on screen; bind a table that got its model late."""
        if self._mode == TILES:
            self.tiles  # noqa: B018 - built on first use
        self.bind()
        super().showEvent(event)

    @property
    def mode(self) -> str:
        """``TILES`` or ``DETAILS``."""
        return self._mode

    @property
    def active(self) -> QAbstractItemView:
        """The view on screen."""
        return self.tiles if self._mode == TILES else self.table

    def set_mode(self, mode: str) -> None:
        """Show tiles or the table; the selection and the cursor are shared, so both keep them."""
        self._mode = TILES if mode == TILES else DETAILS
        if self._mode == TILES and self._tiles is None and not self.isVisible():
            self.buttons[TILES].setChecked(True)  # built when the list comes on screen
        else:
            self._show_mode()
        if self._settings is not None:
            self._settings.setValue(self._key, self._mode)
        self.mode_changed.emit(self._mode)

    def _show_mode(self) -> None:
        tiles = self._mode == TILES
        view = self.tiles if tiles else self.table
        self.bind()
        focused = self.table.hasFocus()
        hidden = self.table if tiles else self._tiles
        if hidden is not None:
            hidden.hide()
        view.show()
        self._show_sort()
        self.table.setFocusProxy(view if tiles else None)
        self.buttons[self._mode].setChecked(True)
        if focused:
            view.setFocus()
        current = self.table.currentIndex()
        if current.isValid():
            view.scrollTo(current)

    def retranslate(self) -> None:
        """Re-read the switch's texts and repaint its icons in the current palette."""
        for mode, button in self.buttons.items():
            button.setToolTip(tr(f"contents_{mode}"))
            button.setAccessibleName(tr(f"contents_{mode}"))
            button.setIcon(palette_icon(mode, self.palette()))
        if hasattr(self, "sort"):
            self.sort.retranslate()

    def refresh_hint(self) -> None:
        """Re-read the tiles' empty-list sentence (the table keeps its own hint)."""
        if self.empty_hint is not None:
            self.empty_hint.refresh()

    def _text_size_changed(self, _percent: int) -> None:
        self.fit()

    def fit(self) -> None:
        """Fill each row of tiles, widening them to share the spare room (``fit_tiles``)."""
        if isinstance(self._tiles, QListView):
            fit_tiles(self._tiles)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: redraw the switch's icons in a new palette."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "buttons"):
            self.retranslate()

    def activate_on_return(self) -> None:
        """Opt a read-only list into Return activation even on platforms where Return edits a row."""
        self._activate_on_return = True
        self.table.installEventFilter(self)  # the lazy tiles already use the resize filter

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt's name
        """Fit tiles and forward one explicit activation from the current view."""
        if event.type() == QEvent.Type.Resize and watched is self._tiles:
            self.fit()
        if (self._activate_on_return and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)
                and watched.isVisible() and watched is self.active):
            current = watched.currentIndex()
            if current.isValid() and watched.selectionModel().isSelected(current):
                event.accept()
                watched.activated.emit(current)
                return True
        return super().eventFilter(watched, event)


def fit_tiles(tiles: QListView) -> None:
    """Fill each row of ``tiles`` with whole tiles at the chosen text size, sharing the spare room.

    Measured on the view's own width with room for a scroll bar kept aside, so a scroll bar coming or
    going never changes the grid (and the grid never makes one come or go).
    """
    gap = text_scaled(TILE_GAP)
    smallest = tile_size()
    room = tiles.width() - 2 * tiles.frameWidth() - tiles.style().pixelMetric(
        QStyle.PixelMetric.PM_ScrollBarExtent) - 2
    columns = max(1, room // (smallest.width() + gap))
    cell = max(gap + 1, room // columns)
    delegate = tiles.itemDelegate()
    if hasattr(delegate, "width") and delegate.width != cell - gap:
        delegate.width = cell - gap
    grid = QSize(cell, smallest.height() + gap)
    if tiles.gridSize() != grid:
        tiles.setGridSize(grid)
        tiles.doItemsLayout()

