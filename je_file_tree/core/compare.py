"""Compare a scan with one saved earlier: the JSON that Export → Folder tree (JSON) writes.

Folders are matched by their path below the scanned folder (case-insensitive where the file system
is, see ``os.path.normcase``), so a scan can also be compared with a copy of the same tree elsewhere,
such as a backup.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from je_file_tree.core.export import JSON_FORMAT
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way


class SavedScanError(ValueError):
    """A saved scan could not be read or the scans cannot be compared."""


@dataclass(frozen=True, slots=True)
class SavedFolder:
    """One folder of a saved scan: its path below the scanned folder (``""`` for that folder) and its size."""

    path: str
    size: int
    depth: int = 0


@dataclass(frozen=True, slots=True)
class SavedScan:
    """A saved scan: the folder scanned, when it was saved (ISO 8601, ``""`` if unknown) and its folders."""

    root: str | None
    saved: str
    folders: dict[str, SavedFolder]  # relative keys, scoped by source for combined scans
    max_depth: int | None = None
    partial: bool = False

    @property
    def size(self) -> int:
        """The size of the scanned folder then."""
        top = self.folders.get("")
        return top.size if top is not None else 0


@dataclass(frozen=True, slots=True)
class FolderChange:
    """A changed folder. A missing side is None. Only a live scan supplies a node."""

    path: str
    node: Node | None
    before: int | None
    after: int | None

    @property
    def change(self) -> int:
        """How much it grew (negative when it shrank)."""
        return (self.after or 0) - (self.before or 0)


def folder_key(path: str) -> str:
    """The key that matches a folder path below the scanned folder across scans."""
    return os.path.normcase(path.replace("\\", "/").strip("/")).replace("\\", "/")


def load_saved(file: str | os.PathLike[str]) -> SavedScan:
    """Read a saved scan; ``SavedScanError`` (with the reason) when the file is not one."""
    try:
        document = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SavedScanError(str(error)) from error
    except RecursionError as error:
        raise SavedScanError("the folders are nested too deeply") from error
    if not isinstance(document, dict) or document.get("format") != JSON_FORMAT:
        raise SavedScanError(f"not a FileTree scan (no \"format\": \"{JSON_FORMAT}\")")
    top = document.get("root")
    if not isinstance(top, dict) or not isinstance(top.get("name"), str):
        raise SavedScanError("the scan has no root folder")
    saved = document.get("saved")
    virtual = top.get("virtual", False)
    if not isinstance(virtual, bool) or virtual and top["name"] != "" or not virtual and not top["name"]:
        raise SavedScanError("invalid virtual root marker/name")
    limit = document.get("max_depth")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise SavedScanError("invalid maximum folder depth")
    partial = _partial(document)
    folders, depth, errors = _folders_of(top, limit)
    return SavedScan(None if virtual else top["name"], saved if isinstance(saved, str) else "",
                     folders, depth, partial or errors)


def _partial(document: dict[str, Any]) -> bool:
    partial = document.get("partial", False)
    history = document.get("history", {})
    if not isinstance(history, dict) or not isinstance(partial, bool):
        raise SavedScanError("invalid scan coverage")
    incomplete = history.get("incomplete", False)
    if not isinstance(incomplete, bool):
        raise SavedScanError("invalid history coverage")
    return partial or incomplete


def _child_key(parent: str, name: str, virtual: bool) -> str:
    """Keep each absolute source distinct from the virtual total and from nested source paths."""
    if virtual:
        return os.path.normcase(name) + "\0"
    return f"{parent}/{folder_key(name)}" if parent else folder_key(name)


def _folders_of(top: dict[str, Any], limit: int | None) -> tuple[dict[str, SavedFolder], int | None, bool]:
    """Older exports lack a depth limit but still count subfolders below the last exported level."""
    folders: dict[str, SavedFolder] = {}
    stack = [(top, "", "", 0)]
    deepest = 0
    inferred = -1
    errors = False
    while stack:
        entry, path, key, depth = stack.pop()
        where = path or top["name"]
        if key in folders:
            raise SavedScanError(f"ambiguous folder path: {where!r}")
        if limit is not None and depth > limit:
            raise SavedScanError("folder beyond the maximum depth")
        folders[key] = SavedFolder(path, _size_of(entry, where), depth)
        errors |= entry.get("error") is not None
        children = _children_of(entry, where)
        deepest = max(deepest, depth)
        count = entry.get("folders")
        if not children and type(count) is int and count > 0:
            if limit is not None and depth < limit:
                raise SavedScanError("missing subfolders before the maximum depth")
            inferred = max(inferred, depth)
        for child in children:
            name = child["name"]
            stack.append((child, f"{path}/{name}" if path else name,
                          _child_key(key, name, entry is top and not top["name"]), depth + 1))
    if limit is None and inferred == deepest:
        limit = inferred
    return folders, limit, errors


def _size_of(entry: dict[str, Any], where: str) -> int:
    """A saved folder's size: a whole number of bytes, not negative (JSON ``true`` is not a size)."""
    size = entry.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise SavedScanError(f"folder {where!r} has no valid size")
    return size


