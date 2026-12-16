"""Bounded opt-in background schedules and capacity warnings, without source operations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, fields
import hashlib
import json
import math
import os
import re

from je_file_tree.core.automation import Automation
from je_file_tree.core.cleanup_policy import CleanupPolicy, load_policy

MAX_ROOTS = 32
MAX_VOLUMES = 256
MAX_CONFIG_BYTES = 65536
MAX_ATTEMPT_BYTES = 131072
_MAX_ROOT_LENGTH = 1024
_MAX_HOURS = 720
MAX_THRESHOLD = 50
_AUTOMATION_VERSION = 2
_PLAN_VERSION = 3
_PRIORITY_VERSION = 4
_REPORT_VERSION = 5
REPORT_TEMPLATES = ("full", "growth", "cleanup")
PRIORITIES = ("high", "normal", "low")
MAX_ADDITIONAL = 7
MAX_NAME = 64
_LEGACY_FIELDS = {"cadence", "minute", "day", "idle_minutes", "defer_battery",
                  "cleanup_mib", "budget_alerts", "reports"}
_MAX_EPOCH = 253402300799  # 9999-12-31 23:59:59 UTC; never overflow a displayed timestamp.
_FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
_ATTEMPT_STATES = frozenset({"claimed", "complete", "failed", "canceled"})


def _root(path: str) -> str:
    if (not isinstance(path, str) or not path or len(path) > _MAX_ROOT_LENGTH
            or any(character in path for character in ("\0", "\r", "\n")) or not os.path.isabs(path)):
        raise ValueError("Background roots must be bounded literal absolute paths")
    return os.path.normcase(os.path.normpath(path))


def _epoch(value: float) -> None:
    if (isinstance(value, bool) or not isinstance(value, (float, int)) or value < 0
            or value > _MAX_EPOCH or not math.isfinite(value)):
        raise ValueError("Invalid background schedule timestamp")


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate background configuration keys")
    return result


@dataclass(frozen=True, slots=True)
class MonitorConfig:
    """Default-off monitoring; scheduled scans use only explicitly chosen roots, never clean up."""

    enabled: bool = False
    threshold: int = 10
    interval_hours: int = 24
    roots: tuple[str, ...] = ()
    automation: Automation = Automation()
    name: str = ""
    policy: CleanupPolicy | None = None
    schedules: tuple[MonitorConfig, ...] = ()
    remember_notices: bool = False
    priority: str = "normal"
    report_template: str = "full"

    def __post_init__(self) -> None:
        if (type(self.enabled) is not bool or type(self.threshold) is not int
                or not 1 <= self.threshold <= MAX_THRESHOLD or type(self.interval_hours) is not int
                or not 1 <= self.interval_hours <= _MAX_HOURS):
            raise ValueError("Invalid background monitoring options")
        if self.report_template not in REPORT_TEMPLATES:
            raise ValueError("Invalid schedule report template")
        if self.priority not in PRIORITIES:
            raise ValueError("Invalid schedule priority")
        if not isinstance(self.automation, Automation):
            raise ValueError("Invalid schedule metadata")
        if not isinstance(self.roots, tuple) or len(self.roots) > MAX_ROOTS:
            raise ValueError("Background monitoring supports at most 32 selected roots")
        normalized = [_root(path) for path in self.roots]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate background scan roots")
        if len(json.dumps(self.roots, ensure_ascii=True)) > MAX_CONFIG_BYTES - 1024:
            raise ValueError("Oversized background root configuration")

        self._validate_plans()

    def _validate_plans(self) -> None:
        if (not isinstance(self.name, str) or len(self.name) > MAX_NAME
                or self.name.strip() != self.name or not self.name.isprintable()
                or type(self.remember_notices) is not bool):
            raise ValueError("Invalid schedule name or history setting")
        if self.policy is not None and (not isinstance(self.policy, CleanupPolicy) or self.policy.custom):
            raise ValueError("Scheduled scans support only built-in cleanup rules")
        if (not isinstance(self.schedules, tuple) or len(self.schedules) > MAX_ADDITIONAL
                or any(not isinstance(p, MonitorConfig) or not p.name or p.schedules or p.remember_notices
                       for p in self.schedules)):
            raise ValueError("Invalid additional schedules")
        if len({plan.name.casefold() for plan in self.plans}) != len(self.plans):
            raise ValueError("Duplicate schedule name")
        if sum(len(plan.roots) for plan in self.plans) > MAX_ROOTS:
            raise ValueError("At most 32 scheduled roots across all schedules")
        if len(self.dumps()) > MAX_CONFIG_BYTES:
            raise ValueError("Oversized schedule document")

    @property
    def plans(self) -> tuple[MonitorConfig, ...]:
        """The main schedule and at most seven named peers, still subject to the global opt-in."""
        return (self, *self.schedules)

    def selected(self, schedule_id: str) -> MonitorConfig | None:
        """Bind receipts and review requests to the same active plan."""
        if not self.enabled:
            return None
        return next((plan for plan in self.plans if plan.enabled and plan.schedule_id == schedule_id), None)

    def _document(self) -> dict[str, object]:
        value = {"version": 1, "enabled": self.enabled, "threshold": self.threshold,
                 "interval_hours": self.interval_hours, "roots": self.roots}
        options = asdict(self.automation)
        defaults = asdict(Automation())
        extended = any(options[k] != defaults[k] for k in options.keys() - _LEGACY_FIELDS)
        prioritized = any(plan.priority != "normal" for plan in self.plans)
        tailored = any(plan.report_template != "full" for plan in self.plans)
        if (self.name or self.schedules or self.policy is not None or self.remember_notices
                or extended or prioritized or tailored):
            value.update(version=_PLAN_VERSION, automation=options, name=self.name,
                         schedules=[plan._document() for plan in self.schedules],
                         policy=self.policy.dumps() if self.policy is not None else None,
                         remember_notices=self.remember_notices)
            if tailored:
                value.update(version=_REPORT_VERSION, priority=self.priority, report_template=self.report_template)
            elif prioritized:
                value.update(version=_PRIORITY_VERSION, priority=self.priority)
        elif self.automation != Automation():
            legacy = {k: v for k, v in options.items() if k in _LEGACY_FIELDS}
            value.update(version=_AUTOMATION_VERSION, automation=legacy)
        return value

    def dumps(self) -> str:
        """Bounded versioned metadata. Preserve legacy documents until a new feature is selected."""
        return json.dumps(self._document(), ensure_ascii=True, separators=(",", ":"))

    @property
    def schedule_id(self) -> str:
        """Fingerprint the explicit schedule; changing it invalidates old recurring proposals."""
        value = {"version": 1, "interval_hours": self.interval_hours, "roots": [_root(path) for path in self.roots]}
        if self.name:
            value["name"] = self.name
        scheduling = self.automation
        if scheduling.cadence != "interval":
            value.update(cadence=scheduling.cadence, minute=scheduling.minute,
                         day=scheduling.day if scheduling.cadence != "daily" else 1)
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def load_config(text: str) -> MonitorConfig:
    """Strictly read opt-in metadata; unknown fields, duplicate keys and excessive nesting fail closed."""
    if not isinstance(text, str):
        raise ValueError("Oversized background configuration")
    try:
        if len(text.encode("utf-8")) > MAX_CONFIG_BYTES:
            raise ValueError("Oversized background configuration")
        value = json.loads(text, object_pairs_hook=_unique)
    except (RecursionError, UnicodeError) as error:
        raise ValueError("Invalid background configuration encoding/nesting") from error
    return _load_plan(value, nested=False)


def _load_plan(value: dict, *, nested: bool) -> MonitorConfig:
    expected = {"version", "enabled", "threshold", "interval_hours", "roots"}
    if (not isinstance(value, dict) or type(value.get("version")) is not int
            or value["version"] not in (1, _AUTOMATION_VERSION, _PLAN_VERSION, _PRIORITY_VERSION, _REPORT_VERSION)
            or not isinstance(value.get("roots"), list)):
        raise ValueError("Invalid background configuration document")
    schedule = Automation()
    if value["version"] != 1:
        expected.add("automation")
        options = value.get("automation")
        keys = _LEGACY_FIELDS if value["version"] == _AUTOMATION_VERSION else {item.name for item in fields(Automation)}
        if not isinstance(options, dict) or set(options) != keys:
            raise ValueError("Invalid automation options")
        schedule = Automation(**options)
    if value["version"] == _REPORT_VERSION:
        expected.add("report_template")
    if value["version"] >= _PRIORITY_VERSION:
        expected.add("priority")
    if value["version"] >= _PLAN_VERSION:
        expected.update(("name", "policy", "schedules", "remember_notices"))
    if set(value) != expected:
        raise ValueError("Invalid background configuration fields")
    plans = value.get("schedules", [])
    if not isinstance(plans, list) or len(plans) > MAX_ADDITIONAL or (nested and plans):
        raise ValueError("Invalid nested schedules")
    policy = value.get("policy")
    return MonitorConfig(value["enabled"], value["threshold"], value["interval_hours"], tuple(value["roots"]),
                         schedule, value.get("name", ""), load_policy(policy) if policy is not None else None,
                         tuple(_load_plan(plan, nested=True) for plan in plans), value.get("remember_notices", False),
                         value.get("priority", "normal"), value.get("report_template", "full"))


@dataclass(frozen=True, slots=True)
class ScanAttempt:
    """Claim before scanning, including failed/canceled attempts; no missed-period backlog is replayed."""

    root: str
    claimed_at: float
    schedule_id: str
    state: str = "claimed"

    def __post_init__(self) -> None:
        _root(self.root)
        _epoch(self.claimed_at)
        if (not isinstance(self.schedule_id, str) or not _FINGERPRINT.fullmatch(self.schedule_id)
                or not isinstance(self.state, str) or self.state not in _ATTEMPT_STATES):
            raise ValueError("Invalid background attempt receipt")

    @property
    def key(self) -> str:
        """Canonical metadata map key; normalization grants no filesystem identity or authority."""
        return _root(self.root)


def dump_attempts(attempts: Mapping[str, ScanAttempt]) -> str:
    """Serialize at most 32 validated claims; metadata never contains filesystem action permissions."""
    if len(attempts) > MAX_ROOTS:
        raise ValueError("Too many background attempt receipts")
    rows = []
    for key, attempt in sorted(attempts.items()):
        if not isinstance(attempt, ScanAttempt) or key != attempt.key:
            raise ValueError("Background receipt does not match its selected root")
        rows.append({"root": attempt.root, "claimed_at": attempt.claimed_at,
                     "schedule_id": attempt.schedule_id, "state": attempt.state})
    text = json.dumps({"version": 1, "attempts": rows}, ensure_ascii=True, separators=(",", ":"))
    if len(text) > MAX_ATTEMPT_BYTES:
        raise ValueError("Oversized background attempt receipts")
    return text


def load_attempts(text: str) -> dict[str, ScanAttempt]:
    """Strictly load bounded scalar receipts; malformed state fails closed rather than becoming due."""
    if not isinstance(text, str) or len(text) > MAX_ATTEMPT_BYTES:
        raise ValueError("Oversized background attempt receipts")
    try:
        value = json.loads(text, object_pairs_hook=_unique)
    except RecursionError as error:
        raise ValueError("Invalid background attempt nesting") from error
    if (not isinstance(value, dict) or set(value) != {"version", "attempts"}
            or type(value["version"]) is not int or value["version"] != 1
            or not isinstance(value["attempts"], list) or len(value["attempts"]) > MAX_ROOTS):
        raise ValueError("Invalid background attempt document")
    result = {}
    for row in value["attempts"]:
        if not isinstance(row, dict) or set(row) != {"root", "claimed_at", "schedule_id", "state"}:
            raise ValueError("Invalid background attempt fields")
        attempt = ScanAttempt(row["root"], row["claimed_at"], row["schedule_id"], row["state"])
        if attempt.key in result:
            raise ValueError("Duplicate background attempt roots")
        result[attempt.key] = attempt
    return result


def due_roots(config: MonitorConfig, attempts: Mapping[str, ScanAttempt], now: float,
              *, monitoring_since: float | None = None) -> tuple[str, ...]:
    """Return each due selected root once; disabled/future-clock/same-period claims cannot run again."""
    _epoch(now)
    if not config.enabled or not config.automation.in_window(now):
        return ()
    # A condition probe, another root or a foreground operation can defer the first
    # claim past midnight. Only carry boundaries reached while this schedule was active.
    first_due = config.automation.first_due(now)
    if not first_due and monitoring_since is not None and monitoring_since <= now:
        _epoch(monitoring_since)
        first_due = (config.automation.first_due(monitoring_since)
                     or config.automation.next_due(monitoring_since, config.interval_hours) <= now)
    result = []
    for path in config.roots:
        key = _root(path)
        attempt = attempts.get(key)
        if attempt is not None:
            if not isinstance(attempt, ScanAttempt) or _root(attempt.root) != key:
                raise ValueError("Background receipt does not match its selected root")
            if now < attempt.claimed_at:
                continue
        if attempt is not None and attempt.schedule_id == config.schedule_id:
            if now < config.automation.next_due(attempt.claimed_at, config.interval_hours):
                continue
        elif not first_due:
            continue
        result.append(path)
    return tuple(result)


def claim_scan(config: MonitorConfig, root: str, now: float) -> ScanAttempt:
    """Prepare a scalar claim for one selected root; callers must persist/serialize before dispatch."""
    if not config.enabled or _root(root) not in {_root(path) for path in config.roots}:
        raise ValueError("Scheduled scan root was not explicitly enabled")
    return ScanAttempt(root, now, config.schedule_id)


@dataclass(frozen=True, slots=True)
class CapacityObservation:
    """Copied OS available capacity; unknown values cannot be converted into low-space warnings."""

    root: str
    total: int
    available: int | None
    volume_id: str = ""

    def __post_init__(self) -> None:
        _root(self.root)
        if not isinstance(self.volume_id, str):
            raise ValueError("Invalid volume identifier")
        if (type(self.total) is not int or self.total <= 0 or self.available is not None
                and (type(self.available) is not int or not 0 <= self.available <= self.total)):
            raise ValueError("Invalid observed OS capacity")


def mount_changes(previous: Mapping[str, str] | None,
                  mounted: Sequence[tuple[str, str]]) -> tuple[dict[str, str], list[str]]:
    """Baseline the first poll. Missing device identifiers do not prove a replacement."""
    if len(mounted) > MAX_VOLUMES:
        raise ValueError("Too many mounted volumes")
    snapshot, arrivals = {}, []
    for root, token in mounted:
        key = _root(root)
        if key in snapshot:
            raise ValueError("Duplicate background mount points")
        old = previous.get(key) if previous is not None else None
        if previous is not None and (old is None or (token and old and token != old)):
            arrivals.append(root)
        snapshot[key] = token or old or ""
    return snapshot, arrivals


class SpaceWarnings:
    """Warn once per low-space crossing; unknown observations do not falsely reset the latch."""

    def __init__(self) -> None:
        self.low: set[tuple[str, str]] = set()

    def observe(self, rows: Sequence[CapacityObservation], threshold: int = 10,
                reserves: Mapping[str, int] | None = None) -> tuple[CapacityObservation, ...]:
        """Bound mounted observations; warnings are informational and never source-operation proposals."""
        if type(threshold) is not int or not 1 <= threshold <= MAX_THRESHOLD or len(rows) > MAX_VOLUMES:
            raise ValueError("Invalid background warning scope")
        warnings, seen, low = [], set(), set()
        for row in rows:
            if not isinstance(row, CapacityObservation):
                raise ValueError("Invalid background capacity observation")
            key = _root(row.root)
            if key in seen:
                raise ValueError("Duplicate background capacity scopes")
            seen.add(key)
            limit = reserves.get(row.volume_id, threshold) if reserves and row.volume_id else threshold
            if type(limit) is not int or not 1 <= limit <= MAX_THRESHOLD:
                raise ValueError("Invalid volume reserve")
            identity = (key, row.volume_id)
            if row.available is None:
                if identity in self.low:
                    low.add(identity)
            elif row.available * 100 < row.total * limit:
                if identity not in self.low:
                    warnings.append(row)
                low.add(identity)
        self.low = low
        return tuple(warnings)
