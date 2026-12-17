"""Read-only file comparisons and keeper recommendations, independent of exact duplicate proofs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
import os
import re
import threading
import unicodedata

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.duplicates import DuplicateGroup, DuplicateResult
from je_file_tree.core.node import Node, folder_holding
from je_file_tree.core.pacing import give_way
from je_file_tree.core.similar_photos import MediaQuality, SimilarPhotoGroup, SimilarPhotoResult, check_cancel
from je_file_tree.core.snapshot import unpack_snapshot

METADATA_MODES = ("same_name", "same_size", "same_suffix", "similar_name")
LOCATIONS = ("all", "different_folders", "different_drives", "two_folders")
_COPY = re.compile(r"(?:[\s._-]+(?:copy|副本|複製|复制|コピー|복사본)(?:[\s._-]*\d+)?|\s*\(\d+\))$")
_MAX_FILES = 250_000
_MIN_PAIR = 2


def _normalized(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _under(node: Node, path: str) -> bool:
    if not path or not node.path:
        return False
    base = _normalized(path)
    item = _normalized(node.path)
    return item == base or item.startswith(base.rstrip(os.sep) + os.sep)


def _drive(node: Node) -> int | str | None:
    if node.snapshot:
        return unpack_snapshot(node.snapshot).device
    return os.path.normcase(os.path.splitdrive(node.path or "")[0]) or None


def different_extensions(nodes: Sequence[Node]) -> bool:
    """Detect a renamed suffix within an already verified group."""
    return len({extension_of(node.name) for node in nodes}) > 1


@dataclass(frozen=True, slots=True)
class DriveTotal:
    """Logical bytes across all participating files, including the eventual keeper."""

    label: str
    groups: int
    files: int
    size: int


def drive_totals(groups: Sequence[DuplicateGroup], cancel: threading.Event) -> tuple[DriveTotal, ...]:
    """Aggregate exact groups already filtered to those spanning devices."""
    totals: dict[int | str, DriveTotal] = {}
    for group in groups:
        counts: dict[int | str, int] = defaultdict(int)
        for node in group.files:
            check_cancel(cancel)
            device = _drive(node)
            if device is None:
                continue
            if device not in totals:
                volume = os.path.splitdrive(node.path or "")[0]
                label = f"{volume} (ID {device})" if volume and isinstance(device, int) else volume or f"ID {device}"
                totals[device] = DriveTotal(label, 0, 0, 0)
            counts[device] += 1
        for device, count in counts.items():
            row = totals[device]
            totals[device] = DriveTotal(row.label, row.groups + 1, row.files + count, row.size + group.size * count)
    return tuple(sorted(totals.values(), key=lambda row: (-row.size, row.label)))


@dataclass(frozen=True, slots=True)
class ComparisonScope:
    """Only captured, non-overlapping folders may be used as the two sides of a search."""

    location: str = "all"
    original: str = ""
    comparison: str = ""

    def search_root(self, root: Node) -> Node:
        """Restrict reads without modifying parent pointers or granting access to unscanned paths."""
        if self.location not in LOCATIONS:
            raise ValueError("Unknown comparison scope")
        if self.location != "two_folders":
            return root
        sides = []
        for path in (self.original, self.comparison):
            folder = folder_holding(root, path) if path and os.path.isabs(path) else None
            if folder is None or not folder.path or folder.error or _normalized(folder.path) != _normalized(path):
                raise ValueError("Unavailable comparison folder")
            sides.append(folder)
        if _under(sides[0], self.comparison) or _under(sides[1], self.original):
            raise ValueError("Overlapping comparison folders")
        return Node("", True, children=sides)

    def accepts(self, nodes: Sequence[Node]) -> bool:
        """A cross-location match has at least one member on each side."""
        if self.location == "different_folders":
            return len({node.parent for node in nodes}) > 1
        if self.location == "different_drives":
            return len({_drive(node) for node in nodes} - {None}) > 1
        if self.location == "two_folders":
            return any(_under(n, self.original) for n in nodes) and any(_under(n, self.comparison) for n in nodes)
        return True

    def filter(self, result: DuplicateResult | SimilarPhotoResult) -> DuplicateResult | SimilarPhotoResult:
        """Retain whole matching groups, including their original proofs and representatives."""
        if self.location == "all":
            return result
        groups = [group for group in result.groups if self.accepts(group.files)]
        if isinstance(result, DuplicateResult):
            return replace(result, groups=groups, folders=[g for g in result.folders if self.accepts(g.folders)])
        return replace(result, groups=groups)

    def sample(self, nodes: list[Node], limit: int) -> list[Node]:
        """Keep a witness from each side when a large comparison exceeds the display limit."""
        if limit < _MIN_PAIR:
            return []
        shown = nodes[:limit]
        if len(shown) == len(nodes) or self.accepts(shown):
            return shown
        first = next((node for node in nodes if self.location != "different_drives" or _drive(node) is not None),
                     None)
        if first is None:
            return []
        other = next((node for node in nodes if self.accepts((first, node))), None)
        if other is None:
            return []
        return [first, other, *[node for node in shown if node is not first and node is not other][:limit - 2]]


def _identity_key(node: Node, mode: str) -> str | int:
    if mode == "same_size":
        return node.size
    if mode == "same_suffix":
        return extension_of(node.name)
    name = unicodedata.normalize("NFKC", node.name).casefold()
    if mode == "same_name":
        return name
    stem = os.path.splitext(name)[0]
    return "".join(c for c in _COPY.sub("", stem) if c.isalnum())


def metadata_matches(root: Node, mode: str, minimum: int, cancel: threading.Event,
                     progress: Callable[[int, int], None]) -> SimilarPhotoResult:
    """Group on scan metadata alone. Never authorize exact-copy operations."""
    if mode not in METADATA_MODES:
        raise ValueError("Unknown comparison kind")
    buckets = defaultdict(list)
    seen = set()
    count = skipped = 0
    limited = False
    for file in root.iter_files():
        check_cancel(cancel)
        give_way()
        if file.error or file.size < minimum:
            continue
        if count >= _MAX_FILES:
            limited = True
            break
        if file.snapshot:
            identity = unpack_snapshot(file.snapshot).identity
            if identity[1] and identity in seen:
                skipped += 1
                continue
            seen.add(identity)
        key = _identity_key(file, mode)
        if key != "":
            buckets[key].append(file)
        count += 1
        progress(count, skipped)
    matches = []
    for nodes in buckets.values():
        check_cancel(cancel)
        if len(nodes) > 1:
            matches.append(SimilarPhotoGroup(nodes, [0] * len(nodes)))
    matches.sort(key=lambda group: -sum(node.size for node in group.files))
    return SimilarPhotoResult(matches, count, skipped, 0, limited=limited)


def _preferred_drive(nodes: Sequence[Node], path: str) -> Node | None:
    drive = os.path.normcase(os.path.splitdrive(path)[0])
    if drive:
        return next((node for node in nodes
                     if os.path.normcase(os.path.splitdrive(node.path or "")[0]) == drive), None)
    # POSIX mount names need not share a prefix with the other aliases of a volume.
    example = next((node for node in nodes if _under(node, path)), None)
    if example is not None and (device := _drive(example)) is not None:
        return next(node for node in nodes if _drive(node) == device)
    return None


def recommend(nodes: Sequence[Node], strategy: str, path: str, quality: dict[Node, MediaQuality]) -> Node | None:
    """Recommend one visible member for review. Missing evidence never makes a choice."""
    if strategy in ("created", "oldest", "newest"):
        def timestamp(node: Node) -> float:
            return (node.created or 0) if strategy == "created" else node.modified
        choose = max if strategy == "newest" else min
        return choose((node for node in nodes if timestamp(node) > 0), key=timestamp, default=None)
    if strategy in ("folder", "drive"):
        if not os.path.isabs(path):
            return None
        if strategy == "drive":
            return _preferred_drive(nodes, path)
        return next((node for node in nodes if _under(node, path)), None)
    return _quality_pick(nodes, strategy, quality)


def recommend_chain(nodes: Sequence[Node], strategies: Sequence[str], path: str,
                    quality: dict[Node, MediaQuality]) -> Node | None:
    """Apply keep rules in order, each breaking the ties the previous one left; choose only a single winner.

    A rule without evidence for any remaining member is skipped. Members still tied after the last rule
    mean no choice (None): FileTree never picks one of equal candidates on its own.
    """
    candidates = list(nodes)
    for strategy in strategies:
        best = _best(candidates, strategy, path, quality)
        if best:
            candidates = best
        if len(candidates) == 1:
            return candidates[0]
    return None


def _best(nodes: list[Node], strategy: str, path: str, quality: dict[Node, MediaQuality]) -> list[Node]:
    """Every member tied for best under one rule (empty without evidence)."""
    if strategy in ("folder", "drive"):
        if not os.path.isabs(path):
            return []
        if strategy == "folder":
            return [node for node in nodes if _under(node, path)]
        chosen = _preferred_drive(nodes, path)
        return [node for node in nodes if chosen is not None and _drive(node) == _drive(chosen)]
    score = _score(strategy, quality)
    scored = [(value, node) for node in nodes if (value := score(node)) is not None]
    if not scored:
        return []
    top = max(value for value, _node in scored)
    return [node for value, node in scored if value == top]


def _score(strategy: str, quality: dict[Node, MediaQuality]):
    """A key where larger is better, or None for a member without evidence."""
    def facts(node: Node) -> MediaQuality:
        return quality.get(node, MediaQuality())

    scores = {
        "newest": lambda node: node.modified if node.modified > 0 else None,
        "oldest": lambda node: -node.modified if node.modified > 0 else None,
        "created": lambda node: -node.created if node.created else None,
        "resolution": lambda node: facts(node).width * facts(node).height or None,
        "metadata": lambda node: facts(node).tags or None,
        "detail": lambda node: facts(node).detail or None,
    }
    if strategy.startswith("format:"):
        wanted = strategy.removeprefix("format:")
        return lambda node: 1 if wanted and node in quality and quality[node].image_format == wanted else None
    return scores.get(strategy, lambda _node: None)


def _quality_pick(nodes: Sequence[Node], strategy: str, quality: dict[Node, MediaQuality]) -> Node | None:
    if strategy.startswith("format:"):
        preferred = strategy.removeprefix("format:")
        if not preferred:
            return None
        matches = (node for node in nodes if node in quality and quality[node].image_format == preferred)
        return max(matches, key=lambda node: quality[node].width * quality[node].height, default=None)
    if strategy in ("resolution", "metadata", "detail"):
        def score(node: Node) -> int:
            facts = quality.get(node, MediaQuality())
            if strategy == "detail":
                return facts.detail
            return facts.width * facts.height if strategy == "resolution" else facts.tags
        return max((node for node in nodes if score(node)), key=score, default=None)
    return None
