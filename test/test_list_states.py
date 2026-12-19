"""Each result list tells reading, a stopped scan and an empty one apart."""

from je_file_tree.core.scanner import scan
from je_file_tree.gui.i18n import tr
from je_file_tree.gui.scan_worker import analyse

from test_gui import window as window  # noqa: PLC0414 - shared fixture


def test_lists_say_reading_stopped_or_empty(window, tmp_path):
    results = window.results
    assert results._list_empty_text("types_none") == "" and results._problems_empty_text() == "", "no scan yet"
    results.show_outcome(analyse(scan(tmp_path)))
    assert results._list_empty_text("types_none") == tr("types_none")
    assert results._problems_empty_text() == tr("problems_none")
    results._focus_worker = object()  # a focused list waits for its worker
    try:
        assert results._largest_empty_text() == tr("list_reading")
        assert results._list_empty_text("types_none") == tr("list_reading")
    finally:
        results._focus_worker = None
    results.show_outcome(analyse(scan(tmp_path), partial=True))
    assert results._list_empty_text("largest_none") == tr("list_partial_none")
    assert results._largest_empty_text() == tr("list_partial_none")
    assert results._problems_empty_text() == tr("problems_partial")


def test_an_empty_scan_shows_its_sentence_over_the_type_list(window, tmp_path, qapp):
    results = window.results
    results.show_outcome(analyse(scan(tmp_path)))
    qapp.processEvents()
    hints = {hint.parent(): hint for hint in results._empty_hints}
    assert hints[results.types_table].label.text() == tr("types_none")
    assert results.age_table.model().rowCount() == 5, "every age row is listed, even at zero: no sentence"


def test_problems_and_file_types_filter_like_largest_files(window, tmp_path, qapp):
    (tmp_path / "a.txt").write_bytes(b"x")
    (tmp_path / "b.jpg").write_bytes(b"xx")
    result = scan(tmp_path)
    result.errors[:] = [(str(tmp_path / "locked"), "denied"), (str(tmp_path / "other"), "denied")]
    results = window.results
    results.show_outcome(analyse(result))
    assert results._problems_filter.placeholderText() == tr("problems_filter")
    results._problems_filter.setText("locked")
    assert results.problems_table.model().rowCount() == 1
    results._problems_filter.setText("nothing-like-this")
    assert results._problems_empty_text() == tr("search_none")
    before = results.types_table.model().rowCount()
    results._types_filter.setText("jpg")
    assert 0 < results.types_table.model().rowCount() < before
    results._types_filter.setText("nothing-like-this")
    assert results.types_table.model().rowCount() == 0 and results._types_empty_text() == tr("search_none")
