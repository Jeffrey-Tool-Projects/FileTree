"""The problem report: what this copy of FileTree is and what its logs recorded, for the user to read and keep.

Nothing is sent. The text is shown first, can be edited, and leaves out paths and names unless the user asks for them.
"""

from __future__ import annotations

import platform
import sys

import PySide6
from PySide6.QtCore import QSettings, QUrl, qVersion
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
    QWidget,
)

from je_file_tree import __version__
from je_file_tree.core import native_scan
from je_file_tree.core.export import _atomic_file
from je_file_tree.core.run_log import RunRecord, current_run, earlier_runs, redact, system_name
from je_file_tree.gui import diagnostics, elevation, portable, settings_file
from je_file_tree.gui.i18n import current_language, tr
from je_file_tree.gui.window_fit import fit_window

ISSUE_URL = "https://github.com/Jeffrey-Tool-Projects/FileTree/issues/new?template=problem.yml"
_RUNS = 5
_TEXT_LIMIT = 40_000  # characters of one run; its end is what led to the problem
# Settings whose value is a plain choice; lists of folders and saved layouts stay out.
_PRIVATE_SETTINGS = {"exclusions", "layout_library", "home_sections", "quick_tools"}


def _facts(settings: QSettings) -> list[str]:
    """This copy and the system it runs on, in English: the report is for whoever fixes the problem."""
    kind = "stand-alone" if elevation.compiled() else "Python"
    screens = ", ".join(f"{screen.size().width()}x{screen.size().height()} at {screen.devicePixelRatio():.2f}"
                        for screen in QGuiApplication.screens())
    chosen = settings_file.current(settings, current_language())
    changed = [f"{key}={value}" for key, value in sorted(chosen.items())
               if key not in _PRIVATE_SETTINGS and not key.startswith("navigation/")
               and value != settings_file.SETTINGS[key].default]
    return [f"FileTree {__version__} ({kind}{', portable' if portable.enabled() else ''})",
            f"System: {system_name()}",
            f"Python {platform.python_version()}, PySide {PySide6.__version__}, Qt {qVersion()} "
            f"({QGuiApplication.platformName()})",
            f"Screens: {screens}",
            f"Administrator: {'yes' if elevation.is_elevated() else 'no'}" if sys.platform == "win32" else "",
            f"Native folder reader: {'yes' if native_scan.reader() is not None else 'no'}",
            f"Changed settings: {', '.join(changed) or 'none'}"]


def _state(record: RunRecord) -> str:
    if record.crashed:
        return "ended by an error"
    return "closed normally" if record.finished else "no normal end recorded (forced end, power loss or shutdown)"


def _run(record: RunRecord, heading: str) -> str:
    counts = f"{record.errors} errors, {record.stuck} times not responding"
    text = record.text.rstrip()
    if len(text) > _TEXT_LIMIT:
        text = "[earlier lines left out]\n" + text[-_TEXT_LIMIT:]
    return f"--- {heading}, {counts}\n{text}"


def report_text(settings: QSettings, *, private: bool = False) -> str:
    """The whole report; ``private`` keeps paths and names in it."""
    parts = ["\n".join(line for line in _facts(settings) if line)]
    recording = diagnostics.current()
    if recording is not None:
        now = current_run(recording.log)
        if now is not None:
            parts.append(_run(now, "This run: still open"))
        parts.extend(_run(record, f"Earlier run: {_state(record)}")
                     for record in earlier_runs(recording.log.folder, recording.log.path)[:_RUNS])
    text = "\n\n".join(parts) + "\n"
    return text if private else redact(text)


class ProblemReportDialog(QDialog):
    """Read, edit, copy or save the report. Reading a few small logs is quick enough for the window's thread."""

    def __init__(self, settings: QSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle(tr("action_problem_report"))
        fit_window(self, 860, 620)
        hint = QLabel(tr("problem_hint"))
        hint.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName(tr("action_problem_report"))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.private = QCheckBox(tr("problem_private"))
        self.private.setToolTip(tr("problem_private_tip"))
        self.private.toggled.connect(lambda _checked: self.refresh())
        self.status = QLabel()
        self.status.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.copy_button = QPushButton(tr("problem_copy"))
        self.save_button = QPushButton(tr("problem_save"))
        self.issue_button = QPushButton(tr("problem_issue"))
        self.issue_button.setToolTip(tr("problem_issue_tip"))
        for button in (self.copy_button, self.save_button, self.issue_button):
            buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
        self.copy_button.clicked.connect(self.copy)
        self.save_button.clicked.connect(self.save)
        self.issue_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(ISSUE_URL)))
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (hint, self.text, self.private, self.status, buttons):
            layout.addWidget(widget)
        self.refresh()

    def refresh(self) -> None:
        """Build the text again, from the current logs and the choice about private details."""
        self.text.setPlainText(report_text(self._settings, private=self.private.isChecked()))
        self.status.setText(tr("problem_private_on" if self.private.isChecked() else "problem_private_off"))

    def copy(self) -> None:
        """Copy the text as shown."""
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        self.status.setText(tr("problem_copied"))

    def save(self) -> None:
        """Save the text as shown."""
        file, _ = QFileDialog.getSaveFileName(self, tr("problem_save"), "FileTree-problem-report.txt",
                                              tr("text_filter"))
        if not file:
            return
        try:
            with _atomic_file(file, encoding="utf-8") as stream:
                stream.write(self.text.toPlainText())
        except OSError as error:
            QMessageBox.warning(self, tr("problem_save"), tr("export_failed", reason=str(error)))
            return
        self.status.setText(tr("problem_saved", file=file))
