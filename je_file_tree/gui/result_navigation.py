"""Accessible analysis navigation that follows the existing result-page indexes."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEasingCurve, QEvent, QSettings, QSize, QSignalBlocker, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QListWidget, QStyle, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget)

from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller

_ICON_SIZE = 24
_ITEM_PADDING = 34  # the style sheet's 10 px item padding on both sides, 3 px accent bar and slack


class AnalysisTabs(QTabWidget):
    """Size the analysis pane for its active page; hidden search controls must not squeeze the tree."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.currentChanged.connect(lambda _index: self.updateGeometry())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """Qt: retain the active page's controls without reserving every inactive page's width."""
        page = self.currentWidget()
        if page is None:
            return super().minimumSizeHint()
        frame = 2 * self.style().pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth)
        return page.minimumSizeHint() + QSize(frame, frame)


class ResultNavigation(QWidget):
    """Use a sidebar on wide windows and a compact chooser on narrow windows."""

    width_changed = Signal()

    def __init__(self, tabs: QTabWidget, parent: QWidget | None = None, icons: Sequence[str] = (), *,
                 settings: QSettings | None = None) -> None:
        super().__init__(parent)
        self.tabs = tabs
        self._settings = settings
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(150)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(self.setFixedWidth)
        self._motion.finished.connect(self.width_changed)
        self.fold = QToolButton()
        self.fold.setCheckable(True)
        self.fold.setChecked(settings is not None and settings.value("navigation_folded", False, type=bool))
        self.fold.clicked.connect(self._fold)
        self.tree = self._pane_button()
        self.details = self._pane_button()
        self._icon_names = tuple(icons)  # one fluent_icons name per page index, in page order
        self.list = QListWidget()
        self.list.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setObjectName("result_navigation")
        self.combo = QComboBox()
        self.list.currentRowChanged.connect(tabs.setCurrentIndex)
        self.combo.currentIndexChanged.connect(self._choose)
        tabs.currentChanged.connect(self._select)
        self.column = layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.fold)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.combo, 1)
        layout.addWidget(self.tree)
        layout.addWidget(self.details)
        self.compact = False
        self.set_compact(False)
        text_size_controller().changed.connect(self._fit_text)

    def refresh(self) -> None:
        """Copy labels/visibility from the fixed page registry, preserving the active view."""
        with QSignalBlocker(self.list), QSignalBlocker(self.combo):
            self.list.clear()
            self.combo.clear()
            for index in range(self.tabs.count()):
                text = self.tabs.tabText(index)
                self.list.addItem(text)
                item = self.list.item(index)
                item.setIcon(self._icon(index))
                item.setHidden(not self.tabs.isTabVisible(index))
                item.setToolTip(text)
                if self.tabs.isTabVisible(index):
                    self.combo.addItem(self._icon(index), text, index)
            self._select(self.tabs.currentIndex())
        self.list.setAccessibleName(tr("overview_navigation"))
        self.combo.setAccessibleName(tr("overview_navigation"))
        self.set_compact(self.compact)
        self.width_changed.emit()

    def _fit_text(self, _percent: int) -> None:
        self.set_compact(self.compact)

    @staticmethod
    def _pane_button() -> QToolButton:
        button = QToolButton()
        button.setCheckable(True)
        button.setChecked(True)
        button.setMinimumSize(36, 36)
        return button

    def _fold(self, checked: bool) -> None:
        previous = self.width()
        if self._settings is not None:
            self._settings.setValue("navigation_folded", checked)
        self.set_compact(self.compact)
        if (not self.compact and self.isVisible() and self._settings is not None
                and self._settings.value("navigation_motion", True, type=bool)):
            target = self.minimumWidth()
            self._motion.setStartValue(previous)
            self._motion.setEndValue(target)
            self.setFixedWidth(previous)
            self._motion.start()
        else:
            self.width_changed.emit()

    def _buttons(self) -> None:
        self.fold.setArrowType(Qt.ArrowType.RightArrow if self.fold.isChecked() else Qt.ArrowType.LeftArrow)
        self.fold.setMinimumSize(36, 36)
        self.fold.setText(tr("overview_navigation") if not self.fold.isChecked() else "")
        self.fold.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for button, name, icon in (
            (self.fold, "rail_expand" if self.fold.isChecked() else "rail_fold", ""),
            (self.tree, "rail_tree", "folder"), (self.details, "details_title", "document"),
        ):
            button.setToolTip(tr(name))
            button.setAccessibleName(tr(name))
            if icon:
                button.setIcon(palette_icon(icon, self.palette()))
                button.setText(tr(name))
                style = Qt.ToolButtonStyle
                button.setToolButtonStyle(style.ToolButtonIconOnly if self.compact or self.fold.isChecked()
                                          else style.ToolButtonTextBesideIcon)

    def set_compact(self, compact: bool) -> None:
        """Use a horizontal chooser on narrow windows without losing the user's sidebar preference."""
        self._motion.stop()
        self.compact = compact
        self.column.setDirection(QBoxLayout.Direction.LeftToRight if compact else QBoxLayout.Direction.TopToBottom)
        self.list.setVisible(not compact)
        self.combo.setVisible(compact)
        self.fold.setVisible(not compact)
        self._buttons()
        folded = self.fold.isChecked()
        width = text_scaled(200)
        with QSignalBlocker(self.list):
            for index in range(self.list.count()):
                item = self.list.item(index)
                label = self.tabs.tabText(index)
                item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
                item.setText("" if folded else label)
                width = max(width, self.list.fontMetrics().horizontalAdvance(label) + _ITEM_PADDING + _ICON_SIZE + 8)
        if compact:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16_777_215)
        else:
            self.setFixedWidth(text_scaled(64) if folded else min(width, text_scaled(240)))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: repaint the page icons in the new palette's text colour (themes, high contrast)."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self._icon_names:
            self._buttons()
            for index in range(self.list.count()):
                self.list.item(index).setIcon(self._icon(index))
            for row in range(self.combo.count()):
                self.combo.setItemIcon(row, self._icon(self.combo.itemData(row)))

    def _icon(self, index: int) -> QIcon:
        if not 0 <= index < len(self._icon_names):
            return QIcon()
        return palette_icon(self._icon_names[index], self.palette())

    def _choose(self, index: int) -> None:
        page = self.combo.itemData(index)
        if isinstance(page, int):
            self.tabs.setCurrentIndex(page)

    def _select(self, index: int) -> None:
        with QSignalBlocker(self.list), QSignalBlocker(self.combo):
            self.list.setCurrentRow(index)
            self.combo.setCurrentIndex(self.combo.findData(index))
