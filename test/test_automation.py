"""Only opted-in calendar claims may run, and observations never grant file operation authority."""

from dataclasses import replace
from datetime import datetime
import json
import threading
import time

import pytest
from PySide6.QtCore import QSettings, QTime

from test_background_gui import monitored as monitored  # noqa: PLC0414
from test_cleanup import age_tree
from test_gui import _wait

from je_file_tree.core import automation_conditions as conditions
from je_file_tree.core.automation import Automation
from je_file_tree.core.background import MonitorConfig, claim_scan, due_roots, load_config
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.recurring import MAX_ROWS, ProposalContext, prepare
from je_file_tree.core.scanner import ScanCancelledError, scan
from je_file_tree.gui import automation_reports, background_monitor, background_worker
from je_file_tree.gui.activity import ActivityDialog
from je_file_tree.gui.background_dialog import BackgroundDialog


def _local(date):
    return datetime.fromisoformat(date).timestamp()


@pytest.mark.parametrize(("cadence", "day", "claim", "following"), [
    ("daily", 1, "2026-03-31", "2026-04-01"),
    ("weekly", 3, "2026-12-30", "2027-01-06"),
    ("monthly", 31, "2024-01-31", "2024-02-29"),
    ("monthly", 31, "2025-02-28", "2025-03-31"),
    ("monthly", 31, "2026-12-31", "2027-01-31"),
])
def test_calendar_claims_and_proposal_expiration(tmp_path, cadence, day, claim, following):
    root = str(tmp_path)
    options = Automation(cadence, 12 * 60 + 45, day)
    config = MonitorConfig(True, roots=(root,), automation=options)
    scheduled = _local(claim + "T12:45")
    following = _local(following + "T12:45")
    assert not due_roots(config, {}, scheduled - 1)
    assert due_roots(config, {}, scheduled) == (root,)
    attempt = claim_scan(config, root, scheduled + 60)
    context = ProposalContext(attempt, config.interval_hours, scheduled + 90, options)
    assert context.expires_at == following
    attempts = {attempt.key: attempt}
    assert not due_roots(config, attempts, following - 1)
    assert due_roots(config, attempts, following) == (root,)
    assert due_roots(config, attempts, following + 90 * 86400) == (root,)
    assert load_config(config.dumps()) == config
    assert replace(config, automation=replace(options, reports=True)).schedule_id == config.schedule_id


def test_legacy_config_and_strict_calendar_schema():
    before = MonitorConfig()
    assert json.loads(before.dumps())["version"] == 1
    assert load_config(before.dumps()) == before
    document = json.loads(MonitorConfig(True, automation=Automation("weekly")).dumps())
    for key, value in (("day", 8), ("minute", 1440), ("cadence", "on_start"), ("remove", True),
                       ("cleanup_mib", -1), ("idle_minutes", True), ("reports", "yes")):
        invalid = {**document, "automation": {**document["automation"], key: value}}
        with pytest.raises(ValueError):
            load_config(json.dumps(invalid))


def test_conditions_are_explicit_and_unavailable_means_defer(monkeypatch):
    options = Automation(idle_minutes=3, defer_battery=True)
    monkeypatch.setattr(conditions, "external_power", lambda: None)
    assert conditions.waiting_reason(options) == "automation_power_unknown"
    monkeypatch.setattr(conditions, "external_power", lambda: False)
    assert conditions.waiting_reason(options) == "automation_battery_wait"
    monkeypatch.setattr(conditions, "external_power", lambda: True)
    monkeypatch.setattr(conditions, "idle_seconds", lambda: None)
    assert conditions.waiting_reason(options) == "automation_idle_unknown"
    monkeypatch.setattr(conditions, "idle_seconds", lambda: 179.9)
    assert conditions.waiting_reason(options) == "automation_idle_wait"
    monkeypatch.setattr(conditions, "idle_seconds", lambda: 180)
    assert not conditions.waiting_reason(options)


def test_idle_deferred_claim_then_pause_and_resume(monitored, qapp, tmp_path, monkeypatch):
    state = ["automation_idle_wait"]
    monkeypatch.setattr(background_worker, "waiting_reason", lambda _: state[0])
    entered, release = threading.Event(), threading.Event()

    def blocking(root, *, options, cancel, pause):
        entered.set()
        while not release.wait(0.01):
            if cancel.is_set():
                raise ScanCancelledError(scan(root))
        return scan(root)

    source = tmp_path / "owned"
    source.mkdir()
    monkeypatch.setattr(background_worker, "scan", blocking)
    monitored.start_services()
    service = monitored.background
    service.configure(MonitorConfig(True, roots=(str(source),), automation=Automation(idle_minutes=1)))
    _wait(qapp, lambda: service._status == "automation_idle_wait")
    assert not entered.is_set() and not monitored.settings.contains(background_monitor.ATTEMPTS_KEY)
    state[0] = ""
    service.tick()
    _wait(qapp, entered.is_set)
    worker = service.scan
    state[0] = "automation_idle_wait"
    service.tick()
    _wait(qapp, worker.pause.is_set)
    state[0] = ""
    service.tick()
    _wait(qapp, lambda: not worker.pause.is_set())
    release.set()
    _wait(qapp, lambda: service.scan is None)
    assert service.reports


def test_candidate_alert_counts_omitted_paths_in_total(tmp_path):
    for number in range(MAX_ROWS + 3):
        (tmp_path / f"sample-{number}.dmp").write_bytes(b"dump")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    options = MonitorConfig(True, roots=(root.path,))
    now = time.time()
    attempt = claim_scan(options, root.path, now)
    result = prepare(root, CleanupPolicy(), ProposalContext(attempt, 24, now))
    assert not result.baseline.inventory_complete
    assert result.candidate_bytes == 4 * (MAX_ROWS + 3)


