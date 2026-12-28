"""Shared selection for a bounded preview and the corresponding complete CSV."""

import threading
from itertools import chain

import pytest

from je_file_tree.core import export
from je_file_tree.core.change_report import ChangeFilter, ChangeReport, collect_changes
from je_file_tree.core.compare import ComparisonCancelledError, FolderChange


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


def test_cancel_at_end_of_input_stops_before_starting_csv(tmp_path, monkeypatch):
    cancel = threading.Event()

    def rows():
        yield FolderChange("a", None, 0, 2)
        cancel.set()

    def unexpected_export(*args, **kwargs):
        pytest.fail("started a cancelled export")

    monkeypatch.setattr(export, "export_changes_csv", unexpected_export)
    with pytest.raises(ComparisonCancelledError):
        collect_changes(rows(), limit=1, csv=tmp_path / "changes.csv", cancel=cancel)


def test_cancel_during_csv_stops_formatting_and_preserves_previous_target(tmp_path, monkeypatch):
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
