"""A clickable card with a large tinted icon, a title and a caption, as a file manager's start page shows
places and drives."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPalette
from PySide6.QtWidgets import QPushButton, QSizePolicy, QStyle, QWidget

from je_file_tree.gui.cards import paint_badge, paint_card
from je_file_tree.gui.text_scale import text_scaled

_HEIGHT, _MINIMUM_WIDTH, _BADGE = 64, 180, 40
_COMPACT_HEIGHT, _COMPACT_BADGE = 50, 32


class IconTile(QPushButton):
    """A push button drawn as a card; ``text()`` stays what keyboard users and screen readers get."""

    def __init__(self, icon_name: str, tint: QColor | str, title: str, caption: str = "",
                 parent: QWidget | None = None, *, compact: bool = False) -> None:
        super().__init__(parent)
        self.icon_name, self.tint = icon_name, QColor(tint)
        self._height, self._badge = (_COMPACT_HEIGHT, _COMPACT_BADGE) if compact else (_HEIGHT, _BADGE)
        self.title, self.caption = title, caption
        self.setText(" — ".join(part for part in (title, caption) if part).replace("&", "&&"))
        self.setAccessibleName(title)
        self.setAccessibleDescription(caption)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def set_kind(self, icon_name: str, tint: QColor | str) -> None:
        """Change the badge's icon and colour."""
        self.icon_name, self.tint = icon_name, QColor(tint)
        self.update()

    def set_texts(self, title: str, caption: str = "") -> None:
        """Change the title and caption (a language or unit change)."""
        self.title, self.caption = title, caption
        self.setText(" — ".join(part for part in (title, caption) if part).replace("&", "&&"))
        self.setAccessibleName(title)
        self.setAccessibleDescription(caption)
        self._keep_height()
        self.update()

    def event(self, event: QEvent) -> bool:
        """Qt: take the card's own height back after every polish, another theme or another text size."""
        handled = super().event(event)
        if event.type() in (QEvent.Type.Polish, QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._keep_height()
        return handled

    def _keep_height(self) -> None:
        """The style sheet gives every push button the least height of a text button (36 px), and Qt lets that
        win over the size policy: a short window squeezed the cards until their two lines met."""
        self.setMinimumHeight(self.sizeHint().height())

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Qt: one card height at the chosen text size."""
        lines = 2 if self.caption else 1
        height = max(text_scaled(self._height), self.fontMetrics().height() * lines + 8)
        return QSize(text_scaled(_MINIMUM_WIDTH), height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Qt: narrow windows shorten the texts rather than the card."""
        return QSize(text_scaled(_MINIMUM_WIDTH) // 2, self.sizeHint().height())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the card, its icon badge, the bold title and the quiet caption."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = self.palette()
        # The same card as every list tile (``cards.paint_card``): one fill, edge, radius and focus ring.
        state = QStyle.StateFlag.State_None
        if self.isDown():
            state |= QStyle.StateFlag.State_Selected
        elif self.underMouse():
            state |= QStyle.StateFlag.State_MouseOver
        if self.hasFocus():
            state |= QStyle.StateFlag.State_HasFocus
        paint_card(painter, self.rect(), palette, state)
        side = text_scaled(self._badge)
        badge = QRect(10, (self.height() - side) // 2, side, side)
        left, right = 10, self.width() - 10
        if self.width() >= side + self.fontMetrics().height() * 2 + 30:
            paint_badge(painter, badge, self.icon_name, self.tint, enabled=self.isEnabled())
            left = badge.right() + 10
        dot = self.icon()  # a marker beside the title (the removal-advice dot of a file)
        if not dot.isNull():
            size = text_scaled(12)
            dot.paint(painter, QRect(right - size, 8, size, size))
            right -= size + 4
        regular = QFont(self.font())
        bold = QFont(regular)
        bold.setBold(True)
        line = self.fontMetrics().height()
        top = (self.height() - (2 * line if self.caption else line)) // 2
        painter.setFont(bold)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        painter.drawText(QRect(left, top, right - left, line), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, right - left))
        if self.caption:
            painter.setFont(regular)
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(QRect(left, top + line, right - left, line), Qt.AlignmentFlag.AlignVCenter,
                             self.fontMetrics().elidedText(self.caption, Qt.TextElideMode.ElideMiddle, right - left))
        painter.end()

