"""Opt-in service ownership, durable claims, gentle scans and explicit Quit without host notifications."""

from dataclasses import replace
import hashlib
import threading
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QSystemTrayIcon

from test_gui import _wait
from je_file_tree.core import export
from je_file_tree.core.forecast import Forecast, ForecastState, ForecastStore
from je_file_tree.core.background import CapacityObservation, MonitorConfig, load_attempts
from je_file_tree.core.scanner import ScanCancelledError, scan
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.history import ScanHistory, load_recurring
from je_file_tree.core.recurring import ProposalCancelledError
from je_file_tree.gui.busy_notice import busy_text
from je_file_tree.gui import app as gui_app, background_monitor as service, background_worker as workers
from je_file_tree.gui import workspace as workspace_module
from je_file_tree.gui.activity import ActivityDialog
from je_file_tree.gui.background_dialog import BackgroundDialog
from je_file_tree.gui.app import create_workspace
from je_file_tree.gui.history import configured_history
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.recurring_dialog import RecurringDialog
from je_file_tree.gui.scan_worker import wait_for


_CAPACITY_RUN = workers.CapacityWorker.run  # the fixture replaces it


class _Tray(QSystemTrayIcon):

    def __init__(self, _icon, parent):
        super().__init__(parent)
        self.visible, self.messages, self.tooltip = False, [], ""

    @staticmethod
    def isSystemTrayAvailable():  # noqa: N802 - mirrors the native Qt API without host dispatch
        return True

    @staticmethod
    def supportsMessages():  # noqa: N802 - Qt API
        return True

    def setContextMenu(self, menu):  # noqa: N802 - Qt API
        self.menu = menu

    def setToolTip(self, text):  # noqa: N802 - Qt API
        self.tooltip = text

    def isVisible(self):  # noqa: N802 - Qt API
        return self.visible

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False

    def showMessage(self, *args):  # noqa: N802 - Qt API
        self.messages.append(args)


