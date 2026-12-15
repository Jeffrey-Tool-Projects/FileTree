"""Explicit default-off monitor preferences and bounded chosen-folder schedules."""

from __future__ import annotations

import os

from PySide6.QtCore import QLocale, QTime, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QTimeEdit,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QWidget,
)

from je_file_tree.core.automation import CADENCES, Automation
from je_file_tree.core.background import MAX_ROOTS, MonitorConfig
from je_file_tree.gui.autostart import Registration
from je_file_tree.gui.dialog_cards import DialogCheckBox, DialogRow, dialog_body
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.window_fit import fit_window


class BackgroundDialog(QDialog):
    """Review monitoring and a separate native login choice; cancel has no native effects."""

    def __init__(self, config: MonitorConfig, parent: QWidget, *, startup: Registration | None = None,
                 startup_error: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("action_background_monitor"))
        self.enabled = DialogCheckBox(tr("background_enable"))
        self.enabled.setChecked(config.enabled)
        self.startup = DialogCheckBox(tr("background_startup"))
        self.startup.setChecked(startup is not None and startup.installed)
        self.startup.setEnabled(startup is not None and not startup_error)
        self.startup.setToolTip(tr("background_startup_hint"))
        self.startup_detail = QLabel(startup_error or (startup.target if startup is not None else ""))
        self.startup_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.startup_detail.setWordWrap(True)
        self.enabled.toggled.connect(self._monitor_changed)
        self.threshold = QSpinBox()
        self.threshold.setRange(1, 50)
        self.threshold.setSuffix(" %")
        self.threshold.setValue(config.threshold)
        self.interval = QSpinBox()
        self.interval.setRange(1, 720)
        self.interval.setValue(config.interval_hours)
        self.growth = QSpinBox()
        self.growth.setRange(0, 2_000_000_000)

        self.roots = QListWidget()
        self.roots.addItems(config.roots)
        add = QPushButton(tr("background_add"))
        remove = QPushButton(tr("background_remove"))
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        controls = DialogRow(add, remove)
        hint = QLabel(tr("background_hint"))
        hint.setWordWrap(True)
        layout = QFormLayout()
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        dialog_body(self).addLayout(layout)
        layout.addRow(hint)
        layout.addRow(self.enabled)
        layout.addRow(self.startup)
        layout.addRow(self.startup_detail)
        layout.addRow(tr("background_threshold"), self.threshold)
        self._automation(layout, config.automation)
        growth_label = QLabel(tr("activity_limit"))
        growth_label.setWordWrap(True)
        growth_label.setBuddy(self.growth)
        layout.addRow(growth_label, self.growth)
        layout.addRow(tr("background_roots"), self.roots)
        layout.addRow(controls)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        fit_window(self, 600, 540)

    def _automation(self, layout: QFormLayout, options: Automation) -> None:
        self.form = layout
        self.cadence = QComboBox()
        for mode in CADENCES:
            self.cadence.addItem(tr("automation_" + mode), mode)
        self.cadence.setCurrentIndex(CADENCES.index(options.cadence))
        self.time = QTimeEdit(QTime(*divmod(options.minute, 60)))
        self.time.setDisplayFormat("HH:mm")
        self.weekday = QComboBox()
        locale = QLocale(current_language())
        for day in range(1, 8):
            self.weekday.addItem(locale.dayName(day), day)
        self.weekday.setCurrentIndex(min(7, options.day) - 1)
        self.monthday = QSpinBox()
        self.monthday.setRange(1, 31)
        self.monthday.setValue(options.day)
        self.idle = QSpinBox()
        self.idle.setRange(0, 240)
        self.idle.setValue(options.idle_minutes)
        self.battery = DialogCheckBox(tr("automation_battery"))
        self.battery.setChecked(options.defer_battery)
        self.cleanup = QSpinBox()
        self.cleanup.setRange(0, 2_000_000_000)
        self.cleanup.setValue(options.cleanup_mib)
        self.budgets = DialogCheckBox(tr("automation_budgets"))
        self.budgets.setChecked(options.budget_alerts)
        self.reports = DialogCheckBox(tr("automation_save"))
        self.reports.setChecked(options.reports)
        for key, control in (("automation_schedule", self.cadence), ("background_interval", self.interval),
                             ("automation_time", self.time), ("automation_weekday", self.weekday),
                             ("automation_monthday", self.monthday), ("automation_idle", self.idle),
                             ("automation_cleanup", self.cleanup)):
            label = QLabel(tr(key))
            label.setWordWrap(True)
            label.setBuddy(control)
            layout.addRow(label, control)
        for check in (self.battery, self.budgets, self.reports):
            layout.addRow(check)
        self.cadence.currentIndexChanged.connect(self._schedule_changed)
        self._schedule_changed()

    def _schedule_changed(self) -> None:
        mode = self.cadence.currentData()
        self.form.setRowVisible(self.interval, mode == "interval")
        self.form.setRowVisible(self.time, mode != "interval")
        self.form.setRowVisible(self.weekday, mode == "weekly")
        self.form.setRowVisible(self.monthday, mode == "monthly")

    def _monitor_changed(self, enabled: bool) -> None:
        if not enabled:
            self.startup.setChecked(False)

    def configuration(self) -> MonitorConfig:
        """Freeze the explicit choices; no filesystem traversal or command execution is performed."""
        mode = self.cadence.currentData()
        day = self.weekday.currentData() if mode == "weekly" else self.monthday.value()
        moment = self.time.time()
        options = Automation(mode, moment.hour() * 60 + moment.minute(), day, self.idle.value(),
                             self.battery.isChecked(), self.cleanup.value(), self.budgets.isChecked(),
                             self.reports.isChecked())
        return MonitorConfig(self.enabled.isChecked(), self.threshold.value(), self.interval.value(),
                             tuple(self.roots.item(index).text() for index in range(self.roots.count())), options)

    def _add(self) -> None:
        if self.roots.count() >= MAX_ROOTS:
            QMessageBox.warning(self, tr("action_background_monitor"), tr("background_limit"))
            return
        path = QFileDialog.getExistingDirectory(self, tr("background_add"))
        if path:
            self.roots.addItem(os.path.abspath(path))

    def _remove(self) -> None:
        for item in self.roots.selectedItems():
            self.roots.takeItem(self.roots.row(item))

    def _accept(self) -> None:
        try:
            self.configuration()
            if self.startup.isChecked() and not self.enabled.isChecked():
                raise ValueError(tr("background_startup_requires_monitor"))
        except ValueError as error:
            QMessageBox.warning(self, tr("action_background_monitor"), tr("background_error", detail=str(error)))
            return
        self.accept()
