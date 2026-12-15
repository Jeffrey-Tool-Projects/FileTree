"""Non-modal controls for the current tab. The owning panels retain all worker lifetimes."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QLabel, QPushButton

from je_file_tree.core.formatting import format_count
from je_file_tree.gui.change_watch import MODES
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.window_fit import fit_window

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow


def show_tasks(window: MainWindow) -> None:
    """Open at most one live control surface per tab."""
    dialog = window.findChild(TaskCenter)
    if dialog is None:
        dialog = TaskCenter(window)
    dialog.showNormal()
    dialog.raise_()


class TaskCenter(QDialog):
    """Inspect current progress and request actions through the original controllers."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("action_tasks"))
        self.owner = window
        self.follow = window._follow
        self.watch = QCheckBox(tr("action_follow_changes"))
        action = window._actions["follow_changes"]
        self.watch.setEnabled(action.isEnabled())
        self.watch.setChecked(action.isChecked())
        self.watch.toggled.connect(action.setChecked)
        action.toggled.connect(self.watch.setChecked)
        self.mode = QComboBox()
        self.mode.setAccessibleName(self.watch.text())
        for mode in MODES:
            self.mode.addItem(tr("watch_mode_" + mode), mode)
        self.mode.setCurrentIndex(MODES.index(self.follow.mode))
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.apply = QPushButton(tr("watch_apply"))
        self.apply.clicked.connect(self.follow.apply_pending)
        self.pending = QLabel()
        layout = dialog_body(self)
        layout.addWidget(DialogRow(self.watch, self.mode, self.apply, stretch=1))
        layout.addWidget(self.pending)
        self.scan = self._section(layout, "task_scan")
        bar = window.results.scan_bar
        self.pause = QPushButton()
        self.pause.clicked.connect(bar._pause.click)
        self.stop = QPushButton(tr("scan_stop"))
        self.stop.clicked.connect(self._stop_scan)
        layout.addWidget(DialogRow(self.pause, self.stop))
        self.cleanup = self._section(layout, "tab_cleanup")
        panel = window.results.cleanup
        self.restart = QPushButton(tr("task_analyse"))
        self.restart.clicked.connect(self._restart)
        self.cancel = QPushButton(tr("scan_stop"))
        self.cancel.clicked.connect(panel.cancel_analysis)
        layout.addWidget(DialogRow(self.restart, self.cancel))
        self.duplicates = self._section(layout, "tab_duplicates")
        self.end_search = QPushButton(tr("scan_stop"))
        self.end_search.clicked.connect(window.results.duplicates.stop_button.click)
        layout.addWidget(self.end_search)
        self.inventories = self._section(layout, "cache_report")
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()
        fit_window(self, 680, 560)

    @staticmethod
    def _section(layout, key):
        title = QLabel(tr(key))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        text = QLabel()
        text.setTextFormat(Qt.PlainText)
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(text)
        return text

    def _stop_scan(self) -> None:
        if self.owner._worker is not None:
            self.owner.stop_scan()

    def _restart(self) -> None:
        self.refresh()
        if self.restart.isEnabled():
            self.owner.results.cleanup.refresh(interactive=True)
            self.refresh()

    def _mode_changed(self) -> None:
        self.follow.set_mode(self.mode.currentData())
        self.refresh()

    def refresh(self) -> None:
        """Sample presentation data only. Never inspect a working tree or join a thread."""
        owner = self.owner
        follow = self.follow
        self.pending.setText(tr("watch_queued", count=format_count(follow.pending_count)))
        self.apply.setEnabled(follow.enabled and follow.mode != "paused" and bool(follow.pending_count))
        panel = owner.results.cleanup
        self.cancel.setEnabled(panel._current is not None)
        self.restart.setEnabled(not panel.busy and owner.results.outcome is not None
                                and owner._worker is None and not owner.operation_busy)
        worker = panel._current
        text = panel.status.text()
        if worker is not None:
            text = tr("task_wait") if worker.queued else tr("cleanup_running")
            text += " · " + tr("overview_scan_elapsed", time=format_duration(time.monotonic() - worker.created))
        self.cleanup.setText(text)
        duplicates = owner.results.duplicates
        self.duplicates.setText(duplicates.status.text())
        self.end_search.setEnabled(duplicates.running and duplicates.stop_button.isEnabled())
        self._scan()
        self._surveys()

    def _surveys(self) -> None:
        results = self.owner.results
        rows = [tr(label) for label, panel in (("tab_users", results.users), ("tab_programs", results.programs),
                                               ("tab_ai", results.ai), ("tab_git", results.git)) if panel.busy]
        for dialog in self.owner._path_dialogs:
            worker = getattr(dialog, "worker", None)
            if worker is not None and hasattr(worker, "isRunning") and worker.isRunning():
                rows.append(dialog.windowTitle() + " · " + dialog.status.text()
                            if isinstance(getattr(dialog, "status", None), QLabel) else dialog.windowTitle())
        self.inventories.setText("\n".join(rows) or tr("task_idle"))

    def _scan(self) -> None:
        bar = self.owner.results.scan_bar
        active = self.owner._worker is not None
        self.pause.setEnabled(active and bar.isVisibleTo(self.owner) and bar._pause.isEnabled())
        self.pause.setText(tr("scan_resume" if bar._pause.isChecked() else "scan_pause"))
        self.stop.setEnabled(active)
        if not active:
            self.scan.setText(tr("task_idle"))
            return
        if self.owner._pending_scan is self.owner._worker:
            self.scan.setText(tr("task_wait"))
            return
        text = bar._counts.text()
        current = bar._last
        if current and not bar._analysing:
            elapsed = max(0.1, time.monotonic() - bar._started)
            rate = round((current.files + current.folders) / elapsed)
            text += " · " + tr("task_rate", rate=format_count(rate)) + "\n" + current.current
        self.scan.setText(text)