@pytest.fixture
def monitored(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "QSystemTrayIcon", _Tray)
    monkeypatch.setattr(workers.CapacityWorker, "run", lambda self: None)
    settings = QSettings(str(tmp_path / "background.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    settings.setValue("check_updates", False)
    workspace = create_workspace(settings)
    yield workspace
    workspace.quit_application()
    _wait(qapp, lambda: workspace._close_ready)
    workspace.deleteLater()
    QCoreApplication.sendPostedEvents(workspace, QEvent.Type.DeferredDelete)


def _enable(workspace, roots=()):
    workspace.start_services()
    workspace.background.configure(MonitorConfig(True, roots=roots))
    return workspace.background


def test_passive_factory_default_off_and_close_to_tray_requires_actual_availability(monitored, qapp, monkeypatch):
    monitor = monitored.background
    assert not monitor.active and not monitor.tray.isVisible() and monitor.scan is None
    assert not monitor.timer.isActive()
    monitored.show()
    _enable(monitored)
    monitored.close()
    assert monitored.isHidden() and not monitored._closing and monitor.can_hide
    monitor.show_window()
    assert not monitored.isHidden()
    monkeypatch.setattr(_Tray, "isSystemTrayAvailable", staticmethod(lambda: False))
    assert not monitor.can_hide
    monitored.close()
    assert monitored._closing and monitor.closing and not monitor.tray.isVisible()


def test_unavailable_tray_never_hides_or_dispatches_scans(monitored, monkeypatch, tmp_path):
    monkeypatch.setattr(_Tray, "isSystemTrayAvailable", staticmethod(lambda: False))
    monitor = _enable(monitored, (str(tmp_path),))
    monitor.tick()
    assert not monitor.can_hide and not monitor.timer.isActive() and monitor.scan is None
    assert "unavailable" in monitor.error and not monitored.settings.contains(service.ATTEMPTS_KEY)


def test_tray_disappearance_restores_hidden_workspace_before_new_background_work(monitored, monkeypatch):
    monitored.show()
    monitor = _enable(monitored)
    monitored.close()
    assert monitored.isHidden()
    monkeypatch.setattr(_Tray, "isSystemTrayAvailable", staticmethod(lambda: False))
    monitor.tick()
    assert not monitored.isHidden() and "unavailable" in monitor.error
    assert monitor.scan is None and monitor.capacity is None


def test_durable_claim_throttles_second_owner_and_corruption_fails_closed(monitored, tmp_path):
    root = str(tmp_path)
    monitored.settings.setValue(service.CONFIG_KEY, MonitorConfig(True, roots=(root,)).dumps())
    first = monitored.background._claim()
    assert first is not None and first.state == "claimed"
    assert monitored.background._claim() is None
    receipts = load_attempts(monitored.settings.value(service.ATTEMPTS_KEY))
    assert receipts[first.key] == first
    monitored.background._finish_attempt(replace(first, state="failed"))
    assert monitored.background._claim() is None
    monitored.settings.setValue(service.ATTEMPTS_KEY, '{"version":1,"attempts":[{"state":"approved"}]}')
    with pytest.raises(ValueError):
        monitored.background._claim()


def test_startup_dialog_cancel_has_no_native_effect_and_accept_is_separate_opt_in(monitored, monkeypatch):
    from je_file_tree.gui import autostart
    from PySide6.QtWidgets import QDialog

    calls = []
    monkeypatch.setattr(autostart, "registration", lambda: autostart.Registration(False, "owned fixture"))
    monkeypatch.setattr(autostart, "set_enabled", calls.append)

    def reject(dialog):
        dialog.enabled.setChecked(True)
        assert not dialog.mount_alerts.isChecked()
        dialog.mount_alerts.setChecked(True)
        dialog.startup.setChecked(True)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(BackgroundDialog, "exec", reject)
    monitored.background.configure_dialog()
    assert not calls and not monitored.settings.contains(service.CONFIG_KEY)

    def accept(dialog):
        dialog.enabled.setChecked(True)
        assert not dialog.mount_alerts.isChecked()
        dialog.mount_alerts.setChecked(True)
        dialog.startup.setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(BackgroundDialog, "exec", accept)
    monitored.background.configure_dialog()
    assert monitored.settings.value("background_mount_alerts") == "yes"
    assert calls == [True] and service.configuration(monitored.settings).enabled


def test_disabling_monitor_explicitly_removes_owned_startup_and_failure_stays_visible(monitored, monkeypatch):
    from je_file_tree.gui import autostart
    from PySide6.QtWidgets import QDialog

    _enable(monitored)
    monkeypatch.setattr(autostart, "registration", lambda: autostart.Registration(True, "owned fixture"))
    calls = []

    def remove(enabled):
        calls.append(enabled)
        raise OSError("entry changed before removal")

    monkeypatch.setattr(autostart, "set_enabled", remove)

    def accept(dialog):
        assert dialog.startup.isChecked()
        dialog.enabled.setChecked(False)
        assert not dialog.startup.isChecked()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(BackgroundDialog, "exec", accept)
    monitored.background.configure_dialog()
    assert calls == [False] and not monitored.background.config.enabled
    assert "changed before removal" in monitored.background.error and not monitored.isHidden()


def test_actual_scheduled_history_is_gentle_and_preserves_sources_without_touching_tabs(monitored, qapp, tmp_path):
    source = tmp_path / "scheduled-source"
    source.mkdir()
    file = source / "保留.bin"
    file.write_bytes(b"owned scheduled payload" * 1024)
    proof = file.stat().st_ino, hashlib.sha256(file.read_bytes()).hexdigest()
    monitor = _enable(monitored, (str(source),))
    monitor.tick()
    worker = monitor.scan
    assert worker is not None and worker.options.gentle and worker.options.workers == 1
    _wait(qapp, lambda: monitor.scan is None, timeout=30.0)
    history = configured_history(monitored.settings).read(str(source))
    assert history.count == 1 and not history.entries[0].incomplete
    assert monitored.current.results.outcome is None
    assert (file.stat().st_ino, hashlib.sha256(file.read_bytes()).hexdigest()) == proof
    receipt = next(iter(load_attempts(monitored.settings.value(service.ATTEMPTS_KEY)).values()))
    assert receipt.state == "complete"
    report = monitor.reports[receipt.key]
    assert monitor.report_status(report) is None and not report.comparison_complete
    assert load_recurring(history.entries[0]).identity == report.baseline.identity
    monitor.tick()
    assert monitor.scan is None


def test_foreground_scan_cancels_and_joins_gentle_scan_before_dispatch(monitored, qapp, tmp_path, monkeypatch):
    source = tmp_path / "scheduled"
    source.mkdir()
    (source / "kept").write_bytes(b"kept")
    entered, ended = threading.Event(), threading.Event()

    def blocking(root, *, options, cancel):
        assert options.gentle and options.workers == 1
        entered.set()
        cancel.wait()
        ended.set()
        raise ScanCancelledError(scan(root))

    monkeypatch.setattr(workers, "scan", blocking)
    monitor = _enable(monitored, (str(source),))
    monitor.tick()
    _wait(qapp, entered.is_set)
    worker = monitor.scan
    monitored.current.start_scan(str(source))
    assert worker.cancel.is_set()
    assert monitor.scan is None
    _wait(qapp, lambda: monitored.current._worker is None)
    assert ended.is_set()
    receipt = next(iter(load_attempts(monitored.settings.value(service.ATTEMPTS_KEY)).values()))
    assert receipt.state == "canceled" and (source / "kept").read_bytes() == b"kept"


def test_low_capacity_notifies_once_unknown_stays_unknown_and_only_opens_window(monitored, tmp_path):
    monitor = _enable(monitored)
    monitor.timer.stop()
    root = str(tmp_path)
    for available in (99, 99, None, 99, 100, 99):
        worker = workers.CapacityWorker(monitor)
        worker.rows = (CapacityObservation(root, 1000, available),)
        monitor.capacity = worker
        monitor._capacity_finished(worker)
    assert len(monitor.tray.messages) == 2
    assert "Low available space" in monitor.label.text() and monitor.scan is None
    monitor.tray.messageClicked.emit()
    assert not monitored.isHidden() and monitored.current.results.outcome is None


def test_explicit_quit_joins_native_capacity_work_instead_of_hiding(monitored, tmp_path, monkeypatch, qapp):
    entered, ended = threading.Event(), threading.Event()

    def blocking(self):
        entered.set()
        self.cancel.wait()
        ended.set()

    monkeypatch.setattr(workers.CapacityWorker, "run", blocking)
    monitor = _enable(monitored)
    monitor.tick()
    _wait(qapp, entered.is_set)
    cancelled = monitor.capacity.cancel
    monitored.current.quit_application()
    _wait(qapp, lambda: monitored._close_ready)
    assert ended.is_set()
    assert cancelled.is_set()
    assert monitor.closing and monitored._closing and not monitor.can_hide


def test_dialog_cancel_and_removed_roots_never_modify_registration_or_sources(monitored, tmp_path):
    config = MonitorConfig(True, roots=(str(tmp_path),))
    monitored.settings.setValue(service.CONFIG_KEY, config.dumps())
    dialog = BackgroundDialog(config, monitored)
    assert dialog.configuration() == config
    dialog.roots.item(0).setSelected(True)
    dialog._remove()
    assert not dialog.configuration().roots
    dialog.reject()
    assert service.configuration(monitored.settings) == config and tmp_path.is_dir()
    dialog.deleteLater()


def test_disabled_history_records_failed_attempt_without_source_dispatch(monitored, tmp_path):
    monitored.settings.setValue("history_enabled", False)
    monitor = _enable(monitored, (str(tmp_path),))
    monitor.tick()
    assert monitor.scan is None and "history" in monitor.error
    receipt = next(iter(load_attempts(monitored.settings.value(service.ATTEMPTS_KEY)).values()))
    assert receipt.state == "failed"


def test_background_entry_skips_elevation_and_only_hides_when_tray_is_available(qapp, monkeypatch):
    calls = []
    monitor = SimpleNamespace(can_hide=True)
    window = SimpleNamespace(background=monitor, show=lambda: calls.append("show"),
                             start_services=lambda: calls.append("services"), hide=lambda: calls.append("hide"))
    monkeypatch.setattr(gui_app, "claim_taskbar_button", lambda: None)
    monkeypatch.setattr(gui_app, "pace_workers", lambda: None)
    monkeypatch.setattr(gui_app, "wants_admin_prompt", lambda _settings: pytest.fail("background asked for elevation"))
    monkeypatch.setattr(gui_app, "create_workspace", lambda *_args: window)
    monkeypatch.setattr(type(qapp), "exec", lambda _self: 0)
    assert gui_app.main(["--background"]) == 0
    assert calls == ["show", "services", "hide"]
    monitor.can_hide = False
    calls.clear()
    assert gui_app.main(["--background"]) == 0 and calls == ["show", "services"]


def test_actual_second_schedule_compares_bound_baseline_without_source_mutations(monitored, qapp, tmp_path):
    source = tmp_path / "排程"
    source.mkdir()
    policy = CleanupPolicy((RuleSetting("crash_dumps", True, 0),))
    monitored.settings.setValue("cleanup_policy", policy.dumps())
    (source / "old.dmp").write_bytes(b"old payload")
    monitor = _enable(monitored, (str(source),))
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None)
    first = next(iter(monitor.reports.values()))
    assert len(first.baseline.candidates) == 1 and not first.comparison_complete
    (source / "new.dmp").write_bytes(b"new owned payload" * 100)
    proof = {path.name: (path.stat().st_ino, hashlib.sha256(path.read_bytes()).hexdigest())
             for path in source.iterdir()}
    monitor.configure(replace(monitor.config, interval_hours=monitor.config.interval_hours + 1))
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None)
    second = next(iter(monitor.reports.values()))
    assert second.comparison_complete and [row.path for row in second.new_junk] == [str(source / "new.dmp")]
    assert second.growth[0].path == str(source) and second.growth[0].change == (source / "new.dmp").stat().st_size
    assert monitored.current.results.outcome is None and monitor.report_status(second) is None
    assert proof == {path.name: (path.stat().st_ino, hashlib.sha256(path.read_bytes()).hexdigest())
                     for path in source.iterdir()}
    monitored.settings.setValue("cleanup_policy", CleanupPolicy((RuleSetting("crash_dumps", False, 0),)).dumps())
    assert monitor.report_status(second) == "rule_changed"
    monitored.settings.setValue("cleanup_policy", "invalid")
    assert monitor.report_status(second) == "unavailable" and monitor.error
    monitor.configure(replace(monitor.config, roots=()))
    assert not monitor.reports


