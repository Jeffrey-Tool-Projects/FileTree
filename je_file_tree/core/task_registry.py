"""One list of every background task: progress, rate, credible remaining time, priority and dependencies.

The registry only records and forwards requests. Each task's owner keeps its worker and decides what a
pause, cancellation or rerun means; the registry calls the controls the owner registered and never joins
a thread. A task submitted again with the key of a task still in progress is the same task (no second
worker is started), and a task whose dependencies have not finished waits with a stated reason.

The remaining time is shown only when it is credible: enough samples over enough time, a rate that moved
forward, and per-interval rates that agree with each other (see ``RateEstimator``). A guess that jumps
around is worse than "estimating".
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from enum import IntEnum, StrEnum


class TaskState(StrEnum):
    """Where a task is in its life. The first five are live; the others are finished."""

    QUEUED = "queued"
    WAITING = "waiting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ENDED = "ended"  # gone without reporting how it ended: never shown as a success
    PARTIAL = "partial"  # some entries succeeded, others were skipped, refused or failed


FINISHED = frozenset((TaskState.DONE, TaskState.FAILED, TaskState.CANCELLED, TaskState.ENDED, TaskState.PARTIAL))
_UNSUCCESSFUL = frozenset((TaskState.FAILED, TaskState.CANCELLED, TaskState.PARTIAL))
_PAIR = 2  # samples needed for any rate


class Priority(IntEnum):
    """Lower values are dispatched first."""

    HIGH = 0
    NORMAL = 1
    LOW = 2


@dataclass(frozen=True, slots=True)
class Estimate:
    """Throughput per second and remaining seconds; ``eta`` is None unless ``credible``."""

    rate: float | None
    eta: float | None
    credible: bool


class RateEstimator:
    """Throughput over a sliding window of ``(time, done)`` samples.

    Credible means: at least ``MIN_SAMPLES`` samples spanning ``MIN_SPAN`` seconds, progress made, and the
    per-interval rates within ``MAX_SPREAD`` (coefficient of variation) of their mean.
    """

    WINDOW = 30.0
    MIN_SAMPLES = 4
    MIN_SPAN = 3.0
    MAX_SPREAD = 0.5

    def __init__(self) -> None:
        self._samples: deque[tuple[float, int]] = deque()

    def reset(self) -> None:
        """Forget every sample (after a pause or a rerun the old rate no longer applies)."""
        self._samples.clear()

    def add(self, when: float, done: int) -> None:
        """Record progress; a sample that goes backwards starts a new window."""
        if self._samples and done < self._samples[-1][1]:
            self._samples.clear()
        if self._samples and when <= self._samples[-1][0]:
            self._samples[-1] = (self._samples[-1][0], done)
            return
        self._samples.append((when, done))
        while len(self._samples) > _PAIR and when - self._samples[0][0] > self.WINDOW:
            self._samples.popleft()

    def estimate(self, total: int | None) -> Estimate:
        """Current rate and, when credible and ``total`` is known, the remaining seconds."""
        samples = list(self._samples)
        if len(samples) < _PAIR:
            return Estimate(None, None, False)
        span = samples[-1][0] - samples[0][0]
        moved = samples[-1][1] - samples[0][1]
        rate = moved / span if span > 0 else None
        if rate is None or rate <= 0:
            return Estimate(rate, None, False)
        steps = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(samples, samples[1:], strict=False)]
        mean = sum(steps) / len(steps)
        spread = (sum((step - mean) ** 2 for step in steps) / len(steps)) ** 0.5 / mean if mean > 0 else 1.0
        credible = len(samples) >= self.MIN_SAMPLES and span >= self.MIN_SPAN and spread <= self.MAX_SPREAD
        if not credible or total is None:
            return Estimate(rate, None, credible)
        return Estimate(rate, max(0.0, (total - samples[-1][1]) / rate), True)


@dataclass(frozen=True, slots=True)
class TaskControls:
    """What the owner lets the task center ask for. None: not supported by that task."""

    pause: Callable[[], None] | None = None  # toggles pause and resume
    cancel: Callable[[], None] | None = None
    rerun: Callable[[], None] | None = None
    prioritize: Callable[[Priority], None] | None = None


@dataclass(slots=True)
class Task:
    """A registered task. Read copies from ``TaskRegistry.snapshot``; change it through the registry."""

    id: int
    kind: str
    key: str
    title: str
    target: str
    priority: Priority = Priority.NORMAL
    state: TaskState = TaskState.QUEUED
    done: int = 0
    total: int | None = None
    unit: str = "items"  # "items" or "bytes"
    waiting: str | None = None  # why a live task is not running: a reason key
    depends_on: tuple[int, ...] = ()
    irreversible: bool = False  # changes files in a way that cannot be undone from FileTree
    error: str | None = None
    submitted: float = 0.0
    started: float | None = None
    finished: float | None = None
    merged: int = 0  # how many later submissions were folded into this task
    estimate: Estimate = field(default_factory=lambda: Estimate(None, None, False))


@dataclass(frozen=True, slots=True)
class StopReport:
    """What ``stop_all`` asked to stop, and the live tasks that cannot be interrupted."""

    requested: tuple[int, ...]
    unstoppable: tuple[int, ...]


class TaskRegistry:
    """Thread-safe record of tasks. Controls are called outside the lock, on the caller's thread."""

    HISTORY = 50  # finished tasks kept for display

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._tasks: dict[int, Task] = {}
        self._controls: dict[int, TaskControls] = {}
        self._rates: dict[int, RateEstimator] = {}
        self._sequence = 0

    def submit(self, kind: str, key: str, title: str, target: str = "", *,  # noqa: PLR0913
               priority: Priority = Priority.NORMAL, depends_on: Iterable[int] = (),
               controls: TaskControls | None = None, total: int | None = None, unit: str = "items",
               irreversible: bool = False) -> tuple[Task, bool]:
        """Register a task, or return the live task with the same ``key`` (False: nothing new started)."""
        with self._lock:
            for task in self._tasks.values():
                if task.key == key and task.state not in FINISHED:
                    task.merged += 1
                    task.priority = min(task.priority, priority)
                    return replace(task), False
            self._sequence += 1
            task = Task(self._sequence, kind, key, title, target, priority, total=total, unit=unit,
                        depends_on=tuple(depends_on), irreversible=irreversible, submitted=self._clock())
            self._tasks[task.id] = task
            self._controls[task.id] = controls or TaskControls()
            self._rates[task.id] = RateEstimator()
            self._settle(task)
            self._trim()
            return replace(task), True

    def find(self, key: str) -> Task | None:
        """The live task with ``key``, if any."""
        with self._lock:
            for task in self._tasks.values():
                if task.key == key and task.state not in FINISHED:
                    return replace(task)
        return None

    def set_controls(self, task_id: int, controls: TaskControls) -> None:
        """Replace what the owner supports (for example once a queued worker starts)."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None and task.state not in FINISHED:
                self._controls[task_id] = controls

    def start(self, task_id: int) -> bool:
        """Mark a task running; False while a dependency is unfinished (it keeps waiting)."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.state in FINISHED:
                return False
            if self._blocking(task):
                self._settle(task)
                return False
            task.state, task.waiting = TaskState.RUNNING, None
            task.started = task.started or self._clock()
            return True

    def wait(self, task_id: int, reason: str) -> None:
        """A live task is held back (queued behind another reader, low on memory, ...)."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None and task.state not in FINISHED:
                task.state, task.waiting = TaskState.WAITING, reason

    def progress(self, task_id: int, done: int, total: int | None = None, *, paused: bool = False) -> None:
        """Report progress from the owner; a paused task keeps its numbers but drops its rate."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.state in FINISHED or task.state == TaskState.STOPPING:
                return
            rate = self._rates[task_id]
            if paused:
                task.state = TaskState.PAUSED
                rate.reset()
            else:
                if task.state in (TaskState.PAUSED, TaskState.QUEUED, TaskState.WAITING):
                    task.state, task.waiting = TaskState.RUNNING, None
                    task.started = task.started or self._clock()
                rate.add(self._clock(), done)
            task.done = done
            if total is not None:
                task.total = total
            task.estimate = rate.estimate(task.total) if not paused else Estimate(None, None, False)

    def finish(self, task_id: int, state: TaskState = TaskState.DONE, error: str | None = None) -> None:
        """End a task; waiting dependants become ready."""
        if state not in FINISHED:
            raise ValueError(state)
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.state in FINISHED:
                return
            task.state, task.error, task.finished, task.waiting = state, error, self._clock(), None
            task.estimate = Estimate(None, None, False)
            # A finished task keeps only its history row and the owner's rerun, which starts new work
            # from the owner and must not hold the finished worker: pause, cancel and priority closures
            # capture the worker and, through it, its whole scanned tree.
            self._controls[task_id] = TaskControls(rerun=self._controls[task_id].rerun)
            self._rates[task_id] = RateEstimator()
            for other in self._tasks.values():
                if task_id in other.depends_on and other.state not in FINISHED:
                    self._settle(other)
            self._trim()

    def finish_unreported(self, task_id: int) -> None:
        """A task's worker is gone without an outcome: stopped if a stop was asked for, else just ended."""
        with self._lock:
            task = self._tasks.get(task_id)
            stopping = task is not None and task.state == TaskState.STOPPING
        self.finish(task_id, TaskState.CANCELLED if stopping else TaskState.ENDED)

    def request(self, task_id: int, action: str) -> bool:
        """Forward ``pause``, ``cancel`` or ``rerun`` to the owner; False when unsupported or finished."""
        with self._lock:
            task = self._tasks.get(task_id)
            controls = self._controls.get(task_id)
            if task is None or controls is None:
                return False
            call = getattr(controls, action)
            if call is None or (action != "rerun" and task.state in FINISHED):
                return False
            if action == "rerun" and task.state not in FINISHED:
                return False
            if action == "cancel":
                task.state = TaskState.STOPPING
            if action == "pause":
                self._rates[task_id].reset()
        call()
        return True

    def set_priority(self, task_id: int, priority: Priority) -> bool:
        """Record a new priority and tell the owner when it can act on it."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.state in FINISHED:
                return False
            task.priority = priority
            call = self._controls[task_id].prioritize
        if call is not None:
            call(priority)
        return True

    def ready(self) -> list[Task]:
        """Queued tasks whose dependencies are done, highest priority first, then oldest first."""
        with self._lock:
            ready = [task for task in self._tasks.values()
                     if task.state == TaskState.QUEUED and not self._blocking(task)]
            return [replace(task) for task in sorted(ready, key=lambda task: (task.priority, task.id))]

    def stop_all(self) -> StopReport:
        """Ask every live task to stop (safe exit); report the ones that offer no cancellation."""
        with self._lock:
            live = [task for task in self._tasks.values() if task.state not in FINISHED]
            cancellable = [task.id for task in live if self._controls[task.id].cancel is not None]
            unstoppable = tuple(task.id for task in live if self._controls[task.id].cancel is None)
        requested = tuple(task_id for task_id in cancellable if self.request(task_id, "cancel"))
        return StopReport(requested, unstoppable)

    def live(self) -> list[Task]:
        """Unfinished tasks, highest priority first."""
        return [task for task in self.snapshot() if task.state not in FINISHED]

    def snapshot(self) -> list[Task]:
        """Copies of every task: live ones by priority and age, then finished ones, newest first."""
        with self._lock:
            tasks = [replace(task) for task in self._tasks.values()]
        live = sorted((task for task in tasks if task.state not in FINISHED), key=lambda task: (task.priority, task.id))
        done = sorted((task for task in tasks if task.state in FINISHED), key=lambda task: -task.id)
        return live + done

    def controls(self, task_id: int) -> TaskControls:
        """What the owner of ``task_id`` supports (empty for unknown tasks)."""
        with self._lock:
            return self._controls.get(task_id, TaskControls())

    def _blocking(self, task: Task) -> list[Task]:
        return [other for dependency in task.depends_on
                if (other := self._tasks.get(dependency)) is not None and other.state not in FINISHED]

    def _settle(self, task: Task) -> None:
        blocking = self._blocking(task)
        failed = [dependency for dependency in task.depends_on
                  if (other := self._tasks.get(dependency)) is not None
                  and other.state in _UNSUCCESSFUL]
        if failed:
            task.state, task.waiting = TaskState.WAITING, "task_wait_failed_dependency"
        elif blocking:
            task.state, task.waiting = TaskState.WAITING, "task_wait_dependency"
        elif task.state == TaskState.WAITING and task.waiting in ("task_wait_dependency",
                                                                   "task_wait_failed_dependency"):
            task.state, task.waiting = TaskState.QUEUED, None

    def _trim(self) -> None:
        finished = sorted((task for task in self._tasks.values() if task.state in FINISHED), key=lambda t: t.id)
        needed = {dependency for task in self._tasks.values() if task.state not in FINISHED
                  for dependency in task.depends_on}
        for task in finished[:max(0, len(finished) - self.HISTORY)]:
            if task.id not in needed:
                del self._tasks[task.id], self._controls[task.id], self._rates[task.id]
