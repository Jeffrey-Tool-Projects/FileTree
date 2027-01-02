"""Owned cancellable report preparation/writing while the scanned tree stays under a modal view."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import threading

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialogButtonBox, QLabel, QPushButton, QVBoxLayout, QWidget

from je_file_tree.core.analysis import Summary
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.export import ReportTarget
from je_file_tree.core.inventory_page import prepare_inventory, write_inventory_page
from je_file_tree.core.report import ReportCancelledError, prepare_report, write_html
from je_file_tree.core.report_page import prepare_tree, write_page
from je_file_tree.gui.charts import ChartStack
from je_file_tree.gui.dialog_cards import stack_widgets
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.report_export import capture_report_charts, encode_charts
from je_file_tree.gui.scan_worker import ScanOutcome, wait_for
from je_file_tree.gui.worker_lifecycle import WorkerDialog
from je_file_tree.gui.window_fit import fit_window
from je_file_tree.report_files import inventory_labels, report_labels, write_xlsx


@dataclass(frozen=True, slots=True)
class ReportOptions:
    """Current window settings and output guard captured when the user selects an export."""

    check_target: Callable[[], ReportTarget | None] | None = None
    policy: CleanupPolicy | None = None


@dataclass(frozen=True, slots=True)
class ReportJob:
    """GUI-captured labels/images plus a stable modal scan scope for the worker."""

    outcome: ScanOutcome
    kind: str
    target: str
    labels: dict[str, str]
    charts: list[tuple[str, QImage]]
    options: ReportOptions


class ReportWorker(QThread):
    """Prepare immutable scalar tables, then encode/write without GUI/model calls."""

    saved = Signal(int)
    failed = Signal(str)
    canceled = Signal()

    def __init__(self, job: ReportJob, parent: QWidget) -> None:
        super().__init__(parent)
        self.job, self.cancel = job, threading.Event()

    def run(self) -> None:
        """Report success only after atomic replacement; cancellation preserves previous targets."""
        check = self.job.options.check_target
        try:
            checked = check() if check is not None else None
            count = self._save(checked or self.job.target)
        except ReportCancelledError:
            self.canceled.emit()
            return
        except (OSError, ValueError) as error:
            self.failed.emit(str(error))
            return
        self.saved.emit(count)

    def _save(self, target: ReportTarget | str) -> int:
        job, outcome = self.job, self.job.outcome
        root = outcome.result.root
        if job.kind == "inventory":
            coverage = outcome.capacity.coverage if outcome.capacity is not None else None
            page = prepare_inventory(root, policy=job.options.policy, coverage=coverage,
                                     stopped=outcome.partial, cancel=self.cancel)
            return write_inventory_page(page, job.labels, target, cancel=self.cancel)
        summary = Summary(outcome.largest, outcome.extensions, outcome.ages, outcome.now)
        report = prepare_report(root, summary, job.labels, partial=outcome.partial, cancel=self.cancel)
        if job.kind == "html":
            return write_html(report, encode_charts(job.charts, self.cancel), target, cancel=self.cancel)
        if job.kind == "page":
            tree = prepare_tree(root, cancel=self.cancel)
            return write_page(report, tree, job.labels, target, cancel=self.cancel)
        return write_xlsx(report, target, cancel=self.cancel)


class ReportDialog(WorkerDialog):
    """Own the worker and keep scan mutations unavailable until preparation/export completes."""

    def __init__(self, outcome: ScanOutcome, kind: str, target: str, unit: str, charts: ChartStack,
                 parent: QWidget | None = None, *, options: ReportOptions = ReportOptions()) -> None:
        super().__init__(parent)
        if kind not in ("html", "page", "xlsx", "inventory"):
            raise ValueError("Unsupported report kind")
        self.setWindowTitle(tr("inv_title" if kind == "inventory" else "report_title"))
        fit_window(self, 600, 200)
        self._closed = False
        self.saved = False
        self.status = QLabel(tr("export_running", path=target))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.stop_button = QPushButton(tr("action_stop"))
        self.stop_button.clicked.connect(self.stop)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        stack_widgets(layout, (self.status, self.stop_button, close))
        images = capture_report_charts(outcome.result.root, charts, unit, outcome.now) if kind == "html" else []
        texts = inventory_labels if kind == "inventory" else report_labels
        labels = texts(current_language(), tr)
        self.worker = ReportWorker(ReportJob(outcome, kind, target, labels, images, options), self)
        message = "inv_saved" if kind == "inventory" else "export_done"
        self.worker.saved.connect(lambda count: self._finished(tr(message, count=count, path=target), True))
        self.worker.failed.connect(lambda reason: self._finished(tr("export_failed", reason=reason)))
        self.worker.canceled.connect(lambda: self._finished(tr("scan_cancelled")))
        self.worker.start()

    def _finished(self, message: str, saved: bool = False) -> None:
        if not self._closed:
            self.saved = saved
            self.status.setText(message)
            self.stop_button.setEnabled(False)

    def stop(self) -> None:
        """Ask the owned writer to stop before replacing the destination."""
        self.worker.cancel.set()
        self.stop_button.setEnabled(False)

    def shutdown(self, *, wait: bool = True) -> None:
        """Cancel and join before destroying the modal view, rejecting late replies."""
        self._closed = True
        self.worker.cancel.set()
        if wait:
            wait_for(self.worker)

    def done(self, result: int) -> None:
        """Qt: finish after preparation/writing has stopped."""
        if self.defer_done(result):
            return
        self.shutdown()
        super().done(result)
