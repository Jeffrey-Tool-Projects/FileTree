"""*Delete permanently* in the window: always asked first, only the approved entries, made-up data only.

Every fixture lives under ``tmp_path``; the conftest guard refuses any removal outside pytest's
temporary directory, and any question a test does not answer itself counts as declined.
"""

from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QTextEdit

from conftest import make_tree
from test_gui import _child, _scanned, _wait
from test_gui import window as window  # noqa: PLC0414 - shared fixture
from je_file_tree.core.node import Node
from je_file_tree.core.protected import PROGRAMS, Protection
from je_file_tree.core.system_files import SystemFile
from je_file_tree.gui.busy_notice import busy_text
from je_file_tree.gui import i18n, main_window
from je_file_tree.gui import permanent_delete as gui_delete
from je_file_tree.core.permanent_delete import DeleteResult
from je_file_tree.gui.permanent_delete import LISTED, PermanentDeleteWorker, PermanentReportDialog
from je_file_tree.gui.strings import STRINGS

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def _contents(folder: Path) -> dict[str, bytes | None]:
    return {path.relative_to(folder).as_posix(): None if path.is_dir() else path.read_bytes()
            for path in sorted(folder.rglob("*"))}


@pytest.fixture
def answers(monkeypatch) -> list[str]:
    """Answer the main question Yes and record its text."""
    asked: list[str] = []
    monkeypatch.setattr(main_window, "confirm_permanent_delete",
                        lambda _parent, _title, question, _read_only=None: asked.append(question.summary) or YES)
    return asked


