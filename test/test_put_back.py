"""Putting bin items back that FileTree did not move there: only freshly made fixtures, never a real bin."""

import os
import struct
import sys
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QMessageBox

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from test_trash_restore import owned_bin as owned_bin  # noqa: PLC0414 - shared pytest fixture
from test_volumes import _sources
from je_file_tree.core import bin_restore, recycle_shell, trash_items, windows_restore
from je_file_tree.core.bin_restore import PutBackCheck, PutBackRefusedError, check_items, prepare_put_back
from je_file_tree.core.operation_journal import OperationJournal
from je_file_tree.core.protected import SYSTEM, Protection
from je_file_tree.core.snapshot import stat_snapshot
from je_file_tree.core.trash_items import TrashItem, TrashListing
from je_file_tree.core.trash_restore import RestoreResult, TrashOrigin, restore
from je_file_tree.core.windows_restore import WindowsRestorePlan, restore_windows
from je_file_tree.gui import bin_dialog, put_back, trash_view, undo_worker, window_dialogs
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.kept_undo import KEPT
from je_file_tree.gui.put_back import PutBackHost
from je_file_tree.gui.undo_worker import UndoEntry

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows bin receipts and file identities")
_FILETIME = 116_444_736_000_000_000 + 1_780_000_000 * 10_000_000
_YES, _NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def _receipt(path, size: int, when: int = _FILETIME) -> bytes:
    text = (str(path) + "\0").encode("utf-16-le")
    return struct.pack("<qqqI", 2, size, when, len(text) // 2) + text


@pytest.fixture
def windows_bin(tmp_path, monkeypatch):
    """A made-up bin in the test's folder; its undelete moves the payload back as the Shell does."""
    root = tmp_path.resolve()
    folder = root / "$Recycle.Bin" / "S-1-owned-fixture"
    folder.mkdir(parents=True)
    home = root / "home"
    home.mkdir()
    monkeypatch.setattr(trash_items, "_current_sid", lambda: "S-1-owned-fixture")

    def add(name: str, tag: str, original=None):
        (folder / f"$R{tag}").write_bytes(name.encode() * 3)
        (folder / f"$I{tag}").write_bytes(_receipt(original or home / name, len(name) * 3))

    @contextmanager
    def selected(origin, *, actual, cancel=None):
        def undelete(**_kwargs):
            os.rename(actual, origin.path)
        yield SimpleNamespace(trashed=actual, undelete=undelete)

    monkeypatch.setattr(windows_restore, "recycle_item", selected)
    monkeypatch.setattr(windows_restore, "_RECEIPT_GRACE_SECONDS", 0)
    return SimpleNamespace(root=root, folder=folder, home=home, add=add,
                           items=lambda: sorted(trash_items._windows(str(root), None, 100).items,
                                                key=lambda item: item.payload))


@windows_only
def test_an_item_nobody_captured_before_goes_back_to_the_path_in_its_receipt(windows_bin):
    windows_bin.add("letter.txt", "A.txt")
    (windows_bin.folder / "$RB").mkdir()
    (windows_bin.folder / "$RB" / "inside.txt").write_bytes(b"kept inside")
    (windows_bin.folder / "$IB").write_bytes(_receipt(windows_bin.home / "folder", 11))
    check = check_items(windows_bin.items())
    assert not check.refused and [item.name for item, _plan in check.ready] == ["letter.txt", "folder"]
    assert not list(windows_bin.home.iterdir()), "checking changes nothing"
    assert all(restore_windows(plan).restored for _item, plan in check.ready)
    assert (windows_bin.home / "letter.txt").read_bytes() == b"letter.txt" * 3
    assert (windows_bin.home / "folder" / "inside.txt").read_bytes() == b"kept inside"


@windows_only
@pytest.mark.parametrize("reason", ["occupied", "parent_gone", "parent_file", "no_record", "other_drive", "relative",
                                    "stream", "in_bin", "dots", "receipt_changed", "payload_gone"])
def test_what_cannot_go_back_is_refused_with_its_reason_and_left_alone(windows_bin, reason):
    originals = {"parent_gone": windows_bin.home / "gone" / "a.txt",
                 "parent_file": windows_bin.home / "file" / "a.txt",
                 "other_drive": "B:\\a.txt", "relative": "a.txt", "stream": f"{windows_bin.home}\\a:b",
                 "in_bin": windows_bin.folder / "a.txt", "dots": f"{windows_bin.home}\\x\\..\\a.txt"}
    expected = {"parent_file": "parent_gone", "other_drive": "unusable", "relative": "unusable", "stream": "unusable",
                "in_bin": "unusable", "dots": "unusable", "receipt_changed": "changed", "payload_gone": "changed"}
    windows_bin.add("a.txt", "A", originals.get(reason))
    (windows_bin.home / "file").write_bytes(b"a file, no folder")
    item = windows_bin.items()[0]
    payload, receipt = windows_bin.folder / "$RA", windows_bin.folder / "$IA"
    if reason == "occupied":
        (windows_bin.home / "a.txt").write_bytes(b"the newer one")
    elif reason == "no_record":
        item = TrashItem(item.name, item.original, item.size, item.deleted)
    elif reason == "receipt_changed":
        receipt.write_bytes(_receipt(windows_bin.home / "a.txt", 15, _FILETIME + 10_000_000))
    elif reason == "payload_gone":
        payload.rename(windows_bin.root / "elsewhere")
    with pytest.raises(PutBackRefusedError) as refused:
        prepare_put_back(item)
    assert refused.value.reason == expected.get(reason, reason)
    assert reason == "payload_gone" or payload.read_bytes() == b"a.txt" * 3
    if reason == "occupied":
        assert (windows_bin.home / "a.txt").read_bytes() == b"the newer one"
    assert not (windows_bin.home / "gone").exists(), "no folder is made for an item"


@windows_only
def test_two_items_of_one_place_and_a_stopped_check(windows_bin):
    windows_bin.add("a.txt", "A")
    windows_bin.add("a.txt", "B")
    check = check_items(windows_bin.items())
    assert len(check.ready) == 1 and [reason for _item, reason in check.refused] == ["twice"]
    stopped = threading.Event()
    stopped.set()
    assert check_items(windows_bin.items(), cancel=stopped) == PutBackCheck()


@windows_only
@pytest.mark.parametrize("change", ["payload", "receipt", "occupied"])
def test_a_change_after_the_question_keeps_the_item_in_the_bin(windows_bin, change):
    windows_bin.add("a.txt", "A")
    plan = prepare_put_back(windows_bin.items()[0])
    payload = windows_bin.folder / "$RA"
    if change == "payload":
        payload.write_bytes(b"something else now")
    elif change == "receipt":
        (windows_bin.folder / "$IA").write_bytes(_receipt(windows_bin.home / "other.txt", 1))
    else:
        (windows_bin.home / "a.txt").write_bytes(b"arrived")
    result = restore_windows(plan)
    assert not result.restored and result.error and payload.exists()
    assert not (windows_bin.home / "a.txt").exists() or (windows_bin.home / "a.txt").read_bytes() == b"arrived"


def test_a_freedesktop_item_goes_back_and_only_its_receipt_goes(owned_bin, monkeypatch):
    root, original, trashed, receipt, _origin = owned_bin
    monkeypatch.setattr(bin_restore, "mount_points", lambda: frozenset({"/", str(root)}))
    item = trash_items._freedesktop(trashed.parent.parent, None, 10).items[0]
    assert item.payload == str(trashed) and bin_restore.original_path(item) == str(original)
    original.mkdir()
    assert [reason for _item, reason in check_items([item]).refused] == ["occupied"]
    original.rmdir()  # only this test's own empty folder
    result = restore(check_items([item]).ready[0][1])
    assert result.restored and not result.error and (original / "file").read_bytes() == b"original bytes"
    assert not trashed.exists() and not receipt.exists() and receipt.parent.is_dir()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Shell")
def test_every_test_has_the_guard_against_a_real_bin():
    assert recycle_shell.RecycleItem.undelete.__name__ == "forbid_live_undelete"


class _Bin:
    """A listing and a restore for the windows, without any bin: plans of files in the test's folder."""

    def __init__(self, tmp_path, monkeypatch, names=("a.txt", "b.txt")) -> None:
        self.home = tmp_path.resolve() / "home"
        self.home.mkdir()
        self.items, self.restored, self.texts, self.answers, self.reasons = [], [], [], [], {}
        for name in names:
            payload = tmp_path / f"payload-{name}"
            payload.write_bytes(name.encode())
            self.items.append(TrashItem(name, str(self.home / name), 5, 1_780_000_000.0, str(payload)))
        self.fail = ""
        monkeypatch.setattr(trash_view, "available", lambda: True)
        monkeypatch.setattr(trash_view, "list_trash", lambda _root, **_kw: TrashListing(
            tuple(item for item in self.items if item.payload not in self.restored), True))
        monkeypatch.setattr(put_back, "check_items", self.check)
        monkeypatch.setattr(undo_worker, "restore_windows", self.restore)
        made_up = self

        def ask(box):  # a plain function, so the box it is looked up on becomes its argument
            return made_up.ask(box)

        monkeypatch.setattr(QMessageBox, "exec", ask)

    def plan(self, item):
        origin = TrashOrigin(item.original, stat_snapshot(item.payload), ())
        return WindowsRestorePlan(origin, item.payload, (), "", b"", ())

    def check(self, items, *, cancel):
        return PutBackCheck([(item, self.plan(item)) for item in items if item.name not in self.reasons],
                            [(item, self.reasons[item.name]) for item in items if item.name in self.reasons])

    def restore(self, plan, *, window, cancel):
        if self.fail:
            return RestoreResult(False, plan.origin.path, plan.trashed, self.fail)
        self.restored.append(plan.trashed)
        return RestoreResult(True, plan.origin.path, plan.trashed)

    def ask(self, box):
        self.texts.append(box.text())
        self.default = box.defaultButton().text() if box.defaultButton() else ""
        self.details = box.detailedText()
        return self.answers.pop(0) if self.answers else QMessageBox.StandardButton.Ok


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    return _Bin(tmp_path, monkeypatch)


def _open(qapp, tmp_path, places=()):
    dialog = trash_view.TrashContentsDialog(["D:\\"], "D:\\", "auto",
                                            host=PutBackHost(OperationJournal(tmp_path / "journal"), places))
    _wait(qapp, lambda: dialog._worker is None)
    return dialog


def _choose(dialog, *names) -> None:
    flags = QItemSelectionModel.SelectionFlag
    dialog.view.clearSelection()
    for row in range(dialog.proxy.rowCount()):
        if not names or dialog.proxy.index(row, 0).data() in names:
            dialog.view.selectionModel().select(dialog.proxy.index(row, 0), flags.Select | flags.Rows)


def _done(dialog) -> None:
    dialog.shutdown()
    dialog.deleteLater()


def test_only_the_selected_and_approved_items_go_back(qapp, tmp_path, made_up):
    dialog = _open(qapp, tmp_path)
    try:
        assert not dialog.put_back_button.isEnabled()
        _choose(dialog, "b.txt")
        assert dialog.put_back_button.isEnabled() and [item.name for item in dialog.selected()] == ["b.txt"]
        made_up.answers = [_YES]
        folders = []
        dialog.restored.connect(folders.append)
        dialog.put_back_button.click()
        assert dialog.put_back.busy and not dialog.put_back_button.isEnabled() and dialog.stop_button.isEnabled()
        _wait(qapp, lambda: not dialog.put_back.busy and dialog._worker is None)
        assert made_up.restored == [made_up.items[1].payload] and folders == [[str(made_up.home)]]
        assert str(made_up.home / "b.txt") in made_up.texts[0] and "a.txt" not in made_up.texts[0]
        assert [item.name for item in dialog.model.rows()] == ["a.txt"]
        assert tr("put_back_done", restored="1", failed="0") in dialog.status.text()
        record, = OperationJournal(tmp_path / "journal").recent().records
        assert (record.reason, record.outcome.status) == ("put_back", "restored")
        assert record.source == made_up.items[1].original
    finally:
        _done(dialog)


@pytest.mark.parametrize("answer", [_NO, QMessageBox.StandardButton.NoButton])
def test_a_declined_or_closed_question_puts_nothing_back(qapp, tmp_path, made_up, answer):
    dialog = _open(qapp, tmp_path)
    try:
        _choose(dialog)
        made_up.answers = [answer]
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy)
        assert len(made_up.texts) == 1 and not made_up.restored
        assert not OperationJournal(tmp_path / "journal").recent().records
        assert dialog.put_back_button.isEnabled() and tr("put_back_checking") not in dialog.status.text()
    finally:
        _done(dialog)


