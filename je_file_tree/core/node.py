"""The scanned tree: one ``Node`` per folder, file or link."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from je_file_tree.core.snapshot import snapshot_times

# ``Node.error`` of a folder the exclusions skipped (re-exported by ``core/scanner.py``).
# The scanner leaves such a folder out of its parents' ``dir_count``, so removing or
# replacing it must not subtract a folder it never added.
EXCLUDED = "excluded: skipped by the exclusions"
_BULK_JOIN_MIN = 6


def _own_folder(node: Node) -> int:
    """1 when ``node`` itself is counted in its parents' ``dir_count``, else 0."""
    return int(node.is_dir and not node.is_link and node.error != EXCLUDED)


class _Unset:
    """No value given (``owner`` and ``accounting`` may also be set to None on purpose)."""

    __slots__ = ()


_UNSET = _Unset()


class _Rare:
    """``Node.owner`` with the rarely set ``accounting`` and ``is_link``: only links and counted nodes have one."""

    __slots__ = ("accounting", "is_link", "owner")

    def __init__(self, owner: int | bytes | None, accounting: tuple[int, int] | None, is_link: bool) -> None:
        self.owner, self.accounting, self.is_link = owner, accounting, is_link


def _pack_extra(owner: int | bytes | None, accounting: tuple[int, int] | None, is_link: bool) -> object:
    return owner if accounting is None and not is_link else _Rare(owner, accounting, is_link)


def _unpack_extra(extra: object) -> tuple[int | bytes | None, tuple[int, int] | None, bool]:
    if type(extra) is _Rare:
        return extra.owner, extra.accounting, extra.is_link  # type: ignore[attr-defined]
    return extra, None, False  # type: ignore[return-value]


