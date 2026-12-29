"""Shared selection for a bounded preview and the corresponding complete CSV."""

import csv
import gc
import threading
import weakref
from itertools import chain

import pytest

from je_file_tree.core import change_report, export
from je_file_tree.core.change_report import ChangeFilter, ChangeReport, collect_changes
from je_file_tree.core.compare import ComparisonCancelledError, FolderChange
from je_file_tree.core.node import Node


def test_matching_preserves_input_order_and_missing_sides_without_ranking():
    empty = FolderChange("Straße/empty", None, None, 0)
    big = FolderChange("STRASSE/big", None, None, 5)
    rows = [empty, FolderChange("Straße/tiny", None, 0, 1), big, FolderChange("else", None, None, 2)]
    filters = ChangeFilter(kind="added", path_contains="strasse/")
    assert list(filters.matching(iter(rows))) == [empty, big]
    assert list(ChangeFilter("growth", 5).matching(rows)) == [big]
    assert collect_changes(rows, limit=1, filters=filters) == ChangeReport(2, (big,))


def test_matching_honours_cancellation_before_input_and_at_the_end():
    cancel = threading.Event()

    def rows():
        yield FolderChange("x", None, 1, 2)
        cancel.set()

    with pytest.raises(ComparisonCancelledError):
        list(ChangeFilter("removed").matching(rows(), cancel=cancel))
    unread = iter([FolderChange("x", None, 1, 2)])
    with pytest.raises(ComparisonCancelledError):
        next(ChangeFilter().matching(unread, cancel=cancel))
    assert next(unread).path == "x"


def test_paused_matching_stops_before_consuming_another_row():
    cancel = threading.Event()
    source = iter([FolderChange("a", None, 0, 1), FolderChange("b", None, 0, 1)])
    matches = ChangeFilter().matching(source, cancel=cancel)
    assert next(matches).path == "a"
    cancel.set()
    with pytest.raises(ComparisonCancelledError):
        next(matches)
    assert next(source).path == "b"


def test_filter_reaches_past_a_thousand_larger_changes_and_counts_all_matches():
    larger = (FolderChange(str(index), None, 0, 100) for index in range(1001))
    last = FolderChange("data/last", None, 5, None)
    rows = chain(larger, (FolderChange("Data/first", None, 3, None), last))
    filters = ChangeFilter(kind="shrink", path_contains="DATA/", min_change=3)
    assert collect_changes(rows, limit=1, filters=filters) == ChangeReport(2, (last,))


def test_invalid_query_cannot_be_mistaken_for_all_changes():
    with pytest.raises(ValueError):
        ChangeFilter(kind="unknown")
    with pytest.raises(ValueError):
        ChangeFilter(min_change=-1)
    with pytest.raises(ValueError):
        collect_changes([], limit=0)


@pytest.mark.parametrize("threshold", [0, 5, 8, 9])
def test_csv_merges_matches_in_global_order_and_limits_only_the_preview(tmp_path, monkeypatch, threshold):
    monkeypatch.setattr(change_report, "_RUN_SIZE", 2)
    first = FolderChange("Data/a", None, None, 5)
    second = FolderChange("Data/a", None, 0, 5)
    upper = FolderChange("Data/A", None, 2, 7)
    removed = FolderChange("data/b", None, 5, None)
    largest = FolderChange("=Data/large", None, 8, 0)
    empty = FolderChange("Data/empty", None, None, 0)
    rows = [first, empty, removed, FolderChange("other", None, None, 99), upper, second, largest]
    expected = tuple(row for row in (largest, upper, first, second, removed, empty) if abs(row.change) >= threshold)
    filters = ChangeFilter(min_change=threshold, path_contains="DATA/")
    reference = tmp_path / "reference.csv"
    target = tmp_path / "changes.csv"
    collect_changes(rows, limit=3, filters=filters, csv=reference)
    report = collect_changes(iter(rows), limit=3, filters=filters, csv=target, cancel=threading.Event())
    assert report == ChangeReport(len(expected), expected[:3])
    assert target.read_bytes() == reference.read_bytes()


def test_csv_releases_nodes_outside_the_preview_while_reading_later_batches(tmp_path, monkeypatch):
    monkeypatch.setattr(change_report, "_RUN_SIZE", 3)
    size = 2**70 + 1
    node = Node("same", True)
    first = FolderChange("same", node, None, size)
    biggest = FolderChange("big", Node("big", True), 0, size + 1)

    class TrackedNode(Node):
        pass

    def rows():
        small = TrackedNode("small", True)
        reference = weakref.ref(small)
        yield FolderChange('=a,"b"', small, size, 0)
        del small
        yield first
        yield FolderChange("z", None, 0, size)
        yield FolderChange("same", None, 0, size)
        gc.collect()
        assert reference() is None
        yield FolderChange("empty", None, 0, None)
        yield biggest

    target = tmp_path / "changes.csv"
    report = collect_changes(rows(), limit=2, csv=target, cancel=threading.Event())
    assert report.count == 6 and len(report.rows) == 2
    assert report.rows[0] is biggest and report.rows[1] is first and report.rows[1].node is node
    with target.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.reader(stream)) == [
            ["path", "before_bytes", "after_bytes", "change_bytes"],
            ["big", "0", str(size + 1), str(size + 1)],
            ["same", "", str(size), str(size)],
            ["same", "0", str(size), str(size)],
            ["z", "0", str(size), str(size)],
            ['\'=a,"b"', str(size), "0", str(-size)],
            ["empty", "0", "", "0"],
        ]


