"""Folder name overlap is review-only, even after explicit per-file verification."""

import threading

import pytest
from PySide6.QtCore import Qt

from conftest import make_tree
from je_file_tree.core import similar_folders
from je_file_tree.core.duplicates import DuplicateSearchCancelledError
from je_file_tree.core.duplicates_compare import ComparisonScope
from je_file_tree.core.scanner import scan
from je_file_tree.gui import live_compare
from je_file_tree.gui.duplicates_panel import DuplicatesPanel
from test_duplicate_expansion import _search
from test_dupe_next import assert_review_only
from test_live_compare_gui import _result_shown


def _sample(tmp_path):
    base = {"a": b"1", "b": b"2", "c": b"3", "d": b"4"}
    make_tree(tmp_path, {"one": base, "two": {**base, "a": b"x", "extra": b"5"},
                         "three": {**base, "a": b"y", "other": b"6", "last": b"7"},
                         "single": {"a": b"1"}})
    return scan(tmp_path).root


def test_name_overlap_is_symmetric_bounded_and_cancellable(tmp_path, monkeypatch):
    root = _sample(tmp_path)
    stop = threading.Event()
    result = similar_folders.find_similar_folders(root, ComparisonScope(), stop)
    pair, = result.folders
    assert {node.name for node in pair.folders} == {"one", "two"}
    assert pair.overlap == (4, 5)
    assert not result.groups and not result.extra
    assert not similar_folders.find_similar_folders(root, ComparisonScope("different_folders"), stop).folders
    monkeypatch.setattr(similar_folders, "MAX_LOOKUPS", 1)
    assert similar_folders.find_similar_folders(root, ComparisonScope(), stop).folders_limited
    stop.set()
    with pytest.raises(DuplicateSearchCancelledError):
        similar_folders.find_similar_folders(root, ComparisonScope(), stop)


def test_folder_pair_opens_captured_differences_and_verifies_bytes(tmp_path, qapp, monkeypatch):
    panel = DuplicatesPanel()
    panel.set_root(_sample(tmp_path))
    shown = []

    def inspect(dialog):
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        _result_shown(qapp, dialog)
        rows = {row.relative: row.state for row in dialog.model.rows()}
        assert rows["extra"] in ("only_left", "only_right")
        assert "identical" not in rows.values()
        dialog.view.selectAll()
        dialog.hash_selected()
        _result_shown(qapp, dialog)
        verified = {row.relative: row.state for row in dialog.model.rows()}
        assert verified["a"] == "different_bytes" and verified["b"] == "identical"
        shown.append(True)
        panel.prune()
        assert not dialog.isVisible()

    monkeypatch.setattr(live_compare, "scan", lambda *_a, **_kw: pytest.fail("Unexpected new scan"))
    monkeypatch.setattr(live_compare.LiveCompareDialog, "exec", inspect)
    try:
        _search(panel, "near_folders", qapp)
        assert panel.folder_matches.count() == 1
        item = panel.folder_matches.item(0)
        assert "80%" in item.text()
        assert panel.actions.isHidden() and panel.min_size.isHidden() and panel._size_label.isHidden()
        panel.folder_matches.setCurrentItem(item)
        assert panel.folder_compare.isEnabled()
        panel.folder_compare.click()
        assert shown and not panel.folder_matches.count()
        assert_review_only(panel)
    finally:
        panel.stop(wait=True)
        panel.close()


def test_filename_budget_and_unavailable_entries(tmp_path, monkeypatch):
    root = _sample(tmp_path)
    monkeypatch.setattr(similar_folders, "_MAX_NAMES", 2)
    result = similar_folders.find_similar_folders(root, ComparisonScope(), threading.Event())
    assert result.folders_limited and not result.folders
    monkeypatch.setattr(similar_folders, "_MAX_NAMES", 100)
    one = next(folder for folder in root.children if folder.name == "one")
    one.children[0].error = "inaccessible"
    result = similar_folders.find_similar_folders(root, ComparisonScope(), threading.Event())
    assert not result.folders and not result.folders_limited
