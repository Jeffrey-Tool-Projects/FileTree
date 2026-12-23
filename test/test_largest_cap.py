"""The largest-files list says it holds only the largest files and hands its filter to Search."""

from je_file_tree.core.scanner import scan
from je_file_tree.gui import results_lists
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.results_view import LARGEST_TAB, SEARCH_TAB
from je_file_tree.gui.scan_worker import analyse

from test_gui import _wait
from test_gui import window as window  # noqa: PLC0414 - shared fixture


def _show(window, tmp_path, names):
    for size, name in enumerate(names, 1):
        (tmp_path / name).write_bytes(b"x" * size)
    window.results.show_outcome(analyse(scan(tmp_path)))
    window.results.tabs.setCurrentIndex(LARGEST_TAB)
    return window.results


def test_a_capped_list_says_so_and_offers_the_whole_scan(window, tmp_path, monkeypatch, qapp):
    monkeypatch.setattr(results_lists, "LARGEST_FILES_LIMIT", 2)
    results = _show(window, tmp_path, ("a.txt", "b.txt", "c.txt"))
    assert results._largest_filter.placeholderText() == tr("largest_filter_capped", count="2")
    assert results._largest_search.isHidden(), "nothing typed: nothing to carry over"
    results._largest_filter.setText("zzz")
    assert not results._largest_search.isHidden()
    assert results._largest_empty_text() == tr("largest_none_capped", count="2")
    results._largest_search.click()
    assert results.tabs.currentIndex() == SEARCH_TAB and results.search.box.text() == "zzz"
    _wait(qapp, lambda: not results.search.busy)


def test_a_complete_list_keeps_the_plain_wording(window, tmp_path):
    results = _show(window, tmp_path, ("a.txt", "b.txt"))
    assert results._largest_filter.placeholderText() == tr("largest_filter")
    results._largest_filter.setText("zzz")
    assert results._largest_empty_text() == tr("search_none")
