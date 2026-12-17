"""Explicit default-off monitor preferences and bounded chosen-folder schedules."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QLocale, QTime, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QLineEdit, QTimeEdit,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QWidget,
)

from je_file_tree.core.automation import CADENCES, Automation
from je_file_tree.core.background import (
    MAX_ADDITIONAL, MAX_CONFIG_BYTES, MAX_NAME, MAX_ROOTS, PRIORITIES, REPORT_TEMPLATES, MonitorConfig,
)
from je_file_tree.core.cleanup_policy import load_policy
from je_file_tree.gui.autostart import Registration
from je_file_tree.gui.dialog_cards import DialogCheckBox, DialogRow, dialog_body
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.schedule_transfer import SchedulePreview, read_schedules, save_schedules
from je_file_tree.gui.window_fit import fit_window


_PRESETS = {
    "general": (24, "normal", "full"),
    "gaming": (168, "low", "cleanup"),
    "developer": (8, "normal", "growth"),
    "media": (48, "low", "growth"),
    "advanced": (2, "high", "full"),
}


class BackgroundDialog(QDialog):
    """Review monitoring and a separate native login choice; cancel has no native effects."""

    def __init__(self, config: MonitorConfig, parent: QWidget, *, startup: Registration | None = None,
                 startup_error: str = "", named: bool = False) -> None:
        super().__init__(parent)
        self.named = named
        self.setWindowTitle(tr("auto_plan_title" if named else "action_background_monitor"))
        self._basic(config, startup, startup_error)
        self._layout(config)
        fit_window(self, 690, 690)

    def _basic(self, config: MonitorConfig, startup: Registration | None, startup_error: str) -> None:
        self.enabled = DialogCheckBox(tr("auto_plan_enable" if self.named else "background_enable"))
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
        self.mount_alerts = DialogCheckBox(tr("background_mount_alerts"))
        self.growth = QSpinBox()
        self.growth.setRange(0, 2_000_000_000)

        self.roots = QListWidget()
        self.roots.addItems(config.roots)
        self.name = QLineEdit(config.name)
        self.name.setMaxLength(MAX_NAME)
        self.policy = config.policy
        self.schedules = list(config.schedules)
        self.remember = DialogCheckBox(tr("auto_remember"))
        self.remember.setChecked(config.remember_notices)

    def _layout(self, config: MonitorConfig) -> None:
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
        if self.named:
            layout.addRow(tr("auto_name"), self.name)
            layout.addRow(self.enabled)
        else:
            layout.addRow(hint)
            layout.addRow(self.enabled)
            layout.addRow(self.startup)
            layout.addRow(self.startup_detail)
            layout.addRow(tr("background_threshold"), self.threshold)
            layout.addRow(self.remember)
            layout.addRow(self.mount_alerts)
            self._plans(layout)
        self._presets(layout)
        self.priority = QComboBox()
        for priority in PRIORITIES:
            self.priority.addItem(tr("plans_priority_" + priority), priority)
        self.priority.setCurrentIndex(self.priority.findData(config.priority))
        self._line(layout, "plans_priority", self.priority)
        self._automation(layout, config.automation)
        self._conditions(layout, config)
        if not self.named:
            self._line(layout, "activity_limit", self.growth)
        layout.addRow(tr("background_roots"), self.roots)
        layout.addRow(controls)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _presets(self, form: QFormLayout) -> None:
        self.preset = QComboBox()
        self.preset.addItem(tr("plans_choose"))
        for key, (hours, priority, template) in _PRESETS.items():
            self.preset.addItem(" · ".join((tr("plans_preset_" + key), tr("plans_hours", hours=str(hours)),
                                           tr("plans_priority_" + priority), tr("plans_template_" + template))), key)
        self.apply_preset = QPushButton(tr("plans_apply"))
        self.apply_preset.setAutoDefault(False)
        self.apply_preset.setEnabled(False)
        self.preset.currentIndexChanged.connect(lambda index: self.apply_preset.setEnabled(index > 0))
        self.apply_preset.clicked.connect(self._apply_preset)
        form.addRow(DialogRow(self.preset, self.apply_preset, stretch=0))

    def _apply_preset(self) -> None:
        """Change only the visible draft. Keep all constraints and opt-ins intact."""
        hours, priority, template = _PRESETS[self.preset.currentData()]
        self.cadence.setCurrentIndex(self.cadence.findData("interval"))
        self.interval.setValue(hours)
        self.priority.setCurrentIndex(self.priority.findData(priority))
        self.report_template.setCurrentIndex(self.report_template.findData(template))
        self.preset.setCurrentIndex(0)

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
            self._line(layout, key, control)
        for check in (self.battery, self.budgets, self.reports):
            layout.addRow(check)
        self.cadence.currentIndexChanged.connect(self._schedule_changed)
        self._schedule_changed()

    @staticmethod
    def _line(layout, key, control):
        label = QLabel(tr(key))
        label.setWordWrap(True)
        # QFormLayout can allocate a narrower label than the width used to estimate its height.
        label.setFixedWidth(16 * label.fontMetrics().height())
        label.setMinimumHeight(label.heightForWidth(label.width()))
        label.setBuddy(control)
        layout.addRow(label, control)

    def _conditions(self, form: QFormLayout, config: MonitorConfig) -> None:
        options = config.automation
        self.begin = QTimeEdit(QTime(*divmod(options.window_start, 60)))
        self.end = QTimeEdit(QTime(*divmod(options.window_end, 60)))
        for field in (self.begin, self.end):
            field.setDisplayFormat("HH:mm")
        self._line(form, "auto_start", self.begin)
        self._line(form, "auto_end", self.end)
        self.cpu = QSpinBox()
        self.disk = QSpinBox()
        for field, key, value in ((self.cpu, "auto_cpu", options.cpu_limit),
                                  (self.disk, "auto_disk", options.disk_limit)):
            field.setRange(0, 100)
            field.setSuffix(" %")
            field.setValue(value)
            self._line(form, key, field)
        self.fullscreen = DialogCheckBox(tr("auto_fullscreen"))
        self.fullscreen.setChecked(options.defer_fullscreen)
        self.export_reports = DialogCheckBox(tr("auto_files"))
        self.export_reports.setChecked(options.export_reports)
        form.addRow(self.fullscreen)
        explanation = QLabel(tr("auto_conditions"))
        explanation.setWordWrap(True)
        form.addRow(explanation)
        form.addRow(self.export_reports)
        self.report_template = QComboBox()
        for template in REPORT_TEMPLATES:
            self.report_template.addItem(tr("plans_template_" + template), template)
        self.report_template.setCurrentIndex(self.report_template.findData(config.report_template))
        self._line(form, "plans_template", self.report_template)
        self.restore = QPushButton(tr("auto_shared"))
        self.restore.setEnabled(self.policy is not None)
        self.restore.clicked.connect(self._shared_policy)
        load = QPushButton(tr("auto_policy"))
        load.clicked.connect(self._load_policy)
        form.addRow(DialogRow(load, self.restore))
        self.policy_status = QLabel()
        self.policy_status.setWordWrap(True)
        form.addRow(self.policy_status)
        self._policy_status()

    def _policy_status(self) -> None:
        self.restore.setEnabled(self.policy is not None)
        self.policy_status.setText(tr("auto_policy_saved" if self.policy is not None else "auto_policy_shared"))

    def _shared_policy(self) -> None:
        self.policy = None
        self._policy_status()

    def _load_policy(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("auto_policy"), "", "JSON (*.json)")
        if not path:
            return
        try:
            with Path(path).open("rb") as stream:
                data = stream.read(MAX_CONFIG_BYTES + 1)
            if len(data) > MAX_CONFIG_BYTES:
                raise ValueError(tr("auto_policy_invalid"))
            value = load_policy(data.decode("utf-8-sig"))
            if value.custom:
                raise ValueError(tr("auto_policy_invalid"))
            self.policy = value
            self._policy_status()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, self.windowTitle(), tr("background_error", detail=str(error)))

    def _plans(self, form: QFormLayout) -> None:
        self.import_plans = QPushButton(tr("plans_import"))
        self.export_plans = QPushButton(tr("plans_export"))
        self.import_plans.setAutoDefault(False)
        self.export_plans.setAutoDefault(False)
        self.export_plans.setToolTip(tr("plans_privacy"))
        self.import_plans.clicked.connect(self._import_plans)
        self.export_plans.clicked.connect(self._export_plans)
        form.addRow(DialogRow(self.import_plans, self.export_plans))
        self.plans = QComboBox()
        self.plans.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.plans.setMinimumContentsLength(12)
        self.plans.currentTextChanged.connect(self.plans.setToolTip)
        self._line(form, "auto_additional", self.plans)
        self.add_plan = QPushButton(tr("auto_add"))
        self.edit_plan = QPushButton(tr("auto_edit"))
        self.remove_plan = QPushButton(tr("auto_remove"))
        self.add_plan.clicked.connect(lambda: self._edit(None))
        self.edit_plan.clicked.connect(lambda: self._edit(self.plans.currentIndex()))
        self.remove_plan.clicked.connect(self._remove_plan)
        form.addRow(DialogRow(self.add_plan, self.edit_plan, self.remove_plan))
        self._reload_plans(0)
        label = QLabel(tr("auto_primary"))
        label.setWordWrap(True)
        form.addRow(label)

    def _import_plans(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("plans_import"), "", tr("json_filter"))
        if not path:
            return
        try:
            config = read_schedules(path)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, self.windowTitle(), tr("background_error", detail=str(error)))
            return
        preview = SchedulePreview(config, self)
        try:
            if preview.exec() == QDialog.DialogCode.Accepted:
                self._load_draft(config)
        finally:
            preview.deleteLater()

    def _load_draft(self, config: MonitorConfig) -> None:
        """Keep local monitoring, startup, notification history and growth alerts unchanged."""
        options = config.automation
        self.preset.setCurrentIndex(0)
        self.name.setText(config.name)
        self.report_template.setCurrentIndex(self.report_template.findData(config.report_template))
        self.priority.setCurrentIndex(self.priority.findData(config.priority))
        self.threshold.setValue(config.threshold)
        self.interval.setValue(config.interval_hours)
        self.roots.clear()
        self.roots.addItems(config.roots)
        self.cadence.setCurrentIndex(self.cadence.findData(options.cadence))
        self.monthday.setValue(options.day)
        self.weekday.setCurrentIndex(min(7, options.day) - 1)
        for control, value in ((self.time, options.minute), (self.begin, options.window_start),
                               (self.end, options.window_end)):
            control.setTime(QTime(*divmod(value, 60)))
        for control, value in ((self.idle, options.idle_minutes), (self.cleanup, options.cleanup_mib),
                               (self.cpu, options.cpu_limit), (self.disk, options.disk_limit)):
            control.setValue(value)
        for control, checked in ((self.battery, options.defer_battery), (self.budgets, options.budget_alerts),
                                 (self.reports, options.reports), (self.fullscreen, options.defer_fullscreen),
                                 (self.export_reports, options.export_reports)):
            control.setChecked(checked)
        self.policy = config.policy
        self._policy_status()
        self.schedules = list(config.schedules)
        self._reload_plans(0)

    def _export_plans(self) -> None:
        try:
            config = self.configuration()
            path, _ = QFileDialog.getSaveFileName(self, tr("plans_export"), "FileTree-schedules.json",
                                                  tr("json_filter"))
            if path:
                save_schedules(path, config)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, self.windowTitle(), tr("background_error", detail=str(error)))

    def _reload_plans(self, selected: int) -> None:
        self.plans.clear()
        for plan in self.schedules:
            mode = tr("automation_" + plan.automation.cadence) if plan.enabled else tr("background_off")
            priority = tr("plans_priority_" + plan.priority)
            self.plans.addItem(f"{plan.name} · {mode} · {priority} · {len(plan.roots)}")
        self.plans.setCurrentIndex(min(selected, len(self.schedules) - 1))
        self.add_plan.setEnabled(len(self.schedules) < MAX_ADDITIONAL)
        self.edit_plan.setEnabled(bool(self.schedules))
        self.remove_plan.setEnabled(bool(self.schedules))

    def _edit(self, row: int | None) -> None:
        config = MonitorConfig(True) if row is None else self.schedules[row]
        dialog = BackgroundDialog(config, self, named=True)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                selected = dialog.configuration()
                if row is None:
                    row = len(self.schedules)
                    self.schedules.append(selected)
                else:
                    self.schedules[row] = selected
                self._reload_plans(row)
        finally:
            dialog.deleteLater()

    def _remove_plan(self) -> None:
        row = self.plans.currentIndex()
        if row >= 0:
            self.schedules.pop(row)
            self._reload_plans(row)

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
        if self.named and not self.name.text().strip():
            raise ValueError(tr("auto_name_required"))
        moment = self.time.time()
        begin, end = self.begin.time(), self.end.time()
        options = Automation(mode, moment.hour() * 60 + moment.minute(), day, self.idle.value(),
                             self.battery.isChecked(), self.cleanup.value(), self.budgets.isChecked(),
                             self.reports.isChecked(), window_start=begin.hour() * 60 + begin.minute(),
                             window_end=end.hour() * 60 + end.minute(), cpu_limit=self.cpu.value(),
                             disk_limit=self.disk.value(), defer_fullscreen=self.fullscreen.isChecked(),
                             export_reports=self.export_reports.isChecked())
        return MonitorConfig(self.enabled.isChecked(), self.threshold.value(), self.interval.value(),
                             tuple(self.roots.item(index).text() for index in range(self.roots.count())), options,
                             self.name.text().strip(), self.policy, tuple(self.schedules), self.remember.isChecked(),
                             priority=self.priority.currentData(), report_template=self.report_template.currentData())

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
