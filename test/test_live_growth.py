"""Live limits stay attached to the displayed comparison, with cancellable lookups off the UI thread."""

from dataclasses import replace
import threading

import pytest
from PySide6.QtCore import QThread, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QHBoxLayout

from conftest import make_tree
from test_gui import _wait
from test_scan_overview import _save
from je_file_tree.core.compare import load_saved
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui import live_growth
from je_file_tree.gui.change_filters import ChangeView
from je_file_tree.gui.changes_panel import ChangesPanel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_parts import _table
from je_file_tree.gui.tables import ChangesModel, TableSortProxy
from je_file_tree.gui.text_size import text_size_controller


@pytest.fixture
def panel(qapp, tmp_path):
    root = tmp_path / "private"
    root.mkdir()
    make_tree(root, {"dist": {"assets": {"file": b"+" * 120}}, "same": {"test": b"x"}, "empty": {}})
    before = _save(tmp_path / "before.json", {"dist": (20, {"assets": 20}), "same": 1, "removed": 512})
    model = ChangesModel()
    proxy = TableSortProxy(model)
    proxy.setSourceModel(model)
    widget = ChangesPanel(_table(proxy), model)
    widget.resize(950, 440)
    widget.set_root(scan(root).root)
    widget.compare_saved(load_saved(before))
    widget.show()
    _wait(qapp, lambda: not widget.busy)
    try:
        yield widget
    finally:
        widget.stop(wait=True)
        widget.close()
        widget.deleteLater()
        qapp.processEvents()


def _edit(panel, qapp):
    assert panel.limits_button.isEnabled()
    panel.limits_button.click()
    dialog = panel._growth_dialog
    assert dialog is not None and dialog.isVisible()
    _wait(qapp, dialog.editor.hasFocus)
    return dialog


def _apply(panel, qapp, text):
    dialog = _edit(panel, qapp)
    dialog.editor.setPlainText(text)
    _wait(qapp, dialog.apply.isEnabled)
    preview = dialog.preview
    dialog.apply.click()
    _wait(qapp, lambda: panel._growth_dialog is None)
    return preview


def test_limits_compact_only_complete_results_and_retain_the_full_label(panel, qapp):
    path = "D:\\" + "project\\" * 42 + "A&B\\<release>"
    panel.compare_saved(replace(panel.saved, root=path))
    _wait(qapp, lambda: not panel.busy)
    label = panel.summary
    assert label._wrapped(265).text() == label.text()
    report = _apply(panel, qapp, "dist=99\nmissing=1")
    controller = text_size_controller()
    original = controller.choice
    try:
        controller.apply(200, panel)
        panel.resize(615, 424)
        qapp.processEvents()
        assert path in label.text() and "A&amp;B\\&lt;release&gt;" in label.toolTip()
        assert panel._commands.direction() == QHBoxLayout.Direction.TopToBottom
        assert panel.html.text() == "HTML…"
        short = label._wrapped(265).text()
        assert report.summary() in short and len(short) < len(label.text())
        assert label._wrapped(label.fontMetrics().horizontalAdvance(label.text()) + 100).text() == label.text()
        panel.set_root(panel._root, partial=True)
        _wait(qapp, lambda: not panel.busy)
        assert panel.incomplete and label._wrapped(265).text() == label.text()
    finally:
        controller.apply(original, panel)


def test_failed_replacement_preserves_visible_limits_but_releases_an_abandoned_rescan(panel, qapp, tmp_path):
    before = panel.saved
    preview = _apply(panel, qapp, "dist=100")
    missing = str(tmp_path / "not-here.json")
    failures = []
    panel.failed.connect(failures.append)
    panel.open(missing)
    _wait(qapp, lambda: not panel.busy)
    assert failures and panel.saved is before and panel._limits.preview == preview
    root = panel._root
    panel.set_root(None)
    panel.open(missing)
    panel.set_root(root)
    _wait(qapp, lambda: not panel.busy)
    assert len(failures) == 2 and panel.saved is None and panel._limits is None
    assert not panel.limits_button.isEnabled() and panel.html_writer() is None