@dataclass(slots=True, eq=False, init=False, repr=False)
class Node:
    """One entry of a scanned tree.

    ``allocated`` is the space taken on disk (see ``je_file_tree.core.allocation``).
    For a folder, ``size``, ``allocated``, ``file_count``, ``dir_count`` and ``modified`` are
    totals over everything beneath it (filled in by the scanner once the whole
    tree is read), and ``children`` is a list sorted largest first. A file keeps
    the shared empty tuple instead, which saves a list per file on trees with
    millions of them. A link (symlink or Windows junction) is kept as an entry of
    size 0 and is never followed, so a loop can never make a scan run forever.

    Only the root stores a full path (as its ``name``); every other path is
    rebuilt from the names on the way up, see ``path``.
    An empty root name is reserved for a virtual multi-scan root: its path is None, and its
    immediate children retain absolute source names. It never represents a filesystem entry.
    ``owner`` is a recorded regular-file POSIX uid or optional Windows SID bytes; None is unknown.
    ``accounting`` optionally holds counted logical/allocation bytes; named totals never change.
    An accounted root always has this tuple, including when no hard-link alias was observed.
    ``owner``, ``accounting`` and ``is_link`` are ordinary attributes and constructor arguments (in the
    same positions as before) kept in one slot, ``_extra``: the owner itself, or a small record on the
    rare links and counted nodes. Twelve slots make a node 128 bytes instead of 144 (CPython allocates in
    16-byte steps), about 15 MiB on a million entries (U-20261217-98). ``dataclasses.replace``, ``copy``
    and pickling carry ``_extra`` with the other fields; ``owner=``, ``accounting=`` or ``is_link=``
    given to ``replace`` or the constructor take precedence. ``repr`` reads as it always did.
    """

    name: str
    is_dir: bool
    size: int = 0
    file_count: int = 0
    dir_count: int = 0
    modified: float = 0.0
    error: str | None = None
    allocated: int = 0
    children: list[Node] | tuple[()] = field(default=())
    parent: Node | None = field(default=None, repr=False)
    snapshot: bytes | None = field(default=None, repr=False)
    _extra: object = field(default=None, repr=False)  # owner, or a _Rare record (see the properties)

    def __init__(self, name: str, is_dir: bool, size: int = 0, file_count: int = 0,  # noqa: PLR0913, PLR0917
                 dir_count: int = 0, modified: float = 0.0, is_link: bool | _Unset = _UNSET,
                 error: str | None = None,
                 allocated: int = 0, children: list[Node] | tuple[()] = (), parent: Node | None = None,
                 snapshot: bytes | None = None, owner: int | bytes | None | _Unset = _UNSET,
                 accounting: tuple[int, int] | None | _Unset = _UNSET, _extra: object = None) -> None:
        """The same arguments, in the same order and with the same defaults, as the generated one had."""
        self.name, self.is_dir, self.size, self.file_count, self.dir_count = name, is_dir, size, file_count, dir_count
        self.modified, self.error, self.allocated = modified, error, allocated
        self.children, self.parent, self.snapshot = children, parent, snapshot
        if owner is _UNSET and accounting is _UNSET and (
                is_link is _UNSET or (is_link is False and type(_extra) is not _Rare)):
            self._extra = _extra  # the common case: a plain entry, or a copy's own value from ``replace``
            return
        kept_owner, kept_accounting, kept_link = _unpack_extra(_extra)
        self._extra = _pack_extra(kept_owner if owner is _UNSET else owner,  # type: ignore[arg-type]
                                  kept_accounting if accounting is _UNSET else accounting,  # type: ignore[arg-type]
                                  kept_link if is_link is _UNSET else bool(is_link))

    def __repr__(self) -> str:
        """The text the generated ``repr`` gave before ``is_link`` moved into ``_extra``."""
        return (f"Node(name={self.name!r}, is_dir={self.is_dir!r}, size={self.size!r}, "
                f"file_count={self.file_count!r}, dir_count={self.dir_count!r}, modified={self.modified!r}, "
                f"is_link={self.is_link!r}, error={self.error!r}, allocated={self.allocated!r}, "
                f"children={self.children!r})")

    @property
    def owner(self) -> int | bytes | None:
        """Recorded owner: a POSIX uid, Windows SID bytes, or None when unknown."""
        extra = self._extra
        return extra.owner if type(extra) is _Rare else extra  # type: ignore[return-value]

    @owner.setter
    def owner(self, value: int | bytes | None) -> None:
        _owner, accounting, is_link = _unpack_extra(self._extra)
        self._extra = _pack_extra(value, accounting, is_link)

    @property
    def accounting(self) -> tuple[int, int] | None:
        """Counted logical and allocated bytes once per recorded identity, or None."""
        extra = self._extra
        return extra.accounting if type(extra) is _Rare else None  # type: ignore[attr-defined]

    @accounting.setter
    def accounting(self, value: tuple[int, int] | None) -> None:
        owner, _accounting, is_link = _unpack_extra(self._extra)
        self._extra = _pack_extra(owner, value, is_link)

    @property
    def is_link(self) -> bool:
        """A symlink or junction, recorded as an entry and never followed."""
        extra = self._extra
        return type(extra) is _Rare and extra.is_link  # type: ignore[attr-defined]

    @is_link.setter
    def is_link(self, value: bool) -> None:
        owner, accounting, _is_link = _unpack_extra(self._extra)
        self._extra = _pack_extra(owner, accounting, bool(value))

    @property
    def accounted_size(self) -> int:
        """Optional once-per-recorded-identity total; size always retains each named file's true length."""
        return self.size if self.accounting is None else self.accounting[0]

    @property
    def accounted_allocated(self) -> int:
        """Optional once-per-recorded-identity allocation; allocated retains the per-name estimate."""
        return self.allocated if self.accounting is None else self.accounting[1]

    @property
    def accessed(self) -> float | None:
        """Recorded file access time, if optional capture was enabled; it does not prove actual use."""
        return snapshot_times(self.snapshot)[0]

    @property
    def created(self) -> float | None:
        """Recorded file birth time, if the platform provides it and optional capture was enabled."""
        return snapshot_times(self.snapshot)[1]

    @property
    def path(self) -> str | None:
        """The full path, or None for an empty-named virtual root with no filesystem identity."""
        if not self.name and self.parent is None:
            return None
        names = []
        node: Node | None = self
        while node is not None:
            names.append(node.name)
            node = node.parent
        names.reverse()
        # Keep both possible roots, including the empty multi-scan parent, under
        # os.path.join's drive/UNC rules. Joining the remaining components once
        # took 21 µs vs 297 µs for 400 names on Windows, with a gain from six.
        if len(names) >= _BULK_JOIN_MIN:
            tail = os.sep.join(names[2:])
            # An absolute component, empty intermediate name or alternate drive
            # can reset the prefix. Preserve native semantics for such inputs.
            if (not tail.startswith(os.sep) and os.sep * 2 not in tail
                    and (not os.altsep or (os.altsep not in tail and ":" not in tail))):
                return os.path.join(names[0], names[1], tail)
        return os.path.join(*names)

    @property
    def depth(self) -> int:
        """How many levels below the root this entry is (0 for the root)."""
        depth = 0
        node = self.parent
        while node is not None:
            depth += 1
            node = node.parent
        return depth

    def share_of_parent(self) -> float:
        """This entry's size as a fraction (0..1) of its parent's size; 1.0 for the root."""
        if self.parent is None:
            return 1.0
        if self.parent.size <= 0:
            return 0.0
        return self.size / self.parent.size

    def iter_nodes(self) -> Iterator[Node]:
        """Every node beneath (and including) this one, parents before children."""
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def iter_files(self) -> Iterator[Node]:
        """Every file beneath this node (links excluded)."""
        return (node for node in self.iter_nodes() if not node.is_dir and not node.is_link)

    def is_in(self, root: Node) -> bool:
        """Whether this entry is ``root`` or hangs beneath it (False once it or a folder above was detached)."""
        top = self
        while top.parent is not None:
            top = top.parent
        return top is root

    def detach(self) -> None:
        """Take this entry out of the tree and subtract its totals from every folder above it.

        Used after the entry was deleted from disk, so the numbers stay right
        without a rescan. Does nothing for the root.
        """
        parent = self.parent
        if parent is None or not isinstance(parent.children, list):
            return
        parent.children.remove(self)
        self.parent = None
        folders = self.dir_count + _own_folder(self)
        _subtract_totals(parent, self.size, self.allocated, self.file_count, folders)

    def replace_with(self, new: Node) -> None:
        """Put ``new`` (a fresh scan of this same folder) in this entry's place and correct every total above it.

        ``new`` takes this entry's name, so a rescan's full-path root reads like
        the child it replaces. Does nothing for the root.
        """
        parent = self.parent
        if parent is None or not isinstance(parent.children, list):
            return
        position = next(index for index, child in enumerate(parent.children) if child is self)
        new.name = self.name
        new.parent = parent
        parent.children[position] = new
        self.parent = None
        size = new.size - self.size
        allocated = new.allocated - self.allocated
        files = new.file_count - self.file_count
        folders = new.dir_count + _own_folder(new) - self.dir_count - _own_folder(self)
        node: Node | None = parent
        while node is not None:
            node.size += size
            node.allocated += allocated
            node.file_count += files
            node.dir_count += folders
            node.modified = max(node.modified, new.modified)
            node = node.parent