def test_invalid_proposal_metadata_keeps_saved_history_and_visible_error(monitored, qapp, tmp_path, monkeypatch):
    source = tmp_path / "kept-source"
    source.mkdir()
    (source / "kept").write_bytes(b"kept")
    monkeypatch.setattr(workers, "load_recurring", lambda _entry: (_ for _ in ()).throw(ValueError("invalid baseline")))
    configured_history(monitored.settings).save(scan(source).root)
    monitor = _enable(monitored, (str(source),))
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None)
    assert configured_history(monitored.settings).read(str(source)).count == 2
    assert not monitor.reports and "invalid baseline" in monitor.error
    assert next(iter(load_attempts(monitored.settings.value(service.ATTEMPTS_KEY)).values())).state == "complete"
    assert (source / "kept").read_bytes() == b"kept"


def test_cancellation_during_preparation_never_publishes_history_or_report(monitored, tmp_path, monkeypatch):
    source = tmp_path / "owned-source"
    source.mkdir()
    (source / "kept").write_bytes(b"kept")
    config = MonitorConfig(True, roots=(str(source),))
    monitored.settings.setValue(service.CONFIG_KEY, config.dumps())
    attempt = monitored.background._claim()
    store = ScanHistory(tmp_path / "private-history")
    worker = workers.ScheduledWorker(str(source), monitored.current._scan_options(), store, monitored,
                                     proposal_context=(attempt, config.interval_hours))

    def cancel(*_args, **_kwargs):
        worker.cancel.set()
        raise ProposalCancelledError()

    monkeypatch.setattr(workers, "prepare", cancel)
    worker.start()
    wait_for(worker)
    assert worker.state == "canceled" and worker.entry is None and worker.proposal is None
    assert store.read(str(source)).count == 0 and (source / "kept").read_bytes() == b"kept"
    worker.deleteLater()


