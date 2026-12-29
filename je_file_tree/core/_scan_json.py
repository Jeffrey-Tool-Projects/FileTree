"""Read the containers of deeply nested saved scans without recursive calls."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

_MAX_CONTAINERS = 2 + 2 * 8192  # document, root, then one children array and one object per folder level
_NONSPACE = re.compile(r"[^ \t\r\n]")
_Container = dict[str, Any] | list[Any]


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.decoder = json.JSONDecoder()

    def peek(self) -> str:
        """Skip JSON whitespace and return the next character, or an empty string at the end."""
        match = _NONSPACE.search(self.text, self.pos)
        self.pos = match.start() if match else len(self.text)
        return self.text[self.pos:self.pos + 1]

    def take(self, token: str) -> bool:
        """Consume the next delimiter if present."""
        if self.peek() != token:
            return False
        self.pos += 1
        return True

    def scalar(self) -> Any:
        """Let the standard decoder handle strings, numbers, booleans and null."""
        value, self.pos = self.decoder.raw_decode(self.text, self.pos)
        return value

    def key(self, parent: _Container) -> str:
        """Read the key and colon before an object value. Array elements need neither."""
        if isinstance(parent, list):
            return ""
        if self.peek() != '"':
            raise json.JSONDecodeError("Expecting property name enclosed in double quotes", self.text, self.pos)
        key = self.scalar()
        if not self.take(":"):
            raise json.JSONDecodeError("Expecting ':' delimiter", self.text, self.pos)
        return key


def decode_nested(text: str, object_hook: Callable[[dict[str, Any]], dict[str, Any]],
                  check: Callable[[], None]) -> Any:
    """Decode one JSON value, keeping each open container and its pending key on a stack."""
    reader = _Reader(text)
    stack: list[tuple[_Container, str]] = []
    while True:
        check()
        first = reader.peek()
        if first in ("{", "["):
            if len(stack) >= _MAX_CONTAINERS:
                raise ValueError("the folders are nested too deeply")
            reader.pos += 1
            parent: _Container = {} if first == "{" else []
            if not reader.take("}" if first == "{" else "]"):
                stack.append((parent, reader.key(parent)))
                continue
            value = object_hook(parent) if isinstance(parent, dict) else parent
        else:
            value = reader.scalar()
        while stack:
            check()
            parent, key = stack.pop()
            if isinstance(parent, list):
                parent.append(value)
            else:
                parent[key] = value
            if reader.take(","):
                stack.append((parent, reader.key(parent)))
                break
            if not reader.take("}" if isinstance(parent, dict) else "]"):
                raise json.JSONDecodeError("Expecting ',' delimiter", text, reader.pos)
            value = object_hook(parent) if isinstance(parent, dict) else parent
        else:
            if reader.peek():
                raise json.JSONDecodeError("Extra data", text, reader.pos)
            return value
