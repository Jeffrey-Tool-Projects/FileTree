"""Compare a scan with one saved earlier: the JSON that Export → Folder tree (JSON) writes.

Folders are matched by their path below the scanned folder (case-insensitive where the file system
is, see ``os.path.normcase``), so a scan can also be compared with a copy of the same tree elsewhere,
such as a backup.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
from collections.abc import Callable, Container, Iterator
from dataclasses import InitVar, dataclass, field
from pathlib import Path
from typing import Any

from je_file_tree.core._scan_json import decode_nested
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.export import JSON_FORMAT, ReportInput
from je_file_tree.core.node import PACE_EVERY, Node
from je_file_tree.core.pacing import give_way, paced_entries

_UNUSED_EXPORT_FIELDS = frozenset(("allocated", "modified", "accounted_size", "accounted_allocated", "files"))
_MAX_NESTED_PATH_BYTES = 512 << 20


class SavedScanError(ValueError):
    """A saved scan could not be read or the scans cannot be compared."""


class ComparisonCancelledError(Exception):
    """The caller stopped reading or comparing a saved scan."""


def _check(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise ComparisonCancelledError


@dataclass(frozen=True, slots=True)
class SavedFolder:
    """One folder of a saved scan: its path below the scanned folder (``""`` for that folder) and its size."""

    path: str
    size: int
    depth: int = 0
    _parent: str | None = field(default=None, kw_only=True, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SavedScan:
    """A saved scan: the folder scanned, when it was saved (ISO 8601, ``""`` if unknown) and its folders."""

    root: str | None
    saved: str
    folders: dict[str, SavedFolder]  # relative keys, scoped by source for combined scans
    max_depth: int | None = None
    partial: bool = False
    omissions: frozenset[str] = frozenset()
    source: ReportInput | None = field(default=None, repr=False, compare=False)
    _unknown: frozenset[str] = field(init=False, repr=False, compare=False)
    _check_cancel: InitVar[Callable[[], None] | None] = field(default=None, kw_only=True)

    def __post_init__(self, _check_cancel: Callable[[], None] | None) -> None:
        object.__setattr__(self, "_unknown", _unknown_totals(self, _check_cancel))

    def check_scope(self, *, combined: bool) -> None:
        """Refuse a comparison between relative folder names and absolute source paths."""
        if (self.root is None) != combined:
            raise SavedScanError("cannot compare a combined scan with a single folder")

    def knows(self, key: str) -> bool:
        """Whether a folder's size or absence can be established within the exported depth."""
        if not self.partial:
            return True
        if not self.omissions or self.max_depth is not None or key in self._unknown:
            return False
        return key in self.folders or not _missing_below_error(key, self.omissions, self.folders)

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
        return _size_change(self.before, self.after)


def _size_change(before: int | None, after: int | None) -> int:
    return (after or 0) - (before or 0)


def _normcase(path: str) -> str:
    # Windows normcase makes a system call for every string. ASCII has no special casing rules.
    if os.name == "nt" and path.isascii():
        return path.replace("/", "\\").lower()
    return os.path.normcase(path)


def folder_key(path: str) -> str:
    """The key that matches a folder path below the scanned folder across scans."""
    return _normcase(path.replace("\\", "/").strip("/")).replace("\\", "/")


def _check_scan_file(info: os.stat_result, expected: os.stat_result | None) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise SavedScanError("expected a regular scan file")
    if expected is not None and not os.path.samestat(expected, info):
        raise SavedScanError("the scan file was replaced before it could be read")


def _check_input_root(resolved: str, input_root: Path | None) -> None:
    if input_root is not None and not Path(resolved).is_relative_to(input_root):
        raise SavedScanError(f"the scan file is outside the configured input directory {input_root}")


def select_scan_input(file: str | os.PathLike[str], *, input_root: Path | None = None,
                      max_bytes: int | None = None, expected: os.stat_result | None = None) -> ReportInput:
    """Record the resolved name and identity of a regular scan without opening it."""
    resolved = os.path.realpath(file, strict=True)
    _check_input_root(resolved, input_root)
    info = Path(resolved).stat()
    _check_scan_file(info, expected)
    if max_bytes is not None and info.st_size > max_bytes:
        raise SavedScanError("the file is too large")
    return ReportInput(resolved, info)


