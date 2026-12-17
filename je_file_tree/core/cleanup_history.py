"""Aggregate retained actions without summing overlapping free-space observations."""

from __future__ import annotations

import csv
import os
from collections.abc import Sequence
from dataclasses import dataclass, field

from je_file_tree.core.export import _atomic_file, spreadsheet_text
from je_file_tree.core.operation_journal import BatchObservation, OperationRecord
from je_file_tree.core.pacing import give_way

PAGE_SIZE = 500


@dataclass(slots=True)
class ActionTotals:
    """Counts of retained outcomes, including losses of historical size information."""

    moved: int = 0
    logical_moved: int = 0
    missing_sizes: int = 0
    deleted: int = 0
    linked: int = 0
    compacted: int = 0
    restored: int = 0
    failed: int = 0
    skipped: int = 0
    unknown: int = 0

    def include(self, event: OperationRecord) -> None:
        """Count the latest status for a single operation exactly once."""
        status = event.outcome.status
        if status == "moved":
            self.moved += 1
            if event.logical is None:
                self.missing_sizes += 1
            else:
                self.logical_moved += event.logical
        elif status == "deleted":
            self.deleted += 1
        elif status == "linked":
            self.linked += 1
        elif status == "compacted":
            self.compacted += 1
        elif status == "restored":
            self.restored += 1
        elif status in ("failed", "partial"):
            self.failed += 1
        elif status == "skipped":
            self.skipped += 1
        elif status == "approved":
            self.unknown += 1


@dataclass(slots=True)
class BatchSummary:
    """A batch may cross midnight. Attribute each operation to its own UTC month."""

    latest: str
    totals: ActionTotals = field(default_factory=ActionTotals)
    observation: BatchObservation | None = None


@dataclass(slots=True)
class CleanupHistory:
    """Retained summary and a bounded page of individual records per UTC month."""

    total: ActionTotals = field(default_factory=ActionTotals)
    months: dict[str, ActionTotals] = field(default_factory=dict)
    batches: dict[str, BatchSummary] = field(default_factory=dict)
    pages: dict[str, list[OperationRecord]] = field(default_factory=dict)


def summarise_history(records: Sequence[OperationRecord]) -> CleanupHistory:
    """Summarise the journal's newest-first, de-duplicated events on its reader thread."""
    history = CleanupHistory()
    for i, row in enumerate(records):
        if i % 1000 == 0:
            give_way()
        month = row.timestamp[:7]
        if month not in history.months:
            history.months[month] = ActionTotals()
            history.pages[month] = []
        history.total.include(row)
        history.months[month].include(row)
        if len(history.pages[month]) < PAGE_SIZE:
            history.pages[month].append(row)
        if row.batch not in history.batches:
            history.batches[row.batch] = BatchSummary(row.timestamp)
        batch = history.batches[row.batch]
        batch.totals.include(row)
        if batch.observation is None:
            batch.observation = row.observation
    return history


def export_history(history: CleanupHistory, target: str | os.PathLike[str]) -> int:
    """Write retained, monthly and batch metrics atomically. No source paths are included."""
    with _atomic_file(target, encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(("scope", "utc", "batch", "moved", "trash_logical_bytes_known", "unknown_size_count",
                         "linked", "compacted", "deleted", "restored", "failed_or_partial", "skipped",
                         "unknown_outcome",
                         "reviewed_upper_bytes", "free_before_bytes", "free_after_bytes",
                         "observed_delta_including_other_activity_bytes"))

        def metrics(scope: str, utc: str, batch: str, totals: ActionTotals,
                    observation: BatchObservation | None = None) -> None:
            sample = observation or BatchObservation(None, None, None)
            writer.writerow((scope, utc, spreadsheet_text(batch), totals.moved, totals.logical_moved,
                             totals.missing_sizes, totals.linked, totals.compacted,
                             totals.deleted, totals.restored, totals.failed, totals.skipped,
                             totals.unknown, sample.estimate, sample.before, sample.after, sample.delta))

        metrics("retained", "", "", history.total)
        for month, totals in history.months.items():
            metrics("month", month, "", totals)
        for batch, summary in history.batches.items():
            metrics("batch", summary.latest, batch, summary.totals, summary.observation)
    return 1 + len(history.months) + len(history.batches)
