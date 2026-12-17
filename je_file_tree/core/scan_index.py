"""Optional bounded SQLite index. Historical rows carry no file-operation authority."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from hashlib import blake2b
import os
from pathlib import Path
import sqlite3
import stat
import threading

from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.scanner import EXCLUDED, HIDDEN_OMITTED
from je_file_tree.core.snapshot import stable_snapshot, unpack_snapshot

_BATCH = 512
HINT_BATCH = 128
_HINT_QUERY = (  # fixed number of placeholders, never interpolated data
    "SELECT k,v FROM hints WHERE length(v)<=? AND k IN (" + ",".join(["?"] * HINT_BATCH) + ")"  # noqa: S608
)
_MAX_VALUE = 4096
MIN_MIB = 8
MAX_MIB = 4096


def check_index_path(path: Path) -> None:
    """Reject redirected cache folders and shared database files, including SQLite sidecars."""
    try:
        folder = path.parent.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(folder.st_mode) or getattr(folder, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Index directory is a link or is not a directory")
    for suffix in ("", "-journal", "-wal", "-shm"):
        try:
            entry = path.with_name(path.name + suffix).lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1
                or getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise OSError("Index requires private regular files")


@dataclass(frozen=True, slots=True)
class IndexConfig:
    """One app-owned database, opened only by background workers."""

    path: Path
    mib: int = 256

    def connect(self) -> sqlite3.Connection:
        if not MIN_MIB <= self.mib <= MAX_MIB:
            raise ValueError("Invalid index budget")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_index_path(self.path)
        db = sqlite3.connect(self.path, timeout=0.2, check_same_thread=False)
        try:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1 << 20)
            db.execute("PRAGMA trusted_schema=OFF")
            page = db.execute("PRAGMA page_size").fetchone()[0]
            pages = self.mib * 1024**2 // page
            db.execute(f"PRAGMA max_page_count={pages:d}")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS hints(k BLOB PRIMARY KEY, v BLOB NOT NULL) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS entries(k BLOB PRIMARY KEY, stamp BLOB NOT NULL) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS latest(scope BLOB PRIMARY KEY, files INTEGER, size INTEGER) WITHOUT ROWID;
            """)
        except BaseException:
            db.close()
            raise
        return db


def fingerprint(data: bytes) -> bytes:
    """Keep filenames and path strings out of persistent rows."""
    return blake2b(data, digest_size=20).digest()


def _path(path: str) -> bytes:
    return fingerprint(os.path.normpath(path).encode("utf-8", "surrogatepass"))


@dataclass(frozen=True, slots=True)
class Preview:
    """Last complete root counts, unverified until the current scan finishes."""

    files: int
    size: int


@dataclass(frozen=True, slots=True)
class Changes:
    added: int
    modified: int
    removed: int


