"""Bounded Boolean expressions over typed search terms. Missing evidence stays unknown."""

from __future__ import annotations

from collections.abc import Callable
import re

from je_file_tree.core.node import Node

Test = Callable[[Node], bool | None]
Predicate = Callable[[str, str], Test]
_FIELDS = "name|size|alloc|ext|modified|width|duration|duplicate|cleanup|cache|empty|longpath|namelen|pathlen"
_FIELD = re.compile(rf"(?:{_FIELDS}):", re.I)
_TOKEN = re.compile(r'([a-z]+):("(?:[^"]|"")*"|[^\s()"]+)|(\(|\)|(?:NOT|AND|OR)\b)', re.I)
_OPERATOR = re.compile(r"(?<!\S)(?:AND|OR|NOT)(?=\s|\(|$)", re.I)
_MAX_DEPTH = 12
_MAX_TOKENS = 128
MAX_TERMS = 32


class TermError(ValueError):
    """An invalid condition cannot silently turn into an unrestricted search."""


def is_expression(text: str) -> bool:
    """Leave ordinary names and legacy free text followed by filters untouched."""
    text = text.lstrip()
    if text.startswith("(") or re.match(rf"NOT\s*(?:\(|NOT\b|(?:{_FIELDS}):)", text, re.I):
        return bool(re.search(rf"(?<!\w)(?:{_FIELDS}):", text, re.I))
    return bool(_FIELD.match(text) and (text.lower().startswith("name:") or _OPERATOR.search(text)
                                        or re.search(r"(?:^|\s)name:|[()]", text, re.I)))


def tokens(text: str) -> list[tuple[str, str]]:
    """Read complete tokens, with double quotes for names containing spaces or operators."""
    result = []
    start = count = 0
    while start < len(text):
        if text[start].isspace():
            start += 1
            continue
        match = _TOKEN.match(text, start)
        if not match or len(result) >= _MAX_TOKENS:
            raise TermError("expression")
        field, value, op = match.groups()
        if op:
            result.append((op.upper(), ""))
        else:
            count += 1
            if count > MAX_TERMS or not _FIELD.match(match[0]):
                raise TermError("field")
            if value.startswith('"'):
                if field.lower() != "name":
                    raise TermError(field)
                value = value[1:-1].replace('""', '"')
            result.append((field.lower(), value))
        start = match.end()
        if start < len(text) and not (text[start].isspace() or text[start] in "()" or op in ("(", ")")):
            raise TermError("separator")
    return result


def combine(base: str, clause: str, join: str = "AND") -> str:
    """Apply the new condition to the whole query, preserving quoted and nested operators."""
    if not base:
        return clause
    if join == "AND":
        depth = 0
        for kind, _ in tokens(base):
            if kind == "OR" and depth == 0:
                base = f"({base})"
                break
            depth += (kind == "(") - (kind == ")")
    return f"{base} {join} {clause}"


def _both(left: Test, right: Test) -> Test:
    def check(node: Node) -> bool | None:
        a = left(node)
        if a is False:
            return False
        b = right(node)
        return b if a or b is False else None
    return check


def _either(left: Test, right: Test) -> Test:
    def check(node: Node) -> bool | None:
        a = left(node)
        if a:
            return True
        b = right(node)
        return b if a is False or b else None
    return check


class Expression:
    """Compile NOT before AND (including adjacent conditions), then OR."""

    def __init__(self, text: str, predicate: Predicate):
        self.items = tokens(text)
        self.predicate = predicate
        self.position = 0

    def compile(self) -> Test:
        result = self._union(0)
        if self.position != len(self.items):
            raise TermError("unexpected close")
        return result

    def _take(self, op: str) -> bool:
        if self.position < len(self.items) and self.items[self.position][0] == op:
            self.position += 1
            return True
        return False

    def _union(self, depth: int) -> Test:
        result = self._intersection(depth)
        while self._take("OR"):
            result = _either(result, self._intersection(depth))
        return result

    def _intersection(self, depth: int) -> Test:
        result = self._operand(depth)
        while self.position < len(self.items) and self.items[self.position][0] not in ("OR", ")"):
            self._take("AND")
            result = _both(result, self._operand(depth))
        return result

    def _operand(self, depth: int) -> Test:
        if depth > _MAX_DEPTH or self.position >= len(self.items):
            raise TermError("operand")
        if self._take("NOT"):
            test = self._operand(depth + 1)
            return lambda node: None if (value := test(node)) is None else not value
        if self._take("("):
            result = self._union(depth + 1)
            if not self._take(")"):
                raise TermError("missing close")
            return result
        field, value = self.items[self.position]
        if not value:
            raise TermError("operand")
        self.position += 1
        return self.predicate(field, value)
