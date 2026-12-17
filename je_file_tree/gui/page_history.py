"""Back and Forward between result pages, like a browser: visiting a page drops the forward entries."""

from __future__ import annotations

from collections.abc import Collection


class PageHistory:
    """Visited page keys with a cursor. Holds no widgets, so it can be tested without Qt."""

    def __init__(self, limit: int = 50) -> None:
        if limit < 1:
            raise ValueError(limit)
        self._limit = limit
        self._pages: list[str] = []
        self._cursor = -1

    @property
    def current(self) -> str | None:
        """The page the history stands on."""
        return self._pages[self._cursor] if self._pages else None

    @property
    def can_back(self) -> bool:
        """Whether an earlier page exists."""
        return self._cursor > 0

    @property
    def can_forward(self) -> bool:
        """Whether a later page exists."""
        return 0 <= self._cursor < len(self._pages) - 1

    def visit(self, key: str) -> None:
        """Record a page the user opened; the same page again records nothing."""
        if self.current == key:
            return
        del self._pages[self._cursor + 1:]
        self._pages.append(key)
        if len(self._pages) > self._limit:
            del self._pages[0]
        self._cursor = len(self._pages) - 1

    def step(self, offset: int, available: Collection[str] | None = None) -> str | None:
        """Move ``offset`` pages back (negative) or forward, skipping pages no longer available."""
        position = self._cursor
        direction = 1 if offset > 0 else -1
        remaining = abs(offset)
        while remaining:
            position += direction
            if not 0 <= position < len(self._pages):
                return None
            if available is None or self._pages[position] in available:
                remaining -= 1
        self._cursor = position
        return self._pages[position]

    def prune(self, available: Collection[str]) -> None:
        """Forget pages that disappeared (a hidden page), keeping the cursor on the same page if possible."""
        current = self.current
        kept: list[str] = []
        for key in self._pages:
            if key in available and (not kept or kept[-1] != key):
                kept.append(key)
        self._pages = kept
        self._cursor = kept.index(current) if current in kept else len(kept) - 1
