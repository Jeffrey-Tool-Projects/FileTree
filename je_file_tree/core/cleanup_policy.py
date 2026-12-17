"""Validated declarative clean-up settings, separate from scan exclusions."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import PurePath

from je_file_tree.core.cache_retention import CACHE_RULES, PRODUCTS
from je_file_tree.core.cleanup import DETAILS, RULES, Rule
from je_file_tree.core.custom_rules import CustomRule, Guard, check_rules, from_document
from je_file_tree.core.exclusions import Excluded, exclusion_test, is_path
from je_file_tree.core.node import Node

_MAX_AGE = 36500
_MAX_EXCLUSIONS = 1000
_MAX_TEXT = 256_000
_MAX_PATH = 32767
_CUSTOM_VERSION = 2
_APP_VERSION = 3
_FILTER_VERSION = 4
_FIELDS = {1: {"version", "rules", "exclusions"}, _CUSTOM_VERSION: {"version", "rules", "exclusions", "custom"}}
_FIELDS[_APP_VERSION] = _FIELDS[_CUSTOM_VERSION] | {"app_days"}
_FIELDS[_FILTER_VERSION] = _FIELDS[_APP_VERSION] | {"filters"}
_MAX_EXTENSIONS = 200
_MAX_EXTENSION = 32
_MAX_KEEP = 1000
_MAX_SIZE = 1 << 60


@dataclass(frozen=True, slots=True)
class SuggestionFilter:
    """Narrow what every rule suggests: ignored file extensions, a size floor and the newest entries kept.

    An ignored extension protects the file wherever it is: a suggested folder that holds one at any depth
    is dropped, for every rule (built-in, cache retention or user-written) and every incremental update.
    ``keep_newest`` keeps that many of each rule's most recently modified entries out of the list
    (for example the latest installer or the latest cache generation). Filters only ever remove
    suggestions; they never add one or weaken a rule's risk.
    """

    ignore_extensions: tuple[str, ...] = ()
    min_size: int = 0
    keep_newest: int = 0

    def __post_init__(self) -> None:
        if (len(self.ignore_extensions) > _MAX_EXTENSIONS or type(self.min_size) is not int
                or type(self.keep_newest) is not int or not 0 <= self.min_size <= _MAX_SIZE
                or not 0 <= self.keep_newest <= _MAX_KEEP):
            raise ValueError("invalid suggestion filter")
        for extension in self.ignore_extensions:
            if (not isinstance(extension, str) or not extension.startswith(".") or len(extension) > _MAX_EXTENSION
                    or any(mark in extension for mark in ("/", "\\", "\0", "*", "?"))
                    or extension != extension.casefold()):
                raise ValueError("invalid extension")

    @property
    def active(self) -> bool:
        """Whether this filter can remove anything."""
        return bool(self.ignore_extensions or self.min_size or self.keep_newest)

    def apply(self, found: dict[str, list[Node]]) -> dict[str, list[Node]]:
        """``found`` without ignored, too small and the newest kept entries; empty rules are dropped."""
        if not self.active:
            return found
        ignored = frozenset(self.ignore_extensions)
        result: dict[str, list[Node]] = {}
        for key, nodes in found.items():
            kept = [node for node in nodes if node.size >= self.min_size and not _holds(node, ignored)]
            if self.keep_newest and kept:
                newest = set(sorted(kept, key=lambda node: -node.modified)[:self.keep_newest])
                kept = [node for node in kept if node not in newest]
            if kept:
                result[key] = kept
        return result

    def document(self) -> dict[str, object]:
        """The JSON form stored in a policy document."""
        return {"ignore_extensions": list(self.ignore_extensions), "min_size": self.min_size,
                "keep_newest": self.keep_newest}


def _holds(node: Node, ignored: frozenset[str]) -> bool:
    """Whether ``node`` is, or holds at any depth, a file with an ignored extension (no recursion).

    A folder that contains one is dropped whole: checking the folder would remove the protected file too.
    """
    if not ignored:
        return False
    if not node.is_dir:
        return os.path.splitext(node.name)[1].casefold() in ignored
    folders = [node]
    while folders:
        folder = folders.pop()
        for child in folder.children:
            if child.is_dir:
                folders.append(child)
            elif os.path.splitext(child.name)[1].casefold() in ignored:
                return True
    return False


def _filter_from(value: object) -> SuggestionFilter:
    if not isinstance(value, dict) or set(value) != {"ignore_extensions", "min_size", "keep_newest"}:
        raise ValueError("invalid suggestion filter")
    extensions = value["ignore_extensions"]
    if not isinstance(extensions, list):
        raise ValueError("invalid extension list")
    return SuggestionFilter(tuple(extensions), value["min_size"], value["keep_newest"])


@dataclass(frozen=True, slots=True)
class RuleSetting:
    """One supported rule's enabled state and minimum age in whole days."""

    key: str
    enabled: bool
    minimum_age: int


