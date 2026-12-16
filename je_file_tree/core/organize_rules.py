"""Organize templates: ordered rules that send matching files to a folder, grouped by date or type.

A rule matches a file by any combination of type groups, extensions, a minimum size and a minimum age;
the first matching rule wins and files no rule matches stay where they are. Each rule's files become one
``prepare_namespace`` move preview into that rule's folder (optionally grouped by year, month,
extension or type), so every safety check of a reviewed move applies unchanged: nothing moves until the
user confirms the combined preview, links and protected places are refused, and collisions are skipped
or renamed as chosen. Templates are plain JSON data with a version and strict validation.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from je_file_tree.core.analysis import extension_of
from je_file_tree.core.namespace_moves import MAX_ITEMS, NamespacePlan, prepare_namespace
from je_file_tree.core.node import Node, outermost
from je_file_tree.core.type_groups import TYPE_GROUPS, type_group

_GROUPS = ("", "year", "month", "extension", "type")
_VERSION = 1
_MAX_RULES = 50
_MAX_TEXT = 64_000
_DAY = 86400.0


@dataclass(frozen=True, slots=True)
class OrganizeRule:
    """Conditions (all must hold; empty ones are ignored) and where matching files go."""

    name: str
    directory: str
    group_by: str = ""
    types: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ()
    min_size: int = 0
    older_days: int = 0

    def __post_init__(self) -> None:
        if (not self.name.strip() or len(self.name) > 80 or not os.path.isabs(self.directory)  # noqa: PLR2004
                or self.group_by not in _GROUPS or any(kind not in TYPE_GROUPS for kind in self.types)
                or any(not ext.startswith(".") or ext != ext.casefold() or len(ext) > 32  # noqa: PLR2004
                       for ext in self.extensions)
                or type(self.min_size) is not int or type(self.older_days) is not int
                or self.min_size < 0 or not 0 <= self.older_days <= 36500):  # noqa: PLR2004
            raise ValueError(f"Invalid organize rule {self.name!r}")

    def matches(self, node: Node, now: float) -> bool:
        """Whether a regular file meets every condition this rule sets."""
        if node.is_dir or node.is_link or node.error:
            return False
        return ((not self.types or type_group(node) in self.types)
                and (not self.extensions or extension_of(node.name) in self.extensions)
                and node.size >= self.min_size
                and (not self.older_days or 0 < node.modified <= now - self.older_days * _DAY))


@dataclass(frozen=True, slots=True)
class OrganizeTemplate:
    """A named, ordered rule list; the first matching rule wins."""

    name: str
    rules: tuple[OrganizeRule, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.name.strip() or len(self.rules) > _MAX_RULES:
            raise ValueError("Invalid organize template")

    def assign(self, nodes: Sequence[Node], now: float | None = None) -> list[tuple[OrganizeRule, list[Node]]]:
        """Each rule with the selected files it takes, in rule order; unmatched files are left out."""
        now = time.time() if now is None else now
        taken: dict[int, list[Node]] = {}
        for node in nodes:
            for index, rule in enumerate(self.rules):
                if rule.matches(node, now):
                    taken.setdefault(index, []).append(node)
                    break
        return [(self.rules[index], files) for index, files in sorted(taken.items())]

    def dumps(self) -> str:
        """Versioned JSON for saving or sharing."""
        return json.dumps({"version": _VERSION, "name": self.name, "rules": [
            {"name": rule.name, "directory": rule.directory, "group_by": rule.group_by, "types": list(rule.types),
             "extensions": list(rule.extensions), "min_size": rule.min_size, "older_days": rule.older_days}
            for rule in self.rules]}, ensure_ascii=False, indent=1)


def load_template(text: str) -> OrganizeTemplate:
    """Strictly read a saved template; anything unexpected raises ValueError."""
    if not isinstance(text, str) or len(text) > _MAX_TEXT:
        raise ValueError("Template is too large")
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != {"version", "name", "rules"} or value["version"] != _VERSION:
        raise ValueError("Unsupported organize template")
    if not isinstance(value["rules"], list) or not isinstance(value["name"], str):
        raise ValueError("Invalid organize template")
    fields = {"name", "directory", "group_by", "types", "extensions", "min_size", "older_days"}
    rules = []
    for row in value["rules"]:
        if not isinstance(row, dict) or set(row) != fields or not all(
                isinstance(row[key], list) for key in ("types", "extensions")):
            raise ValueError("Invalid organize rule")
        rules.append(OrganizeRule(row["name"], row["directory"], row["group_by"], tuple(row["types"]),
                                  tuple(row["extensions"]), row["min_size"], row["older_days"]))
    return OrganizeTemplate(value["name"], tuple(rules))


def prepare_organize(root: Node, nodes: Sequence[Node], template: OrganizeTemplate, *, collision: str = "skip",
                     cancel: threading.Event | None = None) -> NamespacePlan | None:
    """One combined, read-only move preview for every rule's files; None when cancelled."""
    files = [node for node in outermost(nodes) if not node.is_dir]
    if not files or len(files) > MAX_ITEMS:
        raise ValueError("Review 1–1000 selected files")
    items = []
    places = ()
    for rule, matched in template.assign(files):
        if cancel is not None and cancel.is_set():
            return None
        plan = prepare_namespace(root, matched, directory=rule.directory, collision=collision,
                                 group_by=rule.group_by, cancel=cancel)
        if plan is None:
            return None
        places = plan.places
        items.extend(plan.items)
    return NamespacePlan(root, tuple(items), places)