def test_draft_cannot_close_early_or_follow_a_late_accept_into_a_new_comparison(panel, qapp):
    dialog = _edit(panel, qapp)
    dialog.editor.setPlainText("dist=")
    dialog.accept()
    assert dialog.isVisible() and panel._growth_dialog is dialog
    dialog.editor.setPlainText("dist=32")
    dialog.accept()
    assert dialog.isVisible() and not dialog.apply.isEnabled()
    _wait(qapp, dialog.apply.isEnabled)
    # Hold the last join until the new result has replaced the baseline.
    blocker = QThread(dialog)
    blocker.start()
    try:
        dialog.accept()
        assert panel._growth_dialog is dialog and not dialog.isEnabled()
        panel.compare_saved(replace(panel.saved, saved="new source"))
        _wait(qapp, lambda: not panel.busy)
        assert panel.saved.saved == "new source"
    finally:
        blocker.quit()
        blocker.wait(5000)
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert panel._limits is None


def test_live_limits_reuse_coverage_keep_the_selected_row_and_capture_html(panel, qapp, tmp_path, monkeypatch):
    visits = []
    real = live_growth.check_growth

    def record(*args, **options):
        visits.append((threading.current_thread() is threading.main_thread(), options["coverage"]))
        return real(*args, **options)

    monkeypatch.setattr(live_growth, "check_growth", record)
    index = next(i for i, item in enumerate(panel.model.rows()) if item.path == "dist/assets")
    panel.table.selectRow(index)
    selected = panel.table.selectionModel().selectedRows()[0]
    rows = panel.changes
    dialog = _edit(panel, qapp)
    dialog.editor.setPlainText("0\nsame=0\nmissing=5")
    assert dialog.insert.isVisible()
    dialog.insert.click()
    assert dialog.editor.toPlainText().endswith("dist/assets=")
    assert not dialog.apply.isEnabled() and not dialog.model.rows()
    dialog.editor.insertPlainText("99")
    assert not dialog.apply.isEnabled()
    _wait(qapp, dialog.apply.isEnabled)
    assert visits == [(False, panel._coverage)]
    preview = dialog.preview
    assert [row.over_by for row in preview.checks] == [0, 0, None, 1]
    dialog.apply.click()
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert panel._limits.preview == preview and preview.summary() in panel.summary.text()
    assert panel.changes is rows and panel.table.selectionModel().selectedRows() == [selected]
    writer = panel.html_writer(shared=True)
    assert writer is not None
    _apply(panel, qapp, "")
    assert panel._limits is None and preview.summary() not in panel.summary.text()
    target = tmp_path / "changes.html"
    assert writer(target) == len(rows)
    html = target.read_text("utf8")
    assert tr("budget_over") in html and tr("delta_unknown_path") in html
    assert all(name not in html for name in ("dist/assets", "missing=5", "private", "before.json"))
    assert html.count(">" + tr("delta_folder_id", number=3) + "</bdi>") == 2


def test_only_the_last_draft_can_publish_even_if_a_cancelled_worker_returns(panel, qapp, monkeypatch):
    started, release = threading.Event(), threading.Event()
    invocations = []
    real = live_growth.check_growth

    def slow(*args, **kwargs):
        invocations.append(args[2][0].limit)
        output = real(*args, **kwargs)
        if len(invocations) == 1:
            started.set()
            release.wait(5)
        return output

    monkeypatch.setattr(live_growth, "check_growth", slow)
    d = _edit(panel, qapp)
    published = []
    d._lookup.ready.connect(published.append)
    d.editor.setPlainText("dist=1")
    try:
        _wait(qapp, started.is_set)
        first = d._lookup._current
        d.editor.setPlainText("dist=10")
        d.editor.setPlainText("dist=100")
        _wait(qapp, lambda: not d._lookup._timer.isActive())
        assert invocations == [1] and first.cancel.is_set()
        assert not d.apply.isEnabled() and not d.model.rows()
    finally:
        release.set()
    _wait(qapp, d.apply.isEnabled)
    assert invocations == [1, 100] and len(published) == 1
    assert d.preview.checks[0].over_by == 0 and d.preview.checks[0].limit == 100
    QTest.keyClick(d.editor, Qt.Key.Key_Escape)
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert panel._limits is None


