"""Run a scan and its analysis on a background thread so the window stays responsive.

The worker hands the root out (``started``) before any folder is read, so the
window can show the tree while it fills in (see ``FolderTreeModel.live``).
"""

from __future__ import annotations

import threading
import time
import os
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import QAbstractEventDispatcher, QObject, QThread, Signal

from je_file_tree.core.capacity_events import temp_anomalies
from je_file_tree.core.scan_index import Changes, IndexConfig, open_index
from je_file_tree.gui.index_options import configured_index
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.core.analysis import (
    AgeStat, AnalysisCancelledError, CategoryStat, ExtensionStat, Summary, category_stats, summarise,
)
from je_file_tree.core.incremental_cleanup import CleanupAnalysis, analyse_cleanup
from je_file_tree.core.archive_comparison import match_archives
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.cleanup_risk import CleanupScope, PathDecisions, partition_matches
from je_file_tree.core.capacity import CapacityLedger, capacity_ledger
from je_file_tree.core.folder_budgets import BudgetBatch, BudgetTicket, observe_budgets
from je_file_tree.core.compare import ComparisonCancelledError, SavedScan, SavedScanError, compare, load_saved
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.growth import GrowthCheck, GrowthRule, check_growth
from je_file_tree.core.duplicate_folders import find_duplicate_folders
from je_file_tree.core.similar_folders import find_similar_folders
from je_file_tree.core.duplicates_compare import (
    ComparisonScope, DriveTotal, METADATA_MODES, different_extensions, drive_totals, metadata_matches,
)
from je_file_tree.core.duplicates import (
    DuplicateProgress, DuplicateResult, DuplicateSearchCancelledError, find_duplicates,
)
from je_file_tree.core.export import ReportInput
from je_file_tree.core.similar_media import find_similar_media
from je_file_tree.core.similar_photos import PhotoSearchCancelledError, SimilarPhotoResult
from je_file_tree.core.hard_links import plan_hard_links
from je_file_tree.core.node import Node
from je_file_tree.core.mounts import MountChangedError
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.history import HistoryCancelledError, ScanHistory
from je_file_tree.core.pacing import TaskControl, WINDOW
from je_file_tree.core.reopen import KeptScan
from je_file_tree.core.scan_paths import scan_folder_path
from je_file_tree.core.scanner import ScanCancelledError, ScanFocus, ScanOptions, ScanResult, scan
from je_file_tree.core.search import Query, search
from je_file_tree.gui.i18n import tr

LARGEST_FILES_LIMIT = 1000
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ScanOutcome:
    """A finished scan plus everything the result views show."""

    result: ScanResult
    largest: list[Node]
    extensions: list[ExtensionStat]
    categories: list[CategoryStat]
    ages: list[AgeStat]
    now: float
    partial: bool = False
    capacity: CapacityLedger | None = None
    chart_categories: list[CategoryStat] | None = None
    top_folders: tuple[Node, ...] | None = None
    budget_batch: BudgetBatch | None = None
    index_changes: Changes | None = None
    indexed: bool = False
    saved: float | None = None  # when a reopened result was first scanned (``core/reopen.py``)
    current: bool = True  # False for an earlier result shown while its folder is scanned again
    refreshed: int = 0  # folders read again to bring a reopened result up to date
    temp: tuple = ()  # ``capacity_events.TempAnomaly`` rows found when the scan was analysed


def pace_workers(connect: bool = True) -> None:
    """Close ``core.pacing.WINDOW`` while this thread's event loop handles something, open it while it waits.

    Called once by ``app.main`` (``connect=False`` undoes it, for tests). The workers then pause at their
    ``give_way()`` steps whenever the window has work to do, so clicks and painting are not held up.
    """
    dispatcher = QAbstractEventDispatcher.instance()
    if dispatcher is None:
        return
    if connect:
        dispatcher.awake.connect(WINDOW.close)
        dispatcher.aboutToBlock.connect(WINDOW.open)
    else:
        dispatcher.awake.disconnect(WINDOW.close)
        dispatcher.aboutToBlock.disconnect(WINDOW.open)
        WINDOW.open()


def wait_for(worker: QThread) -> None:
    """Block until ``worker`` has ended, the workers' gate open meanwhile so that they finish at full speed."""
    WINDOW.open()
    worker.wait()


