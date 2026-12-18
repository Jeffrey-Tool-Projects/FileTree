"""Clean-up 3.0 rules match only regenerable caches; policy filters only ever remove suggestions."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from test_cleanup import age_tree
from je_file_tree.core.cleanup import DETAILS, CleanupRisk, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, SuggestionFilter, load_policy
from je_file_tree.core.custom_rules import CustomRule
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog

_TELEGRAM = "AppData/Roaming/Telegram Desktop/tdata"
# Personal data, account keys, synced files and model weights beside the caches must never be suggested.
_KEPT = {f"{_TELEGRAM}/key_datas_folder", f"{_TELEGRAM}/D877F783", "Dropbox/Documents", "Projects/Film/Footage",
         "AppData/Roaming/Adobe/Common/Media Cache Files", ".ollama/models", ".cache/huggingface/hub",
         "Saved Games/Game", "AppData/Roaming/obs-studio/basic"}


def _fill(root: Path, relative: str, payload: bytes = b"cache", name: str = "data.bin") -> None:
    folder = root / relative
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(payload)


def _telegram_cache(root: Path, relative: str) -> None:
    """The cache database layout: a binlog and extensionless hashed entries in subfolders."""
    _fill(root, relative, b"log", "binlog")
    _fill(root, relative + "/3f", b"cache", "a1b2c3d4e5f60718")


def _relative(root: Path, nodes) -> set[str]:
    return {Path(node.path).relative_to(root).as_posix() for node in nodes}


def test_only_proven_caches_are_suggested_and_other_named_folders_stay_inventory(tmp_path):
    from je_file_tree.core.app_storage import app_storage

    _telegram_cache(tmp_path, f"{_TELEGRAM}/user_data/media_cache")
    _telegram_cache(tmp_path, f"{_TELEGRAM}/user_data#2/cache")
    _telegram_cache(tmp_path, f"{_TELEGRAM}/user_data#3/cache")
    _fill(tmp_path, f"{_TELEGRAM}/user_data#3/cache", b"me", "holiday.jpg")  # a named file: not only the cache
    _fill(tmp_path, f"{_TELEGRAM}/user_data#4/cache", b"no database")  # no binlog: no proof
    _fill(tmp_path, "Personal/CacheClip", b"photo", "wedding.jpg")  # a private folder named like Resolve's
    _fill(tmp_path, "Projects/Film/CacheClip", b"render", "clip.dvcc")
    _fill(tmp_path, "Dropbox/.dropbox.cache/old", b"only local copy", "contract.docx")
    for relative in _KEPT | {"AppData/Roaming/obs-studio/logs"}:
        _fill(tmp_path, relative)
    age_tree(tmp_path)
    root = scan(tmp_path).root
    found = find_cleanup(root)
    groups = {group.key: group for group in found}
    assert _relative(tmp_path, groups["chat_caches"].nodes) == {
        f"{_TELEGRAM}/user_data/media_cache", f"{_TELEGRAM}/user_data#2/cache"}
    assert DETAILS["chat_caches"].level == CleanupRisk.MANUAL and "media_caches" not in DETAILS
    assert "sync_caches" not in DETAILS
    assert "AppData/Roaming/obs-studio/logs" in _relative(tmp_path, groups["updater_and_logs"].nodes)
    suggested = _relative(tmp_path, (node for group in found for node in group.nodes))
    for kept in _KEPT | {"Personal/CacheClip", "Projects/Film/CacheClip", "Dropbox/.dropbox.cache",
                         f"{_TELEGRAM}/user_data#3/cache", f"{_TELEGRAM}/user_data#4/cache"}:
        assert not any(kept == path or path.startswith(kept + "/") or kept.startswith(path + "/")
                       for path in suggested), kept
    rows = {Path(row.node.path).relative_to(tmp_path).as_posix(): row
            for row in app_storage(root, found, CleanupPolicy(), threading.Event())}
    assert rows["Personal/CacheClip"].rule == "cache_render" and rows["Personal/CacheClip"].informational
    assert rows["Dropbox/.dropbox.cache"].rule == "sync_retained" and rows["Dropbox/.dropbox.cache"].informational


def test_ignored_extensions_protect_files_at_any_depth_for_every_rule(tmp_path):
    chrome = "AppData/Local/Google/Chrome/User Data/Default/Cache"
    other = "AppData/Local/Google/Chrome/User Data/Profile 1/Cache"
    _fill(tmp_path, chrome + "/deep/er", b"keep me", "wedding.JPG")
    _fill(tmp_path, chrome, b"cache")
    _fill(tmp_path, other, b"cache")
    _fill(tmp_path, "Work/scratch/nested", b"plan", "plan.psd")
    _fill(tmp_path, "Work/scratch", b"tmp", "a.tmp")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    custom = CustomRule("scratch folders", folders=("scratch",), days=1)
    policy = CleanupPolicy(custom=(custom,), filters=SuggestionFilter((".jpg", ".psd"), 0, 0))
    found = find_cleanup(root, policy=policy)
    suggested = _relative(tmp_path, (node for group in found for node in group.nodes))
    assert other in suggested
    assert not any(path == chrome or chrome.startswith(path + "/") or path.startswith(chrome + "/")
                   for path in suggested), "the cache holding a protected picture is not suggested"
    assert not any(path.startswith("Work/scratch") for path in suggested), "user-written rules too"
    plain = _relative(tmp_path, (node for group in find_cleanup(root, policy=CleanupPolicy(custom=(custom,)))
                                 for node in group.nodes))
    assert chrome in plain and "Work/scratch" in plain, "without the filter both would be suggested"


def test_selecting_whole_groups_never_reaches_a_protected_file(qapp, tmp_path):
    from je_file_tree.gui.cleanup_panel import CleanupPanel
    from test_gui import _wait

    chrome = "AppData/Local/Google/Chrome/User Data/Default/Cache"
    _fill(tmp_path, chrome + "/x", b"keep", "family.jpg")
    _fill(tmp_path, "AppData/Local/Google/Chrome/User Data/Profile 2/Cache", b"cache")
    _telegram_cache(tmp_path, f"{_TELEGRAM}/user_data/cache")
    age_tree(tmp_path)
    panel = CleanupPanel()
    panel.set_policy(CleanupPolicy(filters=SuggestionFilter((".jpg",), 0, 0)))
    reviewed = []
    panel.review_requested.connect(reviewed.extend)
    panel.set_root(scan(tmp_path).root)
    try:
        _wait(qapp, lambda: not panel.busy)
        panel.tools.check_all()
        panel.review_selection()
        paths = {Path(node.path).relative_to(tmp_path).as_posix() for node in reviewed}
        assert paths and not any(chrome == path or chrome.startswith(path + "/") or path.startswith(chrome)
                                 for path in paths)
    finally:
        panel.stop(wait=True)
        panel.deleteLater()


def test_filters_drop_extensions_small_entries_and_the_newest_per_rule(tmp_path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    for name, size in (("old.exe", 5000), ("older.msi", 6000), ("keep.dmg", 7000), ("tiny.exe", 10)):
        (downloads / name).write_bytes(b"x" * size)
    age_tree(tmp_path)
    newest = downloads / "keep.dmg"
    stamp = newest.stat().st_mtime + 60
    import os
    os.utime(newest, (stamp, stamp))
    root = scan(tmp_path).root
    plain = {node.name for group in find_cleanup(root) for node in group.nodes if group.key == "old_installers"}
    assert plain == {"old.exe", "older.msi", "keep.dmg", "tiny.exe"}
    policy = CleanupPolicy(filters=SuggestionFilter((".msi",), 100, 1))
    filtered = {node.name for group in find_cleanup(root, policy=policy) for node in group.nodes}
    assert filtered == {"old.exe"}


def test_filters_round_trip_and_reject_unsafe_values():
    policy = CleanupPolicy(filters=SuggestionFilter((".psd", ".blend"), 1 << 20, 2))
    document = json.loads(policy.dumps())
    assert document["version"] == 4 and document["filters"]["keep_newest"] == 2
    assert load_policy(policy.dumps()) == policy
    assert json.loads(CleanupPolicy().dumps())["version"] == 1, "unused filters keep the older format"
    for bad in ((("psd",), 0, 0), ((".p*d",), 0, 0), ((".PSD",), 0, 0), ((), -1, 0), ((), 0, 1001)):
        with pytest.raises(ValueError):
            SuggestionFilter(*bad)
    with pytest.raises(ValueError):
        load_policy(json.dumps(document | {"filters": {"min_size": 0}}))


def test_policy_dialog_edits_filters_without_saving_until_accepted(qapp):
    dialog = CleanupPolicyDialog(CleanupPolicy(filters=SuggestionFilter((".iso",), 2 << 20, 3)), None, "B")
    try:
        assert dialog.ignore_extensions.text() == ".iso" and dialog.min_size.value() == 2
        dialog.ignore_extensions.setText("PSD, .Blend .psd")
        dialog.keep_newest.setValue(0)
        assert dialog.policy().filters == SuggestionFilter((".psd", ".blend"), 2 << 20, 0)
    finally:
        dialog.close()
        dialog.deleteLater()


def test_incremental_update_drops_a_cache_once_a_protected_file_appears_inside(tmp_path):
    import os

    from je_file_tree.core.incremental_cleanup import analyse_cleanup
    from je_file_tree.core.refresh import refill

    chrome = "AppData/Local/Google/Chrome/User Data/Default/Cache"
    _fill(tmp_path, chrome + "/sub", b"cache")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    policy = CleanupPolicy(filters=SuggestionFilter((".jpg",), 0, 0))
    cancel = threading.Event()
    before = analyse_cleanup(root, policy, cancel)
    assert chrome in _relative(tmp_path, (node for group in before.groups for node in group.nodes))
    sub = tmp_path / chrome / "sub"
    (sub / "kept.jpg").write_bytes(b"photo")
    os.utime(sub / "kept.jpg", (1_600_000_000, 1_600_000_000))
    folder = root
    for part in (*Path(chrome).parts, "sub"):
        folder = next(child for child in folder.children if child.name == part)
    assert refill(folder, scan(sub).root) is not None
    after = analyse_cleanup(root, policy, cancel, previous=before, changed=(folder,))
    suggested = _relative(tmp_path, (node for group in after.groups for node in group.nodes))
    assert not any(path == chrome or path.startswith(chrome + "/") or chrome.startswith(path + "/")
                   for path in suggested)


def test_line_media_and_old_version_stay_inventory_and_its_webview_caches_are_suggested(tmp_path):
    from je_file_tree.core.app_storage import app_storage

    _fill(tmp_path, "AppData/Local/LINE/Cache/ed93/1309", b"chat photo", "m")
    _fill(tmp_path, "AppData/Local/LINE/bin/old", b"previous", "LINE.exe")
    _fill(tmp_path, "AppData/Local/LINE/bin/current", b"running", "LINE.exe")
    _fill(tmp_path, "AppData/Roaming/LINE/WebView2/EBWebView/Default/Code Cache/js", b"compiled", "index")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    found = find_cleanup(root)
    suggested = _relative(tmp_path, (node for group in found for node in group.nodes))
    assert "AppData/Roaming/LINE/WebView2/EBWebView/Default/Code Cache" in suggested
    assert not any(path.startswith("AppData/Local/LINE") for path in suggested)
    rows = {Path(row.node.path).relative_to(tmp_path).as_posix(): row
            for row in app_storage(root, found, CleanupPolicy(), threading.Event())}
    assert (rows["AppData/Local/LINE/Cache"].app, rows["AppData/Local/LINE/Cache"].rule) == ("LINE", "chat_media")
    assert rows["AppData/Local/LINE/bin/old"].rule == "old_version" and rows["AppData/Local/LINE/bin/old"].informational
    assert "AppData/Local/LINE/bin/current" not in rows