def test_recurring_readonly_dialog_uses_literal_paths_and_refreshes_expiry(monitored, qapp, tmp_path):
    source = tmp_path / "literal & path"
    source.mkdir()
    (source / "owned.dmp").write_bytes(b"owned")
    monitored.settings.setValue("cleanup_policy", CleanupPolicy((RuleSetting("crash_dumps", True, 0),)).dumps())
    monitor = _enable(monitored, (str(source),))
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None)
    report = next(iter(monitor.reports.values()))
    status = [None]
    dialog = RecurringDialog((report,), lambda _report: status[0], monitored.current)
    assert "Unknown" in dialog.summary.text() and dialog.current.rowCount() == 1
    assert dialog.current.data(dialog.current.index(0, 0)) == str(source / "owned.dmp")
    assert dialog.current.data(dialog.current.index(0, 1)) == "Crash dumps"
    status[0] = "expired"
    dialog._summary()
    assert "Expired" in dialog.summary.text()
    dialog.shutdown()
    dialog.deleteLater()
    assert (source / "owned.dmp").read_bytes() == b"owned"
    assert not monitored.current._path_dialogs and monitored.current.results.outcome is None
    empty = RecurringDialog((), monitor.report_status, monitored.current)
    assert "No scheduled report" in empty.summary.text()
    empty.shutdown()
    empty.deleteLater()


