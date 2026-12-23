"""Feed the window's background work into one ``TaskRegistry`` for the task center.

Every source keeps its own worker. ``TaskFeed.sync`` samples presentation data only (it never inspects a
working tree or joins a thread), registers one task per worker and reports progress and waiting reasons.
How a task ended comes from the worker itself: ``succeeded``/``done`` (finished), ``cancelled`` (stopped)
and ``failed`` (failed, with the reason), connected when the task is registered, so the outcome is known
even while the task center is closed or the tab is hidden. A worker that disappears without reporting
an outcome is recorded as stopped when a stop was asked for and otherwise as "ended", never as a success.
A new worker for the same job is a new task; the old task keeps following its own worker, and its controls
act only on that worker, never on the one that replaced it. The feed samples once a second on its own
timer (a few attribute reads), whether or not the window is visible.

Work that may take less than a second (file operations, renames and moves, media reads, scheduled scans)
is registered by its owner the moment the worker is created (``track`` / ``track_for``), so it is listed
even when no sample falls inside it. Results are classified by ``core.task_outcome.classify``: skipped,
refused, failed and unrecorded entries make a task partial or failed, never done. Once a task has ended
the feed and the registry drop every reference to its worker (the outcome callbacks hold it weakly), so a
finished task never keeps a worker, a dialog or a scanned tree alive.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING
import weakref

from PySide6.QtCore import QObject, QThread, QTimer
from PySide6.QtWidgets import QAbstractButton
from shiboken6 import isValid

from je_file_tree.core.duplicates import DuplicateProgress
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.task_outcome import DONE_COUNT, NO_RESULT, Outcome, classify, worker_outcome
from je_file_tree.core.task_registry import FINISHED, Priority, Task, TaskControls, TaskRegistry, TaskState
from je_file_tree.gui.folder_refresh import ListingWorker
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.task_scheduler import INVENTORIES

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow


_SURVEYS = ("tab_users", "tab_programs", "tab_ai", "tab_git")  # result tabs that inventory the tree
_SAMPLE_MS = 1000


class TaskFeed(QObject):
    """Map live workers to registry tasks, keyed by the worker object itself."""

    def __init__(self, window: MainWindow, registry: TaskRegistry | None = None) -> None:
        super().__init__(window)
        self.window = window
        self.registry = registry or TaskRegistry()
        self._tasks: dict[str, tuple[object, int]] = {}
        self._following: dict[int, object] = {}  # task id -> worker whose own signals report the outcome
        self._tracked: dict[int, QThread] = {}  # task id -> worker registered by its owner (``track``)
        self.timer = QTimer(self)
        self.timer.setInterval(_SAMPLE_MS)
        self.timer.timeout.connect(self.sync)
        self.timer.start()

    def sync(self) -> None:
        """Register and update tasks from the window's current workers; settle those that are gone."""
        if getattr(self.window, "_closing", False):
            return
        seen: set[str] = set()
        for slot, worker, update in self._sources():
            seen.add(slot)
            task_id = self._task_for(slot, worker)
            update(task_id)
        for slot in list(self._tasks):
            if slot not in seen:
                worker, task_id = self._tasks.pop(slot)
                self._settle(task_id, worker)
        for task_id, worker in list(self._following.items()):
            if worker not in (entry[0] for entry in self._tasks.values()):
                self._settle(task_id, worker)
        for task_id, worker in list(self._tracked.items()):
            self._sample_tracked(task_id, worker)

    def track(self, worker: QThread, title: str, *, target: str = "", irreversible: bool = False,
              cancel: Callable[[], object] | None = None, pause: Callable[[], object] | None = None) -> int:
        """List ``worker`` from the moment it is created; its outcome is read when it ends.

        ``cancel`` and ``pause`` must act on this worker only (check that it is still the owner's current
        one). They are dropped, with every other reference to the worker, as soon as the task ends.
        """
        for task_id, tracked in self._tracked.items():
            if tracked is worker:
                return task_id
        ref = weakref.ref(worker)
        controls = TaskControls(pause=pause, cancel=cancel,
                                prioritize=lambda priority: (current := ref()) is not None
                                and thread_priority(current, priority))
        task, _created = self.registry.submit("task_dialog", f"tracked:{id(worker)}", title, target,
                                              controls=controls, irreversible=irreversible)
        self._tracked[task.id] = worker
        self._connect(task.id, worker)
        return task.id

    def _sample_tracked(self, task_id: int, worker: QThread) -> None:
        if self._finished(task_id):
            self._release(task_id)
        elif not isValid(worker):
            self._release(task_id)
            self.registry.finish_unreported(task_id)
        elif running(worker):
            done, total = _worker_progress(worker)
            self.registry.progress(task_id, done, total)
        elif worker.isFinished():  # ended without a signal reaching us yet: read what it left behind
            self._release(task_id)
            outcome = worker_outcome(worker) if not _reports(worker) else None
            if outcome is None:
                self.registry.finish_unreported(task_id)
            else:
                self.registry.finish(task_id, outcome.state, outcome_text(outcome))
        else:
            self.registry.wait(task_id, "task_wait_previous")

    def _finished(self, task_id: int) -> bool:
        return any(task.id == task_id and task.state in FINISHED for task in self.registry.snapshot())

    def _release(self, task_id: int) -> None:
        """Forget a finished task's worker (the registry has already dropped its controls)."""
        self._tracked.pop(task_id, None)
        self._following.pop(task_id, None)

    def _settle(self, task_id: int, worker: object) -> None:
        """A worker left its slot: wait for its own report while it still runs, else record no outcome."""
        if running(worker):
            self._following[task_id] = worker
            return
        self._following.pop(task_id, None)
        self.registry.finish_unreported(task_id)

    def _task_for(self, slot: str, worker: object) -> int:
        current = self._tasks.get(slot)
        if current is not None and current[0] is worker:
            return current[1]
        if current is not None:
            self._settle(current[1], current[0])  # replaced: the old task follows its own worker
        kind, title, target, controls, irreversible = self._describe(slot, worker)
        unit = "bytes" if kind == "tab_duplicates" else "items"  # duplicates report bytes read
        task, _created = self.registry.submit(kind, f"{slot}:{id(worker)}", title, target, controls=controls,
                                              irreversible=irreversible, unit=unit)
        self._tasks[slot] = (worker, task.id)
        self._connect(task.id, worker)
        return task.id

    def _connect(self, task_id: int, worker: object) -> None:
        """Report the worker's real outcome; the registry is thread-safe, and a task ends only once.

        The callbacks hold the worker weakly and forget it once reported, so the connection never keeps
        a finished worker (and its tree) alive.
        """
        ref = weakref.ref(worker)

        def report(outcome: Outcome) -> None:
            self.registry.finish(task_id, outcome.state, outcome_text(outcome))
            self._release(task_id)

        def result(*args: object) -> None:
            current = ref()
            stopped = current is not None and _stop_requested(current)
            report(classify(args[0], cancelled=stopped) if args and args[0] is not None
                   else Outcome(TaskState.CANCELLED if stopped else TaskState.DONE))

        if (signal := getattr(worker, "succeeded", None)) is not None:
            signal.connect(lambda *_args: report(Outcome(TaskState.DONE)))
        if (signal := getattr(worker, "cancelled", None)) is not None and hasattr(signal, "connect"):
            signal.connect(lambda *_args: report(Outcome(TaskState.CANCELLED)))
        if (signal := getattr(worker, "failed", None)) is not None and hasattr(signal, "connect"):
            signal.connect(lambda reason: report(Outcome(TaskState.FAILED, error=str(reason))))
        for name in ("done", "ready"):
            if (signal := getattr(worker, name, None)) is not None and hasattr(signal, "connect"):
                signal.connect(result)
        if not _reports(worker) and isinstance(worker, QThread):
            worker.finished.connect(lambda: (current := ref()) is not None and report(worker_outcome(current)))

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
        contents = window.results.search.contents.worker
        if contents is not None:
            yield "contents", contents, self._contents
        for label in _SURVEYS:
            panel = getattr(window.results, label.removeprefix("tab_"))
            if panel.busy:
                yield label, panel, self._running
        # Recycle Bin and permanent-delete workers are registered when created (``track_for``).
        tracked = {id(worker) for worker in self._tracked.values()}
        for dialog in window._path_dialogs:
            worker = getattr(dialog, "worker", None)
            if worker is not None and id(worker) not in tracked and running(worker):
                yield f"dialog:{id(dialog)}", worker, self._dialog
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
                title, kind = tr("task_scan"), "task_scan"
                controls = TaskControls(pause=lambda: self._pause_scan(worker),
                                        cancel=lambda: window._worker is worker and window.stop_scan(),
                                        prioritize=lambda priority: thread_priority(worker, priority))
            case "cleanup":
                panel = window.results.cleanup
                title, kind = tr("tab_cleanup"), "tab_cleanup"

                def prioritize(priority: Priority, worker=worker) -> None:
                    INVENTORIES.set_priority(worker._cancel, int(priority))  # a queued analysis moves in line
                    thread_priority(worker, priority)  # a running one is scheduled accordingly

                controls = TaskControls(
                    pause=worker.control.toggle,
                    cancel=lambda: panel._current is worker and panel.cancel_analysis(),
                    rerun=lambda: panel.refresh(interactive=True), prioritize=prioritize)
            case "duplicates":
                panel = window.results.duplicates
                title, kind = tr("tab_duplicates"), "tab_duplicates"
                controls = TaskControls(pause=worker.control.toggle,
                                        cancel=lambda: panel._worker is worker and panel.stop_button.click(),
                                        prioritize=lambda priority: thread_priority(worker, priority))
            case "contents":
                contents = window.results.search.contents
                title, kind = tr("contents_find"), "tab_search"
                controls = TaskControls(cancel=lambda: contents.worker is worker and contents.stop())
            case "follow":
                title, kind = tr("action_follow_changes"), "action_follow_changes"
                controls = TaskControls(rerun=window._follow.apply_pending)
            case "dialog":
                title, target, controls = self._dialog_task(worker)
        return kind, title, target or "", controls, irreversible

    def _dialog_task(self, worker: object) -> tuple[str, str, TaskControls]:
        """A dialog's worker: its title, and pause/stop when the dialog offers them for that worker."""
        dialog = next((d for d in self.window._path_dialogs if getattr(d, "worker", None) is worker), None)
        if dialog is None:
            return "", "", TaskControls()
        control = getattr(worker, "control", None)
        pause = control.toggle if hasattr(control, "toggle") else None
        stop = getattr(dialog, "stop", None)
        if isinstance(stop, QAbstractButton):  # a Stop button: press it only while it is for this worker
            cancel = lambda: getattr(dialog, "worker", None) is worker and stop.isEnabled() and stop.click()  # noqa: E731
        elif callable(stop):
            cancel = lambda: getattr(dialog, "worker", None) is worker and stop()  # noqa: E731
        else:
            cancel = None
        return dialog.windowTitle(), "", TaskControls(pause=pause, cancel=cancel,
                                                      prioritize=lambda priority: thread_priority(worker, priority))

    def _pause_scan(self, worker: object) -> None:
        if self.window._worker is not worker:
            return  # this task's scan was replaced; never pause the new one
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

    def _contents(self, task_id: int) -> None:
        worker = self.window.results.search.contents.worker
        self.registry.progress(task_id, *_worker_progress(worker))

    def _running(self, task_id: int) -> None:
        self.registry.progress(task_id, 0)

    def _dialog(self, task_id: int) -> None:
        worker = next((entry[0] for entry in self._tasks.values() if entry[1] == task_id), None)
        control = getattr(worker, "control", None)
        progress = getattr(worker, "completed", None), getattr(worker, "total", None)
        paused = bool(getattr(control, "paused", False))
        if isinstance(progress[0], int) and isinstance(progress[1], int) and progress[1] > 0:
            self.registry.progress(task_id, progress[0], progress[1], paused=paused)
        else:
            self.registry.progress(task_id, 0, paused=paused)

    def _follow(self, task_id: int) -> None:
        follow = self.window._follow
        reason = "task_wait_follow_manual" if follow.mode in ("manual", "paused") else "task_wait_follow_due"
        self.registry.wait(task_id, reason)


