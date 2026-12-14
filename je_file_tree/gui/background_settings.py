"""Shared capacity warning settings for home and background monitoring."""

from PySide6.QtCore import QSettings

from je_file_tree.core.background import MonitorConfig, load_config

CONFIG_KEY = "background_config"


def configuration(settings: QSettings) -> MonitorConfig:
    """Default off; corrupt stored options fail visibly rather than enabling monitoring."""
    text = settings.value(CONFIG_KEY, None)
    return MonitorConfig() if text is None else load_config(text)
