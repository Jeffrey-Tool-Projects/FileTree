"""Read-only application storage from a captured tree, separate from removal eligibility."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import PurePath
import threading

from je_file_tree.core.cache_retention import CACHE_RULES, cache_product
from je_file_tree.core.cleanup import CleanupGroup, _policy_boundaries, personal_storage_root
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way

_MEDIA = ("appdata/roaming/adobe/common", "library/application support/adobe/common")
_ADOBE_SUFFIXES = (".pek", ".cfa", ".ims")
_RULE_APPS = {"teams_web": "Teams", "unity_upm": "Unity", "cuda_jit": "NVIDIA CUDA", "cupy_kernel": "CuPy",
              "chat_caches": "Telegram"}
# Folders shown only as inventory: their names alone cannot prove the contents are regenerable or held
# elsewhere (a "CacheClip" folder may be personal; .dropbox.cache can hold the only local copy).
_INVENTORY_FOLDERS = {"cacheclip": ("DaVinci Resolve", "cache_render"), ".dropbox.cache": ("Dropbox", "sync_retained")}
# Inventory by the folder's last path names. Checked on an installed LINE 26.7 (Windows, 2026-12-18): Cache holds
# hashed folders of chat pictures and files (288 MB there), which LINE may no longer offer for download once they
# expire on its servers; bin/old is the previous program version the updater kept beside bin/current (134 MB).
_INVENTORY_PATHS = {("appdata", "local", "line", "cache"): ("LINE", "chat_media"),
                    ("appdata", "local", "line", "bin", "old"): ("LINE", "old_version")}
_APP_NAMES = {
    "slack": "Slack", "steam": "Steam", "epicgameslauncher": "Epic Games Launcher",
    "teams": "Teams", "spotify": "Spotify", "com.spotify.client": "Spotify",
    "battle.net": "Battle.net", "zoom": "Zoom", "com.microsoft.teams": "Teams",
    "code": "VS Code", "code - insiders": "VS Code Insiders", "vscodium": "VSCodium",
    "discord": "Discord", "us.zoom.xos": "Zoom", "com.apple.dt.xcode": "Xcode", "unity": "Unity",
    "npm-cache": "npm", ".npm": "npm", "pip": "pip", "firefox": "Firefox", "chrome": "Chrome",
    "edge": "Edge", "microsoft-edge": "Edge", "google-chrome": "Chrome", "brave-browser": "Brave",
    "chromium": "Chromium", "vivaldi": "Vivaldi", "jetbrains": "JetBrains",
}


@dataclass(frozen=True, slots=True)
class StorageRow:
    node: Node
    app: str
    rule: str
    informational: bool = False


def application_hint(node: Node, key: str) -> str:
    """Infer an application or project from the scanned path, without opening it."""
    if not node.path:
        return ""
    parts = PurePath(node.path).parts
    product = cache_product(node.path) if key in CACHE_RULES else _RULE_APPS.get(key)
    if product:
        return product
    if key == "build_output":
        return str(PurePath(node.path).parent)
    for part in reversed(parts):
        if name := _APP_NAMES.get(part.casefold()):
            return name
    for i, part in enumerate(parts[:-1]):
        if part.casefold() in ("roaming", "local", ".config", "application support", "caches", ".cache"):
            return parts[i + 1]
    return ""


def _inventory_path(node: Node) -> tuple[str, str] | None:
    parts = tuple(part.casefold() for part in PurePath(node.path or "").parts)
    for names, inventory in _INVENTORY_PATHS.items():
        if parts[-len(names):] == names:
            return inventory
    return None


def _special(node: Node) -> StorageRow | None:
    if node.is_dir:
        if reason := personal_storage_root(node):
            return StorageRow(node, "Apple" if reason == "cache_backup" else "Apple Mail", reason, True)
        if inventory := _INVENTORY_FOLDERS.get(node.name.casefold()) or _inventory_path(node):
            return StorageRow(node, inventory[0], inventory[1], True)
    elif node.name.casefold().endswith(_ADOBE_SUFFIXES):
        parent = PurePath(node.path).parent
        if parent.name.casefold() in ("peak", "media cache files"):
            base = "/" + parent.parent.as_posix().casefold()
            if any(base.endswith("/" + suffix) for suffix in _MEDIA):
                return StorageRow(node, "Adobe Premiere", "cache_media", True)
    return None


def app_storage(root: Node, groups: list[CleanupGroup], policy: CleanupPolicy,
                cancel: threading.Event) -> list[StorageRow] | None:
    """Stop at each accounted subtree. Never expose report rows as deletion targets."""
    blocked, omitted = _policy_boundaries(root, policy, cancel)
    matched = {node: group.key for group in groups for node in group.nodes}
    partial: dict[Node, StorageRow] = {}
    rows = []
    stack = [root]
    visited = 0
    while stack:
        if visited % PACE_EVERY == 0:
            give_way()
            if cancel.is_set():
                return None
        visited += 1
        node = stack.pop()
        if node.is_link or node.error or node in omitted:
            continue
        if not node.name and node.parent is None:
            stack.extend(node.children)
            continue
        # Split only branches containing exclusions. Keep the original classification
        # for each remaining subtree, including loose files under a backup folder.
        inherited = partial.get(node.parent)
        special = replace(inherited, node=node) if inherited else _special(node)
        if node in blocked:
            if special:
                partial[node] = special
        elif special:
            rows.append(special)
            continue
        elif key := matched.get(node):
            rows.append(StorageRow(node, application_hint(node, key), key))
            continue
        stack.extend(node.children)
    return rows
