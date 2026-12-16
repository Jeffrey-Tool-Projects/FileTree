"""Exercise only the test session's own Qt teardown, without destroying a running native thread."""

import faulthandler
import io
import sys

import pytest
from PySide6 import QtCore
from PySide6.QtCore import QEvent, QThread
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import isValid

from conftest import _orderly_shutdown


def test_shutdown_warning_keeps_traceback_when_capture_has_no_fileno(qapp, monkeypatch):
    captured = io.StringIO()
    traces = []
    handler = None

    def install(callback):
        nonlocal handler
        old, handler = handler, callback
        return old

    def windows():
        handler(None, None, "shared QObject was deleted directly")
        return []

    monkeypatch.setattr(sys, "stderr", captured)
    monkeypatch.setattr(QtCore, "qInstallMessageHandler", install)
    monkeypatch.setattr(QApplication, "topLevelWidgets", windows)
    # Only around the shutdown: the CI context plugin dumps every thread with keywords at teardown.
    with monkeypatch.context() as scoped:
        scoped.setattr(faulthandler, "dump_traceback", traces.append)
        _orderly_shutdown()
    assert "shared QObject" in captured.getvalue()
    assert traces == [sys.__stderr__]
    assert handler is None


@pytest.mark.parametrize("joined", [False, True])
def test_session_waits_for_owned_thread_before_destroying_window(qapp, monkeypatch, joined):
    class PendingReader(QThread):
        def isRunning(self):  # noqa: N802 - simulate an outstanding Qt worker
            return True

        def wait(self, timeout):
            return joined

    window = QWidget()
    thread = PendingReader(window)
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [window])
    try:
        if joined:
            _orderly_shutdown()
            assert not isValid(window) and not isValid(thread)
        else:
            with pytest.raises(TimeoutError, match="PendingReader"):
                _orderly_shutdown()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            assert isValid(window) and isValid(thread)
    finally:
        if isValid(window):
            window.deleteLater()
            qapp.sendPostedEvents(window, QEvent.Type.DeferredDelete)
