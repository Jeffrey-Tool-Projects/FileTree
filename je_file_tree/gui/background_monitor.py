"""Opt-in tray lifetime, bounded capacity notifications and serialized gentle history scans."""

from __future__ import annotations

from collections import deque
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QLockFile, QObject, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QSystemTrayIcon

from je_file_tree.core.background import (
    PRIORITIES, MonitorConfig, ScanAttempt, SpaceWarnings, claim_scan, due_roots, dump_attempts, mount_changes,
)
from je_file_tree.core.forecast import Forecast, ForecastStore
from je_file_tree.core.formatting import format_size
from je_file_tree.core.recurring import RecurringProposal, binding_status
from je_file_tree.gui import autostart, automation_reports
from je_file_tree.gui.activity import ActivityDialog, MAX_NOTICES, Notice, read_notices, save_notices
from je_file_tree.gui.home_dashboard import growth_rows
from je_file_tree.gui.background_settings import (
    ATTEMPTS_KEY as RECEIPT_KEY, CONFIG_KEY, attempt_slot, configuration,
    read_attempts, retain_attempts, schedule_policy, volume_reserve,
)
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui.background_worker import CapacityWorker, ConditionsWorker, HealthWorker, ScheduledWorker
from je_file_tree.gui.forecast import forecast_file, full_soon_days, recording_enabled
from je_file_tree.gui.history import configured_history
from je_file_tree.gui.icon import app_icon
from je_file_tree.gui.elided_label import StatusLabel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.recurring_dialog import RecurringDialog
from je_file_tree.gui.recurring_review import RecurringFlow, ReviewBinding
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.task_sources import track_for
from je_file_tree.gui.worker_lifecycle import after_threads

if TYPE_CHECKING:
    from je_file_tree.gui.workspace import ScanWorkspace

ATTEMPTS_KEY = RECEIPT_KEY
_TICK_MS = 60000
FULL_SOON_DAYS = 7  # a forecast this close is worth a notification; the overview shows any horizon
HEALTH_EVERY = 6 * 3600  # seconds between disk health surveys: each one starts PowerShell on Windows
_MOUNT_KEY = "background_mount_alerts"
_GROWTH_KEY = "background_growth_mib"


def _slot(plan: MonitorConfig, attempt: ScanAttempt) -> str:
    return f"{plan.schedule_id}\0{attempt.key}" if plan.name else attempt.key


def _lock(settings: QSettings) -> QLockFile:
    if settings.format() == QSettings.Format.IniFormat:
        target = Path(settings.fileName()).with_suffix(".background.lock")
    else:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if not folder:
            raise OSError("Background scheduling data location is unavailable")
        target = Path(folder) / "background-schedule.lock"
    target.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(target))
    lock.setStaleLockTime(5 * 60 * 1000)
    return lock


_ANNOUNCED_KEY = "background_announced_findings"
_MAX_ANNOUNCED = 500


def _read_announced(settings: QSettings) -> dict[str, str]:
    """Finding keys already announced and their paths; damaged settings count as none announced."""
    try:
        raw = json.loads(str(settings.value(_ANNOUNCED_KEY, "{}") or "{}"))
    except ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(path) for key, path in list(raw.items())[-_MAX_ANNOUNCED:] if isinstance(path, str)}


def _save_announced(settings: QSettings, announced: dict[str, str]) -> None:
    settings.setValue(_ANNOUNCED_KEY, json.dumps(dict(list(announced.items())[-_MAX_ANNOUNCED:])))


def _within(path: str, root: str) -> bool:
    try:
        return Path(path).is_relative_to(root)
    except (TypeError, ValueError):
        return False


