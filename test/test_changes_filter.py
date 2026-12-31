"""The live comparison filters its visible model without opening the saved file again."""

import csv
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from conftest import make_tree
from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - shared fixture
from test_scan_overview import _save
from je_file_tree.core.compare import SavedFolder, SavedScan
from je_file_tree.core.export import spreadsheet_text
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.change_colours import GREW_LOT, SAME
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tree_model import NODE_ROLE
from je_file_tree.gui.treemap_widget import BY_CHANGE


@pytest.fixture
def comparison(window, qapp, tmp_path):
    make_tree(tmp_path, {"today": {"Photos": {"Trips": {"a": b"x" * 2048}, "New": {}}, "Music": {}}})
    old = _save(tmp_path / "old.json", {"Photos": (512, {"Trips": 512, "Gone": 0}), "Music": 4096})
    window.show()
    _scanned(window, qapp, tmp_path / "today")
    window.results.compare_with(str(old))
    panel = window.results.changes
    _wait(qapp, lambda: not panel.busy)
    old.rename(tmp_path / "away.json")
    return panel


def _edit(panel, qapp):
    panel.filter_button.click()
    dialog = qapp.activeModalWidget()
    assert dialog is not None and dialog.parent() is panel
    return dialog


def _paths(panel):
    return [row.path for row in panel.model.rows()]


def test_distinct_byte_totals_follow_the_chosen_depth_even_after_the_json_moves(comparison, window, qapp):
    panel = comparison
    first = panel.saved
    dialog = _edit(panel, qapp)
    dialog.breakdown.setChecked(True)
    dialog.apply.click()
    assert panel.busy and not panel.filter_button.isEnabled() and window.results.current_list() is None
    _wait(qapp, lambda: not panel.busy)
    assert panel.breakdown and panel.depth is None and panel.saved is first
    assert tr("saved_breakdown_hint") in panel.summary.text()
    assert set(_paths(panel)) == {"Photos/Trips", "Photos/New", "Photos/Gone", "Music"}
    assert sum(row.change for row in panel.changes) == 2048 - (4096 + 512)
    photos = next(node for node in window.results.tree_model.root.children if node.name == "Photos")
    charts = window.results.charts
    charts.set_colour_mode(BY_CHANGE)
    window.results._update_chart_controls()
    assert charts.treemap.change_colours.kind(photos) == SAME
    assert tr("saved_breakdown_hint") in window.results._legend.toolTip()
    dialog = _edit(panel, qapp)
    assert dialog.breakdown.isChecked() and dialog.depth.value() == -1
    dialog.depth.setValue(1)
    dialog.path.setText("Photos")
    dialog.apply.click()
    _wait(qapp, lambda: not panel.busy)
    assert panel.depth == 1 and _paths(panel) == ["Photos"]
    assert {row.path: row.change for row in panel.changes} == {"Music": -4096, "Photos": 1536}
    assert charts.treemap.change_colours.kind(photos) == GREW_LOT
    assert tr("change_colour_unconfirmed") in [label.accessibleName() for label in window.results._legend.labels()]
    assert tr("changes_depth", depth="1") in panel.summary.text()
    panel.clear_button.click()
    _wait(qapp, lambda: not panel.busy)
    assert not panel.breakdown and panel.depth is None and len(_paths(panel)) == 6
    assert tr("saved_breakdown_hint") not in panel.summary.text()


def test_root_only_depth_survives_rescan_and_export_uses_just_the_published_rows(
        comparison, window, qapp, tmp_path, monkeypatch):
    panel = comparison
    dialog = _edit(panel, qapp)
    dialog.depth.setValue(0)
    dialog.breakdown.setChecked(True)
    dialog.apply.click()
    _wait(qapp, lambda: not panel.busy)
    assert panel.depth == 0 and _paths(panel) == [""]
    (tmp_path / "today" / "extra").write_bytes(b"y" * 60)
    window.rescan()
    _wait(qapp, lambda: window.results.outcome is not None and panel.saved is not None and not panel.busy)
    assert panel.depth == 0 and panel.breakdown and _paths(panel) == [""]
    assert panel.changes[0].after == 2108
    dialog = _edit(panel, qapp)
    dialog.depth.setValue(1)
    dialog.path.setText("photos")
    dialog.apply.click()
    _wait(qapp, lambda: not panel.busy)
    assert _paths(panel) == ["Photos"]
    target = tmp_path / "visible.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    window.results.tabs.setCurrentWidget(panel)
    window.export_list()
    _wait(qapp, lambda: not window._captures and not window._exports)
    with target.open(encoding="utf-8-sig", newline="") as stream:
        header, visible = csv.reader(stream)
    assert len(header) == len(visible) == 4
    assert visible == [spreadsheet_text(panel.table.model().index(0, i).data()) for i in range(4)]


