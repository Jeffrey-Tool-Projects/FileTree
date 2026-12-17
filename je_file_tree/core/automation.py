"""Read-only schedule settings and the next local calendar boundary."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

CADENCES = ("interval", "daily", "weekly", "monthly")
_MAX_CLEANUP_MIB = 2_000_000_000


@dataclass(frozen=True, slots=True)
class Automation:
    """A calendar recurrence or elapsed interval, plus opt-in execution and reporting preferences."""

    cadence: str = "interval"
    minute: int = 120
    day: int = 1
    idle_minutes: int = 0
    defer_battery: bool = False
    cleanup_mib: int = 0
    budget_alerts: bool = False
    reports: bool = False
    window_start: int = 0
    window_end: int = 0
    cpu_limit: int = 0
    disk_limit: int = 0
    defer_fullscreen: bool = False
    export_reports: bool = False

    def __post_init__(self) -> None:
        if self.cadence not in CADENCES:
            raise ValueError("Invalid recurrence")
        limits = ((self.minute, 0, 1439), (self.day, 1, 7 if self.cadence == "weekly" else 31),
                  (self.window_start, 0, 1439), (self.window_end, 0, 1439),
                  (self.cpu_limit, 0, 100), (self.disk_limit, 0, 100),
                  (self.idle_minutes, 0, 240), (self.cleanup_mib, 0, _MAX_CLEANUP_MIB))
        if any(type(value) is not int or not low <= value <= high for value, low, high in limits):
            raise ValueError("Invalid schedule or warning limit")
        flags = (self.defer_battery, self.budget_alerts, self.reports, self.defer_fullscreen, self.export_reports)
        if any(type(v) is not bool for v in flags):
            raise ValueError("Invalid automation preferences")

    @property
    def conditional(self) -> bool:
        """Whether a worker must verify the environment before claiming a period."""
        return bool(self.idle_minutes or self.defer_battery or self.cpu_limit or self.disk_limit
                    or self.defer_fullscreen or self.window_start != self.window_end)

    def in_window(self, now: float) -> bool:
        """A half-open local time range. Equal endpoints mean unrestricted, including legacy schedules."""
        if self.window_start == self.window_end:
            return True
        moment = datetime.fromtimestamp(now)
        minute = moment.hour * 60 + moment.minute
        if self.window_start < self.window_end:
            return self.window_start <= minute < self.window_end
        return minute >= self.window_start or minute < self.window_end

    def _boundary(self, today: date, *, advance: bool = False) -> float:
        if self.cadence == "weekly":
            target = today + timedelta(days=self.day - today.isoweekday() + (7 if advance else 0))
        elif self.cadence == "monthly":
            start = today.replace(day=1)
            if advance:
                start = (start + timedelta(days=31)).replace(day=1)
            last = calendar.monthrange(start.year, start.month)[1]
            target = start.replace(day=min(self.day, last))
        else:
            target = today + timedelta(days=int(advance))
        local = datetime.combine(target, time(*divmod(self.minute, 60)))
        return local.timestamp()

    def first_due(self, now: float) -> bool:
        """Never backfill periods before the first calendar claim."""
        return self.cadence == "interval" or now >= self._boundary(datetime.fromtimestamp(now).date())

    def next_due(self, claimed: float, hours: int) -> float:
        """Coalesce missed periods and clamp the requested day to the end of a short month."""
        if self.cadence == "interval":
            return claimed + hours * 3600
        today = datetime.fromtimestamp(claimed).date()
        current = self._boundary(today)
        return current if current > claimed else self._boundary(today, advance=True)
