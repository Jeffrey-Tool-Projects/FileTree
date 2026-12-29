"""A single offline HTML page whose folders open with a click, next to the script-free report of ``report``.

The page asks for nothing from anywhere: its Content-Security-Policy allows only the one script and the one
style sheet written here, by their hashes. The scanned names are data, never markup or code: they sit in a
JSON block that browsers do not run, with every ``<`` escaped so no name can end that block, and the script
only ever puts them on the page as text.

A page cannot hold every file of a drive, so it takes the largest entries of the scan; what is left out is
counted, not hidden.
"""

from __future__ import annotations

import base64
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import heapq
from html import escape
import json
from os import PathLike
import threading
from typing import TextIO

from je_file_tree.core.export import _atomic_file
from je_file_tree.core.formatting import size_base
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.report import Report, ReportCancelledError, check_cancel, write_table
from je_file_tree.core.report_page_assets import SCRIPT, STYLE

ROW_LIMIT = 100_000
CHILD_LIMIT = 1000
FILE, FOLDER, LINK = 0, 1, 2
_CHECK_EVERY = 2000
PAGE_LABELS = ("name", "size", "share", "on_disk", "files", "folders", "modified", "page_rest", "page_left_out",
               "page_link", "page_unreadable", "page_shown", "page_empty", "page_whole")

Row = tuple[str, int, int, int, int, int, int, int]


@dataclass(frozen=True, slots=True)
class OpenedFolder:
    """A folder the page can open: its row, where its entries' rows are, and what was left out of them."""

    row: int
    first: int
    count: int
    rest_count: int
    rest_bytes: int


@dataclass(frozen=True, slots=True)
class PageTree:
    """Copied rows ``(name, bytes, allocated, files, folders, modified, kind, unreadable)``, the root first."""

    rows: tuple[Row, ...]
    folders: tuple[OpenedFolder, ...]
    total: int
    separator: str


def _row(node: Node, name: str) -> Row:
    kind = LINK if node.is_link else FOLDER if node.is_dir else FILE
    return (name, node.size, node.allocated, node.file_count if node.is_dir else 1, node.dir_count,
            max(0, int(node.modified)), kind, 1 if node.error else 0)


def _largest(root: Node, row_limit: int, child_limit: int, cancel: threading.Event) -> dict[int, list[Node]]:
    """The largest entries below ``root`` by their folder's ``id``, each folder's in order of size.

    A folder is never smaller than what it holds, so the largest entries of the whole scan always include the
    folders that lead to them, and only the contents of chosen folders need looking at.
    """
    chosen: dict[int, list[Node]] = {id(root): []}
    waiting: list[tuple[int, int, Node]] = []
    folder, order, taken = root, 0, 1
    while True:
        check_cancel(cancel)
        give_way()
        for child in heapq.nsmallest(child_limit, folder.children, key=lambda child: (-child.size, child.name)):
            order += 1
            heapq.heappush(waiting, (-child.size, order, child))
        while True:
            if not waiting or taken >= row_limit:
                return chosen
            entry = heapq.heappop(waiting)[2]
            chosen[id(entry.parent)].append(entry)
            taken += 1
            if entry.is_dir and not entry.is_link and entry.children:
                chosen[id(entry)], folder = [], entry
                break


def prepare_tree(root: Node, *, row_limit: int = ROW_LIMIT, child_limit: int = CHILD_LIMIT,
                 cancel: threading.Event | None = None) -> PageTree:
    """The scan's largest entries, at most ``row_limit`` and ``child_limit`` a folder; reads no files or folders.

    Measured on 1,222,770 entries (289 GB, 2026-12-23): 50,000 rows taken as the 300 largest entries of the largest
    folders listed files with 35 % of the bytes and opened 1,617 folders; as the largest entries of the whole scan
    they list 66 % and open 19,796. 100,000 rows list 78 %, take 2.1 s and 8.6 MB, and open in Edge in 0.3 s.
    """
    cancel = cancel if cancel is not None else threading.Event()
    chosen = _largest(root, row_limit, child_limit, cancel)
    rows, folders, queue = [_row(root, root.name)], [], deque([(0, root)])
    while queue:
        check_cancel(cancel)
        number, folder = queue.popleft()
        shown = chosen[id(folder)]
        if not shown:
            continue  # nothing of it was large enough: the page says its contents are left out
        rest_bytes = sum(child.size for child in folder.children) - sum(child.size for child in shown)
        folders.append(OpenedFolder(number, len(rows), len(shown), len(folder.children) - len(shown), rest_bytes))
        for child in shown:
            if id(child) in chosen:
                queue.append((len(rows), child))
            rows.append(_row(child, child.name))
    path = root.path or (root.children[0].name if root.children else "")
    return PageTree(tuple(rows), tuple(folders), root.file_count + root.dir_count, "\\" if "\\" in path else "/")


