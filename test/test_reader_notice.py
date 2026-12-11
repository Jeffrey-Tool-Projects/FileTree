"""A scan says how it read its folders, and the window says why when it had to use the slow Python reader."""

import sys
from pathlib import Path

import pytest

from test_gui import window as window  # noqa: PLC0414 - shared pytest fixture
from je_file_tree.core import native_scan
from je_file_tree.core.multi_scan import _note_reader
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import NATIVE_READER, PYTHON_READER, SLOW_OPTIONS, ScanResult, scan
from je_file_tree.gui import i18n
from je_file_tree.gui.main_window import MainWindow
from je_file_tree.gui.scan_worker import analyse

@pytest.mark.skipif(sys.platform == "win32", reason="other systems have only the Python reader")
def test_other_systems_record_no_reason(sample_tree: Path):
    result = scan(sample_tree)
    assert (result.reader, result.slow_reason) == (PYTHON_READER, "")


def test_the_window_explains_a_slow_scan_and_says_nothing_otherwise(window: MainWindow, sample_tree: Path) -> None:
    results = window.results
    tree = scan(sample_tree)
    slow = ScanResult(tree.root, tree.errors, tree.elapsed, reader=PYTHON_READER,
                      slow_reason=native_scan.INCOMPATIBLE, slow_detail="Python 3.13: wrong version")
    results.show_outcome(analyse(slow))
    notice = results.reader_notice
    assert not notice.isHidden()
    assert "Python 3.13: wrong version" in notice.text()
    assert notice.text().startswith(i18n.tr("reader_slow", why="").strip())
    results.begin_scan()
    assert notice.isHidden()
    fast = ScanResult(tree.root, tree.errors, tree.elapsed, reader=NATIVE_READER)
    results.show_outcome(analyse(fast))
    assert notice.isHidden()


@pytest.mark.parametrize("reason", [native_scan.MISSING, native_scan.REFUSED, native_scan.DISABLED, SLOW_OPTIONS,
                                    "layout", "volume"])
def test_every_reason_has_its_own_sentence(window: MainWindow, sample_tree: Path, reason: str) -> None:
    tree = scan(sample_tree)
    window.results.show_outcome(analyse(ScanResult(tree.root, reader=PYTHON_READER, slow_reason=reason)))
    assert i18n.tr(f"reader_slow_{reason}") in window.results.reader_notice.text()


def test_scanning_all_drives_reports_the_first_drive_read_slowly():
    combined = ScanResult(Node("", True, children=[]))
    _note_reader(combined, ScanResult(Node("C:\\", True), reader=NATIVE_READER))
    assert (combined.reader, combined.slow_reason) == (NATIVE_READER, "")
    _note_reader(combined, ScanResult(Node("D:\\", True), reader=PYTHON_READER, slow_reason="volume"))
    _note_reader(combined, ScanResult(Node("E:\\", True), reader=PYTHON_READER, slow_reason="missing"))
    _note_reader(combined, ScanResult(Node("F:\\", True), reader=NATIVE_READER))
    assert (combined.reader, combined.slow_reason) == (PYTHON_READER, "volume")