@pytest.fixture
def no_start(monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("a declined question started a deletion")
    monkeypatch.setattr(PermanentDeleteWorker, "start", forbidden)


@pytest.fixture
def reports(monkeypatch) -> list[tuple[str, list[tuple[str, str]]]]:
    """Capture the end-of-run report instead of waiting for a user to close it."""
    shown: list[tuple[str, list[tuple[str, str]]]] = []
    def capture(dialog):
        shown.append((dialog.summary.text(), list(dialog.model.rows())))
        return 0
    monkeypatch.setattr(PermanentReportDialog, "exec", capture)
    return shown


def _finish(window, qapp) -> None:
    _wait(qapp, lambda: window._delete_worker is None)


# --- asking -----------------------------------------------------------------------------------


@pytest.mark.parametrize("dismissal", ["no", "escape", "close", "return"])
def test_a_declined_or_closed_question_deletes_nothing(window, qapp, sample_tree, monkeypatch, no_start, dismissal):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    before = _contents(sample_tree)
    monkeypatch.setattr(main_window, "confirm_permanent_delete", gui_delete.confirm_permanent_delete)
    seen = []
    def answer():
        dialog = QApplication.activeModalWidget()
        seen.append((dialog.icon(), dialog.textFormat(), dialog.standardButtons(),
                     dialog.standardButton(dialog.defaultButton())))
        if dismissal == "escape":
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        elif dismissal == "return":
            QTest.keyClick(dialog, Qt.Key.Key_Return)
        elif dismissal == "close":
            dialog.close()
        else:
            dialog.button(NO).click()
    QTimer.singleShot(1, answer)

    window.delete_permanently([_child(root, "big.bin"), _child(root, "photos")])

    assert seen == [(QMessageBox.Icon.Warning, Qt.TextFormat.PlainText, YES | NO, NO)]
    assert window._delete_worker is None and _contents(sample_tree) == before
    assert root.size == 1000


def test_the_question_names_entries_count_size_and_that_it_cannot_be_undone(window, qapp, sample_tree, monkeypatch,
                                                                            no_start):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    questions = []
    monkeypatch.setattr(main_window, "confirm_permanent_delete",
                        lambda _p, _t, question, _r=None: questions.append(question) or NO)
    window.delete_permanently([_child(root, "big.bin"), _child(root, "photos")])
    question, = questions
    text = question.summary
    listing = question.details() if question.details is not None else text
    for name in ("big.bin", "photos"):
        assert name in text
        assert str(sample_tree / name) in listing
    for expected in ("these 2 items", "750 B in total",
                     "(500 B)", "(250 B)", "do not go to the Recycle Bin", "cannot be undone",
                     "Anything added or changed since the scan is left in place"):
        assert expected in text


def test_a_long_selection_names_the_largest_and_counts_the_rest():
    parent = Node(os.path.abspath("made-up-root"), True)
    nodes = [Node(f"f{index}.bin", False, size=index + 1, parent=parent) for index in range(LISTED + 3)]
    text = gui_delete.permanent_question(nodes, "B").summary
    assert gui_delete.permanent_question(nodes[:LISTED], "B").details is None
    assert "…and 3 more" in text and "f10.bin" in text and "f0.bin" not in text
    assert "11 items" in text and "Anything added" not in text  # no folder among them
    single = gui_delete.permanent_question(nodes[:1], "B").summary
    assert "“f0.bin” (1 B)" in single and nodes[0].path in single and "cannot be undone" in single


def test_enlarged_text_keeps_hidden_entries_in_details(monkeypatch):
    monkeypatch.setattr(gui_delete, "text_scale", lambda: 2)
    parent = Node("demo", True)
    nodes = [Node(f"data-{i}.bin", False, size=i, parent=parent) for i in range(LISTED)]
    question = gui_delete.permanent_question(nodes, "B")
    assert nodes[-1].name in question.summary and nodes[0].name not in question.summary
    assert all(node.path in question.details() for node in nodes)


@pytest.mark.parametrize("count", [1, LISTED, LISTED + 1])
def test_long_paths_keep_the_warning_short_and_the_original_selection_in_details(count):
    parent = Node(os.path.abspath(os.path.join(*(["long-folder"] * 40))), True)
    nodes = [Node(f"data-{i}.bin", False, size=i, parent=parent) for i in range(count)]
    question = gui_delete.permanent_question(nodes, "B")
    paths = [node.path for node in reversed(nodes)]
    assert paths[0] not in question.summary and nodes[-1].name in question.summary
    assert "cannot be undone" in question.summary
    parent.name = "changed"
    nodes[0].size = 999
    lines = question.details().splitlines()
    assert len(lines) == count and all(path in line for path, line in zip(paths, lines, strict=True))
    assert "(0 B)" in lines[-1]


@pytest.mark.parametrize("count", [LISTED, LISTED + 1])
def test_review_full_selection_then_cancel(window, qapp, tmp_path, monkeypatch, no_start, count):
    folder = tmp_path / "scan"
    make_tree(tmp_path, {"scan": {f"item&{i}.txt": b"x" * i for i in range(1, count + 1)}})
    _scanned(window, qapp, folder)
    root = window.results.tree_model.root
    nodes = [_child(root, f"item&{i}.txt") for i in range(1, count + 1)]
    before = _contents(folder)
    reviewed = []

    def review(dialog):
        dialog.show()
        qapp.processEvents()
        view = dialog.findChild(QTextEdit)
        if view is None:
            assert count == LISTED and all(node.path in dialog.text() for node in nodes)
        else:
            assert not view.isVisible()
            toggle = next(b for b in dialog.buttons() if dialog.buttonRole(b) == QMessageBox.ButtonRole.ActionRole)
            toggle.click()
            assert view.isVisible() and view.isReadOnly()
            lines = view.toPlainText().splitlines()
            assert len(lines) == count
            for line, node in zip(lines, reversed(nodes), strict=True):
                assert node.path in line and f"({node.size} B)" in line
            toggle.click()
            assert not view.isVisible()
            toggle.click()
            assert view.toPlainText().splitlines() == lines
        assert dialog.defaultButton() is dialog.button(NO)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        _wait(qapp, lambda: not dialog.isVisible())
        reviewed.append(dialog.result())
        return dialog.result()

    monkeypatch.setattr(main_window, "confirm_permanent_delete", gui_delete.confirm_permanent_delete)
    monkeypatch.setattr(QMessageBox, "exec", review)
    window.delete_permanently(nodes)
    assert reviewed == [NO] and _contents(folder) == before


def test_protected_folders_get_their_own_question_first(window, qapp, sample_tree, monkeypatch, no_start):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    window._protected = [Protection(str(sample_tree / "photos"), PROGRAMS)]
    protected_questions: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, text, *_args:
                        protected_questions.append(text) or NO)
    monkeypatch.setattr(main_window, "confirm_permanent_delete",
                        lambda *_args: pytest.fail("the main question came before the protected one"))

    window.delete_permanently([_child(root, "photos")])

    assert len(protected_questions) == 1
    assert "Deleting them permanently can make the system" in protected_questions[0]
    assert str(sample_tree / "photos") in protected_questions[0]
    assert (sample_tree / "photos" / "a.jpg").exists()


