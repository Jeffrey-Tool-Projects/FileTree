"""Where the filming tools may write: only below this repository."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def inside_repository(path: Path) -> Path:
    """Resolve an output folder from the command line; one outside the repository ends the tool with a message."""
    resolved = os.path.realpath(path)
    base = os.path.realpath(ROOT)
    if not resolved.startswith(base + os.sep):
        raise SystemExit(f"The output folder {str(path)!r} must be inside {base!r}")
    return Path(resolved)
