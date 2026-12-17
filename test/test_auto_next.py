"""Named read-only schedule ownership, opt-in reports and conditional deferral."""

from dataclasses import replace
from datetime import datetime
import csv
import json
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox, QScrollArea

from test_background_gui import monitored as monitored  # noqa: PLC0414
from test_cleanup import age_tree
from test_gui import _wait
from je_file_tree.core import automation_conditions as checks, automation_load as probes
from je_file_tree.core.automation import Automation
from je_file_tree.core.background import MonitorConfig, due_roots, load_config
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.gui import i18n
from je_file_tree.gui.activity import ActivityDialog, Notice, read_notices, save_notices
from je_file_tree.gui.automation_reports import export_folder, read_reports
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui.background_worker import ConditionsWorker
from je_file_tree.gui.background_settings import read_attempts
from je_file_tree.gui.recurring_settings import ProposalSettings


def test_legacy_and_new_documents_are_bounded_and_strict(tmp_path):
    root = str(tmp_path)
    main = MonitorConfig(True, roots=(root,))
    previous = replace(main, automation=Automation(reports=True))
    peer = replace(main, name="Night", policy=CleanupPolicy(), automation=Automation(cpu_limit=42))
    current = replace(main, schedules=(peer,), remember_notices=True)
    for version, config in enumerate((main, previous, current), 1):
        assert json.loads(config.dumps())["version"] == version
        assert load_config(config.dumps()) == config
    assert current.selected(peer.schedule_id) == peer
    assert replace(current, enabled=False).selected(peer.schedule_id) is None
    assert replace(current, schedules=(replace(peer, enabled=False),)).selected(peer.schedule_id) is None
    for extra in ((peer, replace(peer, name="night")), (peer,) * 8, (replace(peer, remember_notices=True),),
                  (replace(peer, schedules=(replace(peer, name="Nested"),)),)):
        with pytest.raises(ValueError):
            replace(current, schedules=extra)
    for field, invalid in (("name", " "), ("automation", {}), ("policy", "not-json"), ("unknown", True)):
        raw = json.loads(current.dumps())
        raw["schedules"][0][field] = invalid
        with pytest.raises(ValueError):
            load_config(json.dumps(raw))
    for values in (dict(disk_limit=101), dict(cpu_limit=True), dict(window_end=1440), dict(export_reports=1)):
        with pytest.raises(ValueError):
            Automation(**values)


def test_overnight_and_delayed_first_window(tmp_path):
    before = datetime(2025, 1, 20, 22, 59).timestamp()
    start = datetime(2025, 1, 20, 23).timestamp()
    after = datetime(2025, 1, 21, 0, 59).timestamp()
    end = datetime(2025, 1, 21, 1).timestamp()
    options = Automation("daily", minute=1380, window_start=1380, window_end=60)
    plan = MonitorConfig(True, roots=(str(tmp_path),), automation=options)
    assert not due_roots(plan, {}, before)
    assert due_roots(plan, {}, start) == plan.roots
    assert not due_roots(plan, {}, after)
    assert due_roots(plan, {}, after, monitoring_since=before) == plan.roots
    assert not due_roots(plan, {}, end, monitoring_since=before)
    assert replace(options, window_start=60).in_window(end)


@pytest.mark.parametrize(("active", "cpu", "disk", "reason"), [
    (None, 0, 0, "automation_probe_failed"), (True, 0, 0, "automation_fullscreen_wait"),
    (False, 50, 0, "automation_cpu_wait"), (False, 49, 60, "automation_disk_wait"),
    (False, 49, None, "automation_probe_failed"), (False, 49, 59, ""),
])
def test_conditions_fail_closed(monkeypatch, active, cpu, disk, reason):
    monkeypatch.setattr(checks, "fullscreen", lambda: active)
    monkeypatch.setattr(checks, "cpu_busy", lambda: cpu)
    monkeypatch.setattr(checks, "disk_busy", lambda: disk)
    options = Automation(defer_fullscreen=True, cpu_limit=50, disk_limit=60)
    assert checks.waiting_reason(options) == reason


