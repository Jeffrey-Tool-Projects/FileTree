"""Shared fixtures. Qt tests run on the offscreen platform so they need no display."""

from __future__ import annotations

import os
import inspect
from pathlib import Path

import pytest

from je_file_tree.gui import elevation

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def closed_windows_gone():
    """Delete what earlier test files left to ``deleteLater``, which needs an event loop to happen.

    For tests that restyle the whole program: every widget still alive is repolished at each change (16,842 after the
    workspace tests; one theme test took over a minute on a Windows CI runner, measured 2026-11-26).
    """
    from PySide6.QtCore import QCoreApplication, QEvent, QThread
    from PySide6.QtWidgets import QApplication, QDialog, QMainWindow

    if QCoreApplication.instance() is None:
        return
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    # Windows and dialogs earlier files closed but kept a reference to (22 workspaces and 15 Recycle Bin
    # dialogs, 26,848 widgets, after the first files on Windows); one theme change on macOS then ran past
    # the 60 s limit (2026-12-12). Each closed one without a running thread is deleted now.
    for widget in QApplication.topLevelWidgets():
        if (isinstance(widget, (QMainWindow, QDialog)) and widget.parent() is None and not widget.isVisible()
                and not any(thread.isRunning() for thread in widget.findChildren(QThread))):
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def guards():
    """The patches that keep tests away from the user's own data, out of reach of a test's ``monkeypatch.undo()``.

    Autouse fixtures that patch with ``monkeypatch`` ask for this one first: it has to be undone last, or a test's own
    patch would put a guard back for good.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("FILETREE_SCAN_INPUT_ROOT", raising=False)
        yield patch


@pytest.fixture(autouse=True)
def notices_read_by_tests(guards: pytest.MonkeyPatch):
    """Notices open beside the window in the program (``gui/notices.py``); tests read them through the modal
    calls they patch, so route them there. ``test_notices.py`` checks the real, non-blocking ones."""
    from je_file_tree.gui import notices
    from PySide6.QtWidgets import QMessageBox

    def modal_present(dialog):
        if isinstance(dialog, QMessageBox) and inspect.isbuiltin(QMessageBox.exec):
            dialog.close()  # a message box no test answers: closed (unanswered), never left waiting
            return False
        dialog.exec()
        return False
    guards.setattr(notices, "present", modal_present)

    def modal_warning(parent, title, text):
        if inspect.isbuiltin(QMessageBox.warning):
            return None  # no test is reading warnings: a real modal box would wait for nobody
        return QMessageBox.warning(parent, title, text)  # looked up now: a test may have replaced it
    guards.setattr(notices, "warn", modal_warning)
    guards.setattr(notices, "warn_once", modal_warning)


@pytest.fixture(autouse=True)
def no_administrator_prompt(guards: pytest.MonkeyPatch, tmp_path: Path):
    """Fail any test that reaches the real UAC prompt (it would wait on the desktop of whoever runs the tests).

    A test that needs an answer replaces ``elevation.relaunch_elevated``; the prompt itself counts as declined.
    Uninspected failed-entry reports are dismissed and reported at teardown instead of waiting for a user.
    """
    reached: list[str] = []
    from je_file_tree.gui import main_window, window_dialogs
    from je_file_tree.gui import history
    from je_file_tree.core import trash_size
    from je_file_tree.gui import bin_labels
    from je_file_tree.core import bin_empty
    from je_file_tree.gui.failed_dialog import FailedEntriesDialog
    from PySide6.QtWidgets import QDialog

    unhandled_reports: list[str] = []
    def reject_unhandled_report(dialog):
        unhandled_reports.append(dialog.windowTitle())
        return QDialog.DialogCode.Rejected
    guards.setattr(FailedEntriesDialog, "exec", reject_unhandled_report)
    from je_file_tree.gui.permanent_delete import PermanentReportDialog
    guards.setattr(PermanentReportDialog, "exec", reject_unhandled_report)
    emptied: list[str] = []
    original_empty_scope = bin_empty._empty_scope
    def forbid_live_posix_scope(scope, mount):
        if os.path.commonpath((str(tmp_path), scope.directory)) != str(tmp_path):
            emptied.append(scope.directory)
            raise AssertionError("Tests cannot empty a real user POSIX Trash")
        return original_empty_scope(scope, mount)
    guards.setattr(bin_empty, "_empty_scope", forbid_live_posix_scope)
    from je_file_tree.core import finder_bin
    def forbid_live_finder_empty():
        emptied.append("Finder-wide Trash")
        raise AssertionError("Tests cannot empty a real user's Finder Trash")
    guards.setattr(finder_bin, "_run_finder_empty", forbid_live_finder_empty)
    if os.name == "nt":
        def forbid_live_empty(_window, root, _flags):
            emptied.append(root)
            raise AssertionError("Tests cannot empty a real user Recycle Bin")
        guards.setattr(trash_size._shell32(), "SHEmptyRecycleBinW", forbid_live_empty)

    guards.setattr(main_window, "journal_folder", lambda: tmp_path / "journal")
    guards.setattr(history, "history_folder", lambda: tmp_path / "history")
    from je_file_tree.gui.kept_undo import KEPT
    KEPT.clear()  # one store for the whole program: a test must not offer another test's items
    from je_file_tree.gui import last_results
    guards.setattr(last_results, "results_folder", lambda: tmp_path / "last-results")
    from je_file_tree.gui import diagnostics
    guards.setattr(diagnostics, "begin", lambda: None)  # no hooks for the whole session, no log in the user's folder
    guards.setattr(window_dialogs, "history_folder", lambda: tmp_path / "history")
    from je_file_tree.gui import forecast as forecast_view
    guards.setattr(forecast_view, "forecast_file", lambda: tmp_path / "forecast" / "volumes.json")
    # Automatic label refresh after fixture moves must never query the host user's bins.
    guards.setattr(bin_labels, "trash_usage", lambda _root, **_kwargs: trash_size.TrashUsage(0, 0, True))
    guards.setattr(elevation, "run_as_admin",
                        lambda program, _parameters, _folder: reached.append(program) and False)
    yield
    assert not reached, f"a test brought up the real administrator prompt for {reached}"
    assert not emptied, f"a test tried to empty a real user Recycle Bin for {emptied}"
    assert not unhandled_reports, f"a test did not inspect its failed-entry report: {unhandled_reports}"


@pytest.fixture(autouse=True)
def no_live_undelete(guards: pytest.MonkeyPatch):
    """Undelete reaches the Shell with whatever item it was given: a real bin holds the host user's own items."""
    from je_file_tree.core.recycle_shell import RecycleItem

    restored: list[str] = []
    original_undelete = RecycleItem.undelete

    def forbid_live_undelete(item, *, window=0):
        if item.trashed[1:].casefold().startswith(":\\$recycle.bin"):  # a drive's own bin, not a test's folder
            restored.append(item.trashed)
            raise AssertionError("Tests cannot restore from a real user Recycle Bin")
        return original_undelete(item, window=window)
    guards.setattr(RecycleItem, "undelete", forbid_live_undelete)
    yield
    assert not restored, f"a test tried to restore {len(restored)} items of a real user Recycle Bin"


