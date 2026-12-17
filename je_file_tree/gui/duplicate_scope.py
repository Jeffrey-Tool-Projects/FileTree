"""Limit duplicate and comparison searches to recorded paths."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QLabel, QLineEdit, QPushButton, QWidget,
)

from je_file_tree.core.duplicates_compare import ComparisonScope, LOCATIONS
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.window_fit import fit_window


class ScopeDialog(QDialog):
    """Select a comparison boundary without opening files or changing any scan."""

    def __init__(self, root: Node, scope: ComparisonScope, parent: QWidget) -> None:
        super().__init__(parent)
        self.root = root
        self.setWindowTitle(tr("dupe_scope"))
        fit_window(self, 560, 330)
        layout = dialog_body(self)
        self.location = QComboBox()
        for mode in LOCATIONS:
            self.location.addItem(tr("dupe_" + mode), mode)
        self.location.setCurrentIndex(self.location.findData(scope.location))
        self.location.setAccessibleName(self.windowTitle())
        layout.addWidget(self.location)
        self.original = QLineEdit(scope.original)
        self.comparison = QLineEdit(scope.comparison)
        for key, field in (("original", self.original), ("comparison", self.comparison)):
            label = tr("dupe_" + key)
            field.setAccessibleName(label)
            button = QPushButton(label)
            button.clicked.connect(lambda _clicked=False, edit=field: self._pick(edit))
            layout.addWidget(DialogRow(button, field, stretch=1))
            field.textChanged.connect(self._validate)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.location.currentIndexChanged.connect(self._validate)
        self._validate()

    def _pick(self, field: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, field.accessibleName(), field.text() or self.root.path or "")
        if path:
            field.setText(path)

    @property
    def scope(self) -> ComparisonScope:
        """Validated comparison scope when accepted."""
        return ComparisonScope(self.location.currentData(), self.original.text(), self.comparison.text())

    def _validate(self) -> None:
        pair = self.location.currentData() == "two_folders"
        for field in (self.original, self.comparison):
            field.parentWidget().setVisible(pair)
        try:
            self.scope.search_root(self.root)
        except ValueError:
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
            self.hint.setText(tr("dupe_invalid"))
        else:
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)
            self.hint.setText(tr("dupe_scope_hint"))
