"""Feed the window's background work into one ``TaskRegistry`` for the task center.

Every source keeps its own worker. ``TaskFeed.sync`` samples presentation data only (it never inspects a
working tree or joins a thread), registers one task per running worker, reports progress and waiting
reasons, and finishes a task when its worker is gone. A worker that is still the same object keeps its
task; a new worker for the same job is a new task, so reruns appear as separate rows.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from je_file_tree.core.duplicates import DuplicateProgress
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.task_registry import Task, TaskControls, TaskRegistry, TaskState
from je_file_tree.gui.folder_refresh import ListingWorker
from je_file_tree.gui.i18n import format_duration, tr

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow


_SURVEYS = ("tab_users", "tab_programs", "tab_ai", "tab_git")  # result tabs that inventory the tree


class TaskFeed:
    """Map live workers to registry tasks, keyed by the worker object itself."""

    def __init__(self, window: MainWindow, registry: TaskRegistry | None = None) -> None:
        self.window = window
        self.registry = registry or TaskRegistry()
        self._tasks: dict[str, tuple[object, int]] = {}

    def sync(self) -> None:
        """Register, update and finish tasks from the window's current workers."""
        seen: set[str] = set()
        for slot, worker, update in self._sources():
            seen.add(slot)
            task_id = self._task_for(slot, worker, update)
            update(task_id)
        for slot in list(self._tasks):
            if slot not in seen:
                _worker, task_id = self._tasks.pop(slot)
                self.registry.finish(task_id, TaskState.DONE)

    def _task_for(self, slot: str, worker: object, update: Callable[[int], None]) -> int:
        current = self._tasks.get(slot)
        if current is not None and current[0] is worker:
            return current[1]
        if current is not None:
            self.registry.finish(current[1], TaskState.DONE)
        kind, title, target, controls, irreversible = self._describe(slot, worker)
        unit = "bytes" if kind == "tab_duplicates" else "items"  # duplicates report bytes read
        task, _created = self.registry.submit(kind, f"{slot}:{id(worker)}", title, target, controls=controls,
                                              irreversible=irreversible, unit=unit)
        self._tasks[slot] = (worker, task.id)
        return task.id

    def _sources(self):
        window = self.window
        if window._worker is not None:
            yield "scan", window._worker, self._scan
        cleanup = window.results.cleanup._current
        if cleanup is not None:
            yield "cleanup", cleanup, self._cleanup
        duplicates = window.results.duplicates._worker
        if duplicates is not None:
            yield "duplicates", duplicates, self._duplicates
        for label in _SURVEYS:
            panel = getattr(window.results, label.removeprefix("tab_"))
            if panel.busy:
                yield label, panel, self._running
        for worker in (*window._trash_workers, *window._delete_workers):
            yield f"operation:{id(worker)}", worker, self._operation
        for dialog in window._path_dialogs:
            worker = getattr(dialog, "worker", None)
            if worker is not None and hasattr(worker, "isRunning") and worker.isRunning():
                yield f"dialog:{id(dialog)}", worker, self._running
        follow = window._follow
        if follow.enabled and follow.pending_count:
            yield "follow", follow, self._follow

    def _describe(self, slot: str, worker: object):
        """Kind, title, target, controls and whether the task changes files beyond undo."""
        window = self.window
        root = window.results.outcome.result.root.path if window.results.outcome is not None else ""
        kind = slot.split(":", 1)[0]
        controls = TaskControls()
        title, target, irreversible = tr(slot) if slot in _SURVEYS else "", root, False
        match kind:
            case "scan":
                title, controls = tr("task_scan"), TaskControls(pause=self._pause_scan, cancel=window.stop_scan)
                kind = "task_scan"
            case "cleanup":
                panel = window.results.cleanup
                title, kind = tr("tab_cleanup"), "tab_cleanup"
                controls = TaskControls(pause=worker.control.toggle, cancel=panel.cancel_analysis,
                                        rerun=lambda: panel.refresh(interactive=True))
            case "duplicates":
                panel = window.results.duplicates
                title, kind = tr("tab_duplicates"), "tab_duplicates"
                controls = TaskControls(pause=worker.control.toggle, cancel=panel.stop_button.click)
            case "follow":
                title, kind = tr("action_follow_changes"), "action_follow_changes"
                controls = TaskControls(rerun=window._follow.apply_pending)
            case "operation":
                irreversible = worker in window._delete_workers
                title = tr("task_delete_permanently" if irreversible else "action_trash")
                target = format_count(len(worker.nodes))
            case "dialog":
                dialog = next((d for d in window._path_dialogs if getattr(d, "worker", None) is worker), None)
                title, target = dialog.windowTitle() if dialog is not None else "", ""
        return kind, title, target or "", controls, irreversible

    def _pause_scan(self) -> None:
        worker = self.window._worker
        if isinstance(worker, ListingWorker):
            worker.set_paused(not worker._pause.is_set())
        elif worker is not None:
            self.window.results.scan_bar._pause.click()

    def _scan(self, task_id: int) -> None:
        window = self.window
        worker = window._worker
        if window._pending_scan is worker:
            self.registry.wait(task_id, "task_wait_previous")
            return
        if isinstance(worker, ListingWorker):
            self.registry.progress(task_id, worker.completed, len(worker.plans), paused=worker._pause.is_set())
            return
        bar = window.results.scan_bar
        current = bar._last
        done = current.files + current.folders if current is not None else 0
        self.registry.progress(task_id, done, paused=bar._pause.isChecked())

    def _cleanup(self, task_id: int) -> None:
        worker = self.window.results.cleanup._current
        if worker.queued:
            self.registry.wait(task_id, "task_wait_reader_slot")
            return
        total = worker._root.dir_count + 1
        self.registry.progress(task_id, min(worker.indexed, total), total, paused=worker.control.paused)

    def _duplicates(self, task_id: int) -> None:
        panel = self.window.results.duplicates
        worker = panel._worker
        if getattr(worker, "queued", False):
            self.registry.wait(task_id, "task_wait_reader_slot")
            return
        progress = panel._progress
        if isinstance(progress, DuplicateProgress):
            self.registry.progress(task_id, progress.bytes_read, progress.bytes_total,
                                   paused=worker.control.paused)
        else:
            self.registry.progress(task_id, 0, paused=worker.control.paused)

    def _operation(self, task_id: int) -> None:
        worker = next(w for w in (*self.window._trash_workers, *self.window._delete_workers)
                      if self._tasks.get(f"operation:{id(w)}", (None, -1))[1] == task_id)
        handled = getattr(worker, "_handled", 0)
        self.registry.progress(task_id, handled, len(worker.nodes))

    def _running(self, task_id: int) -> None:
        self.registry.progress(task_id, 0)

    def _follow(self, task_id: int) -> None:
        follow = self.window._follow
        reason = "task_wait_follow_manual" if follow.mode in ("manual", "paused") else "task_wait_follow_due"
        self.registry.wait(task_id, reason)


def feed_for(window: MainWindow) -> TaskFeed:
    """The window's one feed, created on first use so finished tasks stay listed between openings."""
    feed = getattr(window, "_task_feed", None)
    if feed is None:
        feed = TaskFeed(window)
        window._task_feed = feed
    return feed


def describe_estimate(task: Task) -> str:
    """Short rate and remaining-time text for a task row ("estimating" until credible)."""
    estimate = task.estimate
    if estimate.rate is None or task.state != TaskState.RUNNING:
        return ""
    rate = (tr("live_rate", size=format_size(round(estimate.rate))) if task.unit == "bytes"
            else tr("task_rate", rate=format_count(round(estimate.rate))))
    if estimate.eta is None:
        return rate + " · " + tr("task_estimating")
    return rate + " · " + tr("task_remaining", time=format_duration(estimate.eta))
