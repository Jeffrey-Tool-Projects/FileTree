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
        assert finished and finished[0].state == TaskState.ENDED, "gone without a report is never a success"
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
        stopped_task = next(task for task in dialog.tasks.model.tasks if task.kind == "tab_duplicates")
        assert stopped_task.state == TaskState.CANCELLED, "a stop was asked for"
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


def _state(window, kind):
    return [task.state for task in feed_for(window).registry.snapshot() if task.kind == kind]


def test_outcomes_come_from_the_workers_own_signals(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    duplicates = window.results.duplicates
    feed = feed_for(window)
    outcomes = []
    for signal_name, args in (("failed", ("disk unplugged",)), ("cancelled", ()), ("succeeded", (None,))):
        worker = DuplicatesWorker(root, 1, duplicates)
        duplicates._worker = worker
        feed.sync()
        getattr(worker, signal_name).emit(*args)
        duplicates._worker = None
        feed.sync()
        task = next(task for task in feed.registry.snapshot() if task.key.endswith(str(id(worker))))
        outcomes.append((task.state, task.error))
    assert outcomes == [(TaskState.FAILED, "disk unplugged"), (TaskState.CANCELLED, None), (TaskState.DONE, None)]


def test_a_worker_deleted_before_the_next_sample_ends_its_task_without_an_error(window, qapp, tmp_path):
    import shiboken6

    from je_file_tree.core.task_registry import Priority
    from je_file_tree.gui.task_sources import running, thread_priority

    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    duplicates = window.results.duplicates
    feed = feed_for(window)
    worker = DuplicatesWorker(root, 1, duplicates)
    duplicates._worker = worker
    feed.sync()
    task_id = feed.registry.find(f"duplicates:{id(worker)}").id
    duplicates._worker = None
    shiboken6.delete(worker)  # finished and deleted (deleteLater) before the feed looked again
    assert not running(worker) and not thread_priority(worker, Priority.HIGH)
    feed.sync()
    assert next(task for task in feed.registry.snapshot() if task.id == task_id).state == TaskState.ENDED


def test_quick_restart_keeps_the_old_task_and_its_controls_off_the_new_worker(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    duplicates = window.results.duplicates
    feed = feed_for(window)
    clicks = []
    duplicates.stop_button.setEnabled(True)
    duplicates.stop_button.clicked.connect(lambda: clicks.append(True))
    old = DuplicatesWorker(root, 1, duplicates)
    duplicates._worker = old
    feed.sync()
    old_task = feed.registry.find(f"duplicates:{id(old)}")
    old.isRunning = lambda: True  # a replaced search is still winding down when the next one starts
    new = DuplicatesWorker(root, 1, duplicates)
    duplicates._worker = new
    try:
        feed.sync()
        new_task = feed.registry.find(f"duplicates:{id(new)}")
        assert new_task is not None and new_task.id != old_task.id
        feed.registry.request(old_task.id, "cancel")
        assert not clicks and not new.control.is_set(), "the old task's controls never stop the new search"
        old.failed.emit("old search failed")
        assert next(task for task in feed.registry.snapshot() if task.id == old_task.id).state == TaskState.FAILED
        assert feed.registry.find(f"duplicates:{id(new)}").state != TaskState.FAILED
    finally:
        duplicates._worker = None


def test_a_hidden_window_still_records_tasks_on_its_own_timer(window, qapp, tmp_path):
    _, root = _source(window, tmp_path)
    _wait(qapp, lambda: not window.results.cleanup.busy)
    assert not window.isVisible() and feed_for(window).timer.isActive()
    duplicates = window.results.duplicates
    worker = DuplicatesWorker(root, 1, duplicates)
    duplicates._worker = worker
    try:
        _wait(qapp, lambda: feed_for(window).registry.find(f"duplicates:{id(worker)}") is not None, timeout=5)
        worker.succeeded.emit(None)
    finally:
        duplicates._worker = None
    _wait(qapp, lambda: TaskState.DONE in _state(window, "tab_duplicates"), timeout=5)


def test_priority_moves_a_waiting_analysis_in_the_shared_queue():
    import threading

    from je_file_tree.gui.task_scheduler import AnalysisQueue

    queue = AnalysisQueue(1)
    gate, first, second = threading.Event(), threading.Event(), threading.Event()
    order = []

    def wait(cancel, name):
        with queue.slot(cancel) as admitted:
            if admitted:
                order.append(name)

    with queue.slot(threading.Event()):
        threads = [threading.Thread(target=wait, args=(first, "first")),
                   threading.Thread(target=wait, args=(second, "second"))]
        threads[0].start()
        _until(lambda: queue.counts[2] == 1)
        threads[1].start()
        _until(lambda: queue.counts[2] == 2)
        assert queue.set_priority(second, 0) and not queue.set_priority(gate, 0)
    for thread in threads:
        thread.join(5)
    assert order == ["second", "first"]


def _until(predicate):
    import time

    deadline = time.monotonic() + 5
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_priority_reaches_a_running_worker_thread(qapp):
    import threading

    from PySide6.QtCore import QThread

    from je_file_tree.core.task_registry import Priority
    from je_file_tree.gui.task_sources import thread_priority

    release = threading.Event()

    class Busy(QThread):
        def run(self):
            release.wait(5)

    worker = Busy()
    assert not thread_priority(worker, Priority.LOW), "a thread that is not running is left alone"
    worker.start()
    try:
        _until(worker.isRunning)
        assert thread_priority(worker, Priority.LOW) and worker.priority() == QThread.Priority.LowPriority
        assert thread_priority(worker, Priority.HIGH) and worker.priority() == QThread.Priority.HighPriority
    finally:
        release.set()
        worker.wait(5000)


def test_dialog_tasks_show_progress_and_stop_only_their_own_worker(window, qapp, tmp_path):
    from PySide6.QtCore import QThread

    from je_file_tree.core.pacing import TaskControl
    from je_file_tree.gui.media_distribution import MediaDialog

    _, root = _source(window, tmp_path)
    dialog = MediaDialog(root, "auto", partial=False, parent=window)
    stops = []
    dialog.stop.setEnabled(True)
    dialog.stop.clicked.connect(lambda: stops.append(True))

    class Reading(QThread):
        completed, total = 3, 12
        control = TaskControl()

        def isRunning(self):  # noqa: N802 - Qt's name
            return True

    worker = Reading()
    dialog.worker = worker
    window._path_dialogs.add(dialog)
    feed = feed_for(window)
    try:
        feed.sync()
        task = next(task for task in feed.registry.snapshot() if task.kind == "dialog")
        assert (task.done, task.total) == (3, 12)
        dialog.worker = Reading()  # the dialog moved on to another read
        assert feed.registry.request(task.id, "cancel") and not stops, "never stops a different worker"
    finally:
        window._path_dialogs.discard(dialog)
        dialog.worker = None
        dialog.deleteLater()
