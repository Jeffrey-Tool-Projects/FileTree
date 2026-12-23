"""Explicit per-profile opt-in for local scan hints and startup revalidation."""

from __future__ import annotations

from pathlib import Path

from je_file_tree.gui import last_results, portable
from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox, QPushButton, QSpinBox,
)

from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.core.last_result import KEEP, LastResults
from je_file_tree.core.scan_index import IndexConfig, MAX_MIB, MIN_MIB, check_index_path
from je_file_tree.gui.i18n import tr


def _path() -> Path:
    folder = portable.location(QStandardPaths.CacheLocation)
    if not folder or not Path(folder).is_absolute():
        raise OSError("No application cache directory")
    return Path(folder) / "analysis-v1" / "index.sqlite"


def configured_index(parent: QObject | None) -> IndexConfig | None:
    """Capture immutable config before starting a worker. Standalone panels remain memory-only."""
    while parent is not None:
        settings = getattr(parent, "settings", None)
        if isinstance(settings, QSettings):
            if settings.value("index_enabled") != "yes":
                return None
            try:
                limit = int(str(settings.value("index_mib", 256)))
                return IndexConfig(_path(), limit) if MIN_MIB <= limit <= MAX_MIB else None
            except (ValueError, OSError):
                return None
        parent = parent.parent()
    return None


def _note(text: str) -> QLabel:
    note = QLabel(text)
    note.setTextFormat(Qt.PlainText)
    note.setWordWrap(True)
    return note


def _clear_results(dialog: QDialog, settings: QSettings) -> QPushButton:
    """The button that removes the kept results (FileTree's own files) and says what they take."""
    button = QPushButton()

    def refresh() -> None:
        try:
            count, size = LastResults(last_results.results_folder()).usage()
        except OSError:
            count = size = 0
        button.setText(tr("reopen_clear", count=format_count(count), size=format_size(size)))
        button.setEnabled(count > 0)

    def clear() -> None:
        try:
            LastResults(last_results.results_folder()).clear()
            settings.remove(last_results.ROOT_KEY)
        except OSError as error:
            QMessageBox.warning(dialog, dialog.windowTitle(), str(error))
        refresh()

    button.clicked.connect(clear)
    refresh()
    return button


def _clear_index(dialog: QDialog, settings: QSettings) -> QPushButton:
    """The button that removes the index file, which the next scan builds again."""
    button = QPushButton(tr("index_clear"))

    def reset() -> None:
        try:
            path = _path()
            check_index_path(path)
            path.unlink(missing_ok=True)
        except OSError as error:
            QMessageBox.warning(dialog, dialog.windowTitle(), str(error))
        else:
            settings.remove(last_results.ROOT_KEY)
            button.setEnabled(False)

    button.clicked.connect(reset)
    return button


def configure_index(window) -> None:
    """Store only explicit preferences. Clearing the index never opens a path from its contents."""
    dialog = QDialog(window)
    dialog.setWindowTitle(tr("action_local_index"))
    form = QFormLayout(dialog)
    enabled = QCheckBox(tr("index_store"))
    resume = QCheckBox(tr("index_resume"))
    budget = QSpinBox()
    budget.setRange(MIN_MIB, MAX_MIB)
    budget.setSuffix(" MiB")
    previous = configured_index(window)
    enabled.setChecked(previous is not None)
    budget.setValue(previous.mib if previous else 256)
    resume.setChecked(window.settings.value("index_resume") == "yes")
    keep = QCheckBox(tr("reopen_store"))
    keep.setChecked(last_results.enabled(window.settings))

    def allow_resume() -> None:
        resume.setEnabled(enabled.isChecked() or keep.isChecked())

    allow_resume()
    enabled.toggled.connect(allow_resume)
    keep.toggled.connect(allow_resume)
    form.addRow(keep)
    form.addRow(_note(tr("reopen_explain", keep=KEEP)))
    form.addRow(_clear_results(dialog, window.settings))
    form.addRow(resume)
    form.addRow(enabled)
    form.addRow(tr("index_limit"), budget)
    form.addRow(_note(tr("index_explain")))
    form.addRow(_clear_index(dialog, window.settings))
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() == QDialog.Accepted:
        window.settings.setValue("index_enabled", "yes" if enabled.isChecked() else "no")
        window.settings.setValue(last_results.ENABLED_KEY, keep.isChecked())
        resuming = resume.isEnabled() and resume.isChecked()
        window.settings.setValue(last_results.RESUME_KEY, "yes" if resuming else "no")
        window.settings.setValue("index_mib", budget.value())
        if not resuming:
            window.settings.remove(last_results.ROOT_KEY)
    dialog.deleteLater()
