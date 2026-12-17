"""One task list: de-duplication, dependencies, priority, credible remaining time and safe stopping."""

from __future__ import annotations

import threading

import pytest

from je_file_tree.core.task_registry import (
    FINISHED, Estimate, Priority, RateEstimator, TaskControls, TaskRegistry, TaskState,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_same_key_while_live_is_one_task_and_a_finished_key_starts_again():
    registry = TaskRegistry()
    first, created = registry.submit("task_scan", "scan:C:/data", "Scan", "C:/data", priority=Priority.LOW)
    again, created_again = registry.submit("task_scan", "scan:C:/data", "Scan", priority=Priority.HIGH)
    assert created and not created_again and again.id == first.id
    assert registry.find("scan:C:/data").priority == Priority.HIGH, "the urgent request raises priority"
    assert registry.find("scan:C:/data").merged == 1
    registry.finish(first.id)
    third, created = registry.submit("task_scan", "scan:C:/data", "Scan")
    assert created and third.id != first.id


def test_dependency_waits_with_a_reason_and_becomes_ready_in_priority_order():
    registry = TaskRegistry()
    scan, _ = registry.submit("task_scan", "scan", "Scan")
    low, _ = registry.submit("dupes", "dupes", "Duplicates", priority=Priority.LOW, depends_on=[scan.id])
    high, _ = registry.submit("clean", "clean", "Clean-up", priority=Priority.HIGH, depends_on=[scan.id])
    other, _ = registry.submit("media", "media", "Media")
    assert {task.id: task.waiting for task in registry.live()}[low.id] == "task_wait_dependency"
    assert not registry.start(low.id), "a dependant cannot run before its dependency"
    assert [task.id for task in registry.ready()] == [scan.id, other.id]
    registry.finish(scan.id)
    assert [task.id for task in registry.ready()] == [high.id, other.id, low.id]


def test_failed_dependency_is_reported_and_never_releases_the_dependant():
    registry = TaskRegistry()
    scan, _ = registry.submit("task_scan", "scan", "Scan")
    child, _ = registry.submit("dupes", "dupes", "Duplicates", depends_on=[scan.id])
    registry.finish(scan.id, TaskState.FAILED, "denied")
    task = next(task for task in registry.live() if task.id == child.id)
    assert task.state == TaskState.WAITING and task.waiting == "task_wait_failed_dependency"
    assert child.id not in [task.id for task in registry.ready()]


def test_remaining_time_appears_only_once_the_rate_is_steady():
    clock = _Clock()
    registry = TaskRegistry(clock)
    task, _ = registry.submit("dupes", "dupes", "Duplicates", total=1000, unit="bytes")
    for step in range(3):
        registry.progress(task.id, step * 100)
        clock.now += 1
    assert registry.find("dupes").estimate.eta is None, "three samples are not enough"
    registry.progress(task.id, 300)
    estimate = registry.find("dupes").estimate
    assert estimate.credible and estimate.rate == pytest.approx(100) and estimate.eta == pytest.approx(7)
    registry.progress(task.id, 300, paused=True)
    paused = registry.find("dupes")
    assert paused.state == TaskState.PAUSED and paused.estimate == Estimate(None, None, False)


def test_jumpy_rates_are_never_credible_and_backwards_progress_restarts_the_window():
    rates = RateEstimator()
    for when, done in ((0, 0), (1, 1000), (2, 1010), (3, 3000), (4, 3005)):
        rates.add(when, done)
    assert not rates.estimate(10_000).credible
    rates.add(5, 10)
    assert rates.estimate(100).rate is None


def test_controls_are_forwarded_and_unsupported_requests_refused():
    registry = TaskRegistry()
    calls = []
    controls = TaskControls(pause=lambda: calls.append("pause"), cancel=lambda: calls.append("cancel"),
                            rerun=lambda: calls.append("rerun"), prioritize=calls.append)
    task, _ = registry.submit("clean", "clean", "Clean-up", controls=controls)
    assert registry.request(task.id, "pause") and registry.set_priority(task.id, Priority.HIGH)
    assert not registry.request(task.id, "rerun"), "a live task is not rerun"
    assert registry.request(task.id, "cancel")
    assert registry.find("clean").state == TaskState.STOPPING
    registry.finish(task.id, TaskState.CANCELLED)
    assert not registry.request(task.id, "cancel") and registry.request(task.id, "rerun")
    assert calls == ["pause", Priority.HIGH, "cancel", "rerun"]
    bare, _ = registry.submit("survey", "survey", "Users")
    assert not registry.request(bare.id, "pause")


def test_stop_all_asks_every_cancellable_task_and_names_the_ones_that_must_finish():
    registry = TaskRegistry()
    stopped = []
    first, _ = registry.submit("scan", "scan", "Scan", controls=TaskControls(cancel=lambda: stopped.append(1)))
    move, _ = registry.submit("trash", "trash", "Move to Recycle Bin", irreversible=False)
    done, _ = registry.submit("clean", "clean", "Clean-up", controls=TaskControls(cancel=lambda: stopped.append(2)))
    registry.finish(done.id)
    report = registry.stop_all()
    assert report.requested == (first.id,) and report.unstoppable == (move.id,) and stopped == [1]


def test_history_is_bounded_but_keeps_dependencies_of_live_tasks():
    registry = TaskRegistry()
    registry.HISTORY = 2
    anchor, _ = registry.submit("scan", "anchor", "Scan")
    waiting, _ = registry.submit("dupes", "waiting", "Duplicates", depends_on=[anchor.id])
    registry.finish(anchor.id, TaskState.FAILED)
    for number in range(5):
        task, _ = registry.submit("scan", f"k{number}", "Scan")
        registry.finish(task.id)
    ids = [task.id for task in registry.snapshot()]
    assert anchor.id in ids and waiting.id in ids
    assert sum(task.state in FINISHED for task in registry.snapshot()) == 3


def test_concurrent_progress_reports_keep_a_consistent_record():
    registry = TaskRegistry()
    task, _ = registry.submit("dupes", "dupes", "Duplicates", total=40_000)

    def report(offset: int) -> None:
        for done in range(offset, 40_000, 4):
            registry.progress(task.id, done)

    threads = [threading.Thread(target=report, args=(offset,)) for offset in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    record = registry.find("dupes")
    assert record.state == TaskState.RUNNING and 0 <= record.done < 40_000
    with pytest.raises(ValueError):
        registry.finish(task.id, TaskState.RUNNING)


def test_a_task_gone_without_a_report_is_never_counted_as_a_success():
    registry = TaskRegistry()
    plain, _ = registry.submit("survey", "plain", "Users")
    asked, _ = registry.submit("scan", "asked", "Scan", controls=TaskControls(cancel=lambda: None))
    registry.request(asked.id, "cancel")
    registry.finish_unreported(plain.id)
    registry.finish_unreported(asked.id)
    states = {task.id: task.state for task in registry.snapshot()}
    assert states == {plain.id: TaskState.ENDED, asked.id: TaskState.CANCELLED}
    registry.finish(plain.id, TaskState.DONE)
    assert {task.id: task.state for task in registry.snapshot()}[plain.id] == TaskState.ENDED, "ends once"
