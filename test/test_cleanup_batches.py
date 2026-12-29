"""Long clean-up groups load in batches; checks still cover every member, loaded or not."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest

from je_file_tree.core.cleanup import DETAILS, CleanupGroup
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import Node
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_tools import CleanupModel
from je_file_tree.gui.results_view import ResultsView


def _panel(count: int, batch: int, monkeypatch) -> tuple[CleanupPanel, list[Node]]:
    panel = CleanupPanel()
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.resize(900, 500)
    return panel, _populate(panel, count, batch, monkeypatch)


def _populate(panel: CleanupPanel, count: int, batch: int, monkeypatch) -> list[Node]:
    monkeypatch.setattr(CleanupModel, "batch_rows", batch)
    root = Node("owned-batch-root", True, children=[])
    nodes = [Node(f"cache-{number}", False, size=number + 1, parent=root) for number in range(count)]
    root.children.extend(nodes)
    root.size = sum(node.size for node in nodes)
    panel._root = root
    panel._coverage = coverage_of(root)
    panel._groups = [CleanupGroup("browser_cache", nodes, root.size, DETAILS["browser_cache"])]
    panel._rebuild()
    return nodes


def test_profile_exclusion_requires_a_single_cache_including_unloaded_checks(qapp, monkeypatch):
    panel, nodes = _panel(3, 1, monkeypatch)
    try:
        nodes[0].name, nodes[0].is_dir = "Cache", True
        excluded = []
        panel.exclusions_requested.connect(excluded.append)
        panel.tools.check_all()
        assert not panel.exclude_profile.isEnabled()
        panel.exclude_profile.click()
        panel.exclude.click()
        assert excluded == [tuple(node.path for node in nodes)]
        panel.tools.clear()
        panel.view.setCurrentIndex(panel.model.index(0, 0, panel.model.index(0, 0)))
        panel.exclude_profile.click()
        assert excluded[1:] == [(nodes[0].parent.path,)]
    finally:
        panel.deleteLater()


def test_keyboard_and_context_menu_share_the_checked_batch_with_review(qapp, monkeypatch):
    results = ResultsView()
    try:
        panel = results.cleanup
        nodes = _populate(panel, 250, 40, monkeypatch)
        view = panel.view
        monkeypatch.setattr(view, "hasFocus", lambda: True)
        menus = []
        results.node_menu_requested.connect(lambda node, picked, _point: menus.append((node, picked)))
        group = panel.model.index(0, 0)
        view.expand(group)
        panel.tools.check_all()
        first = panel.model.index(0, 0, group)
        view.selectionModel().select(first, QItemSelectionModel.Deselect | QItemSelectionModel.Rows)
        assert panel.model.canFetchMore(group)
        for index in (panel.model.index(1, 0, group), first):
            view.customContextMenuRequested.emit(view.visualRect(index).center())
        assert menus == [(nodes[1], nodes[1:]), (nodes[0], [nodes[0]])]
        assert results.focused_selection() == nodes[1:]
        panel.tools.search.setText("cache-249")
        assert results.focused_selection() == [nodes[249]]
        panel.tools.search.clear()
        assert results.focused_selection() == nodes[1:]
        assert panel.hold_results()
        assert not results.focused_selection()
    finally:
        results.wait_for_lists()
        results.deleteLater()


@pytest.mark.parametrize("cards", [True, False])
@pytest.mark.parametrize("expanded", [True, False])
def test_select_all_shortcut_checks_every_match_without_review(qapp, monkeypatch, cards, expanded):
    panel, nodes = _panel(200, 20, monkeypatch)
    try:
        reviews = []
        panel.review_requested.connect(reviews.append)
        panel.view.set_cards(cards)
        search = panel.tools.search
        search.setText("cache-1")
        group = panel.model.index(0, 0)
        panel.view.setExpanded(group, expanded)
        shortcut = QKeySequence(QKeySequence.StandardKey.SelectAll)
        QTest.keySequence(search, shortcut)
        assert search.selectedText() == search.text()
        assert not panel._selected()
        QTest.keySequence(panel.view, shortcut)
        expected = [node for node in nodes if node.name.startswith("cache-1")]
        assert panel._selected() == expected
        assert panel.model.canFetchMore(group)
        assert panel.view.isExpanded(group) == expanded
        assert not reviews
    finally:
        panel.deleteLater()


def test_select_all_shortcut_leaves_held_checks_alone(qapp, monkeypatch):
    panel, _ = _panel(200, 20, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        panel.view.expand(group)
        panel.view.setCurrentIndex(panel.model.index(0, 0, group))
        assert panel.hold_results()
        before = panel.view.selectionModel().selection()
        QTest.keySequence(panel.view, QKeySequence(QKeySequence.StandardKey.SelectAll))
        assert panel.view.selectionModel().selection() == before
        assert not panel._selected()
    finally:
        panel.deleteLater()


def test_long_group_exposes_a_batch_and_select_all_still_covers_hidden_members(qapp, monkeypatch):
    panel, nodes = _panel(250, 40, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        assert panel.model.rowCount(group) < len(nodes)
        assert panel.model.hasChildren(group) and panel.model.member_count(0) == 250
        panel.tools.check_all()
        assert panel._selected() == nodes
        assert panel.model.totals == {0: (250, sum(range(1, 251)))}
        assert group.data(Qt.CheckStateRole) == Qt.Checked
        shown = panel.model.rowCount(group)
        panel.model.fetchMore(group)
        loaded = panel.model.rowCount(group)
        assert loaded > shown
        selection = panel.view.selectionModel()
        assert all(selection.isSelected(panel.model.index(row, 0, group)) for row in range(loaded))
        assert panel._selected() == nodes, "loading a checked tail keeps the same checks"
    finally:
        panel.deleteLater()


def test_unchecking_the_last_loaded_member_releases_the_hidden_tail(qapp, monkeypatch):
    panel, nodes = _panel(200, 30, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        panel.tools.check_all()
        shown = panel.model.rowCount(group)
        last = panel.model.index(shown - 1, 0, group)
        panel.view.selectionModel().select(last, QItemSelectionModel.Deselect | QItemSelectionModel.Rows)
        assert panel._selected() == nodes[:shown - 1]
        assert group.data(Qt.CheckStateRole) == Qt.PartiallyChecked
        middle = panel.model.index(3, 0, group)
        panel.view.selectionModel().select(middle, QItemSelectionModel.Deselect | QItemSelectionModel.Rows)
        panel.tools.check_all()
        panel.view.selectionModel().select(middle, QItemSelectionModel.Deselect | QItemSelectionModel.Rows)
        assert panel._selected() == nodes[:3] + nodes[4:], "a middle uncheck keeps the hidden tail checked"
        panel.tools.clear()
        assert panel._selected() == [] and not panel.model.tails
    finally:
        panel.deleteLater()


def test_group_toggle_invert_and_refilter_keep_hidden_checks_exact(qapp, monkeypatch):
    panel, nodes = _panel(180, 25, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        panel.view._toggle_check(group)
        assert panel._selected() == nodes
        panel.tools.invert()
        assert panel._selected() == []
        panel.tools.invert()
        assert panel._selected() == nodes
        panel.tools.search.setText("cache-")
        assert panel._selected() == nodes, "refiltering restores a checked tail without loading it"
        assert panel.model.rowCount(panel.model.index(0, 0)) < len(nodes)
    finally:
        panel.deleteLater()


def test_restoring_a_check_beyond_the_loaded_members_loads_up_to_it(qapp, monkeypatch):
    panel, nodes = _panel(150, 20, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        while panel.model.canFetchMore(group):
            panel.model.fetchMore(group)
        picked = QItemSelection(panel.model.index(100, 0, group), panel.model.index(101, 3, group))
        panel.view.selectionModel().select(picked, QItemSelectionModel.ClearAndSelect)
        assert panel._selected() == nodes[100:102]
        panel.tools.search.setText("cache")
        group = panel.model.index(0, 0)
        assert panel.model.rowCount(group) >= 102
        assert panel._selected() == nodes[100:102]
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("batch", [99, 100, 101])
def test_removing_a_filter_restores_checks_across_the_batch_boundary(qapp, monkeypatch, batch):
    panel, nodes = _panel(200, batch, monkeypatch)
    try:
        queued = []
        panel.queue_requested.connect(queued.append)
        panel.tools.search.setText("cache-1")
        panel.tools.check_all()
        panel.tools.search.clear()
        expected = [nodes[1], *nodes[10:20], *nodes[100:]]
        group = panel.model.index(0, 0)
        assert panel.model.canFetchMore(group)
        panel.queue_selection()
        assert queued == [expected]
        panel.model.fetchMore(group)
        assert panel._selected() == expected
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("start", [0, 39])
def test_invert_includes_unloaded_members_after_the_last_loaded_check(qapp, monkeypatch, start):
    panel, nodes = _panel(132, 40, monkeypatch)
    try:
        reviews = []
        panel.review_requested.connect(reviews.append)
        group = panel.model.index(0, 0)
        picked = QItemSelection(panel.model.index(start, 0, group), panel.model.index(39, 3, group))
        panel.view.selectionModel().select(picked, QItemSelectionModel.ClearAndSelect)
        panel.tools.invert()
        panel.review.click()
        assert reviews == [nodes[:start] + nodes[40:]]
        panel.tools.invert()
        assert panel._selected() == nodes[start:40]
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("action", ["all", "low", "toggle", "review_all", "review_group"])
def test_extending_checks_beyond_a_full_batch_updates_the_displayed_total(qapp, monkeypatch, action):
    panel, nodes = _panel(132, 40, monkeypatch)
    try:
        group = panel.model.index(0, 0)
        selected = panel.view.selectionModel()
        selected.setCurrentIndex(group, QItemSelectionModel.NoUpdate)
        picked = QItemSelection(panel.model.index(0, 0, group), panel.model.index(39, 3, group))
        selected.select(picked, QItemSelectionModel.ClearAndSelect)
        assert group.data(Qt.CheckStateRole) == Qt.PartiallyChecked
        actions = {"all": panel.tools.check_all, "low": panel.tools.low,
                   "toggle": lambda: QTest.keyClick(panel.view, Qt.Key_Space),
                   "review_all": panel.select_all.click, "review_group": panel.select_group.click}
        actions[action]()
        assert panel._selected() == nodes
        assert panel.tools.total.text() == panel.model.caption(len(nodes), sum(node.size for node in nodes))
        assert group.data(Qt.CheckStateRole) == Qt.Checked
    finally:
        panel.deleteLater()


def test_scrolling_to_the_last_loaded_member_loads_the_next_batch(qapp, monkeypatch):
    panel, nodes = _panel(400, 60, monkeypatch)
    try:
        panel.show()
        qapp.processEvents()
        group = panel.model.index(0, 0)
        shown = panel.model.rowCount(group)
        panel.view.scrollTo(panel.model.index(shown - 1, 0, group))
        panel.view.fetch_visible()
        assert panel.model.rowCount(group) > shown
        assert panel.model.rowCount(group) <= len(nodes)
    finally:
        panel.close()
        panel.deleteLater()
