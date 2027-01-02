"""Joinable OS capacity reads and gentle scheduled history scans, with no source mutations."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import logging
import stat
import threading
import time

from PySide6.QtCore import QObject, QStorageInfo, QThread

from je_file_tree.core.automation import Automation
from je_file_tree.core.automation_conditions import waiting_reason
from je_file_tree.core.background import CapacityObservation, MAX_VOLUMES, MonitorConfig, ScanAttempt
from je_file_tree.core.capacity_events import Finding, cleanup_batches, findings
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.disks import PhysicalDisk, physical_disks
from je_file_tree.core.operation_journal import OperationJournal
from je_file_tree.core.folder_budgets import BudgetBatch, BudgetTicket, observe_budgets
from je_file_tree.core.forecast import Forecast, ForecastStore, Sample, forecast
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.history import HistoryCancelledError, HistoryEntry, ScanHistory, load_history, load_recurring
from je_file_tree.core.recurring import (
    ProposalCancelledError, ProposalContext, RecurringProposal, policy_version, prepare,
)
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.scanner import ScanCancelledError, ScanOptions, ScanResult, scan
from je_file_tree.core.snapshot import stat_snapshot, unpack_snapshot
from je_file_tree.gui.background_settings import volume_token
from je_file_tree.gui.forecast import volume_identity
from je_file_tree.gui.recent_actions import journal_folder


_LOG = logging.getLogger(__name__)

class ConditionsWorker(QThread):
    """Check opt-in OS conditions separately so capacity queries cannot hold up scan pauses."""

    def __init__(self, plans: tuple[MonitorConfig, ...], parent: QObject) -> None:
        super().__init__(parent)
        self.plans = plans
        self.ready: MonitorConfig | None = None
        self.reason = "automation_probe_failed"

    def run(self) -> None:
        """An unconfirmed condition never starts background work."""
        for plan in self.plans:
            if self.isInterruptionRequested():
                return
            reason = waiting_reason(plan.automation)
            if not reason:
                self.ready, self.reason = plan, ""
                return
            self.reason = reason


class CapacityWorker(QThread):
    """Copy bounded OS capacity on the worker; never query bins or traverse scanned sources."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()
        self.mounted: tuple[tuple[str, str], ...] = ()
        self.rows: tuple[CapacityObservation, ...] = ()
        self.error = ""
        # Set by the owner while forecast recording is on: the same store Drive overview records into.
        self.store: ForecastStore | None = None
        self.clock = time.time
        self.forecasts: dict[str, Forecast] = {}  # mounted root -> forecast, when ``store`` is set
        self._samples: list[tuple[str, str, Sample]] = []

    def run(self) -> None:
        """Keep unavailable capacity unknown and retain errors until the owner joins."""
        rows, mounted = [], []
        try:
            for storage in QStorageInfo.mountedVolumes():
                if self.cancel.is_set():
                    return
                storage.refresh()
                if not storage.isValid() or not storage.isReady():
                    continue
                if len(mounted) >= MAX_VOLUMES:
                    raise ValueError("Too many mounted background capacity scopes")
                root, token = storage.rootPath(), volume_token(storage)
                mounted.append((root, token))
                if storage.bytesTotal() <= 0:
                    continue
                available = storage.bytesAvailable()
                # A disc image is read-only and full, and nothing can be written to it anyway. The macOS system
                # volume is read-only too, but reports the free space of its container: that one counts.
                if storage.isReadOnly() and available <= 0:
                    continue
                rows.append(CapacityObservation(root, storage.bytesTotal(),
                                                available if available >= 0 else None, token))
                self._sample(storage, root)
            if not self.cancel.is_set():
                self.mounted = tuple(mounted)
                self.rows = tuple(rows)
                self.forecasts = self._forecast()
        except Exception as error:  # noqa: BLE001 - a failed Qt worker must not publish an empty poll
            self.error = str(error) or type(error).__name__


    def _sample(self, storage: QStorageInfo, root: str) -> None:
        if self.store is not None and storage.bytesFree() >= 0:
            filesystem = bytes(storage.fileSystemType()).decode("utf-8", "replace")
            used = storage.bytesTotal() - storage.bytesFree()
            self._samples.append((root, volume_identity(storage, root, filesystem),
                                  Sample(self.clock(), used, storage.bytesTotal())))

    def _forecast(self) -> dict[str, Forecast]:
        """Record this poll (the store keeps at most one sample every few hours) and forecast each volume."""
        if self.store is None or not self._samples:
            return {}
        outcome = self.store.record((key, sample) for _root, key, sample in self._samples)
        now = self.clock()
        return {root: forecast((*outcome.volumes.get(key, ()), sample), now) for root, key, sample in self._samples}


