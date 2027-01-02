"""Deleting never stops the window: the results stay usable, repeats and problems are only told."""

import threading
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from test_gui import _scanned, _wait, window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.gui import file_actions, i18n, notices
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.skipped_dialog import SkippedEntriesDialog


@pytest.fixture
def beside(monkeypatch: pytest.MonkeyPatch):
    """The program's own notices, which open beside the window (tests usually read them modally)."""
    monkeypatch.setattr(notices, "present", notices.show_beside)
    monkeypatch.setattr(notices, "warn", notices.warn_beside)
    monkeypatch.setattr(notices, "warn_once", notices.warn_once_beside)


def _open_boxes() -> list[QDialog]:
    return [widget for widget in QApplication.topLevelWidgets()
            if isinstance(widget, QDialog) and widget.isVisible()]


def test_the_results_stay_usable_and_a_repeat_is_only_told(window: MainWindow, qapp: QApplication,
                                                            sample_tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _scanned(window, qapp, sample_tree)
    big = window.results.tree_model.root.children[0]
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args: asked.append(args[1]) or QMessageBox.StandardButton.Yes)
    release, entered, moved = threading.Event(), threading.Event(), []

    def held(path):
        entered.set()
        release.wait(10)
        moved.append(path)
        return True

    monkeypatch.setattr(file_actions, "trash_receipt", held)
    monkeypatch.setattr(window, "rescan_folder", lambda _node: None)
    window.move_to_trash([big])
    _wait(qapp, entered.is_set)
    try:
        assert window.results.isEnabled()  # browsing goes on while the batch runs
        window.move_to_trash([big])  # Delete pressed again on the same entry
        assert asked == [asked[0]]  # no second question, no second batch
        assert window.statusBar().currentMessage() == i18n.tr("remove_already_running", count="1")
    finally:
        release.set()
    _wait(qapp, lambda: window._trash_worker is None)
    assert moved == [str(sample_tree / "big.bin")]


def test_problems_after_a_removal_open_beside_the_window(window: MainWindow, qapp: QApplication,
                                                         sample_tree: Path, beside) -> None:
    _scanned(window, qapp, sample_tree)
    node = window.results.tree_model.root.children[0]
    before = set(_open_boxes())
    window._show_skipped([(node, "outside")])  # returns at once: nothing waits for the box
    boxes = [box for box in _open_boxes() if box not in before]
    assert len(boxes) == 1 and not boxes[0].isModal() and i18n.tr("trash_skip_outside") in boxes[0].text()
    assert not window.operation_busy
    boxes[0].close()


def test_a_long_report_stays_open_without_holding_anything(window: MainWindow, qapp: QApplication,
                                                           sample_tree: Path, beside) -> None:
    _scanned(window, qapp, sample_tree)
    nodes = list(window.results.tree_model.root.iter_nodes())
    report = SkippedEntriesDialog([(node, "outside") for node in nodes], window)
    window._show_entry_report(report)
    assert report.isVisible() and not report.isModal()
    assert report in window._reports and not window.operation_busy  # other actions are not held up
    report.close()
    _wait(qapp, lambda: report not in window._reports)


def test_a_warning_the_user_can_repeat_is_one_message_box(window: MainWindow, qapp: QApplication, beside) -> None:
    from je_file_tree.gui.busy_notice import show_busy

    before = set(_open_boxes())
    show_busy(window, "Rescan", scanning=True)
    [box] = [item for item in _open_boxes() if item not in before]
    assert isinstance(box, QMessageBox) and not box.isModal()
    assert "Rescan" in box.text() and window.statusBar().currentMessage() == box.text()
    show_busy(window, "Find", scanning=True)
    assert "Find" in box.text() and window.statusBar().currentMessage() == box.text()
    show_busy(window, "Rescan", scanning=False)
    show_busy(window, "Move to Recycle Bin", scanning=False)  # pressed again while the first is open
    assert [item for item in _open_boxes() if item not in before] == [box]
    assert "Move to Recycle Bin" in box.text() and window.statusBar().currentMessage() == box.text()
    box.close()