def test_report_survives_restart_without_auto_removal_and_respects_opt_out(monitored, qapp, tmp_path):
    source = tmp_path / "owned"
    source.mkdir()
    candidate = source / "sample.dmp"
    candidate.write_bytes(b"x" * (1 << 20))
    age_tree(source)
    monitored.budgets.put("test", str(source), 50)
    monitored.start_services()
    monitor = monitored.background
    schedule = MonitorConfig(True, roots=(str(source),),
                             automation=Automation(cleanup_mib=1, reports=True, budget_alerts=True))
    monitor.configure(schedule)
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None)
    assert len(monitor.tray.messages) == 2
    assert {notice.key for notice in monitor.notices} >= {"automation_cleanup_alert", "automation_over_budget"}
    settings = QSettings(monitored.settings.fileName(), QSettings.IniFormat)
    rows = automation_reports.read_reports(settings, schedule, "B")
    assert len(rows) == 1 and rows[0][1] == str(source) and rows[0][-2] == "1"
    assert candidate.read_bytes() == b"x" * (1 << 20)
    dialog = ActivityDialog((), (), None, "B", monitored, reports=rows)
    dialog.tabs.setCurrentWidget(dialog.summaries)
    assert dialog.summaries.item(0, 1).text() == str(source) and dialog.export.isEnabled()
    dialog.reject()
    dialog.deleteLater()
    monitor.configure(replace(schedule, enabled=False, automation=Automation()))
    settings.sync()
    assert not automation_reports.read_reports(settings, schedule, "B")


def test_calendar_controls_and_manual_interval_roundtrip(monitored, tmp_path):
    config = MonitorConfig(True, roots=(str(tmp_path),),
                           automation=Automation("monthly", 170, 31, 15, True, 300, True, True))
    dialog = BackgroundDialog(config, monitored)
    try:
        assert dialog.configuration() == config
        dialog.cadence.setCurrentIndex(dialog.cadence.findData("weekly"))
        dialog.weekday.setCurrentIndex(3)
        dialog.time.setTime(QTime(23, 59))
        schedule = dialog.configuration().automation
        assert schedule.day == 4 and schedule.minute == 1439
        assert dialog.form.isRowVisible(dialog.weekday) and not dialog.form.isRowVisible(dialog.monthday)
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_settings_change_after_claim_retires_report_while_finishing_receipt(monitored, tmp_path):
    source = tmp_path / "named"
    source.mkdir()
    options = MonitorConfig(True, roots=(str(source),), automation=Automation(reports=True))
    monitor = monitored.background
    monitor.configure(options)
    attempt = monitor._claim(expected=options)
    assert attempt is not None
    monitored.settings.setValue(background_monitor.CONFIG_KEY, replace(options, enabled=False).dumps())
    assert not monitor._finish_attempt(replace(attempt, state="complete"))
    assert not monitor._claim(expected=options)
    assert not automation_reports.read_reports(monitored.settings, options, "B")


def test_saved_summaries_are_data_only_and_unknown_metadata_is_visible(monitored, tmp_path):
    root = str(tmp_path)
    config = MonitorConfig(True, roots=(root,), automation=Automation(reports=True))
    settings = monitored.settings
    report = automation_reports.Summary("2026-12-15T10:00:00+00:00", 10, -3, True, None, None)
    report.save(settings, root)
    row, = automation_reports.read_reports(settings, config, "B")
    assert row[-1] == "Unknown" and row[2] == "Partial"
    key = next(key for key in settings.allKeys() if "automation_reports_v1" in key)
    settings.setValue(key, '{"root":"foreign","remove":true}')
    row, = automation_reports.read_reports(settings, config, "B")
    assert row[1] == root and row[2] == "Unknown"
    automation_reports.retain(settings, replace(config, roots=()))
    assert not settings.contains(key)


@pytest.mark.parametrize(("cadence", "day"), [("daily", 1), ("weekly", 7), ("monthly", 31)])
def test_first_claim_deferred_across_midnight(tmp_path, cadence, day):
    roots = (str(tmp_path / "one"), str(tmp_path / "two"))
    config = MonitorConfig(True, roots=roots, automation=Automation(cadence, 1439, day))
    boundary = _local("2025-08-31T23:59")
    later = boundary + 80
    assert not due_roots(config, {}, later)
    assert due_roots(config, {}, later, monitoring_since=boundary - 60) == roots
    first = claim_scan(config, roots[0], boundary + 20)
    receipts = {first.key: first}
    assert due_roots(config, receipts, later, monitoring_since=boundary + 10) == roots[1:]
    second = claim_scan(config, roots[1], later)
    receipts[second.key] = second
    assert not due_roots(config, receipts, later + 1, monitoring_since=boundary - 60)


def test_monitor_keeps_first_due_until_claim_or_schedule_change(monitored, tmp_path, monkeypatch):
    from types import SimpleNamespace

    now = _local("2025-08-31T23:59:20")
    monkeypatch.setattr(background_monitor, "time", SimpleNamespace(time=lambda: now))
    monitor = monitored.background
    options = MonitorConfig(True, roots=(str(tmp_path),), automation=Automation("daily", 1439, idle_minutes=10))
    monitor.configure(options)
    assert monitor._has_due_scan()
    now += 60
    assert monitor._has_due_scan()
    assert monitor._claim(expected=options) is not None
    assert not monitor._has_due_scan()
    assert monitor._claim(expected=options) is None
    monitor.configure(replace(options, automation=Automation("daily", 1438)))
    assert not monitor._has_due_scan()
