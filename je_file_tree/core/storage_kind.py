"""Best-effort device hints for background work. Unknown devices need conservative defaults."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import struct
import sys

_NETWORK_FS = {"cifs", "smbfs", "smb3", "nfs", "nfs4", "sshfs", "fuse.sshfs", "webdav", "davfs"}
_DRIVE_REMOVABLE = 2
_DRIVE_REMOTE = 4
_BUS_USB = 7
_BUS_NVME = 17
_IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
_SEEK_PENALTY = 7
_BUS_END = 32


def _query(kernel, handle: int, property_id: int) -> bytes:
    request = struct.pack("<III", property_id, 0, 0)
    result = ctypes.create_string_buffer(1024)
    count = ctypes.c_uint32()
    if kernel.DeviceIoControl(handle, _IOCTL_STORAGE_QUERY_PROPERTY, request, len(request),
                              result, len(result), ctypes.byref(count), None):
        return result.raw[:count.value]
    return b""


def _windows_kind(path: str) -> str:
    drive = os.path.splitdrive(path)[0].replace("/", "\\").removeprefix("\\\\?\\")
    if not re.fullmatch("[A-Za-z]:", drive):
        remote = drive.upper().startswith("UNC\\") or (drive.startswith("\\\\") and not drive.startswith("\\\\.\\"))
        return "network" if remote else "unknown"
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    kind = kernel.GetDriveTypeW(drive + "\\")
    if kind in (_DRIVE_REMOTE, _DRIVE_REMOVABLE):
        return "network" if kind == _DRIVE_REMOTE else "removable"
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
        descriptor = _query(kernel, handle, 0)
        bus = int.from_bytes(descriptor[28:_BUS_END], "little") if len(descriptor) >= _BUS_END else 0
        if bus == _BUS_USB:
            return "usb"
        if bus == _BUS_NVME:
            return "nvme"
        seek = _query(kernel, handle, _SEEK_PENALTY)[8:9]
        return {b"\x00": "ssd", b"\x01": "hdd"}.get(seek, "unknown")
    finally:
        kernel.CloseHandle(handle)


def _linux_device(device: int) -> str:
    if not os.major(device):
        return "unknown"
    device_path = Path(f"/sys/dev/block/{os.major(device)}:{os.minor(device)}").resolve()
    if any(part.startswith("usb") for part in device_path.parts):
        return "usb"
    if device_path.name.startswith("nvme"):
        return "nvme"
    whole = device_path.parent if (device_path / "partition").exists() else device_path
    rotational = (whole / "queue/rotational").read_text(encoding="ascii").strip()
    return {"1": "hdd", "0": "ssd"}.get(rotational, "unknown")


def storage_kind(path: str | None, *, filesystem: str = "", device: int | None = None) -> str:
    """Query only on a worker. Reuse the scanned device number when available."""
    if not path:
        return "unknown"
    if filesystem.casefold() in _NETWORK_FS:
        return "network"
    try:
        if sys.platform == "win32":
            return _windows_kind(path)
        if sys.platform == "linux":
            return _linux_device(os.stat(path).st_dev if device is None else device)
    except (OSError, ValueError, OverflowError, RuntimeError):
        pass
    return "unknown"
