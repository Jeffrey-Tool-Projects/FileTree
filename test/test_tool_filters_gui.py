"""The development-tool window reuses one inventory and binds each export to the visible filter."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt
from PySide6.QtWidgets import QFileDialog

from test_dev_tools import _folder, home as home  # noqa: PLC0414 - shared recorded tree
from test_gui import _wait
from test_inventory_csv import _read
from je_file_tree.core.dev_tools import TOOLS, ToolQuery, ToolUse
from je_file_tree.core.node import Node
from je_file_tree.gui import dev_tools
from je_file_tree.gui.dev_tools import DevToolsDialog, StoreModel
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.tree_model import NODE_ROLE, SHARE_ROLE


@pytest.fixture
def stores(qapp, home):
    _folder(home, ".cargo/git/partial", error="unavailable")
    dialog = DevToolsDialog(home, "auto")
    dialog._delay.setInterval(1)
    try:
        _wait(qapp, lambda: dialog.model.rowCount() == 4)
        yield dialog
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_filtering_preserves_selected_tool_and_recomputes_shares_without_a_second_survey(
        qapp, stores, monkeypatch):
    monkeypatch.setattr(dev_tools, "dev_tools", lambda *a, **k: pytest.fail("scanned again"))
    d, f = stores, stores.filters
    assert f.tool.count() == 5 and not d.store_model.rowCount()
    d.view.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    row = next(i for i in range(4) if d.proxy.index(i, 0).data() == "Cargo")
    d.view.setCurrentIndex(d.proxy.index(row, 0))
    assert d.store_model.rowCount() == 2 and d.store_model.index(0, 4).data(SHARE_ROLE) == 0.7
    f.path.setText(".CARGO/")
    assert not d.export_csv.isEnabled() and not d.copy_inspect.isEnabled() and not d.model.rowCount()
    assert not d.store_model.rowCount()
    _wait(qapp, lambda: d.store_model.rowCount() == 2 and d.model.rowCount() == 1)
    assert d._chosen().tool.key == "cargo" and f.tool.count() == 5
    f.units.setCurrentText("B")
    f.minimum.setText("31")
    _wait(qapp, lambda: d.store_model.rowCount() == 1)
    assert d._chosen().size == 70 and not d._chosen().incomplete
    assert d.store_model.index(0, 4).data(SHARE_ROLE) == 1
    assert d.proxy.index(0, 6).data() == tr("project_recorded")
    assert tr("special_partial") in d.status.text()
    assert d.store_label.text() == tr("dev_tools_filtered_for", tool="Cargo", count="1")
    f.reset_button.click()
    _wait(qapp, lambda: d.model.rowCount() == 4 and d.store_model.rowCount() == 2)
    assert f.query() == ToolQuery() and f.units.currentText() == "MiB"
    assert d._chosen().tool.key == "cargo" and d._chosen().incomplete


def test_invalid_and_empty_filters_disable_exports_navigation_and_commands(qapp, stores):
    dialog, f = stores, stores.filters
    selected = []
    dialog.selected.connect(selected.append)
    f.tool.setCurrentIndex(f.tool.findData("pip"))
    _wait(qapp, lambda: dialog.store_model.rowCount() == 1)
    stale = dialog.store_model.index(0, 0)
    f.path.setText("no match here")
    dialog._select(stale)
    assert not selected
    _wait(qapp, lambda: tr("dev_tools_no_match") in dialog.status.text())
    assert not dialog.copy_clean.isEnabled() and not dialog.export_csv.isEnabled()
    f.path.clear()
    f.units.setCurrentText("B")
    f.minimum.setText("0.2")
    _wait(qapp, lambda: dialog.status.text() == tr("search_range_size_error"))
    assert not dialog.copy_inspect.isEnabled() and not dialog.export_csv.isEnabled()
    assert not dialog.model.rowCount() and not dialog.store_model.rowCount()
    f.minimum.setText("500")
    _wait(qapp, dialog.copy_clean.isEnabled)
    assert dialog.model.rowCount() == 1 and dialog._chosen().tool.key == "pip"
    assert dialog.export_csv.isEnabled() and dialog.store_model.rowCount() == 1


def test_export_keeps_matching_location_coverage_and_navigates_to_original_node(
        qapp, stores, tmp_path, monkeypatch):
    d, f = stores, stores.filters
    target = tmp_path / "selected.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(target), ""))
    f.tool.setCurrentIndex(f.tool.findData("cargo"))
    f.path.setText("REGISTRY")
    _wait(qapp, lambda: d.store_model.rowCount() == 1)
    chosen = d.store_model.index(0, 0).data(NODE_ROLE)
    d.export_csv.click()
    assert not f.isEnabled()
    _wait(qapp, lambda: d.export_csv.worker is None)
    assert f.isEnabled()
    row, = _read(target)
    assert row["tool"] == "cargo" and Path(row["path"]) == Path(chosen.path)
    assert row["complete"] == "1" and row["scan_complete"] == "0" and float(row["share_of_tool"]) == 1
    picked = []
    d.selected.connect(picked.append)
    d.stores.activated.emit(d.store_model.index(0, 0))
    assert picked == [chosen]


def test_filter_replacements_ignore_late_results_and_wait_for_old_worker(qapp, stores, monkeypatch):
    d = stores
    first, release = threading.Event(), threading.Event()
    real = ToolQuery.select
    calls = []

    def controlled(query, source, *, cancel):
        calls.append(query.path)
        if query.path == "registry":
            first.set()
            release.wait(5)
            return source
        return real(query, source, cancel=cancel)

    monkeypatch.setattr(ToolQuery, "select", controlled)
    try:
        d.filters.path.setText("registry")
        _wait(qapp, first.is_set)
        old = d._filter
        d.filters.path.setText("no such location")
        _wait(qapp, lambda: d._filter is not None and d._filter is not old)
        d.filters.path.setText("pip")
        _wait(qapp, lambda: d._filter is not None and d._filter.query.path == "pip")
        assert old.cancel.is_set() and not d.export_csv.isEnabled()
        d._received(old, d._source)
        assert not d.model.rowCount()
        release.set()
        _wait(qapp, lambda: d.export_csv.isEnabled() and d.model.rowCount() == 1)
        assert calls == ["registry", "pip"] and d._chosen().tool.key == "pip"
    finally:
        release.set()


def test_close_cancels_a_pending_filter_and_joins_without_publishing(qapp, stores, monkeypatch):
    d = stores
    first, stopped = threading.Event(), threading.Event()

    def controlled(_query, source, *, cancel):
        first.set()
        if cancel.wait(5):
            stopped.set()
        return source

    monkeypatch.setattr(ToolQuery, "select", controlled)
    d.filters.path.setText("pip")
    _wait(qapp, first.is_set)
    d.reject()
    _wait(qapp, stopped.is_set)
    _wait(qapp, lambda: not d._finish_waiting)
    assert d._closed and not d._delay.isActive()
    assert not d.model.rowCount() and not d.export_csv.isEnabled()


def test_prompts_and_clear_buttons_fit_on_one_row_after_resizing(qapp, stores):
    d = stores
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    d.resize(550, 390)
    d.show()
    d.filters.minimum.setPlaceholderText("Very long translated minimum")
    d.filters.path.setText("cargo")
    d.filters.minimum.setText("1")
    d.filters.units.setCurrentText("B")
    _wait(qapp, lambda: d.store_model.rowCount() == 2)
    d.resize(1500, 720)
    for _ in range(6):
        qapp.processEvents()
    controls = d.filters._controls
    levels = [field.mapTo(d.filters, field.rect().center()).y() for field in controls]
    if d.filters.width() > sum(field.sizeHint().width() for field in controls) + 80:
        assert max(levels) - min(levels) <= 5
    for edit in (d.filters.path, d.filters.minimum):
        assert edit.sizeHint().width() >= edit.fontMetrics().horizontalAdvance(edit.placeholderText()) + 10
    d.filters.focus_path()
    assert d.filters.path.selectedText() == "cargo"


@pytest.mark.parametrize("partial", [False, True])
def test_background_order_matches_small_table_and_retains_row_identity(qapp, stores, monkeypatch, partial):
    items = [Node(name, True, size=i % 3, allocated=i % 4)
             for i, name in enumerate(("z", "abc", "\ue000", "\U0001f600", "ABC", "a", "B", "b"))]
    use = ToolUse(TOOLS[0], items, sum(n.size for n in items), sum(n.allocated for n in items),
                  incomplete_nodes={items[0], items[2]})
    model = StoreModel("auto", partial, stores)
    model.show_tool(use)
    reference = StoreModel("auto", partial, stores)
    reference.show_tool(use)
    pinned = QPersistentModelIndex(model.index(3, 0))
    for column in range(model.columnCount()):
        for direction in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder):
            monkeypatch.setattr(dev_tools, "_BACKGROUND_SORT", 100)
            reference.sort(column, direction)
            monkeypatch.setattr(dev_tools, "_BACKGROUND_SORT", 1)
            model.sort(column, direction)
            assert model.sorting
            _wait(qapp, lambda: not model.sorting)
            assert model.rows() == reference.rows() and pinned.data(NODE_ROLE) is items[3]
    model.shutdown(wait=True)


def test_sort_cancellation_cannot_replace_newer_tool_locations(qapp, stores, monkeypatch):
    d = stores
    entered, release = threading.Event(), threading.Event()
    real = dev_tools.comparable

    def controlled(value):
        if isinstance(value, str):
            entered.set()
            release.wait(5)
        return real(value)

    monkeypatch.setattr(dev_tools, "comparable", controlled)
    monkeypatch.setattr(dev_tools, "_BACKGROUND_SORT", 2)
    try:
        d.stores.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        rows = {d.proxy.index(i, 0).data(): i for i in range(d.proxy.rowCount())}
        d.view.setCurrentIndex(d.proxy.index(rows["Cargo"], 0))
        _wait(qapp, entered.is_set)
        prev = d.store_model._sorter
        assert d.store_label.text() == tr("dev_tools_sorting", tool="Cargo", count="2")
        d.stores.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        d.view.setCurrentIndex(d.proxy.index(rows["pip"], 0))
        assert prev.cancel.is_set() and not d.store_model.sorting
        d.store_model._ordered(prev, [1, 0])
        release.set()
        _wait(qapp, lambda: all(not worker.isRunning() for worker in d.findChildren(dev_tools._StoreSort)))
        assert d.store_model.rowCount() == 1
        assert d.store_model.index(0, 0).data(NODE_ROLE) is d._chosen().nodes[0]
    finally:
        release.set()
