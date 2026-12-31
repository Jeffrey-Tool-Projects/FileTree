"""A saved comparison keeps growth limits for its own pair and exports the measurements it showed."""

from dataclasses import replace
from pathlib import Path
import re
import zipfile

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QWidget

from test_gui import _wait
from test_saved_changes import _click, open_dialog as open_dialog, scans as scans  # noqa: PLC0414
from test_scan_overview import _check_comparison_navigation
from je_file_tree.core.growth import GrowthRule
from je_file_tree.core.scan_overview import import_scan
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.saved_growth import GrowthPreview, SavedGrowthDialog


@pytest.fixture
def editor(qapp, scans):
    parent = QWidget()
    dialog = SavedGrowthDialog(scans[0].scan, scans[1].scan, GrowthPreview(), parent, selected="Strasse/2026")
    yield dialog
    dialog.reject()
    parent.deleteLater()


def test_scope_input_follows_the_keyboard_and_rejects_unfinished_limits(qapp, editor):
    editor.show()
    editor.editor.setFocus()
    editor.editor.setPlainText("600")
    qapp.processEvents()
    QTest.keyClick(editor.editor, Qt.Key.Key_Tab)
    assert editor.focusWidget() is editor.insert
    QTest.keyClick(editor.insert, Qt.Key.Key_Space)
    assert editor.editor.hasFocus() and editor.editor.toPlainText() == "600\nStrasse/2026="
    assert not editor.apply.isEnabled() and editor.status.text() == tr("saved_limit_invalid", line=2)
    QTest.keyClicks(editor.editor, "1.5KiB")
    assert editor.apply.isEnabled()
    assert editor.preview.rules == (GrowthRule("", 600), GrowthRule("Strasse/2026", 1536))
    assert [row.over_by for row in editor.model.rows()] == [0, 1464]
    assert editor.model.index(0, 1).data() == tr("budget_within")
    assert tr("budget_over") in editor.model.index(1, 1).data()
    _check_comparison_navigation(editor.table, qapp)
    QTest.keyClick(editor.table, Qt.Key.Key_Escape)
    assert not editor.isVisible() and not editor.result()


def test_entered_limits_distinguish_missing_empty_shrinking_and_deeper_folders(editor):
    editor.editor.setPlainText("Strasse=500B\n\nold=0\nnew=0\nmissing=1\nwith=equals=2K\n")
    assert editor.apply.isEnabled() and editor.model.rowCount() == 5
    assert [row.change for row in editor.model.rows()] == [500, 0, 0, None, None]
    assert editor.model.index(1, 5).data() == tr("changes_gone")
    assert editor.model.index(2, 4).data() == tr("changes_new")
    assert tr("delta_unknown_path") in editor.model.index(3, 1).data()
    assert editor.preview.checks[-1].path == "with=equals"
    assert editor.status.text() == tr("saved_limit_stats", count="5", over="0", unknown="2")


@pytest.mark.parametrize("line", ["=1", "/dir=10", "../dir=0", "path/../dir=1", "-1", "1.2B", "dist=",
                                  "not-a-number", "bad=1e900", "dist=8PiB"])
def test_invalid_line_does_not_leave_a_stale_success(editor, line):
    editor.editor.setPlainText("1KiB")
    assert editor.apply.isEnabled()
    editor.editor.setPlainText("1KiB\n\n" + line)
    assert editor.status.text() == tr("saved_limit_invalid", line=3)
    assert not editor.apply.isEnabled() and not editor.preview.checks and not editor.model.rows()


@pytest.mark.parametrize("text", ["1GiB\n2", "dist=3\n./dist/=2", "dist/app=3\ndist\\app=4"])
def test_repeated_normalized_scope_rejects_the_draft(editor, text):
    editor.editor.setPlainText(text)
    assert not editor.apply.isEnabled() and editor.status.text() == tr("saved_limit_duplicate", line=2)
    editor.editor.clear()
    assert editor.apply.isEnabled() and editor.preview == GrowthPreview()


@pytest.mark.parametrize("path", ["", "dir\nprivate=50", "dir\rother", "a\u2028b", "a\xa0b", "name\udcff",
                                  "a\\b", "../a", "one\0two"])
def test_selection_cannot_insert_a_different_or_extra_limit(qapp, scans, path):
    parent = QWidget()
    d = SavedGrowthDialog(scans[0].scan, scans[1].scan, GrowthPreview(), parent, selected=path)
    assert d.insert.isHidden()
    parent.deleteLater()


def test_combined_only_accepts_whole_limit_and_shallow_snapshot_keeps_unknown_depth(qapp, scans):
    parent = QWidget()
    old, new = [item.scan for item in scans[:2]]
    combined = SavedGrowthDialog(replace(old, root=None), replace(new, root=None), GrowthPreview(), parent,
                                 selected="Strasse")
    combined.editor.setPlainText("550")
    assert combined.apply.isEnabled() and combined.preview.checks[0].over_by == 50
    assert combined.insert.isHidden()
    combined.editor.setPlainText("Strasse=550")
    assert not combined.apply.isEnabled() and combined.status.text() == tr("saved_limit_scope", line=1)
    limited = SavedGrowthDialog(replace(old, max_depth=1), new, GrowthPreview(), parent)
    limited.editor.setPlainText("Strasse/2026=0")
    assert limited.preview.checks[0].reason == "before_depth_limit"
    assert tr("delta_depth") in limited.model.index(0, 1).data()
    assert tr("column_before") in limited.model.index(0, 1).data()
    parent.deleteLater()


