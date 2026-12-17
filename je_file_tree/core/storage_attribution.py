"""Disjoint application totals from scanned metadata. Categories never authorize removal."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import PurePath

from je_file_tree.core.app_storage import StorageRow, _APP_NAMES
from je_file_tree.core.cleanup import DETAILS
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.node import Node, PACE_EVERY
from je_file_tree.core.pacing import give_way
from je_file_tree.core.programs import Program

# Most-specific locations win over enclosing installation and profile folders.
_LOCATIONS = {
    "storage_sdk": {
        "Android SDK": ("android/sdk", "android-sdk"),
        ".NET": ("dotnet/sdk",),
        "Windows SDK": ("windows kits/10", "windows kits/8.1"),
        "Xcode": ("library/developer/coresimulator", "xcode.app/contents/developer/platforms"),
        "Rust": (".rustup/toolchains",),
    },
    "storage_runtime": {
        ".NET": ("dotnet/shared",),
        "Java": ("program files/java", "java/javavirtualmachines", "usr/lib/jvm"),
        "Python": ("appdata/local/programs/python",),
        "Node.js": (".nvm/versions/node", "appdata/roaming/nvm"),
    },
    "storage_game_update": {
        "Steam": ("steamapps/downloading", "steamapps/temp"),
        "Epic Games": ("epic games/launcher/vaultcache",),
    },
    "storage_models": {
        "Ollama": (".ollama/models",), "Hugging Face": (".cache/huggingface/hub",),
        "LM Studio": (".lmstudio/models",), "ComfyUI": ("comfyui/models",),
    },
    "storage_docker": {
        "Docker": ("var/lib/docker", "appdata/local/docker", "library/containers/com.docker.docker",
                   "docker/wsl", ".docker/desktop/vms"),
        "Podman": (".local/share/containers/storage",),
    },
    "storage_games": {
        "Steam": ("steamapps/common", "steamapps/workshop", "steamapps/shadercache"),
        "Epic Games": ("program files/epic games",),
        "Xbox": ("xboxgames",),
    },
    "storage_cloud": {
        "OneDrive": ("onedrive", "library/cloudstorage/onedrive-personal"),
        "Dropbox": ("dropbox",), "Google Drive": ("google drive", "google drive/my drive"),
        "iCloud": ("library/mobile documents/com~apple~clouddocs", "iclouddrive"),
    },
    "storage_system": {
        "Windows": ("system volume information", "windows.old", "windows/softwaredistribution/download"),
    },
    "storage_cache": {
        "Gradle": (".gradle/caches",), "pip": (".cache/pip", "appdata/local/pip/cache"),
        "npm": (".npm/_cacache", "appdata/local/npm-cache"),
    },
}
_DIRECT = {tuple(suffix.split("/")): (app, kind)
           for kind, apps in _LOCATIONS.items() for app, suffixes in apps.items() for suffix in suffixes}
_DEPTHS = sorted({len(parts) for parts in _DIRECT}, reverse=True)
_INSTALL = {"program files", "program files (x86)", "programs", "applications", "opt"}
_PROFILES = {"roaming", "local", "locallow", ".config", "application support", ".mozilla"}
_CACHES = {"cache", "cache_data", "code cache", "gpucache", "shadercache", "cacheddata", "cache2"}
_NAMES = _APP_NAMES | {"microsoft vs code": "VS Code", "google chrome": "Chrome", "mozilla firefox": "Firefox",
                       "microsoft edge": "Edge", "msedge": "Edge", "steam": "Steam", "ollama": "Ollama",
                       "firefox": "Firefox", "docker": "Docker", "com.microsoft.vscode": "VS Code"}
_DISKS = (".vhdx", ".vhd", ".vdi", ".vmdk", ".qcow2", ".avhdx", ".vmsn", ".vmem")
_KEEP = 6


@dataclass(slots=True)
class StoragePart:
    """One boundary in the scanned tree. Nested owners have their own, exclusive byte totals."""

    node: Node
    app: str
    kind: str
    candidate: bool = False
    size: int = 0
    named: int = 0
    allocated: int = 0
    files: int = 0

    def include(self, file: Node) -> None:
        """Mirror the scan's hard-link choice while retaining full named sizes for inspection."""
        self.size += file.accounted_size
        self.named += file.size
        self.allocated += file.accounted_allocated
        self.files += 1


@dataclass(frozen=True, slots=True)
class AppUsage:
    """Measured components of one app's visible storage."""

    app: str
    binary: int
    cache: int
    data: int
    other: int
    parts: list[StoragePart]

    @property
    def installation(self) -> str:
        """Only show installation paths observed in the scan."""
        return " · ".join(p.node.path for p in self.parts if p.kind == "storage_binary" and p.node.path)

    @property
    def unmatched_profile(self) -> bool:
        """A review hint, never proof that software has been removed."""
        return not self.installation and any(p.kind == "storage_data" for p in self.parts)

    @property
    def size(self) -> int:
        """Total accounted bytes, excluding any unrecognized paths."""
        return self.binary + self.cache + self.data + self.other


def _summarize(app: str, parts: list[StoragePart]) -> AppUsage:
    sizes: dict[str, int] = {}
    for part in parts:
        sizes[part.kind] = sizes.get(part.kind, 0) + part.size
    return AppUsage(app, sizes.pop("storage_binary", 0), sizes.pop("storage_cache", 0),
                    sizes.pop("storage_data", 0), sum(sizes.values()), parts)


