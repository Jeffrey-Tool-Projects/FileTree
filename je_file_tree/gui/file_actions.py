"""Things the user can do with an entry: open it, show it in the file manager, copy its path, move it to the trash.

Explorer splits its command line at commas and ``=``, and only a field in
double quotes may hold them, while ``subprocess`` quotes an argument only when
it has a space; so the Windows command line is built with the path always
quoted (a Windows path cannot contain a quote itself).

On Linux and the BSDs the desktop's file manager is asked over D-Bus
(``org.freedesktop.FileManager1.ShowItems``, which Nautilus, Dolphin, Nemo, Caja
and Thunar answer) to show the entry selected; without a session bus or such a
file manager, the folder is opened instead.
"""

from __future__ import annotations

import os
import ctypes
import ntpath
import re
import subprocess  # nosec B404 - fixed file-manager commands around a local path
import sys

from PySide6.QtCore import QFile, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from je_file_tree.core import windows_recycle
from je_file_tree.core.operations import MoveReceipt

try:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
except ImportError:  # a PySide6 build without QtDBus: the folder is opened instead
    QDBusConnection = None  # type: ignore[assignment,misc]

_FILE_MANAGER = ("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1")
_DBUS_TIMEOUT_MS = 3000


def explorer_command(path: str) -> str:
    """The ``explorer`` command line that opens a window with ``path`` selected."""
    if re.fullmatch(r'[^\x00-\x1f"]+', path) is None:
        raise ValueError("Invalid Windows file-manager path")
    # Explorer reads its own command line, not the C runtime's argv: a root keeps its single trailing
    # backslash. Measured on Windows 11 (2026-11-14): /select,"C:\" selects the drive in This PC, while
    # the argv-style /select,"C:\\" opens the Desktop with Documents selected.
    return f'"{_explorer_path()}" /select,"{ntpath.normpath(path)}"'


def _explorer_path() -> str:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetWindowsDirectoryW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint]
    kernel.GetWindowsDirectoryW.restype = ctypes.c_uint
    capacity = 32768
    buffer = ctypes.create_unicode_buffer(capacity)
    length = kernel.GetWindowsDirectoryW(buffer, capacity)
    if not 0 < length < capacity:
        raise OSError("Windows directory unavailable")
    return ntpath.join(buffer.value, "explorer.exe")


def open_path(path: str) -> bool:
    """Open a file with its default program, or a folder in the file manager."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def reveal_in_file_manager(path: str) -> bool:
    """Show ``path`` selected in the system file manager (its folder, where selecting is not possible)."""
    try:
        if sys.platform == "win32":
            subprocess.Popen(explorer_command(path))  # noqa: S603 # nosec B603 - no shell, quoted local path
            return True
        if sys.platform == "darwin":
            target = os.path.abspath(path)
            if not path or re.fullmatch(r"/[^\x00]+", target) is None:
                return False
            subprocess.Popen(["/usr/bin/open", "-R", target])  # noqa: S603 # nosec B603 - validated absolute path
            return True
    except (OSError, ValueError):
        return False
    return show_items(path) or open_path(os.path.dirname(path) or path)


def open_system_trash() -> bool:
    """Open the system's own Recycle Bin or Trash window, where items can be restored."""
    try:
        if sys.platform == "win32":
            subprocess.Popen([_explorer_path(), "shell:RecycleBinFolder"])  # noqa: S603 # nosec B603 - fixed command
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", os.path.expanduser("~/.Trash")])  # noqa: S603 # nosec B603 - fixed
            return True
    except (OSError, ValueError):
        return False
    return QDesktopServices.openUrl(QUrl("trash:///"))


def show_items(path: str) -> bool:
    """Ask the desktop's file manager over D-Bus to show ``path`` selected; False when nothing answered."""
    if QDBusConnection is None:
        return False
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    interface = QDBusInterface(*_FILE_MANAGER, bus)
    if not interface.isValid():
        return False
    interface.setTimeout(_DBUS_TIMEOUT_MS)
    reply = interface.call("ShowItems", [QUrl.fromLocalFile(path).toString()], "")
    return reply.type() != QDBusMessage.MessageType.ErrorMessage


def copy_path(path: str) -> None:
    """Put ``path`` on the clipboard."""
    QGuiApplication.clipboard().setText(path)


_windows_recycle = windows_recycle.recycle if windows_recycle.available() else None


def move_to_trash(path: str) -> bool:
    """Move a file or folder to the Recycle Bin / Trash; False when the system refused."""
    return trash_receipt(path).success


def trash_receipt(path: str) -> MoveReceipt:
    """Move an approved path, preserving the destination in the Recycle Bin / Trash when the platform exposes it.

    On Windows the Shell is asked through ctypes, which lets other threads and the window run while it works;
    ``QFile.moveToTrash`` held Python's lock for the whole move (``core.windows_recycle``). Qt remains the way
    when the Shell interface cannot be created, which happens before anything is moved.
    """
    if _windows_recycle is not None:
        try:
            moved, destination = _windows_recycle(path)
        except OSError:
            pass
        else:
            return MoveReceipt(moved, destination)
    result = QFile.moveToTrash(path)
    if isinstance(result, tuple):
        return MoveReceipt(bool(result[0]), result[1] or None)
    return MoveReceipt(bool(result))
