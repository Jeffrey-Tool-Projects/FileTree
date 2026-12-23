"""This run's log inside the running program: Qt's messages, a window that hangs, and the notice after an error.

``begin`` is called once by the real entry point, never by a window made from other code or by a test. The log and
its rules are in ``core.run_log``; the report built from it is in ``gui.problem_report``.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QStandardPaths, Qt, QtMsgType, QTimer, Signal, qInstallMessageHandler
from PySide6.QtWidgets import QLabel

from je_file_tree import __version__
from je_file_tree.core.run_log import BEAT_SECONDS, QT_FATAL, RunLog, StallWatch, last_run, prune
from je_file_tree.gui import portable
from je_file_tree.gui.i18n import tr

if TYPE_CHECKING:
    from je_file_tree.gui.main_window import MainWindow
    from je_file_tree.gui.workspace import ScanWorkspace

_RECORDED = {QtMsgType.QtWarningMsg: "Qt warning:", QtMsgType.QtCriticalMsg: "Qt critical:",
             QtMsgType.QtFatalMsg: QT_FATAL}


def log_folder() -> Path:
    """FileTree's own folder for run logs."""
    return Path(portable.location(QStandardPaths.StandardLocation.AppLocalDataLocation)) / "logs"


class Diagnostics(QObject):
    """Owns the log from start to end; ``recorded`` arrives on the window's thread, whichever thread failed."""

    recorded = Signal()

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.log = RunLog(folder, __version__)
        self.crashed = False
        self._watch: StallWatch | None = None
        self._beat = QTimer(self)
        self._beat.setInterval(round(BEAT_SECONDS * 1000))
        self._previous_handler = None

    def start(self) -> bool:
        """Record this run; note whether the one before it ended by an error."""
        if not self.log.start():
            return False
        earlier = last_run(self.log.folder, self.log.path)
        self.crashed = earlier is not None and earlier.crashed
        prune(self.log.folder, self.log.path)
        self.log.on_error = self.recorded.emit
        self._previous_handler = qInstallMessageHandler(self._message)
        return True

    def attach(self, workspace: ScanWorkspace) -> None:
        """Watch the shown window and say there, without interrupting, that a report is available."""
        self._watch = StallWatch(self.log)
        self._beat.timeout.connect(self._watch.beat)
        self._beat.start()
        self._watch.start()
        self.recorded.connect(lambda: _notify(workspace, "problem_recorded"), Qt.ConnectionType.QueuedConnection)
        if self.crashed:
            _notify(workspace, "problem_crashed")

    def end(self) -> None:
        """The program closed normally."""
        self._beat.stop()
        if self._watch is not None:
            self._watch.stop()
        self.log.on_error = lambda: None
        qInstallMessageHandler(self._previous_handler)
        self.log.finish()

    def _message(self, kind: QtMsgType, context: object, text: str) -> None:
        if kind in _RECORDED:
            self.log.write(f"{_RECORDED[kind]} {text}")
        if self._previous_handler is not None:
            self._previous_handler(kind, context, text)
        elif sys.stderr is not None and kind != QtMsgType.QtDebugMsg:
            sys.stderr.write(text + "\n")


_CURRENT: list[Diagnostics] = []  # the one log of this process


def begin() -> Diagnostics | None:
    """Start recording, or None where the data folder cannot be used: FileTree then runs without a log."""
    diagnostics = Diagnostics(log_folder())
    if not diagnostics.start():
        return None
    _CURRENT[:] = [diagnostics]
    return diagnostics


def current() -> Diagnostics | None:
    """The recording of this run, if there is one."""
    return _CURRENT[0] if _CURRENT else None


class ProblemNotice(QLabel):
    """One line in the status bar that opens the report; it never takes the focus or waits for an answer."""

    def __init__(self, window: MainWindow, key: str) -> None:
        super().__init__(window)
        self.key = key
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                     | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.linkActivated.connect(lambda _link: window.show_problem_report())
        window.statusBar().addPermanentWidget(self)
        self.retranslate()

    def retranslate(self) -> None:
        """Name what happened and offer the report."""
        self.setText(f'{tr(self.key)} <a href="report">{tr("problem_view")}</a>')
        self.setAccessibleName(f'{tr(self.key)} {tr("problem_view")}')


def _notify(workspace: ScanWorkspace, key: str) -> None:
    if workspace.tabs.count():
        workspace.current.show_problem_notice(key)
