"""The native folder reader records exactly what the Python scanner records, or is not used."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import je_file_tree
from test_shared_values import CHOICES, check_equal_values_are_shared, compare_shared_and_unshared
from test_shared_values import repeated as repeated  # noqa: PLC0414 - shared fixture
from je_file_tree.core import native_scan, scanner
from je_file_tree.core.node import Node
from je_file_tree.core.scanner import NATIVE_READER, PYTHON_READER, SLOW_OPTIONS, ScanOptions, scan
from je_file_tree.core.snapshot import pack_snapshot

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the native reader is built on Windows only")


@pytest.fixture
def native():
    """The calibrated reader, or skip where the module was not built or does not agree with os.lstat."""
    native_scan.reset()
    read = native_scan.reader()
    if read is None:
        pytest.skip("je_file_tree._native is not built here (python setup.py build_ext --inplace)")
    yield read
    native_scan.reset()


@pytest.fixture
def made_up(tmp_path: Path) -> Path:
    """A folder with the kinds of entry a scan meets; everything is created here."""
    root = tmp_path / "scan"
    (root / "plain" / "deep" / "deeper").mkdir(parents=True)
    (root / "empty").mkdir()
    (root / "檔案 資料夾").mkdir()
    (root / ".dotfolder").mkdir()
    (root / "plain" / "a.txt").write_bytes(b"a" * 10)
    (root / "plain" / "zero.bin").write_bytes(b"")
    (root / "plain" / "deep" / "big.bin").write_bytes(b"b" * 70_000)
    (root / "plain" / "deep" / "deeper" / "x.log").write_bytes(b"x" * 4096)
    (root / "檔案 資料夾" / "名稱 with space.txt").write_bytes(b"u" * 33)
    (root / ".dotfile").write_bytes(b"d")
    (root / ".dotfolder" / "inside.txt").write_bytes(b"i" * 5)
    read_only = root / "plain" / "read-only.txt"
    read_only.write_bytes(b"r" * 3)
    read_only.chmod(0o444)
    hidden = root / "plain" / "hidden.txt"
    hidden.write_bytes(b"h" * 7)
    subprocess.run(["attrib", "+h", str(hidden)], check=True)  # noqa: S603, S607 - fixed system tool on a fixture
    os.link(root / "plain" / "a.txt", root / "plain" / "a-hard-link.txt")
    os.utime(root / "plain" / "a.txt", ns=(1_600_000_000_123_456_700, 1_500_000_000_987_654_300))
    yield root
    read_only.chmod(0o666)


def _flat(root: Node) -> list[tuple]:
    rows = []
    for node in root.iter_nodes():
        rows.append((node.path, node.is_dir, node.is_link, node.size, node.allocated, node.file_count, node.dir_count,
                     node.modified, node.error, node.snapshot, node.owner,
                     [child.name for child in node.children]))
    return sorted(rows)


def _scan_both(path: Path, monkeypatch: pytest.MonkeyPatch, **choices) -> tuple[scanner.ScanResult, scanner.ScanResult]:
    calls = []
    real = native_scan.reader()

    def counting(folder: str, file_times: bool):
        calls.append(folder)
        return real(folder, file_times)

    monkeypatch.setattr(native_scan, "reader", lambda: counting)
    fast = scan(path, options=ScanOptions(**choices))
    assert calls, "the native reader was not used"
    monkeypatch.setattr(native_scan, "reader", lambda: None)
    slow = scan(path, options=ScanOptions(**choices))
    return fast, slow


@pytest.mark.parametrize("choices", [{}, {"file_times": True}, {"include_hidden": False}, {"workers": 1},
                                     {"exclude": ("deep",)}, {"count_hard_links": True}])
def test_a_native_scan_records_exactly_what_the_python_scan_records(native, made_up, monkeypatch, choices):
    fast, slow = _scan_both(made_up, monkeypatch, **choices)
    assert _flat(fast.root) == _flat(slow.root)
    assert sorted(fast.errors) == sorted(slow.errors)
    assert (fast.root.size, fast.root.file_count, fast.root.dir_count) == (
        slow.root.size, slow.root.file_count, slow.root.dir_count)


def test_native_snapshots_equal_a_fresh_lstat_so_later_checks_accept_them(native, made_up):
    seen = 0
    for folder, _folders, _files in os.walk(made_up):
        for name, kind, size, modified, snapshot, attributes in native(folder, False):
            path = os.path.join(folder, name)
            info = os.lstat(path)
            assert kind in (native_scan.KIND_FILE, native_scan.KIND_FOLDER)
            assert snapshot == pack_snapshot(info)
            assert modified == info.st_mtime and attributes == info.st_file_attributes
            assert kind == native_scan.KIND_FOLDER or size == info.st_size
            seen += 1
        for name, _kind, _size, _modified, snapshot, _attributes in native(folder, True):
            assert snapshot == pack_snapshot(os.lstat(os.path.join(folder, name)), file_times=True)
    assert seen >= 14


def test_both_metadata_queries_give_the_same_rows(native, made_up):
    from je_file_tree import _native

    folder = str(made_up / "plain")
    by_handle = _native.read_folder(folder, True, False, _native.QUERY_BY_HANDLE)
    assert [row[0] for row in by_handle] == sorted(os.listdir(folder), key=[row[0] for row in by_handle].index)
    if _native.by_name_available():
        assert _native.read_folder(folder, True, False, _native.QUERY_BY_NAME) == by_handle
    if sys.version_info < (3, 12):  # Python 3.11 reports the short volume and file numbers
        by_handle = _native.read_folder(folder, True, False, _native.QUERY_BY_HANDLE_SHORT)
    for name, _kind, _size, _modified, snapshot, _attributes in by_handle:
        assert snapshot == pack_snapshot(os.lstat(os.path.join(folder, name)), file_times=True)


def test_links_are_left_to_python_and_recorded_as_links(native, made_up, monkeypatch):
    target = made_up / "plain" / "deep"
    link = made_up / "junction"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],  # noqa: S603, S607 - fixture junction
                          capture_output=True, check=False)
    if made.returncode != 0:
        pytest.skip("cannot create a junction here")
    try:
        rows = {row[0]: row for row in native(str(made_up), False)}
        assert rows["junction"][1] == native_scan.KIND_ASK_PYTHON and rows["junction"][4] is None
        fast, slow = _scan_both(made_up, monkeypatch)
        assert _flat(fast.root) == _flat(slow.root)
        junction = next(node for node in fast.root.children if node.name == "junction")
        assert junction.is_link and junction.is_dir and not junction.children and junction.size == 0
    finally:
        os.rmdir(link)  # removes the junction itself, never its target
    assert (target / "big.bin").exists()


def test_a_folder_that_cannot_be_listed_is_reported_like_before(native, made_up, monkeypatch):
    with pytest.raises(OSError) as raised:
        native(str(made_up / "no-such-folder"), False)
    assert raised.value.winerror in (2, 3) and raised.value.filename.endswith("no-such-folder")
    with pytest.raises(OSError):
        native(str(made_up / "plain" / "a.txt"), False)  # a file is not a folder
    assert native(str(made_up / "empty"), False) == []


def test_scans_that_need_per_file_queries_stay_in_python(native, made_up, monkeypatch):
    used = []
    monkeypatch.setattr(native_scan, "reader", lambda: used.append(1) or native)
    scan(made_up, options=ScanOptions(windows_owners=True))
    scan(made_up, options=ScanOptions(exact_windows_allocation=True))
    assert not used
    scan(made_up)
    assert used


def test_the_reader_is_refused_when_switched_off_or_when_it_disagrees(monkeypatch):
    native_scan.reset()
    monkeypatch.setenv(native_scan.DISABLE_VARIABLE, "0")
    assert native_scan.reader() is None
    native_scan.reset()
    monkeypatch.delenv(native_scan.DISABLE_VARIABLE)
    monkeypatch.setattr(native_scan, "pack_snapshot", lambda info, **_: b"different")
    assert native_scan.reader() is None  # snapshots that do not equal os.lstat's turn it off
    assert native_scan.status() == (native_scan.REFUSED, "")
    native_scan.reset()


def test_embedded_nulls_and_unknown_queries_are_refused(native):
    from je_file_tree import _native

    with pytest.raises(ValueError):
        _native.read_folder("C:\\a\0b", False, False, _native.QUERY_BY_HANDLE)
    with pytest.raises(ValueError):
        _native.read_folder("C:\\", False, False, 99)


def test_the_short_identity_query_gives_what_python_3_11_reports(native, made_up):
    from je_file_tree import _native
    from je_file_tree.core.snapshot import unpack_snapshot

    folder = str(made_up / "plain")
    full = {row[0]: row for row in _native.read_folder(folder, True, False, _native.QUERY_BY_HANDLE)}
    short = {row[0]: row for row in _native.read_folder(folder, True, False, _native.QUERY_BY_HANDLE_SHORT)}
    assert list(short) == list(full) and len(short) >= 5
    for name, row in short.items():
        assert row[:4] == full[name][:4] and row[5] == full[name][5]
        mine, theirs = unpack_snapshot(row[4]), unpack_snapshot(full[name][4])
        assert mine.device == theirs.device & 0xFFFFFFFF and mine.inode == theirs.inode & (2 ** 64 - 1)
        assert (mine.size, mine.modified_ns, mine.changed_ns, mine.mode, mine.attributes, mine.links) == (
            theirs.size, theirs.modified_ns, theirs.changed_ns, theirs.mode, theirs.attributes, theirs.links)
        assert row[4][76:] == full[name][4][76:]  # the same file times


def test_a_scan_starts_natively_only_where_its_first_folder_agrees(native, made_up, monkeypatch):
    assert native_scan.agrees_on(str(made_up))
    assert not native_scan.agrees_on(str(made_up / "no-such-folder"))
    used = []
    counting = lambda folder, times: used.append(folder) or native(folder, times)  # noqa: E731
    monkeypatch.setattr(native_scan, "reader", lambda: counting)
    monkeypatch.setattr(native_scan, "agrees_on", lambda path: False)  # as on a volume that answers differently
    refused = scan(made_up)
    assert not used
    monkeypatch.undo()
    monkeypatch.setattr(native_scan, "reader", lambda: None)
    assert _flat(refused.root) == _flat(scan(made_up).root)


def test_agreement_needs_a_calibrated_reader(made_up, monkeypatch):
    native_scan.reset()
    monkeypatch.setenv(native_scan.DISABLE_VARIABLE, "0")
    assert not native_scan.agrees_on(str(made_up))
    native_scan.reset()


def test_a_compiled_program_without_source_files_still_calibrates(native, tmp_path, monkeypatch):
    # In a Nuitka build ``__file__`` names a source file that was never copied.
    native_scan.reset()
    monkeypatch.setattr(native_scan, "__file__", str(tmp_path / "not-copied" / "core" / "native_scan.py"))
    assert native_scan.reader() is not None
    native_scan.reset()
    monkeypatch.setattr(native_scan.sys, "executable", str(tmp_path / "gone" / "program.exe"))
    assert native_scan.reader() is None  # nothing left to compare with: read in Python
    native_scan.reset()


@pytest.mark.skipif(sys.platform != "win32", reason="junctions")
def test_a_junction_whose_target_is_gone_is_no_folder_either_way(tmp_path, monkeypatch):
    import _winapi

    (tmp_path / "scan").mkdir()
    (tmp_path / "target").mkdir()
    _winapi.CreateJunction(str(tmp_path / "target"), str(tmp_path / "scan" / "link"))
    for gone in (False, True):
        if gone:
            (tmp_path / "target").rmdir()
        kinds = []
        for native in (True, False):
            with monkeypatch.context() as patch:
                if not native:
                    patch.setattr(native_scan, "reader", lambda: None)
                node = scan(tmp_path / "scan").root.children[0]
            kinds.append((node.is_link, node.is_dir))
        assert kinds == [(True, not gone)] * 2


@pytest.fixture
def fresh_reader():
    """A new calibration for the test, and another one afterwards for everything else."""
    native_scan.reset()
    yield
    native_scan.reset()


def test_a_module_that_is_not_installed_is_missing(monkeypatch, fresh_reader):
    monkeypatch.setattr(native_scan.sys, "platform", "win32")
    monkeypatch.delenv(native_scan.DISABLE_VARIABLE, raising=False)
    monkeypatch.setitem(sys.modules, "je_file_tree._native", None)  # importing it raises ImportError
    monkeypatch.delattr(je_file_tree, "_native", raising=False)  # loaded before: the package holds it too
    monkeypatch.setattr(native_scan.importlib.util, "find_spec", lambda _name: None)
    assert native_scan.reader() is None
    assert native_scan.status() == (native_scan.MISSING, "")


def test_a_module_for_another_python_is_incompatible_and_says_which(monkeypatch, fresh_reader):
    monkeypatch.setattr(native_scan.sys, "platform", "win32")
    monkeypatch.delenv(native_scan.DISABLE_VARIABLE, raising=False)
    monkeypatch.setitem(sys.modules, "je_file_tree._native", None)
    monkeypatch.delattr(je_file_tree, "_native", raising=False)  # loaded before: the package holds it too
    monkeypatch.setattr(native_scan.importlib.util, "find_spec", lambda _name: object())
    code, detail = native_scan.status()
    assert code == native_scan.INCOMPATIBLE
    assert detail.startswith(f"Python {sys.version_info.major}.{sys.version_info.minor}: ")


def test_switching_the_reader_off_is_a_reason_too(monkeypatch, fresh_reader):
    monkeypatch.setattr(native_scan.sys, "platform", "win32")
    monkeypatch.setenv(native_scan.DISABLE_VARIABLE, "0")
    assert native_scan.status() == (native_scan.DISABLED, "")


def test_a_windows_scan_records_its_reader_and_why_it_was_slow(made_up: Path, monkeypatch, fresh_reader):
    monkeypatch.setenv(native_scan.DISABLE_VARIABLE, "0")
    off = scan(made_up)
    assert (off.reader, off.slow_reason) == (PYTHON_READER, native_scan.DISABLED)
    monkeypatch.delenv(native_scan.DISABLE_VARIABLE)
    native_scan.reset()
    owners = scan(made_up, options=ScanOptions(windows_owners=True))
    assert (owners.reader, owners.slow_reason) == (PYTHON_READER, SLOW_OPTIONS)
    usual = scan(made_up)
    if native_scan.status()[0] == native_scan.READY:  # the compiled module is there (a source checkout may lack it)
        assert (usual.reader, usual.slow_reason) == (NATIVE_READER, "")


@pytest.mark.parametrize("choices", CHOICES)
def test_a_shared_native_scan_records_exactly_what_an_unshared_one_records(native, repeated, monkeypatch, choices):
    calls = []
    monkeypatch.setattr(native_scan, "reader", lambda: lambda path, times: calls.append(path) or native(path, times))
    compare_shared_and_unshared(repeated, monkeypatch, choices)
    assert calls, "the native reader read the folders"


def test_equal_values_are_one_object_in_a_native_scan(native, repeated, monkeypatch):
    calls = []
    monkeypatch.setattr(native_scan, "reader", lambda: lambda path, times: calls.append(path) or native(path, times))
    check_equal_values_are_shared(scan(repeated, options=ScanOptions(workers=1)))
    assert calls, "the native reader read the folders"