@pytest.fixture(autouse=True)
def _design_screen(guards, monkeypatch: pytest.MonkeyPatch):
    """Open windows as on the full-HD desktop their sizes were chosen for, not the 800-pixel test screen.

    ``test_window_fit.py`` replaces this with the screens it wants to check.
    """
    from je_file_tree.gui import window_fit

    monkeypatch.setattr(window_fit, "_available", lambda _window: window_fit.DESIGN)


@pytest.fixture(autouse=True)
def _python_scanner(request: pytest.FixtureRequest, guards, monkeypatch: pytest.MonkeyPatch):
    """Scan with the Python folder reader, whose seams (``os.scandir``, ``MountSurvey.listing``) tests replace.

    The native reader is optional and absent on most systems; ``test_native_scan.py`` switches it on and
    proves that it records exactly the same tree.
    """
    if request.module.__name__.rsplit(".", 1)[-1] != "test_native_scan":
        from je_file_tree.core import native_scan

        monkeypatch.setattr(native_scan, "reader", lambda: None)


@pytest.fixture(autouse=True)
def _python_tree_passes(guards, monkeypatch: pytest.MonkeyPatch):
    """Take the passes over a finished tree in Python, whose steps (``extension_of``, ``_Counts``) tests replace.

    The native passes are optional; ``test_native_tree.py`` switches them on and proves that each gives
    exactly what the Python code gives.
    """
    from je_file_tree.core import native_tree

    monkeypatch.setenv(native_tree.DISABLE_VARIABLE, "0")