def _children_of(entry: dict[str, Any], where: str) -> list[dict[str, Any]]:
    """A saved folder's subfolders: a list of objects that each have a name."""
    children = entry.get("children", [])
    if not isinstance(children, list):
        raise SavedScanError(f"folder {where!r} has invalid children")
    for child in children:
        if not isinstance(child, dict) or not isinstance(child.get("name"), str) or not child["name"]:
            raise SavedScanError(f"folder {where!r} has a child without a name")
    return children


def comparison_depth(*scans: SavedScan, max_depth: int | None = None) -> int | None:
    """The shallowest requested or recorded limit, or None when all levels are available."""
    if max_depth is not None and (type(max_depth) is not int or max_depth < 0):
        raise ValueError("expected a non-negative folder depth")
    for saved in scans:
        if saved.max_depth is not None and (max_depth is None or saved.max_depth < max_depth):
            max_depth = saved.max_depth
    return max_depth


def _change_order(row: FolderChange) -> tuple[int, str, str]:
    return -row.change, row.path.lower(), row.path


def compare_saved(before: SavedScan, after: SavedScan, *, max_depth: int | None = None) -> list[FolderChange]:
    """Compare two complete saved scans by folder, without looking up any recorded path."""
    if before.partial or after.partial:
        raise SavedScanError("cannot compare incomplete saved scans")
    if (before.root is None) != (after.root is None):
        raise SavedScanError("cannot compare a combined scan with a single folder")
    depth = comparison_depth(before, after, max_depth=max_depth)
    changes = []
    for key, current in after.folders.items():
        give_way()
        if depth is not None and current.depth > depth:
            continue
        previous = before.folders.get(key)
        if previous is None or previous.size != current.size:
            changes.append(FolderChange(current.path, None, None if previous is None else previous.size, current.size))
    for key, previous in before.folders.items():
        give_way()
        if key not in after.folders and (depth is None or previous.depth <= depth):
            changes.append(FolderChange(previous.path, None, previous.size, None))
    changes.sort(key=_change_order)
    return changes


def compare(root: Node, saved: SavedScan) -> list[FolderChange]:
    """Every folder that changed since ``saved``: the biggest growth first, the biggest shrink last."""
    changes: list[FolderChange] = []
    seen: set[str] = set()
    stack = [(root, "", "", 0)]
    while stack:
        give_way()
        folder, path, key, depth = stack.pop()
        seen.add(key)
        before = saved.folders.get(key)
        if before is None or before.size != folder.size:
            changes.append(FolderChange(path, folder, None if before is None else before.size, folder.size))
        if depth == saved.max_depth:
            continue
        for child in folder.children:
            if child.is_dir and not child.is_link:
                stack.append((child, f"{path}/{child.name}" if path else child.name,
                              _child_key(key, child.name, folder is root and not root.name), depth + 1))
    changes.extend(FolderChange(gone.path, None, gone.size, None)
                   for key, gone in saved.folders.items() if key not in seen)
    changes.sort(key=_change_order)
    return changes
