"""The Problems list offers a context menu over recorded paths and selects many rows."""

import os

from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QAbstractItemView, QMenu

from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.gui import problem_menu
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import CONTENTS_TAB, PROBLEMS_TAB
from je_file_tree.gui.scan_worker import analyse

from test_gui import window as window  # noqa: PLC0414 - shared fixture


def _tree(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "b" / "f.txt").write_bytes(b"x")
    return scan(tmp_path)


def test_nearest_node_descends_by_name_and_stops_at_the_last_scanned_folder(tmp_path):
    root = _tree(tmp_path).root
    assert problem_menu.nearest_node(root, str(tmp_path / "a" / "b" / "f.txt")).name == "f.txt"
    assert problem_menu.nearest_node(root, str(tmp_path / "a" / "gone" / "x")).name == "a"
    assert problem_menu.nearest_node(root, str(tmp_path)) is root
    assert problem_menu.nearest_node(root, os.path.dirname(str(tmp_path))) is None, "outside the scan"
    assert problem_menu.nearest_node(None, str(tmp_path)) is None


def _menu(monkeypatch):
    shown: list[QMenu] = []
    monkeypatch.setattr(QMenu, "popup", lambda self, _point, _action=None: shown.append(self))
    return shown


def test_the_menu_shows_copies_and_rescans_recorded_paths(window, tmp_path, monkeypatch):
    result = _tree(tmp_path)
    denied, other = str(tmp_path / "a" / "b"), str(tmp_path / "a" / "c")
    result.errors[:] = [(denied, "denied"), (other, "denied")]
    results = window.results
    results.show_outcome(analyse(result))
    results.tabs.setCurrentIndex(PROBLEMS_TAB)
    table = results.problems_table
    assert table.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
    table.selectAll()
    shown = _menu(monkeypatch)
    rescans: list[Node] = []
    results.rescan_requested.connect(rescans.append)
    results._problem_menu(table, table.visualRect(table.model().index(0, 0)).center())
    actions = {action.text(): action for action in shown[-1].actions() if action.text()}
    assert not actions[tr("menu_reveal")].isEnabled() and not actions[tr("menu_rescan_here")].isEnabled()
    actions[tr("menu_copy_path")].trigger()
    assert sorted(QGuiApplication.clipboard().text().split("\n")) == sorted([denied, other])
    table.clearSelection()
    first = table.model().index(0, 0)
    path = table.model().data(first)
    results._problem_menu(table, table.visualRect(first).center())
    actions = {action.text(): action for action in shown[-1].actions() if action.text()}
    actions[tr("menu_rescan_here")].trigger()
    assert rescans and rescans[0].path == (denied if path == denied else str(tmp_path / "a"))
    actions[tr("problem_show_in_tree")].trigger()
    assert results.tabs.currentIndex() == CONTENTS_TAB


def test_a_click_outside_the_rows_opens_nothing(window, tmp_path, monkeypatch):
    window.results.show_outcome(analyse(_tree(tmp_path)))
    shown = _menu(monkeypatch)
    window.results._problem_menu(window.results.problems_table, QPoint(5, 5))
    assert shown == []
