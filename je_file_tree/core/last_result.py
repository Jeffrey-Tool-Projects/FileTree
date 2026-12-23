"""The last complete scan of a folder, kept in one local file so that it can be shown again at once.

Off unless the user turns it on: unlike the local index (``core/scan_index.py``) the file holds the name of
every entry. It never leaves the computer, only the latest few folders are kept, and a saved entry carries
no authority over files: every operation compares the entry on disk with its recorded identity first.

The tree is stored as columns (names, sizes, times ...) in the order the tree is walked, packed with zlib.
Measured 2026-12-23 on the Windows folder (337,573 entries, warm cache): scanning 10.1 s, saving 0.7 s,
opening 0.5 s, 12.1 MiB on disk.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import stat
import struct
import sys
import tempfile
import threading
import time
import zlib
from array import array
from dataclasses import dataclass, field
from pathlib import Path

from je_file_tree.core.hard_links import account_hard_links
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.scan_index import check_index_path
from je_file_tree.core.scanner import ScanCancelledError, ScanResult
from je_file_tree.core.snapshot import PLAIN_LENGTH, TIMED_LENGTH, unpack_snapshot
from je_file_tree.core.windows_journal import JournalPoint

KEEP = 5  # folders whose last result is kept
MAX_FILE = 256 << 20  # one packed result; a larger one is not kept
MAX_RAW = 4 << 30  # what a file may claim to unpack to
SUFFIX = ".result"
_MAGIC = b"FileTree result 1\n"
_LENGTH = struct.Struct("<I")
_MAX_HEAD = 64 << 10
_PACE = 4096  # entries between two pauses for the window
# Entry flags; ``_PLAIN`` and ``_TIMED`` say which snapshot record belongs to it, ``_COUNTED`` that it is one file.
_FOLDER, _LINK, _PLAIN, _TIMED, _COUNTED = 1, 2, 4, 8, 16
_COLUMNS = (("size", "q"), ("allocated", "q"), ("modified", "d"), ("files", "q"), ("folders", "q"),
            ("children", "q"), ("flags", "B"), ("owner", "I"))
_BLOCKS = ("names", "snapshots", *(name for name, _code in _COLUMNS), "rest")


class SavedResultError(ValueError):
    """The file is not a usable saved result."""


@dataclass(frozen=True, slots=True)
class SavedHead:
    """What a saved result says about itself, read without its entries."""

    file: Path
    root: str
    scope: str
    saved: float
    elapsed: float  # how long the last complete scan took
    entries: int
    point: JournalPoint | None
    reader: str
    counted: bool
    blocks: tuple[tuple[int, int], ...]  # packed and unpacked length of each block
    digest: str
    start: int


@dataclass(slots=True)
class Captured:
    """A tree copied into columns; packing and writing it can wait until the result is on screen."""

    root: str
    scope: str
    saved: float
    elapsed: float
    point: JournalPoint | None
    reader: str
    counted: bool
    names: list[str] = field(default_factory=list)
    snapshots: list[bytes] = field(default_factory=list)
    columns: dict[str, array] = field(default_factory=dict)
    rest: dict[str, object] = field(default_factory=dict)


def capture(result: ScanResult, scope: str, point: JournalPoint | None, *, elapsed: float | None = None,
            cancel: threading.Event | None = None) -> Captured | None:
    """Copy a complete scan into columns; None when canceled or when it is not one folder's scan."""
    root = result.root
    if root.path is None or root.parent is not None or root.snapshot is None:
        return None
    taken = Captured(root.path, scope, time.time(), result.elapsed if elapsed is None else elapsed, point,
                     result.reader, result.hard_links is not None)
    owners: dict[object, int] = {}
    errors: dict[int, str] = {}
    columns = taken.columns = {name: array(code) for name, code in _COLUMNS}
    size, allocated, modified, files, folders, children, flags, owned = columns.values()
    names, snapshots = taken.names, taken.snapshots
    stack = [root]
    while stack:
        node = stack.pop()
        if len(names) % _PACE == 0:
            if cancel is not None and cancel.is_set():
                return None
            give_way()
        if node.error is not None:
            errors[len(names)] = node.error
        names.append(node.name)
        size.append(node.size)
        allocated.append(node.allocated)
        modified.append(node.modified)
        owner = node.owner
        owned.append(0 if owner is None else owners.setdefault(owner, len(owners) + 1))
        flag = _LINK if node.is_link else 0
        if node.snapshot is not None:
            snapshots.append(node.snapshot)
            flag |= _PLAIN if len(node.snapshot) == PLAIN_LENGTH else _TIMED
        if node.is_dir:
            flag |= _FOLDER
            files.append(node.file_count)
            folders.append(node.dir_count)
            children.append(len(node.children))
            stack.extend(reversed(node.children))
        elif node.file_count:
            flag |= _COUNTED
        flags.append(flag)
    taken.rest = {"errors": result.errors, "warnings": result.warnings, "entry_errors": list(errors.items()),
                  "owners": [owner.hex() if isinstance(owner, bytes) else owner for owner in owners]}
    return taken


