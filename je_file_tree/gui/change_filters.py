"""Depth, byte counting and list filters shared by live and saved comparisons."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox,
    QVBoxLayout, QWidget,
)

from je_file_tree.core.change_report import CHANGE_KINDS, ChangeFilter
from je_file_tree.core.size_input import INPUT_LIMIT
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.search_ranges import UNITS, editable_size, exact_bytes
from je_file_tree.gui.window_fit import fit_window


@dataclass(frozen=True, slots=True)
class ChangeView:
    """A comparison's requested scope and the filters to apply to the resulting rows."""

    filters: ChangeFilter = ChangeFilter()
    depth: int | None = None
    breakdown: bool = False


def scope_fields(view: ChangeView = ChangeView()) -> tuple[QSpinBox, QCheckBox]:
    """Use the same level numbering and counting rule in both comparison dialogs."""
    depth = QSpinBox()
    depth.setRange(-1, 999_999)
    depth.setSpecialValueText(tr("saved_all_levels"))
    depth.setValue(-1 if view.depth is None else view.depth)
    depth.setToolTip(tr("saved_depth_hint"))
    depth.setAccessibleDescription(tr("saved_depth_hint"))
    breakdown = QCheckBox(tr("saved_breakdown"))
    breakdown.setChecked(view.breakdown)
    breakdown.setToolTip(tr("saved_breakdown_hint"))
    breakdown.setAccessibleDescription(tr("saved_breakdown_hint"))
    return depth, breakdown


def filter_fields(filters: ChangeFilter) -> tuple[QLineEdit, QComboBox, QLineEdit, QComboBox]:
    """Create the path, change type, minimum and binary unit editors for a comparison."""
    path = QLineEdit(filters.path_contains)
    path.setClearButtonEnabled(True)
    path.setPlaceholderText(tr("saved_path_hint"))
    path.setToolTip(tr("saved_path_hint"))
    kind = QComboBox()
    for name in CHANGE_KINDS:
        kind.addItem(tr(f"saved_kind_{name}"), name)
    kind.setCurrentIndex(kind.findData(filters.kind))
    minimum = QLineEdit()
    minimum.setMaxLength(INPUT_LIMIT)
    minimum.setPlaceholderText("0")
    units = QComboBox()
    units.addItems(UNITS)
    units.setAccessibleName(tr("search_size_unit"))
    if filters.min_change:
        size, unit = editable_size(filters.min_change)
        minimum.setText(size)
        units.setCurrentText(unit)
    return path, kind, minimum, units


def field_label(key: str, field: QWidget) -> QLabel:
    """Label a comparison field for keyboard focus and assistive technology."""
    label = QLabel(tr(key))
    label.setBuddy(field)
    field.setAccessibleName(label.text())
    return label


class ChangeFilterDialog(QDialog):
    """Edit the active list's filters without changing the displayed rows until Apply."""

    def __init__(self, view: ChangeView, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("changes_filter").removesuffix("…"))
        self.path, self.kind, self.minimum, self.units = filter_fields(view.filters)
        self.depth, self.breakdown = scope_fields(view)
        size = QHBoxLayout()
        size.addWidget(self.minimum, 1)
        size.addWidget(self.units)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(field_label("saved_path", self.path), self.path)
        form.addRow(field_label("saved_kind", self.kind), self.kind)
        form.addRow(field_label("saved_minimum", self.minimum), size)
        form.addRow(field_label("saved_depth", self.depth), self.depth)
        form.addRow(self.breakdown)
        hint = QLabel(tr("saved_breakdown_hint"))
        hint.setWordWrap(True)
        form.addRow(hint)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText(tr("saved_apply"))
        self.apply.setDefault(True)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText(tr("date_cancel"))
        cancel.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error, 1)
        layout.addWidget(buttons)
        self.minimum.textChanged.connect(self._validate)
        self.units.currentIndexChanged.connect(self._validate)
        self.path.setFocus()
        self.path.selectAll()
        fit_window(self, 460, 270)

    def settings(self) -> ChangeView:
        """Keep the requested depth independent of a particular snapshot's depth limit."""
        depth = self.depth.value()
        return ChangeView(self.filters(), None if depth < 0 else depth, self.breakdown.isChecked())

    def filters(self) -> ChangeFilter:
        """Return the current draft, rejecting invalid byte counts."""
        minimum = exact_bytes(self.minimum.text(), self.units.currentText()) or 0
        return ChangeFilter(self.kind.currentData(), minimum, self.path.text())

    def _validate(self) -> None:
        try:
            self.filters()
        except ValueError as error:
            self.error.setText(str(error))
        else:
            self.error.clear()
        self.error.setVisible(bool(self.error.text()))
        self.apply.setEnabled(not self.error.text())
