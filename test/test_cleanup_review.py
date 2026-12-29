"""The review queue is mandatory for cleanup and preserves unchecked/protected entries."""

from pathlib import Path
import threading

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QScrollArea

from je_file_tree.core.protected import PROGRAMS, Protection
from je_file_tree.core.scanner import scan
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import ReviewPlan, Source
from je_file_tree.core.savings import Savings
from je_file_tree.gui.cleanup_review import CleanupReview, ReviewModel
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.cleanup_text import explanation
from je_file_tree.gui import cleanup_review, file_actions, i18n, undo_worker
from test_gui import _wait
from test_cleanup import age_tree


def test_review_collapses_children_and_shows_protection_and_consequences(qapp, tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "node_modules"
    folder.mkdir()
    (folder / "file").write_bytes(b"data")
    (tmp_path / "safe.dmp").write_bytes(b"dump")
    root = scan(tmp_path).root
    by_name = {node.name: node for node in root.children}
    protected = by_name["node_modules"]
    safe = by_name["safe.dmp"]
    guard = Protection(protected.path, PROGRAMS)
    dialog = CleanupReview([protected, protected.children[0], safe],
                           {protected: "build_output", safe: "crash_dumps"}, [guard], "B", root)
    try:
        assert dialog.model.rowCount() == 2
        assert dialog.model.columnCount() == 4
        assert dialog.model.data(dialog.model.index(0, 1)) == protected.path
        assert "installed programs" in dialog.model.risk_text(0)
        assert "building the project again" in dialog.model.details_text(0)
        assert dialog.selected_nodes() == [], "uncertain rules must start unchecked"
        dialog.model.setData(dialog.model.index(1, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
        assert dialog.model.setData(dialog.model.index(0, 0), Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        _wait(qapp, lambda: "1 entries" in dialog.summary.text() and "free now" in dialog.summary.toolTip())
        assert dialog.selected_nodes() == [safe]
        assert dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
        assert "0–" in dialog.summary.text() and "empty the Recycle Bin" in dialog.summary.text()
        assert "Moving to Trash does not free space" in dialog.summary.toolTip(), "the full figures one hover away"
        opened = []
        monkeypatch.setattr(file_actions, "reveal_in_file_manager", lambda path: opened.append(path) or True)
        dialog.view.setCurrentIndex(dialog.model.index(1, 1))
        dialog._open_folder()
        assert opened == [safe.path]
        dialog.reject()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert (folder / "file").read_bytes() == b"data"
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_unchecking_every_entry_disables_continue(qapp, tmp_path: Path) -> None:
    (tmp_path / "file").write_bytes(b"data")
    root = scan(tmp_path).root
    dialog = CleanupReview(root.children, {}, [], "B", root)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        qapp.processEvents()
        index = dialog.model.index(0, 0)
        dialog.view.setFocus()
        dialog.view.setCurrentIndex(index)
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Space)
        assert dialog.model.data(index, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked
        _wait(qapp, lambda: "free now" in dialog.summary.toolTip() and "0 entries" in dialog.summary.text())
        assert dialog.selected_nodes() == []
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_card_inspection_does_not_toggle_and_only_the_checkbox_changes_the_batch(qapp, tmp_path):
    (tmp_path / "example").write_bytes(b"data")
    root = scan(tmp_path).root
    node = root.children[0]
    dialog = CleanupReview([node], {node: "build_output"}, [], "B", root)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.cards.set_mode(TILES)
        dialog.show()
        qapp.processEvents()
        tiles = dialog.cards.active
        rect = tiles.visualRect(dialog.model.index(0, 0))
        assert rect.width() > tiles.viewport().width() // 2
        QTest.mouseClick(tiles.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        assert dialog.selected_nodes() == [] and node.path in dialog.details.toPlainText()
        check = tiles.itemDelegate().check_rect(rect)
        QTest.mouseClick(tiles.viewport(), Qt.MouseButton.LeftButton, pos=check.center())
        assert dialog.selected_nodes() == [node]
        dialog.cards.set_mode(DETAILS)
        assert dialog.cards.active is dialog.view and dialog.selected_nodes() == [node]
        dialog.view.setCurrentIndex(dialog.model.index(0, 2))
        dialog.cards.set_mode(TILES)
        QTest.keyClick(tiles, Qt.Key.Key_Space)
        assert dialog.selected_nodes() == []
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_select_all_reviews_every_group_and_keeps_manual_unchecked(qapp, tmp_path) -> None:
    from conftest import make_tree
    from je_file_tree.gui.cleanup_panel import CleanupPanel
    from je_file_tree.gui.tree_model import NODE_ROLE

    make_tree(tmp_path, {"AppData": {"Local": {
        "pip": {"Cache": {"wheel": b"data"}}, "Temp": {"private.tmp": b"private"},
        "Google": {"Chrome": {"User Data": {"Default": {"Cache": {"page": b"data"}}}}},
    }}})
    age_tree(tmp_path)
    root = scan(tmp_path).root
    panel = CleanupPanel()
    requests = []
    panel.review_requested.connect(requests.append)
    try:
        panel.set_root(root)
        _wait(qapp, lambda: not panel.busy)
        panel.select_all.click()
        assert sorted(node.name for node in requests[0]) == ["Cache", "Cache", "Temp"]
        selected = [index.data(NODE_ROLE) for index in panel.view.selectionModel().selectedRows()
                    if index.data(NODE_ROLE) is not None]
        assert set(selected) == set(requests[0])
        all_dialog = CleanupReview(requests[0], panel.reasons_for(requests[0]), [], "B", root)
        try:
            assert [node.parent.name for node in all_dialog.selected_nodes()] == ["Default"]
            assert len(all_dialog.model.nodes) == 3  # The package cache now requires a manual check.
        finally:
            all_dialog.shutdown()
            all_dialog.deleteLater()
        row = next(index for index, group in enumerate(panel.groups) if group.key == "temp")
        panel.view.setCurrentIndex(panel.model.index(row, 0))
        assert panel.select_group.text() == "Review manually"
        panel.select_current_group()
        dialog = CleanupReview(requests[1], panel.reasons_for(requests[1]), [], "B", root)
        try:
            assert dialog.selected_nodes() == []
            assert "minimum age: 7 days" in dialog.model.details_text(0)
            assert "cannot necessarily be recreated" in dialog.model.details_text(0)
        finally:
            dialog.shutdown()
            dialog.deleteLater()
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_risk_and_full_details_preserve_all_three_initial_selection_rules(qapp) -> None:
    root = Node("owned-review-root", True, children=[])
    ordinary, low, manual = [Node(name, False, size=123, allocated=4096, modified=1_700_000_000,
                                 parent=root) for name in ("ordinary", "cache", "build")]
    root.children.extend((ordinary, low, manual))
    model = ReviewModel(root.children, {low: "browser_cache", manual: "build_output"},
                        [Protection(manual.path, PROGRAMS)], "B")
    assert model.selected_nodes() == [ordinary, low]
    assert model.risk_text(0) == "Needs a closer look"
    assert "unchecked" not in model.details_text(0)
    assert model.risk_text(1) == "Lower risk"
    assert "installed programs" in model.risk_text(2)
    details = model.details_text(2)
    assert details.count(explanation("build_output")) == 1
    assert all(value in details for value in (manual.path, "Modified:", "123 B", "4,096 B",
                                              "Risk:", "Protection:", "building the project again"))


def test_details_keyboard_selection_scroll_and_tab_escape(qapp, tmp_path) -> None:
    (tmp_path / ("long-name-" * 15)).write_bytes(b"data")
    root = scan(tmp_path).root
    node = root.children[0]
    dialog = CleanupReview([node], {node: "build_output"}, [], "B", root)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.details.setFixedHeight(dialog.details.fontMetrics().lineSpacing() * 3)
        dialog.resize(980, 600)
        dialog.show()
        qapp.processEvents()
        dialog.view.setFocus()
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Space)
        _wait(qapp, lambda: dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled())
        assert dialog.selected_nodes() == [node]
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
        assert dialog.focusWidget() is dialog.details
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        assert dialog.details.textCursor().selectedText().replace("\u2029", "\n") == dialog.model.details_text(0)
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dialog.details.textCursor().atStart()
        assert dialog.details.verticalScrollBar().value() == 0
        assert dialog.details.verticalScrollBar().maximum() > 0
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert dialog.details.verticalScrollBar().value() > 0
        assert dialog.details.textCursor().atEnd()
        assert dialog.details.viewport().rect().contains(dialog.details.cursorRect())
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
        assert dialog.focusWidget() is dialog.open_folder
        assert dialog.scope.text() == root.path
        assert dialog.view.horizontalScrollBar().maximum() == 0
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_replaced_estimate_cannot_overwrite_latest_checked_selection(qapp, tmp_path, monkeypatch) -> None:
    from je_file_tree.gui import cleanup_review

    (tmp_path / "first").write_bytes(b"one")
    (tmp_path / "second").write_bytes(b"two")
    root = scan(tmp_path).root
    started, release = threading.Event(), threading.Event()

    def estimate(nodes, **_kwargs):
        if len(nodes) == 2:
            started.set()
            release.wait(5)
        return Savings(len(nodes), 0, 0, None, None, True)

    monkeypatch.setattr(cleanup_review, "estimate_savings", estimate)
    dialog = CleanupReview(root.children, {}, [], "B", root)
    try:
        _wait(qapp, started.is_set)
        dialog.model.setData(dialog.model.index(0, 0), Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        _wait(qapp, lambda: dialog._current is None)
        latest = dialog.summary.text()
        assert "1 entries" in latest and "(up to unknown)" in latest
        assert "after emptying the Recycle Bin: unknown" in dialog.summary.toolTip()
        release.set()
        _wait(qapp, lambda: not dialog._running)
        assert dialog.summary.text() == latest
        assert dialog.selected_nodes() == [root.children[1]]
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("close_early", [False, True])
def test_rapid_changes_bound_estimates_and_keep_only_the_latest_selection(qapp, tmp_path, monkeypatch, close_early):
    from je_file_tree.gui import cleanup_review

    for name in ("one", "two", "three"):
        (tmp_path / name).write_bytes(b"x")
    root = scan(tmp_path).root
    release = threading.Event()
    batches = []

    def estimate(nodes, **_kwargs):
        batches.append(nodes)
        release.wait(5)
        return Savings(len(nodes), 0, 0, None, None, True)

    monkeypatch.setattr(cleanup_review, "estimate_savings", estimate)
    dialog = CleanupReview(root.children, {}, [], "B", root)
    try:
        _wait(qapp, lambda: len(batches) == 1)
        dialog.select_all.click()
        _wait(qapp, lambda: len(batches) == 2)
        for _ in range(10):
            dialog.select_all.click()
        dialog.model.setData(dialog.model.index(2, 0), Qt.Checked, Qt.CheckStateRole)
        assert len(dialog._running) == 2 and dialog.estimate is None
        # One entry is checked: Continue does not wait for the advisory estimate.
        assert dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
        if close_early:
            dialog.reject()
            release.set()
            _wait(qapp, lambda: not dialog._running and not dialog._finish_waiting)
            assert dialog.estimate is None and batches == [root.children, []]
            return
        release.set()
        _wait(qapp, lambda: dialog.estimate is not None and not dialog._running)
        assert batches == [root.children, [], [root.children[2]]]
        assert dialog.estimate.logical == 1
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()


def test_close_joins_estimate_and_ignores_its_late_reply(qapp, tmp_path, monkeypatch) -> None:
    from je_file_tree.gui import cleanup_review

    (tmp_path / "file").write_bytes(b"data")
    root = scan(tmp_path).root
    started, release = threading.Event(), threading.Event()
    cancellations = []

    def estimate(_nodes, *, cancel, **_kwargs):
        cancellations.append(cancel)
        started.set()
        release.wait(5)
        return Savings(999, 999, 0, 999, 999, True)

    monkeypatch.setattr(cleanup_review, "estimate_savings", estimate)
    dialog = CleanupReview(root.children, {}, [], "B", root)
    finished = []
    dialog.finished.connect(finished.append)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        _wait(qapp, started.is_set)
        summary = dialog.summary.text()
        dialog.reject()
        assert cancellations[0].is_set() and not finished and not dialog.isEnabled()
        release.set()
        _wait(qapp, lambda: bool(finished))
        assert finished == [QDialog.DialogCode.Rejected]
        assert dialog.summary.text() == summary
        assert not dialog._running
    finally:
        release.set()
        dialog.shutdown()
        dialog.deleteLater()


def test_manual_review_bulk_toggle_updates_both_views_once(qapp, tmp_path):
    for name in ("one.dmp", "two.dmp"):
        (tmp_path / name).write_bytes(b"dump")
    root = scan(tmp_path).root
    nodes = list(root.children)
    dialog = CleanupReview(nodes, dict.fromkeys(nodes, "crash_dumps"), [], "B", root, precheck=False)
    updates = []
    dialog.model.selection_changed.connect(lambda: updates.append(dialog.selected_nodes()))
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        qapp.processEvents()
        assert dialog.select_all.isVisible()
        assert not dialog.selected_nodes()
        dialog.cards.set_mode(TILES)
        dialog.select_all.click()
        assert updates == [nodes]
        assert dialog.select_all.text() == "Deselect all"
        _wait(qapp, lambda: dialog.estimate is not None)
        assert dialog.estimate.logical == 8
        dialog.cards.set_mode(DETAILS)
        assert dialog.summary.toolTip()
        dialog.model.setData(dialog.model.index(0, 0), Qt.Unchecked, Qt.CheckStateRole)
        assert not dialog.summary.toolTip(), "the two-entry estimate is stale while the new one is pending"
        assert dialog.select_all.text() == "Select all"
        dialog.select_all.click()
        dialog.select_all.click()
        assert updates == [nodes, nodes[1:], nodes, []]
        _wait(qapp, lambda: dialog.estimate is not None)
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
        assert all((tmp_path / n.name).exists() for n in nodes)
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_partial_checks_can_be_cleared_and_restored_in_one_keyboard_step(qapp, tmp_path):
    root = Node(str(tmp_path), True, children=[])
    root.children.extend(Node(name, False, parent=root, size=10) for name in ("cache", "build", "other"))
    cache, manual, other = root.children
    dialog = CleanupReview(root.children, {cache: "browser_cache", manual: "build_output"}, [], "B", root)
    changes = []
    dialog.model.selection_changed.connect(lambda: changes.append(dialog.selected_nodes()))
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        qapp.processEvents()
        ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        initial = [cache, other]
        assert dialog.selected_nodes() == initial
        dialog.select_all.setFocus()
        QTest.keyClick(dialog.focusWidget(), Qt.Key_Tab)
        assert dialog.focusWidget() is dialog.clear_checks
        QTest.keyClick(dialog.focusWidget(), Qt.Key_Space)
        assert changes == [[]] and not ok.isEnabled()
        assert not dialog.clear_checks.isVisible()
        dialog.restore_checks.setFocus()
        QTest.keyClick(dialog.focusWidget(), Qt.Key_Space)
        assert changes == [[], initial] and ok.isEnabled()
        dialog.restore_checks.click()
        assert changes == [[], initial]
        dialog.cards.set_mode(TILES)
        dialog.select_all.click()
        assert not dialog.clear_checks.isVisible()
        dialog.restore_checks.click()
        assert changes == [[], initial, root.children, initial]
        _wait(qapp, lambda: dialog.estimate is not None)
        assert dialog.estimate.logical == 20 and dialog.isVisible()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def _highlight_row(view, row):
    flags = QItemSelectionModel.SelectionFlag
    view.selectionModel().setCurrentIndex(view.model().index(row, 0), flags.ClearAndSelect | flags.Rows)


@pytest.mark.parametrize("mode", [DETAILS, TILES])
def test_queue_removal_clears_inspection_and_reset_keeps_only_surviving_defaults(qapp, tmp_path, mode):
    root = Node(str(tmp_path), True, children=[])
    root.children.extend(Node(name, False, parent=root) for name in ("other", "Discord", "build"))
    other, cache, manual = root.children
    dialog = CleanupReview(root.children, {cache: "app_caches", manual: "build_output"}, [], "B", root)
    removed = []
    try:
        dialog.show_queue(ReviewPlan({n: {Source.CLEANUP} for n in root.children}, []), removed.extend)
        dialog.cards.set_mode(mode)
        _highlight_row(dialog.cards.active, 1)
        assert cache.path in dialog.details.toPlainText() and "Discord" in dialog.activity.caption.text()
        assert dialog.selected_nodes() == [other, cache]
        dialog._remove_rows.click()
        assert removed == [cache] and dialog.selected_nodes() == [other]
        assert not dialog.details.toPlainText() and not dialog.activity.caption.text()
        assert not dialog.open_folder.isEnabled() and not dialog._remove_rows.isEnabled()
        dialog.select_all.click()
        assert dialog.selected_nodes() == [other, manual]
        dialog.restore_checks.click()
        assert dialog.selected_nodes() == [other]
        _highlight_row(dialog.cards.active, 1)
        assert manual.path in dialog.details.toPlainText()
        assert dialog.open_folder.isEnabled() and dialog._remove_rows.isEnabled()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("key", [Qt.Key_Return, Qt.Key_Enter])
def test_enter_only_activates_the_focused_review_action(qapp, tmp_path, key):
    root = Node(str(tmp_path), True, children=[])
    root.children.extend(Node(name, False, parent=root) for name in ("cache", "build", "other"))
    cache, manual, other = root.children
    dialog = CleanupReview(root.children, {cache: "browser_cache", manual: "build_output"}, [], "B", root)
    removed = []

    def press(widget):
        widget.setFocus()
        assert dialog.focusWidget() is widget
        QTest.keyClick(widget, key)
        qapp.processEvents()

    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show_queue(ReviewPlan({n: {Source.CLEANUP} for n in root.children}, []), removed.extend)
        dialog.show()
        _wait(qapp, lambda: dialog.estimate is not None)
        press(dialog.select_all)
        assert dialog.isVisible() and dialog.selected_nodes() == root.children
        press(dialog.restore_checks)
        assert dialog.selected_nodes() == [cache, other]
        press(dialog.clear_checks)
        assert dialog.isVisible() and not dialog.selected_nodes()
        press(dialog.restore_checks)
        press(dialog.scope)
        for mode in (DETAILS, TILES):
            dialog.cards.set_mode(mode)
            press(dialog.cards.active)
            assert dialog.isVisible() and dialog.selected_nodes() == [cache, other]
        _highlight_row(dialog.cards.active, 1)
        press(dialog._remove_rows)
        assert removed == [manual] and dialog.isVisible()
        press(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))
        _wait(qapp, lambda: dialog.result() == QDialog.DialogCode.Accepted)
        assert dialog.selected_nodes() == [cache, other]
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_long_queue_actions_wrap_without_hiding_the_confirmation_or_requiring_sideways_scroll(qapp, tmp_path):
    root = Node(str(tmp_path), True, children=[])
    node = Node("cache", False, parent=root)
    root.children.append(node)
    dialog = CleanupReview([node], {}, [], "B", root)
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show_queue(ReviewPlan({node: {Source.CLEANUP}}, []), lambda _rows: None)
        dialog._remove_rows.setMinimumWidth(360)
        ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setMinimumWidth(240)
        dialog.resize(560, 720)
        dialog.show()
        qapp.processEvents()
        assert not dialog.findChild(QScrollArea).horizontalScrollBar().maximum()
        assert dialog._remove_rows.width() >= 360 and ok.width() >= 240
        _highlight_row(dialog.view, 0)
        dialog.open_folder.setFocus()
        QTest.keyClick(dialog.focusWidget(), Qt.Key_Tab)
        assert dialog.focusWidget() is dialog._remove_rows
    finally:
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_queued_undo_hint_counts_the_folder_itself(qapp, tmp_path, monkeypatch, platform, language):
    (tmp_path / "folder").mkdir()
    root = scan(tmp_path).root
    folder = root.children[0]
    folder.file_count, folder.dir_count = 99_998, 1
    model = ReviewModel([folder], {}, [], "B", precheck=False)
    model.plan = ReviewPlan({folder: {Source.RECLAIM}}, [])
    monkeypatch.setattr(cleanup_review, "platform", platform)
    i18n.set_language(language)
    try:
        supported = platform != "darwin"
        expected = (i18n.tr("queue_undo_check", seconds=str(undo_worker.OFFER_SECONDS)) if supported
                    else i18n.tr("queue_undo_platform"))
        assert expected in model.details_text(0)
        folder.file_count += 1
        expected = i18n.tr("queue_undo_limit", count="100,000") if supported else i18n.tr("queue_undo_platform")
        assert expected in model.details_text(0)
        assert not model.selected_nodes()
    finally:
        i18n.set_language("en")


def test_large_card_review_shows_first_and_last_without_enumerating_offscreen_rows(qapp, tmp_path, monkeypatch):
    root = Node(str(tmp_path), True, children=[])
    root.children.extend(Node(str(i), False, parent=root) for i in range(20_000))
    calls = 0

    class CountingModel(ReviewModel):
        def rowCount(self, *args):  # noqa: N802 - Qt
            nonlocal calls
            calls += 1
            return super().rowCount(*args)

    monkeypatch.setattr(cleanup_review, "ReviewModel", CountingModel)
    dialog = CleanupReview(root.children, {}, [], "B", root, precheck=False)
    try:
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.cards.set_mode(TILES)
        dialog.show()
        qapp.processEvents()
        cards = dialog.cards.active
        first, last = dialog.model.index(0, 0), dialog.model.index(19_999, 0)
        assert cards.visualRect(first).intersects(cards.viewport().rect())
        cards.setCurrentIndex(last)
        cards.scrollTo(last)
        qapp.processEvents()
        assert cards.visualRect(last).intersects(cards.viewport().rect())
        assert root.children[-1].path in dialog.details.toPlainText()
        QTest.keyClick(cards, Qt.Key.Key_Space)
        assert dialog.selected_nodes() == [root.children[-1]]
        dialog.cards.set_mode(DETAILS)
        assert dialog.view.currentIndex() == last
        assert calls < len(root.children) // 2
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_precheck_decides_once_per_rule_for_groups_keys_and_unclassified_rows(qapp) -> None:
    from je_file_tree.core.cleanup import DETAILS as RULES, CleanupGroup
    root = Node("owned-precheck-root", True, children=[])
    nodes = [Node(f"n{number}", False, size=1, parent=root) for number in range(6)]
    root.children.extend(nodes)
    low = CleanupGroup("browser_cache", nodes[:2], 2, RULES["browser_cache"])
    manual = CleanupGroup("build_output", nodes[2:4], 2, RULES["build_output"])
    reasons = {nodes[0]: low, nodes[1]: low, nodes[2]: manual, nodes[3]: "build_output", nodes[4]: "browser_cache"}
    model = ReviewModel(nodes, reasons, [], "B")
    assert model.selected_nodes() == [nodes[0], nodes[1], nodes[4], nodes[5]]
    every_low = ReviewModel(nodes, dict.fromkeys(nodes, low), [], "B")
    assert every_low.selected_nodes() == nodes
    incomplete = ReviewModel(nodes, reasons, [], "B", precheck=False)
    assert incomplete.selected_nodes() == []
    for review in (model, every_low, incomplete, ReviewModel(nodes, dict.fromkeys(nodes, manual), [], "B")):
        initial = review.selected_nodes()
        review.toggle_all()
        assert review.selected_nodes() != initial
        review.restore_checks()
        assert review.selected_nodes() == initial


def test_group_reasons_name_each_suggestion_once_and_the_later_group_wins():
    from je_file_tree.core.cleanup import CleanupGroup, GroupReasons

    root = Node("R:/root", True, children=[])
    a, b, c = (Node(name, False, parent=root) for name in "abc")
    first = CleanupGroup("temp", [a, b], 2)
    second = CleanupGroup("browser_cache", [b], 1)
    unused = CleanupGroup("logs", [c], 1)
    reasons = GroupReasons.for_batch([a, b], [first, second, unused])
    assert reasons == {a: first, b: second} and set(map(id, reasons.groups)) == {id(first), id(second)}
    only = GroupReasons.for_batch([a], [first, second])
    assert only == {a: first} and only.groups == (first,)
    assert not GroupReasons.for_batch([c], [first]) and GroupReasons.for_batch([c], [first]).groups == ()
