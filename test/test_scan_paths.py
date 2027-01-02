"""Long Windows scan roots, directory listings and child metadata retain the ordinary user-facing path."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from je_file_tree import cli
from je_file_tree.core import scanner
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.scan_paths import read_path, scan_folder_path, windows_read_path
from je_file_tree.core.scanner import EXCLUDED, HIDDEN_OMITTED, ScanOptions, list_folders, scan

_PREFIX = "\\\\?\\"
_LONG = "very-long-folder\\" * 20
_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows filesystem calls")


@pytest.mark.parametrize(("path", "expected"), [
    ("C:\\" + "x" * 244, "C:\\" + "x" * 244),
    ("C:\\" + "x" * 245, _PREFIX + "C:\\" + "x" * 245),
    ("d:\\" + "🐍" * 122, "d:\\" + "🐍" * 122),
    ("d:\\" + "🐍" * 123, _PREFIX + "d:\\" + "🐍" * 123),
    ("d:\\" + "語" * 244, "d:\\" + "語" * 244),
    ("d:\\" + "語" * 245, _PREFIX + "d:\\" + "語" * 245),
    (r"\\build-server\workspace" + "\\" + _LONG, _PREFIX + "UNC\\build-server\\workspace\\" + _LONG),
])
def test_extend_only_long_absolute_names_counted_as_utf16(path, expected):
    assert windows_read_path(path) == expected
    assert windows_read_path(expected) == expected
    assert read_path(path) == (expected if sys.platform == "win32" else path)


@pytest.mark.parametrize("start", ["", "D:", "\\", "\\\\.\\", _PREFIX, _PREFIX + "UNC\\",
                                   "https://", "D:\\..\\", "D:\\.\\", "D:/", "\\\\?\\Volume{0}\\"])
def test_device_relative_and_non_normalized_paths_are_not_reinterpreted(start):
    path = start + _LONG + "item"
    assert windows_read_path(path) == path
    assert scan_folder_path("") == ""


def _ordinary(path: Path) -> Path:
    return Path(str(path).removeprefix(_PREFIX))


@pytest.fixture
def long_tree(tmp_path):
    # Cleanup also uses the extended path on machines with legacy-length Win32 APIs.
    with tempfile.TemporaryDirectory(dir=_PREFIX + str(tmp_path.resolve())) as temporary:
        root = Path(temporary) / "工程"
        root.mkdir()
        parent = root / ("r" * max(1, 220 - len(str(root))))
        parent.mkdir()
        (parent / ("🐍" * 38 + ".txt")).write_bytes(b"12345")
        work = parent / ("build-output-" * 8) / "R&D"
        output = work / "dist"
        output.mkdir(parents=True)
        (work / "pyproject.toml").write_bytes(b"pkg")
        (work / ".hidden").write_bytes(b"abc")
        (work / "file.bin").write_bytes(b"ab" * 80)
        (output / "package.whl").hardlink_to(work / "file.bin")
        yield _ordinary(root), _ordinary(work), _ordinary(output)


def _find(root, name):
    return next(node for node in root.iter_nodes() if node.name == name)


@_WINDOWS
@pytest.mark.parametrize("python_reader", [False, True])
def test_full_tree_deep_root_progress_and_hard_link_accounting(long_tree, python_reader, monkeypatch):
    ordinary, work, output = long_tree
    if python_reader:
        monkeypatch.setattr(scanner.native_scan, "reader", lambda: None)
    options = ScanOptions(file_times=True, count_hard_links=True)
    progress = []
    result = scan(ordinary, options=options, progress=progress.append, progress_interval=0)
    direct = scan(work, options=options)
    assert not direct.errors and not result.errors
    assert coverage_of(result.root).complete and coverage_of(direct.root).complete
    assert result.root.file_count == 5 and result.root.size == 331 and result.root.accounted_size == 171
    assert direct.root.file_count == 4 and direct.root.size == 326 and direct.root.accounted_size == 166
    assert direct.root.path == str(work)
    assert _find(result.root, "package.whl").path == str(output / "package.whl")
    assert direct.root.snapshot == _find(result.root, "R&D").snapshot
    assert all(not node.path.startswith(_PREFIX) for node in result.root.iter_nodes())
    assert progress and all(not event.current.startswith(_PREFIX) for event in progress)
    assert os.path.isdir(scan_folder_path(str(work)))
    assert scan(_PREFIX + str(work), options=options).root.name == _PREFIX + str(work)
    if python_reader:
        assert result.reader == direct.reader == scanner.PYTHON_READER


@_WINDOWS
@pytest.mark.parametrize("options", [ScanOptions(), ScanOptions(exact_windows_allocation=True),
                                      ScanOptions(windows_owners=True)])
def test_exclusions_multiple_roots_and_refresh_keep_the_user_path(long_tree, options):
    ordinary, work, output = long_tree
    combined = scan_roots([work, ordinary, output], options=options)
    assert len(combined.root.children) == 1 and combined.root.size == 331 and not combined.errors
    root = combined.root.children[0]
    replacement, errors = list_folders(root, [(str(work), frozenset())], options)
    assert not errors and replacement[0].name == str(work) and replacement[0].size == 326
    excluded = replace(options, exclude=(str(output),), include_hidden=False)
    separate = scan_roots([ordinary, output], options=excluded)
    assert [child.name for child in separate.root.children] == [str(ordinary), str(output)]
    assert separate.root.size == 328 and not coverage_of(separate.root).complete
    assert _find(separate.root, "dist").error == EXCLUDED
    assert separate.errors == [(str(work / ".hidden"), HIDDEN_OMITTED)]


@_WINDOWS
@pytest.mark.parametrize("options", [ScanOptions(), ScanOptions(exact_windows_allocation=True)])
def test_junction_below_a_long_name_is_never_followed(long_tree, options, tmp_path):
    import _winapi  # noqa: PLC0415 - Windows-only fixture

    ordinary, work, _ = long_tree
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private").write_bytes(b"stay outside")
    junction = work / "outside"
    _winapi.CreateJunction(str(outside), _PREFIX + str(junction))
    result = scan(ordinary, options=options)
    link = _find(result.root, "outside")
    assert result.root.size == 331 and link.is_link and link.is_dir and not link.children
    assert str(junction) == link.path and not any(node.name == "private" for node in result.root.iter_nodes())
    with pytest.raises(NotADirectoryError):
        scan(junction, options=options)


@_WINDOWS
def test_deep_input_cli_snapshot_and_coverage_match_the_recorded_paths(long_tree, tmp_path, capsys):
    _, work, output = long_tree
    target, report = tmp_path / "tree.json", tmp_path / "summary.html"
    code = cli.main(["scan", str(work), "--json", str(target), "--inventory-html", str(report),
                     "--ci-summary", "--inventories"])
    streams = capsys.readouterr()
    assert code == cli.OK and not streams.err
    data = json.loads(streams.out)
    assert data["logical_bytes"] == 326 and data["files"] == 4 and not data["partial"]
    assert data["inventories"]["projects"]["totals"]["bytes"] == 326
    saved = json.loads(target.read_text("utf-8"))["root"]
    assert saved["name"] == str(work) and saved["children"][0]["name"] == output.name
    assert "R&amp;D" not in report.read_text("utf-8")


@_WINDOWS
def test_long_names_reach_the_window_and_drop_validation(qapp, long_tree):
    from je_file_tree.gui.folder_validation import FolderWorker  # noqa: PLC0415
    from je_file_tree.gui.scan_worker import ScanWorker, wait_for  # noqa: PLC0415

    _, work, _ = long_tree
    accepted, failed = [], []
    drops = FolderWorker((str(work / "missing"), str(work)), qapp)
    drops.checked.connect(accepted.append)
    drops.start()
    wait_for(drops)
    qapp.processEvents()
    assert accepted == [str(work)]
    worker = ScanWorker(str(work), ScanOptions())
    results = []
    worker.failed.connect(failed.append)
    worker.succeeded.connect(results.append)
    worker.start()
    wait_for(worker)
    qapp.processEvents()
    assert not failed and len(results) == 1
    assert results[0].result.root.path == str(work) and results[0].result.root.size == 326
