"""Full-period cleanup reports, explicit fresh review and expiring native restoration plans."""

import csv
from dataclasses import replace
import json
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog
import pytest

from test_gui import _wait, window as window  # noqa: PLC0414
from test_trash_undo_gui import _fixture
from je_file_tree.core import operation_journal as journal_io
from je_file_tree.core.cleanup_history import export_history, summarise_history
from je_file_tree.core.operation_journal import (
    BatchObservation, JournalApproval, OperationJournal, OperationOutcome, OperationRecord,
)
from je_file_tree.core.operations import MoveReceipt
from je_file_tree.core.review_queue import Source
from je_file_tree.core.savings import Savings
from je_file_tree.core.scanner import scan
from je_file_tree.gui import file_actions, trash_worker
from je_file_tree.gui import i18n
from je_file_tree.gui.kept_undo import KEPT, MAX_RECORDED, KeptUndo
from je_file_tree.gui.recent_actions import RecentActions, dispatch_request, retry_node
from je_file_tree.gui.undo_worker import UndoEntry
from je_file_tree.gui.scan_worker import analyse, wait_for


def _event(status="moved", *, date="2026-11-30", size=12, batch="example"):
    return OperationRecord("entry", batch, date + "T23:59:59+00:00", "private-name", (1, 2),
                           "manual", OperationOutcome(status), size)


def test_versions_and_invalid_observations():
    value = json.loads(journal_io._encode(_event()))
    assert value["version"] == 2
    for key in ("logical", "retryable", "observation"):
        del value[key]
    value["version"] = 1
    record = journal_io._decode(json.dumps(value))
    assert record.logical is None and not record.retryable and record.observation is None
    value.update(version=2, logical=12, retryable=True, observation={"before": -1, "after": 2, "estimate": 3})
    with pytest.raises(ValueError):
        journal_io._decode(json.dumps(value))
    value["observation"]["before"] = False
    with pytest.raises(ValueError):
        journal_io._decode(json.dumps(value))


def test_summary_counts_beyond_display_limit_without_double_counting_storage(tmp_path):
    records = [replace(_event(date="2026-12-01"), id=str(i)) for i in range(501)]
    records.extend([_event(size=None), _event("restored"), _event("approved"), _event("partial"),
                    _event("linked"), _event("compacted"), _event("deleted"), _event("skipped"), _event("failed")])
    records[0] = replace(records[0], observation=BatchObservation(430, 100, 90))
    history = summarise_history(records)
    assert history.total.moved == 502 and history.total.logical_moved == 501 * 12
    assert history.total.restored == history.total.deleted == history.total.unknown == 1
    assert history.total.failed == 2 and history.total.skipped == 1
    assert history.months["2026-11"].missing_sizes == 1 and len(history.pages["2026-12"]) == 500
    target = tmp_path / "summary.csv"
    assert export_history(history, target) == 4
    with target.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert "private-name" not in target.read_text(encoding="utf-8-sig")
    assert [row["linked"] for row in rows] == ["1", "0", "1", "1"]
    assert [row["compacted"] for row in rows] == ["1", "0", "1", "1"]
    assert rows[0]["observed_delta_including_other_activity_bytes"] == ""
    assert rows[-1]["observed_delta_including_other_activity_bytes"] == "-10"
    assert rows[-1]["reviewed_upper_bytes"] == "430"


def test_trash_worker_persists_one_observation_and_partial_sizes(qapp, tmp_path, monkeypatch):
    source = tmp_path / "scope"
    source.mkdir()
    (source / "moved").write_bytes(b"one")
    (source / "failed").write_bytes(b"second")
    root = scan(source).root
    journal = OperationJournal(tmp_path / "journal")
    worker = trash_worker.TrashWorker(root, list(root.children), [], {}, audit=JournalApproval(journal, {}))
    worker.reviewed_estimate = Savings(9, 100, 0, 100, 9000, False)
    measurements = iter((9000, 8900))
    monkeypatch.setattr(trash_worker, "_free", lambda _root: next(measurements))
    monkeypatch.setattr(file_actions, "trash_receipt", lambda p: MoveReceipt(p.endswith("moved")))
    worker.start()
    wait_for(worker)
    records = journal.recent().records
    assert len(records) == 2
    assert [r.observation for r in records if r.observation] == [BatchObservation(100, 9000, 8900)]
    assert summarise_history(records).total.logical_moved == 3
    assert all(r.retryable for r in records)
    assert all(file.is_file() for file in source.iterdir())


