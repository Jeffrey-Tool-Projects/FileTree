"""Long clean-up groups load in batches; checks still cover every member, loaded or not."""

from __future__ import annotations

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt

from je_file_tree.core.cleanup import DETAILS, CleanupGroup
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.node import Node
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_tools import CleanupModel


def _panel(count: int, batch: int, monkeypatch) -> tuple[CleanupPanel, list[Node]]:
    monkeypatch.setattr(CleanupModel, "batch_rows", batch)
    root = Node("owned-batch-root", True, children=[])
    nodes = [Node(f"cache-{number}", False, size=number + 1, parent=root) for number in range(count)]
    root.children.extend(nodes)
    root.size = sum(node.size for node in nodes)
    panel = CleanupPanel()
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.resize(900, 500)
    panel._root = root
    panel._coverage = coverage_of(root)
    panel._groups = [CleanupGroup("browser_cache", nodes, root.size, DETAILS["browser_cache"])]
    panel._rebuild()
    return panel, nodes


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
