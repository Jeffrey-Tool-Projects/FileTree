"""Coalesce edits to growth limits into one cancellable folder lookup at a time."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import threading

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from je_file_tree.core.compare import ComparisonCancelledError, SavedScan
from je_file_tree.core.coverage import Coverage
from je_file_tree.core.growth import GrowthCheck, GrowthRule, check_growth
from je_file_tree.core.growth_input import GrowthInputError, parse_limits
from je_file_tree.core.node import Node
from je_file_tree.gui.scan_worker import wait_for

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LiveTarget:
    """The live tree and the coverage recorded by that particular comparison."""

    root: Node
    coverage: Coverage
    interrupted: bool


@dataclass(frozen=True, slots=True)
class GrowthResult:
    """A complete draft. A saved pair also retains its reverse for the Swap command."""

    rules: tuple[GrowthRule, ...] = ()
    checks: tuple[GrowthCheck, ...] = ()
    reverse: tuple[GrowthCheck, ...] = ()


def evaluate(before: SavedScan, target: LiveTarget | SavedScan, draft: str | tuple[GrowthRule, ...], *,
             cancel: threading.Event | None = None) -> GrowthResult:
    """Validate larger drafts and calculate both saved directions off the GUI thread."""
    rules = tuple(parse_limits(draft, combined=before.root is None, cancel=cancel)) if isinstance(draft, str) else draft
    if isinstance(target, LiveTarget):
        checks = check_growth(before, target.root, rules, coverage=target.coverage,
                              interrupted=target.interrupted, cancel=cancel)
        return GrowthResult(rules, checks)
    return GrowthResult(rules, check_growth(before, target, rules, cancel=cancel),
                        check_growth(target, before, rules, cancel=cancel))


class _GrowthWorker(QThread):
    def __init__(self, before: SavedScan, target: LiveTarget | SavedScan,
                 rules: str | tuple[GrowthRule, ...], parent: QObject) -> None:
        super().__init__(parent)
        self._before, self._target, self._rules = before, target, rules
        self.cancel = threading.Event()
        self.result: GrowthResult | None = None
        self.invalid: GrowthInputError | None = None
        self.error = ""

    def run(self) -> None:
        """Look up only the requested branches. Never touch the file system or the widgets."""
        try:
            self.result = evaluate(self._before, self._target, self._rules, cancel=self.cancel)
        except ComparisonCancelledError:
            return
        except GrowthInputError as error:
            self.invalid = GrowthInputError(error.line, error.reason)
        except Exception as error:  # noqa: BLE001 - report the terminal worker error without leaving Apply enabled
            _LOG.exception("Unexpected growth check failure")
            self.error = str(error) or type(error).__name__


class GrowthLookup(QObject):
    """Keep only the latest draft. Ignore earlier results even when cancellation raced with completion."""

    ready = Signal(object)
    failed = Signal(str)
    invalid = Signal(object)

    def __init__(self, before: SavedScan, target: LiveTarget | SavedScan, parent: QObject) -> None:
        super().__init__(parent)
        self._before, self._target = before, target
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)
        self._current: _GrowthWorker | None = None
        self._pending: str | tuple[GrowthRule, ...] = ()

    def request(self, rules: str | tuple[GrowthRule, ...]) -> None:
        """Cancel before scheduling so a superseded reply can never enable Apply."""
        self.stop()
        self._pending = rules
        if rules:
            self._timer.start(160)

    def stop(self, *, wait: bool = False) -> None:
        """Forget pending edits and stop any lookup that is still touching the old tree."""
        self._timer.stop()
        self._pending = ()
        if self._current is not None:
            self._current.cancel.set()
            if wait:
                wait_for(self._current)

    @Slot()
    def _start(self) -> None:
        if not self._pending or self._current is not None:
            return
        worker = _GrowthWorker(self._before, self._target, self._pending, self)
        self._current, self._pending = worker, ()
        worker.finished.connect(self._finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    @Slot()
    def _finished(self) -> None:
        worker, self._current = self._current, None
        if worker is None:
            return
        if worker.cancel.is_set():
            if not self._timer.isActive():
                self._start()
        elif worker.result is not None:
            self.ready.emit(worker.result)
        elif worker.invalid is not None:
            self.invalid.emit(worker.invalid)
        else:
            self.failed.emit(worker.error)
