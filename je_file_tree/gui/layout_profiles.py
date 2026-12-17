"""Stable UI identifiers only. Layouts never contain roots, policies or permissions."""

from __future__ import annotations

import json

from je_file_tree.gui.navigation_profile import MODES

PAGES = ("folder", "chart", "largest", "search", "cleanup", "types", "age", "changes", "problems", "users",
         "programs", "ai", "git", "home", "tasks", "history", "media", "review")
# Navigation entries that open a tool rather than a result page: duplicates switch to their clean-up
# sub-page. Their keys share the navigation profile with the pages (tasks, history, media and the review
# queue are pages; the media page holds the scan while it is open, and the review page opens the modal
# review and confirmation that every Recycle Bin move goes through).
LAUNCHERS = ("duplicates",)
HOME = ("welcome_drives", "welcome_places", "welcome_recent", "dash_growth", "dash_review")
TOOLS = ("media_distribution", "problem_files", "projects", "dev_tools", "virtual_disks", "special_files",
         "cleanup_policy", "tasks", "file_times", "history", "disks")
DENSITIES = ("compact", "standard", "roomy")
LIMIT = 12
MAX_ROWS = 4096
MAX_LIBRARY = 250000
MAX_NAME = 48
KEYS = ("theme", "accent", "text_size", "chart_palette", "table_density", "interface_mode", "home_sections",
        "quick_tools", *("navigation/" + mode for mode in MODES))


def valid_rows(raw: object, keys: tuple[str, ...]) -> bool:  # noqa: PLR0911 - reject malformed input early
    if not isinstance(raw, str) or len(raw) > MAX_ROWS:
        return False
    if not raw:
        return True
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    if not isinstance(rows, list) or len(rows) > len(keys):
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, list) or len(row) != (3 if keys == PAGES else 2):
            return False
        key, *flags = row
        if key not in keys or key in seen or any(type(flag) is not bool for flag in flags):
            return False
        if keys == PAGES and flags[1] and (flags[0] or key == "folder"):
            return False
        seen.add(key)
    return True


def tools(raw: object, mode: str) -> list[tuple[str, bool]]:
    if raw and valid_rows(raw, TOOLS):
        rows = dict(json.loads(raw))
        return [(key, rows.get(key, False)) for key in dict.fromkeys((*rows, *TOOLS))]
    visible = {"simple": 1, "standard": 6, "advanced": len(TOOLS)}[mode]
    return [(key, index < visible) for index, key in enumerate(TOOLS)]


def valid_name(name: str) -> bool:
    return 0 < len(name) <= MAX_NAME and name.strip() == name and name.isprintable()