class BackgroundMonitor(QObject):
    """One passive workspace service; constructing integrations never starts scans or shows a tray."""

    def __init__(self, workspace: ScanWorkspace) -> None:
        super().__init__(workspace)
        self.workspace, self.settings = workspace, workspace.settings
        self.config = MonitorConfig()
        self._monitoring_since: dict[str, float] = {}
        self._last_by_priority: dict[str, str] = {}
        self._invalid_slots = set()
        self.capacity: CapacityWorker | None = None
        self.health: HealthWorker | None = None
        self._health_at: float | None = None  # monotonic time of the last disk health survey
        self._warned_health: set[str] = set()  # disks already reported as not healthy
        self.conditions: ConditionsWorker | None = None
        self._cleanup_over: set[str] = set()
        workspace.budgets.crossed.connect(self._budget_crossed)
        self.scan: ScheduledWorker | None = None
        self.attempt: ScanAttempt | None = None
        self._retiring: dict[ScheduledWorker, ScanAttempt | None] = {}
        self.reports: dict[str, RecurringProposal] = {}
        self.notices: deque[Notice] = deque(maxlen=MAX_NOTICES)
        self._writers: set[automation_reports.ReportWriter] = set()
        self.activity_action = QAction(self)
        self.activity_action.triggered.connect(self.show_activity)
        self._mounts: dict[str, str] | None = None
        self.warnings = SpaceWarnings()
        self._warned_full: set[str] = set()  # volumes already told they are filling up
        self.announced = _read_announced(self.settings)  # capacity findings already notified, across restarts
        self.active, self.closing = False, False
        self.error, self._status, self._detail = "", "background_off", ""
        self.tray = QSystemTrayIcon(app_icon(), workspace)
        self.menu = QMenu(workspace)
        self.show_action, self.settings_action, self.quit_action = (QAction(self) for _ in range(3))
        self.show_action.triggered.connect(self.show_window)
        self.settings_action.triggered.connect(self.configure_dialog)
        self.quit_action.triggered.connect(workspace.quit_application)
        for action in (self.show_action, self.activity_action, self.settings_action, self.quit_action):
            self.menu.addAction(action)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activated)
        self.tray.messageClicked.connect(self.show_window)
        self.label = StatusLabel(workspace)
        self.label.setMaximumWidth(350)
        self.label.hide()
        workspace.statusBar().addPermanentWidget(self.label)
        self.timer = QTimer(self)
        self.timer.setInterval(_TICK_MS)
        self.timer.timeout.connect(self.tick)
        self.retranslate()

    @property
    def can_hide(self) -> bool:
        """Never hide an application without an available visible tray and explicit monitor opt-in."""
        return (self.active and not self.closing and self.config.enabled
                and self.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable())

    def start(self) -> None:
        """Schedule only after the actual application starts its services."""
        self.active = True
        try:
            self.configure(configuration(self.settings))
        except (OSError, ValueError) as error:
            self._failed(str(error))

    def show_activity(self) -> None:
        """Show a bounded session log and compare saved totals without starting a scan."""
        if self.closing or self.workspace._replacement is not None:
            return
        current = self.workspace.current
        selected = [root for plan in self.config.plans for root in plan.roots]
        roots = tuple(dict.fromkeys((*selected, *current._recent()[:10])))
        reports = (automation_reports.read_reports(self.settings, self.config, current.size_unit)
                   if any(plan.automation.reports for plan in self.config.plans) else None)
        dialog = ActivityDialog(tuple(self.notices), roots, configured_history(self.settings),
                                current.size_unit, self.workspace, reports=reports)
        dialog.cleared.connect(self._clear_notices)
        if any(plan.automation.export_reports for plan in self.config.plans):
            folder = automation_reports.export_folder(self.settings)
            if folder:
                dialog.output.setText(tr("auto_report_path", path=str(folder)))
                dialog.output.show()
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _growth_limit(self) -> int:
        try:
            return max(0, min(int(self.settings.value(_GROWTH_KEY, 0)), 2_000_000_000))
        except (TypeError, ValueError, OverflowError):
            return 0

    def configure_dialog(self) -> None:
        """Review explicit preferences; cancel leaves both saved options and native state unchanged."""
        try:
            config = configuration(self.settings)
        except (ValueError, OSError) as error:
            self._failed(str(error))
            config = MonitorConfig()
        startup, startup_error = None, ""
        try:
            startup = autostart.registration()
        except (OSError, ValueError) as error:
            startup_error = tr("background_startup_error", detail=str(error))
        dialog = BackgroundDialog(config, self.workspace, startup=startup, startup_error=startup_error)
        dialog.mount_alerts.setChecked(self.settings.value(_MOUNT_KEY) == "yes")
        dialog.growth.setValue(self._growth_limit())
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.settings.setValue(_MOUNT_KEY, "yes" if dialog.mount_alerts.isChecked() else "no")
                self.settings.setValue(_GROWTH_KEY, dialog.growth.value())
                self.configure(dialog.configuration())
                if (startup is not None and dialog.startup.isChecked() != startup.installed
                        and self.settings.status() == QSettings.Status.NoError):
                    try:
                        autostart.set_enabled(dialog.startup.isChecked())
                    except (OSError, ValueError) as error:
                        self.show_window()
                        self._failed(tr("background_startup_error", detail=str(error)))
        finally:
            dialog.deleteLater()

    def configure(self, config: MonitorConfig) -> None:
        """Persist opt-in and join previous work; changing settings never installs automatic startup."""
        self._stop_workers()
        self._mounts = None
        self.timer.stop()
        self.tray.hide()
        self.settings.setValue(CONFIG_KEY, config.dumps())
        automation_reports.retain(self.settings, config)
        retain_attempts(self.settings, config)
        if config.remember_notices and not self.config.remember_notices:
            archive = read_notices(self.settings)
            if archive:
                self.notices = deque((*archive, *self.notices), maxlen=MAX_NOTICES)
        if not config.remember_notices:
            save_notices(self.settings, ())
        self._cleanup_over.clear()
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            self.config = replace(self.config, enabled=False)
            self.show_window()
            self._failed("Could not save background monitoring preferences")
            return
        now = time.time()
        self._monitoring_since = {plan.schedule_id: self._monitoring_since.get(plan.schedule_id, now)
                                  for plan in config.plans if config.enabled and plan.enabled}
        self.config = config
        self._retain_reports(config)
        self.error = ""
        if not config.enabled or not self.active or self.closing:
            self._set_status("background_off")
            if self.workspace.isHidden() and not self.closing:
                self.show_window()
            self.label.hide()
            return
        self.label.show()
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._failed(tr("background_no_tray"))
            return
        self.tray.show()
        self.timer.start()
        self._set_status("background_ready")
        QTimer.singleShot(0, self.tick)

    def show_window(self) -> None:
        """Restore the owning workspace; a tray message never approves or performs clean-up."""
        if not self.closing:
            self.workspace.showNormal()
            self.workspace.raise_()
            self.workspace.activateWindow()

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def tick(self) -> None:
        """Capacity reads stay off the GUI thread; scheduled source scans wait for every tab to be idle."""
        if self.workspace._replacement is not None or not self.workspace.tabs.count():
            return
        if not self.can_hide:
            if (not self.closing and self.active and self.config.enabled and self.tray.isVisible()
                    and not QSystemTrayIcon.isSystemTrayAvailable()):
                self.show_window()
                self._failed(tr("background_no_tray"))
            return
        try:
            self.settings.sync()
            current = configuration(self.settings)
        except (OSError, ValueError) as error:
            self._failed(str(error))
            return
        if current != self.config:
            self.configure(current)
            return
        if self.capacity is None:
            worker = CapacityWorker(self)
            if recording_enabled(self.settings) and (path := forecast_file()) is not None:
                worker.store = ForecastStore(path)  # the same history Drive overview reads
            worker.finished.connect(lambda: after_threads((worker,), lambda: self._capacity_finished(worker), self))
            self.capacity = worker
            worker.start()
        if self.health is None and (self._health_at is None or time.monotonic() - self._health_at >= HEALTH_EVERY):
            self._health_at = time.monotonic()
            survey = HealthWorker(self)
            survey.finished.connect(lambda: after_threads((survey,), lambda: self._health_finished(survey), self))
            self.health = survey
            survey.start()
        if self.conditions is None:
            self._check_plans()

    def _health_finished(self, worker: HealthWorker) -> None:
        """Say once per disk when the system reports it unhealthy or degraded; re-arm once it is healthy (#313).

        Only the OS health verdict counts: temperature limits differ by model, so a fixed limit would mislead.
        """
        if worker is not self.health:
            return
        self.health = None
        if not self.closing and not worker.cancel.is_set():
            for disk in worker.disks:
                key = f"{disk.identifier}\x1f{disk.model}"
                if disk.health not in ("warning", "unhealthy"):
                    if disk.health == "healthy":
                        self._warned_health.discard(key)
                    continue
                if key in self._warned_health:
                    continue
                self._warned_health.add(key)
                self._notify("background_disk_health", f"{disk.model or disk.identifier} ({disk.identifier})")
        worker.deleteLater()

    def _check_plans(self) -> None:
        if self.scan is not None:
            if self.attempt is None:
                return
            plan = self.config.selected(self.attempt.schedule_id)
            if plan is None or not plan.automation.conditional:
                return
            plans = (plan,)
        else:
            plans = self._due_plans()
            if not plans:
                return
            if not plans[0].automation.conditional:
                self._dispatch(plans[0])
                return
        probe = ConditionsWorker(plans, self)
        self.conditions = probe
        active_scan = self.scan
        probe.finished.connect(lambda: after_threads((probe,), lambda: self._checked(probe, active_scan), self))
        probe.start()

    def _ordered_plans(self):
        """Rotate within each priority independently, even when another class runs between peers."""
        for priority in PRIORITIES:
            group = [p for p in self.config.plans if p.priority == priority]
            last = self._last_by_priority.get(priority)
            start = next((i + 1 for i, plan in enumerate(group) if plan.schedule_id == last), 0)
            yield from group[start:] + group[:start]

    def _due_plans(self) -> tuple[MonitorConfig, ...]:
        """Round-robin eligible plans. A delayed plan never consumes another plan's claim."""
        try:
            if not self.config.enabled:
                return ()
            now = time.time()
            ready = []
            invalid = set()
            for plan in self._ordered_plans():
                if not plan.enabled or not plan.roots:
                    continue
                try:
                    attempts = read_attempts(self.settings, plan)
                    if due_roots(plan, attempts, now, monitoring_since=self._monitoring_since.get(plan.schedule_id)):
                        ready.append(plan)
                except (ValueError, OSError, OverflowError) as error:
                    invalid.add(plan.schedule_id)
                    if plan.schedule_id not in self._invalid_slots:
                        self._failed(str(error))
            self._invalid_slots = invalid
            return tuple(ready)
        except (ValueError, OSError, OverflowError) as error:
            self._failed(str(error))
            return ()

    def _peer_waiting(self) -> bool:
        return self.attempt is not None and any(
            plan.schedule_id != self.attempt.schedule_id and plan.automation.in_window(time.time())
            for plan in self._due_plans())

    def _has_due_scan(self) -> bool:
        return bool(self._due_plans())

    def _checked(self, probe: ConditionsWorker, active_scan: ScheduledWorker | None) -> None:
        if probe is not self.conditions:
            return
        self.conditions = None
        probe.deleteLater()
        if not self.can_hide or self.scan is not active_scan:
            return
        if self.scan is not None:
            if probe.reason == "automation_window_wait" or (probe.reason and self._peer_waiting()):
                self.scan.cancel.set()
                self.scan.pause.clear()
            elif probe.reason:
                self.scan.pause.set()
            elif self.scan.pause.is_set():
                self.scan.pause.clear()
                self._set_status("background_scanning", self.scan.root)
        if probe.reason:
            self._set_status(probe.reason)
        elif self.scan is None:
            if self._status.startswith("automation_"):
                self._set_status("background_ready")
            if probe.ready is not None:
                self._dispatch(probe.ready)

    def _dispatch(self, plan: MonitorConfig) -> None:
        if (self.scan is not None or self._retiring or self._writers or self.workspace.operations.busy
                or self.workspace._replacement is not None or not self.workspace.tabs.count()
                or QApplication.activeModalWidget() is not None
                or any(window._worker is not None or window._analysers or window._undo.available
                       for window in self.workspace.operations.windows)):
            return
        self._start_scan(plan)

    def _start_scan(self, plan: MonitorConfig) -> None:
        try:
            policy = schedule_policy(self.settings, plan)
            attempt = self._claim(expected=self.config, selected=plan)
            if attempt is None:
                return
            self._last_by_priority[plan.priority] = plan.schedule_id
            self.reports.pop(_slot(plan, attempt), None)
            self._retain_reports(self.config)
            history = configured_history(self.settings)
            if history is None:
                self._finish_attempt(replace(attempt, state="failed"))
                self._failed(tr("background_history_disabled"))
                return
        except (OSError, ValueError) as error:
            self._failed(str(error))
            return
        ticket = None
        try:
            ticket = self.workspace.budgets.ticket()
        except (OSError, ValueError):
            self.workspace._budget_status()
        worker = ScheduledWorker(attempt.root, self.workspace.current._scan_options(), history, self,
                                 proposal_context=(attempt, plan.interval_hours), policy=policy,
                                 budget_ticket=ticket)
        worker.schedule = plan.automation
        worker.finished.connect(lambda: after_threads((worker,), lambda: self._scan_finished(worker, attempt), self))
        self.attempt, self.scan = attempt, worker
        self._set_status("background_scanning", attempt.root)
        track_for(self.workspace.current, worker, tr("task_scheduled_scan"), target=attempt.root,
                  cancel=lambda: self.scan is worker and worker.cancel.set())
        worker.start()

    def _retain_reports(self, config: MonitorConfig) -> None:
        selected = {_slot(plan, claim_scan(plan, root, time.time()))
                    for plan in config.plans if config.enabled and plan.enabled for root in plan.roots}
        self.reports = {key: report for key, report in self.reports.items() if key in selected}

    def report_status(self, report: RecurringProposal) -> str | None:
        """Recheck only bounded settings/receipt metadata. No filesystem traversal on the GUI thread."""
        try:
            self.settings.sync()
            plan = configuration(self.settings).selected(report.context.attempt.schedule_id)
            if plan is None:
                return "schedule_changed"
            attempts = read_attempts(self.settings, plan)
            return binding_status(report, schedule_policy(self.settings, plan), plan,
                                  attempts.get(report.context.attempt.key), time.time())
        except (OSError, ValueError) as error:
            self._failed(str(error))
            return "unavailable"

    def review_binding(self, report: RecurringProposal) -> ReviewBinding | None:
        """Capture strict current review metadata before worker-side source validation."""
        try:
            self.settings.sync()
            plan = configuration(self.settings).selected(report.context.attempt.schedule_id)
            if plan is None:
                return None
            attempts = read_attempts(self.settings, plan)
            return ReviewBinding(schedule_policy(self.settings, plan), plan, attempts.get(report.context.attempt.key))
        except (OSError, ValueError) as error:
            self._failed(str(error))
            return None

    def show_proposals(self) -> None:
        """Show current-session bounded observations while serializing all source-operation owners."""
        if (self.closing or self.workspace._replacement is not None or self.workspace.operations.busy
                or any(window._worker is not None or window._analysers
                       for window in self.workspace.operations.windows)):
            return
        self.quiesce()
        owner = self.workspace.current
        dialog = RecurringDialog(tuple(self.reports.values()), self.report_status, owner)
        for i, report in enumerate(dialog.reports):
            plan = self.config.selected(report.context.attempt.schedule_id)
            if plan is not None and plan.name:
                dialog.roots.setItemText(i, f"{plan.name} · {report.baseline.root}")
        owner._path_dialogs.add(dialog)
        owner._update_actions()
        requested = None
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                requested = dialog.requested
        finally:
            dialog.shutdown()
            owner._path_dialogs.discard(dialog)
            owner._update_actions()
            dialog.deleteLater()
        if requested is not None and not self.closing and self.report_status(requested) is None:
            owner = self.workspace.add_tab()
            if owner is None:
                self._failed(tr("recurring_tabs_full"))
            else:
                RecurringFlow(self, owner, requested).start()

    def _claim(self, *, expected: MonitorConfig | None = None,
               selected: MonitorConfig | None = None) -> ScanAttempt | None:
        lock = _lock(self.settings)
        if not lock.tryLock(0):
            return None
        try:
            self.settings.sync()
            config = configuration(self.settings)
            if expected is not None and config != expected:
                return None
            plan = config if selected is None else config.selected(selected.schedule_id)
            if plan is None or (selected is not None and plan != selected):
                return None
            attempts = read_attempts(self.settings, plan)
            now = time.time()
            due = due_roots(plan, attempts, now, monitoring_since=self._monitoring_since.get(plan.schedule_id))
            if not due:
                return None
            attempt = claim_scan(plan, due[0], now)
            roots = {claim_scan(plan, root, now).key for root in plan.roots}
            attempts = {key: value for key, value in attempts.items() if key in roots}
            attempts[attempt.key] = attempt
            self._save_attempts(plan, attempts)
            return attempt
        finally:
            lock.unlock()

    def _save_attempts(self, plan: MonitorConfig, attempts: dict[str, ScanAttempt]) -> None:
        self.settings.setValue(attempt_slot(plan), dump_attempts(attempts))
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Could not persist the background scan claim")

    def _finish_attempt(self, attempt: ScanAttempt) -> bool:
        lock = _lock(self.settings)
        if not lock.tryLock(0):
            raise OSError("Background scan receipt is locked by another process")
        try:
            self.settings.sync()
            plan = (self.config.selected(attempt.schedule_id)
                    or configuration(self.settings).selected(attempt.schedule_id))
            if plan is None:
                return False
            attempts = read_attempts(self.settings, plan)
            current = attempts.get(attempt.key)
            if current is not None and (current.claimed_at, current.schedule_id) == (
                    attempt.claimed_at, attempt.schedule_id):
                attempts[attempt.key] = attempt
                self._save_attempts(plan, attempts)
                return configuration(self.settings) == self.config
            return False
        finally:
            lock.unlock()

    def _capacity_finished(self, worker: CapacityWorker) -> None:
        if worker is not self.capacity:
            return
        self.capacity = None
        if not self.closing and not worker.cancel.is_set():
            if worker.error:
                self._failed(worker.error)
            else:
                try:
                    reserves = {r.volume_id: value for r in worker.rows
                                if (value := volume_reserve(self.settings, r.volume_id)) is not None}
                    mounts, arrivals = None, []
                    if self.settings.value(_MOUNT_KEY) == "yes":
                        mounts, arrivals = mount_changes(self._mounts, worker.mounted)
                    warnings = self.warnings.observe(worker.rows, self.config.threshold, reserves)
                    self._mounts = mounts
                    low = {row.root for row in warnings}
                    for root in arrivals:
                        self._notice(Notice(datetime.now(), "background_mounted", root))
                        if root not in low and QSystemTrayIcon.supportsMessages():
                            self.tray.showMessage(tr("app_title"), tr("background_mounted", detail=root),
                                                  QSystemTrayIcon.MessageIcon.Information)
                    self._full_soon(worker.forecasts, worker.clock())
                    for row in warnings:
                        text = tr("background_low_space", root=row.root,
                                  free=format_size(row.available), percent=str(round(100 * row.available / row.total)))
                        self._set_status("background_warning", text)
                        if QSystemTrayIcon.supportsMessages():
                            self.tray.showMessage(tr("app_title"), text, QSystemTrayIcon.MessageIcon.Warning)
                except ValueError as error:
                    self._failed(str(error))
        worker.deleteLater()

    def _full_soon(self, forecasts: dict[str, Forecast], now: float) -> None:
        """Say once per volume when it is forecast full within ``FULL_SOON_DAYS``; re-arm once it is not (#177)."""
        for root, result in forecasts.items():
            days = full_soon_days(result, now)
            if days is None or days > FULL_SOON_DAYS:
                self._warned_full.discard(root)
                continue
            if root in self._warned_full:
                continue
            self._warned_full.add(root)
            text = tr("background_full_soon", detail=root)
            self._notice(Notice(datetime.now(), "background_full_soon", root))
            if QSystemTrayIcon.supportsMessages():
                self.tray.showMessage(tr("app_title"), text, QSystemTrayIcon.MessageIcon.Warning)

    def _scan_finished(self, worker: ScheduledWorker, attempt: ScanAttempt) -> None:
        if worker is not self.scan:
            return
        self.scan, self.attempt = None, None
        try:
            if self._finish_attempt(replace(attempt, state=worker.state)):
                self._publish(worker, attempt)
            else:
                self._set_status("background_ready")
        except (OSError, ValueError) as error:
            self._failed(str(error))
        finally:
            worker.deleteLater()

    def _publish(self, worker: ScheduledWorker, attempt: ScanAttempt) -> None:
        if worker.state == "complete" and worker.budget_batch is not None:
            try:
                self.workspace.budgets.publish(worker.budget_batch)
            except (OSError, ValueError):
                self.workspace._budget_status()
        if not self.closing:
            if worker.state == "complete" and worker.entry is not None:
                change = self._record_capacity(worker, attempt)
                self._report(worker, attempt, change)
                self._announce(worker.findings, worker.root)
            if worker.state == "complete" and worker.proposal is not None:
                plan = self.config.selected(attempt.schedule_id)
                if plan is not None:
                    self.reports[_slot(plan, attempt)] = worker.proposal
            if worker.error:
                self._failed(worker.error)
            elif worker.state == "canceled":
                self._set_status("background_canceled", worker.root)
            elif worker.proposal_error:
                self._failed(tr("recurring_prepare_failed", detail=worker.proposal_error))
            elif worker.entry is None:  # ended without saving and without saying why: never "saved"
                self._failed(tr("background_not_saved", detail=worker.root))
            else:
                self._set_status("background_saved_partial" if worker.entry.incomplete else "background_saved",
                                 worker.root)

    def _record_capacity(self, worker: ScheduledWorker, attempt: ScanAttempt | None = None) -> int | None:
        entry = worker.entry
        rows = growth_rows({worker.root: (worker.previous, entry)}) if worker.previous is not None else ()
        change = rows[0].change if rows else None
        threshold = self._growth_limit()
        key = "background_saved_partial" if entry.incomplete else "background_saved"
        if threshold and change is not None and change >= threshold * (1 << 20):
            key = "activity_growth"
            if QSystemTrayIcon.supportsMessages():
                self.tray.showMessage(tr("app_title"), tr(key, detail=f"{worker.root} (+{format_size(change)})"),
                                      QSystemTrayIcon.MessageIcon.Warning)
        plan = self.config.selected(attempt.schedule_id) if attempt else None
        label = f"[{plan.name}] {worker.root}" if plan and plan.name else worker.root
        self._notice(Notice(datetime.now(), key, label, entry.size, change))
        return change

    def _notice(self, item: Notice) -> None:
        self.notices.append(item)
        if self.config.remember_notices:
            save_notices(self.settings, tuple(self.notices))

    def _clear_notices(self) -> None:
        self.notices.clear()
        save_notices(self.settings, ())

    def _announce(self, found, root: str) -> None:
        """Notify each temp anomaly and post-clean-up regrowth once, also across restarts (#178).

        A finding no longer reported by a complete scan of its root is forgotten, so it is announced again if it
        comes back; findings under other roots are kept.
        """
        current = {finding.key for finding in found}
        stale = {key for key, path in self.announced.items()
                 if key not in current and _within(path, root)}
        for key in stale:
            del self.announced[key]
        for finding in found:
            if finding.key in self.announced:
                continue
            self.announced[finding.key] = finding.path
            key = "capacity_temp_notice" if finding.kind == "temp" else "capacity_surge_notice"
            self._notify(key, f"{finding.path} ({format_size(finding.size)})")
        if stale or any(finding.key in self.announced for finding in found):
            _save_announced(self.settings, self.announced)

    def _notify(self, key: str, detail: str) -> None:
        self._notice(Notice(datetime.now(), key, detail))
        if QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(tr("app_title"), tr(key, detail=detail), QSystemTrayIcon.MessageIcon.Warning)

    def _budget_crossed(self, rows: tuple) -> None:
        if not self.can_hide:
            return
        if not self.config.automation.budget_alerts:
            roots = tuple(Path(root) for plan in self.config.schedules if plan.enabled
                          and plan.automation.budget_alerts for root in plan.roots)
            rows = tuple(row for row in rows if any(Path(row.rule.path).is_relative_to(root) for root in roots))
        if not rows:
            return
        for row in rows:
            detail = f"{row.rule.path} ({format_size(row.observation.bytes)} / {format_size(row.rule.limit)})"
            self._notice(Notice(datetime.now(), "automation_over_budget", detail))
        if QSystemTrayIcon.supportsMessages():
            self.tray.showMessage(tr("app_title"), tr("automation_budget_count", count=len(rows)),
                                  QSystemTrayIcon.MessageIcon.Warning)

    def _report(self, worker: ScheduledWorker, attempt: ScanAttempt, change: int | None) -> None:
        plan = self.config.selected(attempt.schedule_id)
        if plan is None:
            return
        options = plan.automation
        slot = _slot(plan, attempt)
        proposal = worker.proposal
        entry = worker.entry
        if options.reports or options.export_reports:
            report = automation_reports.Summary(
                entry.saved, entry.size, change, entry.incomplete,
                proposal.baseline.candidate_count if proposal else None, proposal.candidate_bytes if proposal else None)
            if options.reports:
                report.save(self.settings, worker.root, plan.name)
            if options.export_reports:
                self._export_reports(plan, worker.root, report)
        if not options.cleanup_mib or not proposal or entry.incomplete or not proposal.baseline.complete:
            return
        if proposal.candidate_bytes < options.cleanup_mib * (1 << 20):
            self._cleanup_over.discard(slot)
        elif slot not in self._cleanup_over:
            self._cleanup_over.add(slot)
            self._notify("automation_cleanup_alert", f"{worker.root} ({format_size(proposal.candidate_bytes)})")

    def _export_reports(self, plan: MonitorConfig, root: str, report: automation_reports.Summary) -> None:
        folder = automation_reports.export_folder(self.settings)
        if folder is None:
            raise OSError("Report directory unavailable")
        writer = automation_reports.ReportWriter(folder, plan.name, root, report, self,
                                                 template=plan.report_template)
        self._writers.add(writer)
        writer.finished.connect(lambda: after_threads((writer,), lambda: self._export_finished(writer), self))
        writer.start()

    def _export_finished(self, writer: automation_reports.ReportWriter) -> None:
        if writer in self._writers:
            self._writers.remove(writer)
            if writer.error and not self.closing:
                self._failed(writer.error)
            writer.deleteLater()

    def _stop_workers(self, *, wait: bool = True) -> None:
        for writer in tuple(self._writers):
            writer.requestInterruption()
            if wait:
                wait_for(writer)
                self._export_finished(writer)
        probe, self.conditions = self.conditions, None
        if probe is not None:
            probe.requestInterruption()
            if wait:
                wait_for(probe)
                probe.deleteLater()
            else:
                after_threads((probe,), probe.deleteLater, self)
        for worker in (self.capacity, self.health):
            if worker is None:
                continue
            worker.cancel.set()
            if wait:
                wait_for(worker)
                worker.deleteLater()
            else:
                after_threads((worker,), worker.deleteLater, self)
        self.capacity = self.health = None
        self.quiesce(wait=wait)

    def quiesce(self, *, wait: bool = True) -> tuple[ScheduledWorker, ...]:
        """Cancel gentle scanning before foreground scans/source reviews, retaining its claimed period."""
        scan, self.scan = self.scan, None
        if scan is not None:
            scan.cancel.set()
            attempt, self.attempt = self.attempt, None
            self._retiring[scan] = attempt
            after_threads((scan,), lambda: self._retired_scan(scan, attempt), self)
        retiring = tuple(self._retiring)
        if wait:
            for pending in retiring:
                wait_for(pending)
                # Publish its final receipt before any subsequent foreground dispatch.
                if pending in self._retiring:
                    self._retired_scan(pending, self._retiring[pending])
        return retiring

    def _retired_scan(self, scan: ScheduledWorker, attempt: ScanAttempt | None) -> None:
        if scan not in self._retiring:
            return
        self._retiring.pop(scan)
        if attempt is not None:
            try:
                self._finish_attempt(replace(attempt, state=scan.state))
            except (OSError, ValueError) as error:
                self._failed(str(error))
        if scan.error:
            self._failed(scan.error)
        scan.deleteLater()

    def shutdown(self, *, wait: bool = True) -> None:
        """Explicit Quit joins every native call and scan; close-to-tray is a separate workspace choice."""
        self.closing = True
        self.timer.stop()
        self.tray.hide()
        self._stop_workers(wait=wait)

    def _failed(self, detail: str) -> None:
        self.error = detail
        self.settings.setValue("background_last_error", detail[:4096])
        self.label.show()
        self._set_status("background_error", detail)

    def _set_status(self, key: str, detail: str = "") -> None:
        if key in ("background_error", "background_warning", "background_canceled"):
            self._notice(Notice(datetime.now(), key, detail))
        self._status, self._detail = key, detail
        self.retranslate()

    def retranslate(self) -> None:
        """Translate owned tray actions and plain-text status without changing schedule timestamps."""
        self.activity_action.setText(tr("activity_title"))
        for action, key in ((self.show_action, "background_show"), (self.settings_action, "action_background_monitor"),
                            (self.quit_action, "action_quit")):
            action.setText(tr(key))
        self.label.setText(tr(self._status, detail=self._detail))
        self.tray.setToolTip(tr("app_title") + "\n" + self.label.text()[:160])
        self.label.setToolTip(self.label.text())
