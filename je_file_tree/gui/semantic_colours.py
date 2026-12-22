"""Named colours for meaning (danger, folders, drives, places, tools), one place instead of literals in modules.

Each one is a graphical colour (icons, tile tints, chart marks), so it keeps 3:1 against the light, dark and
high-contrast cards (WCAG 2.2 non-text contrast; ``test/test_semantic_colours.py``). The folder yellow used to
be ``#e3a21a``, 2.22:1 on the light card; ``#b8860b`` keeps the hue at 3.25:1 (2026-12-20). Palettes that
encode data (chart, age, change, advice and size-band ramps) stay in their own modules.
"""

from __future__ import annotations

DANGER = "#d13438"  # full disks, unreadable entries, warnings
FOLDER = "#b8860b"  # a file manager's folder yellow
DRIVE = "#3b82c4"  # drives, models and programs
NEUTRAL = "#8c8c8c"  # an unknown category or the rest of a chart
CHANGE_UP, CHANGE_DOWN = "#d55e00", "#5b95c9"  # growth and shrinkage (also stale branches and AI review)
GIT = "#f05133"
REVIEW = "#338e8b"  # waiting for review
USERS = "#8e6cc8"
CLEANUP, LARGEST, DUPLICATES, MEDIA = "#16866c", "#347ec5", "#9464cd", "#c57931"  # home tools
DESKTOP, DOWNLOADS = "#1f9bb4", "#2e9d55"  # home places
BAR_FOLDER, BAR_REST = "#5b8def", "#8f8f8f"  # bar chart: folders, and the files gathered as one bar
OUTLINE_LIGHT, OUTLINE_DARK = "#ffffff", "#000000"  # the two-tone outline of a selected chart mark

GRAPHICAL = {name: value for name, value in globals().items() if name.isupper() and not name.startswith("OUTLINE")}