def test_recurring_view_guard_serializes_tabs_and_never_runs_sources(monitored, monkeypatch):
    owner = monitored.current
    other = monitored.add_tab()
    called = []

    def view(dialog):
        assert monitored.operations.busy
        # The other tab's action stays usable but waits, saying so, instead of opening a second view.
        assert other._actions["recurring"].isEnabled()
        other._actions["recurring"].trigger()
        assert other.statusBar().currentMessage() == busy_text(other._actions["recurring"].text(), scanning=False)
        called.append(True)
        return 0

    monkeypatch.setattr(RecurringDialog, "exec", view)
    assert owner._actions["recurring"].isEnabled()
    owner.show_recurring()
    assert called == [True] and not monitored.operations.busy
    assert other._actions["recurring"].isEnabled() and owner.results.outcome is None
    owner._analysers.add(object())
    owner.show_recurring()
    assert called == [True]
    owner._analysers.clear()


def test_invalid_scheduled_policy_refuses_dispatch_before_claim(monitored, tmp_path):
    monitored.settings.setValue("cleanup_policy", "invalid")
    monitor = _enable(monitored, (str(tmp_path),))
    monitor.tick()
    assert monitor.scan is None and not monitored.settings.contains(service.ATTEMPTS_KEY)
    assert monitor.error and not monitor.reports


def test_quitting_from_the_tray_ends_the_event_loop(monitored, qapp, monkeypatch):
    quits = []
    monkeypatch.setattr(workspace_module.QApplication, "quit", lambda: quits.append(monitored._close_ready))
    monitored.show()
    monitor = _enable(monitored)
    monitored.close()
    assert monitored.isHidden()
    monitor.quit_action.trigger()
    _wait(qapp, lambda: monitored._close_ready)
    assert quits == [True]


def test_closing_a_visible_window_leaves_ending_to_the_toolkit(monitored, qapp, monkeypatch):
    quits = []
    monkeypatch.setattr(workspace_module.QApplication, "quit", lambda: quits.append(1))
    monitored.show()
    monitored.quit_application()
    _wait(qapp, lambda: monitored._close_ready)
    assert not quits and monitored.isHidden()


def test_a_read_only_volume_is_not_short_of_space(monitored, qapp, monkeypatch, tmp_path):
    disc, disk, system = (str(tmp_path / name) for name in ("disc", "disk", "system"))
    class Storage:
        def __init__(self, root, read_only, available=0):
            self._root, self._read_only, self._available = root, read_only, available

        def refresh(self):
            pass

        def isValid(self):  # noqa: N802 - Qt API
            return True

        isReady = isValid  # noqa: N815 - Qt API

        def isReadOnly(self):  # noqa: N802 - Qt API
            return self._read_only

        def bytesTotal(self):  # noqa: N802 - Qt API
            return 4_000_000_000

        def bytesAvailable(self):  # noqa: N802 - Qt API
            return self._available

        def rootPath(self):  # noqa: N802 - Qt API
            return self._root

    volumes = [Storage(disc, True), Storage(disk, False), Storage(system, True, 9)]
    monkeypatch.setattr(workers.QStorageInfo, "mountedVolumes", lambda: volumes)
    worker = workers.CapacityWorker(monitored)
    _CAPACITY_RUN(worker)
    assert worker.mounted == ((disc, ""), (disk, ""), (system, ""))
    assert not worker.error and [row.root for row in worker.rows] == [disk, system]  # a sealed system volume


def test_activity_compares_saved_roots_and_exports_without_scanning(monitored, qapp, tmp_path, monkeypatch):
    from je_file_tree.core.scanner import ScanOptions

    source = tmp_path / "source"
    source.mkdir()
    store = ScanHistory(tmp_path / "history")
    for size in (4, 17):
        (source / "sample").write_bytes(b"x" * size)
        store.save(scan(source).root, options=ScanOptions())
    monitor = monitored.background
    monitor._set_status("background_warning", "fixture")
    assert monitor.activity_action in monitored.current._menus["menu_window"].actions()
    dialog = ActivityDialog(tuple(monitor.notices), (str(source), "missing"), store, "auto", monitored)
    try:
        assert dialog.events.item(0, 1).text() == "fixture"
        dialog.tabs.setCurrentIndex(1)
        _wait(qapp, lambda: dialog.worker is None)
        assert dialog.compare.rowCount() == 2
        assert dialog.compare.item(0, 2).text() == "+13 B"
        assert dialog.compare.item(1, 1).text() == "Unknown"
        path = tmp_path / "report.csv"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
        dialog.export.click()
        _wait(qapp, dialog.export.isEnabled)
        assert str(source) in path.read_text(encoding="utf-8-sig")
    finally:
        dialog.reject()
        dialog.deleteLater()


