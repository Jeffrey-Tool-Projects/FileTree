"""Bounded process-local media header cache. Never retain a path, Node or file contents."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import json
import math
import threading
from typing import TYPE_CHECKING

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.scan_index import ScanIndex, fingerprint
from je_file_tree.core.snapshot import stable_snapshot

if TYPE_CHECKING:
    from je_file_tree.core.media_distribution import Issue, Resolution, VectorCanvas

_CODEC_LIMIT = 128
PARSER_VERSION = 2
_Key = tuple[int, bytes, str]


@dataclass(frozen=True, slots=True)
class Header:
    """Results detached from their original source, including a stable parser diagnosis."""

    resolution: Resolution | None
    issue: Issue | None
    canvas: VectorCanvas | None
    duration: float
    codec: str
    animated: bool = False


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

    def hints(self, nodes: list[Node], version: int) -> list[Header | None]:
        """Hints alone never authorize use. Revalidate each source before reporting a hit."""
        with self._lock:
            return [self._items.get(self._key(node, version)) if node.snapshot else None for node in nodes]

    def lookup(self, node: Node, version: int) -> Header | None:
        """Retrieve an advisory header without performing file I/O."""
        key = self._key(node, version)
        with self._lock:
            result = self._items.get(key)
            if result is not None:
                self._items.move_to_end(key)
            return result

    def store(self, node: Node, version: int, header: Header, *, persist: bool = True) -> None:
        """Publish parsed metadata only after the source's final snapshot check."""
        key = self._key(node, version)
        with self._lock:
            self._items[key] = header
            self._items.move_to_end(key)
            while len(self._items) > self._capacity:
                self._items.popitem(last=False)


class IndexedMediaCache(MediaCache):
    """Persist successful raster and video probes only. Invalid rows trigger a fresh probe."""

    def __init__(self, index: ScanIndex, memory: MediaCache) -> None:
        super().__init__(0)
        self.index = index
        self.memory = memory

    def _disk_key(self, node: Node, version: int) -> bytes:
        parser, stamp, suffix = self._key(node, version)
        return fingerprint(f"media/{parser}/{suffix}/".encode("utf-8", "surrogatepass") + stamp)

    def hints(self, nodes: list[Node], version: int) -> list[Header | None]:
        """Decode a batch without adding unverified results to the process cache."""
        headers = self.memory.hints(nodes, version)
        missing = {i: self._disk_key(node, version) for i, node in enumerate(nodes)
                   if headers[i] is None and node.snapshot}
        rows = self.index.lookup_many(list(missing.values()))
        for i, key in missing.items():
            headers[i] = self._decode(rows.get(key))
        return headers

    def lookup(self, node: Node, version: int) -> Header | None:
        return self.hints([node], version)[0]

    @staticmethod
    def _decode(raw: bytes | None) -> Header | None:
        if not raw:
            return None
        try:
            values = json.loads(raw)
            if not isinstance(values, list):
                return None
            width, height, duration, codec, animated = values
            if (not isinstance(animated, bool)
                    or not all(type(n) is int and 0 < n < 2**31 for n in (width, height))
                    or type(duration) not in (int, float) or duration < 0 or not math.isfinite(duration)
                    or not isinstance(codec, str) or len(codec) > _CODEC_LIMIT or not codec.isprintable()):
                return None
        except (ValueError, OverflowError, RecursionError):
            return None
        return Header((width, height), None, None, duration, codec, animated)

    def store(self, node: Node, version: int, header: Header, *, persist: bool = True) -> None:
        """Do not carry temporary failures across application restarts."""
        self.memory.store(node, version, header)
        if persist and header.resolution and not header.issue and not header.canvas:
            data = json.dumps([*header.resolution, header.duration, header.codec, header.animated]).encode()
            self.index.put(self._disk_key(node, version), data)