def _edit(d, monkeypatch, text, *, accept=True):
    opened = []

    def edit(dialog):
        opened.append((dialog.editor.toPlainText(), dialog._selected))
        dialog.editor.setPlainText(text)
        return int(accept and dialog.apply.isEnabled())

    with monkeypatch.context() as patch:
        patch.setattr(SavedGrowthDialog, "exec", edit)
        d.limits.click()
    return opened[0]


def test_apply_cancel_swap_and_clear_keep_limits_private_to_each_pair(qapp, scans, open_dialog, monkeypatch):
    d = open_dialog(scans)
    d.table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    d.table.selectRow(0)
    first = d._request.preview
    limits = "1KiB\nStrasse/2026=100\nmissing=0"
    assert _edit(d, monkeypatch, limits) == ("", "Strasse/2026")
    assert d._request.preview is first and d.table.selectionModel().selectedRows()[0].row() == 0
    original = d._request.growth
    assert original.summary() in d.summary.text() and original.checks[1].over_by == 2900
    assert _edit(d, monkeypatch, "0", accept=False) == (limits, "Strasse/2026")
    assert d._request.growth == original and d._request.preview is first
    _click(qapp, d, d.swap)
    assert d._request.growth.text == limits
    assert [row.change for row in d._request.growth.checks] == [-600, -3000, None]
    d.after.setCurrentIndex(1)
    assert not d.limits.isEnabled()
    d.after.setCurrentIndex(2)
    assert d.limits.isEnabled() and d._request.growth == GrowthPreview()
    _edit(d, monkeypatch, "2MiB")
    d.after.setCurrentIndex(0)
    _click(qapp, d, d.swap)
    assert d._request.growth == original
    assert _edit(d, monkeypatch, "")[0] == limits
    _click(qapp, d, d.swap)
    assert d._request.growth == GrowthPreview()
    d.after.setCurrentIndex(2)
    assert d._request.growth.text == "2MiB"
    assert open_dialog(scans)._request.growth == GrowthPreview()


@pytest.mark.parametrize("shared", [True, False])
def test_html_keeps_limits_when_no_changes_are_visible(qapp, scans, open_dialog, tmp_path, monkeypatch, shared):
    d = open_dialog(scans)
    _edit(d, monkeypatch, "0\nStrasse/2026=3000\nprivate-path=12")
    d.path.setText("no-such-folder")
    d.depth.setValue(0)
    d.breakdown.setChecked(True)
    _click(qapp, d, d.apply)
    assert not d.model.rows() and d.html.isEnabled() and not d.csv.isEnabled()
    assert d._request.growth.checks[1].change == 3000
    target = tmp_path / "preview.html"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    if shared:
        d.html.shared.trigger()
        _wait(qapp, lambda: d._current is None)
    else:
        _click(qapp, d, d.html)
    text = target.read_text("utf-8")
    assert text.count('<th scope="row">') == 3
    assert all(tr(key) in text for key in ("budget_over", "budget_within", "delta_unknown_path", "delta_empty"))
    for path in ("Strasse/2026", "private-path", "no-such-folder"):
        assert (path in text) != shared
    _click(qapp, d, d.reset)
    assert len(d._request.growth.checks) == 3


def test_example_is_identical_in_the_tutorial_zip_and_window(open_dialog, monkeypatch):
    promo = Path(__file__).resolve().parents[1] / "Description/Promo"
    page = (promo / "introduction_zh_TW.html").read_text(encoding="utf8")
    example, = re.findall(r'<pre data-copy="複製增量上限">([^<]+)</pre>', page)
    assert example == "1GiB\nArtifacts=200MiB"
    with zipfile.ZipFile(promo / "FileTree_Build_Check_zh-TW.zip") as archive:
        assert example in archive.read("FileTree-Build-Check/README_zh-TW.md").decode("utf8")
    d = open_dialog([import_scan(promo / "FileTree-Build-Check" / f"{stem}.json") for stem in ("old", "today")])
    _edit(d, monkeypatch, example)
    whole, output = d._request.growth.checks
    assert whole.change == output.change == 27 * 2 ** 30
    assert whole.over_by == 26 * 2 ** 30 and output.over_by == output.change - 200 * 2 ** 20


def test_limits_dialog_closes_when_its_owner_is_shut_down(open_dialog, scans):
    d = open_dialog(scans)
    d.show()
    opened = []

    def close_owner():
        child = d.findChild(SavedGrowthDialog)
        if child is not None:
            child.editor.setPlainText("1GiB")
            opened.append(child.isVisible())
        d.shutdown(wait=False)

    QTimer.singleShot(0, close_owner)
    d.limits.click()
    assert opened == [True] and d._closed and not d._limits
    assert not any(child.isVisible() for child in d.findChildren(SavedGrowthDialog))
    d.reject()