def test_windows_managed_entries_are_refused_before_any_question(window, qapp, sample_tree, monkeypatch, answers):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    big = _child(root, "big.bin")
    monkeypatch.setattr(main_window, "system_file", lambda path: SystemFile("pagefile", "memory")
                        if path == big.path else None)
    refused: list[list[str]] = []
    monkeypatch.setattr(main_window, "refuse_managed", lambda _parent, nodes: refused.append([n.name for n in nodes]))
    monkeypatch.setattr(PermanentDeleteWorker, "start", lambda *_args: pytest.fail("nothing was approved"))

    window.delete_permanently([big])

    assert refused == [["big.bin"]] and answers == []
    assert (sample_tree / "big.bin").exists()


# --- deleting ---------------------------------------------------------------------------------


def test_approved_entries_and_only_they_are_deleted_and_the_results_follow(window, qapp, sample_tree, monkeypatch,
                                                                          answers):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    rescanned: list[Node] = []
    monkeypatch.setattr(window, "rescan_folder", rescanned.append)
    before = _contents(sample_tree)

    window.delete_permanently([_child(root, "big.bin"), _child(root, "photos")])
    _finish(window, qapp)

    assert len(answers) == 1
    expected = {name: value for name, value in before.items()
                if name not in {"big.bin", "photos"} and not name.startswith("photos/")}
    assert _contents(sample_tree) == expected
    assert root.size == 250 and [child.name for child in root.children] == ["code", "notes.txt"]
    assert "Permanently deleted 4 entries (750 B)" in window.statusBar().currentMessage()
    for _ in range(5):
        qapp.processEvents()
    # The results were updated in place; nothing is scanned again and nothing is left on offer.
    assert rescanned == [] and window.results.refresh_notice.isHidden()
    records = window._journal.recent().records
    assert {(Path(record.source).name, record.reason, record.outcome.status) for record in records} == {
        ("big.bin", "permanent_delete", "deleted"), ("photos", "permanent_delete", "deleted")}
    assert window.results.isEnabled() and not window._undo.available


def test_refusals_and_arrivals_stay_and_are_all_reported(window, qapp, tmp_path, monkeypatch, answers, reports):
    folder = tmp_path / "scan"
    make_tree(tmp_path, {"scan": {"keep.txt": b"k", "edited.txt": b"e", "box": {"old.txt": b"o"}}})
    _scanned(window, qapp, folder)
    root = window.results.tree_model.root
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    (folder / "edited.txt").write_bytes(b"edited after the scan")
    (folder / "box" / "new.txt").write_bytes(b"arrived after the scan")

    window.delete_permanently([_child(root, "edited.txt"), _child(root, "box")])
    _finish(window, qapp)

    assert _contents(folder) == {"box": None, "box/new.txt": b"arrived after the scan",
                                 "edited.txt": b"edited after the scan", "keep.txt": b"k"}
    summary, rows = reports[0]
    assert "Left in place: 3" in summary
    assert rows == [(str(folder / "edited.txt"), i18n.tr("permanent_skip_changed")),
                    (str(folder / "box" / "new.txt"), i18n.tr("permanent_skip_arrived")),
                    (str(folder / "box"), i18n.tr("permanent_skip_not_empty"))]
    statuses = {Path(record.source).name: record.outcome.status for record in window._journal.recent().records}
    assert statuses == {"edited.txt": "skipped", "box": "partial"}


