"""One small log per run of the program: unhandled errors, warnings and native crashes, kept locally.

The stand-alone program has no console, so an error used to disappear with the window. Each run now writes its own
file in FileTree's data folder. Separate files need no locking between windows or an elevated copy, and a file
whose run is still going is recognised by a byte that run keeps locked. Nothing here is ever sent anywhere.

``faulthandler`` writes the native part straight to the file descriptor. It dumps the failing thread only: Windows
also reports exceptions that a system library goes on to handle, and reading the stacks of threads that are still
running, without Python's lock, could itself crash a healthy program.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, UTC
import faulthandler
import getpass
import logging
import os
from pathlib import Path
import platform
import re
import socket
import stat
import sys
import threading
import time
import traceback
from types import TracebackType
from typing import TextIO

if os.name == "nt":
    import msvcrt
else:
    import fcntl

KEEP_RUNS = 10
MAX_BYTES = 256 * 1024
_READ_BYTES = MAX_BYTES * 4  # a native dump is written past our own limit; read no more than this
_LOCK_AT = 1 << 30  # far behind the text: a Windows byte lock keeps others from reading the locked byte
_NAME = re.compile(r"run-[0-9]{8}T[0-9]{12}-[0-9]+\.log\Z")
_STARTED = "== started"
_FINISHED = "== closed normally"
_ERROR = "== unhandled error"
_FATAL = ("Fatal Python error:", "Windows fatal exception:")
QT_FATAL = "Qt fatal:"  # Qt ends the program right after this message, on Windows in a way nothing can catch
_STUCK = "== not responding"
STALL_SECONDS = 10.0
BEAT_SECONDS = 2.0
_LOGGER = "je_file_tree"


@dataclass(frozen=True, slots=True)
class RunRecord:
    """What one earlier run left behind."""

    path: Path
    text: str
    finished: bool
    errors: int
    fatal: bool
    stuck: int

    @property
    def crashed(self) -> bool:
        """Ended by an error. A run that only lacks its last line may have been a power cut or a forced end.

        Windows also reports exceptions that a system library handles itself, so a native report alone, in a run
        that closed normally, is not a crash.
        """
        return not self.finished and (self.fatal or self.errors > 0)


class _Handler(logging.Handler):
    """Warnings of FileTree's own modules, written to the run's log."""

    def __init__(self, log: RunLog) -> None:
        super().__init__(logging.WARNING)
        self._log = log
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        """Never let the log itself fail a caller."""
        try:
            self._log.write(self.format(record))
        except Exception:  # noqa: BLE001 - a broken log message must not reach the code that logged it
            self.handleError(record)


class RunLog:
    """The log of this run. ``start`` hooks errors in; ``finish`` marks a normal end."""

    def __init__(self, folder: Path, version: str) -> None:
        self.folder, self.version = folder, version
        self.path: Path | None = None
        self.errors = 0
        self.on_error = _nothing  # called on the failing thread after an error was written
        self._stream: TextIO | None = None
        self._guard = threading.Lock()
        self._written = 0
        self._handler: _Handler | None = None
        self._previous: tuple | None = None

    def start(self) -> bool:
        """Open this run's file; False (and no hooks) when the folder cannot be used."""
        now = datetime.now(UTC)
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            _check_folder(self.folder)
            self.path = self.folder / f"run-{now:%Y%m%dT%H%M%S%f}-{os.getpid()}.log"
            self._stream = self.path.open("x", encoding="utf-8", errors="backslashreplace", newline="\n")
        except OSError:
            self.path = self._stream = None
            return False
        with suppress(OSError):
            _lock(self._stream, acquire=True)
        self.write(f"{_STARTED} {now:%Y-%m-%d %H:%M:%S} UTC, FileTree {self.version}, "
                   f"Python {platform.python_version()}, {system_name()}")
        faulthandler.enable(self._stream, all_threads=False)
        self._handler = _Handler(self)
        logging.getLogger(_LOGGER).addHandler(self._handler)
        self._previous = sys.excepthook, threading.excepthook
        sys.excepthook = self._exception
        threading.excepthook = self._thread_exception
        return True

    def write(self, text: str) -> None:
        """Append one record; past the size limit nothing more is written."""
        with self._guard:
            if self._stream is None or self._written > MAX_BYTES:
                return
            line = f"{datetime.now(UTC):%H:%M:%S} {text.rstrip()}\n"
            self._written += len(line)
            with suppress(OSError, ValueError):
                self._stream.write(line)
                self._stream.flush()

    def error(self, kind: type[BaseException], value: BaseException | None, trace: TracebackType | None,
              where: str) -> None:
        """Write an unhandled error with its call stack; local variables are never recorded."""
        self.errors += 1
        text = "".join(traceback.format_exception(kind, value, trace, limit=40))
        self.write(f"{_ERROR} in {where}\n{text}")
        self.on_error()

    def finish(self) -> None:
        """Mark a normal end and take the hooks out; native crashes stay recorded until the process is gone."""
        if self._previous is not None:
            sys.excepthook, threading.excepthook = self._previous
            self._previous = None
        if self._handler is not None:
            logging.getLogger(_LOGGER).removeHandler(self._handler)
            self._handler = None
        self._written = 0  # the closing line is written even when the limit was reached
        self.write(_FINISHED)

    def close(self) -> None:
        """Let go of the file (tests, or a program that keeps running without FileTree's window)."""
        if self._stream is None:
            return
        faulthandler.disable()
        with suppress(OSError):
            _lock(self._stream, acquire=False)
        self._stream.close()
        self._stream = None

    def _exception(self, kind: type[BaseException], value: BaseException, trace: TracebackType | None) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            self.error(kind, value, trace, f"thread {threading.current_thread().name}")
        previous = self._previous[0] if self._previous else sys.__excepthook__
        if sys.stderr is not None:  # a windowed program has none
            previous(kind, value, trace)

    def _thread_exception(self, args: threading.ExceptHookArgs) -> None:
        if args.exc_type is not SystemExit:
            name = args.thread.name if args.thread is not None else "unknown"
            self.error(args.exc_type, args.exc_value, args.exc_traceback, f"thread {name}")
        if self._previous is not None and sys.stderr is not None:
            self._previous[1](args)


