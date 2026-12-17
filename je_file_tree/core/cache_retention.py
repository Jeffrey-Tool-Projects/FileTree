"""Resolve products only for known browser and application cache layouts."""

from pathlib import PurePath

CACHE_RULES = ("app_caches", "browser_cache")
_PRODUCTS = {
    "com.epicgames.epicgameslauncher": "Epic Games Launcher",
    "discord": "Discord", "slack": "Slack", "steam": "Steam", "epicgameslauncher": "Epic Games Launcher",
    "teams": "Teams", "spotify": "Spotify", "com.spotify.client": "Spotify", "us.zoom.xos": "Zoom",
    "code": "VS Code", "code - insiders": "VS Code Insiders", "vscodium": "VSCodium",
    "firefox": "Firefox", "chrome": "Chrome", "edge": "Edge", "microsoft-edge": "Edge",
    "microsoft edge": "Edge", "google-chrome": "Chrome", "brave-browser": "Brave",
    "chromium": "Chromium", "vivaldi": "Vivaldi", "opera software": "Opera", "com.apple.safari": "Safari",
}
PRODUCTS = tuple(sorted(set(_PRODUCTS.values())))
_BASES = (("appdata", "local"), ("appdata", "roaming"), ("library", "application support"),
          ("library", "caches"), (".cache",), (".config",))


def cache_product(path: str) -> str:
    """Ignore profile, account and scan-root names when selecting a retention policy."""
    return product_from_parts(tuple(part.casefold() for part in PurePath(path).parts))


def product_from_parts(parts: tuple[str, ...]) -> str:
    """Look up the product at a matched, case-folded path prefix."""

    # Match fixed suffixes first. Portable installs can sit below another
    # product's data directory, including the Windows user temp directory.
    if parts[-3:] == ("steam", "appcache", "httpcache"):
        return "Steam"
    if parts[-5:-3] == ("mozilla", "firefox") and parts[-1] == "cache2":
        return "Firefox"
    match parts:
        case [*_, browser, "user data", _, "cache" | "gpucache" | "code cache"]:
            return _PRODUCTS.get(browser, "")
    for i in range(len(parts) - 2, -1, -1):
        for base in _BASES:
            if parts[i:i + len(base)] == base:
                vendor = parts[i + len(base):]
                if vendor and vendor[0] in ("google", "microsoft", "mozilla", "bravesoftware"):
                    vendor = vendor[1:]
                return _PRODUCTS.get(vendor[0], "") if vendor else ""
    return ""
