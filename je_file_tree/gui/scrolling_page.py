"""A page that fills its window while it fits and scrolls when the window is smaller than its minimum."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QScrollArea, QWidget


def reveal_control(control: QWidget) -> None:
    """Expose the actual control through nested viewports, from the inside out."""
    area = control.parentWidget()
    while area is not None:
        if isinstance(area, QScrollArea):
            viewport = area.viewport()
            bounds = control.rect().translated(control.mapTo(viewport, control.rect().topLeft()))
            if not viewport.rect().contains(bounds):
                area.ensureWidgetVisible(control)
        if area.isWindow():
            break
        area = area.parentWidget()


class ScrollingPage(QScrollArea):
    """Show ``page`` at the size of the window, but never below its minimum size.

    Without this a page's minimum height is its window's: the results page needed a window of 786 pixels
    at the system's text size and 1129 at 200 %, against 672 available on a 1920 x 1080 laptop at 150 %
    display scaling (2026-11-25), so the lower part of the window was off the screen.

    ``setWidgetResizable`` is not used: for a page with wrapping labels it asks for the preferred height,
    not the minimum, and scrolled a 1200 x 800 window the page fits in.
    """

    def __init__(self, page: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._after_resize = QTimer(self)
        self._after_resize.setSingleShot(True)
        self._after_resize.timeout.connect(self._reveal_focus)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidget(page)
        page.setAutoFillBackground(False)  # setWidget turns it on; the window's own background shows through
        self.viewport().setAutoFillBackground(False)
        page.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt's name
        """Qt: the page's minimum changes with its content, its active view and the text size."""
        if watched is self.widget():
            if event.type() == QEvent.Type.LayoutRequest:
                self._fit()
            elif event.type() == QEvent.Type.Resize:
                self._after_resize.start(0)  # wrapping controls can grow the page within a fixed viewport
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: fill the new size, also when a scroll bar has taken its share of it."""
        super().resizeEvent(event)
        self._fit()
        self._after_resize.start(0)  # the viewport can also shrink around a fixed page

    def _reveal_focus(self) -> None:
        """Check after wrapping rows settle. Tables and other large views manage their own scroll."""
        focused = self.window().focusWidget()
        if (isinstance(focused, (QAbstractButton, QComboBox, QLineEdit))
                and focused.isVisible() and self.isAncestorOf(focused)):
            reveal_control(focused)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt's name
        """Qt: the size is settled now, so the page can choose its layout for it."""
        super().showEvent(event)
        self._fit()

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802 - Qt
        """Reveal a Tab target even when it belongs to a different nested scroll area."""
        moved = super().focusNextPrevChild(forward)
        focused = self.window().focusWidget()
        if moved and focused is not None and self.isAncestorOf(focused):
            reveal_control(focused)
        return moved

    def _fit(self) -> None:
        page = self.widget()
        page.resize(self.viewport().size().expandedTo(page.minimumSizeHint().expandedTo(page.minimumSize())))