def test_load_samples(monkeypatch):
    samples = iter(((10, 100), (30, 200)))
    ticks = iter((1, 1.5, 2, 2.5))
    disks = iter(({"a": 10, "b": 100}, {"a": 20, "b": 400}, {"a": 1}, {"b": 1}))
    monkeypatch.setattr(probes, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(probes, "time", SimpleNamespace(sleep=lambda _: None, monotonic=lambda: next(ticks)))
    monkeypatch.setattr(probes, "_disk_times", lambda: next(disks))
    monkeypatch.setattr(probes, "system_times", lambda: next(samples))
    assert probes.cpu_busy() == 20
    assert probes.disk_busy() == 60
    assert probes.disk_busy() is None
    assert probes.fullscreen() is None


def test_same_root_independent_claims_and_pruning(monitored, tmp_path):
    monitor = monitored.background
    peer = MonitorConfig(True, name="Night", roots=(str(tmp_path),))
    config = MonitorConfig(True, roots=peer.roots, schedules=(peer,))
    monitor.configure(config)
    for plan in config.plans:
        first = monitor._claim(expected=config, selected=plan)
        assert first is not None and first.schedule_id == plan.schedule_id
        assert monitor._claim(expected=config, selected=plan) is None
    monitor.configure(replace(config, schedules=()))
    assert read_attempts(monitored.settings, config)
    assert not read_attempts(monitored.settings, peer)
    assert monitor._claim(expected=config, selected=peer) is None


@pytest.mark.parametrize("template", ["full", "cleanup"])
def test_ready_schedule_runs_with_blocked_peer_and_reports_are_escaped(
        monitored, qapp, tmp_path, monkeypatch, template):
    source = tmp_path / "source"
    source.mkdir()
    candidate = source / "sample.dmp"
    candidate.write_bytes(b"retained")
    age_tree(source)
    settings = monitored.settings
    folder = export_folder(settings)
    assert folder.parent == tmp_path
    monkeypatch.setattr(checks, "cpu_busy", lambda: 90)
    plan = MonitorConfig(True, name="=CMD<tag>", roots=(str(source),), policy=CleanupPolicy(),
                         report_template=template,
                         automation=Automation(reports=True, export_reports=True, budget_alerts=True))
    main = MonitorConfig(True, roots=plan.roots, schedules=(plan,), remember_notices=True,
                         automation=Automation(cpu_limit=50))
    monitored.budgets.put("test", str(source), 5)
    monitored.start_services()
    monitor = monitored.background
    monitor.configure(main)
    monitor.tick()
    _wait(qapp, lambda: bool(monitor.reports) and not monitor._writers)
    assert not monitor.error
    assert not read_attempts(settings, main)
    assert read_attempts(settings, plan)
    assert candidate.read_bytes() == b"retained"
    assert any(n.key == "automation_over_budget" for n in read_notices(settings))
    assert any(plan.name in n.detail for n in read_notices(settings))
    assert plan.name in read_reports(settings, main, "B")[0][1]
    html = next(folder.glob("*.html")).read_text(encoding="utf-8")
    assert "=CMD&lt;tag&gt;" in html and "<tag>" not in html
    with next(folder.glob("*.csv")).open(encoding="utf-8-sig", newline="") as stream:
        header, row = csv.reader(stream)
    assert (i18n.tr("trend_change") in header) == (template == "full")
    assert len(header) == len(row) and row[0].endswith(plan.name) and not row[0].startswith("=")
    proposal, = monitor.reports.values()
    binding = ProposalSettings.capture(settings)
    assert monitor.report_status(proposal) is None and binding.status(proposal) is None
    changed = replace(plan, policy=CleanupPolicy(exclusions=("*.dmp",)))
    monitor.configure(replace(main, schedules=(changed,)))
    assert monitor.report_status(proposal) == binding.status(proposal) == "rule_changed"
    monitor.configure(MonitorConfig())
    assert binding.status(proposal) == "schedule_changed"
    assert not read_notices(settings)
    assert next(folder.glob("*.html")).read_text(encoding="utf-8") == html


def test_notices_restore_bound_clear_and_ignore_invalid_data(monitored, monkeypatch):
    settings = monitored.settings
    notices = tuple(Notice(datetime.now(), "background_saved", str(i)) for i in range(203))
    save_notices(settings, notices)
    monitor = monitored.background
    monitor.configure(MonitorConfig(remember_notices=True))
    assert tuple(monitor.notices) == notices[-200:]
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    monkeypatch.setattr(ActivityDialog, "exec", lambda dialog: dialog.clear_events.click())
    monitor.show_activity()
    assert not monitor.notices and not read_notices(settings)
    settings.setValue("background_notices_v1", "[[1,2,3]]")
    assert not read_notices(settings)


def test_dialog_named_plan_and_policy(monitored, tmp_path, monkeypatch):
    options = Automation(window_start=1350, window_end=80, defer_fullscreen=True, disk_limit=23, cpu_limit=77)
    peer = MonitorConfig(True, roots=(str(tmp_path),), name="Night", automation=options)
    config = MonitorConfig(True, schedules=(peer,), remember_notices=True)
    dialog = BackgroundDialog(config, monitored)
    assert dialog.configuration() == config
    child = BackgroundDialog(peer, dialog, named=True)
    assert child.configuration() == peer
    path = tmp_path / "policy.json"
    path.write_text(CleanupPolicy().dumps(), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
    child._load_policy()
    assert child.configuration().policy == CleanupPolicy()
    child.restore.click()
    assert child.configuration().policy is None
    child.reject()
    dialog.remove_plan.click()
    assert not dialog.configuration().schedules
    dialog.reject()
    dialog.deleteLater()


def test_delayed_condition_result_cannot_start_the_next_root(monitored, tmp_path):
    source = tmp_path / "selected"
    source.mkdir()
    monitor = monitored.background
    monitored.start_services()
    config = MonitorConfig(True, roots=(str(source),), automation=Automation(cpu_limit=80))
    monitor.configure(config)
    probe = ConditionsWorker((config,), monitor)
    probe.reason, probe.ready = "", config
    monitor.conditions = probe
    monitor._checked(probe, active_scan=object())
    assert monitor.conditions is None and monitor.scan is None
    assert not read_attempts(monitored.settings, config)
    monitor.configure(MonitorConfig())


@pytest.mark.parametrize("language", ["en", "zh-TW", "zh-CN", "ja", "ko"])
def test_long_schedule_name_does_not_force_horizontal_scrolling(monitored, language, qapp):
    previous = i18n.current_language()
    try:
        i18n.set_language(language)
        plan = MonitorConfig(True, name="M" * 64)
        dialog = BackgroundDialog(MonitorConfig(schedules=(plan,)), monitored)
        dialog.resize(640, 480)
        dialog.show()
        qapp.processEvents()
        assert plan.name in dialog.plans.toolTip()
        assert not dialog.findChild(QScrollArea).horizontalScrollBar().maximum()
        dialog.reject()
        dialog.deleteLater()
    finally:
        i18n.set_language(previous)


def test_bad_receipt_isolated_from_other_plans(monitored, tmp_path, monkeypatch):
    from je_file_tree.gui import background_monitor  # noqa: PLC0415
    monitor = monitored.background
    peer = MonitorConfig(True, roots=(str(tmp_path),), name="Peer")
    monitor.config = MonitorConfig(True, roots=(str(tmp_path),), schedules=(peer,))
    monitor.settings.setValue("background_attempts", "broken")
    monkeypatch.setattr(background_monitor, "due_roots", lambda plan, *_args, **_kwargs: plan.roots)
    failures = []
    monkeypatch.setattr(monitor, "_failed", failures.append)
    assert monitor._due_plans() == (peer,)
    assert monitor._due_plans() == (peer,)
    assert len(failures) == 1


def test_window_close_cancels_paused_worker(monitored):
    import threading  # noqa: PLC0415
    monitor = monitored.background
    monitored.start_services()
    monitor.configure(MonitorConfig(True))
    probe = ConditionsWorker((monitor.config,), monitor)
    probe.reason = "automation_window_wait"
    monitor.conditions = probe
    worker = SimpleNamespace(cancel=threading.Event(), pause=threading.Event())
    monitor.scan = worker
    try:
        worker.pause.set()
        monitor._checked(probe, worker)
        assert worker.cancel.is_set() and not worker.pause.is_set()
    finally:
        monitor.scan = None
        monitor.configure(MonitorConfig())


def test_priority_is_strict_and_does_not_invalidate_a_claim(tmp_path):
    main = MonitorConfig(True, roots=(str(tmp_path),))
    high = replace(main, priority="high")
    assert main.schedule_id == high.schedule_id
    assert json.loads(high.dumps())["version"] == 4
    assert load_config(high.dumps()) == high
    assert load_config(main.dumps()).priority == "normal"
    for invalid in (True, 1, None, "urgent", [], {}):
        with pytest.raises(ValueError):
            load_config(json.dumps(dict(json.loads(high.dumps()), priority=invalid)))
    with pytest.raises(ValueError):
        load_config(json.dumps(dict(json.loads(high.dumps()), version=3)))


def test_priority_rotates_peers_and_skips_delayed_high_priority(monitored, tmp_path, monkeypatch):
    from je_file_tree.gui import background_worker
    monitor = monitored.background
    main = MonitorConfig(True, roots=(str(tmp_path),))
    low = replace(main, name="L", priority="low")
    high = replace(main, name="H", priority="high", automation=Automation(cpu_limit=60))
    peer = replace(high, name="H2")
    disabled = replace(peer, enabled=False, name="Disabled")
    monitor.config = replace(main, schedules=(low, high, peer, disabled))
    assert monitor._due_plans() == (high, peer, monitor.config, low)
    monitor._last_by_priority["high"] = high.schedule_id
    monitor._last_by_priority["normal"] = main.schedule_id
    assert monitor._due_plans() == (peer, high, monitor.config, low)
    monkeypatch.setattr(background_worker, "waiting_reason", lambda opt: "busy" if opt.cpu_limit else "")
    probe = ConditionsWorker(monitor._due_plans(), monitor)
    probe.run()
    assert probe.ready == monitor.config


def test_claimed_high_priority_peer_does_not_repeat_after_priority_change(monitored, tmp_path):
    monitor = monitored.background
    peer = MonitorConfig(True, name="Fast", roots=(str(tmp_path),), priority="high")
    config = MonitorConfig(True, roots=peer.roots, schedules=(peer,))
    monitor.configure(config)
    assert monitor._due_plans()[0] == peer
    assert monitor._claim(expected=config, selected=peer) is not None
    updated = replace(config, schedules=(replace(peer, priority="low"),))
    monitor.configure(updated)
    assert monitor._due_plans() == (updated,)
    assert monitor._claim(expected=updated, selected=updated.schedules[0]) is None
