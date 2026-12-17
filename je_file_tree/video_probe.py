"""Optional FFprobe fallback for already-opened, guarded video streams."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import BinaryIO

from je_file_tree.core.archives import ArchiveCancelledError
from je_file_tree.core.media_info import VIDEO, MediaInfo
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


def _run(program: str, data: bytes, cancel: threading.Event, *, timeout: float | None = None,
         inspect: bool = False) -> bytes:
    # Never give FFprobe a scanned path or allow playlists, external files or network protocols.
    fields = (["-show_entries", "stream=width,height,codec_name,duration:format=duration", "-of", "json"]
              if timeout is not None else ["-show_entries", "stream=width,height", "-of", "csv=p=0:s=x"])
    if inspect:
        fields = ["-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate,bit_rate,"
                  "color_space,color_transfer,color_primaries,duration:stream_disposition=attached_pic,"
                  "timed_thumbnails,still_image:format=duration,bit_rate", "-of", "json"]
    command = [
        program, "-v", "quiet", "-protocol_whitelist", "pipe", "-format_whitelist", _FORMATS,
        "-max_alloc", str(64 << 20), "-max_streams", "64", "-threads", "1",
        "-probesize", str(_PREFIX), "-analyzeduration", "1000000", *(() if inspect else ("-select_streams", "V:0")),
        *fields, "-i", "pipe:0",
    ]
    env = os.environ.copy()
    env.pop("FFREPORT", None)
    with subprocess.Popen(  # noqa: S603 # nosec B603 - absolute executable, constant operands
        command, cwd=os.path.dirname(program), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process, ThreadPoolExecutor(max_workers=1) as writer:
        # Windows communicate() may block writing to a full stdin pipe before its timeout starts.
        deadline = time.monotonic() + (_TIMEOUT if timeout is None else timeout)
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


def _details(output: bytes) -> MediaInfo:
    data = json.loads(output)
    streams = data.get("streams") if isinstance(data, dict) else None
    if not streams or not isinstance(streams, list) or not isinstance(streams[0], dict):
        raise NoVideoTrackError
    track = streams[0]
    width, height = track.get("width"), track.get("height")
    if not all(type(side) is int and 0 < side <= _MAX_SIDE for side in (width, height)):
        raise MissingDimensionsError
    codec = track.get("codec_name")
    if not isinstance(codec, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,48}", codec):
        codec = ""
    container = data.get("format")
    try:
        duration = float(track.get("duration") or (container.get("duration") if isinstance(container, dict) else 0))
    except (TypeError, ValueError, OverflowError):
        duration = 0.0
    return MediaInfo(VIDEO, duration, width, height, codec=codec)


def probe_video(stream: BinaryIO, size: int, cancel: threading.Event) -> tuple[int, int] | None:
    """Probe only dimensions for callers using the legacy tuple result."""
    return _probe(stream, size, cancel, timeout=None)


def probe_video_info(stream: BinaryIO, size: int, cancel: threading.Event, *,
                     extended: bool = False) -> MediaInfo | None:
    """Return optional duration and codec from the same bounded pipe as the dimension probe."""
    return _probe(stream, size, cancel, timeout=_TIMEOUT * (3 if extended else 1))


def _probe(stream: BinaryIO, size: int, cancel: threading.Event, *, timeout: float | None):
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
            if timeout is not None:
                return _details(_run(program, data, cancel, timeout=timeout))
            return _dimensions(_run(program, data, cancel))
        except ProbeTimeoutError:
            raise
        except OSError:
            return None
    finally:
        _CAPACITY.release()


def inspect_streams(stream: BinaryIO, size: int, cancel: threading.Event) -> dict:
    """Request technical details explicitly, using the same bounded, pipe-only decoder."""
    program = _program(os.environ.get("PATH", ""))
    if program is None:
        return {}
    while not _CAPACITY.acquire(timeout=_POLL):
        if cancel.is_set():
            raise ArchiveCancelledError
    try:
        if cancel.is_set():
            raise ArchiveCancelledError
        data = stream.read(min(_PREFIX, max(0, size)))
        result = json.loads(_run(program, data, cancel, timeout=_TIMEOUT, inspect=True))
        return result if isinstance(result, dict) else {}
    finally:
        _CAPACITY.release()
