"""Selection controls must never authorize hidden or deferred proposals."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_panel import CleanupPanel
from test_cleanup import home as home  # noqa: PLC0414
from test_gui import _wait


def test_visible_bulk_and_separate_review(qapp, home):
    panel = CleanupPanel()
    requests = []
    panel.review_requested.connect(requests.append)
    panel.set_root(scan(home).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        all_nodes = {n for group in panel.groups for n in group.nodes}
        low = {n for group in panel.groups if group.details.risk == "low" for n in group.nodes}
        panel.tools.low()
        assert low and low < all_nodes and set(panel._selected()) == low
        panel.tools.invert()
        assert set(panel._selected()) == all_nodes - low
        panel.view.setColumnWidth(0, 644)
        panel.tools.search.setText("memory.dmp")
        assert panel.view.columnWidth(0) == 644
        panel.tools.check_all()
        assert not requests and [n.name for n in panel._selected()] == ["memory.dmp"]
        assert panel.model.totals == {0: (1, 25)}
        panel.review.click()
        assert requests == [panel._selected()]
        panel.defer.click()
        assert not panel.select_all.isEnabled()
        panel.tools.kind.setCurrentIndex(3)
        assert panel.model.rowCount() == 1 and not panel.model.nodes_available
        panel.tools.check_all()
        assert not panel._selected() and not panel.review.isEnabled()
        panel.restore.click()
        assert panel.model.nodes_available and panel.select_all.isEnabled()
        assert set(n for g in panel.groups for n in g.nodes) == all_nodes
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_group_partial_state_and_keyboard_toggle(qapp, home):
    panel = CleanupPanel()
    panel.set_root(scan(home).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        index = next(i for i, g in enumerate(panel.groups) if len(g.nodes) > 1)
        group = panel.model.index(index, 0)
        panel.view.setCurrentIndex(panel.model.index(0, 0, group))
        assert group.data(Qt.CheckStateRole) == Qt.PartiallyChecked
        panel.view._toggle_check(group)
        assert group.data(Qt.CheckStateRole) == Qt.Checked
        QTest.keyClick(panel.view, Qt.Key_Space)
        assert group.data(Qt.CheckStateRole) == Qt.Unchecked
        panel.tools.order.setCurrentIndex(1)
        for listed in panel._listed:
            assert listed.nodes == sorted(listed.nodes, key=lambda n: n.modified)
    finally:
        panel.stop(wait=True)
        panel.deleteLater()
