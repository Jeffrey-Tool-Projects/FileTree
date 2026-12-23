"""Atomic append-only audit segments for approved operations, never file contents or restore promises."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import tempfile
import time
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, UTC
from pathlib import Path
from typing import BinaryIO

from je_file_tree.core.export import _atomic_file, spreadsheet_text
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.review_queue import Source
from je_file_tree.core.snapshot import unpack_snapshot

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_SEGMENT_BYTES = 4 * 1024 * 1024
_EVENT_BYTES = 256 * 1024
_LOCK_SECONDS = 2
_SEGMENT = re.compile(r"actions-(\d{8})-([0-9a-f]{32})\.jsonl\Z")
_STATUSES = frozenset({"approved", "moved", "restored", "linked", "compacted", "deleted", "partial", "skipped",
                       "failed"})
_IDENTITY_PARTS = 2
_VERSION = 2
_REVIEW_VERSION = 3
_ORIGINS = {source.name.lower(): source for source in Source}


@dataclass(frozen=True, slots=True)
class OperationOutcome:
    """Observed status, stable reason detail and optional platform-provided Trash destination."""

    status: str
    detail: str = ""
    destination: str | None = None


@dataclass(frozen=True, slots=True)
class BatchObservation:
    """A single Trash batch's reviewed ceiling and two root-volume measurements in bytes."""

    estimate: int | None
    before: int | None
    after: int | None

    @property
    def delta(self) -> int | None:
        """Free-space change including unrelated activity, never summed across overlapping batches."""
        return None if self.before is None or self.after is None else self.after - self.before


@dataclass(frozen=True, slots=True)
class OperationRecord:
    """One approved/result event, with stable IDs and the original item identity."""

    id: str
    batch: str
    timestamp: str
    source: str
    identity: tuple[int, int] | None
    reason: str
    outcome: OperationOutcome
    logical: int | None = None
    retryable: bool = False
    observation: BatchObservation | None = None
    origins: tuple[Source, ...] = ()

    @classmethod
    def approved(cls, batch: str, node: Node, reason: str) -> OperationRecord:
        """Capture the original path/identity before any tree detachment or platform move."""
        identity = unpack_snapshot(node.snapshot).identity if node.snapshot is not None else None
        return cls(uuid.uuid4().hex, batch, _now(), node.path, identity, reason, OperationOutcome("approved"),
                   logical=node.size)

    @classmethod
    def approved_path(cls, batch: str, source: str, snapshot: bytes, reason: str,
                      logical: int | None) -> OperationRecord:
        """The same for an entry that is in no scan (an item in the Recycle Bin)."""
        return cls(uuid.uuid4().hex, batch, _now(), source, unpack_snapshot(snapshot).identity, reason,
                   OperationOutcome("approved"), logical=logical)

    def finished(self, outcome: OperationOutcome) -> OperationRecord:
        """Append a new event for the same operation; the approved event is never edited."""
        return replace(self, timestamp=_now(), outcome=outcome)


@dataclass(frozen=True, slots=True)
class JournalRead:
    """Latest event per operation plus damaged/unavailable segment counts."""

    records: list[OperationRecord]
    invalid: int = 0
    unavailable: int = 0


