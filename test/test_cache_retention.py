"""Cache retention follows the product, never a profile name or an unrelated ancestor."""

import json
from pathlib import Path
import threading

import pytest

from je_file_tree.core.cache_retention import PRODUCTS
from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting, load_policy
from je_file_tree.core.custom_rules import CustomRule
from je_file_tree.core.incremental_cleanup import analyse_cleanup
from je_file_tree.core.scanner import scan
from test_cleanup import OLD, age_tree


def test_retention_roundtrip_and_strict_import():
    policy = CleanupPolicy(app_days=(("Discord", 90), ("Slack", 0)))
    assert load_policy(policy.dumps()) == policy.built_in() == policy
    assert json.loads(CleanupPolicy().dumps())["version"] == 1
    custom = CleanupPolicy(custom=(CustomRule("Mine", ("Cache/Old",), ("*.bak",), "Saved", 12),),
                           app_days=policy.app_days)
    assert load_policy(custom.dumps()) == custom
    assert custom.built_in() == policy
    for invalid in ({"unknown": 10}, {"Discord": True}, {"Slack": -1}, {"Chrome": 36501}, []):
        with pytest.raises(ValueError):
            load_policy(json.dumps(dict(json.loads(policy.dumps()), app_days=invalid)))


def test_retained_cache_blocks_nested_dump_and_expires_during_incremental_scan(tmp_path):
    for path in ("AppData/Roaming/Discord/GPUCache", "AppData/Roaming/Slack/GPUCache",
                 "AppData/Local/Google/Chrome/User Data/Discord/Cache", "AppData/Local/Unknown/GPUCache"):
        folder = tmp_path / path
        folder.mkdir(parents=True)
        (folder / "discard.dmp").write_bytes(b"1")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    policy = CleanupPolicy((RuleSetting("app_caches", True, 60),),
                           app_days=(("Discord", 120), ("Slack", 7), ("Chrome", 30)))
    cancel = threading.Event()
    now = OLD + 90 * 86400
    before = analyse_cleanup(root, None, cancel, now=now)
    assert sum(len(g.nodes) for g in before.groups) == 4
    current = analyse_cleanup(root, policy, cancel, previous=before, changed=(), now=now)
    assert current.groups == find_cleanup(root, policy=load_policy(policy.dumps()), now=now)
    assert {n.parent.name for g in current.groups for n in g.nodes} == {"Slack", "Discord", "Unknown"}
    assert all("Roaming/Discord" not in Path(n.path).as_posix() for g in current.groups for n in g.nodes)
    assert current.expires == OLD + 120 * 86400
    later = analyse_cleanup(root, policy, cancel, previous=current, changed=(), now=current.expires)
    assert sum(len(g.nodes) for g in later.groups) == 4


def test_shorter_override_cannot_enable_a_disabled_rule(tmp_path):
    folder = tmp_path / ".config/Slack/GPUCache"
    folder.mkdir(parents=True)
    (folder / "data").write_bytes(b"1")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    for enabled in (True, False):
        policy = CleanupPolicy((RuleSetting("app_caches", enabled, 90),), app_days=(("Slack", 5),))
        assert bool(find_cleanup(root, policy=policy, now=OLD + 10 * 86400)) == enabled


def test_scan_inside_retained_cache_skips_dumps_even_with_multiple_roots(tmp_path):
    from je_file_tree.core.multi_scan import scan_roots

    folder = tmp_path / "AppData/Roaming/Discord/GPUCache/nested/.config/Slack"
    other = tmp_path / "another"
    for path in (folder, other):
        path.mkdir(parents=True)
        (path / "error.dmp").write_bytes(b"1")
    age_tree(tmp_path)
    policy = CleanupPolicy(app_days=(("Discord", 120),))
    for root, expected in ((scan(folder).root, []), (scan_roots([folder, other]).root, [other / "error.dmp"])):
        groups = find_cleanup(root, policy=policy, now=OLD + 90 * 86400)
        assert [Path(node.path) for group in groups for node in group.nodes] == expected