class StallWatch(threading.Thread):
    """Writes every thread's Python stack when the window stops answering, and how long that lasted.

    The window calls ``beat`` from a timer. An ordinary thread reads the stacks, so it holds Python's lock and is
    safe beside running workers. While a system call keeps that lock, the report waits until the call returns; the
    window's thread is then still inside the function that made it. A computer waking from sleep is reported too.
    """

    def __init__(self, log: RunLog, stall: float = STALL_SECONDS, step: float = BEAT_SECONDS) -> None:
        super().__init__(name="stall-watch", daemon=True)
        self._log, self._stall, self._step = log, stall, step
        self._window = threading.get_ident()
        self._last = time.monotonic()
        self._stop_now = threading.Event()

    def beat(self) -> None:
        """The window is alive."""
        self._last = time.monotonic()

    def stop(self) -> None:
        """End the thread and wait for it."""
        self._stop_now.set()
        if self.is_alive():
            self.join()

    def run(self) -> None:
        """Compare the last sign of life with the clock until ``stop``."""
        stalled = 0.0
        while not self._stop_now.wait(self._step):
            last = self._last
            if stalled:
                if last != stalled:
                    self._log.write(f"== responding again after {last - stalled:.0f} s")
                    stalled = 0.0
            elif time.monotonic() - last >= self._stall:
                stalled = last
                self._log.write(f"{_STUCK} for {time.monotonic() - last:.0f} s\n{self._stacks()}")

    def _stacks(self) -> str:
        names = {thread.ident: thread.name for thread in threading.enumerate()}
        frames = sys._current_frames()
        frames.pop(threading.get_ident(), None)
        order = sorted(frames, key=lambda ident: ident != self._window)
        return "\n".join(f"Thread {'window' if ident == self._window else names.get(ident, 'Qt')}:\n"
                         + "".join(traceback.format_stack(frames[ident], limit=30)) for ident in order)


def system_name() -> str:
    """The system, its version and processor.

    ``platform.platform`` asks Windows through WMI, which made the start 0.58 s longer (measured 2026-12-23); the
    version call takes no measurable time.
    """
    if sys.platform != "win32":
        return f"{platform.platform()}, {platform.machine()}"
    version = sys.getwindowsversion().platform_version
    return f"Windows {'.'.join(str(part) for part in version)}, {os.environ.get('PROCESSOR_ARCHITECTURE', 'unknown')}"


def _nothing() -> None:
    """No listener."""


def _check_folder(folder: Path) -> None:
    """Refuse a redirected log folder: old logs are removed there."""
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise OSError("The log folder is a link or is not a folder")


def _lock(stream: TextIO, *, acquire: bool) -> None:
    if os.name == "nt":
        at = os.lseek(stream.fileno(), 0, os.SEEK_CUR)
        try:
            os.lseek(stream.fileno(), _LOCK_AT, os.SEEK_SET)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK if acquire else msvcrt.LK_UNLCK, 1)
        finally:
            os.lseek(stream.fileno(), at, os.SEEK_SET)
    else:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB if acquire else fcntl.LOCK_UN)


def _logs(folder: Path) -> list[Path]:
    """FileTree's own ordinary log files, newest first."""
    try:
        _check_folder(folder)
        found = [Path(entry.path) for entry in os.scandir(folder)
                 if _NAME.match(entry.name) and entry.is_file(follow_symlinks=False)]
    except OSError:
        return []
    return sorted(found, key=lambda path: path.name, reverse=True)


def _running(path: Path) -> bool:
    try:
        with path.open("r+", encoding="utf-8", errors="replace") as stream:
            _lock(stream, acquire=True)
            _lock(stream, acquire=False)
    except OSError:
        return True
    return False


