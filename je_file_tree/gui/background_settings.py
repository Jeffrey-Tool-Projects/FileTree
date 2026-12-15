"""Shared capacity warning settings for home and background monitoring."""

import hashlib

from PySide6.QtCore import QSettings

from je_file_tree.core.background import MonitorConfig, ScanAttempt, dump_attempts, load_attempts, load_config
from je_file_tree.core.cleanup_policy import CleanupPolicy, load_policy

CONFIG_KEY = "background_config"


def configuration(settings: QSettings) -> MonitorConfig:
    """Default off; corrupt stored options fail visibly rather than enabling monitoring."""
    text = settings.value(CONFIG_KEY, None)
    return MonitorConfig() if text is None else load_config(text)


ATTEMPTS_KEY = "background_attempts"
_EXTRA_GROUP = "background_plan_attempts"


def attempt_slot(config: MonitorConfig) -> str:
    """A named plan has its own durable receipts even when multiple plans scan the same path."""
    if not config.name:
        return ATTEMPTS_KEY
    tag = hashlib.sha256(config.name.encode("utf-8")).hexdigest()
    return f"{_EXTRA_GROUP}/{tag}"


def read_attempts(settings: QSettings, config: MonitorConfig) -> dict[str, ScanAttempt]:
    """Validate each isolated attempt map just before dispatch and again at review."""
    return load_attempts(settings.value(attempt_slot(config), dump_attempts({})))


def retain_attempts(settings: QSettings, config: MonitorConfig) -> None:
    """Prune receipts of removed schedules. Pausing a plan retains its current period."""
    selected = {attempt_slot(plan) for plan in config.plans if plan.name}
    settings.beginGroup(_EXTRA_GROUP)
    try:
        for key in settings.childKeys():
            if f"{_EXTRA_GROUP}/{key}" not in selected:
                settings.remove(key)
    finally:
        settings.endGroup()


def schedule_policy(settings: QSettings, plan: MonitorConfig) -> CleanupPolicy:
    """Use an explicit per-plan policy or the current shared policy."""
    if plan.policy is not None:
        return plan.policy
    value = settings.value("cleanup_policy", None)
    return CleanupPolicy() if value is None else load_policy(value)
