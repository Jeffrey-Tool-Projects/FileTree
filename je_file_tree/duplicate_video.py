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


def _run(program: str, data: bytes, cancel: threading.Event, *, audio: bool = False,
         at_ms: int | None = None) -> bytes:
    scale = f"scale={_SIDE}:{_SIDE}:force_original_aspect_ratio=decrease,pad={_SIDE}:{_SIDE}:(ow-iw)/2:(oh-ih)/2"
    formats = _FORMATS + ",mp3,wav,flac,ogg,aac" if audio else _FORMATS
    command = [
        program, "-v", "quiet", "-nostdin", "-protocol_whitelist", "pipe", "-format_whitelist", formats,
        "-max_alloc", str(64 << 20), "-max_streams", "64", "-threads", "1", "-filter_threads", "1",
    ]
    if audio:
        command.extend(("-i", "pipe:0", "-map", "0:a:0", "-t", "12", "-vn", "-threads", "1",
                        "-ac", "1", "-ar", "4000", "-f", "s16le", "-fs", "96000", "pipe:1"))
    else:
        if at_ms is None:
            command.extend(("-skip_frame", "nokey"))
        else:
            scale = f"setpts=PTS-STARTPTS,select=gte(t\\,{at_ms / 1000:.3f})," + scale
        command.extend(("-i", "pipe:0", "-map", "0:V:0", "-frames:v", str(_LIMIT if at_ms is None else 1),
                        "-vf", scale, "-fps_mode", "passthrough", "-threads", "1", "-pix_fmt", "rgb24",
                        "-f", "rawvideo", "pipe:1"))
    env = os.environ.copy()
    env.pop("FFREPORT", None)
    with subprocess.Popen(  # noqa: S603 # nosec B603 - fixed executable, pipe-only operands
        command, cwd=os.path.dirname(program), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process, ThreadPoolExecutor(max_workers=1) as writer:
        deadline = time.monotonic() + _TIMEOUT
        io_task = writer.submit(process.communicate, data)
        while not wait((io_task,), timeout=0.05).done:
            if cancel.is_set() or time.monotonic() >= deadline:
                process.kill()
                if cancel.is_set():
                    raise ArchiveCancelledError
                raise TimeoutError
        output, _ = io_task.result()
        if cancel.is_set():
            raise ArchiveCancelledError
        return output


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
            samples = _run(program, source.read(_PREFIX), cancel, audio=audio, at_ms=at_ms)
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
    """First decoded frame at or after the requested offset within the verified prefix."""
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