def _read(path: Path) -> RunRecord | None:
    try:
        with path.open("rb") as stream:
            text = stream.read(_READ_BYTES).decode("utf-8", "replace")
    except OSError:
        return None
    lines = text.splitlines()
    after = next((index for index, line in enumerate(lines) if line.endswith(_FINISHED)), len(lines))
    fatal = [line.startswith(_FATAL) or QT_FATAL in line for line in lines]
    return RunRecord(path, text, after < len(lines) and not any(fatal[after:]), sum(_ERROR in line for line in lines),
                     any(fatal), sum(_STUCK in line for line in lines))


def earlier_runs(folder: Path, current: Path | None = None) -> list[RunRecord]:
    """Finished or broken-off runs, newest first; a run still going in another window is left out."""
    return [record for path in _logs(folder) if path != current and not _running(path)
            if (record := _read(path)) is not None]


def last_run(folder: Path, current: Path | None = None) -> RunRecord | None:
    """The newest run that is over."""
    return next((_read(path) for path in _logs(folder) if path != current and not _running(path)), None)


def current_run(log: RunLog) -> RunRecord | None:
    """What this run has recorded so far."""
    return _read(log.path) if log.path is not None else None


def prune(folder: Path, current: Path | None = None, keep: int = KEEP_RUNS) -> None:
    """Remove the oldest of FileTree's own logs; the runs still going are kept."""
    for path in [path for path in _logs(folder) if path != current][keep:]:
        if not _running(path):
            with suppress(OSError):
                path.unlink()


# Only these errors quote names of the program; a KeyError or OSError may quote a file name.
_CODE_ERRORS = ("AttributeError", "TypeError", "NameError", "ImportError", "ModuleNotFoundError", "UnboundLocalError")
_SHORTEST_NAME = 3
_SOURCE = re.compile(r'File "([^"]*)"')
_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"")
_WINDOWS_PATH = re.compile(r"(?:\\\\[^\\/\s\"'<>|?*]+|\\\\\?\\[A-Za-z]:|\b[A-Za-z]:)[\\/][^\"'<>|?*\n:]*")
_POSIX_PATH = re.compile(r"(?<![\w.<>/~])~?/[^\s\"'<>/][^\"'<>\n:]*")
_FILE_NAME = re.compile(
    r"(?<![\w.<])(?!je_file_tree\.)[\w\-()\[\]]+(?:\.[\w\-]+)*\.(?!py\b)[A-Za-z][A-Za-z0-9]{0,4}\b(?!\()")


# The file name pattern tries every hyphen and bracket as a start: 20,000 of them in one line took 7.7 s
# (measured 2026-12-23), 2,000 take 0.08 s. No line a report needs is longer.
_LONGEST_LINE = 2000


def _source(match: re.Match[str]) -> str:
    """Keep where in the program an error happened, without the folders of this computer."""
    parts = re.split(r"[\\/]", match[1])
    if _LOGGER in parts:
        return f'File "{"/".join(parts[parts.index(_LOGGER):])}"'
    return f'File "{parts[-1]}"' if len(parts) > 1 else match[0]


def _shortened(line: str) -> str:
    """``line`` up to ``_LONGEST_LINE`` characters, ending at a space: half a name would not be recognised."""
    if len(line) <= _LONGEST_LINE:
        return line
    kept = line[:_LONGEST_LINE + 1].rpartition(" ")[0]
    return f"{kept}… (+{len(line) - len(kept)})"


def _personal() -> list[str]:
    """This account's and computer's names, longest first, without words too short to replace safely."""
    names = {socket.gethostname(), os.path.basename(os.path.expanduser("~"))}
    with suppress(Exception):  # no account entry: OSError, KeyError or ImportError, depending on the system
        names.add(getpass.getuser())
    return sorted((name for name in names if len(name) >= _SHORTEST_NAME), key=len, reverse=True)


def redact(text: str, names: Iterable[str] | None = None) -> str:
    """Take paths, file names, and the account's and computer's names out of ``text``.

    It keeps program locations and error types, which is what a problem report needs. It cannot know every private
    word, so the report is shown to the user before it is saved. Very long lines are cut.
    """
    lines: list[str] = []
    after_source = False
    for line in text.split("\n"):
        if _SOURCE.search(line):
            lines.append(_SOURCE.sub(_source, line))
            after_source = True
            continue
        if after_source and line.startswith("    "):  # the program's own source line and its ^^^^ marks
            lines.append(line)
            continue
        after_source, kept = False, line
        head = line.split(":", 1)[0].rsplit(".", 1)[-1].strip()
        if head.endswith(("Error", "Exception", "Warning")) and head not in _CODE_ERRORS:
            kept = _QUOTED.sub("'…'", kept)
        kept = _WINDOWS_PATH.sub("<path>", kept)
        lines.append(_FILE_NAME.sub("<name>", _shortened(_POSIX_PATH.sub("<path>", kept))))
    result = "\n".join(lines)
    for name in _personal() if names is None else names:
        # Whole words only: an account called "user" must not turn UserWarning into <user>Warning.
        result = re.sub(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", "<user>", result, flags=re.IGNORECASE)
    return result
