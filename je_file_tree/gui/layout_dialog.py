"""Edit quick actions and save named appearance and navigation presets."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton,
)

from je_file_tree.gui import layout_profiles as layouts, settings_file
from je_file_tree.gui.dialog_cards import dialog_body
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.settings_dialog import apply_settings


class LayoutDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle(tr("layout_manage"))
        self.values = settings_file.current(window.settings, current_language())
        self.library = json.loads(self.values["layout_library"])
        self.window_ = window
        self.names = QComboBox()
        self.names.setEditable(True)
        self.names.setInsertPolicy(QComboBox.NoInsert)
        self.names.lineEdit().setMaxLength(layouts.MAX_NAME)
        self.names.addItems(self.library)
        self.names.setCurrentIndex(-1)
        body = dialog_body(self)
        body.addWidget(self.names)
        commands = QHBoxLayout()
        body.addLayout(commands)
        for key, callback in (("layout_save", self.save), ("layout_load", self.load), ("layout_remove", self.remove)):
            button = QPushButton(tr(key))
            button.clicked.connect(callback)
            commands.addWidget(button)
        self.rows = QListWidget()
        body.addWidget(self.rows)
        self.automatic = not self.values["quick_tools"]
        self.fill(self.values["quick_tools"])
        self.rows.itemChanged.connect(self._edited)
        controls = QHBoxLayout()
        body.addLayout(controls)
        for key, callback in (("dash_up", lambda: self.move(-1)), ("dash_down", lambda: self.move(1)),
                              ("layout_default", lambda: self.fill(""))):
            button = QPushButton(tr(key))
            button.clicked.connect(callback)
            controls.addWidget(button)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.layout().addWidget(buttons)
        fit_window(self, 560, 480)

    def _edited(self):
        self.automatic = False

    def fill(self, raw):
        self.rows.clear()
        for key, visible in layouts.tools(raw, self.values["interface_mode"]):
            row = QListWidgetItem(self.window_._actions[key].text().replace("&", ""), self.rows)
            row.setData(Qt.UserRole, key)
            row.setCheckState(Qt.Checked if visible else Qt.Unchecked)
        self.automatic = not raw

    def move(self, step):
        index = self.rows.currentRow()
        if index >= 0 and 0 <= index + step < self.rows.count():
            self.rows.insertItem(index + step, self.rows.takeItem(index))
            self.rows.setCurrentRow(index + step)
            self._edited()

    def snapshot(self):
        values = {key: self.values[key] for key in layouts.KEYS}
        rows = (self.rows.item(i) for i in range(self.rows.count()))
        values["quick_tools"] = "" if self.automatic else json.dumps(
            [(row.data(Qt.UserRole), row.checkState() == Qt.Checked) for row in rows])
        return values

    def save(self):
        name = self.names.currentText().strip()
        if not layouts.valid_name(name) or name in self.library or len(self.library) >= layouts.LIMIT:
            QMessageBox.warning(self, self.windowTitle(), tr("layout_limit"))
            return
        self.library[name] = self.snapshot()
        self.names.addItem(name)
        self.names.setCurrentText(name)

    def load(self):
        if saved := self.library.get(self.names.currentText()):
            self.values.update(saved)
            self.fill(saved["quick_tools"])

    def remove(self):
        name = self.names.currentText()
        if name in self.library:
            del self.library[name]
            self.names.removeItem(self.names.findText(name))

    def accept(self):
        values = self.snapshot()
        values["layout_library"] = json.dumps(self.library, ensure_ascii=False)
        if not settings_file.SETTINGS["layout_library"].valid(values["layout_library"]):
            QMessageBox.warning(self, self.windowTitle(), tr("layout_limit"))
            return
        before = settings_file.current(self.window_.settings, current_language())
        apply_settings(self.window_, settings_file.changes(before, values))
        super().accept()


def manage_layouts(window):
    dialog = LayoutDialog(window)
    dialog.exec()
    dialog.deleteLater()