class OperationJournal:
    """Daily/4 MB atomic JSONL segments, retained for 90 days and at most 50 MB by default."""

    def __init__(self, directory: str | os.PathLike[str], *, days: int = 90, max_bytes: int = 50 * 1024 * 1024) -> None:
        if type(days) is not int or days <= 0 or type(max_bytes) is not int or max_bytes < _EVENT_BYTES:
            raise ValueError("invalid journal retention")
        self.directory = Path(directory)
        self.days, self.max_bytes = days, max_bytes

    def append(self, records: Sequence[OperationRecord]) -> None:
        """Append approved/result events atomically; an error preserves the previous complete segment."""
        if not records:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with _lock(self.directory / ".journal-lock"):
            today = datetime.now(UTC).strftime("%Y%m%d")
            limit = min(_SEGMENT_BYTES, self.max_bytes)
            paths = self._segments()
            current = next((path for path in reversed(paths) if path.name.startswith(f"actions-{today}-")), None)
            written: set[Path] = set()
            for block in _blocks(records, limit):
                if current is None or current.stat().st_size + len(block) > limit:
                    current = self.directory / f"actions-{today}-{uuid.uuid4().hex}.jsonl"
                _append_atomic(current, block)
                written.add(current)
            self._retain(written)

    def recent(self, *, limit: int | None = 500) -> JournalRead:
        """Read latest outcomes on a worker; an approved-only operation has an unknown final outcome."""
        latest: dict[str, OperationRecord] = {}
        invalid = unavailable = 0
        budget = self.max_bytes
        for path in reversed(self._segments()):
            give_way()
            try:
                size = path.stat().st_size
                if size > budget:
                    unavailable += 1
                    continue
                budget -= size
                # Read at once: Windows cannot replace a segment while it is open here.
                with io.StringIO(path.read_bytes().decode("utf-8")) as stream:
                    for line in stream:
                        if len(line.encode("utf-8")) > _EVENT_BYTES:
                            invalid += 1
                            break
                        try:
                            record = _decode(line)
                        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
                            invalid += 1
                            continue
                        previous = latest.get(record.id)
                        if (previous is None or previous.outcome.status == "approved"
                                or (record.outcome.status != "approved" and record.timestamp >= previous.timestamp)):
                            latest[record.id] = record
            except (OSError, UnicodeError):
                unavailable += 1
        records = sorted(latest.values(), key=lambda record: record.timestamp, reverse=True)
        return JournalRead(records if limit is None else records[:max(0, limit)], invalid, unavailable)

    def _segments(self) -> list[Path]:
        if not self.directory.exists():
            return []
        return sorted((path for path in self.directory.iterdir()
                       if _SEGMENT.fullmatch(path.name) and path.is_file() and not path.is_symlink()),
                      key=lambda path: (path.stat().st_mtime_ns, path.name))

    def _retain(self, written: set[Path]) -> None:
        cutoff = (datetime.now(UTC) - timedelta(days=self.days)).strftime("%Y%m%d")
        paths = self._segments()
        total = sum(path.stat().st_size for path in paths)
        # Never remove what this append wrote, even under a tiny budget: one append can span several
        # segments, and only the oldest segments make room. The budget is met again by later appends.
        for path in paths[:-1]:
            if path in written:
                continue
            if path.name[8:16] < cutoff or total > self.max_bytes:
                size = path.stat().st_size
                with suppress(OSError):  # In use: the events are written, and the next append tries again.
                    path.unlink()  # Only this application's recognized journal segments, never scanned entries.
                    total -= size


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _encode(record: OperationRecord) -> bytes:
    if record.outcome.status not in _STATUSES:
        raise ValueError("invalid operation outcome")
    value = {"version": _VERSION, "id": record.id, "batch": record.batch, "time": record.timestamp,
             "source": record.source, "identity": list(map(str, record.identity)) if record.identity else None,
             "reason": record.reason, "result": record.outcome.status, "detail": record.outcome.detail,
             "logical": record.logical, "retryable": record.retryable,
             "observation": asdict(record.observation) if record.observation else None,
             "destination": record.outcome.destination}
    if record.origins:
        value.update(version=_REVIEW_VERSION, origins=[origin.name.lower() for origin in record.origins])
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
    encoded = text.encode("utf-8", "backslashreplace")  # a lone surrogate in a name becomes its JSON escape
    if len(encoded) > _EVENT_BYTES:
        raise ValueError("operation record too large")
    return encoded


def _bytes(value: object) -> int | None:
    if value is None or type(value) is int and 0 <= value < 1 << 128:
        return value
    raise ValueError("invalid journal byte count")


def _observation(value: object) -> BatchObservation | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"estimate", "before", "after"}:
        raise ValueError("invalid batch measurements")
    return BatchObservation(_bytes(value["estimate"]), _bytes(value["before"]), _bytes(value["after"]))


def _decode(line: str) -> OperationRecord:
    value = json.loads(line)
    fields = {"version", "id", "batch", "time", "source", "identity", "reason", "result", "detail", "destination"}
    if (not isinstance(value, dict) or type(value.get("version")) is not int
            or value["version"] not in (1, _VERSION, _REVIEW_VERSION)):
        raise ValueError("invalid journal version")
    origins = ()
    if value["version"] == _REVIEW_VERSION:
        fields.add("origins")
        names = value.get("origins")
        if (not isinstance(names, list) or not 1 <= len(names) <= len(_ORIGINS)
                or any(not isinstance(name, str) or name not in _ORIGINS for name in names)
                or len(set(names)) != len(names)):
            raise ValueError("invalid review sources")
        origins = tuple(_ORIGINS[name] for name in names)
    if value["version"] >= _VERSION:
        fields.update(("logical", "retryable", "observation"))
    if set(value) != fields or type(value.get("retryable", False)) is not bool:
        raise ValueError("invalid journal record")
    for key in ("id", "batch", "time", "source", "reason", "result", "detail"):
        if not isinstance(value[key], str):
            raise ValueError("invalid journal field")
    timestamp = datetime.fromisoformat(value["time"])
    if value["result"] not in _STATUSES or timestamp.tzinfo is None:
        raise ValueError("invalid journal status or time")
    destination = value["destination"]
    if destination is not None and not isinstance(destination, str):
        raise ValueError("invalid destination")
    identity = value["identity"]
    if identity is not None:
        if (not isinstance(identity, list) or len(identity) != _IDENTITY_PARTS
                or any(not isinstance(part, str) or not part.isdecimal() for part in identity)):
            raise ValueError("invalid identity")
        identity = (int(identity[0]), int(identity[1]))
    return OperationRecord(value["id"], value["batch"],
                           timestamp.astimezone(UTC).isoformat(timespec="microseconds"),
                           value["source"], identity, value["reason"],
                           OperationOutcome(value["result"], value["detail"], destination),
                           _bytes(value.get("logical")), value.get("retryable", False),
                           _observation(value.get("observation")), origins)


