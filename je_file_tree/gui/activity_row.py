"""A user-initiated, point-in-time process name check for the inspected application."""

import threading
from time import strftime

from PySide6.QtCore import QEvent, QThread, Qt
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from je_file_tree.core.app_activity import can_check, running_apps
from je_file_tree.core.app_storage import application_hint
from je_file_tree.core.node import Node
from je_file_tree.gui.dialog_cards import DialogRow
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import wait_for


class _Check(QThread):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.cancel = threading.Event()
        self.result: frozenset[str] | None = None
        self.time = ""

    def run(self) -> None:
        self.result = running_apps(self.cancel)
        self.time = strftime("%Y-%m-%d %H:%M:%S")


class ActivityRow(DialogRow):
    """Keep one volatile sample per panel or dialog and discard it when its scan changes."""

    def __init__(self):
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setWordWrap(True)
        self.button = QPushButton()
        self.button.setAutoDefault(False)
        self.button.clicked.connect(self._start)
        super().__init__(self.caption, self.button, stretch=0)
        self.worker: _Check | None = None
        self._apps: frozenset[str] | None = None
        self.checked_at = ""
        self.inspect()

    def event(self, event) -> bool:
        handled = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self.setMinimumHeight(max(0, self.layout().heightForWidth(self.width())))
        return handled

    def inspect(self, node: Node | None = None, key: str | None = None) -> None:
        app = application_hint(node, key) if node and key else ""
        self._app = app if can_check(app) or key in ("cuda_jit", "cupy_kernel") else ""
        self.setVisible(bool(self._app))
        self.retranslate()

    def _start(self) -> None:
        if self.worker is not None or not can_check(self._app):
            return
        self.worker = worker = _Check(self)
        self._apps, self.checked_at = None, ""
        self.retranslate()
        worker.finished.connect(self._finished)
        worker.start()

    def _finished(self) -> None:
        worker = self.worker
        if worker is None or worker is not self.sender():
            return
        if not worker.cancel.is_set():
            self._apps, self.checked_at = worker.result, worker.time
        self.worker = None
        worker.deleteLater()
        self.retranslate()

    def reset(self, *, wait: bool = False) -> None:
        if self.worker is not None:
            self.worker.cancel.set()
            if wait:
                wait_for(self.worker)
        self._apps, self.checked_at = None, ""
        self.inspect()

    def retranslate(self) -> None:
        self.button.setVisible(can_check(self._app))
        self.button.setEnabled(can_check(self._app) and self.worker is None)
        self.button.setText(tr("activity_refresh" if self.checked_at else "activity_check"))
        self.caption.setText(self._text())

    def _text(self) -> str:
        if not self._app:
            return ""
        if not can_check(self._app):
            return tr("activity_unknown", app=self._app)
        if self.worker is not None:
            return tr("activity_wait")
        if not self.checked_at:
            return tr("activity_prompt", app=self._app)
        if self._apps is None:
            return tr("activity_failed")
        key = "activity_found" if self._app in self._apps else "activity_absent"
        return tr(key, app=self._app, time=self.checked_at)
