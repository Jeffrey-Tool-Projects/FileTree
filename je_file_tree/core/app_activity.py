"""Advisory application-name matches. Never infer file ownership or authorize removal."""

import subprocess
import threading

from je_file_tree.core.process_names import process_names

_NAMES = {
    "Chrome": ("chrome", "google chrome", "google-chrome"),
    "Chromium": ("chromium", "chromium-browser"),
    "Edge": ("msedge", "microsoft edge", "microsoft-edge"),
    "Brave": ("brave", "brave-browser", "brave browser"),
    "Firefox": ("firefox", "firefox-bin"),
    "Vivaldi": ("vivaldi", "vivaldi-bin"),
    "Discord": ("discord",),
    "Slack": ("slack",),
    "Teams": ("ms-teams", "teams", "microsoft teams", "msteams"),
    "Zoom": ("zoom", "zoom.us"),
    "Spotify": ("spotify",),
    "Steam": ("steam", "steamwebhelper", "steam_osx"),
    "Epic Games Launcher": ("epicgameslauncher", "epicwebhelper"),
    "Battle.net": ("battle.net", "battle.net launcher"),
    "VS Code": ("code", "visual studio code"),
    "VS Code Insiders": ("code - insiders", "code-insiders", "visual studio code - insiders"),
    "VSCodium": ("vscodium", "codium"),
    "Unity": ("unity", "unitypackagemanager"),
    "Xcode": ("xcode", "xcodebuild"),
}
_APPS = {name: app for app, names in _NAMES.items() for name in names}


def can_check(app: str) -> bool:
    """Shared runtimes such as Python cannot reliably identify a particular GPU workload."""
    return app in _NAMES


def running_apps(cancel: threading.Event) -> frozenset[str] | None:
    """Keep only recognized product labels. None distinguishes failure from no known match."""
    try:
        names = process_names(cancel)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if cancel.is_set() or not names:
        return None
    return frozenset(app for name in names if (app := _APPS.get(name.removesuffix(".exe"))))