def test_cancelled_before_work_does_not_read_rows_or_open_an_export(tmp_path):
    cancel = threading.Event()
    cancel.set()

    def rows():
        pytest.fail("a cancelled request consumed the source")
        yield

    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows(), limit=1, cancel=cancel)
    with pytest.raises(InterruptedError):
        export.export_changes_csv(rows(), tmp_path / "missing" / "changes.csv", cancel=cancel)


@pytest.mark.parametrize("write", [False, True])
def test_cancel_during_selection_stops_even_if_every_change_is_filtered_out(tmp_path, write):
    cancel = threading.Event()

    def rows():
        yield FolderChange("a", None, 0, 2)
        cancel.set()
        yield FolderChange("b", None, 0, 3)
        pytest.fail("kept reading after cancellation")

    target = tmp_path / "changes.csv"
    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows(), limit=1, filters=ChangeFilter(kind="removed"),
                        csv=target if write else None, cancel=cancel)
    assert not target.exists()


@pytest.mark.parametrize("run_size", [1, 2])
def test_cancel_at_end_of_input_stops_before_starting_csv(tmp_path, monkeypatch, run_size):
    monkeypatch.setattr(change_report, "_RUN_SIZE", run_size)
    cancel = threading.Event()

    def rows():
        yield FolderChange("a", None, 0, 2)
        cancel.set()

    def unexpected_export(*args, **kwargs):
        pytest.fail("started a cancelled export")

    monkeypatch.setattr(export.tempfile, "mkstemp", unexpected_export)
    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows(), limit=1, csv=tmp_path / "changes.csv", cancel=cancel)
    assert not list(tmp_path.iterdir())


def test_cancel_during_sort_stops_before_reading_the_next_run(tmp_path, monkeypatch):
    cancel = threading.Event()
    order = change_report._magnitude_order

    def rows():
        yield FolderChange("a", None, 0, 2)
        yield FolderChange("b", None, 0, 1)
        pytest.fail("read beyond the cancelled run")

    def stop(row):
        cancel.set()
        return order(row)

    monkeypatch.setattr(change_report, "_RUN_SIZE", 2)
    monkeypatch.setattr(change_report, "_magnitude_order", stop)
    target = tmp_path / "changes.csv"
    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows(), limit=1, csv=target, cancel=cancel)
    assert not target.exists()


def test_unrelated_csv_interruption_propagates(tmp_path, monkeypatch):
    def interrupt(*args, **kwargs):
        raise InterruptedError("unrelated I/O")

    target = tmp_path / "changes.csv"
    target.write_bytes(b"previous")
    monkeypatch.setattr(export.os, "replace", interrupt)
    with pytest.raises(InterruptedError, match="unrelated I/O"):
        collect_changes([], limit=1, csv=target, cancel=threading.Event())
    assert target.read_bytes() == b"previous" and not list(tmp_path.glob(".file-tree-*.tmp"))


def test_stop_after_atomic_csv_replacement_returns_success(tmp_path, monkeypatch):
    cancel = threading.Event()
    replace = export.os.replace

    def stop_after_write(source, destination):
        replace(source, destination)
        cancel.set()

    monkeypatch.setattr(export.os, "replace", stop_after_write)
    row = FolderChange("a", None, 0, 2)
    target = tmp_path / "changes.csv"
    assert collect_changes([row], limit=1, csv=target, cancel=cancel) == ChangeReport(1, (row,))
    assert cancel.is_set() and target.read_bytes().endswith(b"a,0,2,2\r\n")


def test_cancel_during_csv_stops_formatting_and_preserves_previous_target(tmp_path, monkeypatch):
    monkeypatch.setattr(change_report, "_RUN_SIZE", 2)
    cancel = threading.Event()
    target = tmp_path / "changes.csv"
    target.write_bytes(b"previous")
    rows = (FolderChange(name, None, 0, 1) for name in ("a", "b", "c"))

    def interrupt(path):
        if cancel.is_set():
            pytest.fail("kept formatting after cancellation")
        if path == "b":
            cancel.set()
        return path

    monkeypatch.setattr(export, "spreadsheet_text", interrupt)
    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows, limit=1, csv=target, cancel=cancel)
    assert target.read_bytes() == b"previous"
    assert not list(tmp_path.glob(".file-tree-*.tmp"))
