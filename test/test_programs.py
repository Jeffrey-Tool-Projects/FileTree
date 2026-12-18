"""Installer reports are optional metadata; only exact recorded folders provide measured totals."""

from dataclasses import replace
import json
import os
import threading
from types import SimpleNamespace

import pytest

from je_file_tree.core import programs
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core.programs import Program, Programs, installed_programs
from je_file_tree.core.scanner import scan
from je_file_tree.core.snapshot import pack_snapshot, unpack_snapshot


def _providers(monkeypatch, rows=()):
    monkeypatch.setattr(programs, "registered_programs", lambda **_kwargs: Programs(list(rows), len(rows), 0))
    monkeypatch.setattr(programs, "_external_epic", lambda _cancel: ([], 0))
    monkeypatch.setattr(programs, "_external_steam", lambda _cancel: ([], 0))


def _steam(root, *, folder="中文 Game", name='中文 "Game" {', appid="42"):
    common = root / "steamapps" / "common" / folder
    common.mkdir(parents=True)
    (common / "payload").write_bytes(b"game" * 1024)
    manifest = root / "steamapps" / "appmanifest_42.acf"
    escaped = name.replace('"', '\\"')
    manifest.write_text(f'"AppState" {{ "appid" "{appid}" "name" "{escaped}" '
                        f'"installdir" "{folder}" "buildid" "123" "nested" {{ "key" "value" }} }}\n',
                        encoding="utf-8")
    return common, manifest


def test_registry_reports_match_exact_folders_without_extra_filesystem_reads(tmp_path, monkeypatch):
    matched = tmp_path / "installed"
    matched.mkdir()
    (matched / "data").write_bytes(b"x" * 4096)
    rows = [Program("Known", "1", "Publisher", "registry", str(matched), 999999),
            Program("Missing", "", "", "registry", str(tmp_path / "installed-more"), None)]
    _providers(monkeypatch, rows)
    root = scan(tmp_path).root
    monkeypatch.setattr(programs.os, "scandir", lambda *_args: pytest.fail("Install folders must not be rescanned"))
    result = installed_programs(root)
    known = next(row for row in result.rows if row.name == "Known")
    assert known.node.size == 4096 and known.reported == 999999 and known.complete
    assert next(row for row in result.rows if row.name == "Missing").node is None
    assert not installed_programs(root, partial=True).rows[0].complete


def test_a_combined_scan_matches_folders_of_every_source(tmp_path, monkeypatch):
    sources = [tmp_path / "one", tmp_path / "two"]
    for source in sources:
        (source / "app").mkdir(parents=True)
        (source / "app" / "data").write_bytes(b"x" * 4096)
    _providers(monkeypatch, [Program(source.name, "", "", "registry", str(source / "app"), None)
                             for source in sources])
    result = installed_programs(scan_roots([str(source) for source in sources]).root)
    assert {row.name: row.node.size for row in result.rows} == {"one": 4096, "two": 4096}


def test_steam_and_epic_names_use_snapshot_guarded_manifests_and_exact_install_locations(tmp_path, monkeypatch):
    _providers(monkeypatch)
    common, _manifest = _steam(tmp_path)
    epic = tmp_path / "EpicGamesLauncher" / "Data" / "Manifests"
    epic.mkdir(parents=True)
    (epic / "owned.item").write_text(json.dumps({"DisplayName": "Epic 中文", "InstallLocation": str(common),
                                               "InstallSize": 8192, "AppVersionString": "v2"}), encoding="utf-8")
    result = installed_programs(scan(tmp_path).root)
    assert result.count == 2 and result.issues == 0
    assert {row.name for row in result.rows} == {'中文 "Game" {', "Epic 中文"}
    assert all(row.node.size == 4096 and row.complete for row in result.rows)
    steam = next(row for row in result.rows if row.source == "steam")
    assert steam.version == "123" and steam.reported is None
    # Selecting steamapps itself must still recognize its directly contained manifests.
    assert installed_programs(scan(tmp_path / "steamapps").root).rows[0].name == steam.name
    assert programs._key_values('"AppState" { "name" "{" "installdir" "}" }')["AppState"]["name"] == "{"


@pytest.mark.parametrize("bad", ["wrong_id", "descendant_escape", "duplicate_key", "truncated", "changed"])
def test_bad_or_changed_game_metadata_never_supplies_a_named_installation(tmp_path, monkeypatch, bad):
    _providers(monkeypatch)
    _common, manifest = _steam(tmp_path)
    if bad == "wrong_id":
        manifest.write_text(manifest.read_text(encoding="utf-8").replace('"42"', '"43"'), encoding="utf-8")
    elif bad == "descendant_escape":
        changed = manifest.read_text(encoding="utf-8").replace('"中文 Game"', '"../escape"')
        manifest.write_text(changed, encoding="utf-8")
    elif bad == "duplicate_key":
        manifest.write_text('"AppState" { "appid" "42" "appid" "42" }', encoding="utf-8")
    elif bad == "truncated":
        manifest.write_text('"AppState" { "appid" "42"', encoding="utf-8")
    root = scan(tmp_path).root
    if bad == "changed":
        manifest.write_text("changed after scan", encoding="utf-8")
    result = installed_programs(root)
    assert result.rows == [] and result.issues == 1


