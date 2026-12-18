"""Scan progress on the Windows taskbar button, as WizTree 4.28 shows it.

Qt 6 has no taskbar API, so this calls the shell's ``ITaskbarList3`` through ``ctypes`` (fixed CLSID and
IID, three vtable entries: ``HrInit``, ``SetProgressValue`` and ``SetProgressState``); nothing is
started and no file is touched. A whole-drive scan shows a percentage of the drive's used space read so
far; any other scan shows a moving bar, paused shows yellow. Elsewhere, or when the shell refuses the
interface, every call does nothing: the scan bar in the window always shows the same progress.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import shutil
import sys
import uuid

from PySide6.QtWidgets import QWidget

_CLSID_TASKBAR_LIST = "56FDF344-FD6D-11d0-958A-006097C9A090"
_IID_TASKBAR_LIST3 = "EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF"
_CLSCTX_INPROC_SERVER = 1
_COINIT_APARTMENTTHREADED = 2
_HR_INIT, _SET_PROGRESS_VALUE, _SET_PROGRESS_STATE = 3, 9, 10  # vtable slots after IUnknown's three
NO_PROGRESS, INDETERMINATE, NORMAL, PAUSED = 0, 1, 2, 8  # TBPFLAG values
_SCALE = 10_000  # progress steps handed to the shell


class _Guid(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16), ("data3", ctypes.c_uint16),
                ("data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _Guid:
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


def drive_used(path: str) -> int | None:
    """Bytes in use on the volume when ``path`` is a whole drive (``C:\\``, ``/``), else None."""
    normal = os.path.normpath(path)
    drive, rest = os.path.splitdrive(normal)
    if rest not in (os.sep, "") or not (drive or normal == os.sep):
        return None
    try:
        usage = shutil.disk_usage(normal)
    except OSError:
        return None  # an unreadable volume shows the moving bar instead of a percentage
    return usage.used or None


class TaskbarProgress:
    """The taskbar button of one window: ``show(done, total)``, ``moving()``, ``paused()``, ``clear()``."""

    def __init__(self, window: QWidget) -> None:
        self.window = window
        self._list: ctypes.c_void_p | None = None
        self._unavailable = sys.platform != "win32"
        self.state = NO_PROGRESS

    def show(self, done: int, total: int) -> None:
        """A determinate bar at ``done`` of ``total`` (clamped to 100 %)."""
        if total <= 0:
            self.moving()
            return
        self._state(NORMAL)
        self._call(_SET_PROGRESS_VALUE, (ctypes.c_ulonglong, ctypes.c_ulonglong),
                   min(done, total) * _SCALE // total, _SCALE)

    def moving(self) -> None:
        """A bar without a known end."""
        self._state(INDETERMINATE)

    def paused(self) -> None:
        """The bar turns yellow and stops."""
        self._state(PAUSED)

    def clear(self) -> None:
        """No bar."""
        self._state(NO_PROGRESS)

    def _state(self, state: int) -> None:
        if state != self.state:
            self.state = state
            self._call(_SET_PROGRESS_STATE, (ctypes.c_int,), state)

    def _interface(self) -> ctypes.c_void_p | None:
        if self._list is not None or self._unavailable:
            return self._list
        ole32 = ctypes.OleDLL("ole32")
        # COM may already be set up on this thread in another mode (an OSError): CoCreateInstance still works.
        with contextlib.suppress(OSError):
            ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        pointer = ctypes.c_void_p()
        try:
            ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID_TASKBAR_LIST)), None, _CLSCTX_INPROC_SERVER,
                                   ctypes.byref(_guid(_IID_TASKBAR_LIST3)), ctypes.byref(pointer))
            self._method(pointer, _HR_INIT, ())(pointer)
        except OSError:
            self._unavailable = True  # no taskbar (a service session, an old shell): the window's bar suffices
            return None
        self._list = pointer
        return pointer

    @staticmethod
    def _method(pointer: ctypes.c_void_p, slot: int, arguments: tuple) -> ctypes._CFuncPtr:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *(() if slot == _HR_INIT
                                                                           else (ctypes.c_void_p,)), *arguments)
        return prototype(table[slot])

    def _call(self, slot: int, arguments: tuple, *values: int) -> None:
        pointer = self._interface()
        if pointer is None:
            return
        handle = int(self.window.window().winId())
        try:
            self._method(pointer, slot, arguments)(pointer, handle, *values)
        except OSError:
            self._unavailable, self._list = True, None  # the shell refused once: stop asking for this window