def test_preview_uses_the_shallower_snapshot_but_retains_the_user_request(comparison, qapp):
    panel = comparison
    original = panel.saved
    panel.compare_saved(replace(original, max_depth=1))
    _wait(qapp, lambda: not panel.busy)
    dialog = _edit(panel, qapp)
    dialog.depth.setValue(3)
    dialog.apply.click()
    _wait(qapp, lambda: not panel.busy)
    assert panel.depth == 1 and "Photos/Trips" not in _paths(panel)
    assert tr("changes_depth", depth="1") in panel.summary.text()
    panel.compare_saved(original)
    _wait(qapp, lambda: not panel.busy)
    assert panel.depth == 3 and "Photos/Trips" in _paths(panel)
    dialog = _edit(panel, qapp)
    assert dialog.depth.value() == 3
    dialog.breakdown.setChecked(True)
    dialog.reject()
    assert not panel.breakdown
    panel.stop_comparing()
    panel.compare_saved(original)
    _wait(qapp, lambda: not panel.busy)
    assert panel.depth is None and not panel.breakdown


def test_live_html_keeps_the_requested_comparison_when_the_file_dialog_changes_tabs(
        comparison, window, qapp, tmp_path, monkeypatch):
    panel = comparison
    dialog = _edit(panel, qapp)
    dialog.depth.setValue(1)
    dialog.path.setText("photos")
    dialog.breakdown.setChecked(True)
    dialog.apply.click()
    assert not panel.html.isEnabled() and panel.html_writer() is None
    _wait(qapp, lambda: not panel.busy)
    target = tmp_path / "report.html"

    def choose(*_args):
        panel.stop_comparing()
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    panel.html.click()
    _wait(qapp, lambda: not window._exports)
    text = target.read_text("utf-8")
    assert tr("saved_breakdown_hint") in text
    assert ">Photos</bdi>" in text and ">Music</bdi>" not in text
    assert tr("saved_matches", shown="1", count="1") in text
    assert 'title="+1,536 B"' in text and 'title="-2,560 B"' in text
    assert panel.saved is None and panel.html_writer() is None


def test_live_shared_action_hides_names_without_altering_the_next_export(
        comparison, window, qapp, tmp_path, monkeypatch):
    panel = comparison
    chosen = []

    def choose(_parent, title, name, _file_filter):
        chosen.append((title, name))
        return str(tmp_path / name), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    assert panel.html.shared.text() == tr("delta_save_shared")
    assert tr("delta_shared_hint") in panel.html.accessibleDescription()
    panel.html.shared.trigger()
    _wait(qapp, lambda: not window._exports)
    page = (tmp_path / "changes-shared.html").read_text("utf-8")
    assert tr("delta_shared_note") in page and tr("delta_folder_id", number=1) in page
    assert "Photos" not in page and "Music" not in page and tmp_path.name not in page
    assert 'title="+1,536 B"' in page and 'title="-4,096 B"' in page
    assert "Photos" in _paths(panel)
    panel.html.click()
    _wait(qapp, lambda: not window._exports)
    normal = (tmp_path / "changes.html").read_text("utf-8")
    assert ">Photos</bdi>" in normal and tr("delta_shared_note") not in normal
    assert chosen == [(tr("delta_save_shared"), "changes-shared.html"), (tr("delta_save"), "changes.html")]


def test_filter_selects_visible_rows_only_and_keeps_the_current_folder(comparison, qapp, window):
    panel = comparison
    panel.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    all_rows, summary = _paths(panel), panel.summary.text()
    selected = panel.table.model().index(all_rows.index("Photos/Trips"), 0)
    node = selected.data(NODE_ROLE)
    panel.table.setCurrentIndex(selected)
    updates = []
    panel.shown.connect(updates.append)
    dialog = _edit(panel, qapp)
    dialog.kind.setCurrentIndex(dialog.kind.findData("growth"))
    dialog.path.setText("PHOTOS/")
    dialog.minimum.setText("1.5")
    dialog.units.setCurrentText("KiB")
    QTest.keyClick(dialog.path, Qt.Key.Key_Return)
    _wait(qapp, lambda: not panel.busy and qapp.activeModalWidget() is None)
    assert _paths(panel) == ["Photos/Trips"]
    assert panel.table.currentIndex().data(NODE_ROLE) is node
    assert len(panel.changes) == len(all_rows) == 6
    assert panel.summary.text() == summary and not updates
    assert panel.match_count.text() == tr("changes_filter_count", shown="1", count="6")
    for mode in (TILES, DETAILS):
        panel.cards.set_mode(mode)
        assert panel.cards.active.model().rowCount() == 1
        assert window.results.current_list() is panel.table
    dialog = _edit(panel, qapp)
    assert (dialog.path.text(), dialog.minimum.text(), dialog.units.currentText()) == ("PHOTOS/", "1.5", "KiB")
    dialog.minimum.setText("0.1")
    assert not dialog.apply.isEnabled() and dialog.error.text() == tr("search_range_size_error")
    QTest.keyClick(dialog.minimum, Qt.Key.Key_Return)
    assert dialog.isVisible()
    QTest.keyClick(dialog.minimum, Qt.Key.Key_Escape)
    assert _paths(panel) == ["Photos/Trips"]
    panel.clear_button.click()
    assert _paths(panel) == all_rows and not panel.clear_button.isVisible()
    assert panel.table.currentIndex().data(NODE_ROLE) is node


