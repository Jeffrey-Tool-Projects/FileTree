"""Documents with similar text, or a similar structure (keys, tags, columns), found by shingle sketches.

Each document is reduced to the set of its overlapping token runs ("shingles"); two documents are similar
when those sets overlap (Jaccard similarity). A one-permutation signature keeps the smallest shingle hash
in each of ``SKETCH`` hash ranges (512 bytes per document), and the share of equal ranges estimates the
similarity. Only documents that agree on a whole LSH band are compared, a band at a time and against at
most ``_LEADERS`` representatives per bucket, so neither identical copies nor large families need all
pairs (U-20261217-75 measures 50,000 documents).

The text mode compares words, ignoring case and punctuation: edited copies, exports and versions of one
report. The structure mode compares JSON keys, XML/HTML tags, YAML keys or CSV header names in order:
files filled from the same template. Both are heuristics for review; they never authorise an operation.
At most ``READ_LIMIT`` bytes are read per file (DOCX/ODT text comes from its main XML part); links,
unreadable entries and additional hard-link names are skipped; a file that changed since the scan
is reported as skipped (it is read through ``archives.opened``, which checks its recorded identity).
Measured 2026-12-17 (Windows, Python 3.14, one thread): 2,000 generated 4 KiB text files in 500
families of four edited versions were grouped exactly; see U-20261217-67 and U-20261217-70 for times.
"""

from __future__ import annotations

import re
import threading
import zipfile
import zlib
from array import array
from collections import defaultdict
from collections.abc import Callable
from hashlib import blake2b

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.archives import opened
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
SKETCH = 64  # hash ranges per signature
_RANGE_SHIFT = 58  # the top 6 bits of a 64-bit hash choose its range
_RANGE_MASK = (1 << _RANGE_SHIFT) - 1
_EMPTY = (1 << 64) - 1
_BANDS, _ROWS = 16, 4  # LSH: documents sharing all four values of any band are compared
_LEADERS = 64  # representatives kept per bucket
_SHINGLE = {"text": 4, "structure": 3}
_MAX_FILES = 50_000
_WORD = re.compile(r"\w+", re.UNICODE)
_TAG = re.compile(r"<\s*([A-Za-z][\w:.-]*)")
_KEY = re.compile(r'"([^"\\]{1,80})"\s*:')
_YAML_KEY = re.compile(r"^\s*([\w.-]{1,80})\s*:", re.MULTILINE)
_MARKUP = re.compile(r"<[^>]+>")


def read_text(node: Node) -> str | None:
    """Up to ``READ_LIMIT`` bytes of a recorded file as text, through a verified no-follow descriptor.

    None when the file changed since the scan, is a link or a cloud placeholder (``archives.opened``
    refuses those), or cannot be read as a document.
    """
    suffix = extension_of(node.name)
    try:
        with opened(node) as stream:
            if suffix in _PACKAGES:
                with zipfile.ZipFile(stream) as package, package.open(_PACKAGES[suffix]) as part:
                    return _MARKUP.sub(" ", part.read(READ_LIMIT).decode("utf-8", "replace"))
            data = stream.read(READ_LIMIT)
    except (OSError, KeyError, ValueError, EOFError, NotImplementedError, RuntimeError, zipfile.BadZipFile,
            zlib.error):
        return None  # a damaged, encrypted or unsupported archive is skipped; the batch goes on
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:4096]:
        return None  # binary content under a text suffix
    return data.decode("utf-8-sig", "replace")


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


