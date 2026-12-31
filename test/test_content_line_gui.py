"""A content search can point to a line outside the optional, bounded file preview."""

from __future__ import annotations

import csv
import threading

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFileDialog, QMenu

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414
from test_preview import _node, pane as pane  # noqa: PLC0414
from je_file_tree.core import preview, search_export
from je_file_tree.core.formatting import format_count
from je_file_tree.gui import content_search, file_actions, i18n, main_window, preview_pane
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.preview_lines import PreviewQuery
from je_file_tree.gui.results_view import SEARCH_TAB
from je_file_tree.gui.tree_model import NODE_ROLE


def _locate(window, qapp, root):
    _scanned(window, qapp, root)
    search = window.results.search
    search.box.setText("ext:log")
    search.rerun()
    _wait(qapp, lambda: not search.busy)
    control = search.contents
    control.encoding.setCurrentIndex(control.encoding.findData("cp950"))
    control.box.setText("警告")
    control.button.click()
    _wait(qapp, lambda: control.worker is None)
    return search


def _first(line):
    return i18n.tr("preview_first_line", line=format_count(line))


@pytest.mark.parametrize(("n", "padding"), [(400, 0), (2, 2001), (22000, 0)])
def test_result_outside_preview_shows_first_line_even_without_preview(
        window, qapp, tmp_path, monkeypatch, n, padding):
    path = tmp_path / "build-142.log"
    path.write_bytes(b"OK\r\n" * n + b"." * padding + "警告警告".encode("cp950"))
    calls = []
    original = preview_pane.read_preview

    def count(*args, **kwargs):
        calls.append(args[0].path)
        return original(*args, **kwargs)

    monkeypatch.setattr(preview_pane, "read_preview", count)
    search = _locate(window, qapp, tmp_path)
    (node,) = search.model.rows()
    details = window.results.details
    details.toggle.setChecked(True)
    details.set_node(node)
    view = details.preview
    assert not view.enabled.isChecked() and not view._timer.isActive()
    assert not view.lines.isHidden() and view.lines.label.text() == _first(n + 1)
    assert not view.lines.next.isVisible() and view.lines.previous.isHidden() and calls == []
    assert not view.text.toPlainText()
    view.enabled.setChecked(True)
    _wait(qapp, lambda: view._preview is not None)
    assert view._preview.more and view._preview.kind == preview.TEXT
    assert "警告" not in view.text.toPlainText() and not view.text.extraSelections()
    assert view.lines.label.text() == _first(n + 1) and view.lines.next.isHidden()
    view.enabled.setChecked(False)
    assert view.lines.label.text() == _first(n + 1) and not view._timer.isActive()
    search.contents.box.clear()
    assert view.lines.isHidden() and not view.lines.label.text()
    assert calls == [str(path)]


def test_refresh_reuses_numbers_by_identity_and_discards_hidden_or_removed_results(
        window, qapp, tmp_path, monkeypatch):
    for index in [2, 10, 31]:
        (tmp_path / f"{index}.log").write_bytes(b"x\n" * index + "警告".encode("cp950"))
    search = _locate(window, qapp, tmp_path)
    contents = search.contents
    hit, other, removed = search.model.rows()
    assert [contents.preview_query(n).first_line for n in (hit, other, removed)] == [32, 11, 3]
    root = window.results.tree_model.root
    root.children.remove(removed)
    monkeypatch.setattr("je_file_tree.gui.content_search.search_contents",
                        lambda *a, **kw: pytest.fail("the previous reading must be reused"))
    search.rerun()
    assert contents.preview_query(hit) is None and not contents._lines
    _wait(qapp, lambda: not search.busy and contents.worker is None)
    assert contents._lines == {hit: 32, other: 11}
    assert contents.preview_query(removed) is None
    assert contents.preview_query(_node(tmp_path / "2.log")) is None
    contents.all_button.click()
    assert not contents._lines and contents.preview_query(hit) is None