class LastResults:
    """The saved results in one application-owned folder, newest ``KEEP`` folders only."""

    def __init__(self, directory: str | os.PathLike[str]) -> None:
        self.directory = Path(directory)

    def _file(self, root: str) -> Path:
        key = os.path.normcase(os.path.normpath(root)).encode("utf-8", "surrogatepass")
        return self.directory / (hashlib.blake2b(key, digest_size=20).hexdigest() + SUFFIX)

    def files(self) -> list[Path]:
        """The saved results' own files, newest first; anything else in the folder is left alone."""
        found = []
        try:
            entries = list(self.directory.iterdir())
        except OSError:
            return []
        for path in entries:
            stem = path.name.removesuffix(SUFFIX)
            if path.name.endswith(SUFFIX) and len(stem) == 40 and set(stem) <= set("0123456789abcdef"):  # noqa: PLR2004
                try:
                    info = path.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    found.append((info.st_mtime, path))
        return [path for _time, path in sorted(found, reverse=True)]

    def usage(self) -> tuple[int, int]:
        """How many results are kept and the bytes they take."""
        sizes = []
        for path in self.files():
            try:
                sizes.append(path.lstat().st_size)
            except OSError:
                continue
        return len(sizes), sum(sizes)

    def clear(self) -> None:
        """Remove every saved result (FileTree's own files only)."""
        check_index_path(self.directory / "result")
        for path in self.files():
            path.unlink(missing_ok=True)

    def write(self, taken: Captured) -> bool:
        """Pack and publish ``taken`` in place of the folder's previous result; False when it is too large."""
        blocks = [("\0".join(taken.names[1:])).encode("utf-8", "surrogatepass"), b"".join(taken.snapshots),
                  *(taken.columns[name].tobytes() for name, _code in _COLUMNS),
                  json.dumps(taken.rest).encode("ascii")]
        packed, digest = [], hashlib.blake2b(digest_size=32)
        for block in blocks:
            give_way()
            packed.append(zlib.compress(block, 1))
            digest.update(packed[-1])
        if sum(map(len, packed)) > MAX_FILE:
            self._file(taken.root).unlink(missing_ok=True)
            return False
        point = taken.point
        head = json.dumps({
            "root": taken.root, "scope": taken.scope, "saved": taken.saved, "elapsed": taken.elapsed,
            "entries": len(taken.names), "reader": taken.reader, "counted": taken.counted,
            "point": None if point is None else [point.volume, point.journal, point.position],
            "blocks": [[len(small), len(block)] for small, block in zip(packed, blocks, strict=True)],
            "digest": digest.hexdigest(), "byteorder": sys.byteorder}).encode("ascii")
        if len(head) > _MAX_HEAD:
            return False
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = self._file(taken.root)
        check_index_path(target)
        handle, temporary = tempfile.mkstemp(prefix=".result-", suffix=".tmp", dir=self.directory)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.writelines((_MAGIC, _LENGTH.pack(len(head)), head, *packed))
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        for old in self.files()[KEEP:]:
            old.unlink(missing_ok=True)
        return True

    def head(self, root: str, scope: str) -> SavedHead | None:
        """The saved result of ``root`` taken with the same choices, or None."""
        file = self._file(root)
        try:
            check_index_path(file)
            with file.open("rb") as stream:
                head = _head(file, stream)
        except (OSError, ValueError):
            return None
        same = os.path.normcase(head.root) == os.path.normcase(root)
        return head if same and head.scope == scope else None

    def load(self, head: SavedHead, cancel: threading.Event | None = None) -> ScanResult:
        """The saved tree as a scan result.

        :raises SavedResultError: when the file is damaged
        :raises ScanCancelledError: when ``cancel`` is set
        """
        with head.file.open("rb") as stream:
            stream.seek(head.start)
            packed = [stream.read(small) for small, _size in head.blocks]
        digest = hashlib.blake2b(digest_size=32)
        for block in packed:
            digest.update(block)
        if digest.hexdigest() != head.digest:
            raise SavedResultError("The saved result is damaged")
        blocks = {}
        for name, (_small, size), block in zip(_BLOCKS, head.blocks, packed, strict=True):
            give_way()
            blocks[name] = _unpacked(block, size)
        # Python's cycle collector walked the growing tree again and again: 3.3 s with it, 0.9 s without
        # (337,573 entries, 2026-12-23). Nothing built here is garbage, so it waits until the tree stands.
        collecting = gc.isenabled()
        gc.disable()
        try:
            return _built(head, blocks, cancel)
        except (IndexError, KeyError, TypeError, ValueError, struct.error) as error:
            raise SavedResultError("The saved result is damaged") from error
        finally:
            if collecting:
                gc.enable()