def test_a_system_failure_is_reported(window, qapp, sample_tree, monkeypatch, answers, reports):
    from je_file_tree.core import permanent_delete as core

    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    def refuse(path, *_args, **_kwargs):
        raise PermissionError(13, "made-up lock", path)
    monkeypatch.setattr(core, "remove_entry", refuse)

    window.delete_permanently([_child(root, "notes.txt")])
    _finish(window, qapp)

    assert (sample_tree / "notes.txt").exists()
    summary, rows = reports[0]
    assert "failed: 1" in summary and rows[0][0] == str(sample_tree / "notes.txt")
    assert rows[0][1].startswith("The system did not delete it:") and "made-up lock" in rows[0][1]


def test_cancelling_midway_keeps_the_rest(window, qapp, tmp_path, monkeypatch, answers, reports):
    from je_file_tree.core import permanent_delete as core

    folder = tmp_path / "scan"
    make_tree(tmp_path, {"scan": {"first.txt": b"1" * 30, "second.txt": b"2" * 20, "third.txt": b"3" * 10}})
    _scanned(window, qapp, folder)
    root = window.results.tree_model.root
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    guarded = core.remove_entry
    def remove_then_stop(path, expected, parent, *, directory):
        guarded(path, expected, parent, directory=directory)
        window._delete_worker.cancel()  # what Esc does, from the worker's side of the first removal
    monkeypatch.setattr(core, "remove_entry", remove_then_stop)

    window.delete_permanently([_child(root, name) for name in ("first.txt", "second.txt", "third.txt")])
    _finish(window, qapp)

    assert sorted(_contents(folder)) == ["second.txt", "third.txt"]
    summary, rows = reports[0]
    assert [reason for _path, reason in rows] == [i18n.tr("permanent_skip_cancelled")] * 2


def test_escape_leaves_a_running_deletion_and_the_progress_stop_ends_it(window):
    stopped = []
    window._delete_workers.append(SimpleNamespace(cancel=lambda: stopped.append(True)))
    try:
        window._update_actions()
        assert not window._actions["stop"].isEnabled()  # Esc and Stop say they stop the scan
        window.stop_scan()
        assert stopped == []
        window._progress.stop_requested.emit()
        assert stopped == [True]
    finally:
        window._delete_workers.clear()


def test_closing_during_a_deletion_waits_for_it(window, qapp, sample_tree, monkeypatch, answers, reports):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    window.delete_permanently([_child(root, "notes.txt")])
    assert window._delete_worker is not None and window.operation_busy
    window.close()
    _wait(qapp, lambda: window._close_ready)
    assert window._delete_worker is None or window._delete_worker.isFinished()
    left = (sample_tree / "notes.txt").exists()  # stopped before or after it: reported only when it stayed
    assert [row[0] for _summary, rows in reports for row in rows] == ([str(sample_tree / "notes.txt")] if left else [])


def test_closing_shows_what_a_deletion_could_not_do(window, qapp, sample_tree, monkeypatch, reports):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    node = _child(root, "notes.txt")
    warned, entered = [], threading.Event()
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warned.append(args[2]))

    def run(worker):
        entered.set()
        worker._cancel.wait(10)
        worker.journal_errors.append("the journal was refused")
        worker.result = DeleteResult(refused=[(node.path, "changed")])
        worker.done.emit(worker.result)

    monkeypatch.setattr(PermanentDeleteWorker, "run", run)
    worker = PermanentDeleteWorker(root, [node], [], {node: None}, window._journal, window)
    window._delete_worker = worker
    worker.start()
    assert entered.wait(10)
    window.close()
    _wait(qapp, lambda: window._close_ready)
    assert [row[0] for _summary, rows in reports for row in rows] == [node.path]
    assert len(warned) == 1 and "the journal was refused" in warned[0] and node.path and (
        sample_tree / "notes.txt").exists()


