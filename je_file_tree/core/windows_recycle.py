"""Move one path to the Windows Recycle Bin through IFileOperation, letting other threads run meanwhile.

PySide6 keeps Python's global interpreter lock (GIL) for the whole of ``QFile.moveToTrash``. Moving a folder of
5,000 small files took 2.52 s, during which another Python thread ran 2 times instead of about 1,680, so the
whole window froze for as long as the Shell worked (measured 2026-12-20; #114). ctypes releases the GIL around
each foreign call, so this module asks the same Shell interface Qt uses, with Qt's flags, and the window keeps
answering. The destination in the Recycle Bin is read from the progress sink, as Qt does, for Undo.
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from ctypes import POINTER, byref, c_long, c_ulong, c_void_p, c_wchar_p

FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x4, 0x10, 0x40, 0x400
FOFX_RECYCLEONDELETE = 0x00080000
FLAGS = FOF_ALLOWUNDO | FOFX_RECYCLEONDELETE | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI  # Qt's
_SIGDN_FILESYSPATH = 0x80058000 - (1 << 32)  # as a signed 32-bit int
_COINIT_APARTMENTTHREADED, _COINIT_DISABLE_OLE1DDE = 0x2, 0x4
_E_NOINTERFACE = 0x80004002 - (1 << 32)
_RPC_E_CHANGED_MODE = 0x80010106 - (1 << 32)
_CLSCTX_ALL = 0x17

# IFileOperation vtable slots after IUnknown (QueryInterface 0, AddRef 1, Release 2).
_ADVISE, _UNADVISE, _SET_FLAGS, _DELETE_ITEM, _PERFORM, _ABORTED = 3, 4, 5, 18, 21, 22
_GET_DISPLAY_NAME = 5  # IShellItem
_POST_DELETE = 12  # IFileOperationProgressSink::PostDeleteItem
_RELEASE = 2


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


def _guid(text: str) -> _Guid:
    value = _Guid()
    ctypes.memmove(value.data, uuid.UUID(text).bytes_le, 16)
    return value


_CLSID_FILE_OPERATION = _guid("3ad05575-8857-4850-9277-11b85bdb8e09")
_IID_FILE_OPERATION = _guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8")
_IID_SHELL_ITEM = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
_IID_SINK = _guid("04b0f1a7-9490-44bc-96e1-4296a31252e2")
_IID_UNKNOWN = _guid("00000000-0000-0000-c000-000000000046")


def available() -> bool:
    """Whether this platform has the Shell interface (Windows only)."""
    return sys.platform == "win32"


def _method(pointer: c_void_p, slot: int, *argtypes: type) -> ctypes._CFuncPtr:
    """The COM method in ``slot`` of the object's vtable, as a callable taking the object first."""
    table = ctypes.cast(ctypes.cast(pointer, POINTER(c_void_p))[0], POINTER(c_void_p))
    prototype = ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)
    return prototype(table[slot])


def _release(pointer: c_void_p) -> None:
    if pointer:
        _method(pointer, _RELEASE)(pointer)


def _path_of(item: c_void_p) -> str | None:
    text = c_wchar_p()
    if _method(item, _GET_DISPLAY_NAME, c_long, POINTER(c_wchar_p))(item, _SIGDN_FILESYSPATH, byref(text)) != 0:
        return None
    try:
        return text.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(text)


