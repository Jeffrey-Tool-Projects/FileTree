"""A live selection can reorder discovered folders but cannot add work or change paths."""

from pathlib import Path
import threading

import pytest

from je_file_tree.core import scanner
from je_file_tree.core.node import Node
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.scanner import ScanOptions, scan
from test_gui import _wait, window as window  # noqa: PLC0414


def _tree(root):
    for name in ("alpha", "beta", "gamma", "ignored"):
        folder = root / name
        folder.mkdir()
        (folder / "item").write_bytes(b"x")


@pytest.mark.parametrize("choice", ["first", "excluded", "stale", "none"])
@pytest.mark.parametrize("multiple", [False, True])
def test_priority_only_reorders_pending_siblings(tmp_path, monkeypatch, choice, multiple):
    _tree(tmp_path)
    focus = scanner.ScanFocus()
    expected, order = [], []
    read = scanner._read_folder

    def observe(folder, path, *args, **options):
        result = read(folder, path, *args, **options)
        if path == str(tmp_path):
            expected.extend(reversed([node for node, _ in result.subfolders]))
            if choice == "first":
                focus.folder = expected.pop()
                expected.insert(0, focus.folder)
            elif choice == "excluded":
                focus.folder = next(n for n in folder.children if n.name == "ignored")
            elif choice == "stale":
                focus.folder = Node(expected[-1].name, True, parent=folder)
        else:
            order.append(folder)
        return result

    monkeypatch.setattr(scanner, "_read_folder", observe)
    options = ScanOptions(workers=1, exclude=("ignored",))
    result = (scan_roots([tmp_path], options=options, focus=focus) if multiple else
              scan(tmp_path, options=options, focus=focus))
    assert order == expected and len(order) == 3
    assert result.root.file_count == result.root.size == 3


def test_tree_selection_promotes_next_pending_folder(window, qapp, tmp_path, monkeypatch):
    _tree(tmp_path)
    window.settings.setValue("scan_workers", 1)
    read = scanner._read_folder
    held, release = threading.Event(), threading.Event()
    queued, order = [], []

    def observe(folder, path, *args, **options):
        if path != str(tmp_path):
            order.append(Path(path).name)
            held.set()
            assert release.wait(10)
        result = read(folder, path, *args, **options)
        if path == str(tmp_path):
            queued.extend(node for node, _ in result.subfolders)
        return result

    monkeypatch.setattr(scanner, "_read_folder", observe)
    window.start_scan(str(tmp_path))
    try:
        _wait(qapp, lambda: held.is_set() and window.results.tree_model.live)
        window.results.refresh_live()
        window.results.select_node(queued[0])
        assert window.results.selected_node() is queued[0]
    finally:
        release.set()
    _wait(qapp, lambda: window.results.outcome is not None)
    assert order[1] == queued[0].name
    assert sorted(order) == ["alpha", "beta", "gamma", "ignored"]
