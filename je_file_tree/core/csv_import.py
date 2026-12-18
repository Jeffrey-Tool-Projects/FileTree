"""Open a file list exported as CSV (by WizTree or FileTree) as a read-only result, without scanning.

WizTree's *Select CSV file* (Shift+F3) analyses another computer's disk from its export. Three layouts
are recognised by their header row, which may follow free text lines such as WizTree's "Generated
by" line:

* WizTree: ``File Name, Size, Allocated, Modified, Attributes, Files, Folders`` (extra columns are
  ignored); a folder's name ends with ``\\`` or ``/``; dates are ``yyyy/mm/dd HH:mm:ss`` local time.
* FileTree's folder export (``path, size_bytes, ... share_of_parent, files, folders ...``): folders only.
* FileTree's file export (``path, size_bytes, allocated_bytes, modified ...``): files only.

UTF-8 (with or without a byte-order mark) and UTF-16 with a byte-order mark are read; a file whose
header holds tabs and no commas is read as tab-separated (WizTree's ``.tsv``). The first malformed row
stops the import with its line number, as WizTree does.

The result is a tree of ``Node`` objects without file-system snapshots under a virtual root (no path of
its own), exactly like a combined scan's. Every operation that changes files refuses entries without a
snapshot ("unverified"), and the window offers none for a virtual root, so nothing listed in a CSV
can be moved or deleted from FileTree. A folder's size is the larger of what the file reported and the
sum of what is listed inside it, so a folders-only export still shows each folder's total.

Measured 2026-12-18 (Windows, Python 3.14): a 56 MiB WizTree-style file of 1,000,000 files in 10,101
folders took 3.6 s to read; parsing dates without ``strptime`` (and remembering repeated ones) cut it
from 8.6 s.
"""

from __future__ import annotations

import codecs
import csv
import io
import os
import re
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from dataclasses import dataclass

from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way
from je_file_tree.core.scanner import ScanResult

IMPORTED_READER = "imported"  # ``ScanResult.reader`` of a tree read from a CSV file: never rescanned
MAX_ROWS = 20_000_000
_HEADER_LINES = 50  # free text lines allowed before the header row
_SEPARATOR = re.compile(r"[\\/]+")
_UNC_ROOT = re.compile(r"\\\\[^\\]+\\[^\\]+\Z")
_WIZTREE = "file name"
_PLAIN_DATE = len("2026/12/18 09:00:00")
_DATE_FORMATS = ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%dT%H:%M:%S")


@dataclass(slots=True)
class _Columns:
    """Where each field is in a row, by layout."""

    path: int
    size: int
    allocated: int | None
    modified: int | None
    files: int | None
    folders: int | None
    all_folders: bool  # FileTree's folder export: every row is a folder
    wiztree: bool


@dataclass(slots=True)
class _Reported:
    """What a folder row said about itself; the totals below it are added up after reading."""

    size: int = 0
    allocated: int = 0
    files: int = 0
    folders: int = 0


class _Tree:
    """Folders by their path as written; files hang on them as they are read."""

    def __init__(self) -> None:
        self.folders: dict[str, Node] = {}
        self.reported: dict[Node, _Reported] = {}
        self.tops: list[Node] = []

    def folder(self, path: str) -> Node:
        found = self.folders.get(path)
        if found is not None:
            return found
        missing = []
        current = path
        while current not in self.folders:
            parent, _, name = current.rpartition("\\")
            # Below a listed POSIX root ``/`` (kept under ""): ``\\home`` is its child, not a top of its own.
            below_root = not parent and current.startswith("\\") and "" in self.folders
            top = not parent and not below_root or _UNC_ROOT.match(current) is not None
            missing.append((current, current if top else name))
            if top:
                break
            current = parent
        above = self.folders.get(current) if current in self.folders else None
        for key, name in reversed(missing):
            node = Node(name if above is not None else _top_name(key), True)
            if above is None:
                self.tops.append(node)
            else:
                node.parent = above
                above.children.append(node)
            node.children = []
            self.folders[key] = node
            above = node
        return self.folders[path]


def _top_name(key: str) -> str:
    """A top folder's own name: its whole path, with the separator a drive or share root needs."""
    return key + "\\" if key.endswith(":") or _UNC_ROOT.match(key) else key or "\\"


def _decoded(stream: io.BufferedReader) -> io.TextIOWrapper:
    start = stream.peek(4)[:4]
    encoding = "utf-16" if start.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    return io.TextIOWrapper(stream, encoding=encoding, errors="strict", newline="")