def test_period_selection_and_csv(qapp, tmp_path, monkeypatch):
    journal = OperationJournal(tmp_path / "journal")
    journal.append([_event(), replace(_event("failed", date="2026-12-01", batch="b2"), id="two",
                                      observation=BatchObservation(100, 9000, 8900))])
    dialog = RecentActions(journal)
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.resize(640, 480)
        dialog.show()
        _wait(qapp, lambda: dialog.model.rowCount() == 2)
        assert "100 B" in dialog.batch.text() and "12 B" in dialog.totals.text()
        dialog.period.setCurrentIndex(dialog.period.findData("2026-11"))
        assert dialog.model.rowCount() == 1 and "12 B" in dialog.totals.text()
        assert not dialog.batch.text() and not dialog.retry.isEnabled()
        target = tmp_path / "all.csv"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
        dialog.report.click()
        _wait(qapp, lambda: target.exists() and not dialog._exports)
        assert "2026-12" in target.read_text(encoding="utf-8-sig")
    finally:
        dialog.shutdown()
        dialog.close()
        dialog.deleteLater()


def test_retry_only_matching_current_items_through_normal_review(window, qapp, tmp_path, monkeypatch):
    source = tmp_path / "scope"
    source.mkdir()
    (source / "retry").write_bytes(b"owned")
    root = scan(source).root
    window.results.show_outcome(analyse(scan(source)))
    _wait(qapp, lambda: not window.results.cleanup.busy)
    journal = OperationJournal(tmp_path / "journal")
    original = OperationRecord.approved("batch", root.children[0], "manual")
    event = replace(original.finished(OperationOutcome("failed")), retryable=True)
    for invalid in (replace(event, identity=(1, 2)), replace(event, reason="permanent_delete"),
                    replace(event, reason="cleanup:temp"), replace(event, outcome=OperationOutcome("moved")),
                    replace(event, retryable=False), replace(event, source=str(source / "elsewhere"))):
        assert retry_node(window, invalid) is None
    journal.append([event])
    asked = []
    monkeypatch.setattr(window, "move_to_trash", asked.append)
    dialog = RecentActions(journal, window)
    dialog.enable_requests(window)
    try:
        _wait(qapp, dialog.retry.isEnabled)
        dialog.retry.click()
        assert not asked
        dispatch_request(window, dialog)
        assert asked == [[window.results.tree_model.root.children[0]]]
        assert (source / "retry").read_bytes() == b"owned"
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def _recent(window, qapp) -> RecentActions:
    dialog = RecentActions(window._journal, window)
    dialog.enable_requests(window)
    _wait(qapp, lambda: dialog.model.rowCount() > 0)
    return dialog