def _inside_temporary(path: str, base: str) -> bool:
    """Whether ``path`` itself (its last name not followed) lies strictly inside the folder ``base``."""
    parent, name = os.path.split(path)  # not shortened first: "link/.." is not the folder the link is in
    if name in ("", ".", ".."):
        return False
    where = os.path.normcase(os.path.join(os.path.realpath(parent), name))
    try:
        return where != base and os.path.commonpath((base, where)) == base
    except ValueError:  # another drive
        return False


@pytest.fixture(autouse=True)
def _permanent_delete_guard(guards: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):
    """Refuse, instead of performing, any permanent delete outside pytest's temporary directory.

    Every removal of ``je_file_tree.core.permanent_delete`` goes through its ``remove_entry``. During
    tests that call is wrapped: a path outside the session's temporary base raises before the real
    removal is reached, and the test fails at teardown. Tests use made-up fixtures only.
    """
    from je_file_tree.core import permanent_delete

    base = os.path.normcase(os.path.realpath(tmp_path_factory.getbasetemp()))
    refused: list[str] = []
    original = permanent_delete.remove_entry

    def guarded(path: str, expected: bytes, parent: bytes, *, directory: bool, read_only: bool = False) -> None:
        if not _inside_temporary(path, base):
            refused.append(path)
            raise AssertionError(f"Tests may only delete fixtures under {base}; refused {path}")
        original(path, expected, parent, directory=directory, read_only=read_only)

    guards.setattr(permanent_delete, "remove_entry", guarded)
    yield refused
    assert not refused, f"a test tried to permanently delete outside the temporary directory: {refused}"


def make_tree(root: Path, spec: dict) -> None:
    """Create files and folders from a nested dict: a str or bytes value is a file, a dict a folder."""
    for name, content in spec.items():
        path = root / name
        if isinstance(content, dict):
            path.mkdir()
            make_tree(path, content)
        elif isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")


@pytest.fixture
def sample_tree(tmp_path: Path) -> Path:
    """A small folder tree with known sizes (total 1,000 bytes in 6 files and 3 folders)."""
    root = tmp_path / "sample"
    root.mkdir()
    make_tree(root, {
        "big.bin": b"x" * 500,
        "notes.txt": b"n" * 100,
        "photos": {"a.jpg": b"j" * 200, "b.png": b"p" * 50},
        "code": {"main.py": b"c" * 100, "empty": {}, "Makefile": b"m" * 50},
    })
    return root


