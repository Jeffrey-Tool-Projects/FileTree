"""An export from the main window keeps the files used for the active comparison."""

import threading

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from test_scan_overview import files as files  # noqa: PLC0414 - explicit fixture re-export
from test_workspace_gui import workspace as workspace  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.core import export
from je_file_tree.core.history import ScanHistory, load_history
from je_file_tree.core.remote_scan import RemoteProgress, RemoteResult
from je_file_tree.core.scanner import scan
from je_file_tree.gui import graphics_export, live_compare, printing, scan_worker
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.live_compare import LiveCompareDialog
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.remote_scan import RemoteScanDialog
from je_file_tree.gui.report_dialog import ReportDialog
from je_file_tree.gui.report_output import choose_report
from je_file_tree.gui.results_view import LARGEST_TAB
from je_file_tree.gui.saved_changes import SavedChangesDialog
from je_file_tree.gui.scan_overview import ScanOverviewDialog


@pytest.fixture
def compared(window, qapp, sample_tree, tmp_path, monkeypatch):
    return _compare(window, qapp, sample_tree, tmp_path, monkeypatch)


@pytest.fixture
def compared_tabs(workspace, qapp, sample_tree, tmp_path, monkeypatch):
    first = workspace.current
    source, notices = _compare(first, qapp, sample_tree, tmp_path, monkeypatch)
    second = workspace.add_tab()
    second.results.show_outcome(scan_worker.analyse(scan(sample_tree)))
    _wait(qapp, lambda: not second.results.cleanup.busy)
    return first, second, source, notices


def _compare(window, qapp, sample_tree, tmp_path, monkeypatch):
    source = tmp_path / "before.json"
    export.export_json(scan(sample_tree).root, source)
    (sample_tree / "extra").write_bytes(b"new")
    window.results.show_outcome(scan_worker.analyse(scan(sample_tree)))
    window.results.compare_with(str(source))
    _wait(qapp, lambda: not window.results.changes.busy and not window.results.cleanup.busy)
    assert window.results.changes.changes
    notices = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _w, _title, text: notices.append(text))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(source), ""))
    return source, notices


def _wait_exports(qapp, window):
    _wait(qapp, lambda: not window._captures and not window._exports)


@pytest.mark.parametrize("shared", [False, True])
def test_live_change_report_protects_the_original_across_the_save_dialog(window, qapp, compared, monkeypatch, shared):
    source, notices = compared
    original = source.read_bytes()

    def choose(*_args):
        window.results.changes.stop_comparing()
        return str(source), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    if shared:
        window.results.changes.html.shared.trigger()
    else:
        window.results.changes.html.click()
    _wait_exports(qapp, window)
    assert source.read_bytes() == original and len(notices) == 1
    assert tr("overview_scans_output") in notices[0]


@pytest.mark.parametrize("close", [False, True])
def test_another_tab_protects_comparisons_until_stopped_or_closed(
        workspace, qapp, compared_tabs, tmp_path, monkeypatch, close):
    first, second, source, notices = compared_tabs
    original = source.read_bytes()
    alias = tmp_path / "alias.json"
    alias.hardlink_to(source)

    def save(path):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
        second.export_results("json")
        _wait_exports(qapp, second)

    save(source)
    save(alias)
    assert source.read_bytes() == original and source.samefile(alias)
    assert notices == [tr("export_failed", reason=tr("overview_scans_output"))] * 2
    fresh = tmp_path / "after.json"
    save(fresh)
    assert fresh.read_bytes() != original and len(notices) == 2
    if close:
        workspace.close_tab(0)
        _wait(qapp, lambda: workspace.tabs.count() == 1)
    else:
        first.results.changes.stop_comparing()
    save(alias)
    assert source.read_bytes() == original and not source.samefile(alias) and len(notices) == 2


def test_comparisons_in_an_independent_window_do_not_block_exports(window, qapp, compared_tabs, sample_tree):
    _, _, source, notices = compared_tabs
    window.results.show_outcome(scan_worker.analyse(scan(sample_tree)))
    window.export_results("folders")
    _wait_exports(qapp, window)
    assert source.read_bytes().startswith(b"\xef\xbb\xbfpath,") and not notices