def read_selected_text(path: Path, selected: ReportInput, *, max_bytes: int | None = None,
                       cancel: threading.Event | None = None) -> tuple[str, ReportInput]:
    """Read the selected UTF-8 input, checking identity and length before returning a report source."""
    if os.path.realpath(path, strict=True) != selected.path:
        raise SavedScanError("the scan file was replaced before it could be read")
    listed = os.stat(selected.path)
    _check_scan_file(listed, selected.info)
    _check(cancel)

    def open_input(name: str, flags: int) -> int:
        return os.open(name, flags | getattr(os, "O_NONBLOCK", 0))

    with open(selected.path, "rb", opener=open_input) as stream:
        info = os.fstat(stream.fileno())
        _check_scan_file(info, listed)
        if max_bytes is not None and info.st_size > max_bytes:
            raise SavedScanError("the file is too large")
        source = ReportInput(selected.path, info)
        data = bytearray()
        while len(data) <= info.st_size:
            _check(cancel)
            block = stream.read(min(1 << 20, info.st_size + 1 - len(data)))
            if not block:
                break
            data.extend(block)
        if len(data) != info.st_size:
            raise SavedScanError("the file size changed while reading")
    _check(cancel)
    return data.decode("utf-8"), source


def _decode_saved(text: str, cancel: threading.Event | None) -> tuple[Any, int | None]:
    """Only the deep retry needs a budget for the paths expanded from short recorded names."""
    def comparison_fields(record: dict[str, Any]) -> dict[str, Any]:
        _check(cancel)
        if "allocated" not in record or "name" not in record:
            return record
        return {key: value for key, value in record.items() if key not in _UNUSED_EXPORT_FIELDS}

    try:
        return json.loads(text, object_hook=comparison_fields), None
    except RecursionError:
        _check(cancel)
    return decode_nested(text, comparison_fields, lambda: _check(cancel)), _MAX_NESTED_PATH_BYTES


def load_saved(file: str | os.PathLike[str], *, max_bytes: int | None = None,
               cancel: threading.Event | None = None, expected: os.stat_result | ReportInput | None = None,
               input_root: Path | None = None) -> SavedScan:
    """Read a regular file, checking its identity, byte limit and optional resolved input directory."""
    _check(cancel)
    try:
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 0):
            raise SavedScanError("invalid scan file size limit")
        if isinstance(expected, ReportInput):
            selected = expected
            _check_input_root(selected.path, input_root)
        else:
            selected = select_scan_input(file, input_root=input_root, expected=expected)
        text, source = read_selected_text(Path(file), selected, max_bytes=max_bytes, cancel=cancel)
        document, path_budget = _decode_saved(text, cancel)
        del text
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
    folders, depth, omissions = _folders_of(top, limit, cancel, path_budget)
    return SavedScan(None if virtual else top["name"], saved if isinstance(saved, str) else "",
                     folders, depth, partial or bool(omissions), omissions, source=source,
                     _check_cancel=lambda: _check(cancel))


def _partial(document: dict[str, Any]) -> bool:
    partial = document.get("partial", False)
    history = document.get("history", {})
    if not isinstance(history, dict) or not isinstance(partial, bool):
        raise SavedScanError("invalid scan coverage")
    incomplete = history.get("incomplete", False)
    if not isinstance(incomplete, bool):
        raise SavedScanError("invalid history coverage")
    return partial or incomplete


def child_key(parent: str, name: str, virtual: bool = False) -> str:
    """Add one recorded name. A literal backslash in a POSIX name stays within that level."""
    component = _normcase(name)
    if virtual:
        return component + "\0"
    return f"{parent}/{component}" if parent else component


def _remaining_path_bytes(budget: int, path: str, key: str) -> int:
    budget -= sys.getsizeof(path, 4 * len(path))
    if key is not path:
        budget -= sys.getsizeof(key, 4 * len(key))
    if budget < 0:
        raise SavedScanError("the expanded folder paths are too large")
    return budget


def _folders_of(top: dict[str, Any], limit: int | None, cancel: threading.Event | None,
                path_budget: int | None) -> tuple[dict[str, SavedFolder], int | None, frozenset[str]]:
    """Older exports lack a depth limit but still count subfolders below the last exported level."""
    folders: dict[str, SavedFolder] = {}
    stack = [(top, "", "", 0, "")]
    deepest = 0
    inferred = -1
    omissions: set[str] = set()
    while stack:
        give_way()
        _check(cancel)
        entry, path, key, depth, parent = stack.pop()
        where = path or top["name"]
        if key in folders:
            raise SavedScanError(f"ambiguous folder path: {where!r}")
        if limit is not None and depth > limit:
            raise SavedScanError("folder beyond the maximum depth")
        folders[key] = SavedFolder(path, _size_of(entry, where), depth, _parent=parent)
        if entry.get("error") is not None:
            omissions.add(key)
        children = entry.get("children", [])
        if not isinstance(children, list):
            raise SavedScanError(f"folder {where!r} has invalid children")
        deepest = max(deepest, depth)
        count = entry.get("folders")
        if not children and type(count) is int and count > 0:
            if limit is not None and depth < limit:
                raise SavedScanError("missing subfolders before the maximum depth")
            inferred = max(inferred, depth)
        for index, child in enumerate(children):
            if index % PACE_EVERY == 0:
                _check(cancel)
            name = _child_name(child, where)
            child_path = f"{path}/{name}" if path else name
            lookup = child_key(key, name, entry is top and not top["name"])
            if lookup == child_path:
                lookup = child_path
            if path_budget is not None:
                path_budget = _remaining_path_bytes(path_budget, child_path, lookup)
            stack.append((child, child_path, lookup, depth + 1, key))
    if limit is None and inferred == deepest:
        limit = inferred
    return folders, limit, frozenset(omissions)


