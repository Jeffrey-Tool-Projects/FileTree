"""Rules that point out folders an uninstalled program probably left behind, read-only.

Uninstallers often leave settings, caches and logs in the per-user and shared application-data folders,
and sometimes an empty shell in ``Program Files``. A folder found directly in one of those places is
listed as a *possible leftover* only when every rule below agrees:

1. it sits directly in a recognised place (``_PLACES``): ``AppData\\Roaming``, ``AppData\\Local``,
   ``AppData\\LocalLow``, ``AppData\\Local\\Programs`` (per-user installs), and ``ProgramData``,
   ``Program Files`` and ``Program Files (x86)`` right below a drive root;
2. its name is not a Windows, shared-runtime, driver-vendor or developer-tool folder (``_KEEP``,
   ``_KEEP_PREFIXES``), not a GUID, and does not start with a dot;
3. no installed program claims it: the folder is not inside, above or equal to an installation folder,
   and its name does not match a program's name, publisher or installation-folder names (``_claimed``).
   Installed programs are the uninstall registrations, Steam and Epic games and Microsoft Store packages;
4. nothing inside it changed within ``quiet_days`` (30 by default), so nothing still writes there;
5. it was read completely, is not a link and is not unreadable.

The rules lean towards keeping: a folder that shares one significant word with any installed program
is treated as in use. Program files and saved games inside are reported with each folder. The rules
need the Windows uninstall registrations; without any registration
the list is unavailable rather than claiming every folder is a leftover. Nothing here removes anything:
a listed folder is a suggestion the user reviews, and removal goes through the window's normal
confirmed Recycle Bin path.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
import os
import re
import threading
import time
from typing import Protocol

from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way

QUIET_DAYS = 30
ROW_LIMIT = 1000
_DAY = 86400
_MIN_SQUASHED = 4  # shorter names ("hp", "lg") are too vague for a prefix match
_MIN_WORD = 3  # shorter ASCII words ("go", "pc") say nothing about an owner
_PROGRAM_SUFFIXES = (".exe", ".dll", ".sys", ".msi", ".com")
_GUID = re.compile(r"\{?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}?\Z", re.IGNORECASE)
_VOLUME_ROOT = re.compile(r"(?:[A-Za-z]:|\\\\[^\\/]+[\\/][^\\/]+)[\\/]?\Z")
_SYSTEM_TOPS = frozenset({"windows", "$recycle.bin", "system volume information", "$windows.~bt", "$winreagent",
                          "recovery"})
_SEPARATORS = re.compile(r"[\\/]+")
_WORD = re.compile(r"[^\W_]+")

# Place key, folder names from the drive or user folder down (casefolded), and whether the first name
# must sit directly below a drive root.
_PLACES: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("user_programs", ("appdata", "local", "programs"), False),
    ("roaming", ("appdata", "roaming"), False),
    ("local", ("appdata", "local"), False),
    ("locallow", ("appdata", "locallow"), False),
    ("programdata", ("programdata",), True),
    ("program_files", ("program files",), True),
    ("program_files_x86", ("program files (x86)",), True),
)

# Folders that belong to Windows, shared runtimes, hardware vendors or developer tools, which usually
# have no uninstall registration of their own: never suggested.
_KEEP = frozenset({
    "microsoft", "windows", "packages", "programs", "temp", "tmp", "history", "publishers", "comms",
    "connecteddevicesplatform", "d3dscache", "crashdumps", "virtualstore", "placeholdertilelogofolder",
    "peernetworking", "identities", "fontcache", "iconcache", "application data", "microsoft help",
    "windowsapps", "modifiablewindowsapps", "windows defender", "windows defender advanced threat protection",
    "windows mail", "windows media player", "windows nt", "windows photo viewer", "windows portable devices",
    "windows security", "windows sidebar", "windowspowershell", "common files", "internet explorer",
    "reference assemblies", "msbuild", "dotnet", "uninstall information", "package cache",
    "packagemanagement", "usoshared", "usoprivate", "softwaredistribution", "ssh", "regid.1991-06.com.microsoft",
    "microsoft.net", "microsoft sdks", "microsoft analysis services", "microsoft sql server", "iis", "iis express",
    "windows kits", "windows sdk", "windows app certification kit", "assembly", "desktop", "documents",
    "startup", "start menu", "templates", "sendto", "recent", "libraries", "network shortcuts",
    "printer shortcuts", "gamedvr", "elevateddiagnostics", "diagnostics", "logs", "cache", "caches",
    "nvidia", "nvidia corporation", "intel", "amd", "ati technologies", "realtek", "oem", "dell", "hp",
    "lenovo", "asus", "acer", "msi", "synaptics", "elan", "qualcomm", "broadcom", "killer networking",
    "pip", "pypoetry", "uv", "npm", "npm-cache", "node-gyp", "yarn", "pnpm", "pnpm-cache", "nuget", "go-build",
    "cargo", "rustup", "gradle", "maven", "conda", "jupyter", "ipython", "pipx", "virtualenv", "deno",
    "bun", "composer", "gem", "pub cache", "vcpkg", "chocolatey", "scoop", "winget", "chocolateyhttpcache",
    "matplotlib", "jedi", "pip-tools", "pypa", "pylint", "mypy", "black", "ruff", "pre-commit", "huggingface",
    "torch", "electron", "electron-builder", "ms-playwright", "cypress", "puppeteer", "node", "nvm",
    # Windows features and shared installer data with no uninstall entry of their own (code review,
    # U-20261219-06): removing them breaks Hyper-V, WSL or the repair of every InstallShield product.
    "hyper-v", "wsl", "installshield installation information", "installshield", "installer", "msecache",
    "online services", "whesvc", "vulkanrt", "boost_interprocess", "gamingservices",
    "xboxservice", "windowsholographicdevices",
})
_KEEP_PREFIXES = ("microsoft", "windows")  # Windows' own components: WindowsOobeAppHost, Microsoft.Edge...
_SAVE_SUFFIXES = (".sav", ".save", ".sl2", ".savegame", ".ess", ".sv")
_STOP_WORDS = frozenset({
    "inc", "corp", "corporation", "company", "ltd", "llc", "limited", "gmbh", "sro", "srl", "the", "and",
    "for", "software", "technologies", "technology", "systems", "version", "edition", "update", "updater",
    "app", "apps", "application", "applications", "x64", "x86", "bit", "64bit", "32bit", "data", "files",
    "user", "users", "local", "roaming", "program", "programs", "tools", "tool", "service", "services",
})


class ProgramRecord(Protocol):
    """What the rules read from an installed program (``core.programs.Program`` fits)."""

    name: str
    publisher: str
    location: str


@dataclass(frozen=True, slots=True)
class Leftover:
    """One folder no installed program seems to own.

    ``holds_programs`` (program files inside) lowers the confidence: it may be a portable program.
    ``holds_saves`` warns of saved games, which are personal data even when the game is gone.
    """

    node: Node
    place: str
    newest: float
    holds_programs: bool
    holds_saves: bool = False


@dataclass(frozen=True, slots=True)
class Leftovers:
    """The largest possible leftovers first (at most ``ROW_LIMIT``), their full count, and availability."""

    rows: list[Leftover]
    count: int
    available: bool


@dataclass(frozen=True, slots=True)
class _Claims:
    """Normalised evidence of what the installed programs own."""

    names: frozenset[str]
    words: frozenset[str]
    locations: tuple[str, ...]


def _squash(text: str) -> str:
    return "".join(_WORD.findall(text.casefold()))


def _words(text: str) -> set[str]:
    return {word for word in _WORD.findall(text.casefold())
            if word not in _STOP_WORDS and not word.isdigit() and (len(word) >= _MIN_WORD or not word.isascii())}


def _components(path: str) -> list[str]:
    return [part for part in _SEPARATORS.split(path) if part]


def _location_key(path: str) -> str:
    return "/".join(_components(path.casefold()))


def _claims(programs: Iterable[ProgramRecord]) -> _Claims:
    names: set[str] = set()
    words: set[str] = set()
    locations: list[str] = []
    generic = {name for _key, parts, _root in _PLACES for name in parts} | {"users"}
    for program in programs:
        for text in (program.name, program.publisher):
            if squashed := _squash(text):
                names.add(squashed)
            words |= _words(text)
        if program.location:
            locations.append(_location_key(program.location))
            for part in _components(program.location)[1:]:
                if part.casefold() not in generic and (squashed := _squash(part)):
                    names.add(squashed)
                    words |= _words(part)
    return _Claims(frozenset(names), frozenset(words), tuple(locations))


def _claimed(folder: Node, claims: _Claims) -> bool:
    """Whether an installed program plausibly owns ``folder``; leaning towards yes."""
    key = _location_key(folder.path or "")
    if any(location == key or location.startswith(key + "/") or key.startswith(location + "/")
           for location in claims.locations):
        return True
    squashed = _squash(folder.name)
    if not squashed or squashed in claims.names:
        return True
    if len(squashed) >= _MIN_SQUASHED and any(
            len(name) >= _MIN_SQUASHED and (name.startswith(squashed) or squashed.startswith(name))
            for name in claims.names):
        return True
    return bool(_words(folder.name) & claims.words)


def _kept(name: str) -> bool:
    folded = name.casefold()
    return folded in _KEEP or folded.startswith((".", *_KEEP_PREFIXES)) or bool(_GUID.match(folded))


def place_of(folder: Node) -> str | None:
    """The place key when ``folder`` is one of the recognised application-data or program folders."""
    path = folder.path
    if not folder.is_dir or folder.is_link or not path:
        return None
    parts = [part.casefold() for part in _components(path)]
    for key, names, at_root in _PLACES:
        if len(parts) <= len(names) or tuple(parts[-len(names):]) != names:
            continue
        if not at_root:
            return key
        parent = folder.parent.path if folder.parent is not None else os.path.dirname(path)
        if parent and _VOLUME_ROOT.match(parent):
            return key
    return None


def _system_root(folder: Node) -> bool:
    """Windows' own top-level folders hold no application places; skip their large subtrees."""
    parent = folder.parent.path if folder.parent is not None else None
    return folder.name.casefold() in _SYSTEM_TOPS and bool(parent and _VOLUME_ROOT.match(parent))