@pytest.mark.parametrize("second", [_YES, _NO])
def test_a_protected_place_is_asked_about_again_with_cancel_first(qapp, tmp_path, made_up, second):
    dialog = _open(qapp, tmp_path, [Protection(str(made_up.home), SYSTEM)])
    try:
        _choose(dialog, "a.txt")
        made_up.answers = [_YES, second]
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy)
        assert len(made_up.texts) == 2 and tr("protected_system") in made_up.texts[1]
        assert made_up.default == tr("answer_cancel") and len(made_up.restored) == (second == _YES)
    finally:
        _done(dialog)


def test_refused_items_are_named_with_their_reasons(qapp, tmp_path, made_up):
    dialog = _open(qapp, tmp_path)
    try:
        made_up.reasons = {"a.txt": "occupied"}
        made_up.answers = [_YES]
        _choose(dialog)
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy and dialog._worker is None)
        assert tr("put_back_reason_occupied") in made_up.texts[0] and len(made_up.restored) == 1
        _choose(dialog)
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy)
        assert tr("put_back_question", count="0", names="")[:10] not in made_up.texts[-1]
        assert tr("put_back_reason_occupied") in made_up.texts[-1] and len(made_up.restored) == 1
    finally:
        _done(dialog)


def test_a_failed_restore_is_shown_with_both_paths(qapp, tmp_path, made_up):
    dialog = _open(qapp, tmp_path)
    try:
        made_up.fail, made_up.answers = "it changed", [_YES]
        _choose(dialog, "a.txt")
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy and dialog._worker is None)
        assert "it changed" in made_up.texts[-1] and made_up.items[0].payload in made_up.texts[-1]
        assert tr("put_back_done", restored="0", failed="1") in dialog.status.text()
    finally:
        _done(dialog)