# --- where it is offered ----------------------------------------------------------------------


def test_the_action_sits_beside_the_trash_action_and_follows_its_state(window, qapp, sample_tree):
    action, trash = window._actions["permanent_delete"], window._actions["trash"]
    assert action.shortcut() == QKeySequence("Shift+Del")
    assert action.text() == "Delete permanently" and "cannot be undone" in action.toolTip()
    file_menu = window._menus["menu_edit"].actions()
    assert file_menu.index(action) == file_menu.index(trash) + 1
    assert action.isEnabled() == trash.isEnabled() is False
    _scanned(window, qapp, sample_tree)
    assert action.isEnabled() == trash.isEnabled() is True
    window._path_dialogs.add(object())
    window._update_actions()
    # While an operation runs both stay usable and say why they wait (U-20261118-02).
    assert action.isEnabled() == trash.isEnabled() is True
    action.trigger()
    assert window.statusBar().currentMessage() == busy_text(action.text(), scanning=False)
    window._path_dialogs.clear()
    window._update_actions()


def _recording_menus(monkeypatch) -> list[list[str]]:
    """Record each context menu's item texts instead of showing it."""
    texts: list[list[str]] = []

    class RecordingMenu(QMenu):
        def exec(self, *_args):
            texts.append([action.text() for action in self.actions()])

    monkeypatch.setattr(main_window, "QMenu", RecordingMenu)
    return texts


def test_the_context_menu_offers_it_after_the_trash_item(window, qapp, sample_tree, monkeypatch):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    texts = _recording_menus(monkeypatch)
    picked =[_child(root, "big.bin"), _child(root, "notes.txt")]

    window.show_menu_for(picked[0], picked, QPoint())
    window.show_menu_for(picked[0], picked[:1], QPoint())

    many, single = texts
    assert many[many.index("Move 2 items to Recycle Bin") + 1] == "Delete 2 items permanently"
    assert single[single.index("Move to Recycle Bin") + 1] == "Delete permanently"


def test_it_is_never_offered_from_clean_up_or_duplicate_suggestions(window, qapp, sample_tree, monkeypatch):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    texts = _recording_menus(monkeypatch)
    monkeypatch.setattr(window, "delete_permanently", lambda _nodes: pytest.fail("offered from a suggestion list"))
    for view in (window.results.cleanup.view, window.results.duplicates.view):
        window.results.menu_source = view
        try:
            window.show_menu_for(root.children[0], [root.children[0]], QPoint())
        finally:
            window.results.menu_source = None
        assert "Move to Recycle Bin" in texts[-1] and "Delete permanently" not in texts[-1]
        monkeypatch.setattr(view, "hasFocus", lambda: True)
        window._delete_selected()
        assert window.statusBar().currentMessage() == i18n.tr("permanent_not_suggestions")
        monkeypatch.setattr(view, "hasFocus", lambda: False)


# --- words --------------------------------------------------------------------------------------


_IRREVERSIBLE = {"en": ("cannot be undone", "Recycle Bin"), "zh-TW": ("無法復原", "資源回收筒"),
                 "zh-CN": ("无法恢复", "回收站"), "ja": ("元に戻せません", "ごみ箱"),
                 "ko": ("되돌릴 수 없습니다", "휴지통")}