class ScanIndex:
    """A worker-owned connection shared by its bounded reader pool."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.published = False
        self._lock = threading.Lock()
        self._pending: dict[bytes, bytes] = {}

    def lookup_many(self, keys: list[bytes]) -> dict[bytes, bytes]:
        """Fetch bounded opaque hints. An unavailable database is a cache miss."""
        if not keys:
            return {}
        if len(keys) > HINT_BATCH:
            raise ValueError("Too many hint keys")
        with self._lock:
            try:
                params = (_MAX_VALUE, *keys, *([None] * (HINT_BATCH - len(keys))))
                rows = {key: value for key, value in self.db.execute(_HINT_QUERY, params)
                        if isinstance(value, bytes) and len(value) <= _MAX_VALUE}
            except sqlite3.Error:
                rows = {}
            rows.update((key, self._pending[key]) for key in keys if key in self._pending)
            return rows

    def lookup(self, key: bytes) -> bytes | None:
        """A bad hint is a miss, never a failed file read."""
        with self._lock:
            if key in self._pending:
                return self._pending[key]
            try:
                row = self.db.execute("SELECT v FROM hints WHERE k=?", (key,)).fetchone()
            except sqlite3.Error:
                return None
            return row[0] if row and isinstance(row[0], bytes) and len(row[0]) <= _MAX_VALUE else None

    def put(self, key: bytes, value: bytes) -> None:
        """Batch writes to avoid a disk sync per media header."""
        if len(value) > _MAX_VALUE:
            return
        with self._lock:
            self._pending[key] = value
            if len(self._pending) >= _BATCH:
                self.flush()

    def flush(self) -> None:
        """Called under the lock or after joining all readers."""
        if not self._pending:
            return
        try:
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO hints VALUES (?,?)", self._pending.items())
        except sqlite3.Error:
            pass  # The index may be full or locked. Live results remain usable.
        finally:
            self._pending.clear()

    def preview(self, path: str) -> Preview | None:
        """Never restore Nodes or paths from a cache."""
        try:
            row = self.db.execute("SELECT files,size FROM latest WHERE scope=?", (_path(path),)).fetchone()
        except sqlite3.Error:
            return None
        if row and all(isinstance(n, int) and n >= 0 for n in row):
            return Preview(*row)
        return None

    def publish(self, root: Node, cancel: threading.Event, scope: bytes = b"") -> Changes | None:
        """Replace the last complete index atomically. Compare only equivalent scans."""
        self.published = False
        if not root.path or root.error not in (None, HIDDEN_OMITTED) or cancel.is_set():
            return None
        key = _path(root.path)
        identity = unpack_snapshot(root.snapshot).identity if root.snapshot else None
        comparable = key + fingerprint(repr(identity).encode() + scope)
        try:
            with self.db:
                self.db.set_progress_handler(lambda: int(cancel.is_set()), 2000)
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("CREATE TEMP TABLE incoming(k BLOB PRIMARY KEY, stamp BLOB NOT NULL) WITHOUT ROWID")
                batch = []
                for node in root.iter_nodes():
                    if cancel.is_set() or node.error not in (None, EXCLUDED, HIDDEN_OMITTED):
                        self.db.rollback()
                        return None
                    if node.is_dir:
                        give_way()  # once per folder, so a million-file publish never holds up the window
                        continue
                    if not (path := node.path):
                        continue
                    stamp = fingerprint(stable_snapshot(node.snapshot)) if node.snapshot else b""
                    batch.append((_path(path), stamp))
                    if len(batch) == _BATCH:
                        self.db.executemany("INSERT INTO incoming VALUES (?,?)", batch)
                        batch.clear()
                self.db.executemany("INSERT INTO incoming VALUES (?,?)", batch)
                changes = None
                if identity and identity[1] and self.db.execute(
                        "SELECT 1 FROM latest WHERE scope=?", (comparable,)).fetchone():
                    same, changed = self.db.execute(
                        "SELECT count(*),total(a.stamp<>b.stamp OR length(a.stamp)=0) "
                        "FROM incoming a JOIN entries b ON a.k=b.k").fetchone()
                    old = self.db.execute("SELECT count(*) FROM entries").fetchone()[0]
                    new = self.db.execute("SELECT count(*) FROM incoming").fetchone()[0]
                    changes = Changes(new - same, int(changed), old - same)
                self.db.execute("DELETE FROM entries")
                self.db.execute("INSERT INTO entries SELECT * FROM incoming")
                self.db.execute("DROP TABLE incoming")
                self.db.execute("DELETE FROM latest")
                self.db.executemany("INSERT INTO latest VALUES (?,?,?)",
                                    [(k, root.file_count, root.size) for k in (key, comparable)])
                if cancel.is_set():
                    self.db.rollback()
                    return None
            self.published = True
            return changes
        except (sqlite3.Error, OverflowError, ValueError):
            return None
        finally:
            self.db.set_progress_handler(None, 0)


@contextmanager
def open_index(config: IndexConfig | None) -> Iterator[ScanIndex | None]:
    """Fall back to uncached processing even on a corrupt or unwritable cache."""
    db = None
    if config:
        with suppress(sqlite3.Error, OSError, ValueError):
            db = config.connect()
    if db is None:
        yield None
        return
    index = ScanIndex(db)
    try:
        yield index
    finally:
        index.flush()
        db.close()