@dataclass(frozen=True, slots=True)
class CleanupPolicy:
    """Built-in rules with validated overrides, plus user-written rules as data; nothing executable."""

    overrides: tuple[RuleSetting, ...] = ()
    exclusions: tuple[str, ...] = ()
    custom: tuple[CustomRule, ...] = ()
    app_days: tuple[tuple[str, int], ...] = ()
    filters: SuggestionFilter = field(default_factory=SuggestionFilter)
    _excluded: Excluded | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        keys: set[str] = set()
        for setting in self.overrides:
            if (not isinstance(setting, RuleSetting) or setting.key not in DETAILS or setting.key in keys
                    or type(setting.enabled) is not bool or type(setting.minimum_age) is not int
                    or not 0 <= setting.minimum_age <= _MAX_AGE):
                raise ValueError("invalid rule setting")
            keys.add(setting.key)
        if len(self.exclusions) > _MAX_EXCLUSIONS:
            raise ValueError("too many exclusions")
        for path in self.exclusions:
            if not isinstance(path, str) or not path.strip() or "\0" in path or len(path) > _MAX_PATH:
                raise ValueError("invalid exclusion")
            if is_path(path) and not os.path.isabs(path):
                raise ValueError("exclusion paths must be absolute")
        products = set()
        for name, days in self.app_days:
            if name not in PRODUCTS or name in products or type(days) is not int or not 0 <= days <= _MAX_AGE:
                raise ValueError("invalid application retention")
            products.add(name)
        check_rules(self.custom)
        if not isinstance(self.filters, SuggestionFilter):
            raise ValueError("invalid suggestion filter")
        object.__setattr__(self, "_excluded", exclusion_test(self.exclusions))

    def setting(self, key: str) -> RuleSetting:
        """The override or the current built-in default."""
        return next((setting for setting in self.overrides if setting.key == key),
                    RuleSetting(key, True, int(DETAILS[key].minimum_age)))

    def rules(self) -> tuple[Rule, ...]:
        """Built-in recognizers with effective ages; risk/evidence cannot be weakened by settings."""
        return tuple(replace(rule, details=replace(rule.details, minimum_age=self.setting(rule.key).minimum_age,
                                                  app_days=self.app_days if rule.key in CACHE_RULES else ()))
                     for rule in RULES if self.setting(rule.key).enabled) + tuple(rule.rule() for rule in self.custom)

    def guard(self) -> Guard | None:
        """What keeps user-written rules away from protected places; needed only when there are any."""
        return Guard() if self.custom else None

    def built_in(self) -> CleanupPolicy:
        """This policy without user-written rules, which background scans never use."""
        return replace(self, custom=()) if self.custom else self

    def excludes(self, node: Node) -> bool:
        """Whether this name or exact path must never be proposed, including its descendants."""
        if self._excluded is None or not (path := node.path):
            return False
        if node.parent is not None and node.parent.name:
            return self._excluded(node.name, path)
        # Source roots store the absolute path in node.name, even under a virtual root.
        source = PurePath(path)
        return self._excluded(source.name, path) or any(
            self._excluded(parent.name, str(parent)) for parent in source.parents)

    def dumps(self) -> str:
        """Validated JSON suitable for QSettings or an exported policy file."""
        rules = {setting.key: {"enabled": setting.enabled, "days": setting.minimum_age} for setting in self.overrides}
        value: dict[str, object] = {"version": 1, "rules": rules, "exclusions": list(self.exclusions)}
        if self.custom or self.app_days or self.filters.active:  # version 1 stays readable by earlier releases
            value |= {"version": _CUSTOM_VERSION, "custom": [rule.document() for rule in self.custom]}
        if self.app_days or self.filters.active:
            value |= {"version": _APP_VERSION, "app_days": dict(self.app_days)}
        if self.filters.active:  # earlier versions stay readable by earlier releases
            value |= {"version": _FILTER_VERSION, "filters": self.filters.document()}
        return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def load_policy(text: str) -> CleanupPolicy:
    """Strictly load a bounded policy document; invalid/unknown settings raise ValueError."""
    if not isinstance(text, str) or len(text) > _MAX_TEXT:
        raise ValueError("policy is too large")
    try:
        value = json.loads(text, object_pairs_hook=_unique_object)
    except RecursionError as error:
        raise ValueError("policy nesting is too deep") from error
    if (not isinstance(value, dict) or type(value.get("version")) is not int
            or set(value) != _FIELDS.get(value["version"])
            or not isinstance(value["rules"], dict) or not isinstance(value["exclusions"], list)):
        raise ValueError("invalid policy document")
    settings = []
    for key, setting in value["rules"].items():
        if not isinstance(setting, dict) or set(setting) != {"enabled", "days"}:
            raise ValueError("invalid rule fields")
        settings.append(RuleSetting(key, setting["enabled"], setting["days"]))
    custom = value.get("custom", [])
    if not isinstance(custom, list):
        raise ValueError("invalid custom rules")
    days = value.get("app_days", {})
    if not isinstance(days, dict):
        raise ValueError("invalid application retention")
    filters = _filter_from(value["filters"]) if "filters" in value else SuggestionFilter()
    return CleanupPolicy(tuple(settings), tuple(value["exclusions"]), tuple(map(from_document, custom)),
                         tuple(days.items()), filters)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate policy keys")
    return result
