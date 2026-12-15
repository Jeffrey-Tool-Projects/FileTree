"""Bound concurrent tree inventories across tabs without blocking the Qt event loop."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(order=True, slots=True)
class _Request:
    priority: int
    sequence: int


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

    @property
    def counts(self) -> tuple[int, int, int]:
        """Admitted, maximum simultaneous and queued inventory jobs across all tabs."""
        with self._ready:
            return self._limit - self._free, self._limit, len(self._waiting)

    @contextmanager
    def slot(self, cancel: threading.Event, *, interactive: bool = False) -> Iterator[bool]:
        """Prefer explicit actions over queued automatic work. Never preempt a running reader."""
        with self._ready:
            self._sequence += 1
            ticket = _Request(0 if interactive else 1, self._sequence)
            self._waiting.append(ticket)
            try:
                while not cancel.is_set() and (not self._free or min(self._waiting) is not ticket):
                    self._ready.wait(0.05)
                admitted = not cancel.is_set()
                if admitted:
                    self._free -= 1
            finally:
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
