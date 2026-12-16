"""Process hints are ephemeral observations and never permission to move a file."""

import os
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from pathlib import Path
import threading

import pytest

from je_file_tree.core import app_activity as activity, process_names
from je_file_tree.core.app_storage import application_hint
from je_file_tree.core.node import Node


@pytest.mark.parametrize(("path", "key", "app", "process"), [
    ("AppData/Roaming/discord/Cache/Cache_Data", "app_caches", "Discord", "Discord.exe"),
    ("AppData/Roaming/Slack/GPUCache", "app_caches", "Slack", "slack"),
    ("AppData/Local/Microsoft/Edge/User Data/Default/Cache", "browser_cache", "Edge", "msedge.exe"),
    (".cache/google-chrome/Default/Cache", "browser_cache", "Chrome", "Google Chrome"),
    ("Library/Caches/com.epicgames.EpicGamesLauncher/webcache", "app_caches",
     "Epic Games Launcher", "EpicGamesLauncher"),
    ("AppData/Local/Steam/htmlcache", "app_caches", "Steam", "steamwebhelper.exe"),
    ("AppData/Local/EpicGamesLauncher/Saved/webcache_4147", "app_caches",
     "Epic Games Launcher", "EpicGamesLauncher.exe"),
    ("AppData/Local/Unity/cache/upm/db", "unity_upm", "Unity", "Unity.exe"),
    ("AppData/Local/Packages/MSTeams_8wekyb3d8bbwe/LocalCache/Cache", "teams_web", "Teams", "ms-teams.exe"),
    (".config/Code/CachedData", "app_caches", "VS Code", "Code.exe"),
    ("Library/Caches/com.apple.dt.Xcode", "dev_caches", "Xcode", "Xcode"),
])
def test_exact_app_match_drops_unknown_names_and_accepts_platform_aliases(monkeypatch, path, key, app, process):
    node = Node(str(Path(path)), True)
    assert application_hint(node, key) == app
    monkeypatch.setattr(activity, "process_names", lambda cancel: {process.casefold(), "private-tool", "firefox-old"})
    assert activity.running_apps(threading.Event()) == frozenset({app})


def test_unknown_and_canceled_checks_are_not_empty_snapshots(monkeypatch):
    def denied(_cancel):
        raise PermissionError("local-only")
    cancel = threading.Event()
    monkeypatch.setattr(activity, "process_names", denied)
    assert activity.running_apps(cancel) is None
    monkeypatch.setattr(activity, "process_names", lambda _: {"python.exe", "chrome-beta", "discord.exe.bak"})
    assert activity.running_apps(cancel) == frozenset()
    cancel.set()
    assert activity.running_apps(cancel) is None
    assert not activity.can_check("CuPy")
    assert not activity.can_check("NVIDIA CUDA")


def test_posix_names_keep_only_executable_basename_and_reject_incomplete_input():
    raw = b"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n/usr/bin/firefox\n"
    assert process_names.parse_names(raw) == {"google chrome", "firefox"}
    for data in (b"", b"\n", b"chrome\nfirefox", b"abc\n" * 20_000):
        with pytest.raises(ValueError):
            process_names.parse_names(data)


def test_a_mac_application_running_a_generic_executable_is_named_by_its_bundle(monkeypatch):
    raw = b"/Applications/Visual Studio Code.app/Contents/MacOS/Electron\n/usr/sbin/cfprefsd\n"
    names = process_names.parse_names(raw)
    assert names == {"electron", "visual studio code", "cfprefsd"}
    monkeypatch.setattr(activity, "process_names", lambda _cancel: names)
    assert activity.running_apps(threading.Event()) == frozenset({"VS Code"})


def test_native_inventory_observes_this_interpreter_without_arguments():
    if os.name == "nt":
        assert Path(sys.executable).name.casefold() in activity.process_names(threading.Event())
    else:
        assert activity.process_names(threading.Event())


@pytest.mark.parametrize("mode", ["success", "failed", "cancel", "timeout"])
def test_posix_query_has_fixed_arguments_and_reaps_only_its_own_helper(monkeypatch, mode):
    cancel = threading.Event()
    killed = []
    child = SimpleNamespace(wait=lambda timeout: int(mode == "failed"),
                            poll=lambda: None if mode in ("cancel", "timeout") else 0,
                            kill=lambda: killed.append(True))

    def launch(args, **kwargs):
        assert args == ["/bin/ps", "-A", "-o", "comm="] and not kwargs.get("shell")
        return nullcontext(child)

    def read(process, token):
        assert process is child and token is cancel
        if mode == "cancel":
            token.set()
            process_names._check_cancel(token)
        if mode == "timeout":
            raise TimeoutError
        return b"Firefox\n"

    monkeypatch.setattr(process_names.subprocess, "Popen", launch)
    monkeypatch.setattr(process_names, "_read_ps", read)
    if mode == "success":
        assert process_names._posix_names(cancel) == {"firefox"}
    else:
        with pytest.raises(OSError):
            process_names._posix_names(cancel)
    assert bool(killed) == (mode in ("cancel", "timeout"))
