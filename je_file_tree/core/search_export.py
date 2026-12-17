"""Export one completed search with the same nested-folder accounting as its summary."""

from __future__ import annotations

from collections.abc import Iterator
import os
import threading

from je_file_tree.core.export import export_table_csv
from je_file_tree.core.pacing import give_way
from je_file_tree.core.search import SearchResult

_COLUMNS = ("path", "kind", "size_bytes", "counted_bytes", "modified_unix", "error")


def _rows(result: SearchResult, cancel: threading.Event) -> Iterator[tuple[str, ...]]:
    rows = result.rows
    if rows is None or len(rows.nodes) != result.count:
        raise ValueError("Incomplete search result")
    total = 0
    for node, included in zip(rows.nodes, rows.included, strict=True):
        if cancel.is_set():
            raise InterruptedError("Search export stopped")
        give_way()
        size = node.size
        counted = size if included else 0
        total += counted
        kind = "link" if node.is_link else "folder" if node.is_dir else "file"
        yield (node.path or node.name, kind, str(size), str(counted), str(node.modified or ""), node.error or "")
    if cancel.is_set():
        raise InterruptedError("Search export stopped")
    if total != result.size:
        raise ValueError("Search totals changed")


def export_matches(result: SearchResult, target: str | os.PathLike[str], cancel: threading.Event) -> int:
    """Publish all captured matches together, without reevaluating relative dates or analysis terms."""
    return export_table_csv(_COLUMNS, _rows(result, cancel), target, cancel=cancel)
