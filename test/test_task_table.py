"""The task center lists every background task once and controls it through its owner."""

from __future__ import annotations

from test_change_watch_gui import _source
from test_gui import _wait, window as window  # noqa: PLC0414

from je_file_tree.core.duplicates import DuplicateProgress
from je_file_tree.core.task_registry import TaskState
from je_file_tree.gui.scan_worker import CleanupWorker, DuplicatesWorker
from je_file_tree.gui.task_center import TaskCenter
from je_file_tree.gui.task_sources import feed_for
from je_file_tree.gui.task_table import progress_text


def _row(dialog: TaskCenter, kind: str) -> int:
    return next(row for row, task in enumerate(dialog.tasks.model.tasks)
                if task.kind == kind and task.state not in (TaskState.DONE, TaskState.CANCELLED))


def test_running_analyses_are_listed_controlled_and_finished_when_their_worker_ends(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    cleanup, duplicates = window.results.cleanup, window.results.duplicates
    clean_worker = CleanupWorker(root, cleanup)
    clean_worker.queued = False
    dupe_worker = DuplicatesWorker(root, 1, duplicates)
    cleanup._current, duplicates._worker = clean_worker, dupe_worker
    duplicates._progress = DuplicateProgress(3, 4, 6 << 30, 8 << 30)
    dialog = TaskCenter(window)
    try:
        dialog.refresh()
        tasks = dialog.tasks
        assert {task.kind for task in tasks.model.tasks} >= {"tab_cleanup", "tab_duplicates"}
        dupe = tasks.model.tasks[_row(dialog, "tab_duplicates")]
        assert dupe.unit == "bytes" and "(75%)" in progress_text(dupe)
        tasks.view.selectRow(_row(dialog, "tab_cleanup"))
        assert tasks.pause.isEnabled() and tasks.cancel.isEnabled() and not tasks.rerun.isEnabled()
        tasks.pause.click()
        assert clean_worker.control.paused
        dialog.refresh()
        assert tasks.current().state == TaskState.PAUSED and tasks.pause.text() == "Resume"
        tasks.pause.click()
        assert not clean_worker.control.paused
        dialog.refresh()
        count = len(tasks.model.tasks)
        dialog.refresh()
        assert len(tasks.model.tasks) == count, "the same worker is never listed twice"
        cleanup._current = None
        dialog.refresh()
        finished = [task for task in tasks.model.tasks if task.kind == "tab_cleanup"]
        assert finished and finished[0].state == TaskState.DONE
    finally:
        cleanup._current = None
        duplicates._worker = None
        dialog.close()


def test_stop_all_stops_every_cancellable_task_and_history_survives_reopening(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    duplicates = window.results.duplicates
    worker = DuplicatesWorker(root, 1, duplicates)
    duplicates._worker = worker
    stopped = []
    duplicates.stop_button.setEnabled(True)
    duplicates.stop_button.clicked.connect(lambda: stopped.append(True))
    dialog = TaskCenter(window)
    try:
        dialog.refresh()
        assert dialog.tasks.stop_all.isEnabled()
        dialog.tasks.stop_all.click()
        assert stopped and "1" in dialog.tasks.report.text()
        duplicates._worker = None
        dialog.refresh()
        assert not dialog.tasks.stop_all.isEnabled()
    finally:
        duplicates._worker = None
        dialog.close()
    reopened = TaskCenter(window)
    try:
        reopened.refresh()
        assert any(task.kind == "tab_duplicates" for task in reopened.tasks.model.tasks)
        assert reopened.tasks.feed is feed_for(window)
    finally:
        reopened.close()


def test_status_counter_records_tasks_while_the_task_center_is_closed(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    duplicates = window.results.duplicates
    duplicates._worker = DuplicatesWorker(root, 1, duplicates)
    try:
        window.analysis_status.refresh()
    finally:
        duplicates._worker = None
    window.analysis_status.refresh()
    history = feed_for(window).registry.snapshot()
    assert [task.state for task in history if task.kind == "tab_duplicates"] == [TaskState.DONE]