@pytest.fixture
def activity(monitored, tmp_path, monkeypatch):
    monitored.background._set_status("background_warning", "original notice")
    dialog = ActivityDialog(tuple(monitored.background.notices), ("missing",), ScanHistory(tmp_path / "history"),
                            "auto", monitored, reports=[("2026", "sample", "full", "5 B", "+1 B", "1", "1 B")])
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _w, _title, text: warnings.append(text))
    dialog.show()
    try:
        yield dialog, warnings
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("page", [0, 1, 2])
def test_activity_protects_another_tabs_inputs_before_and_after_the_picker(
        activity, monitored, qapp, tmp_path, monkeypatch, page):
    dialog, warnings = activity
    dialog.tabs.setCurrentIndex(page)
    _wait(qapp, dialog.export.isEnabled)
    peer = monitored.current
    monitored.add_tab()
    previous, pending = tmp_path / "previous.json", tmp_path / "pending.json"
    previous.write_bytes(b"previous")
    pending.write_bytes(b"pending")
    alias = tmp_path / "alias.csv"
    alias.hardlink_to(pending)
    monkeypatch.setattr(peer.results.changes, "report_inputs", lambda: inputs)

    def choose(target):
        nonlocal inputs
        inputs = (str(pending),)
        return str(target), ""

    for target in (previous, alias):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_, path=target: choose(path))
        inputs = (export.ReportInput(str(previous), previous.stat()),)
        dialog.export.click()
        _wait(qapp, dialog.export.isEnabled)
    assert previous.read_bytes() == b"previous" and pending.samefile(alias)
    assert warnings == [tr("export_failed", reason=tr("overview_scans_output"))] * 2


@pytest.mark.parametrize("quit_workspace", [False, True])
def test_activity_ignores_late_picker_and_dismisses_nested_dialog(
        activity, monitored, tmp_path, monkeypatch, quit_workspace):
    dialog, warnings = activity
    target = tmp_path / "previous.csv"
    target.write_bytes(b"previous")
    picker = QDialog(dialog)

    def choose(*_args):
        picker.show()
        if quit_workspace:
            monitored.quit_application()
        else:
            dialog.reject()
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    dialog.export.click()
    assert not dialog.isVisible() and not picker.isVisible()
    assert target.read_bytes() == b"previous" and not warnings


def test_activity_allows_retry_after_picker_cancel_and_interrupted_write(activity, qapp, tmp_path, monkeypatch):
    dialog, warnings = activity
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: ("", ""))
    dialog.export.click()
    assert dialog.export.isEnabled() and not warnings

    def fail(_target):
        raise InterruptedError("write interrupted")

    target = tmp_path / "report.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    with monkeypatch.context() as patch:
        patch.setattr(export, "check_publication", fail)
        dialog.export.click()
        _wait(qapp, dialog.export.isEnabled)
    assert not target.exists() and warnings == [tr("export_failed", reason="write interrupted")]
    dialog.export.click()
    _wait(qapp, dialog.export.isEnabled)
    assert "original notice" in target.read_text(encoding="utf-8-sig") and len(warnings) == 1


@pytest.mark.parametrize("quit_workspace", [False, True])
def test_activity_writes_clicked_table_off_gui_and_cancels_before_publication(
        activity, monitored, qapp, tmp_path, monkeypatch, quit_workspace):
    dialog, warnings = activity
    target = tmp_path / "prior.csv"
    target.write_bytes(b"prior")
    gui = threading.get_ident()
    entered, release = threading.Event(), threading.Event()
    check = export.check_publication

    def hold(path):
        entered.set()
        if threading.get_ident() != gui:
            release.wait(15)
        check(path)

    def choose(*_args):
        dialog.events.item(0, 1).setText("changed while choosing")
        return str(target), ""

    monkeypatch.setattr(export, "check_publication", hold)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    try:
        dialog.export.click()
        _wait(qapp, entered.is_set)
        dialog.tabs.setCurrentWidget(dialog.compare)
        _wait(qapp, lambda: dialog.worker is None)
        dialog.tabs.setCurrentWidget(dialog.summaries)
        assert not dialog.export.isEnabled() and target.read_bytes() == b"prior"
        if quit_workspace:
            monitored.quit_application()
            assert not monitored._close_ready
    finally:
        release.set()
    if quit_workspace:
        _wait(qapp, lambda: monitored._close_ready)
        assert target.read_bytes() == b"prior" and not dialog.isVisible()
    else:
        _wait(qapp, dialog.export.isEnabled)
        assert "original notice" in target.read_text(encoding="utf-8-sig")
    assert not warnings and not list(tmp_path.glob(".file-tree-*.tmp"))


