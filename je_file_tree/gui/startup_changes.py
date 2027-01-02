"""Open the saved comparison directly from two local snapshots and an optional growth file."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
import logging
import threading

from PySide6.QtCore import QEventLoop, QThread, Qt
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from je_file_tree.core.compare import ComparisonCancelledError
from je_file_tree.core.export import ReportInput
from je_file_tree.core.growth_input import GrowthFileError, GrowthInputError, read_limits
from je_file_tree.core.scan_overview import (
    ImportedScan, configured_input_root, import_scan, select_import, unique_label,
)
from je_file_tree.gui.growth_files import LoadedLimits, LoadLimits, evaluate_file
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.scan_overview import local_argument, startup_files
from je_file_tree.gui.scan_worker import wait_for
from je_file_tree.gui.text_size import WindowTextSize

_LOG = logging.getLogger(__name__)
_OPEN = "--open-changes"
_LIMITS = "--growth-file"
_AFTER_SCANS = 3


@dataclass(frozen=True, slots=True)
class ChangeLaunch:
    """Ordered local inputs. No file has been opened or statted yet."""

    before: str
    after: str
    limits: str | None = None


def _limit_name(words: list[str]) -> str:
    match words:
        case [option] if option.startswith(_LIMITS + "="):
            return option.partition("=")[2]
        case [option, name] if option == _LIMITS:
            return name
        case _:
            raise ValueError("Expected a single growth file")


def startup_changes(arguments: Sequence[str]) -> ChangeLaunch | None:
    """Claim malformed direct comparisons too, so no input can become a workspace scan."""
    if not any(arg.partition("=")[0] in (_OPEN, _LIMITS) for arg in arguments):
        return None
    words = [arg for arg in arguments if arg != "--portable"]
    if words[0] != _OPEN or len(words) < _AFTER_SCANS:
        raise ValueError("Expected two saved scans")
    pair = startup_files(["--open-scans", *words[1:_AFTER_SCANS]])
    if not pair:
        raise ValueError("Expected two local JSON files")
    limit = None
    if extra := words[_AFTER_SCANS:]:
        limit = local_argument(_limit_name(extra))
        if limit is None:
            raise ValueError("Expected a local limits file")
    return ChangeLaunch(*pair, limit)


class _PairReader(QThread):
    """Select both snapshots before reading them and publish only a fully validated pair."""

    def __init__(self, request: ChangeLaunch) -> None:
        super().__init__()
        self.request = request
        self.cancel = threading.Event()
        self.scans: tuple[ImportedScan, ImportedScan] | None = None
        self.limits: LoadedLimits | None = None
        self.path = ""
        self.issue = ""
        self.reason = ""
        self.invalid: GrowthInputError | None = None

    def run(self) -> None:
        """Handle cancellation and report the exact input responsible for a failure."""
        try:
            self._read()
        except ComparisonCancelledError:
            self.cancel.set()
        except GrowthInputError as error:
            self.invalid = GrowthInputError(error.line, error.reason)
        except GrowthFileError:
            self.issue = "growth_file_unavailable"
        except Exception as error:  # noqa: BLE001 - a worker failure must never open an unchecked comparison
            if not isinstance(error, (ValueError, OSError)):
                _LOG.exception("Unexpected failure opening a saved comparison")
            if self.path == self.request.limits and isinstance(error, ValueError):
                self.issue = "growth_file_bad"
            else:
                self.reason = str(error) or type(error).__name__

    def _scan(self, file: str, selected: ReportInput, taken: Sequence[str]) -> ImportedScan:
        if self.cancel.is_set():
            raise ComparisonCancelledError
        self.path = file
        item = import_scan(file, selected=selected, cancel=self.cancel)
        return replace(item, label=unique_label(item.label, taken))

    def _read(self) -> None:
        root = configured_input_root()
        request = self.request
        self.path = request.before
        first = select_import(self.path, input_root=root)
        self.path = request.after
        second = select_import(self.path, input_root=root)
        draft = None
        if request.limits:
            self.path = request.limits
            draft = read_limits(request.limits, input_root=root, cancel=self.cancel)
        before = self._scan(request.before, first, ())
        after = self._scan(request.after, second, (before.label,))
        if before.scan.partial or after.scan.partial:
            self.path = request.before if before.scan.partial else request.after
            self.issue = "saved_incomplete"
            return
        self.path = ""
        if (before.scan.root is None) != (after.scan.root is None):
            self.issue = "saved_scope"
            return
        if draft is not None:
            self.path = request.limits or ""
            task = LoadLimits(before.scan, after.scan)
            self.limits = evaluate_file(task, *draft, cancel=self.cancel)
            if self.limits is None:
                self.issue = "growth_file_empty"
                return
        if not self.cancel.is_set():
            self.scans = before, after

    def message(self) -> str:
        """Format plain text on the GUI thread without showing the contents of a broken rule."""
        reason = tr(self.issue) if self.issue else self.reason
        if self.invalid is not None:
            reason = tr("saved_limit_" + self.invalid.reason, line=self.invalid.line)
        return "\n".join(part for part in (tr("changes_startup_failed"), self.path, reason) if part)


def _read_pair(reader: _PairReader) -> None:
    # Avoid flashing a progress window for the usual small pair. A slow read
    # stays cancellable, with a live event loop until the worker has finished.
    progress = QProgressDialog(tr("changes_startup_reading"), tr("action_stop"), 0, 0)
    progress.setWindowTitle(tr("app_title"))
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    progress.setMinimumDuration(250)
    progress.canceled.connect(reader.cancel.set)
    # Before Qt activates the Cancel shortcut, Escape follows QDialog.reject() instead.
    progress.rejected.connect(reader.cancel.set)
    loop = QEventLoop()
    reader.finished.connect(loop.quit, Qt.ConnectionType.QueuedConnection)
    progress.setValue(0)
    reader.start()
    try:
        loop.exec()
    finally:
        if not reader.isFinished():
            reader.cancel.set()
        wait_for(reader)
        progress.reset()
        progress.deleteLater()


def open_changes(request: ChangeLaunch, unit: str) -> int:
    """Load a pair and show its Changes window without starting a workspace or a scan."""
    reader = _PairReader(request)
    _read_pair(reader)
    if reader.cancel.is_set():
        return 130
    if reader.scans is None:
        box = QMessageBox(QMessageBox.Icon.Warning, tr("app_title"), reader.message())
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()
        return 3
    dialog = SavedChangesDialog(reader.scans, unit, initial=reader.limits)
    try:
        WindowTextSize(dialog)
        dialog.exec()
    finally:
        dialog.shutdown()
        dialog.deleteLater()
    return 0
