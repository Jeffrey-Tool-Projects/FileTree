"""Finished tasks release their workers, and their state says what really happened. Made-up data only."""

from __future__ import annotations

import gc
import weakref
from types import SimpleNamespace

import pytest
import shiboken6
from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import QMessageBox

from conftest import make_tree
from test_gui import _child, _scanned, _wait
from test_gui import window as window  # noqa: PLC0414 - shared fixture
from test_permanent_delete_gui import answers as answers, reports as reports  # noqa: PLC0414 - shared fixtures
from je_file_tree.core.node import Node
from je_file_tree.core.operations import MoveResult
from je_file_tree.core.permanent_delete import DeleteResult
from je_file_tree.core.namespace_moves import NamespaceResult
from je_file_tree.core.scanner import ScanOptions, ScanResult, scan
from je_file_tree.core.task_outcome import NO_RESULT, classify, worker_outcome
from je_file_tree.core.task_registry import FINISHED, TaskRegistry, TaskState
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import DuplicatesWorker, analyse
from je_file_tree.gui.task_sources import TaskFeed, feed_for, outcome_text

# --- classification -----------------------------------------------------------------------------


def _node(name: str = "a") -> Node:
    return Node(name, False, size=1)


def test_refusals_skips_and_unrecorded_entries_are_never_done():
    refused = classify(DeleteResult(refused=[("a", "journal")]))
    assert refused.state == TaskState.FAILED and refused.counts == (("refused", 1),)
    skipped = classify(MoveResult(skipped=[(_node(), "changed")]))
    assert skipped.state == TaskState.FAILED and ("skipped", 1) in skipped.counts
    mixed = classify(MoveResult(moved=[_node("a")], skipped=[(_node("b"), "changed")]))
    assert mixed.state == TaskState.PARTIAL and ("done", 1) in mixed.counts
    journal = classify(MoveResult(moved=[_node()], journal_errors=["disk full"]))
    assert journal.state == TaskState.PARTIAL and ("journal_errors", 1) in journal.counts
    copies = classify(MoveResult(moved=[_node()], copy_errors=[("a", "b", "c", "d")]))
    assert copies.state == TaskState.PARTIAL and ("copy_errors", 1) in copies.counts
    removed = classify(DeleteResult(removed=[_node()], failed=[("b", "denied")]))
    assert removed.state == TaskState.PARTIAL
    assert classify(MoveResult(moved=[_node()])).state == TaskState.DONE
    assert classify(DeleteResult(removed=[_node()])).state == TaskState.DONE


def test_stops_errors_scans_links_and_missing_results():
    assert classify(NamespaceResult(moved=[], canceled=True)).state == TaskState.CANCELLED
    assert classify(MoveResult(moved=[_node()]), cancelled=True).state == TaskState.CANCELLED
    first, again = classify(None, error="disk gone"), classify(None, error="disk gone")
    assert first == again
    assert classify(None, error="disk gone").state == TaskState.FAILED
    read_errors = classify(ScanResult(Node("r", True), errors=[("x", "denied")]))
    assert read_errors.state == TaskState.PARTIAL, "a scan with unreadable folders is not a failure"
    links = classify(SimpleNamespace(outcomes=[SimpleNamespace(linked=True), SimpleNamespace(linked=False)],
                                     canceled=False))
    assert links.state == TaskState.PARTIAL and ("failed", 1) in links.counts
    media = classify(SimpleNamespace(read=8, skipped=0, failed=2))
    assert media.state == TaskState.PARTIAL
    scheduled = SimpleNamespace(state="failed", error="unreadable", result=None, cancel=None)
    assert worker_outcome(scheduled).state == TaskState.FAILED
    assert worker_outcome(SimpleNamespace(state="canceled", error="", result=None)).state == TaskState.CANCELLED
    nothing = worker_outcome(SimpleNamespace(result=None, error="", cancel=None))
    assert nothing.state == TaskState.FAILED and nothing.error == NO_RESULT
    assert tr(NO_RESULT) in outcome_text(nothing)
    text = outcome_text(classify(MoveResult(moved=[_node()], skipped=[(_node("b"), "changed")])))
    assert text == tr("task_count_skipped", count="1") + " · " + tr("task_count_done", count="1")


# --- releasing finished work --------------------------------------------------------------------


class _Window(QObject):
    """The smallest window a feed accepts, as in the reviewer's reproduction."""

    def __init__(self) -> None:
        super().__init__()
        self.results = SimpleNamespace(outcome=None, duplicates=SimpleNamespace(_worker=None))


class _Ending(QThread):
    """A worker that reports through attributes only (like the media reader and scheduled scans)."""

    def __init__(self, parent: QObject, result: object = None, error: str = "") -> None:
        super().__init__(parent)
        self.tree = Node("big", True, children=[Node(f"f{n}", False) for n in range(100)])
        self.planned, self.error, self.result = result, error, None

    def run(self) -> None:
        self.result = self.planned


