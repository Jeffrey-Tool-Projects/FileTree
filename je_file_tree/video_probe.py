"""Optional FFprobe fallback for already-opened, guarded video streams."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import BinaryIO

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_distribution import MissingDimensionsError, NoVideoTrackError

_CAPACITY = threading.BoundedSemaphore(2)
_PREFIX = 4 << 20
_TIMEOUT = 5.0
_POLL = 0.05
_MAX_SIDE = 1 << 20
_FORMATS = "asf,asf_o,flv,live_flv,mpeg,mpegts,mpegtsraw,mpegvideo,mov,matroska,avi,webm"


class ProbeTimeoutError(TimeoutError):
    """The external reader exceeded its time budget."""


def refresh_video_probe() -> None:
    """Check PATH again on the next batch, including retries after a new installation."""
    _program.cache_clear()


def _local_directory() -> Path | None:
    """Resolve relative to the running program, never the scanned folder or working directory."""
    if "__compiled__" in globals():
        return Path(sys.executable).resolve().parent
    checkout = Path(__file__).resolve().parents[1]
    env = checkout / ".venv"
    if (checkout / "start_file_tree.py").is_file() and (env / "pyvenv.cfg").is_file():
        return env / ("Scripts" if os.name == "nt" else "bin")
    return None


@lru_cache(maxsize=1)
def _program(path: str) -> str | None:
    # Avoid implicit Windows current-directory lookup and shell scripts selected via PATHEXT.
    name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    directories = path.split(os.pathsep)
    local = _local_directory()
    if local is not None:
        directories.append(str(local))
    for folder in directories:
        if os.path.isabs(folder):
            program = os.path.join(folder, name)
            if os.path.isfile(program) and os.access(program, os.X_OK):
                return program
    return None


def _run(program: str, data: bytes, cancel: threading.Event) -> bytes:
    # Never give FFprobe a scanned path or allow playlists, external files or network protocols.
    command = [
        program, "-v", "quiet", "-protocol_whitelist", "pipe", "-format_whitelist", _FORMATS,
        "-max_alloc", str(64 << 20), "-max_streams", "64", "-threads", "1",
        "-probesize", str(_PREFIX), "-analyzeduration", "1000000", "-select_streams", "V:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", "-i", "pipe:0",
    ]
    env = os.environ.copy()
    env.pop("FFREPORT", None)
    with subprocess.Popen(  # noqa: S603 # nosec B603 - absolute executable, constant operands
        command, cwd=os.path.dirname(program), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process, ThreadPoolExecutor(max_workers=1) as writer:
        # Windows communicate() may block writing to a full stdin pipe before its timeout starts.
        deadline = time.monotonic() + _TIMEOUT
        io = writer.submit(process.communicate, data)
        while not wait((io,), timeout=_POLL).done:
            if cancel.is_set() or time.monotonic() >= deadline:
                process.kill()
                if cancel.is_set():
                    raise ArchiveCancelledError
                raise ProbeTimeoutError
        output, _ = io.result()
        if cancel.is_set():
            raise ArchiveCancelledError
        if process.returncode:
            raise ValueError("FFprobe could not identify a video stream")
        return output


def _dimensions(output: bytes) -> tuple[int, int]:
    # MPEG-TS can repeat the stream under a program and append an empty side-data field.
    dimensions = re.fullmatch(rb"(\d+)x(\d+)x?", output.partition(b"\n")[0].strip())
    if dimensions:
        width, height = map(int, dimensions.groups())
        if 0 < width <= _MAX_SIDE and 0 < height <= _MAX_SIDE:
            return width, height
    if not output.strip():
        raise NoVideoTrackError
    raise MissingDimensionsError("FFprobe returned no valid picture size")


def probe_video(stream: BinaryIO, size: int, cancel: threading.Event) -> tuple[int, int] | None:
    """Read a bounded prefix. None means FFprobe is absent or cannot be started."""
    if cancel.is_set():
        raise ArchiveCancelledError
    program = _program(os.environ.get("PATH", ""))
    if program is None:
        return None
    while not _CAPACITY.acquire(timeout=_POLL):
        if cancel.is_set():
            raise ArchiveCancelledError
    try:
        if cancel.is_set():
            raise ArchiveCancelledError
        stream.seek(0)
        data = stream.read(min(_PREFIX, max(0, size)))
        if cancel.is_set():
            raise ArchiveCancelledError
        try:
            return _dimensions(_run(program, data, cancel))
        except ProbeTimeoutError:
            raise
        except OSError:
            return None
    finally:
        _CAPACITY.release()
