"""Queue controls hand explicit rows to the ordinary review and confirmation path."""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox
import pytest

from je_file_tree.core import windows_restore
from je_file_tree.core.operations import MoveReceipt
from je_file_tree.core.duplicates import DuplicateGroup
from je_file_tree.core.media_distribution import MediaFile
from je_file_tree.core.operation_journal import OperationJournal
from je_file_tree.core.node import Node
from je_file_tree.core.review_queue import ReviewQueue, Source
from je_file_tree.core.scanner import scan
from je_file_tree.core.snapshot import pack_snapshot
from je_file_tree.gui import file_actions, main_window, trash_worker
from je_file_tree.gui.cards import DETAILS, TILES
from je_file_tree.gui.cleanup_review import CleanupReview
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.media_distribution import MediaDialog
from je_file_tree.gui.recent_actions import _cells
from je_file_tree.gui.reclaim_dialog import ReclaimDialog, reclaim_sources
from je_file_tree.gui.review_page import ReviewPage
from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414
from test_reclaim_gui import _check, _plan_tree, _scanned_plan


@contextmanager
def _queued_rows(window, root, surface):
    controller = window.review_queue
    window.results.tree_model.set_root(root)
    controller.queue = ReviewQueue(root)
    assert controller.queue.add(root.children, Source.MEDIA) == 0
    controller.refresh()
    if surface == "page":
        page = window.results.review_view()
        yield page.table, page.remove, page.selected_nodes
        return
    dialog = CleanupReview(root.children, {}, [], "B", root, precheck=False)
    try:
        dialog.show_queue(controller.queue.plan(), controller.remove)
        dialog.cards.set_mode(surface)
        dialog.model.setData(dialog.model.index(0, 0), Qt.Checked, Qt.CheckStateRole)
        yield dialog.cards.active, dialog._remove_rows, dialog.selected_nodes
    finally:
        dialog.shutdown()
        dialog.deleteLater()


@pytest.mark.parametrize("surface", ["page", DETAILS, TILES])
def test_queue_ranges_remove_only_highlighted_rows_with_bounded_model_calls(window, tmp_path, monkeypatch, surface):
    root = Node(str(tmp_path), True, children=[])
    nodes = root.children
    for i in range(200):
        info = SimpleNamespace(st_dev=1, st_ino=i + 1, st_mode=0o100644, st_nlink=1,
                               st_ctime_ns=1, st_mtime_ns=1, st_size=1)
        nodes.append(Node(str(i), False, parent=root, size=1, allocated=1, snapshot=pack_snapshot(info)))
    queue = window.review_queue
    with _queued_rows(window, root, surface) as (table, remove, selected):
        model, selection = table.model(), table.selectionModel()
        flags = QItemSelectionModel.SelectionFlag
        last = model.columnCount() - 1
        original, calls = model.flags, 0

        def count_flags(index):
            nonlocal calls
            calls += 1
            return original(index)

        with monkeypatch.context() as patch:
            patch.setattr(model, "flags", count_flags)
            selection.select(QItemSelection(model.index(100, 0), model.index(198, last)), flags.ClearAndSelect)
            selection.select(QItemSelection(model.index(3, 0), model.index(99, last)), flags.Select)
            assert remove.isEnabled()
            assert selected() == (nodes[3:199] if surface == "page" else nodes[:1])
            highlight_calls = calls
            remove.click()
            discard_calls = calls - highlight_calls
        assert list(queue.queue.plan().sources) == [*nodes[:3], nodes[-1]]
        assert not remove.isEnabled() and model.rowCount() == 4
        assert selected() == ([] if surface == "page" else nodes[:1])
        selection.select(QItemSelection(model.index(0, 1), model.index(2, last)), flags.ClearAndSelect)
        assert not remove.isEnabled()
        selection.select(QItemSelection(model.index(1, 0), model.index(3, 0)), flags.Select)
        assert remove.isEnabled()
        assert selected() == (nodes[1:3] if surface == "page" else nodes[:1])
        remove.click()
        assert list(queue.queue.plan().sources) == [nodes[0], nodes[-1]]
        assert selected() == ([] if surface == "page" else nodes[:1])
        assert max(highlight_calls, discard_calls) < 50, (highlight_calls, discard_calls)


