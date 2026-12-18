"""View → Text size: one saved size for every text in the application, applied without a restart."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QMenu, QTableView, QWidget

from shiboken6 import isValid

from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.locale_font import apply_language_font
from je_file_tree.gui.text_scale import (
    AUTO_TEXT_SIZE,
    DEFAULT_TEXT_SIZE,
    TEXT_CHOICES,
    adaptive_percent,
    TEXT_SIZES,
    fit_rows,
    read_text_choice,
    set_text_percent,
    text_percent,
    text_scale,
)

TEXT_SIZE_KEY = "text_size"
_ADJUSTABLE = (QHeaderView.ResizeMode.Interactive, QHeaderView.ResizeMode.Fixed)


def saved_text_size(settings: QSettings) -> int:
    """Use automatic sizing on first launch and preserve every explicit fixed choice."""
    return read_text_choice(settings.value(TEXT_SIZE_KEY, AUTO_TEXT_SIZE))


def neighbour(percent: int, step: int) -> int:
    """The offered size ``step`` places from ``percent``, stopping at the smallest and the largest."""
    return TEXT_SIZES[max(0, min(len(TEXT_SIZES) - 1, TEXT_SIZES.index(percent) + step))]


class TextSizeController(QObject):
    """Apply one text size application-wide; ``changed`` follows once every open widget has its new font."""

    changed = Signal(int)

    choice = DEFAULT_TEXT_SIZE

    def apply(self, choice: int, window: QWidget | None = None) -> None:
        """Keep the saved mode separate from the current display percentage."""
        previous = self.choice
        self.choice = choice if choice in TEXT_CHOICES else DEFAULT_TEXT_SIZE
        percent = self.choice
        if self.choice == AUTO_TEXT_SIZE:
            percent = (adaptive_percent(window.width(), window.height())
                       if window is not None and window.isVisible() else DEFAULT_TEXT_SIZE)
        if previous != self.choice and percent == text_percent():
            self.changed.emit(percent)
        else:
            self._display(percent)

    def adapt(self, window: QWidget) -> None:
        if self.choice == AUTO_TEXT_SIZE and window.isWindow() and window.isVisible():
            percent = adaptive_percent(window.width(), window.height())
            if percent != text_percent():
                self._display(percent)

    def _display(self, percent: int) -> None:
        before = text_scale()
        set_text_percent(percent)
        if text_scale() == before:
            return
        apply_language_font(current_language())
        # Qt posts the new font to the windows; everything below measures text, so deliver it first.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.ApplicationFontChange)
        _fit_open_lists(text_scale() / before)
        self.changed.emit(text_percent())


def _fit_open_lists(ratio: float) -> None:
    """Keep the columns and rows of lists that are already open in proportion to their text."""
    for widget in QApplication.allWidgets():
        if isinstance(widget, QTableView):
            fit_rows(widget)
        if isinstance(widget, QHeaderView) and widget.orientation() == Qt.Orientation.Horizontal:
            _scale_columns(widget, ratio)


def _scale_columns(header: QHeaderView, ratio: float) -> None:
    # Keep fractional widths across repeated resize steps, but respect a manually dragged column.
    if not hasattr(header, "_filetree_widths"):
        header._filetree_widths = {}
    widths = header._filetree_widths
    stretched = header.logicalIndex(header.count() - 1) if header.stretchLastSection() else -1
    for section in range(header.count()):
        if section == stretched or header.sectionResizeMode(section) not in _ADJUSTABLE:
            continue
        hidden = header.isSectionHidden(section)
        if hidden:  # Qt tells a hidden column's width only while it is shown
            header.showSection(section)
        width = header.sectionSize(section)
        previous, exact = widths.get(section, (None, width))
        target = (exact if previous == width else width) * ratio
        header.resizeSection(section, round(target))
        widths[section] = (header.sectionSize(section), target)
        if hidden:
            header.hideSection(section)


def text_size_controller() -> TextSizeController:
    """Return the single controller attached to this QApplication."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise RuntimeError("a QApplication is required")
    controller = getattr(app, "_filetree_text_size_controller", None)
    if controller is None:
        controller = TextSizeController(app)
        app._filetree_text_size_controller = controller
    return controller


_NOTCH = 120  # angleDelta of one mouse-wheel notch