def test_known_cloud_metadata_is_refused_before_opening(tmp_path, monkeypatch):
    _providers(monkeypatch)
    _common, manifest = _steam(tmp_path)
    root = scan(tmp_path).root
    node = next(node for node in root.iter_files() if node.name == manifest.name)
    info = unpack_snapshot(node.snapshot)
    stat_info = SimpleNamespace(st_dev=info.device, st_ino=info.inode, st_size=info.size,
                                st_mode=info.mode, st_mtime_ns=info.modified_ns, st_ctime_ns=info.changed_ns,
                                st_nlink=info.links, st_file_attributes=0x40000)
    node.snapshot = pack_snapshot(stat_info)
    monkeypatch.setattr(programs, "stat_snapshot", lambda _path: node.snapshot)
    monkeypatch.setattr(programs, "open", lambda *_args: pytest.fail("Cannot hydrate known cloud metadata"),
                        raising=False)
    result = installed_programs(root)
    assert result.rows == [] and result.issues == 1


def test_registry_optional_fields_size_units_and_no_uninstall_command_queries(monkeypatch):
    fields = {"DisplayName": "Native sample", "EstimatedSize": 42, "InstallLocation": os.path.abspath("owned")}
    queried = []

    def query(_key, name):
        queried.append(name)
        assert "UninstallString" not in name
        if name not in fields:
            raise FileNotFoundError(name)
        return fields[name], 1

    fake = SimpleNamespace(QueryValueEx=query)
    monkeypatch.setattr(programs, "winreg", fake, raising=False)
    row = programs._registration(object())
    assert row.reported == 42 * 1024 and row.version == "" and row.publisher == ""
    fields["EstimatedSize"] = True
    assert programs._registration(object()).reported is None
    fields["SystemComponent"] = 1
    assert programs._registration(object()) is None
    assert queried


def test_registration_views_deduplicate_without_writes_and_preserve_unavailable_counts(monkeypatch):
    row = Program("Sample", "v1", "Publisher", "registry", os.path.abspath("owned"), 4096)
    calls = []
    fake = SimpleNamespace(HKEY_LOCAL_MACHINE=1, HKEY_CURRENT_USER=2, KEY_WOW64_64KEY=64, KEY_WOW64_32KEY=32)
    monkeypatch.setattr(programs, "winreg", fake, raising=False)
    monkeypatch.setattr(programs, "sys", SimpleNamespace(platform="win32"))

    def view(hive, flags, _cancel):
        calls.append((hive, flags))
        return [row], int(hive == 2)

    monkeypatch.setattr(programs, "_registry_view", view)
    result = programs.registered_programs()
    assert result.rows == [row] and result.count == 1 and result.issues == 2
    assert calls == [(1, 64), (1, 32), (2, 64), (2, 32)]
    cancel = threading.Event()
    cancel.set()
    assert programs.registered_programs(cancel=cancel) is None


