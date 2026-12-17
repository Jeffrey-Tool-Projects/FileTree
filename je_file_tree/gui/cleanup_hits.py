"""Local, bounded timestamps for built-in rules across all scan locations."""

import time

from PySide6.QtCore import QSettings

from je_file_tree.core.cleanup import DETAILS

_MAX_TIMESTAMP_DIGITS = 12


def record_hits(settings: QSettings, keys: tuple[str, ...], observed: float) -> None:
    """Keep newer observations when two tabs finish out of order."""
    for key in keys:
        if key in DETAILS and int(observed) > last_hit(settings, key):
            settings.setValue(f"cleanup_hits/{key}", int(observed))


def last_hit(settings: QSettings, key: str) -> int:
    """Corrupt or implausible values must not hide later successful observations."""
    value = settings.value(f"cleanup_hits/{key}")
    if isinstance(value, str) and len(value) <= _MAX_TIMESTAMP_DIGITS and value.isascii() and value.isdecimal():
        value = int(value)
    return value if type(value) is int and 0 < value <= time.time() else 0