class WindowTextSize(QTimer):
    """Coalesce resize bursts. Embedded tabs and transient dialogs never resize the application."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setSingleShot(True)
        self.timeout.connect(self._adapt)
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.DevicePixelRatioChange)
                and watched.isWindow() and text_size_controller().choice == AUTO_TEXT_SIZE):
            self.start(0 if event.type() == QEvent.Type.Show else 120)
        return False

    def _adapt(self) -> None:
        text_size_controller().adapt(self.parent())


class TextSizeMenu(QMenu):
    """A translated View → Text size submenu: larger, smaller, reset and every offered size."""

    def __init__(self, parent: QMenu, settings: QSettings, owner: QWidget) -> None:
        super().__init__(parent)
        parent.addMenu(self)
        self.settings = settings
        self._owner = owner
        self.controller = text_size_controller()
        # Ctrl+= is the same key as Ctrl++ without Shift on most keyboards.
        self.larger = self._command([QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")], lambda: self.step(1))
        self.smaller = self._command([QKeySequence("Ctrl+-")], lambda: self.step(-1))
        self.reset = self._command([QKeySequence("Ctrl+0")], lambda: self.choose(DEFAULT_TEXT_SIZE))
        self.addSeparator()
        group = QActionGroup(self)
        self.actions_by_size: dict[int, QAction] = {}
        for percent in TEXT_CHOICES:
            action = self.addAction("")
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, chosen=percent: self.choose(chosen))
            self.actions_by_size[percent] = action
        self.controller.changed.connect(self._mark)
        self._mark(text_percent())
        self.retranslate()
        self._wheel = 0  # wheel turn not yet used, in eighths of a degree (120 per notch)
        # Ctrl + wheel is watched on the top-level native window only, never on the application: a filter on
        # the application ran Python for every event of every widget, which made the GUI tests 15-23% slower
        # (test_gui.py 37.8 s against 32.5 s, 2026-12-18) and pushed CI past its time limit (U-20261218-18).
        self._watched: QObject | None = None
        owner.installEventFilter(self)  # the owner's own events only: re-attach when it is shown
        self._attach()

    def _attach(self) -> None:
        handle = self._owner.window().windowHandle()
        if handle is not None and handle is not self._watched:
            if self._watched is not None and isValid(self._watched):
                self._watched.removeEventFilter(self)
            handle.installEventFilter(self)
            self._watched = handle

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt's name
        """Qt: attach to the window when the owner is shown; a Ctrl + wheel over one of its lists steps the size."""
        kind = event.type()
        if kind == QEvent.Type.Show and watched is self._owner:
            self._attach()
        elif (kind == QEvent.Type.Wheel and watched is self._watched
              and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            view = self.list_at(QApplication.widgetAt(event.globalPosition().toPoint()))
            if view is not None:
                self.wheel(event.angleDelta().y())
                return True
        return False

    def list_at(self, widget: QWidget | None) -> QAbstractItemView | None:
        """The list or tree of this menu's owner whose viewport holds ``widget``, or None."""
        while widget is not None:
            parent = widget.parentWidget()
            if isinstance(parent, QAbstractItemView) and parent.viewport() is widget:
                return parent if self._owner.isAncestorOf(parent) else None
            widget = parent
        return None

    def wheel(self, delta: int) -> None:
        """A Ctrl + wheel turn over one of this window's lists: one size step per notch."""
        self._wheel += delta
        notches = int(self._wheel / _NOTCH)
        if notches:
            self._wheel -= notches * _NOTCH
            self.step(1 if notches > 0 else -1)



    def _command(self, shortcuts: list[QKeySequence], run: Callable[[], None]) -> QAction:
        action = self.addAction("")
        action.setShortcuts(shortcuts)
        action.triggered.connect(lambda _checked=False: run())
        return action

    def retranslate(self) -> None:
        """Refresh the submenu labels in the current language without changing the choice."""
        self.setTitle(tr("menu_text_size"))
        self.larger.setText(tr("text_size_larger"))
        self.smaller.setText(tr("text_size_smaller"))
        self.reset.setText(tr("text_size_reset"))
        for percent, action in self.actions_by_size.items():
            if percent == AUTO_TEXT_SIZE:
                action.setText(tr("text_size_auto"))
                continue
            key = "text_size_default" if percent == DEFAULT_TEXT_SIZE else "text_size_percent"
            action.setText(tr(key, percent=percent))

    def choose(self, percent: int) -> None:
        """Use ``percent`` everywhere and remember it."""
        self.settings.setValue(TEXT_SIZE_KEY, percent)
        self.controller.apply(percent, self._owner.window())

    def step(self, places: int) -> None:
        """Move ``places`` sizes up (or down, when negative)."""
        self.choose(neighbour(text_percent(), places))

    def _mark(self, percent: int) -> None:
        self.actions_by_size[self.controller.choice].setChecked(True)
        self.larger.setEnabled(percent != TEXT_SIZES[-1])
        self.smaller.setEnabled(percent != TEXT_SIZES[0])
