"""How a finished background task really ended, read from its result object (Qt-free).

Operation results (``MoveResult``, ``DeleteResult``, ``NamespaceResult``, ``CopyResult``, ``LinkResult``,
``CompressionResult``, ``BinEmptyResult``, ``MediaDistribution``, ``ScanResult``) list what succeeded and
what did not. ``classify`` turns them into one task state: done only when nothing was skipped, refused,
failed or left unrecorded; partial when some entries succeeded and others did not; failed when nothing
succeeded or an error stopped the work; cancelled when a stop was asked for. ``counts`` keeps the numbers
behind that decision for the task list.
"""

from __future__ import annotations

from collections.abc import Sized
from dataclasses import dataclass

from je_file_tree.core.task_registry import TaskState

# Fields that count entries an operation completed.
SUCCESS_FIELDS = ("moved", "removed", "verified", "completed", "read", "restored")
# Fields that count entries an operation did not complete, or completed without a full record.
PROBLEM_FIELDS = ("skipped", "refused", "failed", "failures", "partial", "journal_errors", "copy_errors",
                  "refresh_errors", "errors")
DONE_COUNT = "done"
NO_RESULT = "task_no_result"  # a worker ended with neither a result, an error nor a stop: a text key


@dataclass(frozen=True, slots=True)
class Outcome:
    """A finished task's state, the reason when it is not a plain success, and the counts behind it."""

    state: TaskState
    counts: tuple[tuple[str, int], ...] = ()
    error: str | None = None


def _amount(value: object) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, Sized) and not isinstance(value, (str, bytes)):
        return len(value)
    return None


def _tally(result: object) -> tuple[int | None, dict[str, int]]:
    """Completed entries (None when the result names none) and the non-zero problem counts."""
    outcomes = getattr(result, "outcomes", None)
    if isinstance(outcomes, (list, tuple)) and all(hasattr(item, "linked") for item in outcomes):
        linked = sum(1 for item in outcomes if item.linked)
        problems = {"failed": len(outcomes) - linked} if len(outcomes) > linked else {}
        return linked, problems
    done: int | None = None
    for name in SUCCESS_FIELDS:
        amount = _amount(getattr(result, name, None))
        if amount is not None:
            done = (done or 0) + amount
    problems = {}
    for name in PROBLEM_FIELDS:
        amount = _amount(getattr(result, name, None))
        if amount:
            problems[name] = amount
    return done, problems


def classify(result: object, *, cancelled: bool = False, error: str | None = None) -> Outcome:
    """The state of a task that produced ``result`` (None when it produced none)."""
    done, problems = (None, {}) if result is None else _tally(result)
    counts = tuple(problems.items()) + (((DONE_COUNT, done),) if done else ())
    stopped = cancelled or any(getattr(result, name, False) is True for name in ("cancelled", "canceled"))
    if error:
        return Outcome(TaskState.FAILED, counts, error)
    if stopped:
        return Outcome(TaskState.CANCELLED, counts)
    if not problems:
        return Outcome(TaskState.DONE, counts)
    if done == 0:  # it names what it completed, and that is nothing
        return Outcome(TaskState.FAILED, counts)
    return Outcome(TaskState.PARTIAL, counts)


def worker_outcome(worker: object) -> Outcome:
    """For a worker that reports through attributes only: ``result``, ``error``, ``state`` and ``cancel``."""
    state = getattr(worker, "state", None)
    cancel = getattr(worker, "cancel", None)
    is_set = getattr(cancel, "is_set", None)
    cancelled = state in ("canceled", "cancelled") or (callable(is_set) and bool(is_set()))
    error = getattr(worker, "error", None) or None
    result = getattr(worker, "result", None)
    if not isinstance(error, str):
        error = None
    if result is None and not cancelled and error is None:
        error = NO_RESULT
    return classify(result, cancelled=cancelled, error=error)
