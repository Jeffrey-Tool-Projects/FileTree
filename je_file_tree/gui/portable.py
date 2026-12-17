"""Optional local settings and data directory next to the launcher."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import tempfile

from PySide6.QtCore import QSettings, QStandardPaths

_root: Path | None = None


def enabled() -> bool:
    return _root is not None


def configure(program: str | None) -> QSettings | None:
    """Fail startup on unsafe or unwritable storage, without falling back to the registry."""
    global _root  # noqa: PLW0603 - process-wide Qt storage is selected once before building windows
    _root = None
    if program is None:
        return None
    base = Path(program).resolve(strict=True).parent / "FileTreeData"
    base.mkdir(mode=0o700, exist_ok=True)
    path = base / "settings.ini"
    for item in (base, path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if item == path:
                continue
            raise
        expected = stat.S_ISDIR(info.st_mode) if item == base else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        if not expected or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError(f"Invalid FileTree storage {item}")
    with tempfile.TemporaryFile(dir=base):
        pass
    settings = QSettings(os.fspath(path), QSettings.Format.IniFormat)
    settings.setFallbacksEnabled(False)
    settings.sync()
    if not settings.isWritable() or settings.status() != QSettings.Status.NoError:
        raise OSError(f"Cannot use {path}")
    _root = base
    return settings


def location(kind: QStandardPaths.StandardLocation) -> str:
    if _root is None:
        return QStandardPaths.writableLocation(kind)
    return os.fspath(_root)
