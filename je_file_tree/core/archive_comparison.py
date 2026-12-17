"""Bounded, read-only ZIP content candidates, independent of exact duplicate proofs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
import hashlib
import stat
import struct
import threading
import zipfile
import zlib

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.archives import ArchiveCancelledError, ArchiveError, MetadataReader, member_parts, opened
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import (
    PhotoSearchCancelledError, SimilarPhotoGroup, SimilarPhotoResult, check_cancel,
)
from je_file_tree.core.snapshot import unpack_snapshot

MAX_EXPANDED = 256 << 20
_MAX_MEMBERS = 10_000
_MAX_ARCHIVES = 10_000
_CHUNK = 128 << 10
_MAX_DIRECTORY = 2 << 20
_ERRORS = (OSError, ValueError, EOFError, NotImplementedError, zipfile.BadZipFile, zlib.error, struct.error)


class _Reader(MetadataReader):
    """Bound the central directory before ZipFile builds objects, plus the total input read."""

    def read(self, size: int = -1) -> bytes:
        if size > _MAX_DIRECTORY:
            raise ArchiveError("Oversized ZIP directory")
        return super().read(size)


def _members(archive: zipfile.ZipFile, cancel: threading.Event) -> dict[str, zipfile.ZipInfo]:
    entries = archive.infolist()
    if len(entries) > _MAX_MEMBERS:
        raise ArchiveError("Too many ZIP entries")
    files = {}
    names = set()
    total = 0
    for info in entries:
        check_cancel(cancel)
        parts = member_parts(info.orig_filename)
        mode = stat.S_IFMT(info.external_attr >> 16)
        if (not parts or info.flag_bits & 1 or mode not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise ArchiveError("Unsafe or unsupported ZIP entry")
        name = "/".join(parts)
        if name in names or (info.is_dir() and info.file_size):
            raise ArchiveError("Ambiguous ZIP entry")
        names.add(name)
        total += info.file_size
        if total > MAX_EXPANDED:
            raise ArchiveError("Oversized ZIP contents")
        if not info.is_dir():
            files[name] = info
    if not files:
        raise ArchiveError("No ZIP files")
    for path in names:
        check_cancel(cancel)
        name = path
        while "/" in name:
            name = name.rsplit("/", 1)[0]
            if name in files:
                raise ArchiveError("ZIP file and directory conflict")
    return files


def _signature(node: Node, cancel: threading.Event) -> bytes:
    digest = hashlib.sha256()
    with opened(node) as source, zipfile.ZipFile(_Reader(source, cancel)) as archive:
        for path, info in sorted(_members(archive, cancel).items()):
            check_cancel(cancel)
            name = path.encode("utf-8")
            digest.update(struct.pack("<IQ", len(name), info.file_size))
            digest.update(name)
            count = 0
            with archive.open(info) as stream:
                while block := stream.read(_CHUNK):
                    check_cancel(cancel)
                    give_way()
                    count += len(block)
                    digest.update(block)
            if count != info.file_size:
                raise ArchiveError("Incomplete ZIP entry")
    return digest.digest()


def match_archives(root: Node, minimum: int, cancel: threading.Event,
                   progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Match file paths and expanded bytes, ignoring compression, ordering and directory markers."""
    buckets = defaultdict(list)
    seen = set()
    read = skipped = 0
    limited = False
    for node in root.iter_files():
        check_cancel(cancel)
        give_way()
        if node.size < minimum or extension_of(node.name) != ".zip":
            continue
        if read + skipped >= _MAX_ARCHIVES:
            limited = True
            break
        identity = unpack_snapshot(node.snapshot).identity if node.snapshot else (0, 0)
        if identity[1] and identity in seen:
            skipped += 1
        else:
            try:
                digest = _signature(node, cancel)
            except ArchiveCancelledError as exc:
                raise PhotoSearchCancelledError from exc
            except _ERRORS:
                skipped += 1
            else:
                seen.add(identity)
                buckets[digest].append(node)
                read += 1
        progress(read, skipped)
    check_cancel(cancel)
    groups = [SimilarPhotoGroup(files, [0] * len(files)) for files in buckets.values() if len(files) > 1]
    groups.sort(key=lambda group: -sum(node.size for node in group.files))
    return SimilarPhotoResult(groups, read, skipped, 0, limited=limited)