def _unpacked(block: bytes, size: int) -> bytes:
    reader = zlib.decompressobj()
    try:
        data = reader.decompress(block, size + 1)
    except zlib.error as error:
        raise SavedResultError("The saved result is damaged") from error
    if len(data) != size or not reader.eof:
        raise SavedResultError("The saved result is damaged")
    return data


def _head(file: Path, stream) -> SavedHead:
    if stream.read(len(_MAGIC)) != _MAGIC:
        raise SavedResultError("Not a saved result")
    length, = _LENGTH.unpack(stream.read(_LENGTH.size).ljust(_LENGTH.size, b"\0"))
    if not 0 < length <= _MAX_HEAD:
        raise SavedResultError("Not a saved result")
    try:
        data = json.loads(stream.read(length))
        point = None if data["point"] is None else JournalPoint(str(data["point"][0]), int(data["point"][1]),
                                                                int(data["point"][2]))
        blocks = tuple((int(small), int(size)) for small, size in data["blocks"])
        saved, elapsed = float(data["saved"]), float(data["elapsed"])
        head = SavedHead(file, str(data["root"]), str(data["scope"]), saved, elapsed, int(data["entries"]), point,
                         str(data["reader"]), bool(data["counted"]), blocks, str(data["digest"]), stream.tell())
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as error:
        raise SavedResultError("Not a saved result") from error
    if (data.get("byteorder") != sys.byteorder or len(blocks) != len(_BLOCKS) or head.entries < 1
            or not math.isfinite(saved) or not math.isfinite(elapsed)
            or any(small < 0 or size < 0 for small, size in blocks)
            or sum(small for small, _size in blocks) > MAX_FILE or sum(size for _small, size in blocks) > MAX_RAW):
        raise SavedResultError("Not a saved result")
    return head


