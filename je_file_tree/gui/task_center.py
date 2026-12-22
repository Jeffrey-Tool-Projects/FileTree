"""Non-modal controls for the current tab. The owning panels retain all worker lifetimes."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QLabel, QProgressBar, QPushButton

from je_file_tree.core.duplicates import DuplicateProgress
from je_file_tree.core.formatting import format_count, format_size
from je_file_tree.gui.folder_refresh import ListingWorker
from je_file_tree.gui.task_scheduler import INVENTORIES
from je_file_tree.gui.change_watch import MODES
from je_file_tree.gui.dialog_cards import DialogRow, dialog_body
from je_file_tree.gui.task_sources import feed_for
from je_file_tree.gui.task_table import TaskTable
from je_file_tree.gui.i18n import format_duration, tr
from je_file_tree.gui.window_fit import fit_window

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow


def show_tasks(window: MainWindow) -> None:
    """Switch to the task page of the workspace (embedded), or open the window for a host without one."""
    results = getattr(window, "results", None)
    if results is not None and getattr(results, "tasks_page", None) is not None:
        if results.tasks_page.findChild(TaskCenter) is None:
            results.host_tasks(TaskCenter(window, embedded=True))
        results.tabs.setCurrentWidget(results.tasks_page)
        return
    dialog = window.findChild(TaskCenter)
    if dialog is None:
        dialog = TaskCenter(window)
    dialog.showNormal()
    dialog.raise_()


class TaskCenter(QDialog):
    """Inspect current progress and request actions through the original controllers."""

    def __init__(self, window: MainWindow, *, embedded: bool = False) -> None:
        super().__init__(window)
        self.embedded = embedded
        if embedded:
            self.setWindowFlags(Qt.WindowType.Widget)  # a page of the workspace, not a window
        else:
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
        self.tasks = TaskTable(feed_for(window))
        layout.addWidget(self.tasks, 1)
        follow = DialogRow(self.watch, self.mode, self.apply)
        follow.layout().addStretch(1)
        layout.addWidget(follow)
        layout.addWidget(self.pending)
        self.queue = QLabel()
        self.queue.setWordWrap(True)
        layout.addWidget(self.queue)
        self._task_rows(layout, window)
        self.inventories = self._section(layout, "cache_report")
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)
        if not embedded:
            self.timer.start()
            fit_window(self, 820, 860)
        self.refresh()

    def showEvent(self, event) -> None:
        """Qt: refresh while visible (the embedded page stops when another page is shown)."""
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event) -> None:
        """Qt: an embedded page stops sampling while hidden; the task feed keeps recording."""
        if self.embedded:
            self.timer.stop()
        super().hideEvent(event)

    def _task_rows(self, layout, window):
        self.scan = self._section(layout, "task_scan")
        self.scan_progress = self._progress(layout, "task_scan")
        self.pause = QPushButton()
        self.pause.clicked.connect(self._pause_scan)
        self.stop = QPushButton(tr("scan_stop"))
        self.stop.clicked.connect(self._stop_scan)
        layout.addWidget(DialogRow(self.pause, self.stop))
        self.cleanup = self._section(layout, "tab_cleanup")
        panel = window.results.cleanup
        self.clean_pause = QPushButton()
        self.clean_pause.clicked.connect(lambda: self._toggle(panel._current))
        self.clean_progress = self._progress(layout, "tab_cleanup")
        self.restart = QPushButton(tr("task_analyse"))
        self.restart.clicked.connect(self._restart)
        self.cancel = QPushButton(tr("scan_stop"))
        self.cancel.clicked.connect(panel.cancel_analysis)
        layout.addWidget(DialogRow(self.restart, self.clean_pause, self.cancel))
        self.duplicates = self._section(layout, "tab_duplicates")
        self.dupe_pause = QPushButton()
        self.dupe_pause.clicked.connect(lambda: self._toggle(window.results.duplicates._worker))
        self.dupe_progress = self._progress(layout, "live_phase")
        self.end_search = QPushButton(tr("scan_stop"))
        self.end_search.clicked.connect(window.results.duplicates.stop_button.click)
        layout.addWidget(DialogRow(self.dupe_pause, self.end_search))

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

    @staticmethod
    def _progress(layout, key):
        bar = QProgressBar()
        bar.setAccessibleName(tr(key))
        layout.addWidget(bar)
        return bar

    @staticmethod
    def _update_progress(bar, active, done=0, total=0):
        bar.setVisible(active)
        if not active:
            return
        # Byte totals can exceed Qt's signed int. Scale before handing the value to Qt.
        bar.setRange(0, 100 if total else 0)
        bar.setTextVisible(bool(total))
        if total:
            bar.setValue(min(100, done * 100 // total))

    def _pause_scan(self) -> None:
        worker = self.owner._worker
        if isinstance(worker, ListingWorker):
            worker.set_paused(not worker._pause.is_set())
        elif worker is not None:
            self.owner.results.scan_bar._pause.click()
        self.refresh()

    def _toggle(self, worker) -> None:
        if worker is not None and not getattr(worker, "queued", False):
            worker.control.toggle()
            self.refresh()

    @staticmethod
    def _pause_button(button, worker):
        enabled = worker is not None and not getattr(worker, "queued", False) and not worker.control.is_set()
        button.setEnabled(enabled)
        button.setText(tr("scan_resume" if enabled and worker.control.paused else "scan_pause"))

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
        self.tasks.refresh()
        owner = self.owner
        follow = self.follow
        active, limit, waiting = INVENTORIES.counts
        self.queue.setText(tr("live_queue", active=active, limit=limit, waiting=waiting))
        self.pending.setText(tr("watch_queued", count=format_count(follow.pending_count)))
        self.apply.setEnabled(follow.enabled and follow.mode != "paused" and bool(follow.pending_count))
        panel = owner.results.cleanup
        self.cancel.setEnabled(panel._current is not None)
        self.restart.setEnabled(not panel.busy and owner.results.outcome is not None
                                and owner._worker is None and not owner.operation_busy)
        worker = panel._current
        self._pause_button(self.clean_pause, worker)
        text = panel.status.text()
        total = worker._root.dir_count + 1 if worker is not None else 0
        indexing = worker is not None and not worker.queued and worker.indexed < total
        self._update_progress(self.clean_progress, indexing, worker.indexed if indexing else 0, total)
        if worker is not None:
            text = tr("task_wait") if worker.queued else tr("cleanup_running")
            text += " · " + tr("overview_scan_elapsed", time=format_duration(worker.control.elapsed))
            if indexing:
                text += " · " + tr("live_index", done=format_count(worker.indexed), total=format_count(total))
            if worker.control.paused:
                text += " · " + tr("live_paused")
        self.cleanup.setText(text)
        duplicates = owner.results.duplicates
        self._duplicates(duplicates)
        self.end_search.setEnabled(duplicates.running and duplicates.stop_button.isEnabled())
        self._scan()
        self._surveys()

    def _duplicates(self, panel) -> None:
        worker = panel._worker
        self._pause_button(self.dupe_pause, worker)
        text = panel.status.text()
        progress = panel._progress if worker is not None else None
        if worker is not None and isinstance(progress, DuplicateProgress):
            elapsed = max(worker.control.elapsed, .1)
            text += " · " + tr("live_rate", size=format_size(round(progress.bytes_read / elapsed)))
            text += " · " + tr("live_phase")
            if elapsed >= 1 and 0 < progress.bytes_read < progress.bytes_total and not worker.control.paused:
                remaining = elapsed * (progress.bytes_total - progress.bytes_read) / progress.bytes_read
                text += " · " + tr("media_survey_eta", done=format_size(progress.bytes_read),
                                   total=format_size(progress.bytes_total), eta=format_duration(remaining))
            self._update_progress(self.dupe_progress, True, progress.bytes_read, progress.bytes_total)
        else:
            self._update_progress(self.dupe_progress, worker is not None)
        if worker is not None and worker.control.paused:
            text += " · " + tr("live_paused")
        self.duplicates.setText(text)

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
        worker = self.owner._worker
        if isinstance(worker, ListingWorker):
            self.pause.setEnabled(worker._scanning and not worker._cancel.is_set())
            self.pause.setText(tr("scan_resume" if worker._pause.is_set() else "scan_pause"))
            self.stop.setEnabled(not worker._cancel.is_set())
            self.scan.setText(tr("live_update", done=worker.completed, total=len(worker.plans)))
            self._update_progress(self.scan_progress, True, worker.completed, len(worker.plans))
            return
        self._update_progress(self.scan_progress, active)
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
            text += " · " + tr("task_rate", rate=format_count(rate))
            text += " · " + tr("live_rate", size=format_size(round(current.size / elapsed)))
            if options := getattr(worker, "_options", None):
                text += " · " + tr("live_limit", count=options.workers)
            text += "\n" + current.current
        self.scan.setText(text)
