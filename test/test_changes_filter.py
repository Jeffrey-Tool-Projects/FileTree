"""The live comparison filters its visible model without opening the saved file again."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from conftest import make_tree
from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - shared fixture
from test_scan_overview import _save
from je_file_tree.core.compare import SavedFolder, SavedScan
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tree_model import NODE_ROLE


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