def _index(header: list[str], *names: str) -> int | None:
    for name in names:
        if name in header:
            return header.index(name)
    return None


def _columns(header: list[str]) -> _Columns | None:
    cells = [cell.strip().casefold() for cell in header]
    if cells and cells[0] == _WIZTREE and "size" in cells:
        return _Columns(0, cells.index("size"), _index(cells, "allocated"), _index(cells, "modified"),
                        _index(cells, "files"), _index(cells, "folders"), False, True)
    if cells and cells[0] == "path" and "size_bytes" in cells:
        folders = "share_of_parent" in cells
        return _Columns(0, cells.index("size_bytes"), _index(cells, "allocated_bytes"), _index(cells, "modified"),
                        _index(cells, "files") if folders else None, _index(cells, "folders") if folders else None,
                        folders, False)
    return None


def _number(text: str, line: int, field: str) -> int:
    text = text.strip().replace(",", "")
    if not text:
        return 0
    if not text.isdigit():
        raise ValueError(f"line {line}: {field} is not a whole number: {text[:40]!r}")
    return int(text)


_TIMES: dict[str, float] = {}
_TIME_CACHE = 100_000  # distinct date texts remembered: exports repeat the same seconds many times


def _time(text: str, line: int) -> float:
    text = text.strip()
    if not text:
        return 0.0
    known = _TIMES.get(text)
    if known is None:
        known = _parse_time(text, line)
        if len(_TIMES) >= _TIME_CACHE:
            _TIMES.clear()
        _TIMES[text] = known
    return known


def _local_seconds(moment: datetime) -> float:
    """Seconds since 1970 for a local time WizTree wrote; also before 1970, where Windows' own call fails."""
    try:
        return moment.timestamp()
    except (OSError, OverflowError):  # Errno 22 on Windows before 1970: use today's offset instead
        return moment.replace(tzinfo=datetime.now().astimezone().tzinfo).timestamp()


def _parse_time(text: str, line: int) -> float:
    if len(text) == _PLAIN_DATE and text[4] in "/-" and text[7] == text[4] and text[10] in " T":
        try:  # "yyyy/mm/dd HH:mm:ss" without strptime, which took most of a large import's time
            return _local_seconds(datetime(int(text[0:4]), int(text[5:7]), int(text[8:10]),  # noqa: DTZ001
                                           int(text[11:13]), int(text[14:16]), int(text[17:19])))
        except ValueError:
            pass  # not those digits after all: the general forms below decide
    for form in _DATE_FORMATS:
        try:
            return _local_seconds(datetime.strptime(text, form))  # noqa: DTZ007 - WizTree writes local time
        except ValueError:
            continue
    try:
        return _local_seconds(datetime.fromisoformat(text))
    except ValueError as error:
        raise ValueError(f"line {line}: unreadable date {text[:40]!r}") from error


def _header(text: io.TextIOWrapper) -> tuple[int, str, _Columns]:
    """The header row's line number, its delimiter and the layout it names, after any free text lines."""
    for line in range(1, _HEADER_LINES + 1):
        content = text.readline()
        if not content:
            break
        for delimiter in (",", "\t"):
            row = next(csv.reader([content], delimiter=delimiter), [])
            columns = _columns(row)
            if columns is not None:
                return line, delimiter, columns
    raise ValueError("no WizTree or FileTree header row (File Name, Size… or path, size_bytes…) was found")


def _rows(text: io.TextIOWrapper) -> Iterator[tuple[int, list[str], _Columns]]:
    """Each data row with its line number and the layout found in the header."""
    first, delimiter, columns = _header(text)
    reader = csv.reader(text, delimiter=delimiter)
    for row in reader:
        if row and any(cell.strip() for cell in row):
            yield first + reader.line_num, row, columns


def _add(tree: _Tree, line: int, row: list[str], columns: _Columns) -> None:
    if len(row) <= columns.size:
        raise ValueError(f"line {line}: too few fields")
    raw = row[columns.path].strip()
    folder = columns.all_folders or raw.endswith(("\\", "/"))
    path = _backslashes(raw).rstrip("\\") if not raw.startswith("\\\\") else (
        "\\\\" + _backslashes(raw[2:]).rstrip("\\"))
    if len(raw) == 1 and raw in "/\\":
        path, folder = "", True  # the root of a POSIX scan, ``/``: the top folder ""
    elif not path or path == "\\\\":
        raise ValueError(f"line {line}: empty path")
    size = _number(row[columns.size], line, "size")
    allocated = _number(row[columns.allocated], line, "allocated") if _has(row, columns.allocated) else size
    modified = _time(row[columns.modified], line) if _has(row, columns.modified) else 0.0
    if folder:
        node = tree.folder(path)
        node.modified = modified or node.modified
        tree.reported[node] = _Reported(size, allocated,
                                        _number(row[columns.files], line, "files") if _has(row, columns.files) else 0,
                                        _number(row[columns.folders], line, "folders")
                                        if _has(row, columns.folders) else 0)
        return
    parent_path, _, name = path.rpartition("\\")
    if not parent_path and not (path.startswith("\\") and not raw.startswith(("\\\\", "//"))):
        raise ValueError(f"line {line}: a file needs a folder above it: {raw[:80]!r}")
    parent = tree.folder(parent_path)  # "" for a file right under a POSIX root
    child = Node(name, False, size=size, allocated=allocated, modified=modified, parent=parent)
    parent.children.append(child)