def _places(root: Node, cancel: threading.Event | None) -> list[tuple[str, Node]] | None:
    """Recognised places in the scan; folders are walked only as deep below the scan as a place can be."""
    found = []
    deepest = max(len(names) for _key, names, _root in _PLACES) + 3  # drive, Users, user name
    tops = [root] if root.path is not None else [child for child in root.children if child.is_dir]
    stack = [(folder, 0) for folder in tops]
    while stack:
        if cancel is not None and cancel.is_set():
            return None
        give_way()
        folder, depth = stack.pop()
        if folder.is_link or not folder.is_dir:
            continue
        if (place := place_of(folder)) is not None:
            found.append((place, folder))
            # Inside a place only another place (Local\Programs) can hold more candidates.
            stack.extend((child, depth + 1) for child in folder.children if place_of(child) is not None)
        elif depth < deepest and not _system_root(folder):
            stack.extend((child, depth + 1) for child in folder.children if child.is_dir and not child.is_link)
    return found


@dataclass(slots=True)
class _Inspection:
    newest: float
    programs: bool = False
    saves: bool = False
    complete: bool = True


def _inspect(folder: Node, cancel: threading.Event | None) -> _Inspection | None:
    """Newest change, program files, saved games and whether every entry was read; None when cancelled."""
    seen = _Inspection(folder.modified)
    for count, node in enumerate(folder.iter_nodes()):
        if count % PACE_EVERY == 0:
            if cancel is not None and cancel.is_set():
                return None
            give_way()
        seen.newest = max(seen.newest, node.modified)
        name = node.name.casefold()
        if node.error is not None or node.is_link:
            seen.complete = False
        elif "save" in name or (not node.is_dir and name.endswith(_SAVE_SUFFIXES)):
            seen.saves = True
        elif not node.is_dir and name.endswith(_PROGRAM_SUFFIXES):
            seen.programs = True
    return seen


