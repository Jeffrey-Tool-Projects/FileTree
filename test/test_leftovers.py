"""Leftover rules: only unclaimed, quiet, fully read folders in recognised places are suggested."""

import threading
from types import SimpleNamespace

from je_file_tree.core import programs
from je_file_tree.core.leftovers import Leftovers, find_leftovers, place_of
from je_file_tree.core.node import Node
from je_file_tree.core.programs import Program, Programs, installed_programs
from je_file_tree.core.scanner import scan

NOW = 1_800_000_000.0
OLD = NOW - 90 * 86400
RECENT = NOW - 2 * 86400


def _folder(name, children=(), modified=OLD, **extra):
    folder = Node(name, True, modified=modified, children=list(children), **extra)
    for child in folder.children:
        child.parent = folder
    folder.size = sum(child.size for child in folder.children)
    return folder


def _file(name, size=1000, modified=OLD):
    return Node(name, False, size=size, modified=modified)


def _program(name, publisher="", location=""):
    return SimpleNamespace(name=name, publisher=publisher, location=location)


def _drive(*tops):
    return _folder("C:\\", tops)


def _user(*places):
    return _folder("Users", [_folder("me", [_folder("AppData", places)])])


def _paths(result):
    return [row.node.name for row in result.rows]


def test_unclaimed_quiet_folders_in_each_place_are_suggested():
    root = _drive(
        _user(_folder("Roaming", [_folder("OldEditor", [_file("settings.json")])]),
              _folder("Local", [_folder("GoneTool", [_file("cache.bin", 5000)]),
                                _folder("Programs", [_folder("RemovedApp", [_file("app.exe")])])]),
              _folder("LocalLow", [_folder("SomeGame", [_file("save.dat")])])),
        _folder("ProgramData", [_folder("AbandonedVendor", [_file("log.txt")])]),
        _folder("Program Files", [_folder("EmptyShell", [_file("readme.txt")])]),
        _folder("Program Files (x86)", [_folder("Legacy", [_file("lib.dll")])]))
    result = find_leftovers(root, [_program("Something Else")], now=NOW)
    places = {row.node.name: row.place for row in result.rows}
    assert places == {"OldEditor": "roaming", "GoneTool": "local", "RemovedApp": "user_programs",
                      "SomeGame": "locallow", "AbandonedVendor": "programdata", "EmptyShell": "program_files",
                      "Legacy": "program_files_x86"}
    assert result.available and result.count == 7 and _paths(result)[0] == "GoneTool"
    flags = {row.node.name: row.holds_programs for row in result.rows}
    assert flags["RemovedApp"] and flags["Legacy"] and not flags["OldEditor"]


def test_folders_claimed_by_an_installed_program_are_kept():
    location = "C:\\Program Files\\Acme\\Studio"
    root = _drive(
        _user(_folder("Roaming", [_folder("Spotify"), _folder("JetBrains"), _folder("obs-studio"),
                                  _folder("Acme"), _folder("Mozilla Thunderbird"), _folder("Unknown Leftover")])),
        _folder("Program Files", [_folder("Acme", [_folder("Studio", [_file("studio.exe")])])]))
    installed = [_program("Spotify"), _program("PyCharm 2024.1", "JetBrains s.r.o."), _program("OBS Studio"),
                 _program("Studio", "Acme Corp", location), _program("Mozilla Firefox", "Mozilla")]
    assert _paths(find_leftovers(root, installed, now=NOW)) == ["Unknown Leftover"]


def test_system_guid_dot_recent_unreadable_and_linked_folders_are_never_suggested():
    root = _drive(_user(_folder("Local", [
        _folder("Microsoft"), _folder("Packages"), _folder("WindowsOobeAppHost"), _folder("matplotlib"),
        _folder("Temp"), _folder("pip"), _folder(".cache"),
        _folder("{12345678-1234-1234-1234-123456789abc}"),
        _folder("BusyApp", [_file("log.txt", modified=RECENT)]),
        _folder("Unreadable", error="denied"),
        _folder("PartlyRead", [_folder("inner", error="denied")]),
        _folder("Linked", is_link=True),
        _folder("Stale")])))
    assert _paths(find_leftovers(root, [_program("Other")], now=NOW)) == ["Stale"]