class _Ready(QThread):
    """A rename/move worker: ``ready(result)`` or ``failed(text)``."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QObject, result: NamespaceResult) -> None:
        super().__init__(parent)
        self.tree, self.planned = Node("big", True), result

    def run(self) -> None:
        self.ready.emit(self.planned)


def _gone(references: list[weakref.ref]) -> bool:
    gc.collect()
    return all(reference() is None for reference in references)


@pytest.mark.parametrize("ending", ["succeeded", "cancelled", "failed", "replaced"])
def test_sampled_workers_are_released_however_they_end(qapp, ending):
    window = _Window()
    feed = TaskFeed(window)
    feed.timer.stop()
    references, task_ids = [], []
    for _ in range(5):
        worker = DuplicatesWorker(Node("root", True), 1)
        references.append(weakref.ref(worker))
        task_id = feed._task_for("duplicates", worker)
        task_ids.append(task_id)
        if ending == "succeeded":
            worker.succeeded.emit(None)
        elif ending == "cancelled":
            worker.cancelled.emit()
        elif ending == "failed":
            worker.failed.emit("disk unplugged")
        if ending != "replaced":
            feed._tasks.pop("duplicates")
            feed._settle(task_id, worker)
        shiboken6.delete(worker)
        del worker
    if ending == "replaced":  # each new worker replaced the previous one, which has since gone
        last, last_id = feed._tasks.pop("duplicates")
        feed._settle(last_id, last)
        del last
    assert _gone(references), "a finished task must not keep its worker or tree"
    tasks = {task.id: task for task in feed.registry.snapshot()}
    assert all(tasks[task_id].state in FINISHED for task_id in task_ids)
    assert all(feed.registry.controls(task_id).cancel is None for task_id in task_ids)
    expected = {"succeeded": TaskState.DONE, "cancelled": TaskState.CANCELLED, "failed": TaskState.FAILED,
                "replaced": TaskState.ENDED}[ending]
    assert {tasks[task_id].state for task_id in task_ids} == {expected}
    assert len(feed.registry.snapshot()) == 5, "history is kept; only the references are dropped"


def test_tracked_short_workers_are_listed_classified_and_released_without_sampling(qapp):
    window = _Window()
    feed = TaskFeed(window)
    feed.timer.stop()  # no sample ever falls inside these workers
    references = []
    cases = [(_Ready(window, NamespaceResult(skipped=[(object(), "exists")])), TaskState.FAILED),
             (_Ready(window, NamespaceResult(moved=[object()])), TaskState.DONE),
             (_Ending(window, MoveResult(moved=[_node()], journal_errors=["full"])), TaskState.PARTIAL),
             (_Ending(window, None, error="device removed"), TaskState.FAILED),
             (_Ending(window, ScanResult(Node("r", True))), TaskState.DONE)]
    ids = []
    for worker, _expected in cases:
        cancelled = []
        ids.append(feed.track(worker, "work", cancel=lambda c=cancelled: c.append(True)))
        references.append(weakref.ref(worker))
        worker.start()
        worker.wait(5000)
    _wait(qapp, lambda: all(task.state in FINISHED for task in feed.registry.snapshot()), timeout=5)
    states = {task.id: task.state for task in feed.registry.snapshot()}
    assert [states[task_id] for task_id in ids] == [expected for _worker, expected in cases]
    assert not feed._tracked
    for worker, _expected in cases:
        shiboken6.delete(worker)
    del worker, cases
    assert _gone(references)


def test_a_tracked_worker_deleted_before_it_ran_is_not_a_success(qapp):
    window = _Window()
    feed = TaskFeed(window)
    feed.timer.stop()
    worker = _Ending(window, MoveResult(moved=[_node()]))
    task_id = feed.track(worker, "work")

    def sample():  # what the feed's timer does for tracked workers
        for tracked_id, tracked in list(feed._tracked.items()):
            feed._sample_tracked(tracked_id, tracked)

    sample()
    assert feed.registry.snapshot()[0].waiting == "task_wait_previous"
    reference = weakref.ref(worker)
    shiboken6.delete(worker)
    del worker
    sample()
    assert feed.registry.snapshot()[0].state == TaskState.ENDED and task_id not in feed._tracked
    assert _gone([reference])


def test_cancel_only_reaches_the_task_it_was_made_for(qapp):
    window = _Window()
    feed = TaskFeed(window)
    feed.timer.stop()
    current = {}
    stopped = []
    first = _Ending(window, MoveResult(moved=[_node()]))
    current["worker"] = first
    first_id = feed.track(first, "first", cancel=lambda: current["worker"] is first and stopped.append(first))
    second = _Ending(window, MoveResult(moved=[_node()]))
    current["worker"] = second
    feed.track(second, "second", cancel=lambda: current["worker"] is second and stopped.append(second))
    feed.registry.request(first_id, "cancel")
    assert not stopped, "the first task's stop never reaches the worker that replaced it"


# --- real sources -------------------------------------------------------------------------------


def _task(window, title: str):
    return next(task for task in feed_for(window).registry.snapshot() if task.title == title)


def test_a_refused_permanent_delete_is_failed_and_a_mixed_one_partial(window, qapp, tmp_path, monkeypatch,
                                                                      answers, reports):
    folder = tmp_path / "scan"
    make_tree(tmp_path, {"scan": {"edited.txt": b"e", "box": {"old.txt": b"o"}}})
    _scanned(window, qapp, folder)
    feed_for(window).timer.stop()  # the outcome must not depend on a sample
    root = window.results.tree_model.root
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    (folder / "edited.txt").write_bytes(b"edited after the scan")
    window.delete_permanently([_child(root, "edited.txt")])
    _wait(qapp, lambda: window._delete_worker is None)
    task = _task(window, tr("task_delete_permanently"))
    assert task.state == TaskState.FAILED and tr("task_count_refused", count="1") in task.error
    assert task.irreversible and (folder / "edited.txt").exists()


def test_a_real_move_is_done_and_a_blocked_one_is_not(window, qapp, tmp_path, monkeypatch):
    from je_file_tree.core import namespace_moves
    from je_file_tree.gui.namespace_dialog import NamespaceDialog

    monkeypatch.setattr(namespace_moves, "protected_places", lambda: ())
    monkeypatch.setattr(QMessageBox, "exec", lambda _question: QMessageBox.StandardButton.Yes)
    source, target = tmp_path.resolve() / "source", tmp_path.resolve() / "target"
    source.mkdir()
    target.mkdir()
    (source / "moved.txt").write_bytes(b"payload")
    root = scan(source).root
    window.results.show_outcome(analyse(scan(source)))
    feed = feed_for(window)
    feed.timer.stop()
    dialog = NamespaceDialog(root, root.children, "auto", window, rename=False)
    dialog.destination.setText(str(target))
    dialog._query()
    _wait(qapp, lambda: dialog.plan is not None and not dialog.worker.isRunning())
    (source / "moved.txt").write_bytes(b"changed after the preview")  # the move must refuse it
    dialog._apply()
    _wait(qapp, lambda: dialog.operation is not None and not dialog.operation.isRunning())
    _wait(qapp, lambda: any(task.state in FINISHED and task.kind == "task_dialog"
                            for task in feed.registry.snapshot()))
    task = next(task for task in feed.registry.snapshot() if task.kind == "task_dialog")
    assert task.state == TaskState.FAILED and task.error in (tr("task_count_skipped", count="1"),
                                                             tr("task_count_failed", count="1"))
    assert (source / "moved.txt").exists()
    dialog.reject()
    _wait(qapp, lambda: not dialog._finish_waiting)


def test_a_media_read_and_a_scheduled_scan_report_real_outcomes(window, qapp, tmp_path):
    from PIL import Image

    from je_file_tree.core.history import ScanHistory
    from je_file_tree.gui.background_worker import ScheduledWorker
    from je_file_tree.gui.media_distribution import MediaDialog

    Image.new("RGB", (40, 20)).save(tmp_path / "one.png")
    root = scan(tmp_path).root
    window.results.show_outcome(analyse(scan(tmp_path)))
    feed = feed_for(window)
    feed.timer.stop()
    dialog = MediaDialog(root, "auto", partial=False, parent=window)
    dialog.read.click()
    _wait(qapp, lambda: dialog.worker is None)
    media = _task(window, tr("action_media_distribution").rstrip("….").rstrip("…"))
    assert media.state == TaskState.DONE and media.error is None
    dialog.reject()
    dialog.deleteLater()
    worker = ScheduledWorker(str(tmp_path), ScanOptions(), ScanHistory(tmp_path / "history"), window)
    feed.track(worker, tr("task_scheduled_scan"), target=str(tmp_path))
    worker.start()
    _wait(qapp, lambda: _task(window, tr("task_scheduled_scan")).state in FINISHED)
    scheduled = _task(window, tr("task_scheduled_scan"))
    assert scheduled.state == (TaskState.DONE if worker.state == "complete" else TaskState.FAILED)
    assert worker.state == "complete", worker.error
    assert all(task.state != TaskState.DONE or not task.error for task in feed.registry.snapshot())


def test_finished_registry_tasks_keep_only_a_rerun():
    registry = TaskRegistry()
    holder = Node("tree", True)
    from je_file_tree.core.task_registry import TaskControls
    task, _ = registry.submit("k", "key", "title", controls=TaskControls(
        pause=lambda: holder, cancel=lambda: holder, rerun=print, prioritize=lambda _p: holder))
    registry.finish(task.id, TaskState.PARTIAL, "1 skipped")
    controls = registry.controls(task.id)
    assert (controls.pause, controls.cancel, controls.prioritize, controls.rerun) == (None, None, None, print)
    registry.set_controls(task.id, TaskControls(cancel=lambda: holder))
    assert registry.controls(task.id).cancel is None, "a finished task cannot get controls back"
