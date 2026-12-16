"""Build typed Boolean clauses while keeping changes local until the user accepts."""

from __future__ import annotations

import time

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
)

from je_file_tree.core.search_logic import combine
from je_file_tree.core.search_terms import Observations, TermError, as_expression, compile_terms
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.search_ranges import UNITS
from je_file_tree.gui.window_fit import fit_window


def fits_query(text: str, limit: int) -> bool:
    """QLineEdit measures its limit in UTF-16 code units."""
    return len(text.encode("utf-16-le", "surrogatepass")) <= limit * 2


class SearchBuilder(QDialog):
    """Build a running expression, applying each new condition to the entire previous group."""

    def __init__(self, text: str, limit: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("logic_build"))
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint)
        fit_window(self, 690, 390)
        self.limit = limit
        self.history = [as_expression(text)]
        self.expression = ""
        layout = dialog_body(self)
        hint = QLabel(tr("logic_help"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName(tr("logic_build"))
        self.preview.setTabChangesFocus(True)
        layout.addWidget(self.preview, 1)
        self.join = QComboBox()
        self.join.addItem(tr("logic_and"), "AND")
        self.join.addItem(tr("logic_or"), "OR")
        self.join.setAccessibleName(tr("logic_build"))
        self.negate = QCheckBox(tr("logic_not"))
        self.field = QComboBox()
        self.field.setAccessibleName(tr("inline_add"))
        for key, label in (("name", "name"), ("ext", "extension"), ("size", "size"), ("modified", "modified")):
            self.field.addItem(tr("column_" + label), key)
        layout.addWidget(DialogRow(self.join, self.negate, self.field, stretch=2))
        self._value_controls(layout)
        self._actions(layout)
        self._field_changed()

    def _value_controls(self, layout) -> None:
        self.operator = QComboBox()
        self.operator.addItems([">=", ">", "=", "<", "<="])
        self.operator.setAccessibleName(tr("logic_operator"))
        self.value = QLineEdit()
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setAccessibleName(tr("column_modified"))
        self.unit = QComboBox()
        self.unit.addItems(UNITS)
        self.unit.setCurrentText("MiB")
        self.unit.setAccessibleName(tr("search_size_unit"))
        layout.addWidget(DialogRow(self.operator, self.value, self.date, self.unit, stretch=1))

    def _actions(self, layout) -> None:
        self.error = QLabel(tr("logic_error"))
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.more = QPushButton(tr("logic_more"))
        self.undo = QPushButton(tr("logic_undo"))
        self.clear = QPushButton(tr("logic_clear"))
        layout.addWidget(DialogRow(self.more, self.undo, self.clear))
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("logic_ok"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("logic_cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.more.clicked.connect(self._append)
        self.undo.clicked.connect(self._undo)
        self.clear.clicked.connect(self._clear)
        self.field.currentIndexChanged.connect(self._field_changed)
        for signal in (self.value.textChanged, self.date.dateChanged, self.join.currentIndexChanged,
                       self.operator.currentIndexChanged, self.unit.currentIndexChanged, self.negate.toggled):
            signal.connect(self._update)

    def _field_changed(self) -> None:
        field = self.field.currentData()
        self.value.clear()
        self.value.setVisible(field != "modified")
        self.value.setAccessibleName(self.field.currentText())
        self.value.setPlaceholderText({"name": "*.jpg", "ext": "mp4,mkv", "size": "100"}.get(field, ""))
        self.date.setVisible(field == "modified")
        self.operator.setVisible(field in ("size", "modified"))
        self.unit.setVisible(field == "size")
        self._update()

    def _clause(self) -> str:
        field, text = self.field.currentData(), self.value.text().strip()
        if field == "modified":
            text = self.operator.currentText() + self.date.date().toString("yyyy-MM-dd")
        elif not text:
            return ""
        elif field == "name":
            if '"' in text:
                raise TermError("name")
            text = f'"{text}"'
        elif any(c.isspace() or c in '()"' for c in text):
            raise TermError("value")
        elif field == "size":
            text = self.operator.currentText() + text + self.unit.currentText()
        return ("NOT " if self.negate.isChecked() else "") + field + ":" + text

    def _update(self) -> None:
        base = self.history[-1]
        self.join.setEnabled(bool(base))
        self.undo.setEnabled(len(self.history) > 1)
        draft = base
        valid = False
        try:
            clause = self._clause()
            if clause:
                draft = combine(base, clause, self.join.currentData())
            if not fits_query(draft, self.limit):
                raise TermError("length")
            name, tests = compile_terms(draft, time.time(), Observations(), None)
            valid = bool(tests) and not name
        except TermError:
            clause = ""
        self.preview.setPlainText(draft)
        self.expression = draft if valid else ""
        self.more.setEnabled(valid and bool(clause))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(valid)
        self.error.setVisible(not valid and bool(draft or self.value.text().strip()))

    def _reset(self) -> None:
        self.field.setCurrentIndex(0)
        self.value.clear()
        self.negate.setChecked(False)
        self._update()
        self.value.setFocus()

    def _append(self) -> None:
        self.history.append(self.expression)
        self._reset()

    def _undo(self) -> None:
        self.history.pop()
        self._reset()

    def _clear(self) -> None:
        self.history.append("")
        self._reset()
