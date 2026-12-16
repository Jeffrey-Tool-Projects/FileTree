"""Bound concurrent tree inventories across tabs without blocking the Qt event loop."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from je_file_tree.core.memory_load import reader_limit


@dataclass(order=True, slots=True)
class _Request:
    priority: int
    sequence: int
    owner: object = field(default=None, compare=False)


class AnalysisQueue:
    """Cooperative admission for independent readers. Wait only from a worker thread."""

    def __init__(self, slots: int = 2) -> None:
        if slots < 1:
            raise ValueError(slots)
        self._limit = slots
        self._free = slots
        self._sequence = 0
        self._ready = threading.Condition()
        self._waiting: list[_Request] = []

    def resize(self, slots: int) -> None:
        """Admit at most ``slots`` readers from now on; readers already running keep their slot until they end."""
        if slots < 1:
            raise ValueError(slots)
        with self._ready:
            self._free += slots - self._limit
            self._limit = slots
            self._ready.notify_all()

    @property
    def counts(self) -> tuple[int, int, int]:
        """Admitted, maximum simultaneous and queued inventory jobs across all tabs."""
        with self._ready:
            return self._limit - self._free, self._limit, len(self._waiting)

    def set_priority(self, cancel: threading.Event, priority: int) -> bool:
        """Move a still-waiting request (identified by its cancel event) to ``priority``; False once admitted.

        Lower numbers are admitted first (0: the user asked, 1: automatic, 2: low). A running reader keeps
        its slot: priority never preempts work already admitted.
        """
        with self._ready:
            for ticket in self._waiting:
                if ticket.owner is cancel:
                    ticket.priority = priority
                    self._ready.notify_all()
                    return True
        return False

    @contextmanager
    def slot(self, cancel: threading.Event, *, interactive: bool = False) -> Iterator[bool]:
        """Prefer explicit actions over queued automatic work. Never preempt a running reader."""
        with self._ready:
            self._sequence += 1
            ticket = _Request(0 if interactive else 1, self._sequence, cancel)
            self._waiting.append(ticket)
        admitted = False
        due = 0.0
        limit = self._limit
        try:
            while not cancel.is_set():
                if self._limit > 1 and time.monotonic() >= due:
                    limit = reader_limit(self._limit, inventory=True)
                    due = time.monotonic() + 0.5
                with self._ready:
                    if self._limit - self._free < min(limit, self._limit) and min(self._waiting) is ticket:
                        if not cancel.is_set():
                            self._free -= 1
                            admitted = True
                        break
                    self._ready.wait(0.05)
        finally:
            with self._ready:
                self._waiting.remove(ticket)
                self._ready.notify_all()
        try:
            yield admitted
        finally:
            if admitted:
                with self._ready:
                    self._free += 1
                    self._ready.notify_all()


INVENTORIES = AnalysisQueue()
