"""Accessible analysis navigation that follows the existing result-page indexes."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import (QEasingCurve, QEvent, QModelIndex, QPersistentModelIndex, QRect, QSettings, QSize,
                            QSignalBlocker, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QListWidget, QMenu, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from je_file_tree.gui.fluent_icons import palette_icon
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.navigation_profile import GROUPS, MODE_KEY, MODES, NavigationProfile
from je_file_tree.gui.page_history import PageHistory
from je_file_tree.gui.text_scale import text_scaled
from je_file_tree.gui.text_size import text_size_controller

_ICON_SIZE = 20
_CONTROL = 32  # the page-list, Back and Forward buttons
# Icons of the tool entries (``layout_profiles.LAUNCHERS``); page keys are their own icon names.
_LAUNCHER_ICONS = {"duplicates": "tiles", "media": "image", "review": "details", "history": "changes",
                   "tasks": "program"}  # also the task center page, whose key is not an icon name
_LAUNCHER_LABELS = {"duplicates": "tab_duplicates", "media": "action_media_distribution",
                    "review": "nav_review", "history": "action_history", "tasks": "action_tasks"}
_ITEM_PADDING = 30  # the style sheet's 8 px item padding on both sides, 3 px accent bar and slack
_PATH = " › "  # as ``command_palette`` joins a menu path
SECTION_ROLE = Qt.ItemDataRole.UserRole + 41  # a section caption drawn above the first page of its section
_GROUP_OF = {key: group for group, keys in GROUPS for key in keys}


class _SectionDelegate(QStyledItemDelegate):
    """Draw a small section caption above the first visible page of each section (UI plan #307)."""

    def _caption(self, option: QStyleOptionViewItem) -> int:
        return option.fontMetrics.height() + 6

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        return size + QSize(0, self._caption(option)) if index.data(SECTION_ROLE) else size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        caption = index.data(SECTION_ROLE)
        if not caption:
            super().paint(painter, option, index)
            return
        height = self._caption(option)
        top = QRect(option.rect.left() + 10, option.rect.top() + 2, option.rect.width() - 12, height - 4)
        painter.save()
        painter.setPen(option.palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(top, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, caption)
        painter.restore()
        rest = QStyleOptionViewItem(option)
        rest.rect = option.rect.adjusted(0, height, 0, 0)
        super().paint(painter, rest, index)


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
    mode_changed = Signal(str)
    launch_requested = Signal(str)  # a tool entry (``layout_profiles.LAUNCHERS``) was chosen

    def __init__(self, tabs: QTabWidget, parent: QWidget | None = None, icons: Sequence[str] = (), *,
                 settings: QSettings | None = None, launchers: Sequence[str] = ()) -> None:
        super().__init__(parent)
        self.tabs = tabs
        self._settings = settings
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(150)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(self.setFixedWidth)
        self._motion.finished.connect(self.width_changed)
        self._setup_transition(tabs)
        self.fold = QToolButton()
        self.fold.setCheckable(True)
        self.fold.setChecked(settings is not None and settings.value("navigation_folded", False, type=bool))
        self.fold.clicked.connect(self._fold)
        self.tree = self._pane_button()
        self.details = self._pane_button()
        # One key per page index, in page order, then the tool entries (indexes past the last page).
        self._icon_names = (*icons, *launchers)
        self._build_steps(tabs)
        mode = settings.value(MODE_KEY, "standard") if settings is not None else "standard"
        self.profile = NavigationProfile.read(mode, self._icon_names, settings)
        self._pages: tuple[int, ...] = ()
        self._open_extra: int | None = None  # a hidden page shown while it is open (``_show_open_page``)
        self._part: tuple[int, int] | None = None  # a page and the tool entry whose part of it is open
        self.list = QListWidget()
        self.list.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setObjectName("result_navigation")
        self.list.setItemDelegate(_SectionDelegate(self.list))
        self.combo = QComboBox()
        self.list.currentRowChanged.connect(self._choose_row)
        for widget in (self.list, self.combo):
            widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        self.combo.customContextMenuRequested.connect(self._combo_menu)
        self.combo.currentIndexChanged.connect(self._choose)
        tabs.currentChanged.connect(self._select)
        tabs.currentChanged.connect(self._visited)
        self._assemble()
        self.compact = False
        self.set_compact(False)
        text_size_controller().changed.connect(self._fit_text)

    def _assemble(self) -> None:
        """One row of controls, the pages, and the entry for the pages kept out of the list."""
        self.more = QToolButton()
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setMenu(QMenu(self.more))
        self.more.menu().aboutToShow.connect(self._fill_more)
        self._modes = self.mode_menu(self.more.menu())
        self.column = layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        # One row for the list itself and the steps between pages; a folded rail stacks them.
        self.steps = QWidget()
        self._controls = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.steps)
        self._controls.setContentsMargins(0, 0, 0, 0)
        self._controls.setSpacing(2)
        self._controls.addWidget(self.fold)
        self._controls.addStretch(1)
        self._controls.addWidget(self.back)
        self._controls.addWidget(self.forward)
        layout.addWidget(self.steps)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.more)
        layout.addWidget(self.combo, 1)
        self.take_switches()

    def take_switches(self) -> None:
        """Hold the pane switches beside the narrow page chooser; wide windows show them in the header."""
        for button in (self.tree, self.details):
            self.column.addWidget(button)

    def _fill_more(self) -> None:
        """The pages kept out of the list, then the choice of how many pages to list."""
        menu = self.more.menu()
        menu.clear()
        for key in self.profile.hidden_pages():
            index = self._icon_names.index(key)
            if self.is_launcher(index) or self.tabs.isTabVisible(index):
                action = menu.addAction(self._icon(index), self._label(index))
                action.triggered.connect(lambda _checked=False, chosen=index: self._open(chosen))
        menu.addSeparator()
        menu.addMenu(self._modes)

    def refresh(self) -> None:
        """Copy labels/visibility from the fixed page registry, preserving the active view."""
        with QSignalBlocker(self.list), QSignalBlocker(self.combo):
            self.list.clear()
            self.combo.clear()
            self._open_extra = None
            self._pages = tuple(self._icon_names.index(key) for key in self.profile.pages())
            for row, index in enumerate(self._pages):
                text = self._label(index)
                self.list.addItem(text)
                item = self.list.item(row)
                item.setIcon(self._icon(index))
                item.setHidden(not self._visible(index))
                item.setToolTip(text)
                if self._visible(index):
                    self.combo.addItem(self._icon(index), text, index)
            self._sections()
            self._select(self.tabs.currentIndex())
        self.list.setAccessibleName(tr("overview_navigation"))
        self.combo.setAccessibleName(tr("overview_navigation"))
        self.set_compact(self.compact)
        self.width_changed.emit()

    def _sections(self) -> None:
        """Caption the first visible page of each section; a folded rail shows icons only."""
        section = None
        for row, index in enumerate(self._pages):
            item = self.list.item(row)
            if item is None or not self._visible(index):
                continue
            key = self._icon_names[index]
            group = "pinned" if key in self.profile.pinned else _GROUP_OF.get(key, "tools")
            first = group != section and not self.fold.isChecked()
            item.setData(SECTION_ROLE, tr("nav_group_" + group) if first else None)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, tr("nav_group_" + group))
            section = group

    def _fit_text(self, _percent: int) -> None:
        self.set_compact(self.compact)

    def _build_steps(self, tabs: QTabWidget) -> None:
        """Back and Forward between pages: two buttons and Alt+Shift+Left/Right."""
        self.history = PageHistory()
        self._stepping = False
        self.back, self.forward = QToolButton(), QToolButton()
        for button, offset in ((self.back, -1), (self.forward, 1)):
            button.setMinimumSize(_CONTROL, _CONTROL)
            button.clicked.connect(lambda _checked=False, step=offset: self.step(step))
        for sequence, offset in (("Alt+Shift+Left", -1), ("Alt+Shift+Right", 1)):
            shortcut = QShortcut(QKeySequence(sequence), tabs)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda step=offset: self.step(step))

    def is_launcher(self, index: int) -> bool:
        """Whether ``index`` is a tool entry rather than a result page."""
        return index >= self.tabs.count()

    def _visited(self, index: int) -> None:
        if 0 <= index < self.tabs.count() and not self._stepping:
            self.history.visit(self._icon_names[index])
        self._update_steps()

    def step(self, offset: int) -> None:
        """Go back (negative) or forward through the pages opened in this window."""
        available = {key for i, key in enumerate(self._icon_names) if not self.is_launcher(i) and self._visible(i)}
        key = self.history.step(offset, available)
        if key is not None:
            self._stepping = True
            try:
                self.tabs.setCurrentIndex(self._icon_names.index(key))
            finally:
                self._stepping = False
        self._update_steps()

    def _update_steps(self) -> None:
        self.back.setEnabled(self.history.can_back)
        self.forward.setEnabled(self.history.can_forward)
        for button, key in ((self.back, "nav_back"), (self.forward, "nav_forward")):
            button.setToolTip(tr(key) + (" (Alt+Shift+Left)" if button is self.back else " (Alt+Shift+Right)"))
            button.setAccessibleName(tr(key))

    @staticmethod
    def _pane_button() -> QToolButton:
        button = QToolButton()
        button.setCheckable(True)
        button.setChecked(True)
        button.setMinimumSize(_CONTROL, _CONTROL)
        return button

    def _fold(self, checked: bool) -> None:
        previous = self.width()
        self._sections()
        self._update_steps()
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
        folded = self.fold.isChecked()
        self.fold.setMinimumSize(_CONTROL, _CONTROL)
        for button, name, icon in (
            (self.fold, "rail_expand" if folded else "rail_fold", "menu"),
            (self.back, "", "back"), (self.forward, "", "forward"),
            (self.tree, "rail_tree", "pane_tree"), (self.details, "details_title", "pane_details"),
            (self.more, "nav_more", "more"),
        ):
            button.setIcon(palette_icon(icon, self.palette()))
            button.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
            if name:
                button.setToolTip(tr(name))
                button.setAccessibleName(tr(name))
        self.more.setText(tr("nav_more"))
        self.more.setToolTip(tr("nav_more") + "\n" + tr("nav_more_tip"))
        style = Qt.ToolButtonStyle
        self.more.setToolButtonStyle(style.ToolButtonIconOnly if folded else style.ToolButtonTextBesideIcon)
        self.more.setVisible(not self.compact and bool(self.profile.hidden))
        direction = QBoxLayout.Direction
        self._controls.setDirection(direction.TopToBottom if folded else direction.LeftToRight)

    def set_compact(self, compact: bool) -> None:
        """Use a horizontal chooser on narrow windows without losing the user's sidebar preference."""
        self._motion.stop()
        self.compact = compact
        self.column.setDirection(QBoxLayout.Direction.LeftToRight if compact else QBoxLayout.Direction.TopToBottom)
        self.list.setVisible(not compact)
        self.combo.setVisible(compact)
        self._buttons()
        self.steps.setVisible(not compact)
        self._update_steps()
        folded = self.fold.isChecked()
        width = text_scaled(188)
        with QSignalBlocker(self.list):
            for index in range(self.list.count()):
                item = self.list.item(index)
                label = self._label(self._pages[index])
                item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
                item.setText("" if folded else label)
                width = max(width, self.list.fontMetrics().horizontalAdvance(label) + _ITEM_PADDING + _ICON_SIZE + 8)
        if compact:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16_777_215)
        else:
            self.setFixedWidth(text_scaled(52) if folded else min(width, text_scaled(240)))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: repaint the page icons in the new palette's text colour (themes, high contrast)."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self._icon_names:
            self._buttons()
            for index in range(self.list.count()):
                self.list.item(index).setIcon(self._icon(self._pages[index]))
            for row in range(self.combo.count()):
                self.combo.setItemIcon(row, self._icon(self.combo.itemData(row)))

    def _icon(self, index: int) -> QIcon:
        if not 0 <= index < len(self._icon_names):
            return QIcon()
        key = self._icon_names[index]
        return palette_icon(_LAUNCHER_ICONS.get(key, key), self.palette())

    def _label(self, index: int) -> str:
        key = self._icon_names[index]
        text = tr(_LAUNCHER_LABELS[key]).rstrip("….") if self.is_launcher(index) else self.tabs.tabText(index)
        return "★ " + text if key in self.profile.pinned else text

    def _visible(self, index: int) -> bool:
        shown = True if self.is_launcher(index) else self.tabs.isTabVisible(index)
        return shown and self._icon_names[index] not in self.profile.hidden

    def _choose_row(self, row: int) -> None:
        if 0 <= row < len(self._pages) and self._visible(self._pages[row]):
            self._open(self._pages[row])

    def _choose(self, index: int) -> None:
        page = self.combo.itemData(index)
        if isinstance(page, int):
            self._open(page)

    def page_commands(self, before: Callable[[], None]) -> list[tuple[str, QAction]]:
        """Every result page, hidden ones included, as "Go to › page" commands for Ctrl+K.

        ``before`` runs first (the window shows its results). The actions belong to this navigation and are
        made again for each palette.
        """
        found = []
        for index, key in enumerate(self._icon_names):
            if not self.is_launcher(index) and not self.tabs.isTabVisible(index):
                continue
            label = self._label(index).removeprefix("★ ")
            action = QAction(self._icon(index), label, self)
            action.triggered.connect(lambda _checked=False, chosen=index: (before(), self._open(chosen)))
            action.setObjectName("page_" + key)
            found.append((tr("palette_pages") + _PATH + label, action))
        return found

    def show_part(self, page: int, key: str | None) -> None:
        """Mark the tool entry ``key`` while its part of ``page`` is open, such as the duplicates of the clean-up."""
        self._part = (page, self._icon_names.index(key)) if key is not None else None
        self._select(self.tabs.currentIndex())

    def _open(self, index: int) -> None:
        if not self.is_launcher(index) and (self._part is None or self._part[0] != index):
            self.tabs.setCurrentIndex(index)
            return
        self._select(self.tabs.currentIndex())  # the list keeps showing the open page
        self.launch_requested.emit(self._icon_names[index])

    def _setup_transition(self, tabs: QTabWidget) -> None:
        self._accent = QWidget(tabs)
        self._accent.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._accent.setBackgroundRole(QPalette.ColorRole.Highlight)
        self._accent.setAutoFillBackground(True)
        self._accent.hide()
        self._transition = QVariantAnimation(self)
        self._transition.setDuration(150)
        self._transition.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._transition.setStartValue(0)
        self._transition.valueChanged.connect(self._accent.setFixedWidth)
        self._transition.finished.connect(self._accent.hide)
        tabs.currentChanged.connect(self._page_changed)

    def _page_changed(self, index: int) -> None:
        self._transition.stop()
        self._accent.hide()
        if index < 0 or not self.tabs.isVisible() or self._settings is None:
            return
        if not self._settings.value("navigation_motion", True, type=bool):
            return
        self._accent.setFixedSize(0, 2)
        self._accent.raise_()
        self._accent.show()
        self._transition.setEndValue(self.tabs.width())
        self._transition.start()

    def _select(self, index: int) -> None:
        with QSignalBlocker(self.list), QSignalBlocker(self.combo):
            if index not in self._pages:
                return
            self._show_open_page(index)
            if self._part is not None and self._part[0] == index and self._visible(self._part[1]):
                index = self._part[1]
            row = self._pages.index(index)
            self.list.setCurrentRow(row if not self.list.item(row).isHidden() else -1)
            self.combo.setPlaceholderText(self._label(index))
            self.combo.setCurrentIndex(self.combo.findData(index))

    def _show_open_page(self, index: int) -> None:
        """Show a page kept out of the sidebar (standard mode, or hidden by the user) while it is open.

        Opened from a menu or Ctrl+K, it otherwise left the narrow chooser blank (UI plan #307).
        """
        previous, self._open_extra = self._open_extra, None
        if previous is not None and previous != index and previous in self._pages:
            self.list.item(self._pages.index(previous)).setHidden(True)
            if (position := self.combo.findData(previous)) >= 0:
                self.combo.removeItem(position)
        shown = True if self.is_launcher(index) else self.tabs.isTabVisible(index)
        if shown and not self._visible(index):
            self.list.item(self._pages.index(index)).setHidden(False)
            if self.combo.findData(index) < 0:
                self.combo.addItem(self._icon(index), self._label(index), index)
            self._open_extra = index

    def choose_mode(self, mode: str) -> None:
        """Switch profiles without changing scan settings or authorizing any operation."""
        self.apply_profile(NavigationProfile.read(mode, self._icon_names, self._settings))

    def apply_profile(self, profile: NavigationProfile) -> None:
        """Keep workspace tabs with the same preferences in sync."""
        if self._settings is not None:
            profile.save(self._settings)
        for nav in self.window().findChildren(ResultNavigation):
            if nav is not self and self._settings is not None and nav._settings is self._settings:
                nav._apply(profile)
        self._apply(profile)

    def _apply(self, profile: NavigationProfile) -> None:
        previous = self.profile.mode
        self.profile = profile
        active = self.tabs.currentIndex()
        if active >= 0 and self._icon_names[active] in profile.hidden:
            self.tabs.setCurrentIndex(self._icon_names.index("folder"))
        self.refresh()
        if previous != profile.mode:
            self.mode_changed.emit(profile.mode)

    def _list_menu(self, point) -> None:
        item = self.list.itemAt(point)
        if item is not None:
            self._popup(self._pages[self.list.row(item)], self.list.viewport().mapToGlobal(point))

    def _combo_menu(self, point) -> None:
        self._popup(self.tabs.currentIndex(), self.combo.mapToGlobal(point))

    def _popup(self, index, position) -> None:
        if 0 <= index < len(self._icon_names):
            menu = QMenu(self)
            menu.setAttribute(Qt.WA_DeleteOnClose)
            self._commands(menu, self._icon_names[index])
            menu.popup(position)

    def _commands(self, menu: QMenu, key: str) -> None:
        current = self.profile
        unavailable = frozenset(name for i, name in enumerate(self._icon_names)
                                if not self.is_launcher(i) and not self.tabs.isTabVisible(i))
        pin = "interface_unpin" if key in current.pinned else "interface_pin"
        for title, change in ((pin, current.toggle_pin(key)),
                              ("dash_up", current.move(key, -1, unavailable=unavailable)),
                              ("dash_down", current.move(key, 1, unavailable=unavailable)),
                              ("interface_show", current.toggle_hidden(key))):
            action = menu.addAction(tr(title))
            action.setEnabled(current != change)
            if title == "interface_show":
                action.setCheckable(True)
                action.setChecked(key not in current.hidden)
            action.triggered.connect(lambda _checked=False, profile=change: self.apply_profile(profile))

    def mode_menu(self, parent: QMenu) -> QMenu:
        """Expose all pages, including hidden ones, to mouse and keyboard users."""
        menu = parent.addMenu(tr("interface_mode"))
        menu.aboutToShow.connect(lambda: self._fill_menu(menu))
        return menu

    def _fill_menu(self, menu: QMenu) -> None:
        for action in menu.actions():
            if action.menu() is not None:
                action.menu().deleteLater()
        menu.clear()
        for mode in MODES:
            action = menu.addAction(tr("interface_" + mode))
            action.setCheckable(True)
            action.setChecked(mode == self.profile.mode)
            action.triggered.connect(lambda _checked=False, chosen=mode: self.choose_mode(chosen))
        pages = menu.addMenu(tr("interface_pages"))
        for key in self.profile.pages():
            index = self._icon_names.index(key)
            page = pages.addMenu(self._icon(index), self._label(index))
            self._commands(page, key)
        pages.addSeparator()
        pages.addAction(tr("interface_reset"), lambda: self.apply_profile(
            NavigationProfile.default(self.profile.mode, self._icon_names)))