def test_external_epic_metadata_is_read_for_other_drive_scan_and_deduplicates_scanned_manifest(tmp_path, monkeypatch):
    data = tmp_path / "ProgramData"
    directory = data / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    directory.mkdir(parents=True)
    installed = tmp_path / "Game"
    installed.mkdir()
    (installed / "data").write_bytes(b"x" * 4096)
    (directory / "owned.item").write_text(json.dumps({"DisplayName": "Epic game", "InstallLocation": str(installed),
                                                     "InstallSize": True}), encoding="utf-8")
    monkeypatch.setenv("PROGRAMDATA", str(data))
    monkeypatch.setattr(programs, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(programs, "registered_programs", lambda **_kwargs: Programs([], 0, 0))
    monkeypatch.setattr(programs, "_external_steam", lambda _cancel: ([], 0))
    result = installed_programs(scan(installed).root)
    assert result.count == 1 and result.rows[0].node.size == 4096 and result.rows[0].reported is None
    result = installed_programs(scan(tmp_path).root)
    assert result.count == 1 and result.issues == 0


def test_bounded_rows_complete_count_and_cancel(tmp_path, monkeypatch):
    row = Program("Sample", "", "", "registry", "", 1)
    _providers(monkeypatch, [replace(row, name=f"App {number}", reported=number) for number in range(1002)])
    result = installed_programs(scan(tmp_path).root)
    assert len(result.rows) == 1000 and result.count == 1002 and result.rows[0].reported == 1001
    cancel = threading.Event()
    root = scan(tmp_path).root
    monkeypatch.setattr(programs, "give_way", cancel.set)
    assert installed_programs(root, cancel=cancel) is None


# --- measuring an installation folder the scan did not record ----------------------------------


def test_measure_folder_adds_up_files_and_says_when_it_is_partial(tmp_path):
    from conftest import make_tree
    make_tree(tmp_path, {"App": {"app.exe": b"a" * 100, "data": {"one.pak": b"d" * 50, "two": {"x": b"x" * 7}},
                                 "empty": {}}})
    assert programs.measure_folder(str(tmp_path / "App")) == programs.FolderMeasure(157, 3, True)
    cut = programs.measure_folder(str(tmp_path / "App"), limit=2)  # listing order differs between systems
    assert not cut.complete
    assert cut.files <= 2
    assert cut.size < 157
    assert programs.measure_folder(str(tmp_path / "missing")) == programs.FolderMeasure(0, 0, False)
    assert programs.measure_folder(str(tmp_path / "App" / "app.exe")) == programs.FolderMeasure(0, 0, False)
    cancel = threading.Event()
    cancel.set()
    assert programs.measure_folder(str(tmp_path / "App"), cancel=cancel) is None


def test_measure_folder_never_follows_a_link(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "big.bin").write_bytes(b"b" * 1000)
    app = tmp_path / "App"
    app.mkdir()
    (app / "own.bin").write_bytes(b"o" * 10)
    try:
        os.symlink(outside, app / "linked", target_is_directory=True)
        os.symlink(outside / "big.bin", app / "linked.bin")
    except OSError:
        pytest.skip("creating symlinks needs developer mode or admin rights here")
    assert programs.measure_folder(str(app)) == programs.FolderMeasure(10, 1, True)


@pytest.mark.parametrize(("location", "wanted"), [
    ("", False), ("relative/App", False),
    ("C:\\" if os.name == "nt" else "/", False),
    (r"C:\Program Files" if os.name == "nt" else "/opt", False),
    (r"C:\Program Files\App" if os.name == "nt" else "/opt/app", True)])
def test_only_a_specific_installation_folder_is_measured(location, wanted):
    assert programs.measurable(location) is wanted


def _fake_registry(monkeypatch, values=None, subkeys=()):
    """A read-only winreg double: one value table and one list of subkey names."""
    keys = []

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def open_key(_hive, path, _reserved=0, _access=0):
        keys.append(path)
        if values is None and not subkeys:
            raise FileNotFoundError(path)
        return Key()

    def query(_key, name):
        if values is None or name not in values:
            raise FileNotFoundError(name)
        return values[name], 1

    fake = SimpleNamespace(HKEY_CURRENT_USER=2, KEY_READ=1, OpenKey=open_key, QueryValueEx=query,
                           QueryInfoKey=lambda _key: (len(subkeys), 0, 0),
                           EnumKey=lambda _key, position: subkeys[position])
    monkeypatch.setattr(programs, "winreg", fake, raising=False)
    monkeypatch.setattr(programs, "sys", SimpleNamespace(platform="win32"))
    return keys


def test_steam_games_are_read_from_every_steam_library_folder(tmp_path, monkeypatch):
    home, other = tmp_path / "Steam", tmp_path / "Library2"
    _common, _manifest = _steam(home)
    (other / "steamapps").mkdir(parents=True)
    (other / "steamapps" / "appmanifest_7.acf").write_text(
        '"AppState" { "appid" "7" "name" "Other Game" "installdir" "Other" }', encoding="utf-8")
    vdf = f'"libraryfolders" {{ "0" {{ "path" "{home}" }} "1" {{ "path" "{other}" }} }}'
    (home / "steamapps" / "libraryfolders.vdf").write_text(vdf.replace("\\", "\\\\"), encoding="utf-8")
    _fake_registry(monkeypatch, {"SteamPath": str(home)})
    rows, issues = programs._external_steam(None)
    assert issues == 0
    assert {row.name: row.location for row in rows} == {
        '中文 "Game" {': str(home / "steamapps" / "common" / "中文 Game"),
        "Other Game": str(other / "steamapps" / "common" / "Other")}
    stop = threading.Event()
    stop.set()
    assert programs._external_steam(stop) is None


def test_no_steam_and_unreadable_libraries_are_reported_not_fatal(tmp_path, monkeypatch):
    _fake_registry(monkeypatch)
    assert programs._external_steam(None) == ([], 0)
    _fake_registry(monkeypatch, {"SteamPath": str(tmp_path)})
    (tmp_path / "steamapps").mkdir()
    (tmp_path / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders" {', encoding="utf-8")
    assert programs._external_steam(None) == ([], 1)


def test_store_package_names_drop_version_and_publisher_id(monkeypatch):
    subkeys = ["OpenAI.ChatGPT-Desktop_1.2025.1.0_x64__2p2nqsd0c76g0", "Microsoft.WindowsStore_22611.1401_x64__8w",
               "Microsoft.WindowsStore_22611.1401_neutral__8w"]
    keys = _fake_registry(monkeypatch, subkeys=subkeys)
    assert programs.store_packages() == ["Microsoft.WindowsStore", "OpenAI.ChatGPT-Desktop"]
    assert keys and keys[0].endswith("AppModel\\Repository\\Packages")
    stop = threading.Event()
    stop.set()
    assert programs.store_packages(cancel=stop) is None
