"""A complete search export must agree with the completed query, including nested matches."""

import csv
import threading

import pytest
from PySide6.QtWidgets import QFileDialog, QTableView

from conftest import make_tree
from je_file_tree.core import search_export
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import scan
from je_file_tree.core.search import MatchRows, Query, SearchResult, search
from je_file_tree.core.search_export import export_matches
from je_file_tree.gui import scan_worker
from je_file_tree.gui.search_panel import SearchPanel
from je_file_tree.gui.tables import LargestFilesModel
from test_gui import _wait


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_csv_preserves_all_filtered_matches_and_disjoint_totals(tmp_path):
    make_tree(tmp_path, {"keep": {"a": b"xx", "nested": {"b": b"xxx"}}, "skip": {"c": b"x"}})
    root = scan(tmp_path).root
    result = search(root, Query(text="*", exclude="skip"), limit=1, capture=True)
    path = tmp_path / "all.csv"
    assert export_matches(result, path, threading.Event()) == result.count == 4
    rows = _rows(path)
    assert len(result.matches) == 1 and len(rows) == 4
    assert sum(int(row["counted_bytes"]) for row in rows) == result.size == 5
    assert sum(int(row["size_bytes"]) for row in rows) == 13
    assert not any("skip" in row["path"].split("/")[-1] for row in rows)
    assert {row["kind"] for row in rows} == {"file", "folder"}


def test_csv_preserves_sibling_paths_across_folders_and_absolute_names(tmp_path):
    first = Node("photos", True, parent=Node("one", True))
    second = Node("photos", True, parent=Node("two", True))
    names = ("a", "b", "c", "/rooted", "d", "e", r"D:\other", "f", "g", r"\rooted", "h", "i")
    nodes = [Node(name, False, parent=first) for name in names]
    nodes.extend(Node(name, False, parent=second) for name in ("a", "b", "c", ""))
    nodes.extend([Node("detached", False), Node("", True)])
    result = SearchResult([], len(nodes), 0, MatchRows(nodes, bytearray([1]) * len(nodes)))
    target = tmp_path / "paths.csv"
    assert export_matches(result, target, threading.Event()) == len(nodes)
    assert [row["path"] for row in _rows(target)] == [node.path or node.name for node in nodes]


def test_export_refuses_partial_or_changed_results_and_escapes_cells(tmp_path):
    node = Node("=formula", False, size=12)
    root = Node("root", True, children=[node])
    path = tmp_path / "existing.csv"
    cancel = threading.Event()
    result = search(root, "*", capture=True)
    assert export_matches(result, path, cancel) == 1
    assert _rows(path)[0]["path"].startswith("'=")
    prior = path.read_bytes()
    with pytest.raises(ValueError):
        export_matches(search(root, "*"), path, cancel)
    node.size += 1
    with pytest.raises(ValueError):
        export_matches(result, path, cancel)
    cancel.set()
    with pytest.raises(InterruptedError):
        export_matches(result, path, cancel)
    assert path.read_bytes() == prior
    assert not list(tmp_path.glob(".file-tree-*"))


def test_panel_exports_beyond_visible_limit_and_invalidates_picker(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(scan_worker, "LARGEST_FILES_LIMIT", 2)
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(Node("root", True, children=[Node(f"{n}.txt", False, size=n) for n in range(10)]))
    target = tmp_path / "all.csv"
    try:
        panel.box.setText("ext:txt size:>=3")
        panel.rerun()
        _wait(qapp, lambda: not panel.busy)
        assert panel.model.rowCount() == 2 and panel.export_all.isEnabled()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
        panel.export_all.click()
        _wait(qapp, lambda: not panel.export_all.running)
        assert len(_rows(target)) == 7
        assert sum(int(row["counted_bytes"]) for row in _rows(target)) == 42

        def edit_while_choosing(*_args):
            panel.box.setText("ext:jpg")
            return str(tmp_path / "stale.csv"), ""

        monkeypatch.setattr(QFileDialog, "getSaveFileName", edit_while_choosing)
        panel.export_all.click()
        assert not panel.export_all.isEnabled() and not panel.export_all.running
        assert not (tmp_path / "stale.csv").exists()
    finally:
        panel.stop(wait=True)
        panel.close()


@pytest.mark.parametrize("edit", [False, True])
def test_stopping_mid_export_keeps_prior_csv(qapp, tmp_path, monkeypatch, edit):
    panel = SearchPanel(QTableView(), LargestFilesModel())
    panel.set_root(Node("root", True, children=[Node(f"{n}.txt", False, size=n) for n in range(10)]))
    target = tmp_path / "kept.csv"
    target.write_bytes(b"prior")
    writing, resume = threading.Event(), threading.Event()
    rows = search_export._rows

    def delayed(*args):
        for row in rows(*args):
            yield row
            writing.set()
            resume.wait(5)

    monkeypatch.setattr(search_export, "_rows", delayed)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(target), ""))
    try:
        panel.box.setText("ext:txt")
        panel.rerun()
        _wait(qapp, lambda: not panel.busy)
        panel.export_all.click()
        _wait(qapp, writing.is_set)
        if edit:
            panel.box.setText("ext:jpg")
        else:
            panel.export_all.click()
        resume.set()
        _wait(qapp, lambda: not panel.export_all.running)
        assert target.read_bytes() == b"prior"
        assert not list(tmp_path.glob(".file-tree-*"))
        assert panel.export_all.note.isHidden() == edit
        assert panel.export_all.isEnabled() != edit
    finally:
        resume.set()
        panel.stop(wait=True)
        panel.close()


def test_late_stop_after_last_row_preserves_destination(tmp_path, monkeypatch):
    root = Node("root", True, children=[Node("entry", False, size=1)])
    result = search(root, "*", capture=True)
    target = tmp_path / "late.csv"
    target.write_bytes(b"prior")
    rows = search_export._rows

    def stop_after_iteration(result, cancel):
        yield from rows(result, cancel)
        cancel.set()

    monkeypatch.setattr(search_export, "_rows", stop_after_iteration)
    with pytest.raises(InterruptedError):
        export_matches(result, target, threading.Event())
    assert target.read_bytes() == b"prior"
