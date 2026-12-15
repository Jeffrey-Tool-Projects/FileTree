"""Follow-changes publication keeps cleanup rows visible but never actionable while stale."""

import os

from PySide6.QtCore import QEvent

from test_cleanup import OLD, age_tree
from test_gui import _wait, window as window  # noqa: PLC0414 - shared fixture
from je_file_tree.core.refresh import kept_subfolders
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.gui.scan_worker import CleanupWorker, analyse
from je_file_tree.gui.tree_model import NODE_ROLE


def _source(window, qapp, path):
    (path / "one.dmp").write_bytes(b"old")
    (path / "two.dmp").write_bytes(b"second")
    (path / "empty").mkdir()
    age_tree(path)
    window.results.show_outcome(analyse(scan(path)))
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    return panel


def _row(panel, name):
    for i, group in enumerate(panel.groups):
        for j, node in enumerate(group.nodes):
            if node.name == name:
                return panel.model.index(j, 0, panel.model.index(i, 0))
    raise AssertionError(name)


def _refill(window, path):
    root = window.results.tree_model.root
    listing = scan(path, options=ScanOptions(keep=kept_subfolders(root)))
    window.results.refill_folders([(root, listing)])


def test_follow_keeps_rows_and_restores_only_unchanged_selection(window, qapp, tmp_path):
    panel = _source(window, qapp, tmp_path)
    panel.view.setCurrentIndex(_row(panel, "one.dmp"))
    panel.view.set_cards(True)
    panel.view.show()
    badge = panel.model.entry_badge(_row(panel, "one.dmp"))
    summary = panel.status.text()
    highlight = window.results.highlights.cleanup.text()
    before = panel.model.rowCount()
    counts = []
    panel.model.modelReset.connect(lambda: counts.append(panel.model.rowCount()))
    (tmp_path / "new.dmp").write_bytes(b"new file")
    os.utime(tmp_path / "new.dmp", (OLD, OLD))
    _refill(window, tmp_path)
    assert panel.busy and panel.model.rowCount() == before and not counts
    assert panel.status.text() == summary
    assert window.results.highlights.cleanup.text() == highlight
    assert panel.model.entry_badge(panel.view.currentIndex()) == badge
    assert not panel.view.grab().isNull()
    assert not panel.select_all.isEnabled() and not panel.review.isEnabled()
    assert not panel._selected() and panel.proposal_summary is None
    _wait(qapp, lambda: not panel.busy)
    assert counts == [before]
    assert panel._selected() == [_row(panel, "one.dmp").data(NODE_ROLE)]
    assert _row(panel, "new.dmp").isValid()
    (tmp_path / "one.dmp").write_bytes(b"replacement")
    age_tree(tmp_path)
    _refill(window, tmp_path)
    _wait(qapp, lambda: not panel.busy)
    assert not panel._selected() and not panel.review.isEnabled()


def test_unrelated_refill_preserves_deferred_and_avoids_model_reset(window, qapp, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "a").touch()
    panel = _source(window, qapp, tmp_path)
    panel.view.setCurrentIndex(_row(panel, "two.dmp"))
    panel.defer_selection()
    panel.view.setCurrentIndex(_row(panel, "one.dmp"))
    changes = []
    panel.model.modelReset.connect(lambda: changes.append(True))
    branch = next(n for n in window.results.tree_model.root.children if n.name == "other")
    (other / "b").touch()
    window.results.refill_folders([(branch, scan(other))])
    _wait(qapp, lambda: not panel.busy)
    assert not changes and panel.restore.isEnabled()
    assert panel._selected() == [_row(panel, "one.dmp").data(NODE_ROLE)]
    panel.restore_deferred()
    assert _row(panel, "two.dmp").isValid()


def test_follow_full_refresh_cannot_leave_stale_rows_on_abort(window, qapp, tmp_path):
    panel = _source(window, qapp, tmp_path)
    panel.view.setCurrentIndex(_row(panel, "one.dmp"))
    window.results.begin_scan(keep_cleanup=True)
    assert panel.model.rowCount() and panel.busy and not panel._selected()
    window.results.show_outcome(analyse(scan(tmp_path)))
    assert panel.model.rowCount() and panel.busy
    _wait(qapp, lambda: not panel.busy)
    assert panel._selected() == [_row(panel, "one.dmp").data(NODE_ROLE)]
    window.results.begin_scan(keep_cleanup=True)
    window.results.end_scan()
    assert not panel.busy and panel.model.rowCount() == 0


def test_follow_keeps_completed_empty_summary_until_new_results(window, qapp, tmp_path):
    window.results.show_outcome(analyse(scan(tmp_path)))
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    previous = panel.status.text()
    (tmp_path / "new.dmp").write_bytes(b"file")
    age_tree(tmp_path)
    _refill(window, tmp_path)
    assert panel.busy and panel.status.text() == previous
    _wait(qapp, lambda: not panel.busy)
    assert panel.status.text() != previous and panel.select_all.isEnabled()


def test_follow_releases_replaced_and_completed_workers(window, qapp, tmp_path):
    panel = _source(window, qapp, tmp_path)
    panel.tools.check_all()
    selected = panel._selected()
    assert selected
    for _ in range(10):
        assert panel.hold_results()
        panel.refresh(changed=())
        panel.refresh(changed=())
        _wait(qapp, lambda: not panel.busy and not panel._running)
        qapp.sendPostedEvents(None, QEvent.DeferredDelete)
        assert not panel.findChildren(CleanupWorker)
        assert panel._selected() == selected
