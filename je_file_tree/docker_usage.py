"""Optional read-only Docker build-cache survey for the local engine."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

_TIMEOUT = 8.0
_POLL = 0.1
_USAGE = re.compile(rb"(Build Cache|Images|Containers|Local Volumes)\t(\d+(?:\.\d+)?[kKMGTPE]?B)")


def _program() -> Path | None:
    """Use an absolute PATH entry and skip implicit or explicit current-directory lookup."""
    name = "docker.exe" if os.name == "nt" else "docker"
    cwd = Path.cwd()
    for folder in os.get_exec_path():
        directory = Path(folder)
        if not directory.is_absolute() or str(directory).startswith("\\\\"):
            continue
        program = directory / name
        if program.is_file() and os.access(program, os.X_OK) and not directory.samefile(cwd):
            return program
    return None


def _local_host() -> str:
    if os.name == "nt":
        return "npipe:////./pipe/docker_engine"
    if sys.platform == "darwin":
        socket = Path.home() / ".docker/run/docker.sock"
        if socket.is_socket():
            return f"unix://{socket}"
    return "unix:///var/run/docker.sock"


def _query(program: Path, cancel: threading.Event) -> bytes:
    # Pin the endpoint even if the CLI config or environment selects a remote context.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("DOCKER_")}
    command = [str(program), "--host", _local_host(), "system", "df", "--format", "{{.Type}}\t{{.Size}}"]
    with subprocess.Popen(  # noqa: S603 # nosec B603 - absolute executable, fixed read-only operands
        command, cwd=program.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        deadline = time.monotonic() + _TIMEOUT
        while not cancel.is_set() and time.monotonic() < deadline:
            try:
                output, _ = process.communicate(timeout=_POLL)
            except subprocess.TimeoutExpired:
                continue
            return output if process.returncode == 0 else b""
        process.kill()
        process.communicate()
        return b""


def docker_build_cache(cancel: threading.Event) -> str | None:
    """Build-cache component of a local usage sample."""
    return docker_storage(cancel).get("Build Cache")


def docker_storage(cancel: threading.Event) -> dict[str, str]:
    """Return only validated categories from one read-only local engine request, without summing shared data."""
    if cancel.is_set():
        return {}
    try:
        program = _program()
        if program is None or cancel.is_set():
            return {}
        output = _query(program, cancel)
    except (OSError, RuntimeError):
        return {}
    return {match[1].decode("ascii"): match[2].decode("ascii")
            for line in output.splitlines() if not cancel.is_set() and (match := _USAGE.fullmatch(line))}