def analyse(result: ScanResult, *, partial: bool = False) -> ScanOutcome:
    """Compute the largest files and the per-type and per-age totals of a scan (``partial`` when it was stopped)."""
    summary = summarise(result.root, LARGEST_FILES_LIMIT)
    return ScanOutcome(result, summary.largest, summary.extensions, category_stats(summary.extensions),
                       summary.ages, summary.now, partial, capacity_ledger(result.root, partial=partial),
                       summary.counted_categories, summary.top_folders, temp=tuple(temp_anomalies(result.root)))


class AnalyseWorker(QThread):
    """Recompute tree totals; emit ``done(Summary)`` unless canceled, retaining ownership until joined."""

    done = Signal(object)
    capacity_ready = Signal(object)

    def __init__(self, root: Node, parent: QObject | None = None, *, partial: bool = False,
                 with_capacity: bool = False) -> None:
        super().__init__(parent)
        self._root = root
        self._partial = partial
        self._with_capacity = with_capacity
        self._cancel = threading.Event()

    def stop(self) -> None:
        """Cancel summary passes and suppress replies; an active native capacity query still finishes."""
        self._cancel.set()

    def run(self) -> None:
        """Thread body."""
        try:
            summary: Summary = summarise(self._root, LARGEST_FILES_LIMIT, cancel=self._cancel)
        except AnalysisCancelledError:
            return
        if self._cancel.is_set():
            return
        if self._with_capacity:
            capacity = capacity_ledger(self._root, partial=self._partial)
            if not self._cancel.is_set():
                self.capacity_ready.emit(capacity)
        if not self._cancel.is_set():
            self.done.emit(summary)


