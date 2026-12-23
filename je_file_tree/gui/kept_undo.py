"""What was moved to the Recycle Bin since FileTree started and can still be put back.

The status bar offers Undo for a short while only. The same captured plans stay here afterwards, for every
tab, until FileTree closes; *Recent actions* uses them. Keeping a plan grants nothing: a restore starts only
from an explicit click and checks the item, its receipt and its original folder again, exactly like Undo.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
import os

from je_file_tree.gui.undo_worker import UndoEntry

# A plan records every entry inside a moved folder, about 300 bytes each: this bounds them to some 30 MB. The
# oldest plans go first; the newest move always stays.
MAX_RECORDED = 100_000


class KeptUndo:
    """Captured plans by journal record, oldest first; used on the GUI thread except for ``present``."""

    def __init__(self) -> None:
        self._entries: dict[str, UndoEntry] = {}

    def add(self, entries: Iterable[UndoEntry]) -> None:
        """Keep the plans of one finished move, without its scan nodes (they would keep the old tree alive)."""
        newest = {entry.record.id: replace(entry, parent=None) for entry in entries}
        self._entries.update(newest)
        recorded = sum(len(entry.plan.entries) for entry in self._entries.values())
        for key in list(self._entries):
            if recorded <= MAX_RECORDED or key in newest:
                break
            recorded -= len(self._entries.pop(key).plan.entries)

    def forget(self, keys: Iterable[str]) -> None:
        """Drop plans that were carried out."""
        for key in keys:
            self._entries.pop(key, None)

    def forget_trashed(self, paths: Iterable[str]) -> None:
        """Drop the plans of items that came back another way, by where they lay in the bin."""
        gone = {os.path.normcase(path) for path in paths}
        self.forget([key for key, entry in self._entries.items() if os.path.normcase(entry.plan.trashed) in gone])

    def get(self, keys: Iterable[str]) -> tuple[UndoEntry, ...]:
        """The kept plans among ``keys``, in the order they were moved."""
        wanted = set(keys)
        return tuple(entry for key, entry in self._entries.items() if key in wanted)

    def of_batch(self, batch: str) -> tuple[str, ...]:
        """The records of one move that can still be asked for."""
        return tuple(key for key, entry in self._entries.items() if entry.record.batch == batch)

    def present(self) -> frozenset[str]:
        """The records whose item is still in the bin. Looks at the disk: call it on a worker."""
        return frozenset(key for key, entry in tuple(self._entries.items()) if os.path.lexists(entry.plan.trashed))

    def clear(self) -> None:
        """Forget every plan."""
        self._entries.clear()


KEPT = KeptUndo()