_THREAD_PRIORITY = {Priority.HIGH: QThread.Priority.HighPriority, Priority.NORMAL: QThread.Priority.NormalPriority,
                    Priority.LOW: QThread.Priority.LowPriority}


def thread_priority(worker: object, priority: Priority) -> bool:
    """Ask the OS to schedule a running worker thread at ``priority``; False when it is not running."""
    if isinstance(worker, QThread) and running(worker):
        try:
            worker.setPriority(_THREAD_PRIORITY[Priority(priority)])
        except RuntimeError:  # the thread ended and its Qt object was deleted in between
            return False
        return True
    return False


def running(worker: object) -> bool:
    """Whether a worker thread still runs. A worker whose Qt object was already deleted does not.

    A finished worker is deleted later on the window's thread (``deleteLater``); the feed may sample it
    after that, and calling ``isRunning`` on a deleted object raises ``RuntimeError``.
    """
    is_running = getattr(worker, "isRunning", None)
    if is_running is None:
        return False
    try:
        return bool(is_running())
    except RuntimeError:
        return False


def _worker_progress(worker: object) -> tuple[int, int | None]:
    """Entries done and in total, from the attributes workers keep (``completed``/``total`` or an operation's
    ``_handled``/``nodes``); unknown amounts stay unknown."""
    done = getattr(worker, "completed", getattr(worker, "_handled", 0))
    total = getattr(worker, "total", None)
    if total is None and isinstance(getattr(worker, "nodes", None), (list, tuple)):
        total = len(worker.nodes)
    return (done if isinstance(done, int) else 0), (total if isinstance(total, int) and total > 0 else None)


