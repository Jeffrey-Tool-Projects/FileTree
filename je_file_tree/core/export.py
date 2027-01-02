"""Save scan results as CSV or JSON.

CSV files are written as UTF-8 with a byte-order mark so that Excel shows
non-English file names correctly when the file is double-clicked. Every file
is written to a temporary sibling first and then moved into place, so an
interrupted export never leaves a half-written file under the chosen name.
"""

from __future__ import annotations

import csv
import json
import os
import stat
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, UTC
from pathlib import PurePath
from typing import TYPE_CHECKING, Any, TextIO

from je_file_tree.core import native_tree
from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way

if TYPE_CHECKING:
    from je_file_tree.core.compare import FolderChange

FOLDER_COLUMNS = ("path", "size_bytes", "allocated_bytes", "share_of_parent", "files", "folders", "modified",
                  "error", "accounted_size_bytes", "accounted_allocated_bytes", "hard_link_accounting")
FILE_COLUMNS = ("path", "size_bytes", "allocated_bytes", "modified", "accessed", "created",
                "accounted_size_bytes", "accounted_allocated_bytes", "hard_link_accounting")
TYPE_COLUMNS = ("extension", "category", "size_bytes", "files")
CHANGE_COLUMNS = ("path", "before_bytes", "after_bytes", "change_bytes")
SPLIT_COLUMNS = ("root", "folder", "name", "extension")  # added by ``split``, as WizTree's /exportsplitfilename
JSON_FORMAT = "file-tree/1"  # also what a saved scan must say to be compared (core/compare.py)
# Export orders, as WizTree's /sortby: the largest, the most allocated or the newest first, or by path.
SORTS: dict[str, Any] = {
    "size": lambda node: (-node.size, node.path or ""),
    "allocated": lambda node: (-node.allocated, node.path or ""),
    "modified": lambda node: (-node.modified, node.path or ""),
    "name": lambda node: (node.path or "").casefold(),
}


@dataclass(frozen=True, slots=True)
class ReportInput:
    """A resolved input filename and its file identity when already loaded."""

    path: str
    info: os.stat_result | None = None


class ReportTargetError(ValueError):
    """A report destination failed validation against the protected inputs."""


@dataclass(frozen=True, slots=True)
class ReportTarget(os.PathLike[str]):
    """An output name and the local inputs that must survive publication."""

    path: str
    sources: tuple[ReportInput, ...] = field(repr=False)
    message: str | None = None

    def __fspath__(self) -> str:
        return self.path

    @classmethod
    def checked(cls, path: str | os.PathLike[str], sources: Iterable[ReportInput], *,
                message: str | None = None) -> ReportTarget:
        """Check the selection now and retain the same sources for the final check."""
        target = cls(os.fspath(path), tuple(sources), message)
        check_publication(target)
        return target


def check_publication(target: str | os.PathLike[str]) -> None:
    """Recheck a protected report immediately before replacing its destination."""
    if isinstance(target, ReportTarget):
        try:
            check_report_target(target.path, target.sources)
        except (ValueError, OSError) as error:
            if target.message is None and isinstance(error, OSError):
                raise
            raise ReportTargetError(str(error) if target.message is None else target.message) from error


def export_destination(target: str) -> str:
    """Resolve the containing folder while keeping the final export name intact."""
    folder, name = os.path.split(target)
    if name in ("", ".", "..") or os.name == "nt" and name.endswith((" ", ".")):
        raise ValueError("expected an export filename")
    return os.path.normcase(os.path.join(os.path.realpath(folder or "."), name))


def check_report_target(target: str, sources: Iterable[ReportInput]) -> None:
    """Refuse special files, links and any report destination matching a protected input."""
    destination = export_destination(target)
    try:
        existing = os.lstat(target)
    except FileNotFoundError:
        existing = None
    if existing is not None and not stat.S_ISREG(existing.st_mode):
        raise ValueError("expected a regular file for report output")
    for source in sources:
        if (destination == os.path.normcase(source.path)
                or existing is not None and os.path.samestat(existing, source.info or os.stat(source.path))):
            raise ValueError("the report must use a different file from its inputs")