class Outermost(list):
    """A list its maker already reduced with ``outermost`` (or a subset of one): ``outermost`` returns it as is.

    Building a review of 500,000 selected siblings repeated that pass three times; each one touches every
    node (about 70 ms on Windows). Only wrap lists whose entries cannot contain each other or repeat.
    """


PACE_EVERY = 256  # entries between two calls of a ``pace`` step: a fraction of a millisecond of work


def outermost(nodes: Iterable[Node], *, pace: Callable[[], object] | None = None) -> list[Node]:
    """``nodes`` without repeats and without those inside another one of them, in the order given.

    Moving or deleting a folder takes everything in it along, so this is the set to act on when
    several entries were picked. A worker passes ``pace`` (``pacing.give_way``): called every
    ``PACE_EVERY`` entries, so a long list never holds up the window (U-20261119-06).
    """
    if isinstance(nodes, Outermost):
        return list(nodes)
    if pace is None and isinstance(nodes, (list, tuple)) and nodes:
        parent = nodes[0].parent
        # Siblings cannot contain each other. Plain Node uses identity equality and hashing.
        if all(type(node) is Node and node.parent is parent for node in nodes):
            return list(dict.fromkeys(nodes))
    chosen: dict[int, Node] = {}
    for count, node in enumerate(nodes):
        if pace is not None and count % PACE_EVERY == 0:
            pace()
        chosen.setdefault(id(node), node)
    kept: list[Node] = []
    previous = None
    include = True
    for count, node in enumerate(chosen.values()):
        if pace is not None and count % PACE_EVERY == 0:
            pace()
        if pace is not None or node.parent is not previous:
            previous = above = node.parent
            while above is not None and id(above) not in chosen:
                above = above.parent
            include = above is None
        if include:
            kept.append(node)
    return kept


def folder_holding(root: Node, path: str) -> Node | None:
    """The deepest scanned folder of ``root`` that is or holds ``path``; ``root`` itself when ``path`` holds it.

    None when ``path`` and the scan do not overlap. A combined scan (a virtual root) is searched per
    source. Compares names only (case-insensitively where the system is); nothing on disk is read.
    """
    wanted = os.path.normcase(os.path.normpath(path))

    def inside(folder: str, entry: str) -> bool:
        return entry == folder or entry.startswith(folder.rstrip("\\/") + os.sep)

    for start in root.children if root.path is None else (root,):
        if start.path is None:
            continue
        base = os.path.normcase(os.path.normpath(start.path))
        if inside(wanted, base):  # the change is above this scan: all of it may have changed
            return start
        if not inside(base, wanted):
            continue
        folder = start
        for name in wanted[len(base):].strip("\\/").split(os.sep) if wanted != base else ():
            below = next((child for child in folder.children if child.is_dir and not child.is_link
                          and os.path.normcase(child.name) == name), None)
            if below is None:
                break
            folder = below
        return folder
    return None


def detach_many(nodes: Iterable[Node]) -> None:
    """Detach captured outermost entries, filtering each affected sibling list once.

    Duplicates and descendants of chosen entries count once. Roots, immutable child collections and
    entries absent from their recorded parent are ignored. Survivor order and list identity stay intact;
    only captured parent links and named totals change. No descendant walk or filesystem access occurs.
    """
    parents: dict[Node, set[Node]] = {}
    for node in outermost(nodes):
        parent = node.parent
        if parent is not None and isinstance(parent.children, list):
            parents.setdefault(parent, set()).add(node)
    for parent, wanted in parents.items():
        kept, removed = [], []
        for child in parent.children:
            (removed if child in wanted else kept).append(child)
        if not removed:
            continue
        parent.children[:] = kept
        for child in removed:
            child.parent = None
        _subtract_totals(parent, sum(child.size for child in removed), sum(child.allocated for child in removed),
                         sum(child.file_count for child in removed),
                         sum(child.dir_count + _own_folder(child) for child in removed))


def _subtract_totals(parent: Node, size: int, allocated: int, files: int, folders: int) -> None:
    node: Node | None = parent
    while node is not None:
        node.size -= size
        node.allocated -= allocated
        node.file_count -= files
        node.dir_count -= folders
        node = node.parent