def sketch(words: list[str], size: int) -> array:
    """A one-permutation signature: the smallest shingle hash in each of ``SKETCH`` hash ranges.

    Aligned per range, so two signatures compare position by position and split into LSH bands; stored
    as an ``array`` of ``SKETCH`` 64-bit values (512 bytes), an empty range holding ``_EMPTY``.
    """
    if len(words) < size:
        shingles = {" ".join(words)} if words else set()
    else:
        shingles = {" ".join(words[index:index + size]) for index in range(len(words) - size + 1)}
    signature = array("Q", [_EMPTY]) * SKETCH
    for shingle in shingles:
        value = int.from_bytes(blake2b(shingle.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "little")
        position, rest = value >> _RANGE_SHIFT, value & _RANGE_MASK
        signature[position] = min(signature[position], rest)
    return signature


def similarity(left: array, right: array) -> float:
    """Estimated Jaccard similarity: equal ranges among the ranges either document filled."""
    used = equal = 0
    for first, second in zip(left, right, strict=True):
        if first != _EMPTY or second != _EMPTY:
            used += 1
            equal += first == second
    return equal / used if used else 0.0


def similar_documents(root: Node, mode: str, min_size: int, difference: int, cancel: threading.Event,
                      progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Groups whose members differ from the first by at most ``difference`` percent.

    Cancelling raises ``PhotoSearchCancelledError``, like the other similarity searches.
    """
    if mode not in _SHINGLE or not 0 <= difference <= 100:  # noqa: PLR2004 - a percentage
        raise ValueError("invalid document comparison")
    sketches, read, skipped, limited = _sketches(root, mode, min_size, cancel, progress)
    groups, capped = _groups(sketches, 1 - difference / 100, cancel)
    return SimilarPhotoResult(groups, read, skipped, difference, limited=limited or capped)


def _sketches(root: Node, mode: str, min_size: int, cancel: threading.Event,
              progress: Callable[[int, int], None]) -> tuple[dict[Node, array], int, int, bool]:
    sketches: dict[Node, array] = {}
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
        text = read_text(node) if node.path else None
        if text is None:
            skipped += 1
        else:
            words = tokens(text, suffix, mode)
            if words:
                sketches[node] = sketch(words, _SHINGLE[mode])
            read += 1
        progress(read, skipped)
    return sketches, read, skipped, False


def _groups(sketches: dict[Node, array], threshold: float,
            cancel: threading.Event) -> tuple[list[SimilarPhotoGroup], bool]:
    """Union documents that share an LSH band bucket and pass the similarity check; bounded work and memory.

    One band is bucketed at a time (one dictionary entry per document). Inside a bucket every member is
    compared with at most ``_LEADERS`` representatives, so a family of any size, identical copies included,
    costs linear time instead of all pairs. A bucket that needs more representatives sets ``limited``:
    some similar pairs may then be missing, and the panel says so.
    """
    nodes = list(sketches)
    signatures = [sketches[node] for node in nodes]
    parent = list(range(len(nodes)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    limited = False
    for band in range(_BANDS):
        check_cancel(cancel)
        low = band * _ROWS
        buckets: dict[bytes, list[int]] = defaultdict(list)
        for index, signature in enumerate(signatures):
            rows = signature[low:low + _ROWS]
            if any(value != _EMPTY for value in rows):
                buckets[rows.tobytes()].append(index)
        for members in buckets.values():
            if len(members) > 1:
                limited |= _merge(members, signatures, threshold, find, parent, cancel)
        del buckets
    return _collect(nodes, signatures, find, cancel), limited


def _merge(members: list[int], signatures: list[array], threshold: float, find, parent: list[int],
           cancel: threading.Event) -> bool:
    """Join each member to the first similar representative; True when the representative cap was hit."""
    leaders: list[int] = []
    capped = False
    for count, member in enumerate(members):
        if count % 1024 == 0:
            check_cancel(cancel)
            give_way()
        for leader in leaders:
            if find(leader) == find(member) or similarity(signatures[leader], signatures[member]) >= threshold:
                parent[find(member)] = find(leader)
                break
        else:
            if len(leaders) < _LEADERS:
                leaders.append(member)
            else:
                capped = True
    return capped


def _collect(nodes: list[Node], signatures: list[array], find, cancel: threading.Event) -> list[SimilarPhotoGroup]:
    members: dict[int, list[int]] = defaultdict(list)
    for index in range(len(nodes)):
        members[find(index)].append(index)
    groups = []
    for indexes in members.values():
        check_cancel(cancel)
        if len(indexes) > 1:
            indexes.sort(key=lambda index: (-nodes[index].size, nodes[index].path or nodes[index].name))
            first = signatures[indexes[0]]
            groups.append(SimilarPhotoGroup([nodes[index] for index in indexes],
                                            [round(100 * (1 - similarity(first, signatures[index])))
                                             for index in indexes]))
    groups.sort(key=lambda group: -sum(node.size for node in group.files))
    return groups