def _blocks(records: Sequence[OperationRecord], limit: int) -> Iterator[bytes]:
    block = bytearray()
    for record in records:
        encoded = _encode(record)
        if block and len(block) + len(encoded) > limit:
            yield bytes(block)
            block.clear()
        block.extend(encoded)
    if block:
        yield bytes(block)


def _append_atomic(path: Path, block: bytes) -> None:
    handle, temporary = tempfile.mkstemp(prefix=".journal-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            if path.exists():
                with path.open("rb") as previous:
                    shutil.copyfileobj(previous, stream)
            stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
        _replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _replace(source: str, target: Path) -> None:
    """``os.replace``, tried again while another program briefly holds the target (Windows refuses meanwhile)."""
    deadline = time.monotonic() + _LOCK_SECONDS
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


@contextmanager
def _lock(path: Path) -> Iterator[None]:
    with path.open("a+b") as stream:
        deadline = time.monotonic() + _LOCK_SECONDS
        while True:
            try:
                _file_lock(stream, acquire=True)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        try:
            # Lock the byte even beyond EOF before initializing it. Two first writers must
            # not race a flush against another writer's already-held Windows byte lock.
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            yield
        finally:
            _file_lock(stream, acquire=False)


def _file_lock(stream: BinaryIO, *, acquire: bool) -> None:
    stream.seek(0)
    if os.name == "nt":
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK if acquire else msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB if acquire else fcntl.LOCK_UN)


# What can still be undone after each recorded result (the ``undo`` export column).
_UNDO = {"moved": "recycle_bin", "restored": "restored", "deleted": "irreversible", "partial": "irreversible",
         "linked": "irreversible", "failed": "unchanged", "skipped": "unchanged"}


def undo_status(record: OperationRecord) -> str:
    """``recycle_bin`` (restorable), ``irreversible``, ``restored``, ``unchanged`` or ``unknown``.

    Permanent deletion and replacing a duplicate with a hard link keep no copy, so neither can be undone
    from FileTree; an event with only its approval recorded has an unknown result.
    """
    return _UNDO.get(record.outcome.status, "unknown")


def export_journal(records: Sequence[OperationRecord], target: str | os.PathLike[str], *,
                   home: str | None = None) -> int:
    """Atomically export metadata CSV, replacing home-directory prefixes with {HOME}."""
    home = os.path.abspath(home or os.path.expanduser("~"))
    with _atomic_file(target, encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time", "original_path", "identity", "reason", "result", "detail", "trash_destination",
                         "batch", "logical_bytes", "review_sources", "undo"))
        for record in records:
            status = "unknown" if record.outcome.status == "approved" else record.outcome.status
            detail = "approved only; final outcome unknown" if status == "unknown" else record.outcome.detail
            destination = record.outcome.destination
            cells = (record.timestamp, redact_home(record.source, home), str(record.identity), record.reason,
                     status, detail, redact_home(destination, home) if destination else "",
                     record.batch, str(record.logical) if record.logical is not None else "",
                     "|".join(source.name.lower() for source in record.origins), undo_status(record))
            writer.writerow(spreadsheet_text(cell) for cell in cells)
    return len(records)


def redact_home(path: str, home: str) -> str:
    """Redact a directory prefix, preserving a similarly named sibling and paths on other volumes."""
    try:
        if os.path.normcase(os.path.commonpath((path, home))) == os.path.normcase(home):
            relative = os.path.relpath(path, home)
            return "{HOME}" if relative == "." else os.path.join("{HOME}", relative)
    except ValueError:
        return path  # A different volume has no common prefix.
    return path


class JournalBatch:
    """Outcome records written together, at most every ``interval`` seconds, instead of one write each.

    Each ``append`` rewrites a segment atomically: 13 ms apiece, so a 200-entry deletion spent 2.6 s of
    8.2 s writing its outcomes one by one (measured 2026-12-12). Approvals are still written before
    anything is removed, and the first outcome at once, so a journal that cannot be written stops the
    batch after one entry as before. Later outcomes wait; a crash in between leaves an approved-only
    record, which reads as an unknown outcome.
    """

    def __init__(self, journal: OperationJournal, interval: float = 0.5) -> None:
        self.journal, self.interval = journal, interval
        self.waiting: list[OperationRecord] = []
        self.errors: list[str] = []
        self._written = float("-inf")  # the first outcome is written at once

    def add(self, records: Sequence[OperationRecord]) -> bool:
        """Keep ``records``; write what waits once ``interval`` has passed. False when that write failed."""
        self.waiting.extend(records)
        if time.monotonic() - self._written < self.interval:
            return True
        return self.flush()

    def flush(self) -> bool:
        """Write everything that waits now; False (and the reason in ``errors``) when that failed."""
        records, self.waiting = self.waiting, []
        self._written = time.monotonic()
        try:
            self.journal.append(records)
        except (OSError, ValueError) as error:
            self.errors.append(str(error))
            return False
        return True


@dataclass(frozen=True, slots=True)
class JournalApproval:
    """The journal and explicit reasons for one user-approved GUI selection."""

    journal: OperationJournal
    reasons: dict[Node, str]
    origins: dict[Node, tuple[Source, ...]] = field(default_factory=dict)
