"""Navigation order is independent of analysis tab indexes and translations."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json

from PySide6.QtCore import QSettings

MODES = ("simple", "standard", "advanced")
MODE_KEY = "interface_mode"
_SIMPLE = ("home", "folder", "chart", "largest", "search", "cleanup", "changes", "problems")
# The sidebar in sections (UI plan #307): the overview first, then browsing, analysing, cleaning up and tools.
GROUPS = (("browse", ("home", "folder", "chart", "search")),
          ("analyse", ("largest", "types", "age", "changes", "problems", "users")),
          ("clean", ("cleanup", "duplicates", "review")),
          ("tools", ("programs", "ai", "git", "media", "history", "tasks")))
_ORDER = tuple(key for _group, keys in GROUPS for key in keys)
# Standard shows the everyday pages; the others stay one click away in the page menu and Ctrl+K.
_STANDARD = ("home", "folder", "chart", "search", "largest", "types", "changes", "problems", "cleanup",
             "duplicates", "review", "media")
_MAX_JSON = 4096


@dataclass(frozen=True, slots=True)
class NavigationProfile:
    """Pinned and ordinary pages move within their own groups. Contents remains reachable."""

    mode: str
    order: tuple[str, ...]
    pinned: frozenset[str] = frozenset()
    hidden: frozenset[str] = frozenset()

    @classmethod
    def default(cls, mode: str, keys: tuple[str, ...]) -> NavigationProfile:
        """Sections in ``GROUPS`` order; standard shows the everyday pages, advanced every page."""
        if mode == "simple":
            visible = tuple(key for key in _SIMPLE if key in keys)
            return cls(mode, (*visible, *(key for key in keys if key not in visible)),
                       hidden=frozenset(keys).difference(visible))
        mode = mode if mode in MODES else "standard"
        order = tuple(sorted(keys, key=lambda key: _ORDER.index(key) if key in _ORDER else len(_ORDER)))
        hidden = frozenset(key for key in keys if key not in _STANDARD) if mode == "standard" else frozenset()
        return cls(mode, order, hidden=hidden)

    @classmethod
    def read(cls, mode: str, keys: tuple[str, ...], settings: QSettings | None) -> NavigationProfile:
        """Ignore invalid layouts and append newly introduced pages in their default state."""
        default = cls.default(mode, keys)
        raw = settings.value("navigation/" + default.mode, "") if settings is not None else ""
        if not isinstance(raw, str) or len(raw) > _MAX_JSON:
            return default
        try:
            rows = json.loads(raw)
            if not isinstance(rows, list) or len(rows) > len(keys):
                return default
            layout = {}
            for row in rows:
                if not isinstance(row, list):
                    return default
                key, pinned, hidden = row
                if (key not in keys or key in layout or type(pinned) is not bool or type(hidden) is not bool
                        or hidden and (pinned or key == "folder")):
                    return default
                layout[key] = (pinned, hidden)
        except (ValueError, RecursionError):
            return default
        for key in default.order:
            layout.setdefault(key, (False, key in default.hidden))
        return cls(default.mode, tuple(layout),
                   frozenset(key for key, flags in layout.items() if flags[0]),
                   frozenset(key for key, flags in layout.items() if flags[1]))

    def save(self, settings: QSettings) -> None:
        """Save only stable identifiers and flags."""
        settings.setValue(MODE_KEY, self.mode)
        settings.setValue("navigation/" + self.mode, json.dumps(
            [(key, key in self.pinned, key in self.hidden) for key in self.order]))

    def pages(self) -> tuple[str, ...]:
        """Stable partition into pinned and unpinned pages."""
        return tuple(sorted(self.order, key=lambda key: key not in self.pinned))

    def hidden_pages(self) -> tuple[str, ...]:
        """The pages kept out of the list, in their order."""
        return tuple(key for key in self.order if key in self.hidden)

    def toggle_pin(self, key: str) -> NavigationProfile:
        """Pinning also unhides a page."""
        return replace(self, pinned=self.pinned ^ {key}, hidden=self.hidden - {key})

    def toggle_hidden(self, key: str) -> NavigationProfile:
        """Hiding removes a pin."""
        if key == "folder":
            return self
        return replace(self, hidden=self.hidden ^ {key}, pinned=self.pinned - {key})

    def move(self, key: str, step: int, *, unavailable: frozenset[str] = frozenset()) -> NavigationProfile:
        """Swap with an adjacent visible page of the same kind."""
        group = [item for item in self.order
                 if (item in self.pinned) == (key in self.pinned)
                 and item not in self.hidden and item not in unavailable]
        if key not in group or not 0 <= (dest := group.index(key) + step) < len(group):
            return self
        order = list(self.order)
        i, j = order.index(key), order.index(group[dest])
        order[i], order[j] = order[j], order[i]
        return replace(self, order=tuple(order))