def test_disabled_location_is_retranslated_and_cleared_for_an_inactive_scan(pane, qapp, tmp_path):
    log = tmp_path / "build.log"
    log.write_bytes(b"x")
    hit = _node(log)
    pane.query_for = lambda _n: PreviewQuery("x", "auto", 125001)
    pane.set_node(hit, active=True)
    previous = i18n.current_language()
    try:
        for language in i18n.LANGUAGES:
            i18n.set_language(language)
            pane.retranslate()
            assert pane.lines.label.text() == _first(125001)
            assert not pane._timer.isActive() and pane._current is None
    finally:
        i18n.set_language(previous)
        pane.retranslate()
    pane.set_node(hit, active=False)
    assert pane.lines.isHidden() and not pane.lines.label.text()


def test_search_finishing_in_the_debounce_window_updates_the_pending_encoding(pane, qapp, tmp_path):
    log = tmp_path / "legacy.log"
    log.write_bytes("正常\r\n警告".encode("cp950"))
    pane.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    pane.show()
    pane.enabled.setChecked(True)
    pane.set_node(_node(log), active=True)
    assert pane._timer.isActive() and pane.encoding.isHidden()
    pane.query_for = lambda _n: PreviewQuery("警告", "cp950", 2)
    pane.refresh_search()
    _wait(qapp, lambda: pane._preview is not None)
    assert pane.encoding.currentData() == "cp950" and pane._preview.kind == preview.TEXT
    (mark,) = pane.text.extraSelections()
    assert mark.cursor.selectedText() == "警告"
    pane.hide()


@pytest.mark.parametrize("mode", [DETAILS, TILES])
def test_context_action_copies_only_the_first_hit_for_each_selected_result(
        window, qapp, tmp_path, monkeypatch, mode):
    for name, line in [("unit tests.log", 3), ("套件.log", 22_001)]:
        (tmp_path / name).write_bytes(b"x\n" * (line - 1) + "警告\n警告".encode("cp950"))
    search = _locate(window, qapp, tmp_path)
    results = window.results
    results.tabs.setCurrentIndex(SEARCH_TAB)
    search.cards.set_mode(mode)
    view = search.cards.active
    qapp.processEvents()
    copies, shown = [], []
    monkeypatch.setattr(file_actions, "copy_path", copies.append)
    action_name = i18n.tr("contents_copy_locations")

    class Menu(QMenu):
        def exec(self, _point):
            actions = {item.text(): item for item in self.actions()}
            shown.append(actions.keys())
            if action_name in actions:
                actions[action_name].trigger()

    monkeypatch.setattr(main_window, "QMenu", Menu)
    first, second = search.model.rows()
    assert results.search.contents.match_locations((first, results.tree_model.root)) == []
    assert not results.details.preview.enabled.isChecked()
    index = view.model().index(0, 0)
    view.scrollTo(index)
    qapp.processEvents()
    view.clearSelection()
    results._menu_for(view, view.visualRect(index).center())
    assert i18n.tr("menu_copy_path") in shown[-1]
    picked = index.data(NODE_ROLE)
    locations = {first: f"{first.path}:22001", second: f"{second.path}:3"}
    assert copies == [locations[picked]]
    view.selectAll()
    selected = [row.data(NODE_ROLE) for row in view.selectionModel().selectedRows(0)]
    assert len(selected) == 2
    results._menu_for(view, view.visualRect(index).center())
    assert i18n.tr("interface_copy_rows") in shown[-1]
    assert copies[-1] == "\n".join(locations[n] for n in selected)
    assert all("警告" not in text for text in copies)
    assert results.menu_source is None
    window.show_menu_for(first, [first], QPoint())
    assert action_name not in shown[-1]
    search.contents.box.clear()
    qapp.processEvents()
    index = view.model().index(0, 0)
    results._menu_for(view, view.visualRect(index).center())
    assert len(shown) == 4 and action_name not in shown[-1] and len(copies) == 2