def test_search_export_protects_another_tabs_scan(qapp, compared_tabs):
    _, second, source, _ = compared_tabs
    original = source.read_bytes()
    search = second.results.search
    search.box.setText("ext:txt")
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    assert search.export_all.isEnabled()
    search.export_all.click()
    _wait(qapp, lambda: not search.export_all.running)
    assert source.read_bytes() == original
    assert tr("overview_scans_output") in search.export_all.note.text()


@pytest.mark.parametrize("kind", ["png", "svg"])
def test_insight_chart_protects_another_tabs_scan_and_saves_elsewhere(
        qapp, compared_tabs, tmp_path, monkeypatch, kind):
    _, second, source, notices = compared_tabs
    original = source.read_bytes()
    alias = tmp_path / f"alias.{kind}"
    alias.hardlink_to(source)
    chart = second.results.modified_map.chart
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(alias), ""))
    chart._save(kind)
    _wait_exports(qapp, second)
    assert source.samefile(alias) and source.read_bytes() == original
    assert len(notices) == 1 and tr("overview_scans_output") in notices[0]
    output = tmp_path / f"chart.{kind}"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(output), ""))
    chart._save(kind)
    _wait_exports(qapp, second)
    assert output.read_bytes().startswith(b"\x89PNG" if kind == "png" else b"<?xml")


@pytest.fixture(params=["folders", "media", "remote"])
def report_tool(request, qapp, compared_tabs, sample_tree):
    _, second, _, _ = compared_tabs
    if request.param == "folders":
        dialog = LiveCompareDialog((str(sample_tree), str(sample_tree / "photos")), "auto", second)
        button = dialog.export
    elif request.param == "media":
        dialog = MediaDialog(scan(sample_tree).root, "auto", partial=False, parent=second)
        dialog.read.click()
        button = dialog.export
    else:
        dialog = RemoteScanDialog(second.settings, "auto", second)
        dialog._done(RemoteResult("Example", RemoteProgress(folders=1), [], 0.1, scan(sample_tree).root))
        button = dialog.save
    try:
        _wait(qapp, button.isEnabled)
        yield dialog, button
    finally:
        dialog.reject()
        dialog.shutdown()
        dialog.deleteLater()


def test_scan_tool_protects_another_tabs_scan(qapp, compared_tabs, report_tool):
    _, _, source, notices = compared_tabs
    original = source.read_bytes()
    dialog, button = report_tool
    button.click()
    _wait(qapp, lambda: not any(w.isRunning() for w in dialog.findChildren(scan_worker.ExportWorker)))
    assert source.read_bytes() == original
    assert any(tr("overview_scans_output") in text for text in [*notices, dialog.status.text()])


def test_scan_tool_discards_save_choice_after_close(qapp, report_tool, monkeypatch, tmp_path):
    dialog, button = report_tool
    target = tmp_path / "report"
    target.write_bytes(b"previous")

    def choose(*_):
        dialog.reject()
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    button.click()
    _wait(qapp, lambda: not any(w.isRunning() for w in dialog.findChildren(scan_worker.ExportWorker)))
    assert target.read_bytes() == b"previous"


@pytest.mark.parametrize("stopped", [True, False])
def test_failed_export_is_independent_of_folder_verification(window, qapp, sample_tree, compared, monkeypatch, stopped):
    source, _ = compared
    original = source.read_bytes()
    started = threading.Event()

    def verify(row, *, cancel):
        started.set()
        cancel.wait(10)
        return row

    monkeypatch.setattr(live_compare, "verify_pair", verify)
    dialog = LiveCompareDialog((str(sample_tree), str(sample_tree / "photos")), "auto", window)
    try:
        _wait(qapp, dialog.export.isEnabled)
        dialog.view.selectRow(0)
        if not stopped:
            dialog.export.click()
        dialog.verify.click()
        _wait(qapp, started.is_set)
        if stopped:
            dialog.stop_button.click()
            _wait(qapp, dialog.export.isEnabled)
            assert dialog.status.text() == tr("scan_cancelled")
            dialog.export.click()
        _wait(qapp, lambda: not dialog._exports)
        assert source.read_bytes() == original
        assert tr("overview_scans_output") in dialog.status.text()
        assert dialog.stop_button.isEnabled() == (not stopped)
    finally:
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("media", [True, False])
def test_failed_exports_do_not_warn_while_closing(window, qapp, compared, sample_tree, monkeypatch, media):
    source, notices = compared
    original = source.read_bytes()
    release = threading.Event()
    checked = []
    check = export.check_report_target

    def hold(*args, **kwargs):
        checked.append(True)
        release.wait(15)
        return check(*args, **kwargs)

    monkeypatch.setattr(export, "check_report_target", hold)
    dialog = MediaDialog(scan(sample_tree).root, "auto", partial=False, parent=window) if media else None
    try:
        if dialog is not None:
            dialog.read.click()
            _wait(qapp, dialog.export.isEnabled)
            dialog.export.click()
            _wait(qapp, lambda: len(checked) == 1)
            dialog.reject()
        else:
            window.export_results("json")
            window.export_view_pdf()
            window.results.modified_map.chart._save("png")
            _wait(qapp, lambda: len(checked) == 3)
            window.close()
        release.set()
        if dialog is not None:
            _wait(qapp, lambda: not dialog._finish_waiting)
        else:
            _wait(qapp, lambda: window._close_ready)
        assert source.read_bytes() == original and not notices
    finally:
        release.set()
        if dialog is not None:
            dialog.shutdown()
            dialog.deleteLater()