def test_many_items_are_all_in_the_details_and_too_many_are_refused(qapp, tmp_path, monkeypatch):
    names = [f"{number:03}.txt" for number in range(101)]
    made_up = _Bin(tmp_path, monkeypatch, names)
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda _parent, _title, text: told.append(text))
    dialog = _open(qapp, tmp_path)
    try:
        _choose(dialog)
        dialog.put_back_button.click()
        assert told == [tr("put_back_limit", count="100")] and not dialog.put_back.busy
        _choose(dialog, *names[:20])
        made_up.answers = [_NO]
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy)
        assert all(name in made_up.details for name in names[:20]) and "020.txt" not in made_up.details
        assert tr("trash_more", count="12") in made_up.texts[0]
    finally:
        _done(dialog)


def test_the_window_stays_open_until_an_approved_restore_has_ended(qapp, tmp_path, made_up, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def slow(plan, *, window, cancel):
        entered.set()
        release.wait(10)
        return RestoreResult(False, plan.origin.path, plan.trashed, "stopped half way")

    monkeypatch.setattr(undo_worker, "restore_windows", slow)
    dialog = _open(qapp, tmp_path)
    closed = []
    dialog.finished.connect(closed.append)
    try:
        _choose(dialog)
        made_up.answers = [_YES]
        dialog.put_back_button.click()
        _wait(qapp, entered.is_set)
        dialog.reject()
        assert not closed and dialog.put_back.restoring
        dialog.shutdown(wait=False)  # the whole window closes: the result waits for it
        release.set()
        dialog.shutdown(wait=True)
        results = dialog.put_back.unreported.results
        assert [item.error for item in results] == ["stopped half way", "Undo canceled before restoration"]
        dialog.reject()
        assert closed
    finally:
        release.set()
        _done(dialog)


def test_closing_during_the_check_asks_nothing(qapp, tmp_path, made_up, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def slow(items, *, cancel):
        entered.set()
        release.wait(10)
        return made_up.check(items, cancel=cancel)

    monkeypatch.setattr(put_back, "check_items", slow)
    dialog = _open(qapp, tmp_path)
    try:
        _choose(dialog)
        dialog.put_back_button.click()
        _wait(qapp, entered.is_set)
        dialog.reject()
        release.set()
        dialog.shutdown()
        qapp.processEvents()
        assert not made_up.texts and not made_up.restored
    finally:
        release.set()
        _done(dialog)


def test_without_a_host_or_receipts_the_list_only_shows(qapp, tmp_path, made_up, monkeypatch):
    plain = trash_view.TrashContentsDialog(["D:\\"], "D:\\", "auto")
    monkeypatch.setattr(trash_view, "available", lambda: False)
    unread = _open(qapp, tmp_path)
    try:
        assert plain.put_back is None and unread.put_back is None and unread.put_back_button.isHidden()
    finally:
        _done(plain)
        _done(unread)


def test_recent_actions_stops_offering_what_came_back(qapp, tmp_path, made_up):
    item = made_up.items[0]
    record = put_back.OperationRecord.approved_path("batch", item.original, stat_snapshot(item.payload), "manual", 5)
    KEPT.add([UndoEntry(made_up.plan(item), record, None)])
    dialog = _open(qapp, tmp_path)
    try:
        _choose(dialog, "a.txt")
        made_up.answers = [_YES]
        dialog.put_back_button.click()
        _wait(qapp, lambda: not dialog.put_back.busy)
        assert not KEPT.get([record.id])
    finally:
        _done(dialog)


def test_the_bin_window_neither_empties_nor_closes_beside_a_restore(qapp, tmp_path, made_up, monkeypatch):
    _sources(monkeypatch)
    monkeypatch.setattr(bin_dialog.sys, "platform", "win32")
    bins = bin_dialog.BinDialog("auto", host=PutBackHost(OperationJournal(tmp_path / "journal")))
    told = []
    bins.restored.connect(told.append)
    try:
        _wait(qapp, lambda: not bins.worker.isRunning() and bins.model.rowCount() == 1)
        bins.view.setCurrentIndex(bins.proxy.index(0, 0))
        assert bins.empty_button.isEnabled()
        bins.show_contents()
        _wait(qapp, lambda: bins.contents._worker is None)
        _choose(bins.contents)
        made_up.answers = [_YES]
        bins.contents.put_back_button.click()
        assert bins.putting_back and not bins.empty_button.isEnabled()
        _wait(qapp, lambda: not bins.putting_back)
        _wait(qapp, lambda: not bins.worker.isRunning())
        assert told == [[str(made_up.home)]]
        bins._lock_contents(True)
        assert not bins.contents.isEnabled()
        bins._lock_contents(False)
        assert bins.contents.isEnabled()
    finally:
        bins.shutdown()
        bins.deleteLater()


def test_the_results_offer_the_folders_items_came_back_into(window, qapp, tmp_path, monkeypatch):
    folder = tmp_path / "scan"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "a.txt").write_bytes(b"a")
    _scanned(window, qapp, folder)
    hosts = []

    class Bins(bin_dialog.BinDialog):
        def __init__(self, unit, parent, *, host):
            hosts.append(host)
            super().__init__(unit, parent, host=host)

        def exec(self):
            self.restored.emit([str(folder / "sub")])
            return 0

    _sources(monkeypatch)
    monkeypatch.setattr(window_dialogs, "BinDialog", Bins)
    window.show_bins()
    _wait(qapp, lambda: window.results.refresh_notice.pending == 1)
    assert [node.name for node in window._trash_rescans] == ["sub"]
    assert hosts[0].journal is window._journal and hosts[0].places is window._protected
