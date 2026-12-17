"""Review a bounded schedule document without opening any of its listed roots."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QIODevice, QLocale, QSaveFile, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from je_file_tree.core.background import MAX_CONFIG_BYTES, MonitorConfig, load_config
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.window_fit import fit_window


def read_schedules(path: str) -> MonitorConfig:
    """Read one bounded document. A file cannot opt this machine into monitoring or notice storage."""
    source = Path(path)
    if not source.is_file():
        raise ValueError(tr("plans_invalid"))
    with source.open("rb") as stream:
        data = stream.read(MAX_CONFIG_BYTES + 1)
    if len(data) > MAX_CONFIG_BYTES:
        raise ValueError(tr("plans_invalid"))
    return _portable(load_config(data.decode("utf-8-sig")))


def _portable(config: MonitorConfig) -> MonitorConfig:
    """Only transfer paths that can be shown literally in the preview."""
    if any(not root.isprintable() for plan in config.plans for root in plan.roots):
        raise ValueError(tr("plans_invalid"))
    return replace(config, enabled=False, remember_notices=False)


def save_schedules(path: str, config: MonitorConfig) -> None:
    """Write the current schedules atomically without transferring local opt-ins."""
    data = _portable(config).dumps().encode("utf-8")
    target = QSaveFile(path)
    target.setDirectWriteFallback(False)
    if not target.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(target.errorString())
    if target.write(data) != len(data) or not target.commit():
        target.cancelWriting()
        raise OSError(target.errorString())


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02}:{minutes % 60:02}"


def _summary(plan: MonitorConfig, number: int) -> str:
    options = plan.automation
    title = plan.name or tr("plans_main")
    state = tr("plans_active" if plan.enabled else "plans_inactive") if number else tr("plans_main")
    lines = [f"{number + 1}. {title} · {state}" if number or plan.name else f"1. {title}",
             tr("plans_priority") + " · " + tr("plans_priority_" + plan.priority),
             tr("plans_template") + " · " + tr("plans_template_" + plan.report_template),
             tr("background_roots"), *(f"    {root}" for root in plan.roots)]
    cadence = tr("automation_" + options.cadence)
    if options.cadence == "interval":
        cadence = f"{tr('background_interval')} · {plan.interval_hours}"
    else:
        if options.cadence == "weekly":
            cadence += " · " + QLocale(current_language()).dayName(options.day)
        elif options.cadence == "monthly":
            cadence += f" · {options.day}"
        cadence += " · " + _clock(options.minute)
    lines.extend((cadence, f"{tr('auto_start')} · {_clock(options.window_start)}",
                  f"{tr('auto_end')} · {_clock(options.window_end)}",
                  f"{tr('automation_idle')} · {options.idle_minutes}",
                  f"{tr('auto_cpu')} · {options.cpu_limit}%", f"{tr('auto_disk')} · {options.disk_limit}%",
                  f"{tr('automation_cleanup')} · {options.cleanup_mib}"))
    for key, enabled in (("automation_battery", options.defer_battery), ("auto_fullscreen", options.defer_fullscreen),
                         ("automation_budgets", options.budget_alerts), ("automation_save", options.reports),
                         ("auto_files", options.export_reports)):
        lines.append(tr("plans_active" if enabled else "plans_inactive") + " · " + tr(key))
    lines.append(tr("auto_policy_saved" if plan.policy is not None else "auto_policy_shared"))
    if plan.policy is not None:
        lines.append(plan.policy.dumps())
    return "\n".join(lines)


class SchedulePreview(QDialog):
    """Show every path and condition before replacing the unsaved schedule fields."""

    def __init__(self, config: MonitorConfig, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle(tr("plans_import"))
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint)
        fit_window(self, 780, 620)
        layout = QVBoxLayout(self)
        hint = QLabel(tr("plans_review"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setTabChangesFocus(True)
        self.text.setAccessibleName(tr("plans_import"))
        sections = [f"{tr('background_threshold')} · {config.threshold}%"]
        sections.extend(_summary(plan, i) for i, plan in enumerate(config.plans))
        self.text.setPlainText("\n\n".join(sections))
        layout.addWidget(self.text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("plans_load"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("logic_cancel"))
        buttons.button(QDialogButtonBox.Cancel).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
