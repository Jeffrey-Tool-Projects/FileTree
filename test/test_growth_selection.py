"""The change table can seed draft limits without widening any file operation."""

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView

from test_changes_filter import comparison as comparison  # noqa: PLC0414
from test_gui import _wait, window as window  # noqa: PLC0414
from test_live_growth import _edit, panel as panel  # noqa: PLC0414
from test_saved_changes import open_dialog as open_dialog, scans as scans  # noqa: PLC0414
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.change_selection import ChangeSelection, selected_change_paths
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.saved_growth import GrowthPreview, SavedGrowthDialog
from je_file_tree.gui.tree_model import NODE_ROLE


def _select(table, rows):
    table.clearSelection()
    flags = QItemSelectionModel.SelectionFlag
    for row in rows:
        table.selectionModel().select(table.model().index(row, 0), flags.Select | flags.Rows)


@pytest.mark.parametrize("mode", [DETAILS, TILES])
def test_change_selection_does_not_extend_a_file_operation_or_fall_back_to_the_tree(comparison, window, qapp, mode):
    results = window.results
    comparison.cards.set_mode(mode)
    view = comparison.cards.active
    view.setFocus()
    _wait(qapp, view.hasFocus)
    assert view.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
    picked = [i for i in range(view.model().rowCount()) if view.model().index(i, 0).data(NODE_ROLE)][:2]
    assert len(picked) == 2
    _select(view, picked)
    assert results.selected_nodes() and not results.focused_selection()
    seen = []
    results.node_menu_requested.disconnect(window.show_menu_for)
    results.node_menu_requested.connect(lambda node, group, _position: seen.append((node, group)))
    index = view.model().index(picked[0], 0)
    view.scrollTo(index)
    qapp.processEvents()
    results._menu_for(view, view.visualRect(index).center())
    assert seen == [(index.data(NODE_ROLE), [index.data(NODE_ROLE)])]
    assert len(view.selectionModel().selectedRows()) == 2


def test_selecting_the_same_folder_twice_edits_the_existing_limit(panel, qapp):
    row = next(i for i, change in enumerate(panel.model.rows()) if change.path == "dist")
    panel.table.selectRow(row)
    dialog = _edit(panel, qapp)
    original = "\n./dist/=1KiB\n3MiB"
    dialog.editor.setPlainText(original)
    _wait(qapp, dialog.apply.isEnabled)
    dialog.insert.click()
    assert dialog.editor.textCursor().selectedText() == "1KiB"
    assert dialog.editor.source() == original
    dialog.reject()


def test_batch_keeps_existing_value_skips_unsafe_names_and_inserts_once_in_sorted_order(qapp, open_dialog, scans):
    d = open_dialog(scans)
    d.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    rows = d.model.rows()
    selected = ["old", "Strasse/2026", "Strasse", "new"]
    picked = [i for i, row in enumerate(rows) if row.path in selected]
    assert len(picked) == 4
    _select(d.table, reversed(picked))

    paths = selected_change_paths(d.table, d.model)
    assert list(paths) == [row.path for row in rows if row.path in selected]
    paths += ("dir\ninjected=4", "x\ufeff\x00", "", "\ufefflogs", "名字=測試", "old")
    limits = SavedGrowthDialog(scans[0].scan, scans[1].scan, GrowthPreview(), d, selected=paths)
    limits.show()
    limits.editor.setPlainText("1GiB\n./Strasse/=1KiB\n")
    original = limits.preview
    limits.insert.click()
    batch = limits._batch
    assert batch is not None and batch.isVisible() and not batch.add.isEnabled()
    assert batch.summary.text() == tr("growth_batch_count", count="4", kept="2", skipped="4")
    assert batch.additions == [path for path in paths[:4] if path != "Strasse"] + ["名字=測試"]
    for value in ("1.01B", "-1", "a=1", "10\nlogs=0", "9223372036854775808B"):
        batch.amount.setText(value)
        assert not batch.add.isEnabled() and batch.feedback.text() == tr("growth_bad_size")
        batch.accept()
        assert batch.isVisible() and limits.preview is original
    batch.amount.setText("  1.5KiB   ")
    assert batch.add.isEnabled() and batch.feedback.text() == tr("growth_batch_hint")
    added = batch.lines()
    assert added == "\n".join(path + "=1.5KiB" for path in batch.additions)
    QTest.keyClick(batch.amount, Qt.Key.Key_Return)
    _wait(qapp, lambda: limits._batch is None)
    assert limits.isVisible() and limits.preview.text == original.text + added
    assert [rule.limit for rule in limits.preview.rules] == [1 << 30, 1024, 1536, 1536, 1536, 1536]
    limits.editor.undo()
    assert limits.preview == original
    limits.reject()


