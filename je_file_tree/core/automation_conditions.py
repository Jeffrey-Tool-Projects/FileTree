"""Read only elapsed idle time and the power source. Probe failures keep conditional scans waiting."""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
import re
import subprocess
import sys
import time

from je_file_tree.core.automation import Automation
from je_file_tree.core.automation_load import cpu_busy, disk_busy, fullscreen


class _Input(ctypes.Structure):
    _fields_ = (("cbSize", ctypes.c_uint32), ("dwTime", ctypes.c_uint32))


def _windows_idle() -> float | None:
    last = _Input(ctypes.sizeof(_Input), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
        return None
    return ((ctypes.windll.kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000


def _windows_ac() -> bool | None:
    status = (ctypes.c_ubyte * 12)()
    if ctypes.windll.kernel32.GetSystemPowerStatus(status) and status[0] in (0, 1):
        return bool(status[0])
    return None


def _linux_ac() -> bool | None:
    sources = []
    batteries = []
    for device in Path("/sys/class/power_supply").iterdir():
        kind = (device / "type").read_text(encoding="ascii").strip()
        if kind == "Battery":
            batteries.append((device / "status").read_text(encoding="ascii").strip())
        elif (device / "online").is_file():
            sources.append((device / "online").read_text(encoding="ascii").strip() == "1")
    if "Discharging" in batteries:
        return False
    if sources:
        return any(sources)
    return True if "Charging" in batteries else None


def _program(command: tuple[str, ...]) -> str:
    result = subprocess.run(  # noqa: S603 - fixed system paths and fixed probes with no user arguments
        command, stdin=subprocess.DEVNULL, capture_output=True, timeout=2, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.stdout.decode("utf-8", "replace")


def _linux_idle() -> float | None:
    # GNOME reports milliseconds, while the freedesktop screensaver uses seconds.
    for name, path, method, scale in (
        ("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
         "org.gnome.Mutter.IdleMonitor.GetIdletime", 1000),
        ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
         "org.freedesktop.ScreenSaver.GetSessionIdleTime", 1),
    ):
        try:
            text = _program(("/usr/bin/gdbus", "call", "--session", "--dest", name,
                             "--object-path", path, "--method", method))
        except subprocess.SubprocessError:
            continue
        if match := re.fullmatch(r"\((?:uint(?:32|64) )?([0-9]{1,20}),\)", text.strip()):
            return int(match[1]) / scale
    return None


def idle_seconds() -> float | None:
    """Return session idle time without collecting events or individual key state."""
    if sys.platform == "win32":
        return _windows_idle()
    if sys.platform == "darwin":
        library = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        query = library.CGEventSourceSecondsSinceLastEventType
        query.argtypes = (ctypes.c_int32, ctypes.c_uint32)
        query.restype = ctypes.c_double
        seconds = query(0, 0xFFFFFFFF)
        return seconds if math.isfinite(seconds) and seconds >= 0 else None
    if sys.platform.startswith("linux"):
        return _linux_idle()
    return None


def external_power() -> bool | None:
    """Return known mains status or unknown if the host doesn't expose a power source."""
    if sys.platform == "win32":
        return _windows_ac()
    if sys.platform == "darwin":
        output = _program(("/usr/bin/pmset", "-g", "batt"))
        if "AC Power" in output:
            return True
        if "Battery Power" in output:
            return False
    if sys.platform.startswith("linux"):
        return _linux_ac()
    return None


_MAX_PERCENT = 100


def _load_reason(options: Automation) -> str:
    for threshold, probe, reason in ((options.cpu_limit, cpu_busy, "automation_cpu_wait"),
                                     (options.disk_limit, disk_busy, "automation_disk_wait")):
        if threshold:
            value = probe()
            if value is None or not 0 <= value <= _MAX_PERCENT:
                return "automation_probe_failed"
            if value >= threshold:
                return reason
    return ""


def _presence(options: Automation) -> str:
    if options.defer_fullscreen:
        active = fullscreen()
        if active is not False:
            return "automation_fullscreen_wait" if active is True else "automation_probe_failed"
    if options.defer_battery:
        powered = external_power()
        if powered is not True:
            return "automation_battery_wait" if powered is False else "automation_power_unknown"
    return ""


def waiting_reason(options: Automation) -> str:
    """Empty means that every enabled prerequisite was independently satisfied."""
    try:
        if not options.in_window(time.time()):
            return "automation_window_wait"
        if reason := _presence(options):
            return reason
        if options.idle_minutes:
            elapsed = idle_seconds()
            if elapsed is None:
                return "automation_idle_unknown"
            if elapsed < options.idle_minutes * 60:
                return "automation_idle_wait"
        return _load_reason(options)
    except (OSError, AttributeError, ValueError, OverflowError, subprocess.SubprocessError):
        return "automation_probe_failed"
