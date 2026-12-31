"""Background work gives way to the window while it is busy.

In CPython one thread runs Python at a time. A worker walking the tree (the scan, the analysis, clean-up
suggestions, a search) holds the interpreter lock nearly all the time, while the window needs it for
every call Qt makes into Python: each row the folder tree paints asks the model several times. So the
window queued behind the workers and hung while they ran. Measured on a 125,000-entry scan: repainting
the folder tree took 80 ms in the middle of the scan against 31 ms idle, and 2.1 s while the clean-up
suggestions were computed after it; clicks felt ignored.

``WINDOW`` is closed by the GUI while its event loop is handling something and opened when the loop is
about to wait for more; workers call ``give_way()`` at regular steps (once per folder, say), which
waits while it is closed. The wait is capped (``PAUSE_LIMIT``) so that nothing can hang on it, and the
thread that closed the gate never waits at it, so code run by the window itself is never held up.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Iterator, Sequence
from itertools import islice
from typing import TypeVar

from je_file_tree.core.node import PACE_EVERY

_Entry = TypeVar("_Entry")

PAUSE_LIMIT = 0.05  # s: the longest one give_way() waits; past it the worker takes one more step


class Gate:
    """Open: workers run freely. Closed: every thread but the one that closed it waits at ``give_way``."""

    def __init__(self) -> None:
        self._open = threading.Event()
        self._open.set()
        self._closer: int | None = None

    @property
    def is_open(self) -> bool:
        """Whether workers run freely."""
        return self._open.is_set()

    def close(self) -> None:
        """Make other threads wait at ``give_way`` (called by the window's thread when it gets busy)."""
        self._closer = threading.get_ident()
        self._open.clear()

    def open(self) -> None:
        """Let the workers run (the window is idle, or about to wait for a worker to end)."""
        self._open.set()

    def give_way(self) -> None:
        """Wait while the gate is closed, at most ``PAUSE_LIMIT``; at once when open or on the closing thread."""
        if self._open.is_set() or threading.get_ident() == self._closer:
            return
        self._open.wait(PAUSE_LIMIT)


WINDOW = Gate()  # the gate the window drives; background work in the core waits at it


def give_way() -> None:
    """A step of background work: let the window go first while it is busy (see ``WINDOW``)."""
    WINDOW.give_way()


class TaskControl(threading.Event):
    """Ordinary cancellation event. Pause only at explicit boundaries outside locks and subprocess deadlines."""

    def __init__(self) -> None:
        super().__init__()
        self._started = time.monotonic()
        self._paused: float | None = None
        self._delay = 0.0

    @property
    def paused(self) -> bool:
        """Read or toggle from the owning thread."""
        return self._paused is not None and not self.is_set()

    def toggle(self) -> None:
        """Resume or pause a running operation without resetting cancellation."""
        if not self.is_set():
            now = time.monotonic()
            if self._paused is None:
                self._paused = now
            else:
                self._delay += now - self._paused
                self._paused = None

    @property
    def elapsed(self) -> float:
        """Seconds of active time, excluding pauses."""
        return max(.001, (self._paused or time.monotonic()) - self._started - self._delay)

    def checkpoint(self) -> None:
        """Worker only. Cancellation wakes every parked reader immediately."""
        while self._paused is not None and not self.wait(.05):
            pass


def stopped(cancel: threading.Event | None) -> bool:
    """Park only a pausable worker at explicit checkpoints. Signal polling itself never waits."""
    if isinstance(cancel, TaskControl):
        cancel.checkpoint()
    return cancel is not None and cancel.is_set()


def paced_entries(entries: Sequence[_Entry], cancel: threading.Event | None) -> Iterable[_Entry]:
    """Walk a sequence in bounded batches. Callers must discard results on cancellation.

    Most folders are smaller than a batch. Return those sequences directly so that
    pacing costs no extra per-entry work on the common path.
    """
    if cancel is not None and cancel.is_set():
        return ()
    if len(entries) <= PACE_EVERY:
        return entries
    return _batches(entries, cancel)


def _batches(entries: Sequence[_Entry], cancel: threading.Event | None) -> Iterator[_Entry]:
    stream = iter(entries)
    for offset in range(0, len(entries), PACE_EVERY):
        if offset:
            if cancel is not None and cancel.is_set():
                return
            give_way()
            if cancel is not None and cancel.is_set():
                return
        yield from islice(stream, PACE_EVERY)