def test_live_batch_checks_the_new_rules_before_apply_and_keeps_the_selection(panel, qapp):
    panel.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    rows = panel.model.rows()
    picked = [i for i, change in enumerate(rows) if change.path][:3]
    expected = [rows[i].path for i in picked]
    _select(panel.table, reversed(picked))
    dialog = _edit(panel, qapp)
    dialog.insert.click()
    batch = dialog._batch
    assert batch.additions == expected
    batch.amount.setText("10B")
    batch.add.click()
    assert not dialog.apply.isEnabled() and dialog._batch is None
    _wait(qapp, dialog.apply.isEnabled)
    assert [check.path for check in dialog.preview.checks] == expected
    assert all(check.limit == 10 for check in dialog.preview.checks)
    assert panel._limits is None
    dialog.apply.click()
    _wait(qapp, lambda: panel._growth_dialog is None)
    assert len(panel._limits.preview.rules) == 3
    assert sorted(i.row() for i in panel.table.selectionModel().selectedRows()) == picked
    again = _edit(panel, qapp)
    again.insert.click()
    batch = again._batch
    assert not batch.amount.isEnabled() and not batch.add.isEnabled()
    assert batch.summary.text() == tr("growth_batch_count", count="0", kept="3", skipped="0")
    batch.reject()
    again.reject()


def test_batch_size_guard_uses_utf8_and_cannot_overwrite_a_newer_draft(panel, qapp, monkeypatch):
    panel.table.selectAll()
    dialog = _edit(panel, qapp)
    dialog.editor.setPlainText("中文=0")
    _wait(qapp, dialog.apply.isEnabled)
    original = dialog.preview
    dialog.insert.click()
    batch = dialog._batch
    size = len((original.text + "\n" + "\n".join(p + "=3" for p in batch.additions)).encode())
    monkeypatch.setattr("je_file_tree.gui.growth_selection.MAX_LIMIT_BYTES", size)
    batch.amount.setText("30")
    assert not batch.add.isEnabled() and batch.feedback.text() == tr("growth_batch_large")
    batch.amount.setText("3")
    assert batch.add.isEnabled()
    batch.reject()
    assert dialog.preview is original and dialog._batch is None
    dialog.insert.click()
    batch = dialog._batch
    batch.amount.setText("3")
    dialog.editor.setPlainText("newer=2")
    batch.add.click()
    _wait(qapp, dialog.apply.isEnabled)
    assert dialog.preview.text == "newer=2"
    dialog.reject()


def test_cancel_large_pending_batch_or_close_its_owner_leaves_the_preview_intact(qapp, scans, open_dialog):

    d = open_dialog(scans)
    selection = tuple(f"project-{i}/dist" for i in range(4000))
    dialog = SavedGrowthDialog(scans[0].scan, scans[1].scan, GrowthPreview(), d, selected=selection)
    dialog.show()
    dialog.insert.click()
    batch = dialog._batch
    assert batch is not None and not batch.add.isEnabled()
    batch.amount.setText("0")
    assert not batch.add.isEnabled()
    batch.reject()
    assert dialog.preview == GrowthPreview() and dialog._batch is None
    dialog.insert.click()
    batch = dialog._batch
    batch.amount.setText("0")
    _wait(qapp, batch.add.isEnabled)
    assert batch.additions == list(selection)
    dialog.shutdown()
    assert dialog._batch is None and dialog.preview == GrowthPreview()
    dialog.reject()


@pytest.mark.parametrize("mode", [DETAILS, TILES])
def test_live_filters_keep_all_selected_matches_without_reviving_hidden_rows(comparison, qapp, mode):
    comparison.cards.set_mode(mode)
    table = comparison.table
    table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    rows = [item.path for item in comparison.model.rows()]
    keep = ("Photos/Trips", "Photos/Gone")
    table.setCurrentIndex(table.model().index(rows.index("Photos/Trips"), 0))
    _select(table, [rows.index(name) for name in (*keep, "Music")])
    comparison.filter_button.click()
    dialog = comparison._dialog
    dialog.path.setText("Photos/")
    dialog.apply.click()
    _wait(qapp, lambda: not comparison.busy and comparison._dialog is None)
    assert selected_change_paths(table, comparison.model) == keep
    assert comparison.model.row_at(table.currentIndex().row()).path == "Photos/Trips"
    comparison.clear_button.click()
    _wait(qapp, lambda: not comparison.busy)
    assert selected_change_paths(table, comparison.model) == keep


