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


def export_matches(result: SearchResult, target: str | os.PathLike[str], cancel: threading.Event) -> int:
    """Publish all captured matches together, without reevaluating relative dates or analysis terms."""
    return export_table_csv(_COLUMNS, _rows(result, cancel), target, cancel=cancel)