@pytest.mark.parametrize("kind", ["csv", "html", "changes"])
def test_saved_reports_protect_their_inputs_and_peer_comparisons(
        qapp, compared_tabs, files, tmp_path, monkeypatch, kind):
    first, second, source, notices = compared_tabs
    previous = source.read_bytes()
    alias = tmp_path / "linked.csv"
    alias.hardlink_to(source)
    overview = ScanOverviewDialog("B", second)
    overview.add_files([str(path) for path in files])
    _wait(qapp, lambda: overview._current is None)
    dialog = SavedChangesDialog(overview._scans, "B", overview) if kind == "changes" else overview
    _wait(qapp, lambda: dialog._current is None)
    button = dialog.html if kind == "html" else dialog.csv

    def save(path, change=None):
        def choose(*_):
            if change:
                change()
            return str(path), ""

        monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
        assert button.isEnabled()
        button.click()
        _wait(qapp, lambda: dialog._current is None)
        return dialog.status.text()

    try:
        local = files[1].read_bytes()
        assert save(files[1]) == tr("overview_scans_output")
        assert files[1].read_bytes() == local
        assert save(alias, first.results.changes.stop_comparing) == tr("overview_scans_output")
        assert alias.samefile(source)
        assert save(source, lambda: first.results.compare_with(str(source))) == tr("overview_scans_output")
        assert source.read_bytes() == previous
        output = tmp_path / f"new.{kind}"
        assert str(output) in save(output)
        assert output.stat().st_size > 0
        assert notices == ([] if kind == "changes" else [tr("overview_scans_output")] * 3)
    finally:
        overview.shutdown()
        overview.deleteLater()


@pytest.mark.parametrize("kind", ["folders", "csv", "html", "changes"])
def test_missing_pending_input_explains_how_to_retry_the_same_output(
        qapp, compared_tabs, files, tmp_path, monkeypatch, kind):
    first, second, source, notices = compared_tabs
    pending = tmp_path / "opening.json"
    inputs = first.results.changes.report_inputs()
    monkeypatch.setattr(first.results.changes, "report_inputs", lambda: (*inputs, str(pending)))
    output = tmp_path / "previous.report"
    output.write_bytes(b"keep")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(output), ""))
    overview = ScanOverviewDialog("B", second)
    overview.add_files([str(path) for path in files])
    _wait(qapp, lambda: overview._current is None)
    dialog = SavedChangesDialog(overview._scans, "B", overview) if kind == "changes" else overview
    _wait(qapp, lambda: dialog._current is None)

    def save():
        if kind == "folders":
            second.export_results(kind)
            _wait_exports(qapp, second)
        else:
            button = dialog.html if kind == "html" else dialog.csv
            assert button.isEnabled()
            button.click()
            _wait(qapp, lambda: dialog._current is None)

    try:
        save()
        assert output.read_bytes() == b"keep"
        message = notices[0] if kind == "folders" else dialog.status.text()
        assert tr("overview_scans_output") not in message
        assert tr("report_source_unavailable") in message
        notices.clear()
        pending.write_bytes(source.read_bytes())
        save()
        assert output.read_bytes() != b"keep" and source.read_bytes() == pending.read_bytes() and not notices
    finally:
        overview.shutdown()
        overview.deleteLater()