def test_growth_alert_needs_a_threshold_and_comparable_complete_scans(monitored, tmp_path):
    from je_file_tree.core.scanner import ScanOptions

    source = tmp_path / "source"
    source.mkdir()
    store = ScanHistory(tmp_path / "history")
    first = store.save(scan(source).root, options=ScanOptions())
    (source / "data").write_bytes(b"x" * (1 << 20))
    last = store.save(scan(source).root, options=ScanOptions())
    worker = SimpleNamespace(root=str(source), previous=first, entry=last)
    monitor = monitored.background
    monitor._record_capacity(worker)
    assert not monitor.tray.messages
    monitored.settings.setValue("background_growth_mib", 1)
    monitor._record_capacity(worker)
    assert len(monitor.tray.messages) == 1
    assert monitor.notices[-1].change == 1 << 20
    worker.previous = replace(first, incomplete=True)
    monitor._record_capacity(worker)
    assert monitor.notices[-1].change is None and len(monitor.tray.messages) == 1


def test_an_unexpected_scheduled_scan_error_is_reported_as_a_failure(monitored, tmp_path, monkeypatch):
    source = tmp_path / "owned-source"
    source.mkdir()
    store = ScanHistory(tmp_path / "private-history")
    worker = workers.ScheduledWorker(str(source), monitored.current._scan_options(), store, monitored)

    def broken(*_args, **_kwargs):
        raise KeyError("unexpected")

    monkeypatch.setattr(workers, "scan", broken)
    worker.start()
    wait_for(worker)
    assert worker.state == "failed" and "unexpected" in worker.error and worker.entry is None
    worker.deleteLater()


def test_monitor_uses_volume_reserve_and_tracks_replacement(monitored, tmp_path):
    from je_file_tree.gui.background_settings import save_reserve, volume_reserve

    monitor = _enable(monitored)
    monitor.timer.stop()
    root = str(tmp_path)
    disk_a = "a" * 64
    disk_b = "b" * 64
    save_reserve(monitored.settings, disk_a, 20)
    assert volume_reserve(monitored.settings, disk_b) is None
    for device, available in ((disk_a, 150), (disk_a, None), (disk_a, 150), (disk_b, 90), (disk_b, 90)):
        worker = workers.CapacityWorker(monitor)
        worker.rows = (CapacityObservation(root, 1000, available, device),)
        monitor.capacity = worker
        monitor._capacity_finished(worker)
    assert len(monitor.tray.messages) == 2 and monitor.scan is None


def test_mount_alerts_only_for_arrivals_between_completed_polls(monitored, tmp_path):
    monitor = _enable(monitored)
    root = str(tmp_path)
    a, b = (root, "a" * 64), (root, "b" * 64)

    def poll(*mounted, canceled=False, error="", low=False):
        worker = workers.CapacityWorker(monitor)
        worker.mounted = mounted
        if low:
            worker.rows = (CapacityObservation(root, 100, 1, b[1]),)
        if canceled:
            worker.cancel.set()
        worker.error = error
        monitor.capacity = worker
        monitor._capacity_finished(worker)

    poll()
    poll(a)
    assert not monitor.tray.messages
    monitored.settings.setValue("background_mount_alerts", "yes")
    monitor.configure(monitor.config)
    poll(a)
    poll(canceled=True)
    poll(error="unavailable")
    poll(a)
    assert not monitor.tray.messages
    poll(b, low=True)
    poll(b, low=True)
    assert len(monitor.tray.messages) == 1 and root in monitor.tray.messages[0][1]
    poll()
    poll(b)
    poll(b)
    assert len(monitor.tray.messages) == 2 and monitor.scan is None
    assert [n.detail for n in monitor.notices if n.key == "background_mounted"] == [root, root]


def test_unexpected_mount_query_error_is_not_a_successful_empty_poll(monitored, monkeypatch):
    def broken():
        raise RuntimeError()

    monkeypatch.setattr(workers.QStorageInfo, "mountedVolumes", broken)
    worker = workers.CapacityWorker(monitored)
    _CAPACITY_RUN(worker)
    assert worker.error == "RuntimeError" and not worker.mounted


