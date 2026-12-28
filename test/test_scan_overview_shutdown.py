"""Quitting FileTree must also finish the comparison windows and their outstanding selections."""

import threading

import pytest
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from test_gui import _wait, window as window  # noqa: PLC0414 - shared fixture
from test_scan_overview import files as files  # noqa: PLC0414 - shared fixture
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - shared fixture
from je_file_tree.core import compare, export
from je_file_tree.gui import scan_overview
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.scan_overview import ScanOverviewDialog


@pytest.mark.parametrize("busy", [False, True])
def test_close_owner_dismisses_overview_and_cancels_import(window, qapp, files, monkeypatch, busy):
    entered, release = threading.Event(), threading.Event()
    load = scan_overview.import_scan
    opened = []

    def hold(*args, **kwargs):
        entered.set()
        release.wait(5)
        return load(*args, **kwargs)

    def quit_during_dialog(dialog):
        opened.append(dialog)
        dialog.show()
        _wait(qapp, entered.is_set if busy else lambda: dialog._current is None)
        worker = dialog._current
        window.close()
        if busy:
            window.close()
            assert worker.cancel.is_set() and worker.isRunning() and not window._close_ready
            QTimer.singleShot(10, release.set)
        _wait(qapp, lambda: window._close_ready)
        assert not dialog.isVisible()

    if busy:
        monkeypatch.setattr(scan_overview, "import_scan", hold)
    monkeypatch.setattr(ScanOverviewDialog, "exec", quit_during_dialog)
    try:
        window.show_scan_overview([str(path) for path in files])
        window.show_scan_overview()
        assert len(opened) == 1 and not window._settings_dialogs
        assert all(worker.wait(0) for worker in window.findChildren(QThread))
    finally:
        release.set()


@pytest.mark.parametrize("writing", [False, True])
def test_workspace_quit_cancels_nested_comparison_or_export(workspace, qapp, files, tmp_path, monkeypatch, writing):
    entered, release = threading.Event(), threading.Event()
    target = tmp_path / "changes.csv"
    target.write_bytes(b"previous report")
    window = workspace.current
    original = export.spreadsheet_text if writing else compare.give_way

    def hold(*args):
        entered.set()
        release.wait(5)
        return original(*args)

    def compare_pair(dialog):
        dialog.show()
        _wait(qapp, lambda: dialog._current is None)
        if writing:
            monkeypatch.setattr(export, "spreadsheet_text", hold)
            monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
            dialog.csv.click()
        else:
            monkeypatch.setattr(compare, "give_way", hold)
            dialog.apply.click()
        _wait(qapp, entered.is_set)
        worker = dialog._current
        workspace.quit_application()
        assert worker.cancel.is_set() and worker.isRunning() and not workspace._close_ready
        QTimer.singleShot(10, release.set)
        _wait(qapp, lambda: workspace._close_ready)
        assert release.is_set() and not dialog.isVisible()

    def overview(dialog):
        dialog.show()
        _wait(qapp, lambda: dialog._current is None)
        dialog._show_changes()
        assert not dialog.isVisible()

    monkeypatch.setattr(ScanOverviewDialog, "exec", overview)
    monkeypatch.setattr(SavedChangesDialog, "exec", compare_pair)
    try:
        window.show_scan_overview([str(path) for path in files])
        assert not window._settings_dialogs
        assert all(worker.wait(0) for worker in window.findChildren(QThread))
        assert target.read_bytes() == b"previous report" and not list(tmp_path.glob(".file-tree-*.tmp"))
    finally:
        release.set()


@pytest.mark.parametrize("kind", ["csv", "html"])
def test_close_overview_during_publication_preserves_previous_report(qapp, files, tmp_path, monkeypatch, kind):
    dialog = ScanOverviewDialog("B")
    dialog.add_files([str(path) for path in files])
    _wait(qapp, lambda: dialog._current is None)
    dialog.list.setCurrentRow(0)
    dialog.show()
    target = tmp_path / f"report.{kind}"
    target.write_bytes(b"previous report")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    entered, release = threading.Event(), threading.Event()
    check, gui = export.check_report_target, threading.get_ident()
    checks = []

    def hold(*args):
        checks.append(threading.get_ident() != gui)
        if len(checks) == 2:
            entered.set()
            if checks[-1]:
                release.wait(5)
        return check(*args)

    monkeypatch.setattr(export, "check_report_target", hold)
    try:
        getattr(dialog, kind).click()
        _wait(qapp, entered.is_set)
        assert checks == [True, True]
        controls = (dialog.list, dialog.add, dialog.rename, dialog.remove, dialog.depth,
                    dialog.changes, dialog.csv, dialog.html)
        assert not any(control.isEnabled() for control in controls)
        worker = dialog._current
        dialog.add_files([str(files[0])])
        assert dialog._current is worker
        dialog.reject()
        assert dialog.isVisible() and worker.cancel.is_set()
        QTimer.singleShot(0, release.set)
        _wait(qapp, lambda: not dialog.isVisible())
        assert release.is_set() and not warnings
        assert target.read_bytes() == b"previous report" and not list(tmp_path.glob(".file-tree-*.tmp"))
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("action", ["add", "rename", "csv", "html"])
def test_overview_discards_picker_results_arriving_after_close(qapp, files, tmp_path, monkeypatch, action):
    dialog = ScanOverviewDialog("B")
    dialog.add_files([str(files[0])])
    _wait(qapp, lambda: dialog._current is None)
    dialog.list.setCurrentRow(0)
    target = tmp_path / "report"
    target.write_bytes(b"keep")

    def late(*args, **kwargs):
        dialog.shutdown(wait=False)
        if action == "add":
            return [str(files[1])], ""
        if action == "rename":
            return "new label", True
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileNames", late)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", late)
    monkeypatch.setattr(QInputDialog, "getText", late)
    try:
        getattr(dialog, action).click()
        assert dialog._current is None
        assert dialog._scans[0].label == files[0].stem
        assert target.read_bytes() == b"keep"
    finally:
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("nested", [False, True])
def test_comparison_shutdown_dismisses_owned_prompts_only(qapp, files, tmp_path, nested):
    overview = ScanOverviewDialog("B")
    overview.add_files([str(path) for path in files])
    _wait(qapp, lambda: overview._current is None)
    owner = SavedChangesDialog(overview._scans, "B", overview) if nested else overview
    owner.show()
    _wait(qapp, lambda: owner._current is None)
    picker = QFileDialog(owner, "Save", str(tmp_path))
    picker.setOption(QFileDialog.Option.DontUseNativeDialog)
    overwrite = QMessageBox(QMessageBox.Icon.Question, "Save", "Replace the report?",
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, picker)
    finished = []
    overwrite.finished.connect(lambda _: finished.append("overwrite"))
    picker.finished.connect(lambda _: finished.append("picker"))
    unrelated = QInputDialog()
    unrelated.show()
    try:
        prompts = [picker, QInputDialog(owner), QMessageBox(owner), overwrite]
        for prompt in prompts:
            prompt.show()
        assert overwrite.isVisible()
        overview.shutdown(wait=False)
        overview.shutdown()
        assert finished == ["overwrite", "picker"]
        assert all(not prompt.isVisible() for prompt in prompts) and unrelated.isVisible()
    finally:
        unrelated.close()
        overview.deleteLater()