class _Sink:
    """A minimal IFileOperationProgressSink that keeps the delete result and the item's new path."""

    def __init__(self) -> None:
        self.result: int | None = None
        self.destination: str | None = None
        ok = ctypes.WINFUNCTYPE(c_long, c_void_p)
        refs = ctypes.WINFUNCTYPE(c_ulong, c_void_p)
        # Arguments after ``this`` of FinishOperations, Pre/PostRename, Pre/PostMove, Pre/PostCopy, Pre/PostDelete,
        # Pre/PostNewItem, UpdateProgress, ResetTimer, PauseTimer and ResumeTimer (slots 4-18).
        counts = (1, 3, 5, 4, 6, 4, 6, 2, 4, 3, 7, 2, 0, 0, 0)
        self._functions = [ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(_Guid), POINTER(c_void_p))(self._query),
                           refs(lambda _this: 1), refs(lambda _this: 1), ok(lambda _this: 0)]  # StartOperations
        for slot, count in enumerate(counts, start=4):
            if slot == _POST_DELETE:  # (flags, item, hrDelete, newlyCreated)
                post = ctypes.WINFUNCTYPE(c_long, c_void_p, c_ulong, c_void_p, c_long, c_void_p)
                self._functions.append(post(self._post_delete))
            else:
                self._functions.append(ctypes.WINFUNCTYPE(c_long, c_void_p, *([c_void_p] * count))(
                    lambda _this, *_args: 0))
        self._table = (c_void_p * len(self._functions))(*[ctypes.cast(f, c_void_p) for f in self._functions])
        self._object = (c_void_p * 1)(ctypes.cast(self._table, c_void_p))
        self.pointer = ctypes.cast(self._object, c_void_p)

    def _query(self, this: int, riid: object, result: object) -> int:
        wanted = bytes(riid.contents.data)
        if wanted in (bytes(_IID_UNKNOWN.data), bytes(_IID_SINK.data)):
            result[0] = this
            return 0
        result[0] = None
        return _E_NOINTERFACE

    def _post_delete(self, _this: int, _flags: int, _item: int, result: int, created: int) -> int:
        # Any success code counts, as in Qt: a folder reports COPYENGINE_S_DONT_PROCESS_CHILDREN (0x00270008).
        self.result = result
        if result >= 0 and created:
            self.destination = _path_of(c_void_p(created))
        return 0


def recycle(path: str) -> tuple[bool, str | None]:
    """Move ``path`` to the Recycle Bin like ``QFile.moveToTrash``: (moved, path in the bin or None).

    Raises ``OSError`` only when the Shell interface cannot be created at all, before anything is asked of
    the Shell; every later failure is reported as not moved.
    """
    ole32, shell32 = ctypes.windll.ole32, ctypes.windll.shell32
    started = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED | _COINIT_DISABLE_OLE1DDE)
    if started not in (0, 1) and started != _RPC_E_CHANGED_MODE:
        raise OSError(f"COM initialisation failed: {started & 0xFFFFFFFF:#x}")
    operation, item = c_void_p(), c_void_p()
    try:
        created = ole32.CoCreateInstance(byref(_CLSID_FILE_OPERATION), None, _CLSCTX_ALL,
                                         byref(_IID_FILE_OPERATION), byref(operation))
        if created != 0 or not operation:
            raise OSError(f"IFileOperation unavailable: {created & 0xFFFFFFFF:#x}")
        return _perform(operation, item, path, shell32)
    finally:
        _release(item)
        _release(operation)
        if started in (0, 1):
            ole32.CoUninitialize()


def _perform(operation: c_void_p, item: c_void_p, path: str, shell32: ctypes.WinDLL) -> tuple[bool, str | None]:
    if _method(operation, _SET_FLAGS, c_ulong)(operation, FLAGS) != 0:
        return False, None
    shell32.SHCreateItemFromParsingName.argtypes = [c_wchar_p, c_void_p, POINTER(_Guid), POINTER(c_void_p)]
    if shell32.SHCreateItemFromParsingName(path, None, byref(_IID_SHELL_ITEM), byref(item)) != 0 or not item:
        return False, None
    sink, cookie = _Sink(), c_ulong()
    if _method(operation, _ADVISE, c_void_p, POINTER(c_ulong))(operation, sink.pointer, byref(cookie)) != 0:
        return False, None
    try:
        if _method(operation, _DELETE_ITEM, c_void_p, c_void_p)(operation, item, None) != 0:
            return False, None
        performed = _method(operation, _PERFORM)(operation)  # the long call: the GIL is released here
        aborted = ctypes.c_int()
        _method(operation, _ABORTED, POINTER(ctypes.c_int))(operation, byref(aborted))
    finally:
        _method(operation, _UNADVISE, c_ulong)(operation, cookie)
    if performed < 0 or aborted.value or sink.result is None or sink.result < 0:
        return False, None
    return True, sink.destination
