"""Discard unfinished work, stream file candidates, and carry complete text overlaps across reads."""

from __future__ import annotations

import io
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_duplicates import copies as copies  # noqa: PLC0414 - full and split files
from je_file_tree.core import content_search, duplicates
from je_file_tree.core.content_search import search_contents
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.search import Query, file_candidates, file_result, matching_files, search


@pytest.mark.parametrize(("needle", "stored"), [
    ("0123456789", "0123456789"),
    ("測試跨區塊搜尋", "測試跨區塊搜尋"),
    ("Übergröße und Schloß", "ÜBERGRÖSSE UND SCHLOSS"),
    ("a", "A"),
])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-8-sig"])
def test_casefolded_needles_longer_than_the_first_read_survive_multiple_blocks(
        monkeypatch, needle, stored, encoding):
    monkeypatch.setattr(content_search, "_HEAD", 7)
    monkeypatch.setattr(content_search, "_CHUNK", 3)
    wanted = content_search._Wanted(needle)
    for gap in range(9):
        data = ("." * gap + stored).encode(encoding)
        inside = content_search._look_in(io.BytesIO(data), wanted, len(data), threading.Event())
        assert inside == content_search.FOUND
        if len(needle) > 1:
            short = content_search._look_in(io.BytesIO(data), wanted, len(data) - 1, threading.Event())
            assert short == content_search.SHORTENED


@pytest.mark.parametrize("limit", [-1, True, 4.2])
def test_reject_unbounded_reads_before_fetching_inputs(limit):
    def no_files():
        pytest.fail("Must not consume any file")
        yield

    with pytest.raises(ValueError, match="byte limit"):
        search_contents(no_files(), "text", byte_limit=limit)


def test_both_content_modes_report_all_matches_without_sorting_or_reopening(tmp_path):
    for i in range(160):
        (tmp_path / f"{i}.log").write_bytes(b"prefix" * (i % 5))
    files = scan(tmp_path).root.children
    seen = []
    full = search_contents(files, "prefix")
    totals = search_contents(iter(files), "PREFIX", progress=seen.append, capture=False)
    assert full.count == len(full.files) == totals.count == 128 and not totals.files
    assert full.size == sum(node.size for node in full.files) == totals.size
    assert totals.read == full.read == 160 and not totals.shortened
    assert seen == sorted(seen) and seen[-1] == len(files)


def test_bounded_content_queue_consumes_only_the_first_window_on_stop(monkeypatch):
    cancel = threading.Event()
    fetched = submitted = 0
    limit = content_search._WORKERS * 4
    submit = ThreadPoolExecutor.submit

    def candidates():
        nonlocal fetched
        for i in range(100_000):
            assert not cancel.is_set()
            fetched += 1
            assert fetched <= limit * content_search._BATCH
            yield Node(str(i), False, size=3)

    def track(pool, fn, *args, **kwargs):
        nonlocal submitted
        submitted += 1
        return submit(pool, fn, *args, **kwargs)

    monkeypatch.setattr(ThreadPoolExecutor, "submit", track)
    monkeypatch.setattr(content_search, "_look", lambda *_: content_search.FOUND)
    assert search_contents(candidates(), "needle", cancel=cancel, progress=lambda _n: cancel.set()) is None
    assert 0 < submitted <= limit and fetched == submitted * content_search._BATCH


def test_preparing_contents_keeps_stable_ties_full_rows_and_reuses_the_fresh_list():
    first, second = Node("a", False, 8), Node("b", False, 8)
    small = Node("c", False, 2)
    files = [first, small, second]
    cancel = threading.Event()
    result = file_result(files, 2, cancel)
    assert result.matches == [first, second] and result.count == 3 and result.size == 18
    assert result.rows.nodes is files and result.rows.included == b"\1\1\1"
    replacement = Node("c", False, 2)
    current = [second, replacement, first, Node("d", False, 400)]
    follow = file_result(files, 1, cancel, within=current)
    assert follow.matches == [second] and follow.count == 2 and follow.size == 16
    assert follow.rows.nodes == [second, first] and follow.rows.included == b"\1\1"
    assert result.rows.nodes == [first, small, second]
    assert not file_result(files, 0, cancel, within=[]).count


def test_file_candidates_can_be_cancelled_inside_one_wide_folder():
    nodes = [Node(str(i), False) for i in range(30_000)]
    cancel = threading.Event()
    regular = file_candidates([Node("folder", True), Node("link", False, is_link=True), *nodes], cancel)
    assert next(regular) is nodes[0]
    cancel.set()
    assert len(list(regular)) < 512
    assert file_result(nodes, 50, cancel) is None


def test_cancelling_the_ranking_never_publishes_partial_rows(monkeypatch):
    import je_file_tree.core.search as module
    cancel = threading.Event()
    files = [Node(str(n), False, n) for n in range(30_000)]
    ranked = []

    def stop(node):
        ranked.append(node)
        cancel.set()
        return node.size

    monkeypatch.setattr(module, "_size", stop)
    assert file_result(files, 10, cancel) is None
    assert 1 <= len(ranked) < 512


def test_pre_cancelled_search_does_not_pull_lazy_inputs():
    cancel = threading.Event()
    cancel.set()

    def none():
        pytest.fail("Cancelled input was pulled")
        yield

    assert search_contents(none(), "needle", cancel=cancel) is None


@pytest.mark.parametrize("query", [
    Query("*"), Query("*.txt"), Query(exclude="backup"), Query(min_depth=2),
    Query("*.bin", min_size=1), Query(kind="folders"), Query(text="ext:txt"),
])
def test_stream_and_zero_limit_preserve_nested_contributions_order_and_global_ranking(query, copies):
    root = scan(copies).root
    captured = search(root, query, 99, capture=True)
    rows = captured.rows.nodes
    assert list(matching_files(root, query)) == [n for n in rows if not n.is_dir and not n.is_link]
    assert sum(n.size for n, counts in zip(rows, captured.rows.included, strict=True) if counts) == captured.size
    for limit in (0, 1, 2, 99):
        result = search(root, query, limit)
        assert result.rows is None and result.matches == captured.matches[:limit]
        assert (result.size, result.count) == (captured.size, captured.count)
    all_rows = search(root, query, 0, capture=True)
    assert all_rows.rows.nodes == rows and not all_rows.matches


def test_duplicate_totals_match_full_read_and_abort_on_cancellation(copies):
    root = scan(copies).root
    expected = duplicates.find_duplicates(root, min_size=1, workers=1)
    for workers in (1, 4):
        totals = duplicates.summarise_duplicates(root, min_size=1, workers=workers)
        assert totals.groups == len(expected.groups) and totals.extra == expected.extra
        assert totals.copies == sum(len(group.files) for group in expected.groups)
        assert totals.skipped == 0
    stopped = threading.Event()
    stopped.set()
    with pytest.raises(duplicates.DuplicateSearchCancelledError):
        duplicates.summarise_duplicates(root, cancel=stopped)