def _backslashes(text: str) -> str:
    """Every run of ``/`` and ``\\`` as one ``\\`` (WizTree 4.32 turns Linux paths around the same way)."""
    return _SEPARATOR.sub(lambda _match: "\\", text)


def _has(row: list[str], index: int | None) -> bool:
    return index is not None and index < len(row)


def _total(tree: _Tree, cancel: threading.Event | None) -> None:
    """Add up every folder bottom-up (no recursion), keeping a reported total when it is larger."""
    order: list[Node] = []
    stack = list(tree.tops)
    while stack:
        folder = stack.pop()
        order.append(folder)
        stack.extend(child for child in folder.children if child.is_dir)
    for count, folder in enumerate(reversed(order)):
        if count % PACE_EVERY == 0:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("CSV import stopped")
            give_way()
        size = allocated = files = folders = 0
        for child in folder.children:
            size += child.size
            allocated += child.allocated
            files += child.file_count if child.is_dir else 1
            folders += child.dir_count + 1 if child.is_dir else 0
        own = tree.reported.get(folder, _Reported())
        folder.size, folder.allocated = max(size, own.size), max(allocated, own.allocated)
        folder.file_count, folder.dir_count = max(files, own.files), max(folders, own.folders)
        folder.children.sort(key=lambda node: -node.size)


def _top(node: Node, tree: _Tree) -> Node:
    """Skip folders that only lead to the listed one (``C:\\`` → ``Users`` → … when only a subfolder was listed)."""
    while (node not in tree.reported and len(node.children) == 1 and node.children[0].is_dir):
        node = node.children[0]
    return node


def _written_path(node: Node) -> str:
    """A folder's path as the file wrote it (``\\`` between names), whatever this system's separator is."""
    names = []
    current: Node | None = node
    while current is not None:
        names.append(current.name)
        current = current.parent
    top, *rest = reversed(names)
    return top + "\\".join(rest) if top.endswith("\\") else "\\".join((top, *rest))


def import_csv(file: str | os.PathLike[str], *, cancel: threading.Event | None = None) -> ScanResult:
    """Read an exported file list into a read-only ``ScanResult`` (``reader`` is ``IMPORTED_READER``).

    Raises ``ValueError`` naming the line of the first malformed row, ``InterruptedError`` when
    ``cancel`` is set, and ``OSError`` when the file cannot be read.
    """
    started = time.perf_counter()
    tree = _Tree()
    with open(file, "rb") as raw, _decoded(raw) as text:
        try:
            for count, (line, row, columns) in enumerate(_rows(text)):
                if count >= MAX_ROWS:
                    raise ValueError(f"more than {MAX_ROWS:,} rows")
                if count % PACE_EVERY == 0:
                    if cancel is not None and cancel.is_set():
                        raise InterruptedError("CSV import stopped")
                    give_way()
                _add(tree, line, row, columns)
        except UnicodeDecodeError as error:
            raise ValueError(f"the file is not UTF-8 or UTF-16 text: {error.reason}") from error
        except csv.Error as error:
            raise ValueError(str(error)) from error
    if not tree.tops:
        raise ValueError("the file lists no entries")
    _total(tree, cancel)
    root = Node("", True, children=[])
    for top in tree.tops:
        shown = _top(top, tree)
        if shown is not top:
            shown.name = _written_path(shown)
        shown.parent = root
        root.children.append(shown)
    root.size = sum(child.size for child in root.children)
    root.allocated = sum(child.allocated for child in root.children)
    root.file_count = sum(child.file_count for child in root.children)
    root.dir_count = sum(child.dir_count + 1 for child in root.children)
    root.children.sort(key=lambda node: -node.size)
    return ScanResult(root, elapsed=time.perf_counter() - started, reader=IMPORTED_READER)