def find_leftovers(root: Node, programs: Sequence[ProgramRecord], *, now: float | None = None,  # noqa: PLR0913
                   quiet_days: int = QUIET_DAYS, cancel: threading.Event | None = None,
                   complete: Callable[[Node], bool] | None = None) -> Leftovers | None:
    """Possible leftovers of uninstalled programs below ``root``; None when ``cancel`` is set.

    ``programs`` are the installed programs (the Windows uninstall registrations at least). Without any,
    the result is unavailable and empty. ``complete`` (``Coverage.can_clean``) rejects folders the scan
    did not read in full, such as excluded ones.
    """
    if not programs:
        return Leftovers([], 0, False)
    claims = _claims(programs)
    cutoff = (time.time() if now is None else now) - quiet_days * _DAY
    places = _places(root, cancel)
    if places is None:
        return None
    rows, seen = [], set()
    nested = {id(folder) for _place, folder in places}
    for place, parent in places:
        for folder in parent.children:
            if (id(folder) in seen or id(folder) in nested or not folder.is_dir or folder.is_link
                    or folder.error is not None or _kept(folder.name) or _claimed(folder, claims)):
                continue
            seen.add(id(folder))
            inspected = _inspect(folder, cancel)
            if inspected is None:
                return None
            if inspected.complete and inspected.newest < cutoff and (complete is None or complete(folder)):
                rows.append(Leftover(folder, place, inspected.newest, inspected.programs, inspected.saves))
    rows.sort(key=lambda row: (-row.node.size, (row.node.path or "").casefold()))
    return Leftovers(rows[:ROW_LIMIT], len(rows), True)
