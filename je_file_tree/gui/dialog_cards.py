"""Single-column cards for dialogs where row order, labels and review controls matter."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

from PySide6.QtCore import QEvent, QItemSelectionModel, QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QFont, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QBoxLayout, QCheckBox, QHBoxLayout, QLayout, QLineEdit, QListView,
    QPushButton, QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionButton, QStyleOptionViewItem,
    QStylePainter, QTableView, QToolTip, QVBoxLayout, QWidget,
)

from je_file_tree.gui.cards import CardSwitch, TILES, paint_badge, paint_card
from je_file_tree.gui.text_scale import text_scaled


class DialogCheckBox(QCheckBox):
    """Wrap the caption without changing the accessible text, shortcut or checked state."""

    _flags = Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextShowMnemonic

    def __init__(self, text: str) -> None:
        super().__init__(text)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        return QSize(self.fontMetrics().height() * 4, self.sizeHint().height())

    def _contents(self, option: QStyleOptionButton) -> QRect:
        return self.style().subElementRect(QStyle.SubElement.SE_CheckBoxContents, option, self)

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.rect.setWidth(width)
        area = self._contents(option)
        caption = self.fontMetrics().boundingRect(area, self._flags, self.text())
        return max(self.sizeHint().height(), caption.height() + option.rect.height() - area.height())

    def hitButton(self, pos) -> bool:  # noqa: N802 - Qt
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt
        if self.width() >= self.sizeHint().width():
            super().paintEvent(event)
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        area = self._contents(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_CheckBox, option)
        flags = int(self._flags) | int(Qt.AlignmentFlag.AlignVCenter)
        painter.drawItemText(area, flags, option.palette, self.isEnabled(), self.text(), QPalette.ColorRole.WindowText)


class DialogRow(QWidget):
    """Stack a row when its controls would be narrower than their translated minimums."""

    def __init__(self, *controls: QWidget, stretch: int | None = None, prefer_inline: bool = False) -> None:
        super().__init__()
        self._prefer_inline = prefer_inline
        self._row = QHBoxLayout(self)
        self._row.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._row.setContentsMargins(0, 0, 0, 0)
        for index, control in enumerate(controls):
            self._row.addWidget(control, int(index == stretch))
        if stretch is None and all(isinstance(control, QAbstractButton) for control in controls):
            self._row.addStretch(1)  # buttons as wide as their text, not as the window
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt
        return QSize(max((size.width() for size in self._sizes()), default=0), self._row.minimumSize().height())

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt
        """Let nested groups reclaim a full row after a narrow or hidden layout."""
        hint = super().sizeHint()
        # A stacked layout requests only its widest control. A stretching sibling then
        # takes the entire surplus, leaving the group stacked even in a wide window.
        if self._prefer_inline or isinstance(self.parentWidget(), DialogRow):
            hint.setWidth(max(hint.width(), self._inline_width()))
        return hint

    def _sizes(self) -> list[QSize]:
        items = (self._row.itemAt(i) for i in range(self._row.count()))
        return [item.sizeHint() if isinstance(item.widget(), QLineEdit) else item.minimumSize()
                for item in items if not item.isEmpty()]

    def _inline_width(self) -> int:
        sizes = self._sizes()
        return sum(size.width() for size in sizes) + self._row.spacing() * max(0, len(sizes) - 1)

    def event(self, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            direction = QBoxLayout.Direction
            stacked = self._inline_width() > self.width()
            self._row.setDirection(direction.TopToBottom if stacked else direction.LeftToRight)
            # A wrapping check box squeezed beside other controls takes a second line; the row's fixed
            # height kept only the first (media page at 125-250 %, U-20261219-02).
            wanted = self._row.heightForWidth(self.width()) if self._row.hasHeightForWidth() else -1
            minimum = wanted if wanted > self._row.sizeHint().height() else 0
            if minimum != self.minimumHeight():
                self.setMinimumHeight(minimum)
        return super().event(event)


def stack_widgets(layout: QVBoxLayout, widgets: Iterable[QWidget], grows: QWidget | None = None) -> None:
    """Put ``widgets`` below each other; ``grows`` takes the spare height and a button keeps its own width.

    A lone button as wide as its dialog reads as a banner, and its text sits far from the list it acts on.
    """
    for widget in widgets:
        layout.addWidget(widget, 1 if widget is grows else 0)
        if isinstance(widget, QPushButton):
            layout.setAlignment(widget, Qt.AlignmentFlag.AlignLeft)


def dialog_body(window: QWidget) -> QVBoxLayout:
    """Allow controls to scroll if translated button labels or large fonts exceed the available screen."""
    frame = QVBoxLayout(window)
    frame.setContentsMargins(0, 0, 0, 0)
    body = QWidget()
    layout = QVBoxLayout(body)
    scroll = QScrollArea()
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(body)
    frame.addWidget(scroll)
    return layout


class DialogCardDelegate(QStyledItemDelegate):
    """Each line names the columns it draws. The table model owns all data and check states."""

    def __init__(self, table: QAbstractItemView, icon: str, lines: tuple[tuple[int, ...], ...]) -> None:
        super().__init__(table)
        self.icon = icon
        self.lines = lines

    def labels(self, index: QModelIndex) -> list[str]:
        model = index.model()
        result = []
        for line, columns in enumerate(self.lines):
            fields = []
            for column in columns:
                value = index.siblingAtColumn(column).data()
                if value is None or value == "":
                    continue
                label = model.headerData(column, Qt.Orientation.Horizontal) if line else None
                fields.append(f"{label}  {value}" if label else str(value))
            result.append("  ·  ".join(fields).replace("\n", " · "))
        return result

    def sizeHint(self, option, _index) -> QSize:  # noqa: N802 - Qt
        return QSize(1, self.height(option.fontMetrics))

    def height(self, metrics) -> int:
        return max(text_scaled(76), (metrics.height() + 2) * len(self.lines) + text_scaled(24))

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802 - Qt
        """Expose the complete labels, including elided values and model-specific warnings."""
        if event.type() != QEvent.Type.ToolTip or not index.isValid():
            return super().helpEvent(event, view, option, index)
        lines = self.labels(index)
        tip = index.data(Qt.ItemDataRole.ToolTipRole)
        if tip and tip not in lines:
            lines.append(str(tip))
        text = escape("\n".join(lines)).replace("\n", "<br>")
        QToolTip.showText(event.globalPos(), f"<p>{text}</p>", view.viewport(), option.rect)
        return True

    @staticmethod
    def check_rect(rect: QRect) -> QRect:
        side = text_scaled(22)
        return QRect(rect.left() + text_scaled(12), rect.center().y() - side // 2, side, side)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        card = option.rect.adjusted(2, 3, -2, -3)
        palette = option.palette
        paint_card(painter, card, palette, option.state)
        painter.save()
        painter.setClipRect(card, Qt.ClipOperation.IntersectClip)
        left = card.left() + text_scaled(12)
        checked = index.data(Qt.ItemDataRole.CheckStateRole)
        if checked is not None:
            box = QStyleOptionButton()
            box.initFrom(option.widget)
            box.rect = self.check_rect(option.rect)
            box.state |= QStyle.StateFlag.State_On if checked == Qt.CheckState.Checked else QStyle.StateFlag.State_Off
            option.widget.style().drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck,
                                                box, painter, option.widget)
            left = box.rect.right() + text_scaled(10)
        side = text_scaled(44)
        badge = QRect(left, card.center().y() - side // 2, side, side)
        paint_badge(painter, badge, self.icon, palette.color(QPalette.ColorRole.Link))
        left = badge.right() + text_scaled(12)
        width = max(0, card.right() - left - text_scaled(12))
        regular = painter.font()
        bold = QFont(regular)
        bold.setBold(True)
        height = option.fontMetrics.height() + 2
        top = card.center().y() - len(self.lines) * height // 2
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        for line, label in enumerate(self.labels(index)):
            painter.setFont(regular if line else bold)
            mode = Qt.TextElideMode.ElideRight if line else Qt.TextElideMode.ElideMiddle
            text = painter.fontMetrics().elidedText(label, mode, width)
            painter.drawText(QRect(left, top, width, height), Qt.AlignmentFlag.AlignVCenter, text)
            top += height
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802 - Qt
        if not index.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            return False
        if event.type() == QEvent.Type.KeyPress:
            if event.key() not in (Qt.Key.Key_Space, Qt.Key.Key_Select) or event.isAutoRepeat():
                return False
        elif event.type() == QEvent.Type.MouseButtonRelease:
            if (event.button() != Qt.MouseButton.LeftButton
                    or not self.check_rect(option.rect).contains(event.position().toPoint())):
                return False
        else:
            return False
        role = Qt.ItemDataRole.CheckStateRole
        checked = index.data(role) == Qt.CheckState.Checked
        return model.setData(index, Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked, role)


class DialogCards(CardSwitch):
    """Keep Up, Down and Tab navigation predictable at every window width."""

    def __init__(self, table: QAbstractItemView, key: str, icon: str, *lines: tuple[int, ...]) -> None:
        super().__init__(table, key, delegate=DialogCardDelegate(table, icon, lines))
        self.tiles.setTabKeyNavigation(False)
        if isinstance(self.tiles, QListView):
            self.tiles.setViewMode(QListView.ViewMode.ListMode)
            self.tiles.setFlow(QListView.Flow.TopToBottom)
            self.tiles.setWrapping(False)
        self.tiles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tiles.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tiles.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.selectionModel().currentRowChanged.connect(self._describe)
        self.table.model().modelReset.connect(self._describe)
        self.fit()

    def _describe(self) -> None:
        current = self.table.currentIndex()
        lines = self.tiles.itemDelegate().labels(current) if current.isValid() else []
        self.tiles.setAccessibleDescription("\n".join(lines))

    def fit(self) -> None:
        if self._tiles is not None:
            height = self._tiles.itemDelegate().height(self._tiles.fontMetrics())
            self._tiles.setMinimumHeight(height + self._tiles.frameWidth() * 2 + text_scaled(8))
            if isinstance(self._tiles, QTableView):
                self._tiles.verticalHeader().setDefaultSectionSize(height)
            else:
                self._tiles.scheduleDelayedItemsLayout()

    def _show_mode(self) -> None:
        current = self.table.currentIndex()
        if self.mode == TILES and current.isValid() and current.column() != 0:
            self.table.selectionModel().setCurrentIndex(current.siblingAtColumn(0),
                                                        QItemSelectionModel.SelectionFlag.NoUpdate)
        super()._show_mode()


class FixedRowCards(DialogCards):
    """Render one card per fixed-height table row without laying out every offscreen index."""

    def _build_tiles(self, delegate: QStyledItemDelegate) -> QTableView:
        tiles = QTableView()
        tiles.setShowGrid(False)
        tiles.verticalHeader().hide()
        tiles.horizontalHeader().hide()
        self._connect_tiles(tiles, delegate)
        for column in range(1, self.table.model().columnCount()):
            tiles.hideColumn(column)
        tiles.horizontalHeader().setStretchLastSection(True)
        return tiles
