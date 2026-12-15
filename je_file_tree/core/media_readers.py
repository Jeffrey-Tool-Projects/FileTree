"""Choose bounded header-reader concurrency from local device hints, without scanning files."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import struct
import sys
import time

from je_file_tree.core.cpu_load import WorkerGovernor

from je_file_tree.core.node import Node
from je_file_tree.core.snapshot import unpack_snapshot

MAX_READERS = 8
_DRIVE_REMOVABLE = 2
_DRIVE_REMOTE = 4
_BUS_USB = 7
_BUS_NVME = 17
_IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
_SEEK_PENALTY = 7


def _query(kernel, handle: int, property_id: int) -> bytes:
    request = struct.pack("<III", property_id, 0, 0)
    result = ctypes.create_string_buffer(1024)
    count = ctypes.c_uint32()
    if kernel.DeviceIoControl(handle, _IOCTL_STORAGE_QUERY_PROPERTY, request, len(request),
                              result, len(result), ctypes.byref(count), None):
        return result.raw[:count.value]
    return b""


def _windows_kind(path: str) -> str:
    drive = os.path.splitdrive(path)[0].removeprefix("\\\\?\\")
    if not re.fullmatch("[A-Za-z]:", drive):
        return "network"
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    kind = kernel.GetDriveTypeW(drive + "\\")
    if kind in (_DRIVE_REMOTE, _DRIVE_REMOVABLE):
        return "network" if kind == _DRIVE_REMOTE else "usb"
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                       ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW("\\\\.\\" + drive, 0, 7, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return "unknown"
    try:
        bus = int.from_bytes(_query(kernel, handle, 0)[28:32], "little")
        if bus == _BUS_USB:
            return "usb"
        if bus == _BUS_NVME:
            return "nvme"
        seek = _query(kernel, handle, _SEEK_PENALTY)[8:9]
        return {b"\x00": "ssd", b"\x01": "hdd"}.get(seek, "unknown")
    finally:
        kernel.CloseHandle(handle)


def _linux_kind(root: Node) -> str:
    if not root.snapshot:
        return "unknown"
    device = unpack_snapshot(root.snapshot).device
    if not os.major(device):
        return "network"
    device_path = Path(f"/sys/dev/block/{os.major(device)}:{os.minor(device)}").resolve()
    if any(part.startswith("usb") for part in device_path.parts):
        return "usb"
    if device_path.name.startswith("nvme"):
        return "nvme"
    whole = device_path.parent if (device_path / "partition").exists() else device_path
    return "hdd" if (whole / "queue/rotational").read_text(encoding="ascii").strip() == "1" else "ssd"


def reader_count(root: Node, override: int = 0) -> int:
    """Choose at survey start. Unknown or mixed devices get a conservative pool."""
    if override:
        return max(1, min(MAX_READERS, override))
    kind = "unknown"
    try:
        if sys.platform == "win32" and root.path:
            kind = _windows_kind(root.path)
        elif sys.platform == "linux" and root.path:
            kind = _linux_kind(root)
    except (OSError, ValueError, OverflowError):
        kind = "unknown"
    # Four hundred 240x120 PNGs on local Windows took 102–105 ms at two workers,
    # 110–112 ms at four and 111 ms at eight. Avoid larger defaults for small reads.
    target = {"nvme": 4, "ssd": 2, "usb": 2, "network": 2, "hdd": 1}.get(kind, 2)
    return min(target, os.cpu_count() or 1)

_SAMPLE_READS = 16
_SLOW_SECONDS = 0.25
_FAST_SECONDS = 0.05


class ReaderGovernor:
    """One pool coordinator adjusts admission using measured completion latency and system load."""

    def __init__(self, ceiling: int):
        self.cpu = WorkerGovernor(ceiling)
        self.limit = self.io_limit = ceiling
        self.samples = 0
        self.elapsed = 0.0

    def observe(self, started: float) -> int:
        """Back off on sustained delays. Short probes can reclaim one slot per sample period."""
        self.elapsed += max(0.0, time.monotonic() - started)
        self.samples += 1
        if self.samples >= _SAMPLE_READS:
            mean = self.elapsed / self.samples
            if mean >= _SLOW_SECONDS:
                self.io_limit = max(1, self.io_limit - 1)
            elif mean < _FAST_SECONDS:
                self.io_limit = min(self.cpu.ceiling, self.io_limit + 1)
            self.samples = 0
            self.elapsed = 0.0
        self.limit = min(self.io_limit, self.cpu.update())
        return self.limit