def test_queue_page_wraps_long_actions_and_preserves_keyboard_order(window, qapp):
    page = ReviewPage(window.review_queue)
    try:
        page.setAttribute(Qt.WA_DontShowOnScreen)
        for button in (page.review, page.remove, page.clear):
            button.setMinimumWidth(265)
            button.setEnabled(True)
        page.resize(580, 470)
        page.show()
        qapp.processEvents()
        assert page.width() == 580
        assert page.table.height() >= 150
        page.review.setFocus()
        for button in (page.remove, page.clear):
            assert button.width() >= 265 and page.rect().contains(button.mapTo(page, button.rect().bottomRight()))
            QTest.keyClick(page.focusWidget(), Qt.Key_Tab)
            assert page.focusWidget() is button
    finally:
        page.close()
        page.deleteLater()


@contextmanager
def _queue_dialog(window, qapp, root, source):
    if source == Source.MEDIA:
        dialog = MediaDialog(root, "auto", partial=True, parent=window)
        dialog._open_source([MediaFile(node, (20, 10)) for node in root.children], "")
        dialog.status.setText("Partial survey")
        dialog.file_table.selectAll()
    else:
        dialog = ReclaimDialog(reclaim_sources(window.results), "auto", window)
        for node in root.children:
            _check(dialog, node, qapp)
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    qapp.processEvents()
    try:
        yield dialog
    finally:
        if source == Source.MEDIA:
            dialog.shutdown()
        dialog.reject()
        dialog.deleteLater()


@pytest.mark.parametrize("source", [Source.MEDIA, Source.RECLAIM])
def test_queue_feedback_preserves_refusals_for_retry(window, qapp, tmp_path, source, monkeypatch):
    root = _scanned_plan(window, qapp, _plan_tree(tmp_path))
    first, second, third = root.children
    queue = window.review_queue
    queue.add([second], Source.LEFTOVERS)
    with _queue_dialog(window, qapp, root, source) as dialog:
        def selected():
            if source == Source.MEDIA:
                return {entry.node for entry in dialog._selected_files()}
            return set(dialog.checked_nodes())

        summary = dialog.status.text()
        with monkeypatch.context() as blocked:
            blocked.setattr(window, "_closing", True)
            dialog.queue_button.click()
        assert selected() == set(root.children) and len(queue.queue) == 1
        assert dialog.queue_status.isVisible() and dialog.queue_status.text() == tr("queue_unavailable")
        snapshot = third.snapshot
        third.snapshot = None
        dialog.queue_button.click()
        qapp.processEvents()
        assert selected() == {third} and dialog.queue_button.isEnabled()
        assert dialog.queue_status.isVisible() and dialog.status.text() == summary
        assert dialog.queue_status.text() == tr("queue_result", added="1", existing="1", rejected="1")
        assert queue.queue.plan().sources == {first: {source}, second: {source, Source.LEFTOVERS}}
        if source == Source.MEDIA:
            assert dialog.inspect_file.isEnabled() and dialog.reveal.isEnabled()
            assert dialog.path.full_text() == third.path and not dialog.requested_trash
        dialog.queue_button.click()
        assert selected() == {third}
        assert dialog.queue_status.text() == tr("queue_result", added="0", existing="0", rejected="1")
        third.snapshot = snapshot
        dialog.queue_button.click()
        qapp.processEvents()
        assert not selected() and not dialog.queue_button.isEnabled()
        assert dialog.queue_status.isVisible() and dialog.status.text() == summary
        assert dialog.queue_status.text() == tr("queue_added", count="1")
        assert len(queue.queue) == 3
        if source == Source.MEDIA:
            dialog.filter.setText("memory")
        else:
            _check(dialog, first, qapp)
        assert dialog.queue_status.isHidden()