def test_saved_filters_retain_visible_rows_across_edits_but_not_a_different_pair(open_dialog, scans, qapp):
    d = open_dialog(scans)
    d.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    d.table.selectAll()
    d.path.setText("Str")
    d.path.setText("Strasse")
    d.apply.click()
    _wait(qapp, lambda: d._current is None)
    assert selected_change_paths(d.table, d.model) == ("Strasse", "Strasse/2026")
    d.reset.click()
    _wait(qapp, lambda: d._current is None)
    assert set(selected_change_paths(d.table, d.model)) == {"Strasse", "Strasse/2026"}
    d.after.setCurrentIndex(2)
    d.apply.click()
    _wait(qapp, lambda: d._current is None)
    assert d.model.rowCount() and not selected_change_paths(d.table, d.model)


@pytest.mark.parametrize("mode", [DETAILS, TILES])
def test_ctrl_click_in_a_live_comparison_reaches_the_same_two_growth_rules(panel, qapp, mode):
    panel.cards.set_mode(mode)
    panel.resize(1160, 790)
    panel.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    view = panel.cards.active
    qapp.processEvents()
    chosen = ["dist", "dist/assets"]
    for path in reversed(chosen):
        row = next(i for i, item in enumerate(panel.model.rows()) if item.path == path)
        index = view.model().index(row, 0)
        view.scrollTo(index)
        qapp.processEvents()
        point = view.visualRect(index).center()
        assert view.viewport().rect().contains(point)
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, point)
    assert selected_change_paths(panel.table, panel.model) == tuple(chosen)
    editor = _edit(panel, qapp)
    assert editor.insert.text() == tr("growth_batch")
    editor.insert.click()
    batch = editor._batch
    assert batch.additions == chosen
    QTest.keyClick(batch.amount, Qt.Key.Key_Escape)
    assert editor._batch is None and editor.preview == GrowthPreview()
    editor.reject()


def test_filtered_proxy_maps_back_to_the_visible_folders_only(panel, qapp):
    table, model = panel.table, panel.model
    proxy = table.model()
    table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    proxy.setFilterKeyColumn(0)
    proxy.setFilterFixedString("dist")
    table.selectAll()
    keep = ChangeSelection.capture(table, model)
    assert keep.paths == ("dist/assets", "dist")
    table.clearSelection()
    proxy.setFilterFixedString("assets")
    assert keep.restore(table, model).row() == 0
    assert selected_change_paths(table, model) == ("dist/assets",)
    proxy.setFilterFixedString("")
    table.clearSelection()
    assert not ChangeSelection.capture(table, model).paths


def test_saved_batch_follows_the_pair_through_a_swap_and_never_applies_twice(scans, open_dialog, monkeypatch, qapp):
    d = open_dialog(scans)
    d.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    paths = ("Strasse/2026", "Strasse")
    rows = [i for i, change in enumerate(d.model.rows()) if change.path in paths]
    _select(d.table, rows)

    def prepare(dialog):
        dialog.show()
        dialog.insert.click()
        batch = dialog._batch
        assert batch.additions == list(paths)
        batch.amount.setText("1KiB")
        batch.add.click()
        assert dialog.preview.text == "Strasse/2026=1KiB\nStrasse=1KiB"
        assert dialog.apply.isEnabled()
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(SavedGrowthDialog, "exec", prepare)
    d.limits.click()
    original = d._request.growth
    assert [c.over_by for c in original.checks] == [1976, 0]
    assert selected_change_paths(d.table, d.model) == paths
    d.swap.click()
    _wait(qapp, lambda: d._current is None)
    assert not selected_change_paths(d.table, d.model)
    assert d._request.growth.text == original.text and [c.over_by for c in d._request.growth.checks] == [0, 0]
    d.swap.click()
    _wait(qapp, lambda: d._current is None)
    assert d._request.growth == original
