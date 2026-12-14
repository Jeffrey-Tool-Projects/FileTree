"""Read-only application storage from a captured tree, separate from removal eligibility."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import PurePath
import threading

from je_file_tree.core.cleanup import CleanupGroup, _policy_boundaries, personal_storage
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way

_MEDIA = ("appdata/roaming/adobe/common", "library/application support/adobe/common")
_ADOBE_SUFFIXES = (".pek", ".cfa", ".ims")
_APP_NAMES = {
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


def _app(node: Node, key: str) -> str:
    parts = PurePath(node.path).parts
    if key == "build_output":
        return str(PurePath(node.path).parent)
    for part in reversed(parts):
        if name := _APP_NAMES.get(part.casefold()):
            return name
    for i, part in enumerate(parts[:-1]):
        if part.casefold() in ("roaming", "local", ".config", "application support", "caches", ".cache"):
            return parts[i + 1]
    return ""


def _special(node: Node) -> StorageRow | None:
    if node.is_dir:
        if (node.parent is not None and node.parent.name
                and os.path.basename(node.name).casefold() not in ("backup", "mail downloads")):
            return None
        if reason := personal_storage(node.path):
            return StorageRow(node, "Apple" if reason == "cache_backup" else "Apple Mail", reason, True)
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
        if node not in blocked and (special := _special(node)):
            rows.append(special)
        elif node not in blocked and (key := matched.get(node)):
            rows.append(StorageRow(node, _app(node, key), key))
        elif node.is_dir:
            stack.extend(node.children)
    return rows