@pytest.mark.parametrize("later", ["at once", "expired", "another scan", "no scan"])
def test_a_moved_item_can_be_put_back_while_the_program_is_open(window, qapp, tmp_path, monkeypatch, later):
    source, payload, _, _, calls, _ = _fixture(window, qapp, tmp_path, monkeypatch)
    if later != "at once":
        window._undo.expire()  # what the timer does after the 30 seconds
    if later == "another scan":
        other = tmp_path / "other"
        other.mkdir()
        window.results.show_outcome(analyse(scan(other)))
    elif later == "no scan":
        window.results.begin_scan()
        window.results.end_scan()
    dialog = _recent(window, qapp)
    try:
        assert not dialog.restore.isHidden() and dialog.restore_batch.isHidden(), "one item needs one button"
        assert dialog.undo_state.text() == i18n.tr("audit_history_restorable")
        dispatch_request(window, SimpleNamespace(undo_request=("unknown",), retry_request=None))
        assert calls == ["trash"], "only a kept record grants anything"
        dialog.restore.click()
        dialog.shutdown()
        dispatch_request(window, dialog)
        _wait(qapp, lambda: window._undo.worker is None)
        assert calls == ["trash", "restore"] and (source / "file").is_file() and not payload.exists()
        dispatch_request(window, dialog)
        assert calls == ["trash", "restore"], "a restored item is not offered again"
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_an_occupied_place_is_never_overwritten_and_can_be_tried_again(window, qapp, tmp_path, monkeypatch):
    source, payload, _, _, calls, questions = _fixture(window, qapp, tmp_path, monkeypatch)
    window._undo.expire()
    source.write_bytes(b"arrived later")
    record = window._journal.recent().records[0].id
    assert window._undo.restore([record])
    _wait(qapp, lambda: window._undo.worker is None)
    assert source.read_bytes() == b"arrived later" and payload.exists() and calls == ["trash"]
    assert "occupied" in questions[-1][1]
    source.rename(tmp_path / "elsewhere")
    assert window._undo.restore([record])
    _wait(qapp, lambda: window._undo.worker is None)
    assert (source / "file").read_bytes() == b"owned original payload" and calls == ["trash", "restore"]


def test_an_item_that_left_the_bin_is_not_offered(window, qapp, tmp_path, monkeypatch):
    _, payload, _, _, calls, _ = _fixture(window, qapp, tmp_path, monkeypatch)
    payload.rename(tmp_path / "gone")
    dialog = _recent(window, qapp)
    try:
        assert dialog.restore.isHidden() and dialog.restore_batch.isHidden()
        assert dialog.undo_state.text() == i18n.tr("audit_history_gone")
        assert calls == ["trash"]
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def _kept(key: str, batch: str, entries: int = 1, trashed: str = "gone") -> UndoEntry:
    plan = SimpleNamespace(entries=("x",) * entries, trashed=trashed, origin=SimpleNamespace(path=key))
    return UndoEntry(plan, replace(_event(), id=key, batch=batch), parent=object())