def test_scheduled_scan_reports_a_large_temp_folder_once(monitored, qapp, tmp_path, monkeypatch):
    source = tmp_path / "scheduled-temp"
    temp = source / "AppData" / "Local" / "Temp"
    temp.mkdir(parents=True)
    (temp / "big.tmp").write_bytes(b"x" * 4096)
    (source / "small.txt").write_bytes(b"y")
    monkeypatch.setattr(workers, "journal_folder", lambda: tmp_path / "journal")
    monitor = _enable(monitored, (str(source),))
    shown = []
    monkeypatch.setattr(monitor, "_notify", lambda key, detail: shown.append((key, detail)))
    monitor.tick()
    _wait(qapp, lambda: monitor.scan is None, timeout=30.0)
    assert [key for key, _detail in shown] == ["capacity_temp_notice"]
    assert str(temp) in shown[0][1]
    finding = next(iter(monitor.announced))
    same = SimpleNamespace(key=finding, kind="temp", path=str(temp), size=1)
    monitor._announce([same], str(source))
    assert len(shown) == 1, "the same finding is announced once"
    assert service._read_announced(monitor.settings) == monitor.announced, "and stays announced after a restart"
    monitor._announce([], str(source))  # a complete scan of its root no longer reports it
    assert finding not in service._read_announced(monitor.settings)
    monitor._announce([same], str(source))
    assert len(shown) == 2, "a finding that comes back is announced again"


def test_a_volume_forecast_to_fill_within_a_week_is_announced_once(monitored, tmp_path):
    monitor = _enable(monitored)
    monitor.timer.stop()
    root, day = str(tmp_path), 86400.0
    soon = Forecast(ForecastState.GROWING, 1e9, 1_000 * day + 3 * day, 20, 10.0)
    later = Forecast(ForecastState.GROWING, 1e6, 1_000 * day + 60 * day, 20, 10.0)
    unknown = Forecast(ForecastState.NOT_ENOUGH_DATA, 0.0, None, 2, 0.5)
    for result in (soon, soon, later, soon, unknown):
        worker = workers.CapacityWorker(monitor)
        worker.rows = (CapacityObservation(root, 1000, 900),)
        worker.forecasts = {root: result}
        worker.clock = lambda: 1_000 * day
        monitor.capacity = worker
        monitor._capacity_finished(worker)
    full = [text for text in monitor.tray.messages if "7 days" in str(text)]
    assert len(full) == 2, "once, then again only after the forecast moved away and came back"


def test_the_capacity_check_records_into_the_forecast_store(tmp_path):
    worker = workers.CapacityWorker(None)
    worker.store = ForecastStore(tmp_path / "volumes.json")
    try:
        workers.CapacityWorker.run(worker)  # only reads mounted volumes' sizes; writes only the store above
        assert worker.error == "" and worker.rows
        assert set(worker.forecasts) <= {row.root for row in worker.rows} and worker.forecasts
        volumes, _newer = worker.store.load()
        assert volumes, "one sample per readable volume went into the store Drive overview reads"
    finally:
        worker.deleteLater()


def test_a_disk_the_system_reports_unhealthy_is_announced_once(monitored):
    monitor = _enable(monitored)
    monitor.timer.stop()
    shown = []
    monitor._notify = lambda key, detail: shown.append((key, detail))
    disk = SimpleNamespace(identifier=r"\\.\PhysicalDrive1", model="Example SSD", health="warning")
    for health in ("warning", "warning", "unknown", "warning", "healthy", "unhealthy"):
        worker = workers.HealthWorker(monitor)
        worker.disks = (SimpleNamespace(**{**vars(disk), "health": health}),)
        monitor.health = worker
        monitor._health_finished(worker)
    assert [key for key, _detail in shown] == ["background_disk_health"] * 2, "unknown never re-arms; healthy does"
    assert "Example SSD" in shown[0][1]


def test_the_health_survey_keeps_a_failed_query_as_a_problem(monkeypatch):
    def failing(*, cancel=None):
        raise RuntimeError("query refused")
    monkeypatch.setattr(workers, "physical_disks", failing)
    worker = workers.HealthWorker(None)
    try:
        workers.HealthWorker.run(worker)
        assert worker.disks == () and worker.problem == "query refused"
    finally:
        worker.deleteLater()
