"""Opening the last result in the window: off by default, current when it can be, clearly dated when not."""

from __future__ import annotations

import threading
import time

import pytest
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QPushButton

from je_file_tree.core import reopen
from je_file_tree.core.last_result import LastResults
from je_file_tree.core.windows_journal import journal_point
from je_file_tree.gui import index_options, last_results
from je_file_tree.gui.i18n import set_language, tr
from je_file_tree.gui.main_window import MainWindow


@pytest.fixture
def window(qapp, tmp_path):
    set_language("en")
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    settings.setValue(last_results.ENABLED_KEY, True)
    window = MainWindow(settings)
    yield window
    window.close()
    window.deleteLater()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(reopen, "MIN_SECONDS", 0.0)
    monkeypatch.setattr(reopen, "SHOW_OLDER_SECONDS", 0.0)
    top = tmp_path / "scanned"
    (top / "sub").mkdir(parents=True)
    (top / "sub" / "one.bin").write_bytes(b"x" * 100)
    return top


def wait(condition, seconds=20.0):
    until = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < until, "timed out"
        loop = QEventLoop()
        QTimer.singleShot(5, loop.quit)
        loop.exec()


def scan(window, folder, **kwargs):
    window.start_scan(str(folder), **kwargs)
    wait(lambda: window._worker is None and not window._scan_workers)
    return window.results.outcome


def test_nothing_is_kept_unless_asked(window, folder):
    window.settings.remove(last_results.ENABLED_KEY)
    assert scan(window, folder).saved is None
    assert not last_results.results_folder().exists()


def test_opening_again_reads_only_what_changed(window, folder):
    if journal_point(str(folder)) is None:
        pytest.skip("needs a readable NTFS change journal")
    assert scan(window, folder).saved is None
    (folder / "sub" / "two.bin").write_bytes(b"y" * 50)
    outcome = scan(window, folder)
    assert outcome.saved is not None and outcome.current and outcome.refreshed == 1
    assert outcome.result.root.size == 150 and outcome.largest[0].name == "one.bin"
    assert "read again" in window.results.saved_notice.text() and not window.results.saved_notice.isHidden()
    assert window.results.older_notice.isHidden()
    again = scan(window, folder)
    assert again.current and again.refreshed == 0


def test_rescan_reads_everything(window, folder):
    scan(window, folder)
    window.rescan()
    wait(lambda: window._worker is None and not window._scan_workers)
    assert window.results.outcome.saved is None
    assert window.results.saved_notice.isHidden()


class TestAnEarlierResult:
    @pytest.fixture(autouse=True)
    def no_journal(self, monkeypatch):
        monkeypatch.setattr(reopen, "journal_point", lambda _path: None)

    def test_it_is_shown_until_the_scan_ends(self, window, folder, monkeypatch):
        scan(window, folder)
        (folder / "sub" / "two.bin").write_bytes(b"y" * 50)
        shown = []
        real = last_results.show_older

        def show(target, outcome):
            real(target, outcome)
            sub = outcome.result.root.children[0]
            target.results.select_node(sub.children[0])
            shown.append((outcome.result.root.size, outcome.current, target.results.older_notice.text(),
                          target.results.scan_bar.isVisibleTo(target), target.removal_blocked))
        monkeypatch.setattr(last_results, "show_older", show)
        outcome = scan(window, folder)
        size, current, text, bar, blocked = shown[0]
        assert size == 100 and not current and "earlier result" in text and bar and blocked
        assert outcome.saved is None and outcome.result.root.size == 150 and window.results.older_notice.isHidden()
        assert window.results.selected_node().name == "one.bin"  # what was selected meanwhile stays selected
        assert window.results.selected_node().is_in(outcome.result.root)

    def test_stopping_keeps_the_whole_earlier_result(self, window, folder, monkeypatch):
        scan(window, folder)
        real, stopped = last_results.show_older, threading.Event()

        def show(target, outcome):
            real(target, outcome)
            target._worker.cancel()
            stopped.set()
        monkeypatch.setattr(last_results, "show_older", show)
        monkeypatch.setattr(reopen.KeptScan, "begin", lambda self: stopped.wait(20))  # stopped before the scan starts
        outcome = scan(window, folder)
        assert not outcome.current and not outcome.partial and outcome.result.root.size == 100
        assert not window.results.scan_bar.isVisibleTo(window)
        assert "earlier result" in window.results.older_notice.text()
        assert window.results.older_notice.isVisibleTo(window)

    def test_a_quick_scan_shows_nothing_older(self, window, folder, monkeypatch):
        scan(window, folder)
        monkeypatch.setattr(reopen, "SHOW_OLDER_SECONDS", 10.0)
        monkeypatch.setattr(last_results, "show_older", lambda *_args: pytest.fail("shown"))
        assert scan(window, folder).saved is None

    def test_another_folder_at_the_same_path_is_not_mistaken(self, window, folder, monkeypatch, tmp_path):
        scan(window, folder)
        folder.rename(tmp_path / "moved away")
        folder.mkdir()
        monkeypatch.setattr(last_results, "show_older", lambda *_args: pytest.fail("shown"))
        assert scan(window, folder).result.root.size == 0


def test_a_damaged_result_only_means_a_full_scan(window, folder):
    scan(window, folder)
    path = LastResults(last_results.results_folder()).files()[0]
    data = path.read_bytes()
    path.write_bytes(data[:-5] + b"wrong")
    outcome = scan(window, folder)
    assert outcome.saved is None and outcome.result.root.size == 100


def test_other_choices_do_not_open_it(window, folder):
    scan(window, folder)
    window.set_exclusions(["sub"])
    outcome = scan(window, folder)
    assert outcome.saved is None and outcome.result.root.size == 0


def test_the_last_folder_at_start(window, folder):
    settings = window.settings
    assert last_results.folder_at_start(settings) is None
    settings.setValue(last_results.RESUME_KEY, "yes")
    scan(window, folder)
    assert last_results.folder_at_start(settings) == str(folder)
    settings.setValue(last_results.ENABLED_KEY, False)
    assert last_results.folder_at_start(settings) is None


def test_the_setting_and_its_clear_button(window, folder, monkeypatch, tmp_path):
    monkeypatch.setattr(index_options, "_path", lambda: tmp_path / "index.sqlite")
    scan(window, folder)

    def use(dialog):
        boxes = {box.text(): box for box in dialog.findChildren(QCheckBox)}
        keep = boxes[tr("reopen_store")]
        assert keep.isChecked()
        clear = next(button for button in dialog.findChildren(QPushButton) if button.text().startswith("Remove kept"))
        assert "(1 " in clear.text()
        clear.click()
        assert not clear.isEnabled() and "(0 " in clear.text()
        keep.setChecked(False)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", use)
    index_options.configure_index(window)
    assert not last_results.enabled(window.settings)
    assert LastResults(last_results.results_folder()).usage() == (0, 0)
