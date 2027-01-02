"""Save the visible comparison with full details or report-local folder numbers."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from je_file_tree.gui.i18n import tr
from je_file_tree.gui.report_output import ReportInputs, choose_report


class ChangePageButton(QToolButton):
    """Keep the existing save action one click away. The arrow offers a separate path-free copy."""

    requested = Signal(bool)

    def __init__(self, description: str) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu = QMenu(self)
        self.full = menu.addAction("")
        self.shared = menu.addAction("")
        self.setMenu(menu)
        self.clicked.connect(self._normal)
        self.full.triggered.connect(self._normal)
        self.shared.triggered.connect(self._shared)
        self.retranslate(description)

    def _normal(self) -> None:
        self.requested.emit(False)

    def _shared(self) -> None:
        self.requested.emit(True)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt
        """Expose both exports to keyboard users even on styles that leave Down unbound."""
        if (event.key() == Qt.Key.Key_Down and
                event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.AltModifier)):
            event.accept()
            self.showMenu()
            return
        super().keyPressEvent(event)

    def retranslate(self, description: str) -> None:
        """Describe exactly what the main button and the two menu actions include."""
        self.setText(tr("delta_page_short"))
        self.setAccessibleName(tr("delta_save_full"))
        self.full.setText(tr("delta_save_full"))
        self.shared.setText(tr("delta_save_shared"))
        hint = description + "\n" + tr("delta_shared_hint")
        self.setToolTip(hint)
        self.setAccessibleDescription(hint)


def choose_change_page(parent: QWidget, shared: bool) -> tuple[str, ReportInputs]:
    """Use distinct default names while retaining the source checks on both sides of the chooser."""
    title = tr("delta_save_shared") if shared else tr("delta_save")
    name = "changes-shared.html" if shared else "changes.html"
    return choose_report(parent, title, name, tr("html_filter"))
