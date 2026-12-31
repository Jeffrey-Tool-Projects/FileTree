"""Read-only Windows uninstall registrations and bounded game manifests matched to recorded folders.

``measure_folder`` adds up one installation folder that the scan did not record, for the Programs tab.
It only reads: it never follows a link or junction, never crosses into another volume and stops after
``MEASURE_LIMIT`` entries, saying so.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
import stat
import re
import sys
import threading
from pathlib import PurePath

from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.duplicates import _check_snapshot
from je_file_tree.core.leftovers import Leftovers, find_leftovers
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way
from je_file_tree.core.scan_paths import read_path
from je_file_tree.core.snapshot import pack_snapshot, stat_snapshot

if sys.platform == "win32":
    import winreg

_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
_STEAM_KEY = r"Software\Valve\Steam"
_STORE_PACKAGES = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
                   r"\Repository\Packages")
_LIBRARY_LIMIT = 64
_REGISTRY_LIMIT = 20000
_MANIFEST_LIMIT = 10000
_TEXT_LIMIT = 1024 * 1024
_ROW_LIMIT = 1000
_TOKEN_LIMIT = 65536
_MAX_DEPTH = 64
_MAX_DWORD = 0xffffffff
_MAX_SIZE = (1 << 63) - 1
_FIELD_LIMIT = 4096
MEASURE_LIMIT = 2_000_000  # entries read below one installation folder before its total is called partial
_REPARSE_POINT = 0x400
_DRIVE_LEN = 2
_SHALLOW_PARTS = 3  # C:\ + Program Files: a folder this high holds other programs too
_STEAM = re.compile(r"appmanifest_([0-9]+)\.acf\Z", re.IGNORECASE)
_KV_TOKEN = re.compile(r'\s+|//[^\n]*(?:\n|$)|"(?:[^"\\]|\\.)*"|[{}]')


@dataclass(frozen=True, slots=True)
class Program:
    """A reported installation; matched folder totals remain snapshots, not an uninstall-space promise."""

    name: str
    version: str
    publisher: str
    source: str
    location: str
    reported: int | None
    node: Node | None = None
    complete: bool = False


@dataclass(frozen=True, slots=True)
class Programs:
    """Bounded rows, full discovered count and explicit unavailable/malformed/omitted metadata count."""

    rows: list[Program]
    count: int
    issues: int
    leftovers: Leftovers | None = None


@dataclass(frozen=True, slots=True)
class FolderMeasure:
    """Logical bytes and files below one folder; ``complete`` is False when something could not be read."""

    size: int
    files: int
    complete: bool


def drive_of(location: str) -> str:
    """Drive letter (``C:``), UNC share or POSIX root of ``location``; empty when unknown."""
    if not location:
        return ""
    if len(location) >= _DRIVE_LEN and location[0].isascii() and location[0].isalpha() and location[1] == ":":
        return location[:_DRIVE_LEN].upper()
    if location.startswith("\\\\"):
        parts = [part for part in location.lstrip("\\").split("\\") if part]
        return f"\\\\{parts[0]}\\{parts[1]}" if len(parts) >= _DRIVE_LEN else "\\\\"
    return "/" if location.startswith("/") else ""


def measurable(location: str) -> bool:
    """Whether ``location`` is specific enough to measure: never a drive root or a folder right below it."""
    return bool(location) and os.path.isabs(location) and len(PurePath(location).parts) >= _SHALLOW_PARTS


@dataclass(slots=True)
class _MeasureState:
    top_dev: int
    limit: int
    size: int = 0
    files: int = 0
    seen: int = 0
    complete: bool = True
    over_limit: bool = False


def measure_folder(path: str, *, cancel: threading.Event | None = None,
                   limit: int = MEASURE_LIMIT) -> FolderMeasure | None:
    """Add up the files below ``path`` without following links or leaving its volume; None when cancelled.

    Links, junctions and mount points count as nothing. An unreadable entry, a missing folder or more than
    ``limit`` entries make the total partial instead of failing.
    """
    top = _measure_root(path)
    if top is None:
        return FolderMeasure(0, 0, False)
    state = _MeasureState(top.st_dev, limit)
    stack = [path]
    while stack:
        if _stopped(cancel):
            return None
        give_way()
        _measure_directory(stack.pop(), state, stack)
        if state.over_limit:
            return FolderMeasure(state.size, state.files, False)
    return FolderMeasure(state.size, state.files, state.complete)


def _measure_root(path: str) -> os.stat_result | None:
    try:
        top = os.lstat(read_path(path))
    except OSError:
        return None
    if not stat.S_ISDIR(top.st_mode) or getattr(top, "st_file_attributes", 0) & _REPARSE_POINT:
        return None
    return top


def _measure_directory(folder: str, state: _MeasureState, stack: list[str]) -> None:
    try:
        with os.scandir(read_path(folder)) as entries:
            for entry in entries:
                state.seen += 1
                if state.seen > state.limit:
                    state.over_limit = True
                    return
                _measure_entry(entry, state, stack)
    except OSError:
        state.complete = False


def _measure_entry(entry: os.DirEntry[str], state: _MeasureState, stack: list[str]) -> None:
    try:
        info = entry.stat(follow_symlinks=False)
    except OSError:
        state.complete = False
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE_POINT:
        return
    if stat.S_ISDIR(info.st_mode):
        if sys.platform == "win32" or info.st_dev == state.top_dev:
            stack.append(entry.path)
    else:
        state.size += info.st_size
        state.files += 1


def _stopped(cancel: threading.Event | None) -> bool:
    return cancel is not None and cancel.is_set()


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) and len(value) <= _FIELD_LIMIT and "\0" not in value else ""


def _location(value: object) -> str:
    text = os.path.expandvars(_text(value).strip('"'))
    return os.path.normpath(text) if text and os.path.isabs(text) else ""


def _field(key, name: str) -> object:
    try:
        return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None  # optional fields are often absent and remain unknown


def _registration(key) -> Program | None:
    name = _text(_field(key, "DisplayName"))
    if not name or _field(key, "SystemComponent") == 1:
        return None
    amount = _field(key, "EstimatedSize")
    reported = amount * 1024 if type(amount) is int and 0 <= amount <= _MAX_DWORD else None
    return Program(name, _text(_field(key, "DisplayVersion")), _text(_field(key, "Publisher")), "registry",
                   _location(_field(key, "InstallLocation")), reported)


def _registry_view(hive, view: int, cancel: threading.Event | None) -> tuple[list[Program], int] | None:
    rows, issues = [], 0
    try:
        key = winreg.OpenKey(hive, _UNINSTALL, 0, winreg.KEY_READ | view)
    except FileNotFoundError:
        return rows, issues
    except OSError:
        return rows, 1
    with key:
        try:
            count = winreg.QueryInfoKey(key)[0]
        except OSError:
            return rows, 1
        issues += max(0, count - _REGISTRY_LIMIT)
        for position in range(min(count, _REGISTRY_LIMIT)):
            if _stopped(cancel):
                return None
            give_way()
            try:
                name = winreg.EnumKey(key, position)
                with winreg.OpenKey(key, name, 0, winreg.KEY_READ | view) as child:
                    program = _registration(child)
                    if program is not None:
                        rows.append(program)
            except OSError:
                issues += 1
    return rows, issues


def registered_programs(*, cancel: threading.Event | None = None) -> Programs | None:
    """Read HKLM/HKCU 32/64-bit views only; never read or execute uninstall commands."""
    if _stopped(cancel):
        return None
    if sys.platform != "win32":
        return Programs([], 0, 0)
    rows, issues = {}, 0
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            result = _registry_view(hive, view, cancel)
            if result is None:
                return None
            found, errors = result
            issues += errors
            for program in found:
                identity = (program.name, program.version, program.publisher, os.path.normcase(program.location),
                            program.reported)
                rows[identity] = program
    return Programs(list(rows.values()), len(rows), issues)


def _manifest_text(node: Node) -> str:
    if node.snapshot is None or node.error is not None or node.is_link or node.is_dir or node.size > _TEXT_LIMIT:
        raise ValueError("Manifest is unavailable, linked or exceeds 1 MiB")
    path, recorded = node.path, node.snapshot
    access = read_path(path)
    _check_snapshot(node, stat_snapshot(access))
    with open(access, "rb") as stream:
        opened = pack_snapshot(os.fstat(stream.fileno()))
        _check_snapshot(node, opened, descriptor=True)
        contents = stream.read(_TEXT_LIMIT + 1)
        if len(contents) != node.size or pack_snapshot(os.fstat(stream.fileno())) != opened:
            raise ValueError("Manifest changed while reading")
    if path != node.path or recorded != node.snapshot:
        raise ValueError("Manifest record changed while reading")
    _check_snapshot(node, stat_snapshot(access))
    return contents.decode("utf-8-sig")


def _kv_tokens(contents: str) -> list[tuple[bool, str]]:
    tokens, position = [], 0
    for match in _KV_TOKEN.finditer(contents):
        if match.start() != position:
            raise ValueError("Unsupported manifest syntax")
        piece = match.group()
        position = match.end()
        if piece.startswith('"'):
            tokens.append((False, re.sub(r'\\(["\\])', r'\1', piece[1:-1])))
        elif piece in ("{", "}"):
            tokens.append((True, piece))
        if len(tokens) > _TOKEN_LIMIT:
            raise ValueError("Manifest has too many fields")
    if position != len(contents):
        raise ValueError("Truncated manifest syntax")
    return tokens


def _key_values(contents: str) -> dict:
    root, key = {}, None
    stack = [root]
    for brace, value in _kv_tokens(contents):
        if brace and value == "{":
            if key is None or key in stack[-1] or len(stack) >= _MAX_DEPTH:
                raise ValueError("Invalid manifest nesting")
            child = {}
            stack[-1][key] = child
            stack.append(child)
            key = None
        elif brace:
            if key is not None or len(stack) <= 1:
                raise ValueError("Invalid manifest closing brace")
            stack.pop()
        elif key is None:
            key = value
        else:
            if key in stack[-1]:
                raise ValueError("Duplicate manifest key")
            stack[-1][key], key = value, None
    if key is not None or len(stack) != 1:
        raise ValueError("Incomplete manifest")
    return root


def _steam(node: Node) -> Program:
    state = _key_values(_manifest_text(node)).get("AppState")
    match = _STEAM.fullmatch(node.name)
    if not isinstance(state, dict) or state.get("appid") != match[1]:
        raise ValueError("Steam manifest ID does not match its filename")
    folder, name = _text(state.get("installdir")), _text(state.get("name"))
    if not name or not folder or folder in (".", "..") or any(char in folder for char in ("/", "\\")):
        raise ValueError("Steam installation name/directory is unavailable")
    location = os.path.join(node.parent.path, "common", folder)
    return Program(name, _text(state.get("buildid")), "", "steam", location, None)


def _epic(node: Node) -> Program:
    document = json.loads(_manifest_text(node))
    if not isinstance(document, dict):
        raise ValueError("Epic manifest is not an object")
    name, location = _text(document.get("DisplayName")), _location(document.get("InstallLocation"))
    if not name or not location:
        raise ValueError("Epic manifest has no installation name/location")
    amount = document.get("InstallSize")
    reported = amount if type(amount) is int and 0 <= amount <= _MAX_SIZE else None
    return Program(name, _text(document.get("AppVersionString")), "", "epic", location, reported)


def _manifest_kind(node: Node) -> str | None:
    if node.is_dir or node.parent is None:
        return None
    if _STEAM.fullmatch(node.name) and os.path.basename(node.parent.path).casefold() == "steamapps":
        return "steam"
    if node.name.casefold().endswith(".item"):
        parent_path = node.parent.path.replace("\\", "/").rstrip("/").casefold()
        if parent_path.endswith("/epicgameslauncher/data/manifests"):
            return "epic"
    return None


def _external_epic(cancel: threading.Event | None) -> tuple[list[Program], int] | None:
    """Read only the launcher's fixed ProgramData metadata directory, never its installation contents."""
    if sys.platform != "win32":
        return [], 0
    data = _location(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    if not data:
        return [], 1
    path = os.path.join(data, "Epic", "EpicGamesLauncher", "Data", "Manifests")
    rows, issues, examined = [], 0, 0
    try:
        folder = os.lstat(read_path(path))
        if not stat.S_ISDIR(folder.st_mode) or getattr(folder, "st_file_attributes", 0) & 0x400:
            return [], 1
        with os.scandir(read_path(path)) as entries:
            for entry in entries:
                if _stopped(cancel):
                    return None
                if not entry.name.casefold().endswith(".item"):
                    continue
                examined += 1
                if examined > _MANIFEST_LIMIT:
                    issues += 1
                    break
                give_way()
                try:
                    rows.append(_epic(_manifest_node(os.path.join(path, entry.name))))
                except (OSError, ValueError, UnicodeError, RecursionError):
                    issues += 1
    except FileNotFoundError:
        return [], 0
    except OSError:
        issues += 1
    return rows, issues


def _manifest_node(path: str, parent: Node | None = None) -> Node:
    """A file read now, as a parentless entry named by its full path or as a named child of ``parent``."""
    info = os.lstat(read_path(path))
    return Node(os.path.basename(path) if parent is not None else path, stat.S_ISDIR(info.st_mode),
                size=info.st_size, is_link=stat.S_ISLNK(info.st_mode), snapshot=pack_snapshot(info), parent=parent)


def _steam_libraries() -> list[str]:
    """Steam library folders from Steam's own registry value and ``libraryfolders.vdf``, read-only."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STEAM_KEY, 0, winreg.KEY_READ) as key:
            home = _location(_field(key, "SteamPath"))
    except FileNotFoundError:
        return []  # Steam is not installed for this user
    if not home:
        return []
    libraries = [home]
    vdf = os.path.join(home, "steamapps", "libraryfolders.vdf")
    try:
        folders = _key_values(_manifest_text(_manifest_node(vdf))).get("libraryfolders")
    except FileNotFoundError:
        return libraries
    if isinstance(folders, dict):
        for entry in folders.values():
            path = _location(entry.get("path")) if isinstance(entry, dict) else ""
            if path and os.path.normcase(path) not in map(os.path.normcase, libraries):
                libraries.append(path)
    return libraries[:_LIBRARY_LIMIT]


def _external_steam(cancel: threading.Event | None) -> tuple[list[Program], int] | None:
    """Read the manifests of every Steam library, so games on unscanned drives are still known."""
    if sys.platform != "win32":
        return [], 0
    rows, issues, examined = [], 0, 0
    try:
        libraries = _steam_libraries()
    except (OSError, ValueError, UnicodeError, RecursionError):
        return [], 1
    for library in libraries:
        apps = os.path.join(library, "steamapps")
        try:
            with os.scandir(read_path(apps)) as entries:
                names = [entry.name for entry in entries if _STEAM.fullmatch(entry.name)]
        except FileNotFoundError:
            continue
        except OSError:
            issues += 1
            continue
        for name in names:
            if _stopped(cancel):
                return None
            examined += 1
            if examined > _MANIFEST_LIMIT:
                return rows, issues + 1
            give_way()
            try:
                rows.append(_steam(_manifest_node(os.path.join(apps, name), Node(apps, True))))
            except (OSError, ValueError, UnicodeError, RecursionError):
                issues += 1
    return rows, issues


def store_packages(*, cancel: threading.Event | None = None) -> list[str] | None:
    """Names of the Microsoft Store (MSIX) packages registered for this user, read-only; None when cancelled.

    These apps have no uninstall registration, so the leftover rules need their names to leave their
    folders alone. Only key names are read (``Publisher.App_version_arch__id`` gives ``Publisher.App``).
    """
    if sys.platform != "win32":
        return []
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STORE_PACKAGES, 0, winreg.KEY_READ)
    except OSError:
        return []  # no packaged apps, or the repository cannot be read: leftovers then lean on registrations
    names: set[str] = set()
    with key:
        try:
            count = min(winreg.QueryInfoKey(key)[0], _REGISTRY_LIMIT)
        except OSError:
            return []
        for position in range(count):
            if _stopped(cancel):
                return None
            try:
                name = _text(winreg.EnumKey(key, position)).split("_", 1)[0]
            except OSError:
                continue
            if name:
                names.add(name)
    return sorted(names)


def _scanned_games(root: Node, cancel: threading.Event | None) -> tuple[list[Program], int] | None:
    rows, issues, manifests = [], 0, 0
    for node in root.iter_nodes():
        if _stopped(cancel):
            return None
        if node.is_dir:
            give_way()
        kind = _manifest_kind(node)
        if kind is None:
            continue
        manifests += 1
        if manifests > _MANIFEST_LIMIT:
            issues += 1
            continue
        try:
            rows.append(_steam(node) if kind == "steam" else _epic(node))
        except (OSError, ValueError, UnicodeError, RecursionError):
            issues += 1
    return rows, issues


def installed_programs(root: Node, *, partial: bool = False, cancel: threading.Event | None = None,
                       leftovers: bool = False) -> Programs | None:
    """Match reports only to exact recorded folders; no extra install-folder scan or recursive registry walk.

    Read at most 1 MiB per recognized scanned game manifest, with snapshot/cloud/link guards, plus the
    fixed Windows Epic metadata location. Stop discards the result. Shared/nested installation folders
    can overlap; row totals must not be summed. Registrations omit some packaged/portable apps and
    reported sizes are estimates, never a promise of recoverable data.

    With ``leftovers``, also apply the leftover rules (``core.leftovers``) to the scan, judged against
    the uninstall registrations and recognised game manifests; they need at least one registration and a
    scan that was not interrupted.
    """
    registered = registered_programs(cancel=cancel)
    if registered is None:
        return None
    rows, issues = list(registered.rows), registered.issues
    for found in (_external_epic(cancel), _external_steam(cancel), _scanned_games(root, cancel)):
        if found is None:
            return None
        rows.extend(found[0])
        issues += found[1]
    rows = list({(row.source, row.name, row.version, os.path.normcase(row.location), row.reported): row
                 for row in rows}.values())
    wanted = {os.path.normcase(row.location) for row in rows if row.location}
    folders = {}
    # A combined scan's root has no path of its own; its sources do.
    stack = [root] if root.path is not None else [child for child in root.children
                                                  if child.is_dir and not child.is_link]
    while stack:
        if _stopped(cancel):
            return None
        give_way()
        node = stack.pop()
        key = os.path.normcase(os.path.normpath(node.path))
        if not node.is_link and key in wanted:
            folders[key] = node
        stack.extend(child for child in node.children if child.is_dir and not child.is_link)
    coverage = coverage_of(root, cancel=cancel)
    if coverage is None:
        return None
    matched = []
    for row in rows:
        node = folders.get(os.path.normcase(row.location))
        matched.append(replace(row, node=node, complete=not partial and node is not None and coverage.can_clean(node)))
    matched.sort(key=lambda row: (-(row.node.size if row.node is not None else row.reported or 0), row.name.casefold()))
    found = None
    if leftovers:
        # An interrupted scan may lack recent files, which would make a folder in use look untouched.
        found = _leftovers(root, rows if registered.rows and not partial else [], coverage, cancel)
        if found is None:
            return None
    return Programs(matched[:_ROW_LIMIT], len(matched), issues, found)


def _leftovers(root: Node, rows: list[Program], coverage: Coverage,
               cancel: threading.Event | None) -> Leftovers | None:
    """The leftover rules against the installed programs plus the Store packages; None when cancelled."""
    if not rows:
        return Leftovers([], 0, False)
    packages = store_packages(cancel=cancel)
    if packages is None:
        return None
    owners = [*rows, *(Program(name, "", "", "store", "", None) for name in packages)]
    return find_leftovers(root, owners, cancel=cancel, complete=coverage.can_clean)