@pytest.mark.parametrize("quit_workspace", [True, False])
def test_save_dialog_discards_a_late_selection_only_if_its_tab_closes(
        workspace, qapp, compared_tabs, tmp_path, monkeypatch, quit_workspace):
    _, second, _, notices = compared_tabs
    target = tmp_path / "report.csv"
    target.write_bytes(b"old report")

    def choose(*_):
        if quit_workspace:
            workspace.quit_application()
            _wait(qapp, lambda: workspace._close_ready)
        else:
            workspace.close_tab(0)
            _wait(qapp, lambda: workspace.tabs.count() == 1)
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    second.export_results("folders")
    _wait_exports(qapp, second)
    assert not notices
    if quit_workspace:
        assert workspace._close_ready and target.read_bytes() == b"old report"
    else:
        assert target.read_bytes().startswith(b"\xef\xbb\xbfpath,")


def test_save_dialog_ignores_a_selection_after_its_parent_is_deleted(qapp, monkeypatch):
    parent = QWidget()

    def choose(*_):
        parent.deleteLater()
        QCoreApplication.sendPostedEvents(parent, QEvent.Type.DeferredDelete)
        return "report.csv", ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    assert choose_report(parent, "Export", "report.csv", "*.csv") == ("", ())


def test_save_dialog_keeps_the_comparison_shown_when_opened(window, qapp, compared, monkeypatch):
    source, notices = compared
    original = source.read_bytes()

    def choose(*_):
        window.results.changes.stop_comparing()
        return str(source), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    window.export_results("folders")
    _wait_exports(qapp, window)
    assert source.read_bytes() == original and len(notices) == 1


@pytest.mark.parametrize("during_chooser", [False, True])
def test_deferred_list_protects_a_peer_comparison_at_selection_and_resumption(
        qapp, compared_tabs, monkeypatch, during_chooser):
    first, second, source, notices = compared_tabs
    original = source.read_bytes()
    first.results.changes.stop_comparing()
    second.results.tabs.setCurrentIndex(LARGEST_TAB)

    def choose(*_):
        if during_chooser:
            first.results.compare_with(str(source))
        return str(source), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    monkeypatch.setattr(second.results, "advice_arriving", lambda _view: True)
    second.export_list()
    if during_chooser:
        first.results.changes.stop_comparing()
    else:
        first.results.compare_with(str(source))
    monkeypatch.setattr(second.results, "advice_arriving", lambda _view: False)
    second.results.cleanup.summary_changed.emit()
    _wait_exports(qapp, second)
    assert source.read_bytes() == original and len(notices) == 1


def test_export_workers_refuse_the_active_scan(window, qapp, compared, monkeypatch):
    source, notices = compared
    previous = source.read_bytes()
    window.results.charts.set_mode("sunburst")
    gui_thread = threading.get_ident()
    checked_on = []
    check = export.check_report_target

    def record(*args, **kwargs):
        checked_on.append(threading.get_ident())
        return check(*args, **kwargs)

    def execute(dialog):
        _wait(qapp, lambda: not dialog.worker.isRunning())
        notices.append(dialog.status.text())
        dialog.reject()
        return 0

    monkeypatch.setattr(export, "check_report_target", record)
    monkeypatch.setattr(ReportDialog, "exec", execute)
    for action, *args in (
        (window.export_list,), (window.export_results, "folders"), (window.export_results, "largest"),
        (window.export_results, "json"), (window.export_chart, "png"), (window.export_chart, "svg"),
        (window.export_view_pdf,), (window.export_report, "html"), (window.export_report, "page"),
        (window.export_report, "xlsx"), (window.export_report, "inventory"),
    ):
        notices.clear()
        checked_on.clear()
        case = (action.__name__, args)
        action(*args)
        _wait_exports(qapp, window)
        assert source.read_bytes() == previous, case
        assert notices == [tr("export_failed", reason=tr("overview_scans_output"))], case
        assert checked_on and gui_thread not in checked_on, case


@pytest.mark.parametrize("kind", ["svg", "pdf"])
def test_graphic_export_rechecks_moved_inputs_after_drawing(window, qapp, compared, tmp_path, monkeypatch, kind):
    source, notices = compared
    target = tmp_path / f"chart.{kind}"
    previous = source.read_bytes()
    files = set(tmp_path.iterdir())
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    if kind == "svg":
        class MoveOnWrite(graphics_export.QSaveFile):
            def write(self, data):
                count = super().write(data)
                source.rename(target)
                return count

        monkeypatch.setattr(graphics_export, "QSaveFile", MoveOnWrite)
        window.results.charts.set_mode("sunburst")
        window.export_chart(kind)
    else:
        draw = printing.print_view

        def relocate(*args):
            draw(*args)
            source.rename(target)

        monkeypatch.setattr(printing, "print_view", relocate)
        window.export_view_pdf()
    _wait_exports(qapp, window)
    assert target.read_bytes() == previous and set(tmp_path.iterdir()) == (files - {source}) | {target}
    assert notices == [tr("export_failed", reason=tr("overview_scans_output"))]


