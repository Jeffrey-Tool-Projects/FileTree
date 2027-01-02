"""Windows path spelling for read-only filesystem calls. Records keep the user's spelling."""

from __future__ import annotations

import os
import sys

# Allow room for directory enumeration as well as the final terminator on legacy Windows installations.
_DIRECTORY_LIMIT = 248
_MIN_CHARACTERS = _DIRECTORY_LIMIT // 2
_EXTENDED = "\\\\?\\"


def windows_length(text: str) -> int:
    """Count Win32 UTF-16 code units, including both halves of supplementary characters."""
    return len(text) if text.isascii() else len(text.encode("utf-16-le", "surrogatepass")) // 2


def windows_read_path(path: str) -> str:
    """Extend a long, absolute drive or UNC name. The caller already expanded the selected root."""
    length = len(path)
    if length < _DIRECTORY_LIMIT and (length < _MIN_CHARACTERS or windows_length(path) < _DIRECTORY_LIMIT):
        return path
    if path.startswith((_EXTENDED, "\\\\.\\")) or "/" in path or "\0" in path:
        return path
    if "\\.\\" in path or "\\..\\" in path or path.endswith(("\\.", "\\..")):
        return path
    if path[1:3] == ":\\" and path[0].isascii() and path[0].isalpha():
        return _EXTENDED + path
    if path.startswith("\\\\"):
        host, _, share = path[2:].partition("\\")
        if host and share and not share.startswith("\\") and host not in (".", "..", "?", "??"):
            return _EXTENDED + "UNC\\" + path[2:]
    return path


def read_path(path: str) -> str:
    """Supply the extended form only to the OS, leaving ordinary and non-Windows paths unchanged."""
    if sys.platform != "win32" or len(path) < _MIN_CHARACTERS:
        return path
    return windows_read_path(path)


def scan_folder_path(path: str) -> str:
    """Prepare a folder check, including a relative path whose absolute name is long."""
    if not path or sys.platform != "win32":
        return path
    absolute = os.path.abspath(path)
    access = read_path(absolute)
    return access if access != absolute else path