def _disk(node: Node, owner: StoragePart | None) -> tuple[str, str] | None:
    name = node.name.casefold()
    if not name.endswith(_DISKS):
        return None
    parent = str(PurePath(node.path).parent).casefold().replace("\\", "/")
    if "/docker/" in parent + "/" or name == "docker_data.vhdx":
        return "Docker", "storage_docker"
    if name == "ext4.vhdx" and ("/wsl/" in parent + "/" or "/packages/" in parent):
        return "WSL", "storage_wsl"
    if name.endswith((".vmsn", ".avhdx", ".vmem")) or "/snapshots/" in parent + "/":
        return "VM", "storage_snapshot"
    if owner and owner.kind == "storage_docker":
        return owner.app, owner.kind
    return "VM", "storage_vm"


def _profile(parts: tuple[str, ...], name: str) -> tuple[str, str] | None:
    leaf = parts[-1]
    parent = parts[-2] if len(parts) > 1 else ""
    app = _NAMES.get(leaf.removesuffix(".app"), name)
    if (parent in _INSTALL and (parent != "programs" or parts[-3:-1] == ("local", "programs"))
            and leaf not in ("google", "microsoft", "common files", "programs")):
        return app, "storage_binary"
    if (parent in _PROFILES and leaf not in ("programs", "google", "microsoft", "packages")
            and (parent not in ("roaming", "local", "locallow") or parts[-3:-1] == ("appdata", parent))):
        return app, "storage_data"
    if parent in (".cache", "caches"):
        return app, "storage_cache"
    return _vendor(parts, parent, app, name)


def _vendor(parts, parent, app, name):
    leaf = parts[-1]
    if parent in ("google", "microsoft") and leaf in _NAMES:
        if any(part in _INSTALL for part in parts[:-2]):
            return app, "storage_binary"
        if "appdata" in parts or "application support" in parts:
            return app, "storage_data"
    if leaf.startswith("onedrive - ") or parent == "cloudstorage":
        return name, "storage_cloud"
    return None


def _directory(parts: tuple[str, ...], name: str, owner: StoragePart | None) -> tuple[str, str] | None:
    for length in _DEPTHS:
        if location := _DIRECT.get(parts[-length:]):
            return location
    if owner and owner.kind in ("storage_runtime", "storage_game_update"):
        return (owner.app, owner.kind) if len(parts) > 1 and parts[-2] in (
            "java", "javavirtualmachines", "jvm", "python", "node", "nvm", "downloading", "temp",
            "microsoft.netcore.app", "microsoft.aspnetcore.app", "microsoft.windowsdesktop.app") else None
    if owner and parts[-1] in _CACHES and owner.kind != "storage_system":
        return owner.app, "storage_cache"
    if owner and owner.kind in ("storage_system", "storage_models", "storage_games", "storage_sdk", "storage_docker"):
        if len(parts) > 1 and parts[-2] in ("hub", "common", "sdk", "platforms", "docker", "models", "snapshots"):
            return owner.app, owner.kind
        return None
    return _profile(parts, name)


def _owner(node: Node, parts: tuple[str, ...], parent: StoragePart | None,
           row: StorageRow | None, installed: str | None = None) -> StoragePart | None:
    if row:
        app = row.app or (parent.app if parent else "") or "—"
        details = DETAILS.get(row.rule)
        is_cache = row.rule == "cache_media" or (details is not None and details.category == "cache")
        kind = "storage_cache" if is_cache else "storage_data"
        return StoragePart(node, app, kind, candidate=not row.informational)
    if parent and parent.candidate:
        return None
    if node.is_dir:
        name = PurePath(node.name).name if node.parent is None or not node.parent.name else node.name
        location = _directory(parts, name, parent)
    else:
        location = _disk(node, parent)
    if installed and (not location or location[1] == "storage_binary"):
        name = _NAMES.get(installed.casefold(), installed)
        return StoragePart(node, name, "storage_binary")
    return StoragePart(node, *location) if location else None


def _installed(programs: tuple[Program, ...]) -> dict[Node, str]:
    """Do not allocate one shared installation directory to two products."""
    owners: dict[Node, set[str]] = {}
    for program in programs:
        if program.node is not None and program.name:
            owners.setdefault(program.node, set()).add(program.name)
    return {node: next(iter(names)) for node, names in owners.items() if len(names) == 1}



def attribute_storage(root: Node, rows: list[StorageRow], policy: CleanupPolicy,
                      cancel: threading.Event, *, programs: tuple[Program, ...] = ()) -> list[AppUsage] | None:
    """Classify each file exactly once under its nearest recognized owner, from scan data alone."""
    matched = {row.node: row for row in rows}
    installed = _installed(programs)
    apps: dict[str, list[StoragePart]] = {}
    stack: list[tuple[Node, tuple[str, ...], StoragePart | None]] = [(root, (), None)]
    count = 0
    while stack:
        node, parent, owner = stack.pop()
        give_way()
        if cancel.is_set():
            return None
        if node.error or node.is_link or policy.excludes(node):
            continue
        if not node.name:
            stack.extend((child, (), None) for child in node.children)
            continue
        parts = ((*parent, node.name.casefold())[-_KEEP:] if parent else
                 tuple(s.casefold() for s in PurePath(node.path).parts[-_KEEP:]))
        if new := _owner(node, parts, owner, matched.get(node), installed.get(node)):
            owner = new
            apps.setdefault(new.app, []).append(new)
        for child in node.children:
            count += 1
            if count % PACE_EVERY == 0:
                give_way()
                if cancel.is_set():
                    return None
            if child.is_dir:
                stack.append((child, parts, owner))
                continue
            if child.error or child.is_link or policy.excludes(child):
                continue
            if new := _owner(child, parts, owner, matched.get(child)):
                apps.setdefault(new.app, []).append(new)
                new.include(child)
            elif owner is not None:
                owner.include(child)
    return [_summarize(name, parts) for name, parts in apps.items()] if not cancel.is_set() else None