def test_media_queue_keeps_contiguous_refusals_in_one_selection_range(window, qapp, tmp_path):
    root = _scanned_plan(window, qapp, _plan_tree(tmp_path))
    with _queue_dialog(window, qapp, root, Source.MEDIA) as dialog:
        dialog.file_table.sortByColumn(0, Qt.AscendingOrder)
        selection = dialog.file_table.selectionModel()
        selection.clearSelection()
        for row in (1, 2, 0):
            selection.select(dialog.files.index(row, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        first, second, last = (entry.node for entry in dialog.files.rows())
        first.snapshot = second.snapshot = None
        dialog.queue_button.click()
        assert {entry.node for entry in dialog._selected_files()} == {first, second}
        assert list(window.review_queue.queue.plan().sources) == [last]
        assert len(selection.selection()) == 1
        dialog.back.click()
        assert dialog.queue_status.isHidden()


def test_combined_queue_uses_checked_entries_only_and_retains_on_cancel(window, qapp, tmp_path, monkeypatch):
    root = _scanned_plan(window, qapp, _plan_tree(tmp_path))
    nodes = {n.name: n for n in root.children}
    cleanup, queue = window.results.cleanup, window.review_queue
    assert not queue.open.isVisible()
    cleanup.tools.check_all()
    next(action for action in cleanup.tools.menu.actions() if action.text() == tr("queue_add")).trigger()
    assert list(queue.queue.plan().sources) == [nodes["memory.dmp"]]

    def stage(dialog):
        for name in ("video.bin", "memory.dmp"):
            _check(dialog, nodes[name], qapp)
        dialog.queue_button.click()
        return dialog.result()

    monkeypatch.setattr(ReclaimDialog, "exec", stage)
    window.show_reclaim()
    assert queue.open.isVisible() and len(queue.queue) == 2
    assert queue.queue.plan().sources[nodes["memory.dmp"]] == {Source.CLEANUP, Source.RECLAIM}
    seen = []

    def inspect(dialog):
        # Queued on purpose: they open checked, except the dump its manual-review rule leaves to the user.
        assert dialog.selected_nodes() == [nodes["video.bin"]]
        assert tr("smart_cleanup") in dialog.details.toPlainText()
        assert tr("reclaim_action").rstrip(".…") in dialog.details.toPlainText()
        _wait(qapp, lambda: dialog.estimate is not None)
        assert dialog.estimate.logical == nodes["video.bin"].size
        return QDialog.Accepted

    monkeypatch.setattr(CleanupReview, "exec", inspect)
    monkeypatch.setattr(window, "_start_trash", lambda _root, chosen, *_: seen.append(chosen))
    monkeypatch.setattr(main_window, "confirm_entry_move", lambda *_: QMessageBox.No)
    queue.open.trigger()
    assert not seen and len(queue.queue) == 2
    monkeypatch.setattr(main_window, "confirm_entry_move", lambda *_: QMessageBox.Yes)
    queue.open.trigger()
    assert seen == [[nodes["video.bin"]]]
    queue.clear.trigger()
    assert not queue.open.isVisible()


@pytest.mark.parametrize("action", ["discard", "replace", "rescan"])
def test_discard_replace_and_rescan_never_dispatch(window, qapp, tmp_path, monkeypatch, action):
    path = _plan_tree(tmp_path)
    root = _scanned_plan(window, qapp, path)
    queue = window.review_queue
    queue.add(root.children[:1], Source.MEDIA)
    assert queue.open.isVisible()
    skipped, moves = [], []
    monkeypatch.setattr(window, "_show_skipped", skipped.extend)
    monkeypatch.setattr(window, "_start_trash", lambda *_: moves.append(True))

    def inspect(dialog):
        assert dialog.selected_nodes() == root.children[:1]  # already checked: no Select all needed
        assert tr("action_media_distribution").rstrip(".…") in dialog.details.toPlainText()
        _wait(qapp, lambda: dialog.estimate is not None)
        if action == "discard":
            button = dialog._remove_rows
            dialog.view.clearSelection()
            assert not button.isEnabled(), "removing from the list follows the highlighted rows, not checks"
            dialog.view.selectRow(0)
            assert button.isEnabled()
            button.click()
            return dialog.result()
        return QDialog.Accepted

    def confirm(*_):
        root.children[0].snapshot = b"replaced"
        return QMessageBox.Yes

    monkeypatch.setattr(main_window, "confirm_entry_move", confirm)
    monkeypatch.setattr(CleanupReview, "exec", inspect)
    if action == "rescan":
        window.start_scan(str(path))
        _wait(qapp, lambda: window._worker is None)
    else:
        queue.review()
    assert not moves
    if action == "replace":
        assert skipped == [(root.children[0], "queue_stale")]
    else:
        assert not queue.open.isVisible()


def test_duplicate_menu_stages_extra_and_invalidates_changed_keeper(window, qapp, tmp_path, monkeypatch):
    root = _scanned_plan(window, qapp, _plan_tree(tmp_path))
    kept, other = root.children[:2]
    groups = [DuplicateGroup(kept.size, [kept, other], kept)]
    panel = window.results.duplicates
    monkeypatch.setattr(type(panel), "verified_groups", property(lambda _: groups))
    window.results.menu_source = panel.view
    menu = QMenu(window)
    window._add_queue_entry(menu, [kept, other])
    menu.actions()[0].trigger()
    assert list(window.review_queue.queue.plan(groups).sources) == [other]
    groups.clear()
    skipped = []
    monkeypatch.setattr(window, "_show_skipped", skipped.extend)
    window.review_queue.review()
    assert skipped == [(other, "queue_stale")]


def test_deferred_suggestion_cannot_be_sent_from_an_old_queue(window, qapp, tmp_path, monkeypatch):
    _scanned_plan(window, qapp, _plan_tree(tmp_path))
    panel = window.results.cleanup
    panel.tools.check_all()
    selected = panel._selected()
    panel.queue_selection()
    panel.defer_selection()
    skipped, moves = [], []
    monkeypatch.setattr(window, "_show_skipped", skipped.extend)
    monkeypatch.setattr(window, "move_to_trash", lambda *args, **kwargs: moves.append(args))
    window.review_queue.review()
    assert not moves and skipped == [(selected[0], "queue_stale")]
    assert not window.review_queue.open.isVisible()


def test_context_menu_uses_clicked_scope_instead_of_other_checked_rows(window, qapp, tmp_path):
    path = _plan_tree(tmp_path)
    (path / "other.dmp").write_bytes(b"123")
    age_tree(path)
    _scanned_plan(window, qapp, path)
    cleanup = window.results.cleanup
    cleanup.tools.check_all()
    first, second = cleanup._selected()
    window.results.menu_source = cleanup.view
    menu = QMenu(window)
    window._add_queue_entry(menu, [second])
    menu.actions()[0].trigger()
    assert list(window.review_queue.queue.plan().sources) == [second]
    assert first not in window.review_queue.queue.plan().sources


@pytest.mark.parametrize("refresh", ["replace", "refill"])
def test_nested_arrival_invalidates_only_its_queued_ancestor(window, qapp, tmp_path, refresh):
    path = _plan_tree(tmp_path)
    nested = path / "parent" / "nested"
    nested.mkdir(parents=True)
    root = _scanned_plan(window, qapp, path)
    parent = next(node for node in root.children if node.name == "parent")
    other = next(node for node in root.children if node.name == "video.bin")
    window.review_queue.add([parent, other], Source.RECLAIM)
    (nested / "arrival").write_bytes(b"new")
    fresh = scan(nested)
    model = window.results.tree_model
    if refresh == "replace":
        model.replace(parent.children[0], fresh.root)
    else:
        assert model.refill([(parent.children[0], fresh)])
    plan = window.review_queue.queue.plan()
    assert plan.rejected == [parent]
    assert list(plan.sources) == [other]


def _owned_bin(tmp_path, monkeypatch):
    moved = []
    bin_dir = tmp_path / "$Recycle.Bin" / "S-1-fixture"
    bin_dir.mkdir(parents=True)

    def move(name):
        moved.append(name)
        source = Path(name)
        payload = source.rename(bin_dir / ("$R" + source.name))
        (bin_dir / ("$I" + source.name)).write_bytes(b"test receipt")
        return MoveReceipt(True, str(payload))

    @contextmanager
    def selected(origin, *, actual, cancel):
        def undelete(**_kwargs):
            assert not Path(origin.path).exists()
            Path(actual).rename(origin.path)
            (bin_dir / ("$I" + Path(origin.path).name)).unlink()

        yield SimpleNamespace(trashed=actual, undelete=undelete)

    monkeypatch.setattr(file_actions, "trash_receipt", move)
    monkeypatch.setattr(windows_restore, "recycle_item", selected)
    monkeypatch.setattr(trash_worker, "prepare_undo", lambda origin, actual, cancel:
                        windows_restore.prepare_windows_restore(origin, actual=actual, cancel=cancel))
    messages = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: messages.append(box.text()) or QMessageBox.StandardButton.Ok)
    return bin_dir, moved, messages


def _assert_batch_space(window, records, video, dump):
    observed, = [row.observation for row in records if row.observation is not None]
    assert observed.delta == -110
    assert observed.estimate == video.allocated + dump.allocated
    report = window.results.completion.report_text()
    assert "920 B" in report and "810 B" in report and "−110 B" in report


def test_queue_dispatches_each_confirmed_item_once_through_worker(window, qapp, tmp_path, monkeypatch):
    path = _plan_tree(tmp_path)
    root = _scanned_plan(window, qapp, path)
    video = next(node for node in root.children if node.name == "video.bin")
    dump = next(node for node in root.children if node.name == "memory.dmp")
    controller = window.review_queue
    window._journal = OperationJournal(tmp_path / "journal")
    controller.add([video], Source.MEDIA)
    controller.add([video, dump], Source.RECLAIM)
    controller.add([dump], Source.CLEANUP)
    bin_dir, moved, messages = _owned_bin(tmp_path, monkeypatch)
    free = iter((920, 810))
    monkeypatch.setattr(trash_worker, "_free", lambda _root: next(free))

    def review(dialog):
        assert dialog.selected_nodes() == [video]  # the crash dump's manual-review rule leaves it unchecked
        dialog.select_all.click()
        _wait(qapp, lambda: dialog.estimate is not None)
        return QDialog.Accepted

    monkeypatch.setattr(CleanupReview, "exec", review)
    monkeypatch.setattr(main_window, "confirm_entry_move", lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    controller.review()
    _wait(qapp, lambda: window._trash_worker is None)
    assert sorted(moved) == [str(path / "memory.dmp"), str(path / "video.bin")]
    assert not controller.queue and not controller.open.isVisible()
    assert [node.name for node in root.children] == ["notes.txt"]

    records = OperationJournal(tmp_path / "journal").recent().records
    assert len(records) == 2
    _assert_batch_space(window, records, video, dump)
    by_path = {record.source: record for record in records}
    movie = by_path[str(path / "video.bin")]
    assert set(movie.origins) == {Source.MEDIA, Source.RECLAIM}
    assert set(by_path[str(path / "memory.dmp")].origins) == {Source.CLEANUP, Source.RECLAIM}
    assert all(record.outcome.status == "moved" for record in records)
    assert all(tr(source.value).rstrip(".…") in _cells(movie)[3] for source in movie.origins)

    assert window._undo.available and len(window._undo.entries) == 2
    (path / "video.bin").write_bytes(b"new arrival")
    window._undo.undo()
    _wait(qapp, lambda: window._undo.worker is None)
    assert (path / "video.bin").read_bytes() == b"new arrival"
    assert (bin_dir / "$Rvideo.bin").read_bytes() == b"v" * 300_000
    assert (path / "memory.dmp").read_bytes() == b"d" * 200_000
    assert not (bin_dir / "$Rmemory.dmp").exists()
    assert any(str(path / "video.bin") in text and "occupied" in text for text in messages)
    history = OperationJournal(tmp_path / "journal").recent().records
    assert len(history) == 4
    inverse = {row.source: row for row in history if row.reason == "undo"}
    assert inverse[movie.source].outcome.status == "failed"
    assert inverse[str(path / "memory.dmp")].outcome.status == "restored"
    assert all(row.origins == by_path[name].origins for name, row in inverse.items())
