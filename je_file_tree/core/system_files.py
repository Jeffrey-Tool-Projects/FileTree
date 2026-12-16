"""Recognize Windows-managed space by anchored paths; FileTree must never move these entries itself."""

from __future__ import annotations

import ntpath
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

_DRIVE_LENGTH = 2


@dataclass(frozen=True, slots=True)
class SystemFile:
    """Stable explanation and Windows settings/tool keys, with no executable user input."""

    kind: str
    tool: str


def system_file(path: str, *, platform: str = sys.platform,
                environ: Mapping[str, str] | None = None) -> SystemFile | None:
    """Recognize only drive-root/installed-Windows namespaces, never arbitrary matching basenames."""
    if platform != 'win32':
        return None
    environ = os.environ if environ is None else environ
    target = ntpath.normcase(ntpath.normpath(path))
    if target.startswith('\\\\?\\'):
        target = target[4:]
    drive, tail = ntpath.splitdrive(target)
    if len(drive) != _DRIVE_LENGTH or drive[1] != ':' or not tail.startswith('\\'):
        return None
    volume_entry = _VOLUME.get(tail.split('\\', 2)[1])
    if volume_entry is not None:
        return volume_entry
    windows = environ.get('WINDIR') or environ.get('SystemRoot', '')
    windows_drive, namespaces = _namespaces(windows, environ.get('ProgramData', ''))
    if windows_drive == drive and tail == '\\hiberfil.sys':
        return SystemFile('hibernate', 'power')
    for exact, prefix, info in namespaces:
        if target == exact or target.startswith(prefix):
            return info
    return None


def ordinary_children(path: str | None, *, platform: str = sys.platform,
                      environ: Mapping[str, str] | None = None) -> bool:
    """Prove ordinary leaf names here cannot enter a managed namespace during one review pass."""
    if not path or platform != "win32":
        return False
    if ntpath.normpath(path) != path:
        return False
    parent = ntpath.normcase(path)
    drive, tail = ntpath.splitdrive(parent)
    if (len(drive) != _DRIVE_LENGTH or drive[1] != ':' or not tail.startswith('\\')
            or tail == '\\' or tail.split('\\', 2)[1] in _VOLUME):
        return False
    env = os.environ if environ is None else environ
    windows = env.get('WINDIR') or env.get('SystemRoot', '')
    _, namespaces = _namespaces(windows, env.get('ProgramData', ''))
    prefix = parent + '\\'
    return all(parent != exact and not parent.startswith(subtree) and not exact.startswith(prefix)
               for exact, subtree, _ in namespaces)


_VOLUME = {
    'pagefile.sys': SystemFile('pagefile', 'memory'),
    'swapfile.sys': SystemFile('swapfile', 'memory'),
    'windows.old': SystemFile('old', 'cleanup'),
    '$recycle.bin': SystemFile('recycle', 'storage'),
    'system volume information': SystemFile('restore', 'restore'),
}


@lru_cache(maxsize=8)
def _namespaces(windows: str, program_data: str) -> tuple[str, tuple[tuple[str, str, SystemFile], ...]]:
    """Reuse only the rule prefixes. Every target is still independently normalized and checked."""
    windows = ntpath.normcase(ntpath.normpath(windows)) if windows else ''
    namespaces = (('WinSxS', 'winsxs'), ('SoftwareDistribution\\Download', 'updates'),
                  ('ServiceProfiles\\NetworkService\\AppData\\Local\\Microsoft\\Windows\\'
                   'DeliveryOptimization\\Cache', 'delivery'),
                  ('SoftwareDistribution\\DeliveryOptimization', 'delivery'))
    paths = [(ntpath.normcase(ntpath.join(windows, relative)), kind) for relative, kind in namespaces if windows]
    if program_data:
        cache = ntpath.join(ntpath.normpath(program_data), 'Microsoft', 'Windows', 'DeliveryOptimization', 'Cache')
        paths.append((ntpath.normcase(cache), 'delivery'))
    return ntpath.splitdrive(windows)[0], tuple(
        (path, path + '\\', SystemFile(kind, 'cleanup')) for path, kind in paths)
