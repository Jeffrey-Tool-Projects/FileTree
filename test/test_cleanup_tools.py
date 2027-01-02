"""Selection controls must never authorize hidden or deferred proposals."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest

from je_file_tree.core.cleanup import DETAILS, CleanupGroup
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.formatting import format_size
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.trash_size import TrashUsage
from je_file_tree.gui import i18n
from je_file_tree.gui.bin_labels import bin_caption
from je_file_tree.gui.cleanup_panel import CleanupPanel
from je_file_tree.gui.cleanup_text import title
from je_file_tree.gui.text_scale import scaled_font
from test_cleanup import home as home  # noqa: PLC0414
from test_gui import _wait


_MIB = 1 << 20


@pytest.fixture
def proposals(qapp):
    root = Node("owned-root", True, children=[])
    panel = CleanupPanel()
    for key, sizes in (("browser_cache", [1024, 100, 10, 1]), ("crash_dumps", [100, 10])):
        nodes = [Node(f"entry-{size}", False, size=size * _MIB, allocated=10, parent=root) for size in sizes]
        nodes.append(Node("small", False, size=_MIB - 1, allocated=10 * _MIB, parent=root))
        root.children.extend(nodes)
        panel._groups.append(CleanupGroup(key, nodes, sum(node.size for node in nodes), DETAILS[key]))
    root.size = sum(node.size for node in root.children)
    panel._root = root
    panel._coverage = coverage_of(root)
    panel._rebuild()
    try:
        yield panel
    finally:
        panel.stop(wait=True)
        panel.close()
        panel.deleteLater()


def test_quick_size_threshold_matches_individual_logical_bytes_and_keeps_full_summary(proposals):
    panel = proposals
    minimum = panel.tools.minimum
    snapshot = panel.proposal_summary
    coverage = panel.status.toolTip()
    status = panel.status.text()
    assert minimum.accessibleName() and coverage and panel.tools.reset.isHidden()
    assert [minimum.itemData(i) for i in range(minimum.count())] == [0, _MIB, 10 * _MIB, 100 * _MIB, 1 << 30]
    for position, count in enumerate([6, 5, 3, 1], 1):
        minimum.setCurrentIndex(position)
        expected = [n for n in panel._root.children if n.size >= minimum.currentData()]
        assert len(expected) == count
        assert [n for group in panel._listed for n in group.nodes] == expected
        assert format_size(sum(node.size for node in expected), panel.unit) in panel.status.text()
        assert str(count) in panel.status.text()
        assert panel.status.toolTip() == coverage and panel.proposal_summary == panel.display_summary == snapshot
        assert not panel.tools.reset.isHidden() and not panel.review.isEnabled()
    panel.tools.reset.click()
    assert panel.status.text() == status and panel.tools.reset.isHidden()


def _bounds(panel, widget):
    return QRect(widget.mapTo(panel, widget.rect().topLeft()), widget.size())


@pytest.mark.parametrize(("language", "scale"), [("zh-TW", 1), ("en", 2), ("ja", 1.5)])
def test_hidden_filter_group_expands_again_without_an_extra_resize(proposals, qapp, language, scale):
    panel, tools = proposals, proposals.tools
    previous = i18n.current_language()
    try:
        i18n.set_language(language)
        panel.retranslate()
        panel.setFont(scaled_font(panel.font(), scale))
        panel.setAttribute(Qt.WA_DontShowOnScreen)
        fields = (tools.search, tools.kind, tools.minimum, tools.order, tools.bulk)
        wide = sum(field.sizeHint().width() for field in fields) + 180
        panel.resize(wide, 900)
        panel.show()
        tools.minimum.setCurrentIndex(2)
        tools.order.setCurrentIndex(1)
        group = tools.minimum.parentWidget()
        for _ in range(4):
            qapp.processEvents()
        initial = tools.height()

        # Another page can lay out this hidden group before the tab receives its final width.
        panel.hide()
        group.resize(100, group.height())
        group.layout().invalidate()
        group.updateGeometry()
        for _ in range(4):
            qapp.processEvents()
        panel.show()
        panel.resize(wide + 10, 900)
        for _ in range(5):
            qapp.processEvents()
        areas = [_bounds(tools, field) for field in fields]
        assert tools.height() == initial
        assert all(a.right() < b.left() for a, b in zip(areas, areas[1:], strict=False))
        assert all(rect.top() <= areas[0].center().y() <= rect.bottom() for rect in areas)
        assert (tools.minimum.currentIndex(), tools.order.currentIndex()) == (2, 1)
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize("language", ["zh-TW", "en"])
def test_large_text_keeps_checked_hidden_and_bin_totals_visible(proposals, qapp, language):
    panel = proposals
    before = i18n.current_language()
    total, bin_label, refresh = panel.tools.total, panel.bin_totals, panel.bin_refresh
    try:
        i18n.set_language(language)
        panel.retranslate()
        panel.setFont(scaled_font(panel.font(), 2))
        panel.setAttribute(Qt.WA_DontShowOnScreen)
        # Windows offscreen without system fonts uses a square for every Latin letter.
        narrow = max(540, refresh.sizeHint().width() + 13 * panel.fontMetrics().height())
        panel.resize(narrow, 750)
        panel.show()
        panel.tools.low()
        panel.tools.minimum.setCurrentIndex(3)
        panel.tools.kind.setCurrentIndex(1)
        for _ in range(4):
            qapp.processEvents()
        assert len(panel._selected()) == 2 and len(panel.selection.hidden) == 3
        assert panel.model.caption(2, 1124 * _MIB) in total.text()
        assert i18n.tr("clean_hidden", count="3") in total.text()
        assert bin_label.text() == i18n.tr("bin_label_scope_unknown")
        assert bin_label.textFormat() == Qt.PlainText
        for label in (total, bin_label):
            assert label.width() > 0 and label.height() >= label.heightForWidth(label.width())
        selected, bins, button = (_bounds(panel, widget) for widget in (total, bin_label, refresh))
        assert selected.bottom() < bins.top() and bins.right() < button.left()
        assert bins.top() <= button.center().y() <= bins.bottom()
        assert max(bins.bottom(), button.bottom()) < panel.view.y() and panel.view.height() >= 120
        captions = sum(label.fontMetrics().horizontalAdvance(label.text()) for label in (total, bin_label))
        panel.resize(captions + refresh.sizeHint().width() + 100, 750)
        for _ in range(4):
            qapp.processEvents()
        selected, bins, button = (_bounds(panel, widget) for widget in (total, bin_label, refresh))
        assert selected.right() < bins.left() and bins.right() < button.left()
        assert selected.top() <= bins.center().y() <= selected.bottom()
        assert selected.width() >= total.fontMetrics().horizontalAdvance(total.text())
    finally:
        i18n.set_language(before)


def test_long_partial_bin_details_leave_room_for_suggestions(proposals, qapp):
    panel = proposals
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.resize(540, 535)
    panel.show()
    root = "/" + "nested volume/" * 80
    usage = TrashUsage(123, 2, False, ("<denied> could not query\n" * 80).strip())
    panel.set_bin_metadata(root, usage)
    for _ in range(4):
        qapp.processEvents()
    label = panel.bin_totals
    assert label.text() == label.accessibleName() == bin_caption(root, usage)
    assert i18n.tr("bin_labels_hint") in label.toolTip()
    assert "total unknown" in label.toolTip() and "&lt;denied&gt;" in label.toolTip()
    assert panel.width() == 540 and panel.view.height() >= 120
    assert 0 < label.height() <= 4 * label.fontMetrics().lineSpacing()


def test_filter_reset_keeps_order_collapsed_groups_and_restores_only_checked_rows(proposals, qapp):
    panel = proposals
    panel.setAttribute(Qt.WA_DontShowOnScreen)
    panel.resize(680, 480)
    panel.show()
    qapp.processEvents()
    panel.view.collapse(panel.model.index(0, 0))
    tools = panel.tools
    tools.order.setCurrentIndex(2)
    assert not tools.reset.isVisible()
    tools.low()
    original = panel._selected()
    requests, queued = [], []
    panel.review_requested.connect(requests.append)
    panel.queue_requested.connect(queued.append)
    tools.kind.setCurrentIndex(1)
    tools.search.setText(" EnTrY-1 ")
    tools.minimum.setCurrentIndex(3)
    assert panel._selected() == original[:2] and set(original[2:]) == panel.selection.hidden
    panel.review.click()
    panel.queue_selection()
    assert requests == queued == [original[:2]]
    tools.search.setText("no-such-path")
    assert not panel.select_all.isEnabled() and not panel.review.isEnabled()
    assert "No matches" in panel.status.text() and tools.reset.isVisible()
    changes = []
    panel.model.modelReset.connect(lambda: changes.append(1))
    QTest.keyClick(tools.reset, Qt.Key_Space)
    assert changes == [1] and not tools.reset.isVisible()
    assert not tools.search.text() and tools.kind.currentIndex() == tools.minimum.currentData() == 0
    assert tools.order.currentIndex() == 2 and not panel.view.isExpanded(panel.model.index(0, 0))
    assert panel._selected() == original and not panel.selection.hidden and requests == queued == [original[:2]]


def test_retranslated_rule_search_no_longer_offers_old_language_results(proposals):
    panel = proposals
    before = i18n.current_language()
    panel.tools.check_all()
    original = set(panel._selected())
    panel.tools.search.setText(title("browser_cache").upper())
    assert len(panel._listed) == 1 and format_size(panel.groups[0].size, panel.unit) in panel.status.text()
    try:
        i18n.set_language("zh-TW")
        panel.retranslate()
        assert not panel._listed and not panel.review.isEnabled() and not panel.select_all.isEnabled()
        assert panel.tools.reset.text() == i18n.tr("saved_reset")
        panel.tools.search.setText(title("browser_cache"))
        assert len(panel._selected()) == 5
        panel.tools.reset.click()
        assert set(panel._selected()) == original
    finally:
        i18n.set_language(before)


@pytest.mark.parametrize("protected", [True, False])
def test_filtered_inspection_totals_stay_read_only_when_all_suggestions_were_deferred(proposals, protected):
    panel = proposals
    panel.tools.check_all()
    panel.defer.click()
    assert not panel.groups
    if protected:
        group = panel._original[0]
        panel._protected = [replace(group, details=replace(group.details, risk="protected"))]
    panel.tools.kind.setCurrentIndex(5 if protected else 3)
    panel.tools.search.setText("entry-1024")
    assert "1.0 GB" in panel.status.text() and "view only" in panel.status.text().lower()
    panel.tools.minimum.setCurrentIndex(4)
    panel.tools.check_all()
    assert not panel.model.nodes_available and not panel._selected() and not panel.select_all.isEnabled()
    panel.tools.search.setText("small")
    assert not panel._listed and "No matches" in panel.status.text()
    panel.tools.reset.click()
    assert not panel._listed and not panel._selected() and panel.restore.isEnabled()
    panel.restore.click()
    assert len(panel._listed) == 2 and not panel.review.isEnabled()


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_size_and_risk_controls_survive_retranslation_and_live_hold(proposals, language):
    panel = proposals
    before = i18n.current_language()
    tools = panel.tools
    tools.kind.setCurrentIndex(2)
    tools.minimum.setCurrentIndex(3)
    tools.order.setCurrentIndex(1)
    panel._partial = True
    try:
        i18n.set_language(language)
        panel.retranslate()
        assert tools.kind.currentIndex() == 2 and tools.order.currentIndex() == 1
        assert tools.kind.toolTip() == i18n.tr("cleanup_risk_manual")
        assert tools.minimum.currentData() == 100 * _MIB and tools.minimum.accessibleName()
        assert len(panel._listed) == 1 and panel._listed[0].size == 100 * _MIB
        assert not panel.coverage_banner.isHidden() and not panel.allow_precheck
        assert panel.hold_results() and not tools.reset.isEnabled()
        tools.reset.click()
        assert tools.kind.currentIndex() == 2 and tools.minimum.currentData() == 100 * _MIB
    finally:
        i18n.set_language(before)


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