def test_kept_plans_are_bounded_and_hold_no_scan(tmp_path):
    kept = KeptUndo()
    kept.add([_kept("old", "1", MAX_RECORDED // 2), _kept("older sibling", "1", 10)])
    kept.add([_kept("a", "2", 5, str(tmp_path)), _kept("b", "2", 5)])
    assert kept.of_batch("1") == ("old", "older sibling") and kept.of_batch("2") == ("a", "b")
    assert all(entry.parent is None for entry in kept.get(["old", "a", "b"]))
    assert kept.present() == {"a"}
    kept.add([_kept("new", "3", MAX_RECORDED)])
    assert not kept.of_batch("1") and not kept.of_batch("2") and kept.of_batch("3") == ("new",)
    kept.add([_kept("newest", "4", MAX_RECORDED + 1)])
    assert kept.of_batch("4") == ("newest",), "the newest move always stays"
    kept.forget(["newest", "unknown"])
    assert not kept.get(["newest"])


def test_one_item_or_the_whole_move_can_be_chosen(window, qapp, tmp_path):
    batch = [replace(_event(), id=key, batch="move", outcome=OperationOutcome("moved")) for key in ("a", "b", "c")]
    alone = replace(_event(), id="old", batch="earlier", outcome=OperationOutcome("moved"))
    window._journal = OperationJournal(tmp_path / "journal")
    window._journal.append([alone, *batch])
    KEPT.add([replace(_kept(record.id, "move", 1, str(tmp_path)), record=record) for record in batch])
    dialog = _recent(window, qapp)
    try:
        for row, record in enumerate(dialog._records):
            dialog.view.setCurrentIndex(dialog.model.index(row, 0))
            assert dialog.restore.isHidden() == dialog.restore_batch.isHidden() == (record.id == "old")
        row = next(i for i, record in enumerate(dialog._records) if record.id == "b")
        dialog.view.setCurrentIndex(dialog.model.index(row, 0))
        dialog.restore.click()
        assert dialog.undo_request == ("b",)
        dialog.restore_batch.click()
        assert dialog.undo_request == ("a", "b", "c") and "3" in dialog.restore_batch.text()
    finally:
        dialog.shutdown()
        dialog.deleteLater()


def test_free_measurement_requires_same_physical_root(tmp_path, monkeypatch):
    root = scan(tmp_path).root
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(trash_worker.shutil, "disk_usage", lambda _path: SimpleNamespace(free=1234))
    assert trash_worker._free(root) == 1234
    root.snapshot = scan(other).root.snapshot
    assert trash_worker._free(root) is None


def test_failure_detail_and_csv_keep_only_safe_metadata(qapp, tmp_path, monkeypatch):
    source = tmp_path / "scope"
    source.mkdir()
    (source / "failed").write_bytes(b"owned")
    root = scan(source).root
    journal = OperationJournal(tmp_path / "journal")
    worker = trash_worker.TrashWorker(root, list(root.children), [], {}, audit=JournalApproval(journal, {}))

    def denied(_path):
        raise PermissionError(13, "sensitive operating system text")

    monkeypatch.setattr(file_actions, "trash_receipt", denied)
    worker.start()
    wait_for(worker)
    event = journal.recent().records[0]
    assert event.outcome.detail == "PermissionError (13)"
    target = tmp_path / "report.csv"
    journal_io.export_journal([replace(event, reason="=bad")], target, home=str(source))
    text = target.read_text(encoding="utf-8-sig")
    assert "'=bad" in text and str(source) not in text and "sensitive" not in text
    with target.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["logical_bytes"] == "5" and row["batch"] == event.batch


def test_retained_actions_wrap_at_double_text_in_each_language(window, qapp, tmp_path):
    journal = OperationJournal(tmp_path / "journal")
    journal.append([replace(_event(), observation=BatchObservation(10000, 9000, 8900))])
    menu = window.text_size_menu
    original = menu.controller.choice
    language = i18n.current_language()
    menu.choose(200)
    try:
        for code in i18n.LANGUAGES:
            i18n.set_language(code)
            dialog = RecentActions(journal, window)
            dialog.setAttribute(Qt.WA_DontShowOnScreen)
            try:
                dialog.resize(640, 480)
                dialog.show()
                _wait(qapp, lambda dialog=dialog: dialog.model.rowCount() == 1)
                qapp.processEvents()
                assert dialog.width() == 640 and not dialog.grab().isNull()
                for button in (dialog.export_button, dialog.report, dialog.retry):
                    assert button.width() >= button.minimumSizeHint().width()
            finally:
                dialog.shutdown()
                dialog.close()
                dialog.deleteLater()
    finally:
        menu.choose(original)
        i18n.set_language(language)


def test_mixed_origins_are_strict_and_exported_without_changing_retry_reason(tmp_path):
    event = replace(_event(), origins=(Source.MEDIA, Source.RECLAIM))
    encoded = journal_io._encode(event)
    restored = journal_io._decode(encoded.decode())
    assert restored.origins == event.origins and restored.reason == "manual"
    value = json.loads(encoded)
    assert value["version"] == 3
    for invalid in (["media", "media"], ["unknown"], "reclaim", [None], [], {}):
        with pytest.raises(ValueError):
            journal_io._decode(json.dumps(dict(value, origins=invalid)))
    target = tmp_path / "mixed.csv"
    journal_io.export_journal([restored, _event()], target, home=str(tmp_path))
    with target.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["review_sources"] for row in rows] == ["media|reclaim", ""]