def test_export_protects_both_the_previous_and_loading_file(window, qapp, compared, tmp_path, monkeypatch):
    source, notices = compared
    next_file = tmp_path / "other.json"
    previous = source.read_bytes()
    next_file.write_bytes(previous)
    entered, resume = threading.Event(), threading.Event()
    load = scan_worker.load_saved

    def held(*args, **kwargs):
        entered.set()
        assert resume.wait(10)
        return load(*args, **kwargs)

    monkeypatch.setattr(scan_worker, "load_saved", held)
    try:
        window.results.compare_with(str(next_file))
        _wait(qapp, entered.is_set)
        for path in (source, next_file):
            monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_, path=path: (str(path), ""))
            window.export_results("folders")
            _wait_exports(qapp, window)
            assert path.read_bytes() == previous
        assert len(notices) == 2
    finally:
        resume.set()
    _wait(qapp, lambda: not window.results.changes.busy)
    window.results.changes.stop_comparing()
    window.export_results("folders")
    _wait_exports(qapp, window)
    assert next_file.read_bytes().startswith(b"\xef\xbb\xbfpath,") and len(notices) == 2


@pytest.mark.parametrize("replace_name", [False, True])
def test_renamed_scan_stays_protected_during_comparison(window, qapp, compared, tmp_path, monkeypatch, replace_name):
    source, notices = compared
    opening = tmp_path / "next.json"
    original = source.read_bytes()
    opening.write_bytes(original)
    entered, resume = threading.Event(), threading.Event()
    coverage = scan_worker.coverage_of

    def hold_comparison(*args, **kwargs):
        entered.set()
        assert resume.wait(10)
        return coverage(*args, **kwargs)

    def save(path):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
        window.export_results("folders")
        _wait_exports(qapp, window)

    monkeypatch.setattr(scan_worker, "coverage_of", hold_comparison)
    try:
        window.results.compare_with(str(opening))
        _wait(qapp, entered.is_set)
        moved = opening.rename(tmp_path / "moved.json")
        if replace_name:
            opening.write_bytes(b"a new file")
        separate = tmp_path / "other.csv"
        separate.write_bytes(b"old report")
        save(separate)
        assert separate.read_bytes().startswith(b"\xef\xbb\xbfpath,") and not notices
        save(moved)
        save(opening)
        assert moved.read_bytes() == original
        assert (opening.read_bytes() == b"a new file" if replace_name else not opening.exists())
        assert notices == [tr("export_failed", reason=tr("overview_scans_output"))] * 2
    finally:
        resume.set()
    _wait(qapp, lambda: not window.results.changes.busy)


def test_export_protects_a_history_scan_queued_for_rescan(window, qapp, compared, tmp_path, monkeypatch):
    _, notices = compared
    entry = ScanHistory(tmp_path / "history").save(window.results.outcome.result.root)
    prior = entry.path.read_bytes()
    window.results.compare_saved(load_history(entry))
    _wait(qapp, lambda: not window.results.changes.busy)
    window.results.changes.set_root(None)
    alias = tmp_path / "other.csv"
    alias.hardlink_to(entry.path)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(alias), ""))
    window.export_results("largest")
    _wait_exports(qapp, window)
    assert alias.read_bytes() == prior and alias.samefile(entry.path)
    assert len(notices) == 1


def test_delayed_list_export_keeps_the_input_selected_when_requested(window, qapp, compared, monkeypatch):
    source, notices = compared
    original = source.read_bytes()
    window.results.tabs.setCurrentIndex(LARGEST_TAB)
    monkeypatch.setattr(window.results, "advice_arriving", lambda _view: True)
    window.export_list()
    window.results.changes.stop_comparing()
    monkeypatch.setattr(window.results, "advice_arriving", lambda _view: False)
    window.results.cleanup.summary_changed.emit()
    _wait_exports(qapp, window)
    assert source.read_bytes() == original
    assert len(notices) == 1