def test_details_keeps_the_selected_folder_on_screen_after_clearing_a_filter(comparison, qapp):
    panel = comparison
    panel.cards.set_mode(DETAILS)
    table = panel.table
    table.setMaximumHeight(180)
    table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    paths = [f"Album{i:04d}" for i in range(1000)]
    panel.compare_saved(SavedScan("old", "", {name: SavedFolder(name, 10) for name in paths}))
    _wait(qapp, lambda: not panel.busy)
    selected = table.model().index(_paths(panel).index(paths[-1]), 0)
    table.setCurrentIndex(selected)
    table.scrollTo(selected)

    def check_visible():
        for _ in range(3):
            qapp.processEvents()
        index, = table.selectionModel().selectedRows()
        assert index.data() == paths[-1]
        assert table.viewport().rect().intersects(table.visualRect(index))

    check_visible()
    dialog = _edit(panel, qapp)
    dialog.path.setText("Album09")
    dialog.apply.click()
    _wait(qapp, lambda: not panel.busy)
    assert _paths(panel) == paths[-100:]
    check_visible()
    panel.clear_button.click()
    assert panel.model.rowCount() > len(paths)
    check_visible()


def test_filter_survives_refresh_until_comparison_stops(comparison, qapp, window, tmp_path, monkeypatch):
    panel = comparison
    dialog = _edit(panel, qapp)
    dialog.kind.setCurrentIndex(dialog.kind.findData("removed"))
    dialog.apply.click()
    assert _paths(panel) == ["Photos/Gone"]
    window.rescan()
    _wait(qapp, lambda: window.results.outcome is not None and panel.saved is not None and not panel.busy)
    assert _paths(panel) == ["Photos/Gone"]
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: None)
    window.results.compare_with(str(tmp_path / "missing.json"))
    _wait(qapp, lambda: not panel.busy)
    assert _paths(panel) == ["Photos/Gone"]
    dialog = _edit(panel, qapp)
    dialog.path.setText("<unmatched>")
    dialog.apply.click()
    assert not _paths(panel) and panel.clear_button.isVisible()
    window.change_language("zh-TW")
    for mode in (TILES, DETAILS):
        panel.cards.set_mode(mode)
        assert panel.cards.active.model().rowCount() == 0
        hint = panel.cards.empty_hint if mode == TILES else panel.empty_hint
        assert hint.label.isVisible() and hint.label.text() == tr("changes_filter_empty")
    saved = panel.saved
    _edit(panel, qapp)
    panel.stop_comparing()
    assert qapp.activeModalWidget() is None
    window.results.compare_saved(saved)
    _wait(qapp, lambda: not panel.busy)
    assert len(_paths(panel)) == 6 and not panel.clear_button.isVisible()


def test_large_filtering_yields_and_a_fresh_comparison_or_stop_retires_work(comparison, qapp, window):
    panel = comparison
    saved = panel.saved
    many = SavedScan("old", "", {str(i): SavedFolder(str(i), 10) for i in range(15_000)})
    panel.compare_saved(many)
    _wait(qapp, lambda: not panel.busy)
    dialog = _edit(panel, qapp)
    dialog.kind.setCurrentIndex(dialog.kind.findData("added"))
    dialog.apply.click()
    assert panel.busy and window.results.current_list() is None
    assert not window._actions["export_list"].isEnabled()
    _wait(qapp, lambda: not panel.busy)
    assert window._actions["export_list"].isEnabled()
    assert "Photos/New" in _paths(panel)
    changes = []
    panel.busy_changed.connect(changes.append)
    dialog = _edit(panel, qapp)
    dialog.kind.setCurrentIndex(dialog.kind.findData("removed"))
    dialog.apply.click()
    panel.compare_saved(saved)
    _wait(qapp, lambda: not panel.busy)
    assert changes == [True, False]
    assert _paths(panel) == ["Photos/New"]
    panel.compare_saved(many)
    _wait(qapp, lambda: not panel.busy)
    dialog = _edit(panel, qapp)
    dialog.path.setText("missing")
    dialog.apply.click()
    assert panel.busy
    panel.stop_comparing()
    qapp.processEvents()
    assert not panel.busy and not panel.changes and panel.saved is None and not _paths(panel)