_OUTCOME_SIGNALS = ("succeeded", "cancelled", "failed", "done", "ready")
_COUNT_TEXT = {"failures": "failed"}  # the same words for both spellings


def _reports(worker: object) -> bool:
    """Whether the worker announces its outcome through signals (otherwise it is read from attributes)."""
    return any(hasattr(getattr(worker, name, None), "connect") for name in _OUTCOME_SIGNALS)


def _stop_requested(worker: object) -> bool:
    if getattr(worker, "cancelled", None) is True:
        return True
    for name in ("_cancel", "cancel"):
        is_set = getattr(getattr(worker, name, None), "is_set", None)
        if callable(is_set) and is_set():
            return True
    return False


def outcome_text(outcome: Outcome) -> str | None:
    """Why a task is not a plain success: the error, then how many entries were skipped, refused, ..."""
    parts = [tr(f"task_count_{_COUNT_TEXT.get(name, name)}", count=format_count(count))
             for name, count in outcome.counts if name != DONE_COUNT]
    done = dict(outcome.counts).get(DONE_COUNT)
    if done and parts:
        parts.append(tr("task_count_done", count=format_count(done)))
    if outcome.error:
        parts.insert(0, tr(NO_RESULT) if outcome.error == NO_RESULT else outcome.error)
    return " · ".join(parts) or None


def track_for(owner: object, worker: QThread, title: str, **options) -> int | None:
    """``TaskFeed.track`` on the window that owns ``owner`` (a dialog, page or the window itself)."""
    seen: set[int] = set()
    current = owner
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if getattr(current, "_task_feed", None) is not None or hasattr(current, "review_queue"):
            return feed_for(current).track(worker, title, **options)
        current = getattr(current, "owner", None) or (current.parent() if isinstance(current, QObject) else None)
    return None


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
