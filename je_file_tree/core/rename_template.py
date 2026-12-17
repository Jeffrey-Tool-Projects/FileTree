"""File name templates for batch renames: literal tokens, an optional regex replacement, nothing executable.

Tokens: ``{name}`` ``{stem}`` ``{ext}`` ``{n}`` (``{n:3}`` pads to three digits), ``{date}`` (YYYY-MM-DD),
``{time}`` (HHMMSS), ``{year}`` ``{month}`` ``{day}`` from the recorded modification time, ``{parent}``
(the folder name), and media facts ``{width}`` ``{height}`` ``{camera}`` ``{taken}`` ``{artist}``
``{title}`` ``{album}``. Media facts come from a caller-supplied ``facts`` function (read on the preview worker);
a token whose value is unknown makes that entry an error instead of producing a misleading name.
``find``/``replace`` rewrite the stem first with a bounded regular expression (``name_regex``); the
replacement is literal text, so no group reference or code is ever evaluated.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath

from je_file_tree.core.name_regex import name_regex
from je_file_tree.core.node import Node

_TOKEN = re.compile(r"\{(name|stem|ext|parent|date|time|year|month|day|width|height|camera|taken|artist|title|album"
                    r"|n(?::([1-9]))?)\}")
MEDIA_TOKENS = frozenset({"width", "height", "camera", "taken", "artist", "title", "album"})
_LIMIT = 255
_UNSAFE = re.compile(r'[\\/:*?"<>|\0-\x1f]')

Facts = Callable[[Node], Mapping[str, str]]


@dataclass(frozen=True, slots=True)
class RenameTemplate:
    """A validated pattern plus an optional find/replace on the stem."""

    pattern: str
    find: str = ""
    replace: str = ""
    facts: Facts | None = None

    def __post_init__(self) -> None:
        if not self.pattern or len(self.pattern) > _LIMIT or any(char in _TOKEN.sub("", self.pattern) for char in "{}"):
            raise ValueError("Unsupported filename token")
        if len(self.replace) > _LIMIT or _UNSAFE.search(self.replace):
            raise ValueError("Replacement must be plain filename text")
        if self.find:
            name_regex(self.find)  # raises NameRegexError (a ValueError) for unsafe or invalid expressions

    @property
    def needs_facts(self) -> bool:
        """Whether rendering reads media facts."""
        return any(match[1] in MEDIA_TOKENS for match in _TOKEN.finditer(self.pattern))

    def render(self, node: Node, number: int) -> str:
        """The new name of ``node`` as entry ``number`` (1-based); ValueError when a value is unknown."""
        stem, ext = PurePath(node.name).stem, PurePath(node.name).suffix
        if self.find:
            stem = name_regex(self.find).sub(lambda _match: self.replace, stem)
        facts = self.facts(node) if self.needs_facts and self.facts is not None else {}
        stamp = _stamp(node) if any(match[1] in ("date", "time", "year", "month", "day")
                                    for match in _TOKEN.finditer(self.pattern)) else None

        def value(match: re.Match[str]) -> str:
            field = match[1]
            if field == "n" or field.startswith("n:"):  # never "name"
                return str(number).zfill(int(match[2] or 0))
            if field in MEDIA_TOKENS:
                text = _clean(facts.get(field, ""))
                if not text:
                    raise ValueError(f"Unknown {{{field}}} for {node.name}")
                return text
            if field == "parent":
                return _parent_name(node)
            simple = {"name": stem + ext, "stem": stem, "ext": ext}
            if field in simple:
                return simple[field]
            return stamp.strftime({"date": "%Y-%m-%d", "time": "%H%M%S", "year": "%Y", "month": "%m",
                                   "day": "%d"}[field])

        return _TOKEN.sub(value, self.pattern)


def _parent_name(node: Node) -> str:
    """The containing folder's own name; a scan root stores its whole path, so only its last part counts."""
    parent = node.parent
    path = parent.path if parent is not None else None
    name = PurePath(path).name if path else ""
    if not name:
        raise ValueError(f"No folder name above {node.name}")
    return name


def _stamp(node: Node) -> datetime:
    if node.modified <= 0:
        raise ValueError("Missing modification date")
    try:
        return datetime.fromtimestamp(node.modified)
    except (OverflowError, OSError, ValueError) as error:
        raise ValueError("Invalid modification date") from error


def _clean(text: str) -> str:
    """A media value as filename text: separators and control characters become spaces."""
    return " ".join(_UNSAFE.sub(" ", text).split())[:64]
