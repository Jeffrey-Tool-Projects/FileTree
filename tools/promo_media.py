"""The promo files that stay out of Git: every video, and the offline player with two of them inside.

``.gitignore`` names the same files. The videos are published as files of a GitHub release, which the website and
the READMEs link to. ``docs/testing.md`` lists the tools that make them and the commands that fetch them.
"""

from __future__ import annotations

from pathlib import Path

PLAYER = "播放影片.html"
# The GitHub release that holds the videos. It is not a program release and must never be marked latest.
RELEASE = "promo-videos"


def kept_local(path: Path) -> bool:
    """Whether Git ignores this promo file, so a fresh copy of the repository does not have it."""
    return path.suffix == ".mp4" or path.name == PLAYER
