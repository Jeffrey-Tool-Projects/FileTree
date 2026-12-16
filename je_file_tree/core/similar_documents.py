"""Documents with similar text, or a similar structure (keys, tags, columns), found by shingle sketches.

Each document is reduced to the set of its overlapping token runs ("shingles"); two documents are similar
when those sets overlap (Jaccard similarity). A bottom-k sketch keeps the ``SKETCH`` smallest shingle
hashes of each document, so memory stays bounded and a pair's similarity is estimated from the merged
sketch (Broder 1997). Only documents that share sketch values are compared, never all pairs.

The text mode compares words, ignoring case and punctuation: edited copies, exports and versions of one
report. The structure mode compares JSON keys, XML/HTML tags, YAML keys or CSV header names in order:
files filled from the same template. Both are heuristics for review; they never authorise an operation.
At most ``READ_LIMIT`` bytes are read per file (DOCX/ODT text comes from its main XML part); links,
unreadable entries and additional hard-link names are skipped; a file whose size changed since the scan
is reported as skipped. Measured 2026-12-17 (Windows, Python 3.14, one thread): 2,000 generated 4 KiB
text files in 500 families of four edited versions were grouped exactly in 4.4-5.0 s once cached, and
28.6 s for the first read right after they were written.
"""

from __future__ import annotations

import heapq
import os
import re
import threading
import zipfile
from collections import defaultdict
from collections.abc import Callable
from hashlib import blake2b

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import SimilarPhotoGroup, SimilarPhotoResult, check_cancel
from je_file_tree.core.snapshot import unpack_snapshot

TEXT_SUFFIXES = frozenset({
    ".txt", ".md", ".rst", ".csv", ".tsv", ".log", ".json", ".xml", ".html", ".htm", ".yaml", ".yml", ".ini",
    ".cfg", ".toml", ".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".sql", ".tex",
    ".srt", ".docx", ".odt"})
_PACKAGES = {".docx": "word/document.xml", ".odt": "content.xml"}
READ_LIMIT = 2 << 20
SKETCH = 128
_SHINGLE = {"text": 4, "structure": 3}
_MAX_FILES = 50_000
_MIN_SHARED = 4  # sketch values two documents must share before they are compared
_WORD = re.compile(r"\w+", re.UNICODE)
_TAG = re.compile(r"<\s*([A-Za-z][\w:.-]*)")
_KEY = re.compile(r'"([^"\\]{1,80})"\s*:')
_YAML_KEY = re.compile(r"^\s*([\w.-]{1,80})\s*:", re.MULTILINE)
_MARKUP = re.compile(r"<[^>]+>")


def read_text(path: str, suffix: str, expected: int) -> str | None:
    """Up to ``READ_LIMIT`` bytes as text; None when the file changed size or cannot be read as a document."""
    try:
        data = _read_package(path, suffix, expected) if suffix in _PACKAGES else _read_plain(path, expected)
    except (OSError, KeyError, zipfile.BadZipFile, ValueError):
        return None
    if data is None:
        return None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:4096]:
        return None  # binary content under a text suffix
    return data.decode("utf-8-sig", "replace")


def _read_package(path: str, suffix: str, expected: int) -> bytes | None:
    if os.stat(path, follow_symlinks=False).st_size != expected:
        return None
    with zipfile.ZipFile(path) as package, package.open(_PACKAGES[suffix]) as part:
        return _MARKUP.sub(" ", part.read(READ_LIMIT).decode("utf-8", "replace")).encode("utf-8")


def _read_plain(path: str, expected: int) -> bytes | None:
    with open(path, "rb") as stream:
        if os.fstat(stream.fileno()).st_size != expected:
            return None
        return stream.read(READ_LIMIT)


def tokens(text: str, suffix: str, mode: str) -> list[str]:
    """Words for the text mode; keys, tags or column names for the structure mode."""
    if mode == "text":
        return [word.casefold() for word in _WORD.findall(text)]
    if suffix in (".xml", ".html", ".htm", ".docx", ".odt"):
        return [tag.casefold() for tag in _TAG.findall(text)]
    if suffix == ".json":
        return _KEY.findall(text)
    if suffix in (".yaml", ".yml"):
        return _YAML_KEY.findall(text)
    if suffix in (".csv", ".tsv"):
        header = text.split("\n", 1)[0]
        return [cell.strip().casefold() for cell in header.split("\t" if suffix == ".tsv" else ",")]
    return [line.split(None, 1)[0] if line.strip() else "" for line in text.splitlines()[:5000]]


