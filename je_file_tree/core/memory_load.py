"""Best-effort memory headroom for adaptive work. Read from background threads only."""

from __future__ import annotations

import ctypes
from pathlib import Path
import sys

_MEMINFO = Path("/proc/meminfo")
_READER_BYTES = 128 << 20
_INVENTORY_BYTES = 512 << 20


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
        ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
        ("page_total", ctypes.c_uint64), ("page_available", ctypes.c_uint64),
        ("virtual_total", ctypes.c_uint64), ("virtual_available", ctypes.c_uint64),
        ("extended", ctypes.c_uint64),
    ]


def available_bytes() -> int | None:
    """Return available physical bytes, including reclaimable memory where reported."""
    try:
        if sys.platform == "win32":
            query = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
            query.argtypes = [ctypes.POINTER(_MemoryStatus)]
            query.restype = ctypes.c_int
            status = _MemoryStatus()
            status.length = ctypes.sizeof(status)
            return status.available if query(ctypes.byref(status)) else None
        if sys.platform.startswith("linux"):
            with _MEMINFO.open(encoding="ascii") as stream:
                for line in stream:
                    match line.split():
                        case ["MemAvailable:", amount, "kB"] if amount.isdecimal():
                            return int(amount) * 1024
    except (OSError, ValueError, AttributeError):
        return None
    return None


def reader_limit(ceiling: int, *, inventory: bool = False) -> int:
    """Throttle new work, never below one. These are scheduling thresholds, not allocation guarantees."""
    available = available_bytes()
    budget = _INVENTORY_BYTES if inventory else _READER_BYTES
    return ceiling if available is None else max(1, min(ceiling, available // budget))