@pytest.fixture(scope="session")
def qapp():
    """The one QApplication of the test session."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    _orderly_shutdown()


def _orderly_shutdown() -> None:
    """Delete what the tests left, one window at a time, while Python and the application still exist.

    The Linux CI job crashed after pytest finished and Qt warned "shared QObject was deleted directly"
    (2026-12-16, run 49852148525). Its native stack is unknown. Join a window's running threads first. Should Qt
    warn again here, the window being deleted and the Python stack are written out to find the owner.

    Only windows without an owner are deleted. Qt also counts every menu and popup as top-level (58 of the 59 in one
    FileTree window), and a tool bar keeps a bare pointer to its overflow menu: deleting that menu by itself made the
    tool bar read freed memory when its next action went, an access violation in 1 of 15 runs (2026-12-22).
    """
    import faulthandler
    import gc
    import sys

    import shiboken6
    from PySide6.QtCore import QCoreApplication, QEvent, QThread, qInstallMessageHandler
    from PySide6.QtWidgets import QApplication

    current = ["(none)"]

    def report(_mode, _context, message: str) -> None:
        sys.stderr.write(message + "\n")
        if "shared QObject" in message:
            sys.stderr.write(f"while deleting {current[0]}\n")
            # pytest's tee-sys capture stream need not have a native file descriptor.
            faulthandler.dump_traceback(sys.__stderr__)

    previous = qInstallMessageHandler(report)
    try:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for widget in QApplication.topLevelWidgets():
            if not shiboken6.isValid(widget):  # deleted with a window earlier in this loop
                continue
            if widget.parent() is not None:  # a menu, popup or dialog: it goes with the widget that owns it
                continue
            current[0] = f"{type(widget).__module__}.{type(widget).__name__}"
            for thread in widget.findChildren(QThread):
                if thread.isRunning() and not thread.wait(5000):
                    raise TimeoutError(f"Cannot delete {current[0]} with running {type(thread).__name__}")
            widget.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        current[0] = "(garbage collection)"
        gc.collect()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    finally:
        qInstallMessageHandler(previous)


@pytest.fixture(autouse=True)
def _modeled_gui_recycling(request, guards):
    """GUI mover fixtures do not read the host bin/policy; dedicated guard tests restore the boundary."""
    if "qapp" in request.fixturenames:
        from je_file_tree.gui import trash_worker

        guards.setattr(trash_worker, "recycle_reason", lambda _node, _cancel: None)


@pytest.fixture(autouse=True)
def _qt_trash_route(guards):
    """Tests reach the Recycle Bin through ``QFile.moveToTrash``, which many of them replace with a model.

    On Windows FileTree asks the Shell through ``core.windows_recycle`` instead; tests of that route call it
    directly (``test_windows_recycle``), so a model of Qt's call never lets a made-up file into the real bin.
    """
    from je_file_tree.gui import file_actions

    def through_qt(path):
        result = file_actions.QFile.moveToTrash(path)
        return (bool(result[0]), result[1] or None) if isinstance(result, tuple) else (bool(result), None)
    guards.setattr(file_actions, "_windows_recycle", through_qt if file_actions._windows_recycle else None)


@pytest.fixture(autouse=True)
def _modeled_disk_health(request, guards):
    """Background monitors in GUI tests do not survey the host's disks (it starts PowerShell on Windows)."""
    if "qapp" in request.fixturenames:
        from je_file_tree.gui import background_worker

        guards.setattr(background_worker, "physical_disks", lambda *, cancel=None: None)


@pytest.fixture(autouse=True)
def _modeled_entry_move_prompts(request, guards):
    """Flow tests supply explicit answers; presentation tests restore the real literal presenter."""
    unhandled = []
    if "qapp" in request.fixturenames:
        from PySide6.QtWidgets import QMessageBox
        from je_file_tree.gui import main_window

        def answer(parent, title, text, *, protected=False):
            callback = QMessageBox.warning if protected else QMessageBox.question
            if inspect.isbuiltin(callback):
                unhandled.append(title)
                return QMessageBox.StandardButton.No
            if protected:
                return callback(parent, title, text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)
            return callback(parent, title, text)
        guards.setattr(main_window, "confirm_entry_move", answer)

        def unanswered_permanent(_parent, title, _text, _read_only=None):
            unhandled.append(title)  # a test that reaches the question must answer it itself
            return QMessageBox.StandardButton.No
        guards.setattr(main_window, "confirm_permanent_delete", unanswered_permanent)
        guards.setattr(main_window, "refuse_managed", lambda _parent, _nodes: unhandled.append("managed notice"))
    yield
    assert not unhandled, f"a flow test did not supply an entry-move approval answer: {unhandled}"


@pytest.fixture(params=("complete", "unsupported"))
def failed_move_diagnostics(request, monkeypatch):
    """Model both diagnostic backends and inspect modal failures without waiting for a real user."""
    from PySide6.QtWidgets import QDialog
    from je_file_tree.core.lock_holders import LockReport
    from je_file_tree.gui import trash_worker
    from je_file_tree.gui.failed_dialog import FailedEntriesDialog

    unsupported = request.param == "unsupported"
    report = LockReport(incomplete=unsupported, error="unsupported" if unsupported else None)
    monkeypatch.setattr(trash_worker, "find_holders", lambda _node, **_kwargs: report)
    captured: list[str] = []
    def inspect(dialog):
        text = dialog.details.toPlainText()
        assert report.error and report.error in text and "unknown" in text
        captured.append(text)
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(FailedEntriesDialog, "exec", inspect)
    return report, captured
