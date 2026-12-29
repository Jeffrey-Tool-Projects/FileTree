"""Full-width cards on the grouped tree, sharing its current row, selection and expansion state."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import (
    QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QPersistentModelIndex, QRect, QSize,
    QTimer, Qt, Signal,
)
from PySide6.QtGui import QIcon, QKeyEvent, QMouseEvent, QPainter, QPalette, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QMenu, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
    QStyleOptionButton, QStyleOptionViewItem, QToolButton, QToolTip, QTreeView, QWidget,
)

from je_file_tree.gui.cards import DETAILS, TILES, card_settings, paint_badge, paint_card
from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled


class _RowHeight(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(text_scaled(240), max(text_scaled(80), 3 * option.fontMetrics.height() + 16))


class GroupTree(QTreeView):
    """Draw only visible cards. The native view still owns keyboard, menus and row selection."""

    cards = False
    risks: tuple[str, ...] = ()
    keeper_controls = False
    cleanup_checks = False
    check_all_requested = Signal()
    keeper_requested = Signal()

    def setModel(self, model) -> None:
        """Qt: also expose more members of a long group once its last loaded line scrolls into view."""
        self._scroll_target = QPersistentModelIndex()
        super().setModel(model)
        if not hasattr(self, "_fetch_timer"):
            self._fetch_timer = QTimer(self)
            self._fetch_timer.setSingleShot(True)
            self._fetch_timer.timeout.connect(self.fetch_visible)
            self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _scrolled(self) -> None:
        self._scroll_target = QPersistentModelIndex()
        self._fetch_timer.start(0)

    def scrollTo(self, index: QModelIndex, hint: QTreeView.ScrollHint = QTreeView.ScrollHint.EnsureVisible) -> None:
        """Qt: inserting a batch above a jump destination would push it out of view."""
        super().scrollTo(index, hint)
        if hasattr(self, "_fetch_timer"):
            self._scroll_target = QPersistentModelIndex(index)
            self._fetch_timer.start(0)

    def fetch_visible(self) -> None:
        """Load visible tails, deferring those above a jump until the user scrolls again."""
        model = self.model()
        if not hasattr(model, "hidden_count"):
            return
        area = self.viewport().rect()
        fetched = False
        target = self._scroll_target
        start = 0
        if target.isValid() and self.visualRect(target).intersects(area):
            parent = target.parent()
            start = parent.row() if parent.isValid() else target.row()
        for row in range(start, model.rowCount()):
            if not model.hidden_count(row):
                continue
            parent = model.index(row, 0)
            if self.isExpanded(parent):
                last = self.visualRect(model.index(model.rowCount(parent) - 1, 0, parent))
                if last.isValid() and last.intersects(area):
                    model.fetchMore(parent)
                    fetched = True
        if fetched:
            self._fetch_timer.start(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Qt: a taller view may reveal the end of a group's loaded lines."""
        super().resizeEvent(event)
        if hasattr(self, "_fetch_timer"):
            self._fetch_timer.start(0)

    def set_cards(self, enabled: bool) -> None:
        if self.cards == enabled:
            return
        top = self.indexAt(self.viewport().rect().topLeft())
        self.cards = enabled
        if self.cleanup_checks:
            self.model().capture_invalidated.emit()
        self.setHeaderHidden(enabled)
        self.setAlternatingRowColors(not enabled)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff if enabled else Qt.ScrollBarAsNeeded)
        if enabled and not hasattr(self, "_height"):
            self._height = _RowHeight(self)
        self.setItemDelegateForColumn(0, self._height if enabled else None)
        self.doItemsLayout()
        if top.isValid():
            self.scrollTo(top, QTreeView.ScrollHint.PositionAtTop)
        self.viewport().update()

    def _check_box(self, rect: QRect) -> QRect:
        side = text_scaled(22)
        return QRect(12, rect.center().y() - side // 2, side, side)

    def _keeper_box(self, rect: QRect) -> QRect:
        box = self._check_box(rect)
        box.moveRight(self.viewport().width() - 16)
        return box

    def viewportEvent(self, event: QEvent) -> bool:
        if self.cards and event.type() == QEvent.ToolTip:
            index = self.indexAt(event.pos())
            if index.parent().isValid():
                rect = self.visualRect(index)
                if self.keeper_controls and self._keeper_box(rect).contains(event.pos()):
                    QToolTip.showText(event.globalPos(), tr("duplicates_keep_selected"), self)
                    return True
                if self._check_box(rect).contains(event.pos()):
                    hint = "group_kept_hint" if self.model().is_keeper(index) else "group_select_hint"
                    QToolTip.showText(event.globalPos(), tr(hint), self)
                    return True
            elif index.isValid():
                QToolTip.showText(event.globalPos(), index.data(Qt.ToolTipRole) or index.data(), self)
                return True
        return super().viewportEvent(event)

    def _toggle_check(self, index: QModelIndex) -> None:
        if not self.model().nodes_available:
            return
        flags = QItemSelectionModel.SelectionFlag
        if index.parent().isValid():
            self.selectionModel().setCurrentIndex(index, flags.Toggle | flags.Rows)
            return
        choice = flags.Deselect if index.data(Qt.CheckStateRole) == Qt.Checked else flags.Select
        self.model().mark_tail(index.row(), choice == flags.Select)
        count = self.model().rowCount(index)
        if not count:
            return
        rows = QItemSelection(self.model().index(0, 0, index), self.model().index(count - 1, 0, index))
        self.selectionModel().setCurrentIndex(index, flags.NoUpdate)
        self.selectionModel().select(rows, choice | flags.Rows)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        position = event.position().toPoint()
        if self.cleanup_checks and event.button() == Qt.LeftButton and not event.modifiers():
            item = self.indexAt(position).siblingAtColumn(0)
            if item.isValid():
                rect = self.visualRect(item)
                box = self._check_box(rect)
                if self.cards and not item.parent().isValid():
                    box.translate(box.width() + 6, 0)
                elif not self.cards:
                    box.moveLeft(rect.left())
                if box.contains(position):
                    self._toggle_check(item)
                    return
        if self.cards and event.button() == Qt.LeftButton and not event.modifiers():
            index = self.indexAt(position)
            rect = self.visualRect(index)
            first = index.siblingAtColumn(0)
            flags = QItemSelectionModel.SelectionFlag
            if index.isValid() and self._check_box(rect).contains(position):
                if index.parent().isValid():
                    if not self.model().is_keeper(first):
                        self.selectionModel().setCurrentIndex(first, flags.Toggle | flags.Rows)
                else:
                    self.setExpanded(first, not self.isExpanded(first))
                return
            if self.keeper_controls and index.parent().isValid() and self._keeper_box(rect).contains(position):
                self.selectionModel().setCurrentIndex(first, flags.NoUpdate)
                self.keeper_requested.emit()
                return
        super().mousePressEvent(event)

    def selectAll(self) -> None:
        """Qt: let cleanup include all matching entries, even in collapsed or partly loaded groups."""
        if self.cleanup_checks:
            self.check_all_requested.emit()
        else:
            super().selectAll()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        current = self.currentIndex()
        if self.cleanup_checks and current.isValid() and event.key() == Qt.Key_Space and not event.modifiers():
            self._toggle_check(current.siblingAtColumn(0))
            return
        if self.cards and event.key() == Qt.Key_Space and not event.modifiers() and current.parent().isValid():
            if not self.model().is_keeper(current):
                self.selectionModel().select(current, QItemSelectionModel.Toggle | QItemSelectionModel.Rows)
            return
        super().keyPressEvent(event)

    def drawRow(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        if not self.cards:
            super().drawRow(painter, option, index)
            return
        rect = QRect(4, option.rect.top() + 3, self.viewport().width() - 8, option.rect.height() - 6)
        state = option.state
        if self.selectionModel().isSelected(index):
            state |= QStyle.State_Selected
        if self.hasFocus() and index.siblingAtColumn(self.currentIndex().column()) == self.currentIndex():
            state |= QStyle.State_HasFocus
        painter.save()
        paint_card(painter, rect, option.palette, state)
        painter.setPen(option.palette.color(QPalette.Text))
        if index.parent().isValid():
            self._entry(painter, option, index, rect)
        else:
            self._group(painter, option, index, rect)
        painter.restore()

    def _group(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex, rect: QRect) -> None:
        arrow = QStyleOptionButton()
        arrow.initFrom(self)
        arrow.rect = self._check_box(rect)
        symbol = QStyle.PE_IndicatorArrowDown if self.isExpanded(index) else QStyle.PE_IndicatorArrowRight
        self.style().drawPrimitive(symbol, arrow, painter, self)
        text = rect.adjusted(arrow.rect.right() + 4, 4, -10, -4)
        if self.cleanup_checks:
            check = QStyleOptionButton()
            check.initFrom(self)
            check.rect = arrow.rect.translated(arrow.rect.width() + 6, 0)
            check.state |= {Qt.Checked: QStyle.State_On, Qt.PartiallyChecked: QStyle.State_NoChange,
                            Qt.Unchecked: QStyle.State_Off}[index.data(Qt.CheckStateRole)]
            self.style().drawPrimitive(QStyle.PE_IndicatorCheckBox, check, painter, self)
            text.setLeft(check.rect.right() + 6)
        painter.setFont(option.font)
        caption = str(index.data())
        if index.row() < len(self.risks):
            caption += "\n" + tr(f"cleanup_risk_{self.risks[index.row()]}")
        painter.drawText(text, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, caption)

    def _entry(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex, rect: QRect) -> None:
        check = QStyleOptionButton()
        check.initFrom(self)
        check.rect = self._check_box(rect)
        kept = self.model().is_keeper(index)
        if kept:
            check.state &= ~QStyle.State_Enabled
        check.state |= QStyle.State_On if self.selectionModel().isSelected(index) else QStyle.State_Off
        self.style().drawPrimitive(QStyle.PE_IndicatorCheckBox, check, painter, self)
        if self.keeper_controls:
            radio = QStyleOptionButton()
            radio.initFrom(self)
            radio.rect = self._keeper_box(rect)
            radio.state |= QStyle.State_On if kept else QStyle.State_Off
            self.style().drawPrimitive(QStyle.PE_IndicatorRadioButton, radio, painter, self)
            rect.setRight(radio.rect.left())
        side = text_scaled(44)
        badge = QRect(check.rect.right() + 10, rect.center().y() - side // 2, side, side)
        thumbnail = index.data(Qt.DecorationRole)
        if isinstance(thumbnail, QIcon) and not thumbnail.isNull():
            thumbnail.paint(painter, badge)
        else:
            name, tint = self.model().entry_badge(index)
            paint_badge(painter, badge, name, tint or option.palette.color(QPalette.Text))
        left = badge.right() + 10
        height = option.fontMetrics.height()
        line = QRect(left, rect.top() + (rect.height() - height * 3) // 2, max(0, rect.right() - left - 8), height)
        size, modified = index.siblingAtColumn(1).data(), index.siblingAtColumn(3).data()
        for row, value in enumerate((index.data(), f"{size}   ·   {modified}", index.data(Qt.ToolTipRole))):
            font = painter.font()
            font.setBold(row == 0)
            painter.setFont(font)
            text = painter.fontMetrics().elidedText(str(value), Qt.ElideMiddle, line.width())
            painter.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, text)
            line.translate(0, height)


class GroupActions(QWidget):
    """Keep the first actions on narrow panels and move the rest to a keyboard-accessible menu."""

    def __init__(self, view: GroupTree, key: str, buttons: Sequence[QPushButton], *, inline: int | None = None) -> None:
        super().__init__()
        self.view, self.key, self.actions = view, f"card_view/{key}", buttons
        # At most ``inline`` buttons stay in the row; the rest always live in "…" (UI plan #308: one primary
        # action and a short row instead of eleven buttons competing for the same width).
        self.inline = len(buttons) if inline is None else inline
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)
        for button in buttons:
            bar.addWidget(button)
        self.more = QToolButton()
        self.more.setText("…")
        menu = QMenu(self.more)
        menu.aboutToShow.connect(self._fill_menu)
        self.more.setMenu(menu)
        self.more.setPopupMode(QToolButton.InstantPopup)
        bar.addWidget(self.more)
        bar.addStretch()
        self.buttons = {TILES: QToolButton(), DETAILS: QToolButton()}
        group = QButtonGroup(self)
        for mode, button in self.buttons.items():
            button.setAutoRaise(True)
            button.setCheckable(True)
            button.setIconSize(QSize(20, 20))
            group.addButton(button)
            button.clicked.connect(lambda _checked=False, choice=mode: self.set_mode(choice))
            bar.addWidget(button)
        self.settings = card_settings()
        saved = self.settings.value(self.key, TILES) if self.settings is not None else TILES
        self.set_mode(DETAILS if saved == DETAILS else TILES, persist=False)
        self.retranslate()

    def set_mode(self, mode: str, *, persist: bool = True) -> None:
        self.view.set_cards(mode == TILES)
        self.buttons[mode].setChecked(True)
        if persist and self.settings is not None:
            self.settings.setValue(self.key, mode)

    def _fill_menu(self) -> None:
        menu = self.more.menu()
        menu.clear()
        for button in self.actions:
            if button.isHidden():
                action = menu.addAction(button.text())
                action.setEnabled(button.isEnabled())
                action.setToolTip(button.toolTip())
                action.triggered.connect(button.click)

    def fit(self) -> None:
        room = self.width() - sum(button.sizeHint().width() + 4 for button in self.buttons.values())
        room -= self.more.sizeHint().width() + 4
        overflow = False
        for position, button in enumerate(self.actions):
            room -= button.sizeHint().width() + 4
            shown = room >= 0 and position < self.inline
            button.setVisible(shown)
            overflow = overflow or not shown
        self.more.setVisible(overflow)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit()

    def retranslate(self) -> None:
        self.more.setToolTip(tr("group_more"))
        self.more.setAccessibleName(tr("group_more"))
        self.view.setAccessibleDescription(tr("group_select_hint"))
        for mode, button in self.buttons.items():
            button.setToolTip(tr(f"contents_{mode}"))
            button.setAccessibleName(button.toolTip())
            button.setIcon(palette_icon(mode, self.palette()))
        self.fit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.PaletteChange, QEvent.FontChange) and hasattr(self, "buttons"):
            self.retranslate()
