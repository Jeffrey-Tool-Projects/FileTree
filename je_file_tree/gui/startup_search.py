"""Open a local folder and prepare the Search tab without starting a content search."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass

from je_file_tree.core.text_encoding import content_encoding
from je_file_tree.gui.content_search import CONTENT_TEXT_LIMIT
from je_file_tree.gui.elevation import RELAUNCHED
from je_file_tree.gui.scan_overview import local_argument
from je_file_tree.gui.search_builder import fits_query

_OPEN = "--open-search"
_OPTIONS = {"--name", "--contains", "--encoding"}
_SEARCH_FLAGS = _OPTIONS | {_OPEN}
_FIRST_OPTION = 2
_GENERAL = {"--portable", RELAUNCHED}
_NAME_LIMIT = 32767  # QLineEdit's default maximum, in UTF-16 units.


@dataclass(frozen=True, slots=True)
class SearchLaunch:
    """A single scan and its editable query. The text is never a request to read files automatically."""

    folder: str
    name: str = ""
    text: str = ""
    encoding: str = "auto"

    def arguments(self, original: Sequence[str]) -> list[str]:
        """Keep the exact folder even when an elevated Python copy has a different working directory."""
        result = [arg for arg in original if arg in _GENERAL]
        result.extend((_OPEN, self.folder))
        if self.name:
            result.append("--name=" + self.name)
        if self.text:
            result.extend(("--contains=" + self.text, "--encoding=" + self.encoding))
        return result


def _fields(words: Sequence[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    remaining = iter(words)
    for word in remaining:
        option, separator, value = word.partition("=")
        if option not in _OPTIONS or option in values:
            raise ValueError("Unknown or duplicate search option")
        if not separator:
            value = next(remaining, "")
            if value.startswith("--"):
                raise ValueError("Expected a search value")
        if not value or any(char in value for char in "\0\r\n\u2028\u2029"):
            raise ValueError("Expected a single line")
        values[option] = value
    return values


def startup_search(arguments: Sequence[str]) -> SearchLaunch | None:
    """Validate the request before scanning. Never reinterpret query text as a folder."""
    words = [arg for arg in arguments if arg not in _GENERAL]
    if not any(arg.partition("=")[0] in _SEARCH_FLAGS for arg in words):
        return None
    if len(words) < _FIRST_OPTION or words[0] != _OPEN:
        raise ValueError("Expected --open-search and one folder")
    name = words[1]
    if not name.strip() or name != name.strip().strip('"') or "\r" in name or "\n" in name:
        raise ValueError("Expected a local folder")
    folder = local_argument(os.path.expanduser(name))
    if folder is None:
        raise ValueError("Expected a local folder")
    values = _fields(words[_FIRST_OPTION:])
    pattern, text = values.get("--name", ""), values.get("--contains", "")
    if (pattern and not pattern.strip()) or ("--encoding" in values and not text):
        raise ValueError("Expected a search pattern or text for the chosen encoding")
    if not fits_query(pattern, _NAME_LIMIT) or not fits_query(text, CONTENT_TEXT_LIMIT):
        raise ValueError("Search value would be truncated")
    return SearchLaunch(folder, pattern, text, content_encoding(values.get("--encoding", "auto")))
