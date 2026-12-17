"""Low-memory mode: smaller scans and caches for machines with little free memory.

The mode only changes how much a scan keeps and how much work runs at once. Every entry is still
recorded with its identity snapshot, so verification before any file change works exactly as usual.
Measured with ``tools/measure_scale.py --low-memory`` on a private 100,000-file tree (see
``docs/updates/2026-12-b.md``, U-20261217-84).
"""

from __future__ import annotations

from dataclasses import replace

from je_file_tree.core.scanner import ScanOptions

SCAN_WORKERS = 2  # folders read at once; each in-flight listing holds its entries until it is merged
INVENTORY_SLOTS = 1  # whole-tree readers (duplicates, media, similar documents) admitted at once
INVENTORY_SLOTS_NORMAL = 2
ICON_BYTES = 16 << 20  # decoded thumbnails kept in memory
ICON_BYTES_NORMAL = 64 << 20


def limit_scan(options: ScanOptions) -> ScanOptions:
    """Return ``options`` without the extra per-entry records and with at most two readers.

    File access/creation times (16 bytes per file) and Windows owners (a key per file) are left out,
    and the whole-drive table reader, which holds the drive's complete file table while it runs, is
    not used. What the scan includes (hidden entries, exclusions, allocation rules) does not change.
    """
    return replace(options, workers=min(options.workers, SCAN_WORKERS), file_times=False,
                   windows_owners=False, mft=False, adaptive=True)


def icon_budget(enabled: bool) -> int:
    """Bytes of decoded thumbnails a gallery may keep."""
    return ICON_BYTES if enabled else ICON_BYTES_NORMAL


def inventory_slots(enabled: bool) -> int:
    """Whole-tree readers that may run at the same time."""
    return INVENTORY_SLOTS if enabled else INVENTORY_SLOTS_NORMAL