class CountWorker(QThread):
    """Plan counted hard-link totals for a whole tree after a branch rescan; emit ``ready(HardLinkPlan)``.

    Reads the tree only; the window applies the plan (``ResultsView.apply_counted``) if the tree is
    still the one planned, then summarises it. A folder rescan of a counted scan used to read the whole
    root again because a name inside the folder can share its data with one outside it.
    """

    ready = Signal(object)

    def __init__(self, root: Node, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._cancel = threading.Event()

    def stop(self) -> None:
        """Give up the plan; ``ready`` is then not emitted."""
        self._cancel.set()

    def run(self) -> None:
        """Thread body."""
        plan = plan_hard_links(self._root, cancel=self._cancel)
        if plan is not None and not self._cancel.is_set():
            self.ready.emit(plan)


class SearchWorker(QThread):
    """Searches a tree by name off the GUI thread; emits ``found(SearchResult)`` unless stopped first."""

    found = Signal(object)

    def __init__(self, root: Node, query: Query | str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._query = query
        self._cancel = threading.Event()

    def stop(self) -> None:
        """Ask the search to give up (it checks once per folder); ``found`` is then not emitted."""
        self._cancel.set()

    def run(self) -> None:
        """Thread body."""
        result = search(self._root, self._query, LARGEST_FILES_LIMIT, self._cancel, capture=True)
        if result is not None:
            self.found.emit(result)


class ExportWorker(QThread):
    """Writes an export off the GUI thread: ``done(rows written)``, or ``failed(reason)`` when the file cannot be saved.

    The folder tree of 86,000 folders took 1.3 s to write as JSON (measured 2026-09-26), long enough to freeze
    the window.
    """

    done = Signal(int)
    failed = Signal(str)

    def __init__(self, write: Callable[[], int], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._write = write

    def run(self) -> None:
        """Thread body."""
        try:
            count = self._write()
        except (OSError, ValueError) as error:
            self.failed.emit(getattr(error, "strerror", None) or str(error))
            return
        self.done.emit(count)


class CleanupWorker(QThread):
    """Looks for clean-up suggestions off the GUI thread; emits ``done(list[CleanupGroup])`` unless stopped."""

    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, root: Node, parent: QObject | None = None, *, policy: CleanupPolicy | None = None,
                 previous: CleanupAnalysis | None = None, changed: tuple[Node, ...] | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._previous, self._changed = previous, changed
        self.created = time.monotonic()
        self.queued = True
        self.interactive = False
        self.analysis: CleanupAnalysis | None = None
        self.scope: CleanupScope | None = None
        self.decisions: PathDecisions | None = None
        self._policy = policy
        self.control = self._cancel = TaskControl()
        self.indexed = 0

    def _indexed(self, count: int) -> None:
        self.indexed = count
        self.control.checkpoint()

    def stop(self) -> None:
        """Ask the search to give up (checked once per folder); ``done`` is then not emitted."""
        self._cancel.set()

    def run(self) -> None:
        """Thread body."""
        with INVENTORIES.slot(self._cancel, interactive=self.interactive) as admitted:
            if not admitted:
                return
            self.queued = False
            try:
                self.analysis = analyse_cleanup(self._root, self._policy, self._cancel,
                                                previous=self._previous, changed=self._changed, progress=self._indexed)
                if self.analysis is not None:
                    self.scope = partition_matches(self.analysis.groups, self._cancel, previous=self.decisions)
            except Exception as error:  # noqa: BLE001 - retire the failed generation and report it to the panel
                _LOG.exception("Cleanup analysis failed")
                self.failed.emit(str(error) or type(error).__name__)
                return
        if self.analysis is not None and self.scope is not None:
            self.done.emit(self.scope.candidates, self.analysis.coverage)


@dataclass(frozen=True, slots=True)
class ChangeOptions:
    """Display settings and whole-folder limits captured together at comparison start."""

    max_depth: int | None = None
    breakdown: bool = False
    limits: tuple[GrowthRule, ...] = ()


class CompareWorker(QThread):
    """Reads a saved scan (given ``file``) or takes one (``saved``) and compares the tree with it.

    Emits ``done(SavedScan, list[FolderChange])``, or ``failed(reason)`` when the file is not a saved scan.
    """

    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, root: Node, *, saved: SavedScan | None = None, file: str | None = None,
                 interrupted: bool = False, scope: ChangeOptions = ChangeOptions(),
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._saved = saved
        self._file = file
        self._interrupted = interrupted
        self._scope = scope
        self.coverage: Coverage | None = None
        self.checks: tuple[GrowthCheck, ...] = ()
        self.live_partial = self.incomplete = interrupted
        self.source: ReportInput | None = None
        self.cancel = threading.Event()

    def run(self) -> None:
        """Thread body."""
        try:
            if self.cancel.is_set():
                return
            saved = self._saved
            if saved is None:
                file = self._file or ""
                info = os.stat(file)
                self.source = ReportInput(os.path.realpath(file), info)
                saved = load_saved(file, cancel=self.cancel, expected=info)
            coverage = coverage_of(self._root, cancel=self.cancel)
            if coverage is None:
                return
            self.coverage = coverage
            self.live_partial = self._interrupted or not coverage.complete or bool(coverage.unsafe)
            self.incomplete = self.live_partial or saved.partial
            if self._scope.limits:
                self.checks = check_growth(saved, self._root, self._scope.limits, coverage=coverage,
                                           interrupted=self._interrupted, cancel=self.cancel)
            changes = compare(self._root, saved, coverage=coverage, interrupted=self._interrupted, cancel=self.cancel,
                              max_depth=self._scope.max_depth, breakdown=self._scope.breakdown)
        except ComparisonCancelledError:
            return
        except (OSError, SavedScanError) as error:
            if not self.cancel.is_set():
                self.failed.emit(str(error))
            return
        except Exception as error:  # noqa: BLE001 - terminal GUI boundary; the panel must not stay busy
            _LOG.exception("Unexpected comparison failure")
            self.failed.emit(str(error) or type(error).__name__)
            return
        if not self.cancel.is_set():
            self.done.emit(saved, changes)


class DuplicatesWorker(QThread):
    """Looks for duplicate files off the GUI thread: ``progressed``, then ``succeeded``, ``cancelled`` or ``failed``."""

    progressed = Signal(object)
    succeeded = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    PROGRESS_INTERVAL = 0.1  # seconds between two progress signals

    def __init__(self, root: Node, min_size: int, parent: QObject | None = None,
                 *, heuristic: str = "", distance: int = 4, scope: ComparisonScope | None = None) -> None:
        super().__init__(parent)
        self._root = root
        self._min_size = min_size
        self.control = self._cancel = TaskControl()
        self._lock = threading.Lock()
        self._last_report = 0.0
        self.index_config = configured_index(parent)
        self.drive_totals: tuple[DriveTotal, ...] = ()
        self._heuristic, self._distance, self._scope = heuristic, distance, scope or ComparisonScope()

    def stop(self) -> None:
        """Ask the search to give up; ``cancelled`` follows."""
        self._cancel.set()

    def run(self) -> None:
        """Thread body."""
        try:
            root = self._scope.search_root(self._root)
            result = self._scope.filter(self._search(root))
            if self._scope.location == "different_drives" and isinstance(result, DuplicateResult):
                self.drive_totals = drive_totals(result.groups, self._cancel)
        except (DuplicateSearchCancelledError, PhotoSearchCancelledError):
            self.cancelled.emit()
            return
        except Exception as error:  # noqa: BLE001 - terminal GUI boundary; the panel must not stay busy
            _LOG.exception("Unexpected duplicate search failure")
            self.failed.emit(str(error) or type(error).__name__)
            return
        self.succeeded.emit(result)

    def _search(self, root: Node):
        def progress(read, skipped):
            self._report((read, skipped))

        if self._heuristic in ("", "other_suffix", "layout", "near_folders"):
            return self._verified_or_folders(root)
        if self._heuristic == "archives":
            return match_archives(root, self._min_size, self._cancel, progress)
        if self._heuristic in METADATA_MODES:
            return metadata_matches(root, self._heuristic, self._min_size, self._cancel, progress)
        return self._search_media(root, progress)

    def _search_media(self, root: Node, progress) -> SimilarPhotoResult:
        if self._heuristic in ("documents", "structure"):
            from je_file_tree.core.similar_documents import similar_documents  # noqa: PLC0415

            mode = "text" if self._heuristic == "documents" else "structure"
            return similar_documents(root, mode, self._min_size, self._distance, self._cancel, progress)
        if self._heuristic == "audio":
            from je_file_tree.duplicate_audio import similar_audio  # noqa: PLC0415 - lazy decoder

            return similar_audio(root, self._min_size, self._distance, self._cancel, progress)
        if self._heuristic in ("photos", "variants", "bursts"):
            from je_file_tree.photo_reader import find_similar_photos  # noqa: PLC0415 - lazy image decoder

            return find_similar_photos(root, min_size=self._min_size, distance=self._distance,
                                       cancel=self._cancel, progress=progress,
                                       **({self._heuristic: True} if self._heuristic != "photos" else {}))
        if self._heuristic == "media":
            return find_similar_media(root, min_size=self._min_size, seconds=self._distance,
                                      cancel=self._cancel, progress=progress)
        if self._heuristic == "frames":
            from je_file_tree.duplicate_frame_search import similar_frames  # noqa: PLC0415 - lazy decoder

            return similar_frames(root, self._min_size, self._distance, self._cancel, progress)
        raise ValueError("Unknown duplicate search")

    def _verified_or_folders(self, root: Node) -> DuplicateResult:
        if self._heuristic == "near_folders":
            return find_similar_folders(root, self._scope, self._cancel)
        if self._heuristic == "layout":
            matches = find_duplicate_folders(root, [], cancel=self._cancel, layout_only=True)
            if matches is None:
                raise DuplicateSearchCancelledError
            return DuplicateResult([], 0, 0, 0, matches)
        with open_index(self.index_config) as index:
            result = find_duplicates(root, min_size=self._min_size, progress=self._report, cancel=self._cancel,
                                     index=index)
        if self._heuristic == "other_suffix":
            return replace(result, groups=[g for g in result.groups if different_extensions(g.files)], folders=[])
        return result

    def _report(self, progress: DuplicateProgress | tuple[int, int]) -> None:
        """Called from the reading threads: passes on at most one progress per ``PROGRESS_INTERVAL``."""
        self.control.checkpoint()
        now = time.monotonic()
        with self._lock:
            if now - self._last_report < self.PROGRESS_INTERVAL:
                return
            self._last_report = now
        self.progressed.emit(progress)


class ScanWorker(QThread):
    """Scans one folder: ``started(root)`` first, ``progressed`` while running, then exactly one end signal.

    The end signals are ``succeeded(ScanOutcome)``, ``failed(str)`` (the folder
    could not be opened at all) and ``cancelled(ScanOutcome | None)``, which
    carries what was read before the stop.
    """

    started = Signal(object)
    progressed = Signal(object)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal(object)
    analysing = Signal()
    history_failed = Signal(str)
    index_preview = Signal(object)
    older = Signal(object)  # an earlier ``ScanOutcome`` to show until this scan ends

    def __init__(self, path: str | tuple[str, ...], options: ScanOptions, parent: QObject | None = None, *,
                 history: ScanHistory | None = None, budget_ticket: BudgetTicket | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self._options = options
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._scanning = True
        self.focus = ScanFocus()
        self._history = history
        self._budget_ticket = budget_ticket
        self.index_config: IndexConfig | None = None
        self.kept_scan: KeptScan | None = None

    def cancel(self) -> None:
        """Ask the scan to stop; ``cancelled`` follows shortly."""
        self._cancel.set()
        self._pause.clear()

    def set_paused(self, paused: bool) -> bool:
        """Pause taking new folders; return false after scanning ends or cancellation begins."""
        if not self._scanning or self._cancel.is_set():
            return False
        self._pause.set() if paused else self._pause.clear()
        return True

    def _analyse(self, result: ScanResult, *, partial: bool = False) -> ScanOutcome:
        self._scanning = False
        self.analysing.emit()
        return analyse(result, partial=partial)

    def run(self) -> None:
        """Thread body: scan, analyse, report."""
        try:
            self._run_scan()
        except MountChangedError:
            self.failed.emit(tr("scan_mount_changed"))
        except (OSError, ValueError) as error:
            self.failed.emit(getattr(error, "strerror", None) or str(error))
        except Exception as error:  # noqa: BLE001 - terminal GUI boundary; retain diagnostics and signal failure
            _LOG.exception("Unexpected scan or analysis failure")
            self.failed.emit(str(error) or type(error).__name__)

    def _run_scan(self) -> None:
        try:
            if not self._validate_path():
                return
            if self.index_config and isinstance(self.path, str):
                with open_index(self.index_config) as index:
                    if index and (preview := index.preview(os.path.abspath(self.path))):
                        self.index_preview.emit(preview)
            if self._reopened():
                return
            scanning = scan_roots if isinstance(self.path, tuple) else scan
            result = scanning(self.path, options=self._options, progress=self.progressed.emit,
                              cancel=self._cancel, on_root=self.started.emit, pause=self._pause, focus=self.focus)
        except ScanCancelledError as stopped:
            self.cancelled.emit(self._analyse(stopped.partial, partial=True) if stopped.partial else None)
            return
        if self._cancel.is_set():
            self.cancelled.emit(self._analyse(result, partial=True))
            return
        self._publish(self._analyse(result))

    def _reopened(self) -> bool:
        """Publish the saved result brought up to date, or show an earlier one; whether no scan is needed."""
        if self.kept_scan is None:
            return False
        started = time.monotonic()
        again = self.kept_scan.open(self._cancel, self._pause)
        if again is not None and again.current:
            again.result.elapsed = time.monotonic() - started
            self._publish(replace(self._analyse(again.result), saved=again.saved, refreshed=again.folders))
            return True
        if again is not None:
            self.older.emit(replace(analyse(again.result), saved=again.saved, current=False))
        self.kept_scan.begin()
        return False

    def _publish(self, outcome: ScanOutcome) -> None:
        """Budgets, history, index and the saved result of a complete scan, then ``succeeded``."""
        result = outcome.result
        if self._budget_ticket is not None and self._budget_ticket.rules and outcome.capacity is not None:
            batch = observe_budgets(result.root, outcome.capacity.coverage,
                                    self._budget_ticket, outcome.capacity.measured_at, self._cancel)
            if batch is None:
                self.cancelled.emit(replace(outcome, partial=True))
                return
            outcome = replace(outcome, budget_batch=batch)
        if not self._save_history(outcome):
            self.cancelled.emit(analyse(result, partial=True))
            return
        if self.index_config and isinstance(self.path, str) and not result.errors and not outcome.partial:
            with open_index(self.index_config) as index:
                if index:
                    options = self._options
                    scope = repr((options.include_hidden, options.exclude, options.count_hard_links)).encode()
                    changes = index.publish(result.root, self._cancel, scope)
                    if self._cancel.is_set():
                        self.cancelled.emit(replace(outcome, partial=True))
                        return
                    outcome = replace(outcome, index_changes=changes, indexed=index.published)
        kept = self.kept_scan.keep(result, self._cancel) if self.kept_scan is not None else None
        self.succeeded.emit(outcome)
        if kept is not None and self.kept_scan is not None:
            self.kept_scan.publish(kept)  # from its own copy: the window may change the tree by now

    def _validate_path(self) -> bool:
        if not isinstance(self.path, str):
            return True
        valid = os.path.isdir(scan_folder_path(self.path))
        if self._cancel.is_set():
            self.cancelled.emit(None)
            return False
        if not valid:
            self.failed.emit(tr("not_a_folder", path=self.path))
        return valid

    def _save_history(self, outcome: ScanOutcome) -> bool:
        if self._cancel.is_set():
            return False
        if self._history is not None:
            try:
                root = outcome.result.root
                roots = root.children if root.path is None else (root,)
                surveyed = outcome.capacity.coverage if outcome.capacity is not None and root.path is not None else None
                for source in roots:
                    if source.snapshot is not None:
                        self._history.save(source, cancel=self._cancel, options=self._options, coverage=surveyed)
            except HistoryCancelledError:
                return False
            except (OSError, ValueError, UnicodeError, RecursionError) as error:
                self.history_failed.emit(str(error))
                return not self._cancel.is_set()
            return True  # Once published, a complete saved scan and its outcome stay complete.
        return not self._cancel.is_set()
