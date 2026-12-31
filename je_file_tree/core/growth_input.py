"""Read the same line-oriented limits in the comparison dialog and in an automated build."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path
import re
import threading

from je_file_tree.core.compare import SavedScanError, _check, folder_key, read_selected_text, select_scan_input
from je_file_tree.core.export import ReportInput
from je_file_tree.core.growth import GrowthRule
from je_file_tree.core.node import PACE_EVERY
from je_file_tree.core.pacing import give_way, paced_entries
from je_file_tree.core.size_input import binary_size

MAX_LIMIT_BYTES = 8 << 20
# Splitting a whole 8 MiB file of short rules before reporting an invalid first line
# used 104 MiB of temporary memory. Splitting 8K characters at a time used 122 KiB.
_GROUP_CHARS = 8192
_LINE_END = re.compile(r"\r\n?|\n")
_PROBLEMS = {
    "invalid": "expected SIZE or a relative FOLDER=SIZE",
    "duplicate": "each folder may have only one growth limit",
    "scope": "combined scans only accept a total growth limit",
}


class GrowthInputError(ValueError):
    """Identify the first bad line without echoing a private path or an entire policy."""

    def __init__(self, line: int, reason: str) -> None:
        self.line, self.reason = line, reason
        super().__init__(f"line {line}: {_PROBLEMS[reason]}")


class GrowthFileError(OSError):
    """A selected file is unsuitable or changed while being read."""


def _checkpoint(cancel: threading.Event | None) -> None:
    _check(cancel)
    give_way()
    _check(cancel)


def _existing_paths(existing: Iterable[GrowthRule], cancel: threading.Event | None) -> set[str]:
    paths = set()
    for i, rule in enumerate(existing):
        if i and i % PACE_EVERY == 0:
            _checkpoint(cancel)
        paths.add(folder_key(rule.path))
    _check(cancel)
    return paths


def _lines(text: str, cancel: threading.Event | None) -> Iterator[tuple[int, str]]:
    """Finish a whole line at each boundary. Only CR, LF and CRLF start a new rule."""
    start = 1 if text.startswith("\ufeff") else 0
    line = 1
    while start < len(text):
        match = _LINE_END.search(text, start + _GROUP_CHARS)
        end = match.end() if match else len(text)
        group = text[start:end].replace("\r\n", "\n").replace("\r", "\n")
        breaks = group.count("\n")
        if breaks < len(group):
            lines = group.removesuffix("\n").split("\n")
            yield from enumerate(paced_entries(lines, cancel), line)
        line += breaks
        start = end
        if start < len(text):
            _checkpoint(cancel)


def parse_limits(text: str, *, combined: bool = False, existing: Iterable[GrowthRule] = (),
                 cancel: threading.Event | None = None) -> list[GrowthRule]:
    """Parse nonblank lines in order. Only the last equals sign separates the path from its size."""
    _check(cancel)
    paths = _existing_paths(existing, cancel)
    rules: list[GrowthRule] = []
    for line, entry in _lines(text, cancel):
        # A second BOM or a Qt paragraph separator could silently change the path in the editor.
        if (line == 1 and entry.startswith("\ufeff")) or "\u2028" in entry or "\u2029" in entry:
            raise GrowthInputError(line, "invalid")
        if not entry.strip():
            continue
        path, separator, size = entry.rpartition("=")
        if combined and separator:
            raise GrowthInputError(line, "scope")
        try:
            if separator and not path:
                raise ValueError
            rule = GrowthRule(path, binary_size(size), line=line)
        except ValueError as error:
            raise GrowthInputError(line, "invalid") from error
        key = folder_key(rule.path)
        if key in paths:
            raise GrowthInputError(line, "duplicate")
        paths.add(key)
        rules.append(rule)
    _check(cancel)
    return rules


def read_limits(file: str | Path, *, input_root: Path | None = None,
                cancel: threading.Event | None = None) -> tuple[str, ReportInput]:
    """Read a regular limits file and retain its identity through report publication."""
    _check(cancel)
    try:
        selected = select_scan_input(file, input_root=input_root, max_bytes=MAX_LIMIT_BYTES)
        return read_selected_text(Path(file), selected, max_bytes=MAX_LIMIT_BYTES, cancel=cancel)
    except SavedScanError as error:
        raise GrowthFileError(f"Cannot read growth limits: {error}") from error
    except UnicodeDecodeError as error:
        raise ValueError("Growth limits must use UTF-8") from error