def test_changes_in_depth_rescan_and_scope_never_reuse_stale_checks(panel, qapp, tmp_path):
    first = _apply(panel, qapp, "dist/assets=100")
    assert first.checks[0].change == 100 and first.checks[0].over_by == 0
    panel._apply(ChangeView(depth=0, breakdown=True))
    _wait(qapp, lambda: not panel.busy)
    assert panel._limits.preview == first and panel.model.rowCount() == 1
    panel.set_root(None)
    assert not panel.limits_button.isEnabled() and not panel.html_writer()
    (tmp_path / "private/dist/assets/new").write_bytes(b"new")
    panel.set_root(scan(tmp_path / "private").root)
    _wait(qapp, lambda: not panel.busy)
    assert panel._limits.preview.checks[0].over_by == 3
    assert first.summary() not in panel.summary.text()
    panel.compare_saved(replace(panel.saved, saved="another"))
    _wait(qapp, lambda: not panel.busy)
    assert panel._limits is None
    _apply(panel, qapp, "dist=1")
    other = tmp_path / "other"
    other.mkdir()
    panel.set_root(scan(other).root)
    _wait(qapp, lambda: not panel.busy)
    assert panel._limits is None


@pytest.mark.parametrize("interrupted", [True, False])
def test_live_coverage_distinguishes_skipped_and_interrupted_scans(panel, qapp, tmp_path, interrupted):
    current = scan(tmp_path / "private", options=ScanOptions(exclude=("dist",)))
    panel.set_root(current.root, partial=interrupted)
    _wait(qapp, lambda: not panel.busy)
    report = _apply(panel, qapp, "0\ndist=0\nsame=0")
    reasons = [row.reason for row in report.checks]
    assert reasons == (["after_interrupted"] * 3 if interrupted else ["after_incomplete", "after_incomplete", None])
    assert report.checks[0].change is None and report.checks[1].over_by is None
    assert report.summary() in panel.summary.text()


def test_combined_baseline_only_applies_to_the_same_set_of_roots(panel, qapp, tmp_path):
    saved = replace(panel.saved, root=None)
    new = tmp_path / "extra"
    new.mkdir()
    panel.stop_comparing()
    panel.set_root(scan_roots([tmp_path / "private", new]).root)
    panel.compare_saved(saved)
    _wait(qapp, lambda: not panel.busy)
    d = _edit(panel, qapp)
    d.editor.setPlainText("dist=10")
    assert not d.apply.isEnabled() and d.status.text() == tr("saved_limit_scope", line=1)
    d.editor.setPlainText("10")
    _wait(qapp, d.apply.isEnabled)
    d.apply.click()
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert panel._limits.preview.checks[0].change == 121 - saved.size
    third = tmp_path / "third"
    third.mkdir()
    panel.set_root(scan_roots([tmp_path / "private", third]).root)
    _wait(qapp, lambda: not panel.busy)
    assert panel._limits is None


def test_failed_check_keeps_previous_limits_and_accepts_corrections(panel, qapp, monkeypatch):
    initial = _apply(panel, qapp, "dist=10")
    d = _edit(panel, qapp)
    assert d.preview == initial and d.apply.isEnabled()

    def fail(*args, **kwargs):
        raise RuntimeError("test-lookup-failure")

    with monkeypatch.context() as patch:
        patch.setattr(live_growth, "check_growth", fail)
        d.editor.setPlainText("dist=20")
        _wait(qapp, lambda: "test-lookup-failure" in d.status.text())
        assert not d.model.rows() and not d.apply.isEnabled()
    d.editor.setPlainText("dist=30")
    _wait(qapp, d.apply.isEnabled)
    assert d.preview.checks[0].over_by == 70
    d.reject()
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert panel._limits.preview == initial


@pytest.mark.parametrize("action", ["close", "other", "stop"])
def test_quitting_or_replacing_the_tree_stops_a_late_lookup(panel, qapp, monkeypatch, action):
    started, cancelled = threading.Event(), threading.Event()
    real = live_growth.check_growth

    def blocked(*args, **options):
        result = real(*args, **options)
        started.set()
        if options["cancel"].wait(4):
            cancelled.set()
        return result

    monkeypatch.setattr(live_growth, "check_growth", blocked)
    d = _edit(panel, qapp)
    d.editor.setPlainText("dist=1")
    _wait(qapp, started.is_set)
    if action == "close":
        panel.stop(wait=True)
    elif action == "other":
        panel.compare_saved(replace(panel.saved, saved="replacement"))
    else:
        panel.stop_comparing()
    _wait(qapp, lambda: not panel.busy and panel._growth_dialog is None)
    assert cancelled.is_set() and panel._limits is None
    assert not any(worker.isRunning() for worker in panel.findChildren(QThread))