def _size_of(entry: dict[str, Any], where: str) -> int:
    """A saved folder's size: a whole number of bytes, not negative (JSON ``true`` is not a size)."""
    size = entry.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise SavedScanError(f"folder {where!r} has no valid size")
    return size


def _child_name(child: object, where: str) -> str:
    if not isinstance(child, dict) or not isinstance(child.get("name"), str) or not child["name"]:
        raise SavedScanError(f"folder {where!r} has a child without a name")
    return child["name"]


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


def compare_saved(before: SavedScan, after: SavedScan, *, max_depth: int | None = None,
                  breakdown: bool = False, cancel: threading.Event | None = None) -> list[FolderChange]:
    """List changes between complete scans, largest growth first. A breakdown counts each byte once."""
    rows = iter_saved_changes(before, after, max_depth=max_depth, breakdown=breakdown, cancel=cancel)
    changes = sorted(rows, key=_change_order)
    _check(cancel)
    return changes


def iter_saved_changes(before: SavedScan, after: SavedScan, *, max_depth: int | None = None,
                       breakdown: bool = False, cancel: threading.Event | None = None) -> Iterator[FolderChange]:
    """Yield changes in scan order. A breakdown excludes visible subfolders from each folder's size."""
    _check(cancel)
    if before.partial or after.partial:
        raise SavedScanError("cannot compare incomplete saved scans")
    before.check_scope(combined=after.root is None)
    depth = comparison_depth(before, after, max_depth=max_depth)
    earlier = _direct_sizes(before, depth, cancel) if breakdown else {}
    later = _direct_sizes(after, depth, cancel) if breakdown else {}
    # Counting unmatched keys cut visits from 240,002 to 120,001 when all folders were still present.
    remaining = len(before.folders)
    for key, current in _visible_folders(after, depth, cancel):
        previous = before.folders.get(key)
        if previous is None:
            old_size = None
        else:
            remaining -= 1
            old_size = earlier.get(key, previous.size) if earlier else previous.size
        new_size = later.get(key, current.size) if later else current.size
        if old_size != new_size:
            yield FolderChange(current.path, None, old_size, new_size)
    if not remaining:
        return
    for key, previous in _visible_folders(before, depth, cancel):
        if key not in after.folders:
            old_size = earlier.get(key, previous.size) if earlier else previous.size
            yield FolderChange(previous.path, None, old_size, None)
            remaining -= 1
            if not remaining:
                _check(cancel)
                return


def _visible_folders(scan: SavedScan, depth: int | None,
                     cancel: threading.Event | None) -> Iterator[tuple[str, SavedFolder]]:
    _check(cancel)
    for key, folder in scan.folders.items():
        give_way()
        _check(cancel)
        if depth is None or folder.depth <= depth:
            yield key, folder
    _check(cancel)


def _direct_sizes(scan: SavedScan, depth: int | None, cancel: threading.Event | None) -> dict[str, int]:
    """Subtract each visible child's full size once. Leaves and folders at the cutoff keep their totals."""
    direct: dict[str, int] = {}
    for key, folder in _visible_folders(scan, depth, cancel):
        if not key:
            continue
        parent_key = _parent_key(key, folder)
        parent = scan.folders.get(parent_key)
        if parent is None or parent.depth + 1 != folder.depth:
            raise SavedScanError(f"folder {folder.path!r} has no matching parent")
        remaining = direct.get(parent_key, parent.size) - folder.size
        if remaining < 0:
            where = parent.path or scan.root or "the combined scan"
            raise SavedScanError(f"subfolder sizes exceed the size of {where!r}")
        direct[parent_key] = remaining
    if scan.root is None and depth != 0 and direct.get("", scan.size):
        raise SavedScanError("combined scan size does not match its sources")
    return direct


def _parent_key(key: str, folder: SavedFolder | None = None) -> str:
    """Reuse the indexed parent if it matches. A combined source ending in NUL belongs to the total."""
    if key.endswith("\0"):
        return ""
    end = key.rfind("/")
    if end <= 0:
        return ""
    parent = folder._parent if folder is not None else None
    if isinstance(parent, str) and len(parent) == end and key.startswith(parent):
        return parent
    return key[:end]


