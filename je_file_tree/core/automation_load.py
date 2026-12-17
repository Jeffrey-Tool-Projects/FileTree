"""Worker-only load probes. Unknown readings never permit a conditional scan."""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
import sys
import time

from je_file_tree.core.cpu_load import system_times

_SAMPLE = .5
_DISK_FIELDS = 13
_DOUBLE = 0x200
_BUSY_STATES = (2, 3, 4, 7)  # Shell full-screen, exclusive Direct3D, presentation, immersive app


def fullscreen() -> bool | None:
    """Use the shell's aggregate interruption state. Do not enumerate titles, processes or input."""
    if sys.platform != "win32":
        return None
    state = ctypes.c_int()
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return None
    if state.value in _BUSY_STATES:
        return True
    return False if state.value in (1, 5, 6) else None


def cpu_busy() -> float | None:
    """Machine-wide CPU utilization, averaged over a short interval."""
    before = system_times()
    if before is None:
        return None
    time.sleep(_SAMPLE)
    after = system_times()
    if after is None:
        return None
    busy, total = after[0] - before[0], after[1] - before[1]
    return 100 * busy / total if 0 <= busy <= total and total > 0 else None


class _CounterValue(ctypes.Structure):
    _fields_ = (("status", ctypes.c_uint32), ("value", ctypes.c_double))


def _windows_disk() -> float | None:
    # PDH translates the English counter path on localized systems.
    api = ctypes.WinDLL("pdh")
    query, counter = ctypes.c_void_p(), ctypes.c_void_p()
    if api.PdhOpenQueryW(None, 0, ctypes.byref(query)):
        return None
    try:
        path = r"\PhysicalDisk(_Total)\% Disk Time"
        if api.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(counter)) or api.PdhCollectQueryData(query):
            return None
        time.sleep(_SAMPLE)
        value = _CounterValue()
        if api.PdhCollectQueryData(query) or api.PdhGetFormattedCounterValue(
                counter, _DOUBLE, None, ctypes.byref(value)):
            return None
        if value.status in (0, 1) and math.isfinite(value.value) and value.value >= 0:
            return min(value.value, 100.0)
        return None
    finally:
        api.PdhCloseQuery(query)


def _disk_times() -> dict[str, int]:
    times = {}
    for line in Path("/proc/diskstats").read_text(encoding="ascii").splitlines():
        cells = line.split()
        if len(cells) >= _DISK_FIELDS and not cells[2].startswith(("loop", "ram")):
            times[cells[2]] = int(cells[12])  # milliseconds with outstanding I/O
    return times


def disk_busy() -> float | None:
    """Windows total physical disk time or the busiest reported Linux block device."""
    if sys.platform == "win32":
        return _windows_disk()
    if not sys.platform.startswith("linux"):
        return None
    before = _disk_times()
    start = time.monotonic()
    time.sleep(_SAMPLE)
    after = _disk_times()
    elapsed = time.monotonic() - start
    if not before or before.keys() != after.keys() or elapsed <= 0:
        return None
    values = [after[key] - value for key, value in before.items()]
    return min(100.0, max(values) / (10 * elapsed)) if min(values) >= 0 else None
