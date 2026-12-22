"""Exercise only the test session's own Qt teardown, without destroying a running native thread."""

import faulthandler
import io
import sys

import pytest
from PySide6 import QtCore
from PySide6.QtCore import QEvent, QThread
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QWidget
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
    # The CI wrapper's context plugin dumps with keywords during teardown (tools/pytest_context.py).
    monkeypatch.setattr(faulthandler, "dump_traceback", lambda file=None, **_options: traces.append(file))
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


def test_owned_menus_are_deleted_with_their_window_never_before_it(qapp, monkeypatch):
    """A tool bar keeps a bare pointer to its overflow menu and uses it again while its other actions go."""
    window = QMainWindow()
    menu = QMenu("Actions", window)
    bar = window.addToolBar("Tools")
    for number in range(12):
        bar.addAction(menu.addAction(f"A long action name {number}"))
    window.resize(200, 200)
    window.show()
    qapp.processEvents()
    overflow = next(widget for widget in QApplication.topLevelWidgets()
                    if isinstance(widget, QMenu) and widget is not menu and window.isAncestorOf(widget.parent()))
    gone = []
    for name, widget in (("overflow", overflow), ("menu", menu), ("window", window)):
        widget.destroyed.connect(lambda _object=None, name=name: gone.append(name))
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [overflow, menu, window])
    _orderly_shutdown()
    assert gone[0] == "window"
    assert sorted(gone) == ["menu", "overflow", "window"]
