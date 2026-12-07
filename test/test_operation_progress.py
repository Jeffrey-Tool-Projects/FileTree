"""The status-bar progress of Recycle Bin moves and permanent deletes; made-up data only."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from test_gui import _child, _scanned, _wait
from test_gui import window as window  # noqa: PLC0414 - shared fixture
from je_file_tree.gui import file_actions, main_window
from je_file_tree.gui.operation_progress import OperationProgress
from je_file_tree.gui.permanent_delete import PermanentReportDialog
from je_file_tree.gui.trash_worker import TrashWorker


def test_the_bar_counts_up_never_back_and_stop_is_passed_on(qapp):
    progress = OperationProgress()
    stopped: list[bool] = []
    progress.stop_requested.connect(lambda: stopped.append(True))
    assert progress.isHidden()
    assert not progress.running
    progress.start("operation_delete_progress", 10)
    assert progress.running
    assert (progress.bar.minimum(), progress.bar.maximum()) == (0, 10)
    progress.advance(4)
    progress.advance(2)  # a late report never moves it backwards
    progress.advance(40)  # nor past its end
    assert progress.bar.value() == 10
    assert "10 of 10" in progress.label.text()
    progress.stop_button.click()
    assert stopped == [True]
    assert not progress.stop_button.isEnabled()
    progress.finish()
    assert progress.isHidden()
    assert not progress.running
    progress.start("operation_trash_progress", 1)  # one entry: the system call reports nothing until it is done
    assert progress.bar.maximum() == 0
    assert "0 of 1" in progress.label.text()
    progress.deleteLater()


def test_a_permanent_delete_shows_its_entries_then_hides(window, qapp, sample_tree, monkeypatch):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    monkeypatch.setattr(main_window, "confirm_permanent_delete", lambda *_args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(PermanentReportDialog, "exec", lambda _self: 0)
    photos = _child(root, "photos")
    expected = 1 + photos.file_count + photos.dir_count + 1  # the folder, what it holds, and big.bin
    window.delete_permanently([photos, _child(root, "big.bin")])
    assert window._progress.running
    assert window._progress.bar.maximum() == expected
    assert window._progress.stop_button.isEnabled()
    _wait(qapp, lambda: window._delete_worker is None)
    assert not window._progress.running
    assert window._progress.isHidden()
    assert not (sample_tree / "photos").exists()


def test_a_recycle_bin_move_counts_each_entry_handed_to_the_system(window, qapp, sample_tree, monkeypatch):
    _scanned(window, qapp, sample_tree)
    root = window.results.tree_model.root
    monkeypatch.setattr(main_window, "confirm_entry_move", lambda *_args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(file_actions, "trash_receipt", lambda _path: True)
    seen: list[int] = []
    original = TrashWorker.start

    def watched(worker, *args):
        worker.progressed.connect(seen.append)
        return original(worker, *args)

    monkeypatch.setattr(TrashWorker, "start", watched)
    window.move_to_trash([_child(root, "big.bin"), _child(root, "notes.txt")])
    assert window._progress.running
    assert window._progress.bar.maximum() == 2
    _wait(qapp, lambda: window._trash_worker is None)
    assert seen == [1, 2]
    assert not window._progress.running