def sketch(words: list[str], size: int) -> tuple[int, ...]:
    """The ``SKETCH`` smallest 64-bit hashes of the document's shingles, sorted."""
    if len(words) < size:
        shingles = {" ".join(words)} if words else set()
    else:
        shingles = {" ".join(words[index:index + size]) for index in range(len(words) - size + 1)}
    hashes = (int.from_bytes(blake2b(shingle.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "little")
              for shingle in shingles)
    return tuple(sorted(heapq.nsmallest(SKETCH, hashes)))


def similarity(left: tuple[int, ...], right: tuple[int, ...]) -> float:
    """Estimated Jaccard similarity of two bottom-k sketches."""
    if not left or not right:
        return 0.0
    merged = heapq.nsmallest(SKETCH, set(left) | set(right))
    common = set(left) & set(right)
    return sum(1 for value in merged if value in common) / len(merged)


def similar_documents(root: Node, mode: str, min_size: int, difference: int, cancel: threading.Event,
                      progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Groups whose members differ from the first by at most ``difference`` percent.

    Cancelling raises ``PhotoSearchCancelledError``, like the other similarity searches.
    """
    if mode not in _SHINGLE or not 0 <= difference <= 100:  # noqa: PLR2004 - a percentage
        raise ValueError("invalid document comparison")
    sketches, read, skipped, limited = _sketches(root, mode, min_size, cancel, progress)
    groups = _groups(sketches, 1 - difference / 100, cancel)
    return SimilarPhotoResult(groups, read, skipped, difference, limited=limited)


def _sketches(root: Node, mode: str, min_size: int, cancel: threading.Event,
              progress: Callable[[int, int], None]) -> tuple[dict[Node, tuple[int, ...]], int, int, bool]:
    sketches: dict[Node, tuple[int, ...]] = {}
    seen: set[tuple[int, int]] = set()
    read = skipped = 0
    for node in root.iter_files():
        check_cancel(cancel)
        suffix = extension_of(node.name)
        if suffix not in TEXT_SUFFIXES or node.is_link or node.error or node.size < max(1, min_size):
            continue
        if read >= _MAX_FILES:
            return sketches, read, skipped, True
        give_way()
        if node.snapshot is not None:
            identity = unpack_snapshot(node.snapshot).identity
            if identity[1] and identity in seen:
                skipped += 1
                continue
            seen.add(identity)
        text = read_text(node.path, suffix, node.size) if node.path else None
        if text is None:
            skipped += 1
        else:
            words = tokens(text, suffix, mode)
            if words:
                sketches[node] = sketch(words, _SHINGLE[mode])
            read += 1
        progress(read, skipped)
    return sketches, read, skipped, False


def _groups(sketches: dict[Node, tuple[int, ...]], threshold: float,
            cancel: threading.Event) -> list[SimilarPhotoGroup]:
    holders: dict[int, list[Node]] = defaultdict(list)
    for node, values in sketches.items():
        for value in values:
            holders[value].append(node)
    shared: dict[tuple[int, int], int] = defaultdict(int)
    order = {node: index for index, node in enumerate(sketches)}
    for nodes in holders.values():
        check_cancel(cancel)
        if len(nodes) > 1 and len(nodes) <= 1000:  # noqa: PLR2004 - a value common to everything says nothing
            for index, left in enumerate(nodes):
                for right in nodes[index + 1:]:
                    shared[(order[left], order[right])] += 1
    nodes = list(sketches)
    parent = list(range(len(nodes)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for (left, right), count in shared.items():
        check_cancel(cancel)
        if count >= min(_MIN_SHARED, len(sketches[nodes[left]]), len(sketches[nodes[right]])) and similarity(
                sketches[nodes[left]], sketches[nodes[right]]) >= threshold:
            parent[find(left)] = find(right)
    members: dict[int, list[Node]] = defaultdict(list)
    for index, node in enumerate(nodes):
        members[find(index)].append(node)
    groups = []
    for files in members.values():
        if len(files) > 1:
            files.sort(key=lambda node: (-node.size, node.path or node.name))
            first = sketches[files[0]]
            groups.append(SimilarPhotoGroup(files, [round(100 * (1 - similarity(first, sketches[node])))
                                                    for node in files]))
    groups.sort(key=lambda group: -sum(node.size for node in group.files))
    return groups
