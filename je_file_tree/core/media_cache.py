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
PARSER_VERSION = 3
MediaKey = tuple[int, bytes, str]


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
        self._items: OrderedDict[MediaKey, Header] = OrderedDict()
        self._lock = threading.Lock()
        self._capacity = max(0, capacity)

    @staticmethod
    def key(name: str, snapshot: bytes | None, version: int) -> MediaKey | None:
        """Freeze a header identity before querying either cache tier."""
        return (version, stable_snapshot(snapshot), extension_of(name)) if snapshot else None

    def hints(self, nodes: list[Node], version: int) -> list[Header | None]:
        return self.hints_for([self.key(node.name, node.snapshot, version) for node in nodes])

    def hints_for(self, keys: list[MediaKey | None]) -> list[Header | None]:
        """Hints alone never authorize use. Revalidate each source before reporting a hit."""
        with self._lock:
            return [self._items.get(key) if key is not None else None for key in keys]

    def lookup(self, node: Node, version: int) -> Header | None:
        """Retrieve an advisory header without performing file I/O."""
        key = self.key(node.name, node.snapshot, version)
        if key is None:
            raise ValueError("Unidentified media cannot be cached")
        with self._lock:
            result = self._items.get(key)
            if result is not None:
                self._items.move_to_end(key)
            return result

    def store(self, node: Node, version: int, header: Header, *, persist: bool = True) -> None:
        """Publish parsed metadata only after the source's final snapshot check."""
        key = self.key(node.name, node.snapshot, version)
        if key is None:
            raise ValueError("Unidentified media cannot be cached")
        self.store_key(key, header, persist=persist)

    def store_key(self, key: MediaKey, header: Header, *, persist: bool = True) -> None:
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

    @staticmethod
    def _disk_key(key: MediaKey) -> bytes:
        parser, stamp, suffix = key
        return fingerprint(f"media/{parser}/{suffix}/".encode("utf-8", "surrogatepass") + stamp)

    def hints_for(self, keys: list[MediaKey | None]) -> list[Header | None]:
        """Decode identical serialized headers once per bounded batch."""
        headers = self.memory.hints_for(keys)
        missing = {i: self._disk_key(key) for i, key in enumerate(keys)
                   if headers[i] is None and key is not None}
        rows = self.index.lookup_many(list(missing.values()))
        decoded: dict[bytes, Header | None] = {}
        for i, key in missing.items():
            raw = rows.get(key)
            if raw:
                if raw not in decoded:
                    decoded[raw] = self._decode(raw)
                headers[i] = decoded[raw]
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

    def store_key(self, key: MediaKey, header: Header, *, persist: bool = True) -> None:
        """Do not carry temporary failures across application restarts."""
        self.memory.store_key(key, header)
        if persist and header.resolution and not header.issue and not header.canvas:
            data = json.dumps([*header.resolution, header.duration, header.codec, header.animated]).encode()
            self.index.put(self._disk_key(key), data)
