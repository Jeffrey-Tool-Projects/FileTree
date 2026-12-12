"""Several removals at once, on entries that do not overlap, and outcome records written together."""

import threading
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from test_gui import _child, _scanned, _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core.node import Node
from je_file_tree.core.operation_journal import JournalBatch, OperationJournal, OperationRecord
from je_file_tree.gui import i18n, main_window, notices
from je_file_tree.gui import permanent_delete as gui_delete
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.operation_progress import OperationProgress


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch):
    """Deletions wait at their start until the test lets them go, so two can be running together."""
    gate = threading.Event()
    started: list[str] = []
    original = gui_delete.delete_entries

    def waiting(root, nodes, **options):
        started.append(nodes[0].name)
        gate.wait(10)
        return original(root, nodes, **options)

    monkeypatch.setattr(gui_delete, "delete_entries", waiting)
    monkeypatch.setattr(main_window, "confirm_permanent_delete", lambda *_args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(gui_delete.PermanentReportDialog, "exec", lambda _self: 0)
    yield gate, started
    gate.set()


def _two_folders(root: Path) -> Path:
    for name in ("one", "two"):
        for item in range(3):
            path = root / name / f"f{item}.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * 10)
    return root


def test_two_deletions_of_separate_folders_run_together(window: MainWindow, qapp: QApplication, tmp_path: Path,
                                                        held) -> None:
    gate, started = held
    folder = _two_folders(tmp_path / "data")
    _scanned(window, qapp, folder)
    root = window.results.tree_model.root
    window.delete_permanently([_child(root, "one")])
    window.delete_permanently([_child(root, "two")])  # does not wait for the first
    _wait(qapp, lambda: sorted(started) == ["one", "two"])
    assert len(window._delete_workers) == 2
    label = window._progress.label.text()
    assert label == i18n.tr("operation_removals_progress", count="2", done="0", total="8")
    gate.set()
    _wait(qapp, lambda: not window._delete_workers, timeout=20)
    assert not (folder / "one").exists() and not (folder / "two").exists()
    assert not window._progress.isVisibleTo(window)


@pytest.mark.parametrize("second", ["inside", "around"])
def test_a_removal_overlapping_a_running_one_is_refused_with_a_notice(window: MainWindow, qapp: QApplication,
                                                                      tmp_path: Path, held, second: str,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    gate, started = held
    folder = _two_folders(tmp_path / "data")
    _scanned(window, qapp, folder)
    root = window.results.tree_model.root
    one = _child(root, "one")
    first, then = ([one], [_child(one, "f0.txt")]) if second == "inside" else ([_child(one, "f0.txt")], [one])
    told = []
    monkeypatch.setattr(notices, "warn_once", lambda _parent, _title, text: told.append(text))
    window.delete_permanently(first)
    window.delete_permanently(then)
    assert len(window._delete_workers) == 1
    assert told == [i18n.tr("remove_already_running", count="1")]
    gate.set()
    _wait(qapp, lambda: not window._delete_workers, timeout=20)


def test_the_progress_bar_adds_up_removals_and_hides_after_the_last(qapp: QApplication) -> None:
    progress = OperationProgress()
    first, second = object(), object()
    progress.track(first, "operation_delete_progress", 10)
    assert progress.label.text() == i18n.tr("operation_delete_progress", done="0", total="10")
    progress.track(second, "operation_trash_progress", 5)
    progress.move(first, 4)
    progress.move(second, 2)
    progress.move(second, 1)  # never backwards
    assert progress.bar.value() == 6 and progress.bar.maximum() == 15
    assert progress.label.text() == i18n.tr("operation_removals_progress", count="2", done="6", total="15")
    progress.end(first)
    assert progress.running and progress.label.text() == i18n.tr("operation_trash_progress", done="2", total="5")
    progress.end(second)
    assert not progress.running and progress.isHidden()
    progress.deleteLater()


def test_outcomes_are_written_together_and_a_failed_write_is_told(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    journal = OperationJournal(tmp_path / "journal")
    written: list[int] = []
    original = journal.append
    monkeypatch.setattr(journal, "append", lambda records: written.append(len(records)) or original(records))
    batch = JournalBatch(journal, interval=60)
    nodes = [Node(f"f{number}.txt", False, 1) for number in range(5)]
    for node in nodes:
        assert batch.add([OperationRecord.approved("batch", node, "manual")])
    assert written == [1] and len(batch.waiting) == 4  # the first at once, so a broken journal shows at once
    assert batch.flush() and written == [1, 4] and not batch.waiting
    monkeypatch.setattr(journal, "append", lambda _records: (_ for _ in ()).throw(OSError("disk full")))
    assert batch.add([OperationRecord.approved("batch", nodes[0], "manual")])  # waits: no write yet
    assert not batch.flush() and batch.errors == ["disk full"]