def _data_text(value: object) -> str:
    """JSON that cannot end or comment out the block it is written in; lone surrogates stay escaped."""
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")


def _write_data(stream: TextIO, tree: PageTree, labels: Mapping[str, str], cancel: threading.Event) -> None:
    head = {"language": labels["language"], "base": size_base(), "separator": tree.separator, "total": tree.total,
            "labels": {key: labels[key] for key in PAGE_LABELS},
            "folders": [(item.row, item.first, item.count, item.rest_count, item.rest_bytes) for item in tree.folders]}
    stream.write('<script type="application/json" id="data">' + _data_text(head)[:-1] + ',"rows":[')
    for start in range(0, len(tree.rows), _CHECK_EVERY):
        check_cancel(cancel)
        stream.write(("," if start else "") + _data_text(tree.rows[start:start + _CHECK_EVERY])[1:-1])
    stream.write("]}</script>")


def _hash(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


def _coverage_note(report: Report, labels: Mapping[str, str]) -> str:
    """Said above the list, not only in the folded summary: sizes of a partial scan are too small."""
    if (labels["coverage"], labels["incomplete"]) not in report.tables[0].rows:
        return ""
    return f'<p><strong>{escape(labels["coverage"])}: {escape(labels["incomplete"])}</strong></p>'


def write_page(report: Report, tree: PageTree, labels: Mapping[str, str], target: str | PathLike[str], *,
               cancel: threading.Event | None = None) -> int:
    """Write the page atomically; returns how many entries it can show. The report's tables follow, folded."""
    cancel = cancel if cancel is not None else threading.Event()
    policy = (f"default-src 'none'; script-src {_hash(SCRIPT)}; style-src {_hash(STYLE)}; base-uri 'none'; "
              "form-action 'none'; require-trusted-types-for 'script'")
    with _atomic_file(target, encoding="utf-8", cancel=cancel, cancelled=ReportCancelledError) as stream:
        stream.write(f'<!doctype html><html lang="{escape(labels["language"], quote=True)}"><head>'
                     f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{policy}">'
                     '<meta name="viewport" content="width=device-width,initial-scale=1">'
                     '<meta name="color-scheme" content="light dark">'
                     f"<title>{escape(report.title)}</title><style>{STYLE}</style></head><body>")
        stream.write(f'<header><h1>{escape(report.title)}</h1><nav id="trail" aria-label="'
                     f'{escape(labels["page_trail"], quote=True)}"><ol></ol></nav></header><main>'
                     f"{_coverage_note(report, labels)}"
                     f'<noscript><p>{escape(labels["page_no_script"])}</p></noscript>'
                     '<h2 id="folder" tabindex="-1"></h2><p id="path"></p><p id="facts"></p>'
                     '<div class="wrap" role="region" aria-labelledby="folder" tabindex="0"><table id="entries">'
                     '<thead><tr></tr></thead><tbody></tbody></table></div><p id="shown"></p></main><section>')
        for number, table in enumerate(report.tables):
            check_cancel(cancel)
            stream.write(f"<details><summary>{escape(table.title)} ({len(table.rows)} / {table.count})</summary>")
            write_table(stream, table, "summary" if number == 0 else "", cancel)
            stream.write("</details>")
        stream.write(f"<p>{escape(report.note)}</p></section>")
        _write_data(stream, tree, labels, cancel)
        stream.write(f"<script>{SCRIPT}</script></body></html>\n")
        check_cancel(cancel)
    return len(tree.rows) - 1
