"""How a page's figures come about: one line that opens the whole explanation.

Several pages carried four lines of small print above or below their list (owners, programs, scan history).
The text matters when a number surprises, not on every visit, so it waits behind its question.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from je_file_tree.gui.i18n import tr


class FoldNote(QWidget):
    """A closed explanation with ``QLabel``'s ``setText`` and ``text``; the button opens and closes it."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setProperty("role", "disclosure")
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setProperty("role", "caption")
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.toggle)
        layout.addWidget(self.label)
        self.toggle.toggled.connect(self._open)
        self._open(False)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - stands in for a QLabel
        """Show ``text`` when opened; the question follows the current language."""
        self.label.setText(text)
        self.toggle.setText(tr("note_how"))
        self.toggle.setAccessibleDescription(text)

    def text(self) -> str:
        """The explanation, open or closed."""
        return self.label.text()

    def _open(self, opened: bool) -> None:
        self.label.setVisible(opened)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
