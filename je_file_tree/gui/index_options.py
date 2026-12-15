"""Explicit per-profile opt-in for local scan hints and startup revalidation."""

from __future__ import annotations

from pathlib import Path

from je_file_tree.gui import portable
from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox, QPushButton, QSpinBox,
)

from je_file_tree.core.scan_index import IndexConfig, MAX_MIB, MIN_MIB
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
    resume.setEnabled(enabled.isChecked())
    enabled.toggled.connect(resume.setEnabled)
    form.addRow(enabled)
    form.addRow(resume)
    form.addRow(tr("index_limit"), budget)
    note = QLabel(tr("index_explain"))
    note.setTextFormat(Qt.PlainText)
    note.setWordWrap(True)
    form.addRow(note)
    clear = QPushButton(tr("index_clear"))

    def reset():
        try:
            path = _path()
            if path.parent.is_symlink() or path.is_symlink():
                raise OSError("Invalid cache location")
            path.unlink(missing_ok=True)
        except OSError as error:
            QMessageBox.warning(dialog, dialog.windowTitle(), str(error))
        else:
            window.settings.remove("index_root")
            clear.setEnabled(False)

    clear.clicked.connect(reset)
    form.addRow(clear)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() == QDialog.Accepted:
        window.settings.setValue("index_enabled", "yes" if enabled.isChecked() else "no")
        window.settings.setValue("index_resume", "yes" if enabled.isChecked() and resume.isChecked() else "no")
        window.settings.setValue("index_mib", budget.value())
        if not enabled.isChecked() or not resume.isChecked():
            window.settings.remove("index_root")
    dialog.deleteLater()