_CACHE_PATHS = {
    "Brave": ".cache/BraveSoftware/Brave-Browser/Default/Cache",
    "Chrome": "AppData/Local/Google/Chrome/User Data/Slack/Cache",
    "Chromium": ".cache/chromium/Default/Cache",
    "Discord": "AppData/Roaming/discord/Cache/Cache_Data",
    "Edge": "Library/Caches/Microsoft Edge/Default/Cache",
    "Epic Games Launcher": "AppData/Local/EpicGamesLauncher/Saved/webcache_4430",
    "Firefox": ".cache/mozilla/firefox/Discord/cache2",
    "Opera": "AppData/Roaming/Opera Software/Opera Stable/Cache",
    "Safari": "Library/Caches/com.apple.Safari",
    "Slack": ".config/Slack/GPUCache",
    "Spotify": "Library/Caches/com.spotify.client",
    "Steam": "Steam/appcache/httpcache",
    "Teams": "AppData/Roaming/Microsoft/Teams/Cache",
    "VS Code": "AppData/Roaming/Code/CachedData",
    "VS Code Insiders": ".config/Code - Insiders/CachedData",
    "VSCodium": "AppData/Roaming/VSCodium/CachedExtensionVSIXs",
    "Vivaldi": "Library/Caches/Vivaldi/Default/Cache",
    "Zoom": "Library/Caches/us.zoom.xos",
}


@pytest.mark.parametrize("app", PRODUCTS)
def test_every_product_has_a_recognized_cache_and_independent_threshold(tmp_path, app):
    from je_file_tree.core.app_storage import application_hint

    folder = tmp_path / _CACHE_PATHS[app]
    folder.mkdir(parents=True)
    (folder / "data").write_bytes(b"1")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    policy = CleanupPolicy(app_days=((app, 100),))
    assert not find_cleanup(root, policy=policy, now=OLD + 99 * 86400)
    group, = find_cleanup(root, policy=policy, now=OLD + 100 * 86400)
    node, = group.nodes
    assert Path(node.path) == folder
    assert application_hint(node, group.key) == app
    assert group.details.age_for(node.path) == 100

def test_parent_cannot_claim_a_retained_cache(tmp_path):
    folder = tmp_path / "AppData/Local/Temp/work/.config/Slack/GPUCache"
    folder.mkdir(parents=True)
    (folder / "error.dmp").write_bytes(b"1")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    now = OLD + 90 * 86400
    assert any(group.key == "temp" for group in find_cleanup(root, now=now))
    policy = CleanupPolicy(app_days=(("Slack", 120),))
    assert find_cleanup(root, policy=policy, now=now) == []


@pytest.mark.parametrize(("base", "approved"), [
    ("AppData/Local/EpicGamesLauncher/Saved", {"webcache", "webcache_4147", "webcache_4430"}),
    ("Library/Caches/com.epicgames.EpicGamesLauncher", {"webcache"}),
])
def test_epic_uses_only_documented_cache_names(tmp_path, base, approved):
    from je_file_tree.core.cleanup import RebuildableMatcher

    for name in ("webcache", "webcache_4147", "webcache_4430", "webcache_9999", "webcache-backup", "SaveGames"):
        folder = tmp_path / base / name
        folder.mkdir(parents=True)
        (folder / "content").write_bytes(b"1")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    group, = find_cleanup(root)
    assert group.key == "app_caches"
    assert {n.name for n in group.nodes} == approved
    inventory = RebuildableMatcher()
    assert {n.name for n in root.iter_nodes() if inventory.matches(n)} == approved
    policy = CleanupPolicy(app_days=(("Epic Games Launcher", 120),))
    assert not find_cleanup(root, policy=policy, now=OLD + 90 * 86400)
    assert all((tmp_path / base / name / "content").is_file() for name in approved)
