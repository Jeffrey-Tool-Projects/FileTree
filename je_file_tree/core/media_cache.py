"""Bounded process-local media header cache. Never retain a path, Node or file contents."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import threading
from typing import TYPE_CHECKING

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.snapshot import stable_snapshot

if TYPE_CHECKING:
    from je_file_tree.core.media_distribution import Issue, Resolution, VectorCanvas

PARSER_VERSION = 1
_Key = tuple[int, bytes, str]


@dataclass(frozen=True, slots=True)
class Header:
    """Results detached from their original source, including a stable parser diagnosis."""

    resolution: Resolution | None
    issue: Issue | None
    canvas: VectorCanvas | None
    duration: float
    codec: str


class MediaCache:
    """Share successful reads across scans without sharing file-operation authority."""

    def __init__(self, capacity: int = 100_000) -> None:
        self._items: OrderedDict[_Key, Header] = OrderedDict()
        self._lock = threading.Lock()
        self._capacity = max(0, capacity)

    @staticmethod
    def _key(node: Node, version: int) -> _Key:
        if not node.snapshot:
            raise ValueError("Unidentified media cannot be cached")
        return version, stable_snapshot(node.snapshot), extension_of(node.name)

    def lookup(self, node: Node, version: int) -> Header | None:
        """Call only inside a verified source open. Recheck the snapshot before publication."""
        key = self._key(node, version)
        with self._lock:
            result = self._items.get(key)
            if result is not None:
                self._items.move_to_end(key)
            return result

    def store(self, node: Node, version: int, header: Header) -> None:
        """Publish parsed metadata only after the source's final snapshot check."""
        key = self._key(node, version)
        with self._lock:
            self._items[key] = header
            self._items.move_to_end(key)
            while len(self._items) > self._capacity:
                self._items.popitem(last=False)
