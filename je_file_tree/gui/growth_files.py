"""Open a validated limit draft or save the current one on a cancellable worker."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import threading

from PySide6.QtCore import QObject, QThread, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog, QMenu, QPushButton

from je_file_tree.core import export
from je_file_tree.core.compare import ComparisonCancelledError, SavedScan
from je_file_tree.core.growth_input import MAX_LIMIT_BYTES, GrowthFileError, GrowthInputError, read_limits
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.live_growth import GrowthResult, LiveTarget, evaluate
from je_file_tree.gui.report_output import ReportInputs, ReportSourceError, checked_report

_LOG = logging.getLogger(__name__)


class LimitFileButton(QPushButton):
    """Keep the editor's open and save actions available to both mouse and keyboard."""

    def __init__(self, dialog: QDialog) -> None:
        super().__init__(tr("growth_files"), dialog)
        self.setAutoDefault(False)
        menu = QMenu(self)
        self.load = menu.addAction(tr("growth_open"))
        self.save = menu.addAction(tr("growth_save"))
        for action, key in ((self.load, QKeySequence.StandardKey.Open), (self.save, QKeySequence.StandardKey.SaveAs)):
            action.setShortcut(key)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            dialog.addAction(action)
        self.setMenu(menu)

    def available(self, *, read: bool, write: bool) -> None:
        """Shortcut actions belong to the window and need the same guard as the menu button."""
        self.setEnabled(read)
        self.load.setEnabled(read)
        self.save.setEnabled(write)


@dataclass(frozen=True, slots=True)
class LoadLimits:
    """Check the complete file against the scans that opened the editor."""

    before: SavedScan
    after: SavedScan | LiveTarget


@dataclass(frozen=True, slots=True)
class SaveLimits:
    """Freeze the validated text and the protected inputs before starting a write."""

    text: str
    sources: ReportInputs


@dataclass(frozen=True, slots=True)
class LoadedLimits:
    """Only valid, nonempty files can replace the contents of the editor."""

    text: str
    source: export.ReportInput
    result: GrowthResult


def evaluate_file(task: LoadLimits, text: str, source: export.ReportInput, *,
                  cancel: threading.Event) -> LoadedLimits | None:
    """Check both directions of a saved pair and keep the editor's line endings and source identity."""
    result = evaluate(task.before, task.after, text, cancel=cancel)
    if not result.rules:
        return None
    draft = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return LoadedLimits(draft, source, result)


class LimitFileWorker(QThread):
    """A single file operation with no access to live widgets or file dialogs."""

    def __init__(self, path: str, task: LoadLimits | SaveLimits, parent: QObject) -> None:
        super().__init__(parent)
        self.path, self.task = path, task
        self.cancel = threading.Event()
        self.loaded: LoadedLimits | None = None
        self.saved = False
        self.error_key = ""
        self.reason = ""
        self.invalid: GrowthInputError | None = None

    def run(self) -> None:
        """Return the whole draft, a successful publication or a localizable diagnostic."""
        try:
            if isinstance(self.task, LoadLimits):
                self._load(self.task)
            else:
                self._save(self.task)
        except ComparisonCancelledError:
            return
        except GrowthInputError as error:
            self.invalid = GrowthInputError(error.line, error.reason)
        except GrowthFileError:
            self.error_key = "growth_file_unavailable"
        except ReportSourceError:
            self.error_key = "report_source_unavailable"
        except export.ReportTargetError:
            self.error_key = "growth_output"
        except ValueError:
            self.error_key = "growth_file_bad"
        except Exception as error:  # noqa: BLE001 - no background failure may silently change a draft
            if not isinstance(error, OSError):
                _LOG.exception("Unexpected limit file operation failure")
            self.error_key = "growth_file_error" if isinstance(self.task, LoadLimits) else "export_failed"
            self.reason = str(error) or type(error).__name__

    def _load(self, task: LoadLimits) -> None:
        text, source = read_limits(self.path, cancel=self.cancel)
        self.loaded = evaluate_file(task, text, source, cancel=self.cancel)
        if self.loaded is None:
            self.error_key = "growth_file_empty"

    def _save(self, task: SaveLimits) -> None:
        data = task.text.encode("utf-8")
        if not data or len(data) > MAX_LIMIT_BYTES:
            raise ValueError("Invalid limit file size")
        target = checked_report(self.path, task.sources)
        export.write_bytes(target, data, cancel=self.cancel, cancelled=ComparisonCancelledError)
        self.saved = True