def _unknown_totals(scan: SavedScan, check_cancel: Callable[[], None] | None) -> frozenset[str]:
    unknown: set[str] = set()
    for omitted in scan.omissions:
        key = omitted
        while True:
            give_way()
            if check_cancel is not None:
                check_cancel()
            if key in unknown:
                break
            unknown.add(key)
            if not key:
                break
            key = _parent_key(key, scan.folders.get(key))
    return frozenset(unknown)


def _missing_below_error(key: str, omissions: Container[str], present: Container[str]) -> bool:
    if not omissions:
        return False
    while key:
        key = _parent_key(key)
        if key in present:
            return key in omissions
    return False


def compare(root: Node, saved: SavedScan, *, coverage: Coverage | None = None, interrupted: bool = False,
            cancel: threading.Event | None = None, max_depth: int | None = None,
            breakdown: bool = False) -> list[FolderChange]:
    """List reliable folder changes, largest growth first. Coverage must describe the current tree."""
    rows = iter_changes(root, saved, coverage=coverage, interrupted=interrupted, cancel=cancel,
                        max_depth=max_depth, breakdown=breakdown)
    changes = sorted(rows, key=_change_order)
    _check(cancel)
    return changes


def _live_folders(root: Node, limit: int | None, breakdown: bool, gaps: set[str], saved: SavedScan,
                  cancel: threading.Event | None) -> Iterator[tuple[Node, str, str, int]]:
    """Keep full sizes at the depth limit. Above it a breakdown excludes each visible child folder."""
    stack = [(root, "", "", 0)]
    while stack:
        give_way()
        _check(cancel)
        folder, path, key, depth = stack.pop()
        if folder.error is not None:
            gaps.add(key)
        size = folder.size
        if not breakdown or depth == limit:
            yield folder, path, key, size
        if depth == limit:
            continue
        for child in paced_entries(folder.children, cancel):
            if child.is_dir and not child.is_link:
                if breakdown:
                    size -= child.size
                stack.append((child, f"{path}/{child.name}" if path else child.name,
                              child_key(key, child.name, folder is root and not root.name), depth + 1))
            elif child.error is not None:
                # An unreadable entry might be the old directory. No descendants can be verified.
                failed = child_key(key, child.name, folder is root and not root.name)
                if failed in saved.folders:
                    gaps.add(failed)
        _check(cancel)
        if breakdown:
            if size < 0:
                raise SavedScanError(f"subfolder sizes exceed the size of {path or root.name!r}")
            yield folder, path, key, size


@dataclass(slots=True)
class _MissingBranch:
    """Cache one coverage decision for consecutive paths missing from the same tree.

    A folder absent from a scan cannot have recorded descendants in that scan. Only
    use this shortcut after checking membership. An unordered input just misses the cache.
    """

    lookup: Callable[[str], bool]
    prefix: str | None = None
    known: bool = False

    def knows(self, key: str) -> bool:
        """Whether the missing key lies beneath a fully enumerated parent."""
        if self.prefix is None or not key.startswith(self.prefix):
            self.known = self.lookup(key)
            self.prefix = key + "/"
        return self.known


def iter_changes(root: Node, saved: SavedScan, *, coverage: Coverage | None = None, interrupted: bool = False,
                 cancel: threading.Event | None = None, max_depth: int | None = None,
                 breakdown: bool = False) -> Iterator[FolderChange]:
    """After an interrupted scan, report changes only when the tree identifies the gaps."""
    _check(cancel)
    saved.check_scope(combined=root.path is None)
    coverage = coverage or coverage_of(root, cancel=cancel)
    if coverage is None:
        raise ComparisonCancelledError
    if interrupted and coverage.complete:
        return
    limit = comparison_depth(saved, max_depth=max_depth)
    direct = _direct_sizes(saved, limit, cancel) if breakdown else {}
    omissions: set[str] = set()
    seen: set[str] = set()
    added = _MissingBranch(saved.knows)
    for folder, path, key, size in _live_folders(root, limit, breakdown, omissions, saved, cancel):
        seen.add(key)
        before = saved.folders.get(key)
        earlier = None if before is None else direct.get(key, before.size)
        known = added.knows(key) if before is None and saved.partial else saved.knows(key)
        if known and folder not in coverage.unsafe and earlier != size:
            yield FolderChange(path, folder, earlier, size)
    _check(cancel)
    seen.update(omissions)
    removed = _MissingBranch(lambda key: not _missing_below_error(key, omissions, seen))
    for key, gone in _visible_folders(saved, limit, cancel):
        if key not in seen and saved.knows(key) and (not omissions or removed.knows(key)):
            yield FolderChange(gone.path, None, direct.get(key, gone.size), None)
    _check(cancel)