class HealthWorker(QThread):
    """Read the physical disks' OS-reported health off the GUI thread; never writes anything (#313)."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.cancel = threading.Event()
        self.disks: tuple[PhysicalDisk, ...] = ()
        self.problem = ""

    def run(self) -> None:
        """Keep an unavailable survey as a problem, not as healthy disks."""
        try:
            survey = physical_disks(cancel=self.cancel)
        except Exception as error:  # noqa: BLE001 - a failed survey must not look like healthy disks
            self.problem = str(error) or type(error).__name__
            return
        if survey is not None and not self.cancel.is_set():
            self.disks, self.problem = survey.disks, survey.problem or ""


class ScheduledWorker(QThread):
    """Scan one explicitly selected root gently and save ordinary bounded local history."""

    def __init__(self, root: str, options: ScanOptions, history: ScanHistory, parent: QObject, *,
                 proposal_context: tuple[ScanAttempt, int] | None = None, policy: CleanupPolicy | None = None,
                 budget_ticket: BudgetTicket | None = None) -> None:
        super().__init__(parent)
        self.root, self.history = root, history
        self.options = replace(options, gentle=True, workers=1)
        self.cancel = threading.Event()
        self.schedule = Automation()
        self.pause = threading.Event()
        self.result: ScanResult | None = None
        self.entry: HistoryEntry | None = None
        self.previous: HistoryEntry | None = None
        self.state, self.error = "claimed", ""
        self.proposal_context, self.policy = proposal_context, policy or CleanupPolicy()
        self.proposal: RecurringProposal | None = None
        self.proposal_error = ""
        self.findings: list[Finding] = []
        self.budget_ticket = budget_ticket
        self.budget_batch: BudgetBatch | None = None

    def run(self) -> None:
        """Retain canceled partial results/errors; only an actual saved history entry marks completion."""
        try:
            info = unpack_snapshot(stat_snapshot(read_path(self.root)))
            if info.is_link or info.attributes & 0x400 or not stat.S_ISDIR(info.mode):
                raise ValueError("Scheduled scan requires an ordinary selected directory")
            if not self.schedule.in_window(time.time()):
                self.state = "canceled"
                return
            if self.schedule.conditional:
                self.result = scan(self.root, options=self.options, cancel=self.cancel, pause=self.pause)
            else:
                self.result = scan(self.root, options=self.options, cancel=self.cancel)
            self._checkpoint()
            if self.proposal_context is not None:
                self._prepare_proposal()
            self._checkpoint()
            if self.budget_ticket is not None and self.budget_ticket.rules:
                coverage = coverage_of(self.result.root, cancel=self.cancel)
                if coverage is None:
                    raise HistoryCancelledError
                self.budget_batch = observe_budgets(self.result.root, coverage,
                                                    self.budget_ticket, time.time(), self.cancel)
                if self.budget_batch is None:
                    raise HistoryCancelledError
            self._checkpoint()
            self.entry = self.history.save(self.result.root, cancel=self.cancel, options=self.options,
                                           baseline=self.proposal.baseline if self.proposal is not None else None)
            self.state = "complete"
            self.findings = self._findings()
        except ScanCancelledError as error:
            self.result, self.state = error.partial, "canceled"
        except (HistoryCancelledError, ProposalCancelledError):
            self.state = "canceled"
        except (OSError, ValueError, RecursionError) as error:
            self.state, self.error = "failed", str(error)
        except Exception as error:  # noqa: BLE001 - terminal GUI boundary; the attempt must not stay "claimed"
            _LOG.exception("Unexpected scheduled scan failure")
            self.state, self.error = "failed", str(error) or type(error).__name__

    def _findings(self) -> list[Finding]:
        """Temp anomalies and post-clean-up regrowth for this root; a read problem only skips them."""
        try:
            read = self.history.read(self.root, limit=200, cancel=self.cancel)
            observations = [(datetime.fromisoformat(entry.saved), entry.size) for entry in read.entries]
            journal = OperationJournal(journal_folder()).recent(limit=2000)
            return findings(self.result.root, observations, cleanup_batches(journal.records))
        except (OSError, ValueError, HistoryCancelledError) as error:
            _LOG.info("Capacity findings skipped: %s", error)
            return []

    def _checkpoint(self) -> None:
        while self.pause.is_set() and not self.cancel.wait(0.1):
            if not self.schedule.in_window(time.time()):
                raise HistoryCancelledError
        if self.cancel.is_set() or not self.schedule.in_window(time.time()):
            raise HistoryCancelledError

    def _prepare_proposal(self) -> None:
        try:
            read = self.history.read(self.root, limit=1, cancel=self.cancel)
            if read.invalid:
                raise ValueError("Invalid history metadata; recurring comparison is unavailable")
            previous, saved = None, None
            if read.entries:
                entry = read.entries[-1]
                self.previous = entry
                previous = load_recurring(entry)
                if (previous is not None and previous.inventory_complete and not entry.incomplete
                        and previous.policy == policy_version(self.policy)):
                    saved = load_history(entry, cancel=self.cancel)
            attempt, interval = self.proposal_context
            context = ProposalContext(attempt, interval, time.time(), self.schedule)
            self.proposal = prepare(self.result.root, self.policy, context, previous=previous,
                                    saved=saved, cancel=self.cancel)
        except (OSError, ValueError, RecursionError) as error:
            self.proposal_error = str(error)