def test_rules_need_registrations_and_honour_coverage_and_cancel():
    root = _drive(_folder("ProgramData", [_folder("Kept"), _folder("Excluded")]))
    assert find_leftovers(root, [], now=NOW) == Leftovers([], 0, False)
    result = find_leftovers(root, [_program("Other")], now=NOW, complete=lambda node: node.name != "Excluded")
    assert _paths(result) == ["Kept"]
    stop = threading.Event()
    stop.set()
    assert find_leftovers(root, [_program("Other")], now=NOW, cancel=stop) is None


def test_places_are_recognised_only_where_windows_puts_them():
    nested = _folder("Backup", [_folder("Program Files"), _folder("ProgramData")])
    root = _drive(nested, _folder("Program Files"))
    assert [place_of(child) for child in nested.children] == [None, None]
    assert place_of(root.children[1]) == "program_files"
    assert place_of(_file("AppData")) is None


def test_a_scan_of_a_user_folder_finds_its_places_from_real_paths(tmp_path, monkeypatch):
    roaming = tmp_path / "AppData" / "Roaming"
    (roaming / "Forgotten").mkdir(parents=True)
    (roaming / "Forgotten" / "state.ini").write_text("x", encoding="utf-8")
    (roaming / "Installed").mkdir()
    rows = [Program("Installed", "", "", "registry", "", None)]
    monkeypatch.setattr(programs, "registered_programs", lambda **_kwargs: Programs(rows, 1, 0))
    monkeypatch.setattr(programs, "_external_epic", lambda _cancel: ([], 0))
    monkeypatch.setattr(programs, "_external_steam", lambda _cancel: ([], 0))
    monkeypatch.setattr(programs, "store_packages", lambda **_kwargs: ["Vendor.Packaged"])
    (roaming / "Vendor").mkdir()
    root = scan(tmp_path).root
    monkeypatch.setattr("je_file_tree.core.leftovers.time.time", lambda: NOW + 10**9)
    result = installed_programs(root, leftovers=True)
    assert _paths(result.leftovers) == ["Forgotten"] and result.leftovers.rows[0].place == "roaming"
    assert installed_programs(root).leftovers is None
    assert not installed_programs(root, leftovers=True, partial=True).leftovers.available


def test_saved_games_are_flagged():
    root = _drive(_user(_folder("Roaming", [
        _folder("OldGame", [_folder("Saves", [_file("slot1.bin")])]),
        _folder("Souls", [_folder("7656", [_file("ER0000.sl2")])]),
        _folder("Plain", [_file("config.ini")])])))
    flags = {row.node.name: row.holds_saves for row in find_leftovers(root, [_program("Other")], now=NOW).rows}
    assert flags == {"OldGame": True, "Souls": True, "Plain": False}


def test_windows_features_and_shared_installer_data_are_never_leftovers():
    """A default Windows layout with no matching registration yields no rows (code review, #179)."""
    shipped = [_folder(name, [_file("data.bin")]) for name in (
        "Hyper-V", "WSL", "InstallShield Installation Information", "Windows NT", "Common Files",
        "Windows Defender", "VulkanRT", "MSECache", "Online Services", "XboxService")]
    shared = [_folder(name, [_file("data.bin")]) for name in (
        "Whesvc", "USOShared", "boost_interprocess", "Package Cache", "Microsoft", "regid.1991-06.com.microsoft")]
    root = _drive(_folder("Program Files", shipped[:6]), _folder("Program Files (x86)", shipped[6:]),
                  _folder("ProgramData", shared))
    result = find_leftovers(root, [_program("Something Else")], now=NOW)
    assert result.available and _paths(result) == []
