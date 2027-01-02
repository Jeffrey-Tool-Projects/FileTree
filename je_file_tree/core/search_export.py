"""Export one completed search with the same nested-folder accounting as its summary."""

from __future__ import annotations

from collections.abc import Iterator
import os
import threading

from je_file_tree.core.content_search import ContentMatches
from je_file_tree.core.export import export_table_csv
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.search import SearchResult

_COLUMNS = ("path", "kind", "size_bytes", "counted_bytes", "modified_unix", "error")


def _rows(result: SearchResult, cancel: threading.Event) -> Iterator[tuple[str, ...]]:
    rows = result.rows
    if rows is None or len(rows.nodes) != result.count:
        raise ValueError("Incomplete search result")
    total = 0
    previous_parent = None
    prefix = None
    for node, included in zip(rows.nodes, rows.included, strict=True):
        if cancel.is_set():
            raise InterruptedError("Search export stopped")
        give_way()
        size = node.size
        counted = size if included else 0
        total += counted
        kind = "link" if node.is_link else "folder" if node.is_dir else "file"
        name = node.name
        # Reusing the second sibling's prefix cut full path lookups from 50,000 to 2,000 in 1,000 folders of 50 files.
        if (node.parent is previous_parent and previous_parent is not None
                and name and "/" not in name and "\\" not in name and ":" not in name):
            if prefix is None:
                path = node.path or name
                prefix = path.removesuffix(name)
            else:
                path = prefix + name
        else:
            path = node.path or name
            previous_parent = node.parent
            prefix = None
        yield (path, kind, str(size), str(counted), str(node.modified or ""), node.error or "")
    if cancel.is_set():
        raise InterruptedError("Search export stopped")
    if total != result.size:
        raise ValueError("Search totals changed")


def _refreshed_lines(nodes: list[Node], source: ContentMatches, cancel: threading.Event) -> Iterator[int]:
    """A deletion normally preserves traversal order. Only a reorder needs a lookup table."""
    position = 0
    for offset, original in enumerate(source.files):
        if position == len(nodes):
            return
        if cancel.is_set():
            raise InterruptedError("Search export stopped")
        if original is nodes[position]:
            yield source.first_lines[offset]
            position += 1
    if position < len(nodes):
        selected = source.lines_for(nodes, cancel)
        if cancel.is_set():
            raise InterruptedError("Search export stopped")
        if len(selected) != len(nodes):
            raise ValueError("Search results changed")
        for offset in range(position, len(nodes)):
            yield selected[nodes[offset]]


def _numbered(result: SearchResult, source: ContentMatches, cancel: threading.Event) -> Iterator[tuple[str, ...]]:
    """Use the compact array directly, unless a refresh changed traversal order or removed rows."""
    rows = result.rows
    if rows is None or len(source.files) != len(source.first_lines):
        raise ValueError("Missing content search line numbers")
    numbers = iter(source.first_lines) if rows.nodes is source.files else _refreshed_lines(rows.nodes, source, cancel)
    for row, line in zip(_rows(result, cancel), numbers, strict=True):
        if not line:
            raise ValueError("Invalid content search line number")
        yield (*row, str(line))


def export_matches(result: SearchResult, target: str | os.PathLike[str], cancel: threading.Event, *,
                   first_hits: ContentMatches | None = None) -> int:
    """Publish all captured matches together, without reevaluating relative dates or analysis terms."""
    if first_hits is not None:
        return export_table_csv((*_COLUMNS, "first_match_line"), _numbered(result, first_hits, cancel),
                                target, cancel=cancel)
    return export_table_csv(_COLUMNS, _rows(result, cancel), target, cancel=cancel)