def export_folders_csv(root: Node, target: str | os.PathLike[str],  # noqa: PLR0913
                       max_depth: int | None = None, sort: str | None = None, *, split: bool = False) -> int:
    """Write folder rows with named/countable bytes and a 0/1 accounting flag; return the row count.

    Include ``root`` and descend to ``max_depth`` levels when supplied. Rows follow the tree (parents
    before children) unless ``sort`` names one of ``SORTS``. ``split`` adds ``SPLIT_COLUMNS``.
    """
    folders: Iterable[Node] = _folders(root, max_depth)
    if sort is not None:
        folders = sorted(folders, key=SORTS[sort])
    rows = ([node.path, node.size, node.allocated, round(node.share_of_parent(), 6), node.file_count,
             node.dir_count, _iso_time(node.modified), node.error or "", node.accounted_size, node.accounted_allocated,
             int(_has_accounting(node)), *(split_path(node) if split else ())]
            for node in folders)
    return _write_csv(target, FOLDER_COLUMNS + (SPLIT_COLUMNS if split else ()), rows)


def export_files_csv(files: Iterable[Node], target: str | os.PathLike[str], *, split: bool = False) -> int:
    """Write files in given order with named/counted bytes and a 0/1 mode flag; return the row count.

    ``split`` adds ``SPLIT_COLUMNS``.
    """
    rows = ([node.path, node.size, node.allocated, _iso_time(node.modified), _iso_time(node.accessed or 0.0),
             _iso_time(node.created or 0.0), node.accounted_size, node.accounted_allocated,
             int(_has_accounting(node)), *(split_path(node) if split else ())] for node in files)
    return _write_csv(target, FILE_COLUMNS + (SPLIT_COLUMNS if split else ()), rows)


def split_path(node: Node) -> tuple[str, str, str, str]:
    """An entry's drive or root, the folder holding it, its own name and its extension ("" for folders).

    A file may be named ``=cmd…``: unlike a full path, these cells can start like a formula, so they are
    escaped as in ``export_types_csv``.
    """
    path = node.path or ""
    pure = PurePath(path)
    folder = str(pure.parent) if pure.parent != pure else ""
    return (pure.anchor, spreadsheet_text(folder), spreadsheet_text(pure.name or path),
            "" if node.is_dir else spreadsheet_text(extension_of(node.name)))


def export_types_csv(stats: Iterable[Any], target: str | os.PathLike[str], sort: str = "size") -> int:
    """Write the space per file extension (``analysis.ExtensionStat`` rows), largest first; return the row count.

    ``sort`` is ``"size"`` (default), ``"files"`` or ``"name"``, as WizTree's /sortbyfiletypes.
    """
    keys = {"size": lambda stat: (-stat.size, stat.extension), "files": lambda stat: (-stat.count, stat.extension),
            "name": lambda stat: stat.extension}
    rows = ([spreadsheet_text(stat.extension), stat.category, stat.size, stat.count]
            for stat in sorted(stats, key=keys[sort]))
    return _write_csv(target, TYPE_COLUMNS, rows)


def _change_row(path: str, before: int | None, after: int | None, change: int) -> list[str | int | None]:
    return [spreadsheet_text(path), before, after, change]


def export_changes_csv(changes: Iterable[FolderChange], target: str | os.PathLike[str], *,
                       cancel: threading.Event | None = None) -> int:
    """Write changes in order, leaving missing sizes blank. Return the count or raise InterruptedError if stopped."""
    rows = (_change_row(row.path, row.before, row.after, row.change) for row in changes)
    return _write_csv(target, CHANGE_COLUMNS, rows, cancel=cancel)


