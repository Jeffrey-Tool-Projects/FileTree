"""Pending paths survive pause and manual mode. Work controls never operate on stale rows."""

import time

from test_change_watch_gui import _dirty, _enable, _source
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.gui.task_center import TaskCenter


def test_manual_apply_and_pause_preserve_pending(window, qapp, tmp_path, monkeypatch):
    source, _ = _source(window, tmp_path)
    watch = _enable(window, qapp, monkeypatch)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    calls = []
    monkeypatch.setattr(window, "refresh_folders", calls.append)
    window._actions["tasks"].trigger()
    dialog = window.results.tasks_page.findChild(TaskCenter)
    assert window.results.tabs.currentWidget() is window.results.tasks_page
    assert dialog is not None and dialog.embedded and not dialog.isModal()
    dialog.mode.setCurrentIndex(dialog.mode.findData("paused"))
    _dirty(watch, source / "資料")
    watch.tick()
    dialog.refresh()
    assert watch.pending_count == 1 and not dialog.apply.isEnabled() and not calls
    dialog.mode.setCurrentIndex(dialog.mode.findData("manual"))
    watch.tick()
    assert not calls and dialog.apply.isEnabled()
    dialog.apply.click()
    assert len(calls) == 1 and not watch.pending_count


def test_live_and_economy_use_different_windows(window, qapp, tmp_path, monkeypatch):
    _source(window, tmp_path)
    watch = _enable(window, qapp, monkeypatch)
    now = time.monotonic()
    watch._since = now
    for mode, delay in (("balanced", 0.5), ("economy", 30), ("live", 0.1)):
        watch.set_mode(mode)
        assert not watch._due(now + delay - 0.02)
        assert watch._due(now + delay + 0.02)


def test_manual_analysis_cancel_restart(window, qapp, tmp_path):
    _source(window, tmp_path)
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    dialog = TaskCenter(window)
    dialog.restart.click()
    assert panel.busy and dialog.cancel.isEnabled()
    dialog.cancel.click()
    assert not panel.busy and panel.proposal_summary is None and not panel.select_all.isEnabled()
    dialog.refresh()
    dialog.restart.click()
    _wait(qapp, lambda: not panel.busy)
    assert panel.proposal_summary is not None
    dialog.close()


def test_cleanup_failure_releases_busy_state(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.gui import scan_worker

    def fail(*args, **kwargs):
        raise ValueError("invalid metadata")

    monkeypatch.setattr(scan_worker, "analyse_cleanup", fail)
    _source(window, tmp_path)
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    assert "invalid metadata" in panel.status.text() and panel.proposal_summary is None


def test_waiting_analysis_cancels_without_consuming_a_slot():
    import threading

    from je_file_tree.gui.task_scheduler import AnalysisQueue

    queue = AnalysisQueue(1)
    stop = threading.Event()
    admitted = []

    def wait():
        with queue.slot(stop) as ready:
            admitted.append(ready)

    with queue.slot(threading.Event()) as first:
        assert first
        thread = threading.Thread(target=wait)
        thread.start()
        stop.set()
        thread.join(timeout=2)
        assert admitted == [False]
    with queue.slot(threading.Event()) as last:
        assert last
