"""Questions before a file operation: action-named answers and one default-button rule."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from je_file_tree.gui.i18n import tr


def name_answers(dialog: QMessageBox, action: str, *, reversible: bool) -> None:
    """Name the Yes answer after the action and No "Cancel"; only a reversible action is the default.

    One rule for every question (UI review, U-20261219-09): a Recycle Bin move can be undone, so Enter
    performs it; a permanent, protected or hard-to-undo operation defaults to Cancel. Escape cancels.
    """
    dialog.button(QMessageBox.StandardButton.Yes).setText(action)
    dialog.button(QMessageBox.StandardButton.No).setText(tr("answer_cancel"))
    dialog.setDefaultButton(QMessageBox.StandardButton.Yes if reversible else QMessageBox.StandardButton.No)
    dialog.setEscapeButton(QMessageBox.StandardButton.No)


def confirm_entry_move(parent: QWidget, title: str, text: str, *, protected: bool = False,
                       action: str | None = None, details: str = "") -> QMessageBox.StandardButton:
    """Ask before a Recycle Bin move with literal text; a protected folder's question defaults to Cancel.

    ``action`` names the Yes answer when something else is asked (putting entries back); ``details`` is the
    full list behind *Show Details* when the text could only name the first entries.
    """
    icon = QMessageBox.Icon.Warning if protected else QMessageBox.Icon.Question
    dialog = QMessageBox(icon, title, "", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, parent)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(text)
    if details:
        dialog.setDetailedText(details)
    name_answers(dialog, action or tr("action_trash"), reversible=not protected)
    try:
        return QMessageBox.StandardButton(dialog.exec())
    finally:
        dialog.deleteLater()
