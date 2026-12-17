"""Optional video and audio samples from guarded, bounded streams. Never supply a pathname to FFmpeg."""

from __future__ import annotations

import io
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import BinaryIO

from PIL import Image

from je_file_tree.core.archives import ArchiveCancelledError, opened
from je_file_tree.core.node import Node
from je_file_tree.video_probe import _FORMATS, _local_directory

_PREFIX = 8 << 20
_SIDE = 112
_FRAME_BYTES = _SIDE * _SIDE * 3
_LIMIT = 3
_TIMEOUT = 8
_CAPACITY = threading.BoundedSemaphore(2)


@lru_cache(maxsize=1)
def _program(path: str) -> str | None:
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    directories = [Path(folder) for folder in path.split(os.pathsep) if os.path.isabs(folder)]
    if local := _local_directory():
        directories.append(local)
    for folder in directories:
        program = folder / name
        if program.is_file() and os.access(program, os.X_OK):
            return str(program)
    try:
        binaries = Path(distribution("imageio-ffmpeg").locate_file("imageio_ffmpeg/binaries"))
    except PackageNotFoundError:
        return None
    for program in binaries.glob("ffmpeg-*"):
        if program.is_file() and os.access(program, os.X_OK) and (os.name != "nt" or program.suffix == ".exe"):
            return str(program.resolve())
    return None


def _command(program: str, *, audio: bool, at_ms: int | None, seek: bool) -> list[str]:
    scale = f"scale={_SIDE}:{_SIDE}:force_original_aspect_ratio=decrease,pad={_SIDE}:{_SIDE}:(ow-iw)/2:(oh-ih)/2"
    formats = _FORMATS + ",mp3,wav,flac,ogg,aac" if audio else _FORMATS
    command = [
        program, "-v", "quiet", "-nostdin", "-protocol_whitelist", "fd" if seek else "pipe",
        "-format_whitelist", formats,
        "-max_alloc", str(64 << 20), "-max_streams", "64", "-threads", "1", "-filter_threads", "1",
    ]
    if audio:
        command.extend(("-i", "pipe:0", "-map", "0:a:0", "-t", "12", "-vn", "-threads", "1",
                        "-ac", "1", "-ar", "4000", "-f", "s16le", "-fs", "96000", "pipe:1"))
    else:
        if at_ms is None:
            command.extend(("-skip_frame", "nokey"))
        elif seek:
            command.extend(("-ss", f"{at_ms / 1000:.3f}"))
        else:
            scale = f"setpts=PTS-STARTPTS,select=gte(t\\,{at_ms / 1000:.3f})," + scale
        command.extend(("-i", "fd:" if seek else "pipe:0", "-map", "0:V:0",
                        "-frames:v", str(_LIMIT if at_ms is None else 1),
                        "-vf", scale, "-fps_mode", "passthrough", "-threads", "1", "-pix_fmt", "rgb24",
                        "-f", "rawvideo", "pipe:1"))
    return command


def _run(program: str, data: bytes | BinaryIO, cancel: threading.Event, *, audio: bool = False,
         at_ms: int | None = None, seek: bool = False, deadline: float | None = None) -> bytes:
    if cancel.is_set():
        raise ArchiveCancelledError
    if deadline is None:
        deadline = time.monotonic() + _TIMEOUT
    if time.monotonic() >= deadline:
        raise TimeoutError
    command = _command(program, audio=audio, at_ms=at_ms, seek=seek)
    payload = data if isinstance(data, bytes) else None
    env = os.environ.copy()
    env.pop("FFREPORT", None)
    with subprocess.Popen(  # noqa: S603 # nosec B603 - fixed executable and standard handles only
        command, cwd=os.path.dirname(program), env=env, stdin=subprocess.PIPE if payload is not None else data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process, ThreadPoolExecutor(max_workers=1) as writer:
        io_task = writer.submit(process.communicate, payload)
        while not wait((io_task,), timeout=0.05).done:
            if cancel.is_set() or time.monotonic() >= deadline:
                process.kill()
                if cancel.is_set():
                    raise ArchiveCancelledError
                raise TimeoutError
        output, _ = io_task.result()
        if cancel.is_set():
            raise ArchiveCancelledError
        if seek and process.returncode:
            raise _SeekError
        return output


class _SeekError(Exception):
    """The decoder rejected the seekable descriptor or could not seek this input."""


def _timeline_sample(program: str, source: BinaryIO, cancel: threading.Event, at_ms: int) -> bytes:
    deadline = time.monotonic() + _TIMEOUT
    try:
        return _run(program, source, cancel, at_ms=at_ms, seek=True, deadline=deadline)
    except _SeekError:
        # Share the original deadline with decoders that can only read stdin sequentially.
        # FFmpeg inherits the OS handle. A buffered seek can leave that handle past the header.
        os.lseek(source.fileno(), 0, os.SEEK_SET)
        return _run(program, source, cancel, at_ms=at_ms, deadline=deadline)


def _sample(node: Node, cancel: threading.Event, *, audio: bool, at_ms: int | None = None) -> bytes:
    if cancel.is_set():
        raise ArchiveCancelledError
    program = _program(os.environ.get("PATH", ""))
    if not program:
        return b""
    while not _CAPACITY.acquire(timeout=0.05):
        if cancel.is_set():
            raise ArchiveCancelledError
    try:
        if cancel.is_set():
            raise ArchiveCancelledError
        with opened(node) as source:
            if at_ms is None:
                samples = _run(program, source.read(_PREFIX), cancel, audio=audio)
            else:
                samples = _timeline_sample(program, source, cancel, at_ms)
        return samples
    except OSError:
        return b""
    finally:
        _CAPACITY.release()


def audio_sample(node: Node, cancel: threading.Event) -> bytes:
    """Up to 12 seconds of mono signed 16-bit PCM at 4 kHz from the first 8 MiB."""
    return _sample(node, cancel, audio=True)[:96_000]


def keyframes(node: Node, cancel: threading.Event) -> tuple[Image.Image, ...]:
    """Decode at most three keyframes within an 8 MiB prefix, or none when unavailable."""
    samples = _sample(node, cancel, audio=False)
    return tuple(Image.frombytes("RGB", (_SIDE, _SIDE), samples[i:i + _FRAME_BYTES])
                 for i in range(0, len(samples) - _FRAME_BYTES + 1, _FRAME_BYTES))


def frame_at(node: Node, cancel: threading.Event, at_ms: int) -> Image.Image | None:
    """First decoded frame at or after the requested offset in the verified file."""
    if at_ms < 0:
        raise ValueError("Negative video offset")
    samples = _sample(node, cancel, audio=False, at_ms=at_ms)
    if len(samples) != _FRAME_BYTES:
        return None
    return Image.frombytes("RGB", (_SIDE, _SIDE), samples)


def video_thumbnail(node: Node, cancel: threading.Event) -> bytes | None:
    """A small PNG of the first keyframe. Missing decoders and refused sources return None."""
    samples = keyframes(node, cancel)
    if not samples:
        return None
    target = io.BytesIO()
    samples[0].save(target, format="PNG")
    return target.getvalue()