@pytest.mark.parametrize("language", sorted(_IRREVERSIBLE))
def test_the_question_says_it_cannot_be_undone_in_every_language(language):
    i18n.set_language(language)
    try:
        for key in ("permanent_confirm", "permanent_confirm_many"):
            text = i18n.tr(key, name="made-up.txt", size="1 B", path="made-up-path", count="2", names="• x")
            assert all(words in text for words in _IRREVERSIBLE[language]), (language, key)
            assert "made-up" in text or "• x" in text
    finally:
        i18n.set_language(i18n.DEFAULT_LANGUAGE)


@pytest.mark.parametrize("language", sorted(STRINGS))
def test_the_strings_form_one_block_after_the_trash_question(language):
    keys = list(STRINGS[language])
    permanent = [index for index, key in enumerate(keys) if key.startswith("permanent_")]
    start = keys.index("trash_done_many") + 1
    assert permanent == list(range(start, start + len(permanent)))
    assert [keys[index] for index in permanent] == [key for key in STRINGS["en"] if key.startswith("permanent_")]


# --- read-only entries --------------------------------------------------------------------------


@pytest.mark.skipif(os.name != "nt", reason="the read-only attribute is a Windows rule")
def test_the_read_only_box_is_offered_for_folders_and_read_only_files(window, qapp, tmp_path):
    make_tree(tmp_path, {"scan": {"box": {"a.txt": b"a"}, "plain.txt": b"p", "locked.txt": b"l"}})
    locked = tmp_path / "scan" / "locked.txt"
    os.chmod(locked, stat.S_IREAD)
    try:
        _scanned(window, qapp, tmp_path / "scan")
        root = window.results.tree_model.root
        assert gui_delete.offers_read_only([_child(root, "box")])
        assert gui_delete.offers_read_only([_child(root, "locked.txt")])
        assert not gui_delete.offers_read_only([_child(root, "plain.txt")])
    finally:
        os.chmod(locked, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize("ticked, answer, allowed", [(True, YES, True), (False, YES, False), (True, NO, False)])
def test_read_only_entries_are_allowed_only_by_ticking_the_box_and_answering_yes(qapp, monkeypatch,
                                                                                 ticked, answer, allowed):
    seen = []
    def answering(dialog):
        box = dialog.checkBox()
        seen.append(box.isChecked())  # never ticked beforehand
        box.setChecked(ticked)
        return answer
    monkeypatch.setattr(QMessageBox, "exec", answering)
    choice = gui_delete.ReadOnlyChoice(offered=True)
    assert gui_delete.confirm_permanent_delete(None, "t", gui_delete.PermanentQuestion("q"), choice) == answer
    assert seen == [False] and choice.allowed is allowed


@pytest.mark.skipif(os.name != "nt", reason="the read-only attribute is a Windows rule")
def test_an_allowed_read_only_file_inside_a_folder_is_deleted_and_journalled(window, qapp, tmp_path, monkeypatch,
                                                                            reports):
    make_tree(tmp_path, {"scan": {"box": {"a.txt": b"a", "locked.txt": b"l"}}})
    locked = tmp_path / "scan" / "box" / "locked.txt"
    os.chmod(locked, stat.S_IREAD)
    def allow(_parent, _title, _text, read_only=None):
        read_only.allowed = True
        return YES
    monkeypatch.setattr(main_window, "confirm_permanent_delete", allow)
    reasons = []
    original = gui_delete.OperationRecord.approved
    monkeypatch.setattr(gui_delete.OperationRecord, "approved",
                        classmethod(lambda cls, batch, node, reason: reasons.append(reason)
                                    or original.__func__(cls, batch, node, reason)))
    try:
        _scanned(window, qapp, tmp_path / "scan")
        window.delete_permanently([_child(window.results.tree_model.root, "box")])
        _finish(window, qapp)
        assert not (tmp_path / "scan" / "box").exists() and reports == []
        assert reasons == [gui_delete.READ_ONLY_REASON]
    finally:
        if locked.exists():
            os.chmod(locked, stat.S_IREAD | stat.S_IWRITE)
