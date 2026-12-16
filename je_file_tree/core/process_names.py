"""Bounded process basename snapshots. No command lines, arguments or retained inventory."""

import ctypes
import os
import selectors
import subprocess
import sys
import threading
import time

from je_file_tree.core.compression_ops import _kernel

_PROCESSES = 16384
_END = 18
_OUTPUT = 2 * 1024 * 1024
_TIMEOUT = 2.0


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Process inventory canceled")


class _Process(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32), ("pid", ctypes.c_uint32),
               ("heap", ctypes.c_size_t), ("module", ctypes.c_uint32), ("threads", ctypes.c_uint32),
               ("parent", ctypes.c_uint32), ("priority", ctypes.c_int32), ("flags", ctypes.c_uint32),
               ("name", ctypes.c_uint16 * 260)]


def windows_names(cancel: threading.Event | None) -> set[str]:
    kernel = _kernel()
    kernel.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    for name in ("Process32FirstW", "Process32NextW"):
        function = getattr(kernel, name)
        function.argtypes, function.restype = [ctypes.c_void_p, ctypes.POINTER(_Process)], ctypes.c_int32
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if not handle or handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry, names = _Process(), set()
        entry.size = ctypes.sizeof(entry)
        more = kernel.Process32FirstW(handle, ctypes.byref(entry))
        for _number in range(_PROCESSES):
            _check_cancel(cancel)
            if not more:
                if ctypes.get_last_error() != _END:
                    raise ctypes.WinError(ctypes.get_last_error())
                return names
            units = list(entry.name)
            if 0 not in units:
                raise ValueError("Native process name is truncated")
            raw = bytes(entry.name)[:units.index(0) * 2]
            names.add(raw.decode("utf-16-le").casefold())
            more = kernel.Process32NextW(handle, ctypes.byref(entry))
        raise ValueError("Native process inventory exceeds the review bound")
    finally:
        kernel.CloseHandle(handle)


_BUNDLE = b".app/Contents/MacOS/"


def _line_names(path: bytes) -> tuple[str, ...]:
    """The executable's name, and on macOS also its application bundle's.

    macOS ``ps`` gives the whole path, and some applications run a generic executable: VS Code's is
    ``Visual Studio Code.app/Contents/MacOS/Electron``. The bundle names the application either way.
    """
    names = (path.rsplit(b"/", 1)[-1].decode().casefold(),)
    if _BUNDLE in path:
        bundle = path[:path.rindex(_BUNDLE)].rsplit(b"/", 1)[-1]
        names += (bundle.decode().casefold(),)
    return names


def parse_names(raw: bytes) -> set[str]:
    """Read one POSIX command name per line. Refuse truncated or empty observations."""
    if not raw.endswith(b"\n") or len(raw) > _OUTPUT or raw.count(b"\n") > _PROCESSES:
        raise ValueError("Incomplete process inventory")
    names = {name for line in raw.splitlines() for name in _line_names(line.strip())}
    if not names or "" in names:
        raise ValueError("Missing process name")
    return names


def _read_ps(process, cancel: threading.Event) -> bytes:
    deadline = time.monotonic() + _TIMEOUT
    data = bytearray()
    with selectors.DefaultSelector() as ready:
        ready.register(process.stdout, selectors.EVENT_READ)
        while time.monotonic() < deadline:
            _check_cancel(cancel)
            if not ready.select(.05):
                continue
            block = os.read(process.stdout.fileno(), 65536)
            if not block:
                return bytes(data)
            data.extend(block)
            if len(data) > _OUTPUT:
                raise ValueError("Process inventory too large")
    raise TimeoutError("Process inventory timed out")


def process_names(cancel: threading.Event) -> set[str]:
    """Run a fixed, names-only query and never accept a failed or truncated reply."""
    _check_cancel(cancel)
    if os.name == "nt":
        return windows_names(cancel)
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        raise OSError("Unsupported process inventory")
    return _posix_names(cancel)


def _posix_names(cancel: threading.Event) -> set[str]:
    with subprocess.Popen(["/bin/ps", "-A", "-o", "comm="], stdin=subprocess.DEVNULL,  # noqa: S603
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={"LC_ALL": "C"}) as query:
        try:
            data = _read_ps(query, cancel)
            if query.wait(timeout=.25):
                raise OSError("Process inventory failed")
        finally:
            if query.poll() is None:
                query.kill()
    return parse_names(data)