def _names(head: SavedHead, block: bytes) -> list[str]:
    text = block.decode("utf-8", "surrogatepass")
    names = [head.root, *text.split("\0")] if head.entries > 1 else [head.root]
    # A name is joined to its folder's path later: one that leads elsewhere is refused here, all at once.
    if (len(names) != head.entries or "/" in text or os.sep in text or sys.platform == "win32" and ":" in text
            or not {"", ".", ".."}.isdisjoint(names)):
        raise SavedResultError("The saved result is damaged")
    return names


def _built(head: SavedHead, blocks: dict[str, bytes], cancel: threading.Event | None) -> ScanResult:
    columns = {}
    for name, code in _COLUMNS:
        columns[name] = array(code)
        columns[name].frombytes(blocks[name])
    if any(len(columns[name]) != head.entries for name in ("size", "allocated", "modified", "flags", "owner")):
        raise SavedResultError("The saved result is damaged")
    rest = json.loads(blocks["rest"])
    owners = [None, *(bytes.fromhex(owner) if isinstance(owner, str) else int(owner) for owner in rest["owners"])]
    root = _tree(head, _names(head, blocks["names"]), blocks["snapshots"], columns, owners, cancel)
    _put_errors(root, dict((int(index), str(reason)) for index, reason in rest["entry_errors"]))
    if root.snapshot is None or not unpack_snapshot(root.snapshot).is_dir:
        raise SavedResultError("The saved result is damaged")
    counted = account_hard_links(root, cancel=cancel) if head.counted else None
    if cancel is not None and cancel.is_set():
        raise ScanCancelledError
    return ScanResult(root, [(str(path), str(reason)) for path, reason in rest["errors"]], head.elapsed,
                      [str(warning) for warning in rest["warnings"]], counted, head.reader)


def _tree(head: SavedHead, names: list[str], snapshots: bytes, columns: dict[str, array],  # noqa: PLR0913, PLR0917
          owners: list[int | bytes | None], cancel: threading.Event | None) -> Node:
    files, folders, children = (iter(columns[name]) for name in ("files", "folders", "children"))
    top: Node | None = None
    parent: Node | None = None
    left, offset = 0, 0
    waiting: list[tuple[Node, int]] = []  # folders above ``parent`` and how many children each still lacks
    rows = zip(names, columns["size"], columns["allocated"], columns["modified"], columns["flags"], columns["owner"],
               strict=True)
    for index, (name, size, allocated, modified, flag, owner) in enumerate(rows):
        if index % _PACE == 0:
            if cancel is not None and cancel.is_set():
                raise ScanCancelledError
            give_way()
        if top is not None:
            while not left:
                parent, left = waiting.pop()
            left -= 1
        snapshot = None
        if flag & (_PLAIN | _TIMED):
            end = offset + (PLAIN_LENGTH if flag & _PLAIN else TIMED_LENGTH)
            snapshot, offset = snapshots[offset:end], end
        is_link = bool(flag & _LINK)
        if not flag & _FOLDER:
            node = Node(name, False, size, 1 if flag & _COUNTED else 0, 0, modified, is_link, None, allocated, (),
                        parent, snapshot, owners[owner])
            parent.children.append(node)  # type: ignore[union-attr]
            continue
        node = Node(name, True, size, next(files), next(folders), modified, is_link, None, allocated, [], parent,
                    snapshot, owners[owner])
        if top is None:
            top = node
        else:
            parent.children.append(node)  # type: ignore[union-attr]
        if count := next(children):
            if left:
                waiting.append((parent, left))  # type: ignore[arg-type]
            parent, left = node, count
    if top is None or left or waiting or offset != len(snapshots) or next(files, None) is not None:
        raise SavedResultError("The saved result is damaged")
    return top


def _put_errors(root: Node, errors: dict[int, str]) -> None:
    if not errors:
        return
    last = max(errors)
    stack, index = [root], 0
    while stack and index <= last:
        node = stack.pop()
        if index in errors:
            node.error = errors[index]
        index += 1
        stack.extend(reversed(node.children))
