"""Clean-up 3.0 rules match only regenerable caches; policy filters only ever remove suggestions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_cleanup import age_tree
from je_file_tree.core.cleanup import DETAILS, CleanupRisk, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, SuggestionFilter, load_policy
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog

_CACHES = {
    "media_caches": {"Projects/Film/CacheClip"},
    "chat_caches": {"AppData/Roaming/Telegram Desktop/tdata/user_data/media_cache",
                    "AppData/Roaming/Telegram Desktop/tdata/user_data#2/cache"},
    "sync_caches": {"Dropbox/.dropbox.cache"},
}
# Personal data, account keys, synced files and model weights beside the caches must never be suggested.
_KEPT = {"AppData/Roaming/Telegram Desktop/tdata/key_datas_folder", "AppData/Roaming/Telegram Desktop/tdata/D877F783",
         "Dropbox/Documents", "Projects/Film/Footage", "AppData/Roaming/Adobe/Common/Media Cache Files",
         ".ollama/models", ".cache/huggingface/hub", "Saved Games/Game", "AppData/Roaming/obs-studio/basic"}


def _fill(root: Path, relative: str, payload: bytes = b"cache") -> None:
    folder = root / relative
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "data.bin").write_bytes(payload)


def test_new_rules_find_only_their_caches_and_stay_manual(tmp_path):
    for relative in set.union(*_CACHES.values()) | _KEPT | {"AppData/Roaming/obs-studio/logs"}:
        _fill(tmp_path, relative)
    age_tree(tmp_path)
    groups = {group.key: group for group in find_cleanup(scan(tmp_path).root)}
    for key, expected in _CACHES.items():
        found = {Path(node.path).relative_to(tmp_path).as_posix() for node in groups[key].nodes}
        assert found == expected, key
        assert DETAILS[key].level == CleanupRisk.MANUAL and DETAILS[key].rebuildable
    logs = {Path(node.path).relative_to(tmp_path).as_posix() for node in groups["updater_and_logs"].nodes}
    assert "AppData/Roaming/obs-studio/logs" in logs
    suggested = {Path(node.path).relative_to(tmp_path).as_posix() for group in groups.values() for node in group.nodes}
    assert not any(kept == path or path.startswith(kept + "/") or kept.startswith(path + "/")
                   for kept in _KEPT for path in suggested)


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