def write_bytes(target: str | os.PathLike[str], data: bytes, *, cancel: threading.Event | None = None,
                cancelled: type[Exception] = InterruptedError) -> None:
    """Atomically write ``data`` (an image, say) through a temporary sibling, like every other export.

    ``target`` is the file the user named (the console's ``--treemap``): writing exactly there, wherever this
    account may write, is the purpose, as for every export and WizTree's ``/export``. Only that file is
    replaced; the temporary sibling is created exclusively by ``mkstemp`` in the same folder.
    An explicit stop raises ``cancelled`` before opening the temporary file or publishing it.
    """
    if cancel is not None and cancel.is_set():
        raise cancelled("Export stopped")
    folder = os.path.dirname(os.path.abspath(target))
    handle, temporary = tempfile.mkstemp(prefix=".file-tree-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        _publish(temporary, target, cancel, cancelled)
    except BaseException:
        os.unlink(temporary)
        raise


def export_table_csv(header: Sequence[str], rows: Iterable[Sequence[str]],
                     target: str | os.PathLike[str], *, cancel: threading.Event | None = None) -> int:
    """Atomically save displayed table text as UTF-8/BOM CSV, escaping spreadsheet formulas."""
    count = 0
    with table_csv_writer(header, target, cancel=cancel) as write:
        for row in rows:
            write(row)
            count += 1
    return count


@contextmanager
def table_csv_writer(header: Sequence[str], target: str | os.PathLike[str], *,
                     cancel: threading.Event | None = None) -> Iterator[Callable[[Sequence[str]], None]]:
    """Stream text rows from a shared traversal, publishing the file only after a successful close."""
    with _atomic_file(target, encoding="utf-8-sig", cancel=cancel) as stream:
        writer = csv.writer(stream)

        def write(row: Sequence[str]) -> None:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Export stopped")
            writer.writerow([spreadsheet_text(cell) for cell in row])

        write(header)
        yield write


def _has_accounting(node: Node) -> bool:
    current: Node | None = node
    while current is not None:
        if current.accounting is not None:
            return True
        current = current.parent
    return False


def spreadsheet_text(cell: str) -> str:
    """Prefix text that a spreadsheet could interpret as an executable formula."""
    # Without this shortcut, exporting 100,000 search results called lstrip 600,006 times.
    if not cell or cell[0].isalnum():
        return cell
    dangerous = cell.startswith(('\t', '\r', '\n')) or cell.lstrip().startswith(('=', '+', '-', '@'))
    return "'" + cell if dangerous else cell


def export_json(root: Node, target: str | os.PathLike[str], max_depth: int | None = None, *,
                partial: bool = False) -> None:
    """Write the folder tree (files left out) as nested JSON, down to ``max_depth`` levels.

    The file doubles as a saved scan to compare a later scan with (``core/compare.py``); ``saved`` is
    when it was written.
    Set ``partial`` if the scan was incomplete, even when the omitted entries lie below ``max_depth``.
    Named ``size`` remains the comparison basis; counted fields and the mode flag are additive.
    """
    metadata = {"format": JSON_FORMAT, "saved": _iso_time(time.time()),
                "hard_link_accounting": root.accounting is not None}
    if partial:
        metadata["partial"] = True
    if max_depth is not None:
        if type(max_depth) is not int or max_depth < 0:
            raise ValueError("expected a non-negative folder depth")
        metadata["max_depth"] = max_depth
    header = json.dumps(metadata, ensure_ascii=False)
    with _atomic_file(target, encoding="utf-8") as stream:
        stream.write(header[:-1] + ', "root": ')
        stream.writelines(folder_json_pieces(root, "") if max_depth is None else _folder_json(root, max_depth))
        stream.write("}\n")


def _folders(root: Node, max_depth: int | None) -> Iterable[Node]:
    stack = [(root, 0)]
    while stack:
        give_way()
        node, depth = stack.pop()
        yield node
        if max_depth is not None and depth >= max_depth:
            continue
        stack.extend((child, depth + 1) for child in reversed(node.children)
                     if child.is_dir and not child.is_link)


def folder_json_pieces(root: Node, joiner: str) -> Iterator[str]:
    """The whole folder tree as JSON text in pieces: the chunks of ``_folder_json``, ``joiner`` between them.

    A piece is one chunk when the walk is taken in Python and up to ``native_tree.BATCH`` of them, joined,
    when the native module takes it. Measured 2026-11-15 on 325,000 folders: saving the history took
    5.3 s in Python and 1.6 s natively, with the same text (``docs/updates`` U-20261115-10).
    """
    write = native_tree.function("json_folders")
    if write is None:
        yield from _folder_json(root, None)
        return
    pending: list[object] = [root]
    while pending:
        give_way()
        yield write(pending, native_tree.BATCH, _iso_time, joiner)


def _folder_json(root: Node, max_depth: int | None) -> Iterator[str]:
    """Stream nested folders with a depth-sized stack, without a second tree or recursive JSON encoder."""
    stack: list[tuple[Iterator[Node], int]] = []
    node: Node | None = root
    depth = 0
    while node is not None:
        give_way()
        fields: dict[str, Any] = dict(name=node.name, size=node.size, allocated=node.allocated,
                                     files=node.file_count, folders=node.dir_count, modified=_iso_time(node.modified),
                                     accounted_size=node.accounted_size, accounted_allocated=node.accounted_allocated)
        if node.error:
            fields["error"] = node.error
        if node.parent is None and not node.name:  # ``node.path is None``, without joining a path per folder
            fields["virtual"] = True
        children = iter(child for child in node.children if child.is_dir and not child.is_link)
        first = next(children, None) if max_depth is None or depth < max_depth else None
        encoded = _encode(fields)
        if first is not None:
            yield encoded[:-1] + ', "children": ['
            stack.append((children, depth))
            node, depth = first, depth + 1
            continue
        yield encoded
        node = None
        while stack and node is None:
            children, parent_depth = stack[-1]
            node = next(children, None)
            if node is None:
                stack.pop()
                yield "]}"
            else:
                depth = parent_depth + 1
                yield ", "


# One encoder for every folder: ``json.dumps`` with an option builds a new one per call. Measured
# 2026-11-15 on 125,000 folders, with the two changes around it (no path joined per folder, local time
# formatted directly): saving a scan to history went from 3.2 s to 1.8 s, with the same text written.
_encode = json.JSONEncoder(ensure_ascii=False).encode
_MINUTE = 60


def _iso_time(timestamp: float) -> str:
    """Local time with its UTC offset, to the second ("" for no or an unusable time)."""
    if timestamp <= 0:
        return ""
    quick = native_tree.function("local_time_text")
    text = quick(timestamp) if quick is not None else None
    if text is not None:
        return text  # the same text from the module: ``time.localtime`` builds the zone's name on every call
    try:
        # What ``datetime.fromtimestamp(...).astimezone().isoformat(timespec="seconds")`` gives, which
        # this used to call once per folder: datetime rounds to microseconds before the seconds are cut.
        local = time.localtime(round(timestamp, 6))
        offset = local.tm_gmtoff
        if offset is None or offset % _MINUTE:
            return datetime.fromtimestamp(timestamp, tz=UTC).astimezone().isoformat(timespec="seconds")
        hours, minutes = divmod(abs(offset) // _MINUTE, _MINUTE)
        return (f"{local.tm_year:04d}-{local.tm_mon:02d}-{local.tm_mday:02d}T{local.tm_hour:02d}:"
                f"{local.tm_min:02d}:{local.tm_sec:02d}{'-' if offset < 0 else '+'}{hours:02d}:{minutes:02d}")
    except (OverflowError, OSError, ValueError):
        return ""


def _write_csv(target: str | os.PathLike[str], header: tuple[str, ...],
               rows: Iterable[list[Any]], *, cancel: threading.Event | None = None) -> int:
    count = 0
    with _atomic_file(target, encoding="utf-8-sig", cancel=cancel) as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        for row in rows:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Export stopped")
            writer.writerow(row)
            count += 1
    return count


def _publish(temporary: str, target: str | os.PathLike[str], cancel: threading.Event | None,
             cancelled: type[Exception]) -> None:
    check_publication(target)
    if cancel is not None and cancel.is_set():
        raise cancelled("Export stopped")
    os.replace(temporary, target)  # NOSONAR - the user-named export file is the intended destination


@contextmanager
def _atomic_file(target: str | os.PathLike[str], *, encoding: str,
                 cancel: threading.Event | None = None,
                 cancelled: type[Exception] = InterruptedError) -> Iterator[TextIO]:
    """Write to a temporary sibling, replacing the destination only after a successful close.

    A lone surrogate in a file name (Windows and Linux allow them) is written as ``\\udXXX``, which JSON reads back.
    """
    if cancel is not None and cancel.is_set():
        raise cancelled("Export stopped")
    folder = os.path.dirname(os.path.abspath(target))
    handle, temporary = tempfile.mkstemp(prefix=".file-tree-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(handle, "w", encoding=encoding, errors="backslashreplace", newline="") as stream:
            yield stream
        _publish(temporary, target, cancel, cancelled)
    except BaseException:
        os.unlink(temporary)
        raise
