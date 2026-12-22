"""Give FileTree dialogs normal title-bar controls without changing their modality."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QDialog, QHeaderView, QInputDialog, QLayout, QMessageBox, QTextEdit,
)

from je_file_tree.gui.ui_preferences import bind_columns, remember_dialog

QWIDGETSIZE_MAX = (1 << 24) - 1  # Qt widget limit, not exported by PySide6


def install_dialog_windows(app: QApplication) -> None:
    """Cover nested dialogs and Qt convenience functions as well as FileTree's own dialogs."""
    if app.findChild(_DialogWindows, options=Qt.FindChildOption.FindDirectChildrenOnly) is None:
        # Qt owns the frame of these pickers, so the same controls work for file and colour choices.
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app.installEventFilter(_DialogWindows(app))


class _DialogWindows(QObject):
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt
        if event.type() == QEvent.Type.Show and isinstance(watched, QHeaderView):
            bind_columns(watched)
        if not isinstance(watched, QDialog):
            return False
        kind = event.type()
        if kind in (QEvent.Type.Polish, QEvent.Type.WindowTitleChange) and watched.windowTitle().endswith("…"):
            # Named after the menu entry, whose dots say that a window opens; this is that window.
            watched.setWindowTitle(watched.windowTitle().rstrip("…"))
        if kind in (QEvent.Type.Show, QEvent.Type.Hide):
            remember_dialog(watched, kind == QEvent.Type.Show)
        if kind == QEvent.Type.Polish and not watched.isVisible():
            # ChildAdded can occur in a Qt constructor, before changing the frame is safe.
            _title_bar(watched)
            if isinstance(watched, QMessageBox):
                _MessageSize(watched)
        elif kind == QEvent.Type.ParentChange and not watched.isVisible() and watched.testAttribute(
                Qt.WidgetAttribute.WA_WState_Polished):
            # On macOS QDialog.open() calls setParent(parent, Qt.Sheet), which replaces the window flags of a
            # dialog polished earlier (a file picker builds itself in its constructor): add the controls again.
            _title_bar(watched)
        elif kind == QEvent.Type.Show and isinstance(watched, (QInputDialog, QColorDialog)):
            layout = watched.layout()
            if layout is not None:
                layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
                watched.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        return False


def _title_bar(dialog: QDialog) -> None:
    flags = dialog.windowFlags()
    window = Qt.WindowType
    if not dialog.isWindow() or flags & window.FramelessWindowHint:
        return
    buttons = window.WindowMinMaxButtonsHint | window.WindowSystemMenuHint | window.WindowCloseButtonHint
    # Inverting the PySide flag enum can drop high bits, including WindowCloseButtonHint.
    remove = window.WindowContextHelpButtonHint | window.MSWindowsFixedSizeDialogHint
    flags = window((flags | buttons).value & ~remove.value)
    if flags != dialog.windowFlags():
        dialog.setWindowFlags(flags)


class _MessageSize(QTimer):
    """QMessageBox fixes both dimensions after show and again when its details change."""

    def __init__(self, box: QMessageBox) -> None:
        super().__init__(box)
        self._preferred = QSize()
        self._maximized = box.isMaximized()
        self.setSingleShot(True)
        self.timeout.connect(self._unlock)
        box.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt
        if event.type() == QEvent.Type.WindowStateChange:
            self._maximized = watched.isMaximized() and not watched.isMinimized()
        elif event.type() == QEvent.Type.Resize:
            if watched.minimumSize() != watched.maximumSize() and watched.windowState() == Qt.WindowState.WindowNoState:
                self._preferred = event.size()
            else:
                self.start()
        elif event.type() in (QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.start()
        return False

    def _unlock(self) -> None:
        box = self.parent()
        if box.isVisible() and box.minimumSize() == box.maximumSize():
            details = box.findChild(QTextEdit)
            if details is not None and details.isVisible():
                details.setMaximumHeight(QWIDGETSIZE_MAX)
            box.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
            box.setMinimumSize(box.layout().minimumSize())
            # Qt can silently leave maximized mode when the details button calls setFixedSize.
            if box.windowState() == Qt.WindowState.WindowNoState:
                if self._preferred.isValid():
                    box.resize(self._preferred.expandedTo(box.minimumSize()))
                if self._maximized:
                    box.setWindowState(Qt.WindowState.WindowMaximized)