def test_open_menu_keeps_the_captured_location_while_a_refresh_detaches_the_file(
        window, qapp, tmp_path, monkeypatch):
    before = tmp_path / "build.log"
    before.write_bytes("ok\r\n警告".encode("cp950"))
    search = _locate(window, qapp, tmp_path)
    (file,) = search.model.rows()
    copies = []
    monkeypatch.setattr(file_actions, "copy_path", copies.append)

    class Menu(QMenu):
        def exec(self, _point):
            actions = {item.text(): item for item in self.actions()}
            search.contents.box.clear()
            file.detach()
            actions[i18n.tr("contents_copy_locations")].trigger()

    monkeypatch.setattr(main_window, "QMenu", Menu)
    window.results.menu_source = window.results.search_table
    try:
        window.show_menu_for(file, [file], QPoint())
    finally:
        window.results.menu_source = None
    assert copies == [f"{before}:2"]


def test_numbered_context_export_ignores_selection_limit_and_never_rereads(
        window, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(content_search, "LARGEST_FILES_LIMIT", 1)
    for line in (1, 4, 24001):
        (tmp_path / f"{line}.log").write_bytes(b"ok\r\n" * (line - 1) + "警告\n警告".encode("cp950"))
    search = _locate(window, qapp, tmp_path)
    (visible,) = search.model.rows()
    assert search._result.count == 3 and len(search.contents._lines) == 1
    assert i18n.tr("contents_export_tip") in search.export_all.toolTip()
    monkeypatch.setattr(content_search, "search_contents", lambda *a, **kw: pytest.fail("unexpected rescan"))
    target = tmp_path / "with-lines.csv"
    requested = []

    def choose(_parent, _title, name, _filter):
        requested.append(name)
        return str(target), ""

    class Menu(QMenu):
        def exec(self, _point):
            actions = {item.text(): item for item in self.actions()}
            actions[i18n.tr("contents_export_locations")].trigger()

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    monkeypatch.setattr(main_window, "QMenu", Menu)
    window.results.menu_source = window.results.search_table
    try:
        window.show_menu_for(visible, [visible], QPoint())
    finally:
        window.results.menu_source = None
    _wait(qapp, lambda: not search.export_all.running)
    with target.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 3
    assert {row["path"]: row["first_match_line"] for row in rows} == {
        str(tmp_path / f"{i}.log"): str(i) for i in (1, 4, 24001)}
    search.export_all.click()
    _wait(qapp, lambda: not search.export_all.running)
    assert requested == ["matches-with-lines.csv", "matches.csv"]
    with target.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream)) == [
            {k: v for k, v in row.items() if k != "first_match_line"} for row in rows]
    search.contents.box.clear()
    assert i18n.tr("contents_export_tip") not in search.export_all.toolTip()
    assert search.export_all.note.isHidden()


@pytest.mark.parametrize("when", ["menu", "picker", "writing"])
def test_editing_content_invalidates_numbered_export_even_during_a_modal_dialog(
        window, qapp, tmp_path, monkeypatch, when):
    (tmp_path / "build.log").write_bytes("ok\r\n警告".encode("cp950"))
    search = _locate(window, qapp, tmp_path)
    target = tmp_path / "keep.csv"
    target.write_bytes(b"prior")
    writing, resume = threading.Event(), threading.Event()
    original = search_export._rows
    requested = []

    def delayed(result, cancel):
        for row in original(result, cancel):
            yield row
            writing.set()
            resume.wait(5)

    def choose(*_args):
        requested.append(True)
        if when == "picker":
            search.contents.encoding.setCurrentIndex(search.contents.encoding.findData("utf-8"))
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    monkeypatch.setattr(search_export, "_rows", delayed)
    menu = QMenu()
    search.export_all.add_line_action(menu)
    (action,) = menu.actions()
    try:
        if when == "menu":
            search.contents.all_button.click()
        action.trigger()
        assert requested == ([] if when == "menu" else [True])
        if when == "writing":
            _wait(qapp, writing.is_set)
            search.contents.box.clear()
    finally:
        resume.set()
    _wait(qapp, lambda: not search.export_all.running)
    assert target.read_bytes() == b"prior" and not list(tmp_path.glob(".file-tree-*"))
    assert search.export_all.note.isHidden() and search.export_all.isEnabled()
    after = QMenu()
    search.export_all.add_line_action(after)
    assert not after.actions()
