"""Clean-up suggestions: known places whose contents can usually go, and empty folders.

The rules are data (``RULES``): folders are recognised by the end of their path (``AppData/Local/Temp``,
``Google/Chrome/User Data/*/Cache``; ``*`` and ``?`` within a name, case ignored; a leading ``/``
anchors at the file-system root), files by their name (``*.dmp``). A rule can also ask for a sign
next to the folder (``target`` beside ``Cargo.toml``), for files inside a folder of some name
(installers in ``Downloads``) and for files unchanged for some days. A matching folder is suggested
as a whole and not looked into further. Nothing here deletes anything: the window moves what the
user picks to the Recycle Bin, asking first.
"""

from __future__ import annotations

import fnmatch
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import PurePath
from typing import TYPE_CHECKING

from je_file_tree.core.cleanup_index import CleanupIndex, Decision
from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.node import PACE_EVERY, Node, outermost
from je_file_tree.core.pacing import give_way, stopped

if TYPE_CHECKING:
    from je_file_tree.core.cleanup_policy import CleanupPolicy
    from je_file_tree.core.custom_rules import Guard

EMPTY_FOLDERS = "empty_folders"
STALE_WORKTREES = "stale_worktrees"
CUSTOM_PREFIX = "custom:"  # the groups of rules the user wrote (core.custom_rules)
_DAY = 86400.0
_REBUILD_NAMES_CACHE = 32
_MIN_GITDIR_SIZE = 20
_GITDIR_LIMIT = 4096
_TEMP_FILE_MIN_SIZE = 1024 * 1024  # loose files inside an active system Temp must be >= 1 MiB
_WORKTREE_CONTAINERS = frozenset({"worktrees", ".worktrees", "archived-worktrees", "git-worktrees"})
_GIT_NAME_LENGTH = 4
_AI_DESKTOP_APPS = ("Claude", "Cursor", "Windsurf", "Antigravity", "LM Studio", "Kiro", "Trae", "CherryStudio", "Jan")
_AI_ELECTRON_CACHES = ("Cache/Cache_Data", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache",
                       "DawnWebGPUCache", "CachedData", "CachedExtensionVSIXs", "logs")
_AI_TEMP_PREFIXES = ("claude*", "codex*", "cursor*", "gemini*", "antigravity*", "windsurf*", "aider*", "lmstudio*")
_PACKAGE_JSON = "package.json"
_PYPROJECT_TOML = "pyproject.toml"
_SETUP_PY = "setup.py"


class CleanupRisk(StrEnum):
    """The visible tier. Only LOW may start checked, PROTECTED is inspection only."""

    LOW = "low"
    CONFIRM = "confirm"
    MANUAL = "manual"
    PROTECTED = "protected"


@dataclass(frozen=True, slots=True)
class RuleDetails:
    """Stable explanation keys, minimum age and risk. Manual rules are never prechecked."""

    category: str = "temporary"
    minimum_age: float = 0
    risk: str = "manual"
    evidence: str = "manual"
    rebuild: str = "manual"
    rebuildable: bool = False

    @property
    def level(self) -> CleanupRisk:
        """Distinguish regenerable compiler and download caches without weakening manual review."""
        if self.risk == "manual" and self.evidence in {"compiler_cache", "dev_caches", "package_caches"}:
            return CleanupRisk.CONFIRM
        return CleanupRisk(self.risk)


@dataclass(frozen=True, slots=True)
class Rule:
    """One kind of clean-up: what to recognise and the group (``key``) it lands in."""

    key: str
    folders: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    beside: tuple[str, ...] = ()
    in_folder: str | None = None
    details: RuleDetails = field(default_factory=RuleDetails)

    @property
    def rebuildable(self) -> bool:
        """Whether the application can recreate these generated files."""
        return self.details.rebuildable


DETAILS = {
    "temp": RuleDetails("temporary", 7, "manual", "temp", "temp"),
    "ai_temp": RuleDetails("temporary", 3, "manual", "ai_temp", "ai_temp"),
    STALE_WORKTREES: RuleDetails("workspace", 3, "manual", STALE_WORKTREES, STALE_WORKTREES),
    "updater_and_logs": RuleDetails("temporary", 3, "manual", "updater_and_logs", "updater_and_logs"),
    "browser_cache": RuleDetails("cache", 7, "low", "browser_cache", "browser_cache", True),
    "thumbnails": RuleDetails("cache", 7, "low", "thumbnails", "thumbnails", True),
    "crash_dumps": RuleDetails("application_state", 30, "manual", "crash_dumps", "crash_dumps"),
    "unity_upm": RuleDetails("cache", 30, "manual", "unity_upm", "unity_upm", True),
    "teams_web": RuleDetails("cache", 30, "manual", "teams_web", "teams_web", True),
    "game_cache": RuleDetails("cache", 30, "manual", "game_cache", "game_cache", True),
    "compiler_cache": RuleDetails("cache", 30, "manual", "compiler_cache", "compiler_cache", True),
    "package_caches": RuleDetails("cache", 30, "manual", "package_caches", "package_caches", True),
    "offline_cache": RuleDetails("application_state", 30, "manual", "offline_cache", "offline_cache"),
    "app_caches": RuleDetails("cache", 7, "low", "app_caches", "app_caches", True),
    "shader_caches": RuleDetails("cache", 7, "low", "shader_caches", "shader_caches", True),
    "dev_caches": RuleDetails("cache", 30, "manual", "dev_caches", "dev_caches", True),
    "build_output": RuleDetails("build", 7, "manual", "build_output", "build_output", True),
    "old_installers": RuleDetails("downloads", 90, "manual", "old_installers", "old_installers"),
    EMPTY_FOLDERS: RuleDetails("application_state", 7, "manual", "empty_folders", "empty_folders"),
}


RULES: tuple[Rule, ...] = (
    # The temporary folders are patterns that paths are compared with; nothing is written to them.
    Rule("temp", details=DETAILS["temp"],
         folders=("AppData/Local/Temp", "Windows/Temp", "/tmp", "/var/tmp",  # noqa: S108  # NOSONAR
                  "/private/var/folders/*/*/T")),
    # AI coding tools, desktop clients and local ML caches/temp folders; model weights and configs stay out.
    Rule("ai_temp", details=DETAILS["ai_temp"], folders=(
        ".claude/debug", ".claude/shell-snapshots", ".claude/session-env", ".claude/paste-cache",
        ".claude/image-cache", ".claude/cache", ".claude/tmp", ".claude/temp", ".claude/telemetry",
        ".cache/claude", ".cache/claude-cli-nodejs", "Library/Logs/Claude",
        "Library/Caches/com.anthropic.claudefordesktop*",
        ".codex/tmp", ".codex/temp", ".codex/cache", ".codex/log", ".codex/logs", ".codex/shell_snapshots",
        "AppData/Local/Packages/OpenAI.ChatGPT-Desktop_*/TempState",
        "Library/Caches/com.openai.chat*", "Library/Logs/com.openai.chat*",
        ".gemini/tmp", ".gemini/cache", ".gemini/logs",
        ".gemini/antigravity/scratch", ".gemini/antigravity/brain/*/scratch",
        ".gemini/antigravity/browser_recordings", ".gemini/antigravity/logs", ".gemini/antigravity/cache",
        ".gemini/antigravity-cli/scratch", ".gemini/antigravity-cli/brain/*/scratch",
        ".gemini/antigravity-cli/browser_recordings", ".gemini/antigravity-cli/logs", ".gemini/antigravity-cli/cache",
        ".cursor/tmp", ".cursor/temp", ".cursor/cache", ".cursor/logs",
        "AppData/Local/cursor-updater", "Library/Caches/cursor-updater",
        ".codeium/logs", ".codeium/cache",
        ".codeium/windsurf/logs", ".codeium/windsurf/cache", ".codeium/windsurf/cascade/tmp",
        ".copilot/logs", ".copilot/tmp", ".copilot/cache",
        ".continue/logs", ".continue/cache", ".continue/index",
        ".opencode/cache", ".opencode/logs", ".opencode/tmp", ".cache/opencode", ".local/share/opencode/log",
        ".aider.tags.cache.v*", ".local/state/goose/logs", ".cache/goose",
        *(f"{base}/{app}/{place}" for base in ("AppData/Roaming", "Library/Application Support", ".config")
          for app in _AI_DESKTOP_APPS for place in _AI_ELECTRON_CACHES),
        ".lmstudio/logs", ".lmstudio/tmp", ".lmstudio/.internal/tmp", ".cache/lm-studio",
        ".ollama/logs", "AppData/Local/Ollama/logs", "AppData/Local/Ollama/updates",
        "ComfyUI/temp", ".cache/huggingface/xet", ".cache/huggingface/datasets",
        ".cache/torch", ".cache/triton", ".triton/cache", ".cache/vllm", ".cache/whisper",
        ".cache/tiktoken", ".cache/openai", ".cache/anthropic",
        ".cache/ms-playwright", "AppData/Local/ms-playwright", "Library/Caches/ms-playwright",
        # Read-only path patterns matched against scanned paths; nothing is created or written here.
        *(f"{base}/{name}" for base in ("AppData/Local/Temp", "/tmp") for name in _AI_TEMP_PREFIXES),  # noqa: S108  # NOSONAR
    )),
    # Linked Git worktree checkouts untouched for days (recognised by their .git pointer file).
    Rule(STALE_WORKTREES, details=DETAILS[STALE_WORKTREES]),
    # Auto-updater leftovers, store app TempState and rolling tool logs that quietly accumulate space.
    Rule("updater_and_logs", details=DETAILS["updater_and_logs"], folders=(
        "AppData/Local/SquirrelTemp", "AppData/Local/*/SquirrelTemp",
        "AppData/Local/*-updater", "Library/Caches/*-updater",
        "AppData/Local/Packages/*/TempState",
        "AppData/Roaming/Code/logs", ".config/Code/logs", "Library/Application Support/Code/logs",
        "AppData/Local/JetBrains/*/log", "Library/Logs/JetBrains", ".cache/JetBrains/*/log",
        ".cache/Google/AndroidStudio*/log", "Library/Logs/Google/AndroidStudio*",
        ".npm/_logs", "AppData/Roaming/Code - Insiders/logs", ".config/Code - Insiders/logs",
        "Library/Application Support/Code - Insiders/logs", "AppData/Local/Google/AndroidStudio*/log",
        "AppData/Local/Docker/log", "AppData/Local/Android/Sdk/temp",
    )),
    # Web applications can keep offline content here. Never preselect it as a web cache.
    Rule("offline_cache", details=DETAILS["offline_cache"], folders=(
        *(f"AppData/Local/{vendor}User Data/*/Service Worker/CacheStorage" for vendor in ("*/", "*/*/")),
        *(f"{base}/{vendor}Service Worker/CacheStorage"
          for base in ("AppData/Roaming", "AppData/Local", "Library/Application Support", ".config")
          for vendor in ("*/", "*/*/")))),
    Rule("browser_cache", details=DETAILS["browser_cache"], folders=(
        *(f"AppData/Local/{browser}/User Data/{profile}/Shared Dictionary/cache"
          for browser in ("Google/Chrome", "Microsoft/Edge") for profile in ("Default", "Profile *")),
        "Google/Chrome/User Data/*/Cache", "Google/Chrome/User Data/*/Code Cache",
        "Google/Chrome/User Data/*/GPUCache", "Microsoft/Edge/User Data/*/Cache",
        "Microsoft/Edge/User Data/*/Code Cache", "BraveSoftware/Brave-Browser/User Data/*/Cache",
        "Mozilla/Firefox/Profiles/*/cache2", ".cache/google-chrome/*/Cache", ".cache/chromium/*/Cache",
        ".cache/mozilla/firefox/*/cache2", "Library/Caches/Google/Chrome/*/Cache",
        "Library/Caches/Firefox/Profiles/*/cache2",
        # Every Chromium-based browser keeps the same profile layout (Vivaldi, Opera, Yandex, Brave…).
        *(f"AppData/Local/{vendor}User Data/{place}" for vendor in ("*/", "*/*/")
          for place in ("*/Cache", "*/Code Cache", "*/GPUCache",
                        "ShaderCache", "GrShaderCache", "GraphiteDawnCache")),
        *(f"{base}/{profile}/{cache}" for base in (
            ".cache/google-chrome", ".cache/chromium", ".cache/microsoft-edge", ".cache/vivaldi",
            ".cache/BraveSoftware/Brave-Browser", "Library/Caches/Google/Chrome", "Library/Caches/Microsoft Edge",
            "Library/Caches/BraveSoftware/Brave-Browser", "Library/Caches/Vivaldi", "Library/Caches/Chromium",
        ) for profile in ("Default", "Profile *") for cache in ("Code Cache", "GPUCache")),
        "Library/Caches/Vivaldi/*/Cache", "Library/Caches/Chromium/*/Cache", ".cache/microsoft-edge/*/Cache",
        "AppData/Roaming/Opera Software/*/Cache", "AppData/Roaming/Opera Software/*/Code Cache",
        ".cache/BraveSoftware/*/*/Cache", ".cache/vivaldi/*/Cache", "Library/Caches/com.apple.Safari",
        "Library/Caches/Microsoft Edge/*/Cache", "Library/Caches/BraveSoftware/*/*/*/Cache")),
    Rule("thumbnails", details=DETAILS["thumbnails"], folders=(".cache/thumbnails",),
         files=("thumbcache_*.db", "iconcache_*.db"), in_folder="Explorer"),
    Rule("crash_dumps", details=DETAILS["crash_dumps"],
         folders=("AppData/Local/CrashDumps", "Library/Logs/DiagnosticReports",
                  "AppData/Local/Microsoft/Windows/WER/ReportArchive",
                  "AppData/Local/Microsoft/Windows/WER/ReportQueue",
                  "ProgramData/Microsoft/Windows/WER/ReportArchive", "ProgramData/Microsoft/Windows/WER/ReportQueue",
                  "AppData/Local/*/Crashpad/reports", "AppData/Local/*/*/Crashpad/reports",
                  "AppData/Roaming/*/Crashpad/reports", "Library/Application Support/*/Crashpad/completed",
                  "/var/lib/systemd/coredump", "/var/crash"),
         files=("*.dmp",)),
    Rule("unity_upm", details=DETAILS["unity_upm"], folders=(
        "AppData/Local/Unity/cache/upm/db", "Library/Caches/Unity/upm/db", ".cache/Unity/upm/db")),
    Rule("teams_web", details=DETAILS["teams_web"], folders=tuple(
        "AppData/Local/Packages/MSTeams_8wekyb3d8bbwe/LocalCache/Microsoft/MSTeams/EBWebView/WV2Profile_tfw/"
        + cache for cache in ("Code Cache", "GPUCache", "Cache/Cache_Data"))),
    Rule("game_cache", details=DETAILS["game_cache"], folders=(
        "AppData/Local/UnrealEngine/Common/DerivedDataCache", "ProgramData/Blizzard Entertainment/Battle.net/Cache",
        "Library/ShaderCache", ".godot/imported")),
    Rule("compiler_cache", details=DETAILS["compiler_cache"], folders=(
        ".cache/deno/gen", "Library/Caches/deno/gen", "AppData/Local/deno/gen",
        ".gradle/caches/transforms-3", ".gradle/caches/transforms-4")),
    Rule("compiler_cache", details=DETAILS["compiler_cache"], folders=(".cxx",),
         beside=("build.gradle", "build.gradle.kts")),
    Rule("package_caches", details=DETAILS["package_caches"], folders=(
        "AppData/Local/pip/Cache", ".cache/pip", "Library/Caches/pip", "AppData/Local/npm-cache",
        "AppData/Roaming/npm-cache", ".npm/_cacache", "AppData/Local/Yarn/Cache", ".cache/yarn",
        "Library/Caches/Yarn",
        ".local/share/NuGet/v3-cache", ".cache/pip-tools", "Library/Caches/pip-tools",
        "AppData/Local/pip-tools/Cache", ".cache/pdm", "Library/Caches/pdm", "AppData/Local/pdm/Cache",
        "Library/Caches/Homebrew/downloads", ".cache/Homebrew/downloads",
        ".cache/pre-commit", ".gradle/caches/build-cache-1", ".gradle/caches/*/kotlin-dsl",
        "AppData/Local/NuGet/v3-cache", ".cargo/registry/cache",
        "AppData/Local/uv/cache", ".cache/uv", "Library/Caches/uv",
        "AppData/Local/pypoetry/Cache", ".cache/pypoetry", "Library/Caches/pypoetry",
        "AppData/Local/Yarn/Berry/cache", ".yarn/berry/cache", "AppData/Local/pnpm-cache", ".cache/pnpm",
        "Library/Caches/pnpm", ".bun/install/cache", "AppData/Local/Composer", ".cache/composer",
        "go/pkg/mod/cache/download", "AppData/Local/NuGet/plugins-cache",
        "AppData/Local/node-gyp/Cache", ".cache/node-gyp", "Library/Caches/node-gyp",
        "AppData/Local/electron/Cache", ".cache/electron", "Library/Caches/electron",
        "AppData/Local/electron-builder/Cache", ".cache/electron-builder", "Library/Caches/electron-builder")),
    # Caches that programs fill as they run and fill again when they need them. Most are the Chromium
    # disk cache of Electron programs (Visual Studio Code, Discord, Slack, Teams…), recognised by the
    # cache folders Chromium names itself; a folder merely called "Cache" is never enough.
    Rule("app_caches", details=DETAILS["app_caches"], folders=(
        *(f"{base}/{vendor}{place}" for base in ("AppData/Roaming", "AppData/Local", "Library/Application Support",
                                                 ".config")
          for vendor in ("*/", "*/*/")
          for place in ("Cache/Cache_Data", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache",
                        "DawnWebGPUCache")),
        *(f"{base}/Code - Insiders/{cache}" for base in (
            "AppData/Roaming", ".config", "Library/Application Support",
        ) for cache in ("CachedData", "CachedExtensionVSIXs")),
        *(f"AppData/Local/{vendor}/EBWebView/{profile}/{cache}"
          for vendor in ("*", "*/*", "*/*/*") for profile in ("Default", "Profile *")
          for cache in ("Cache/Cache_Data", "Code Cache", "GPUCache")),
        "AppData/Roaming/Code/CachedConfigurations", "AppData/Roaming/VSCodium/CachedExtensionVSIXs",
        "Library/Caches/us.zoom.xos",
        "AppData/Roaming/Code/CachedData", "AppData/Roaming/Code/CachedExtensionVSIXs",
        ".config/Code/CachedData", "Library/Application Support/Code/CachedData",
        "AppData/Roaming/Microsoft/Teams/Cache", "AppData/Local/Microsoft/Windows/INetCache",
        "AppData/Local/Packages/*/AC/INetCache", "AppData/Local/Spotify/Data", "Library/Caches/com.spotify.client",
        ".cache/spotify", "AppData/Local/Steam/htmlcache", "Steam/appcache/httpcache",
        "AppData/Local/EpicGamesLauncher/Saved/webcache*")),
    # Compiled graphics shaders; the driver or game compiles them again, so the first start may be slower.
    Rule("shader_caches", details=DETAILS["shader_caches"], folders=(
        "AppData/Local/NVIDIA/DXCache", "AppData/Local/NVIDIA/GLCache",
        "AppData/LocalLow/NVIDIA/PerDriverVersion/DXCache", "AppData/LocalLow/NVIDIA/PerDriverVersion/GLCache",
        "AppData/Local/NVIDIA Corporation/NV_Cache", "AppData/Local/D3DSCache",
        "AppData/Local/AMD/DxCache", "AppData/Local/AMD/DxcCache", "AppData/Local/AMD/GLCache",
        "AppData/Local/AMD/VkCache", "AppData/Local/Intel/ShaderCache", "Steam/steamapps/shadercache",
        ".cache/mesa_shader_cache", ".cache/mesa_shader_cache_db",
        "AppData/Local/AMD/Dx9Cache", "AppData/Local/AMD/OglCache", ".cache/mesa_shader_cache_sf",
        ".cache/nvidia/GLCache", ".nv/GLCache")),
    # Indexes and intermediate builds of development tools; the tool builds them again, which takes time.
    Rule("dev_caches", details=DETAILS["dev_caches"], folders=(
        "Library/Caches/com.apple.dt.Xcode",
        "AppData/Local/JetBrains/*/caches", ".cache/JetBrains/*/caches", "Library/Caches/JetBrains/*/caches",
        "AppData/Local/Google/AndroidStudio*/caches", "Library/Caches/Google/AndroidStudio*/caches",
        "Library/Caches/Google/AndroidStudio*/index",
        "AppData/Local/Microsoft/vscode-cpptools/ipch", ".cache/vscode-cpptools/ipch",
        "Library/Caches/vscode-cpptools/ipch", "Library/Developer/Xcode/DerivedData",
        "Library/Developer/CoreSimulator/Caches", "AppData/Local/go-build", ".cache/go-build",
        "Library/Caches/go-build", "AppData/Local/Microsoft/VisualStudio/*/ComponentModelCache",
        *(f"{base}/{app}/CachedExtensionVSIXs" for base in (".config", "Library/Application Support")
          for app in ("Code", "VSCodium")),
        ".cache/bazel", "AppData/Local/bazel", ".cache/sccache", "AppData/Local/Mozilla/sccache", ".cache/ccache",
        ".cache/zig", "AppData/Local/zig", ".android/cache", ".android/build-cache",
        ".cache/cypress", "AppData/Local/Cypress/Cache", "Library/Caches/Cypress",
        ".cache/JetBrains/*/index", "AppData/Local/JetBrains/*/index", "Library/Caches/JetBrains/*/index",
        ".cache/Google/AndroidStudio*/caches", ".cache/Google/AndroidStudio*/index",
        "AppData/Local/Google/AndroidStudio*/index", "Library/Caches/Mozilla.sccache",
        ".cache/puppeteer", "AppData/Local/puppeteer")),
    Rule("build_output", details=DETAILS["build_output"], folders=(
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")),
    Rule("build_output", details=DETAILS["build_output"],
         folders=("node_modules", ".next", ".nuxt", ".turbo", ".parcel-cache", ".svelte-kit", ".nyc_output",
                  ".vite", ".astro", ".docusaurus"),
         beside=(_PACKAGE_JSON,)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".stack-work",), beside=("stack.yaml",)),
    Rule("build_output", details=DETAILS["build_output"], folders=("dist-newstyle",), beside=("cabal.project",)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".xwin-cache",), beside=("Cargo.toml",)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".elixir_ls",), beside=("mix.exs",)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".build",), beside=("Package.swift",)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".zig-cache", "zig-cache"), beside=("build.zig",)),
    Rule("build_output", details=DETAILS["build_output"], folders=("_build",), beside=("mix.exs", "dune-project")),
    Rule("build_output", details=DETAILS["build_output"], folders=(".angular/cache",),
         beside=("angular.json", _PACKAGE_JSON)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".tox", ".nox"),
         beside=("tox.ini", "noxfile.py", _PYPROJECT_TOML)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".eggs", "*.egg-info"),
         beside=(_PYPROJECT_TOML, _SETUP_PY, "setup.cfg")),
    Rule("build_output", details=DETAILS["build_output"], folders=("target",), beside=("Cargo.toml", "pom.xml")),
    Rule("build_output", details=DETAILS["build_output"], folders=("build", "dist"),
         beside=(_PYPROJECT_TOML, _SETUP_PY, _PACKAGE_JSON)),
    Rule("build_output", details=DETAILS["build_output"], folders=(".venv", "venv"),
         beside=(_PYPROJECT_TOML, _SETUP_PY, "setup.cfg", "requirements.txt")),
    Rule("build_output", details=DETAILS["build_output"], folders=(".gradle",),
         beside=("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")),
    Rule("build_output", details=DETAILS["build_output"], folders=(".conda", "conda-env"),
         beside=("environment.yml", "environment.yaml")),
    Rule("build_output", details=DETAILS["build_output"], folders=(".dart_tool",), beside=("pubspec.yaml",)),
    Rule("build_output", details=DETAILS["build_output"], folders=("cmake-build-*",), beside=("CMakeLists.txt",)),
    Rule("old_installers", details=DETAILS["old_installers"],
         files=("*.msi", "*.msix", "*.exe", "*.dmg", "*.pkg", "*.deb", "*.rpm"), in_folder="Downloads"),
)


@dataclass(frozen=True, slots=True)
class CleanupGroup:
    """The entries one kind of clean-up found, the largest first, and their total size."""

    key: str
    nodes: list[Node]
    size: int
    details: RuleDetails = field(default_factory=RuleDetails)


@dataclass(slots=True)
class CleanupExpiry:
    """Earliest point when an otherwise unchanged candidate needs another age check."""

    deadline: float = float("inf")

    def include(self, timestamp: float) -> None:
        """Retain a conservative deadline across all observed rules."""
        self.deadline = min(self.deadline, timestamp)


def find_cleanup(root: Node, *, rules: tuple[Rule, ...] = RULES, now: float | None = None,  # noqa: PLR0913
                 cancel: threading.Event | None = None, coverage: Coverage | None = None,
                 policy: CleanupPolicy | None = None, expiry: CleanupExpiry | None = None,
                 index: CleanupIndex | None = None) -> list[CleanupGroup] | None:
    """The clean-up groups beneath ``root`` (empty folders included), the largest group first.

    When captured, a file access within the last day protects its entire candidate.
    None when ``cancel`` is set before the walk is done.
    """
    rules = rules if policy is None else policy.rules()
    now = time.time() if now is None else now
    matcher = _Matcher(rules, now, policy.guard() if policy is not None else None, expiry)
    blocked, omitted = _policy_boundaries(root, policy, cancel, index)
    coverage = coverage or coverage_of(root, cancel=cancel)
    if coverage is None:
        return None
    found = _walk(root, matcher, cancel, coverage, blocked, omitted, index)
    if found is None:
        return None
    claimed = {id(node) for nodes in found.values() for node in nodes}
    found = _check_activity(found, now - _DAY, cancel, expiry, index)
    if found is None:
        return None
    empty_setting = policy.setting(EMPTY_FOLDERS) if policy is not None else None
    empty_age = empty_setting.minimum_age if empty_setting else DETAILS[EMPTY_FOLDERS].minimum_age
    empty = [] if empty_setting is not None and not empty_setting.enabled else [
        folder for folder in empty_folders(root, protect_personal=True, index=index)
        if folder not in blocked and folder not in omitted
        and id(folder) not in claimed and not _inside(folder, claimed) and matcher.old_enough(folder, empty_age)]
    if cancel is not None and cancel.is_set():
        return None
    if empty:
        found[EMPTY_FOLDERS] = empty
    details = {rule.key: rule.details for rule in rules} | {
        EMPTY_FOLDERS: replace(DETAILS[EMPTY_FOLDERS], minimum_age=empty_age)}
    groups = [CleanupGroup(key, sorted(nodes, key=lambda node: -node.size), sum(node.size for node in nodes),
                           details[key])
              for key, nodes in found.items()]
    groups.sort(key=lambda group: (-group.size, group.key))
    return groups


def _check_activity(found: dict[str, list[Node]], cutoff: float, cancel: threading.Event | None,
                    expiry: CleanupExpiry | None, index: CleanupIndex | None) -> dict[str, list[Node]] | None:
    """Recheck all files, but skip the contents of previously verified unchanged directory candidates."""
    if index is None or not index.inactive:
        verified = _inactive_candidates(found, cutoff, cancel, expiry)
    else:
        pending = {key: [node for node in entries if index.inactive.get(node) != key]
                   for key, entries in found.items()}
        checks = _inactive_candidates(pending, cutoff, cancel, expiry)
        if checks is None:
            return None
        approved = {node for entries in checks.values() for node in entries}
        verified = {}
        for key, entries in found.items():
            current = [node for node in entries if node in approved or index.inactive.get(node) == key]
            if current:
                verified[key] = current
    if index is not None and verified is not None:
        index.inactive = {node: key for key, entries in verified.items() for node in entries if node.is_dir}
    return verified


_PERSONAL = {
    "library/application support/mobilesync/backup": "cache_backup",
    "appdata/roaming/apple computer/mobilesync/backup": "cache_backup",
    "apple/mobilesync/backup": "cache_backup",
    "library/containers/com.apple.mail/data/library/mail downloads": "cache_mail",
}


def personal_storage(path: str) -> str | None:
    """Known device backup and mail attachment roots, including scans begun within them."""
    normalized = "/" + PurePath(path).as_posix().casefold() + "/"
    return next((key for pattern, key in _PERSONAL.items() if "/" + pattern + "/" in normalized), None)


def personal_storage_root(folder: Node) -> str | None:
    """Recognize personal folders and scans rooted inside one without building every path."""
    if folder.parent is not None and folder.parent.name and folder.name.casefold() not in ("backup", "mail downloads"):
        return None
    path = folder.path
    return personal_storage(path) if path is not None else None


_PRIVATE_FILES = frozenset({"login data", "login data for account", "cookies", "cookies.sqlite",
                            "logins.json", "key4.db", "bookmarks", "local state", "credentials.json",
                            "id_rsa", "id_ed25519"})
_PRIVATE_DIRS = frozenset({".ssh", ".gnupg", "localhistory", "indexeddb"})


def private_path(path: str) -> bool:
    """Keep protected data even when the scan starts below the personal storage boundary."""
    return (personal_storage(path) is not None
            or any(part.casefold() in _PRIVATE_DIRS for part in PurePath(path).parts))


def _sensitive(entry: Node) -> bool:
    """Keep a whole candidate if it contains account data, browser stores or IDE local history."""
    if entry.is_dir:
        return entry.name.casefold() in _PRIVATE_DIRS or personal_storage_root(entry) is not None
    return entry.name.casefold() in _PRIVATE_FILES


def _inactive_candidates(found: dict[str, list[Node]], cutoff: float,
                         cancel: threading.Event | None, expiry: CleanupExpiry | None) -> dict[str, list[Node]] | None:
    """Matched trees are disjoint. Visit each file at most once, using only the scanned metadata."""
    inactive: dict[str, list[Node]] = defaultdict(list)
    visited = 0
    for key, candidates in found.items():
        for candidate in candidates:
            path = candidate.path
            if path and private_path(path):
                continue
            for entry in candidate.iter_nodes():
                if visited % PACE_EVERY == 0:
                    give_way()
                    if stopped(cancel):
                        return None
                visited += 1
                if _sensitive(entry):
                    break
                if not entry.is_dir and (accessed := entry.accessed) is not None and accessed > cutoff:
                    if expiry is not None:
                        expiry.include(accessed + _DAY)
                    break
            else:
                inactive[key].append(candidate)
    return None if stopped(cancel) else inactive


@dataclass(slots=True)
class _WalkContext:
    """Shared read-only walk inputs and accumulated matches."""

    matcher: _Matcher
    found: dict[str, list[Node]]
    coverage: Coverage
    blocked: set[Node]
    omitted: set[Node]
    files: dict[str, tuple[Node, str | None]] | None = None
    cancel: threading.Event | None = None


def _walk(root: Node, matcher: _Matcher, cancel: threading.Event | None,
          coverage: Coverage, blocked: set[Node], omitted: set[Node],
          index: CleanupIndex | None) -> dict[str, list[Node]] | None:
    """Every entry beneath ``root`` a rule matches, by group; None when cancelled."""
    context = _WalkContext(matcher, defaultdict(list), coverage, blocked, omitted, cancel=cancel)
    stack: list[tuple[Node, tuple[str, ...], bool]] = (
        [(child, _parts(child.path), True) for child in root.children
         if child.is_dir and not child.is_link and child.error is None]
        if root.path is None else [(root, _parts(root.path), True)]
    )
    while stack:
        if stopped(cancel):
            return None
        give_way()
        folder, parts, is_root = stack.pop()
        if folder not in omitted:
            if index is None:
                stack.extend(_visit(folder, parts, context, is_root))
            else:
                stack.extend(_indexed_visit(folder, parts, context, is_root, index))
    return context.found


def _indexed_visit(folder: Node, parts: tuple[str, ...], context: _WalkContext,
                   is_root: bool, index: CleanupIndex) -> list[tuple[Node, tuple[str, ...], bool]]:
    decision = index.decisions.get(folder)
    if decision is None:
        old = index.refresh.pop(folder, None)
        # A previously claimed worktree may have returned before classifying its files.
        files = old.files() if old is not None and STALE_WORKTREES not in old.matches else None
        local = replace(context, found=defaultdict(list), files=files)
        deeper = _visit(folder, parts, local, is_root)
        decision = Decision(dict(local.found), tuple(child for child, _, _ in deeper), folder.children)
        index.decisions[folder] = decision
    else:
        index.reused += 1
        deeper = [(child, (*parts, child.name.casefold()), False) for child in decision.deeper]
    for key, entries in decision.matches.items():
        context.found[key].extend(entries)
    return deeper


def _visit(folder: Node, parts: tuple[str, ...], context: _WalkContext,
           is_root: bool) -> list[tuple[Node, tuple[str, ...], bool]]:
    """Put ``folder``'s matching entries in ``context.found``; returns subfolders still to look into."""
    check_wt = _may_check_worktree(folder, context, is_root)
    in_temp = context.matcher.is_temp_container(parts)
    siblings_cache: list[set[str] | None] = [None]
    local_found: list[tuple[str, Node]] = []
    deeper: list[tuple[Node, tuple[str, ...], bool]] = []
    for count, child in enumerate(folder.children):
        if count and count % PACE_EVERY == 0:
            if stopped(context.cancel):
                return []
            give_way()  # one folder's 41,610 files took 100 ms to match (U-20261119-07)
        if _skip_child(child, context.omitted):
            continue
        if check_wt and _matches_git_pointer(folder, parts, child):
            context.found[STALE_WORKTREES].append(folder)
            return []
        key = _visit_child(folder, child, parts, context, siblings_cache, in_temp, deeper)
        _record_match(key, child, check_wt, local_found, context.found)
    for key, entry in local_found:
        context.found[key].append(entry)
    return deeper


def _may_check_worktree(folder: Node, context: _WalkContext, is_root: bool) -> bool:
    return (not is_root and folder not in context.blocked and context.coverage.can_clean(folder)
            and context.matcher.may_be_stale_worktree(folder))


def _skip_child(child: Node, omitted: set[Node]) -> bool:
    return child.is_link or child.error is not None or child in omitted


def _cached_siblings(folder: Node, cache: list[set[str] | None]) -> set[str]:
    if cache[0] is None:
        cache[0] = _regular_names(folder)
    return cache[0]


def _visit_child(folder: Node, child: Node, parts: tuple[str, ...], context: _WalkContext,
                 siblings_cache: list[set[str] | None], in_temp: bool,
                 deeper: list[tuple[Node, tuple[str, ...], bool]]) -> str | None:
    if not child.is_dir:
        if context.files is not None and (old := context.files.get(child.name)):
            source, key = old
            if source.snapshot == child.snapshot and source.modified == child.modified and source.size == child.size:
                return key
        return _file_match(context.matcher, child, parts[-1] if parts else "", in_temp)
    leaf = child.name.casefold()
    can_clean = child not in context.blocked and context.coverage.can_clean(child)
    key = _dir_match(context.matcher, parts, leaf, lambda: _cached_siblings(folder, siblings_cache),
                     child, can_clean, in_temp)
    if key is None and child.children:
        deeper.append((child, (*parts, leaf), False))  # matching folder is suggested whole
    return key


def _record_match(key: str | None, child: Node, check_wt: bool,
                  local_found: list[tuple[str, Node]], found: dict[str, list[Node]]) -> None:
    if key is None:
        return
    if check_wt:
        local_found.append((key, child))
    else:
        found[key].append(child)


def _dir_match(matcher: _Matcher, parts: tuple[str, ...], leaf: str, get_siblings,
               child: Node, can_clean: bool, in_temp: bool) -> str | None:
    if not can_clean:
        return None
    key = matcher.folder_key_lazy(parts, leaf, get_siblings, child)
    if key is None and in_temp:
        key = matcher.temp_child_key(child)
    return None if key is not None and matcher.refuses(key, child) else key


def _file_match(matcher: _Matcher, child: Node, folder_name: str, in_temp: bool) -> str | None:
    key = matcher.file_key(child, folder_name)
    if key is None and in_temp and child.size >= _TEMP_FILE_MIN_SIZE:
        key = matcher.temp_child_key(child)
    return None if key is not None and matcher.refuses(key, child) else key


def _matches_git_pointer(folder: Node, parts: tuple[str, ...], child: Node) -> bool:
    return (not child.is_dir and child.name.startswith(".") and len(child.name) == _GIT_NAME_LENGTH
            and child.name.casefold() == ".git" and _is_git_worktree(folder, parts, child))


def _policy_boundaries(root: Node, policy: CleanupPolicy | None,
                       cancel: threading.Event | None,
                       index: CleanupIndex | None = None) -> tuple[set[Node], set[Node]]:
    blocked: set[Node] = set()
    omitted: set[Node] = set()
    if policy is None or not policy.exclusions:
        return blocked, omitted
    if index is not None:
        omitted = index.exclusions(root, policy)
    for node in omitted if index is not None else root.iter_nodes():
        if cancel is not None and cancel.is_set():
            break
        if node.is_dir:
            give_way()
        if index is not None or node.parent in omitted or policy.excludes(node):
            omitted.add(node)
            above = node.parent
            while above is not None and above not in blocked:
                blocked.add(above)
                above = above.parent
    return blocked, omitted


def empty_folders(root: Node, *, protect_personal: bool = False, index: CleanupIndex | None = None) -> list[Node]:
    """Folders beneath ``root`` with nothing in them but empty folders, the outermost of each only.

    A folder that could not be read, was skipped or holds a link is not known to be empty.
    During cleanup, pruning personal subtrees also prevents their parents from collapsing.
    """
    order: list[Node] = []
    stack = [root]
    while stack:
        give_way()
        folder = stack.pop()
        if protect_personal and _sensitive(folder):
            continue
        order.append(folder)
        children = folder.children if index is None else index.entries(folder)
        stack.extend(child for child in children if child.is_dir and not child.is_link)
    # Both passes below give way too: unpaced, they held the interpreter for 0.3 s after a scan of
    # C:\Windows (172,165 folders) and the folder tree stalled 381 ms while scrolled (U-20261119-06).
    empty: set[int] = set()
    for count, folder in enumerate(reversed(order)):  # children before their parents
        if count % PACE_EVERY == 0:
            give_way()
        if folder.error is None and all(child.is_dir and not child.is_link and id(child) in empty
                                        for child in folder.children):
            empty.add(id(folder))
    return outermost((folder for folder in order if id(folder) in empty and folder is not root
                      and not (root.path is None and folder.parent is root)), pace=give_way)


@dataclass(slots=True)
class _TrieNode:
    """One reversed path segment in the folder-rule trie (leaf folder name at the root)."""

    exact: dict[str, _TrieNode] = field(default_factory=dict)
    star: _TrieNode | None = None
    wild: list[tuple[re.Pattern[str], _TrieNode]] = field(default_factory=list)
    rules: list[tuple[int, bool, Rule]] = field(default_factory=list)


class _Matcher:
    """The rules, indexed as a reverse path trie for O(depth) tests without linear fnmatch scans."""

    def __init__(self, rules: tuple[Rule, ...], now: float, guard: Guard | None = None,
                 expiry: CleanupExpiry | None = None) -> None:
        self._expiry = expiry
        self._now = now
        self._guard = guard
        self._trie = _TrieNode()
        self._wild_leaf_patterns: list[tuple[str, re.Pattern[str], _TrieNode]] = []
        self._files: list[tuple[re.Pattern[str], Rule]] = []
        self._global_files: list[tuple[re.Pattern[str], Rule]] = []
        self._folder_files: dict[str, list[tuple[re.Pattern[str], Rule]]] = defaultdict(list)
        self._worktree_rule: Rule | None = None
        self._temp_rule: Rule | None = None
        self._temp_literal: list[tuple[tuple[str, ...], bool]] = []
        self._temp_wild: list[tuple[tuple[str, ...], bool]] = []
        wild_leaves: dict[str, _TrieNode] = {}
        global_file_names: list[str] = []
        for priority, rule in enumerate(rules):
            self._index_rule(priority, rule, wild_leaves, global_file_names)
        self._compile_guards(wild_leaves, global_file_names)

    def _index_rule(self, priority: int, rule: Rule, wild_leaves: dict[str, _TrieNode],
                    global_file_names: list[str]) -> None:
        if rule.key == STALE_WORKTREES:
            self._worktree_rule = rule
        if rule.key == "temp":
            self._temp_rule = rule
        self._index_folders(priority, rule, wild_leaves)
        if rule.files:
            self._index_files(rule, global_file_names)

    def _index_folders(self, priority: int, rule: Rule, wild_leaves: dict[str, _TrieNode]) -> None:
        is_temp = rule.key == "temp"
        for pattern in rule.folders:
            anchored = pattern.startswith("/")
            parts = tuple(part.casefold() for part in pattern.strip("/").split("/"))
            if is_temp:
                target = self._temp_wild if _has_glob(parts) else self._temp_literal
                target.append((parts, anchored))
            _insert_trie(self._trie, wild_leaves, parts, anchored, priority, rule)

    def _index_files(self, rule: Rule, global_file_names: list[str]) -> None:
        names = "|".join(f"(?:{fnmatch.translate(name)})" for name in rule.files)
        compiled = re.compile(names, re.IGNORECASE)
        self._files.append((compiled, rule))
        if rule.in_folder is None:
            self._global_files.append((compiled, rule))
            global_file_names.extend(name.casefold() for name in rule.files)
        else:
            self._folder_files[rule.in_folder.casefold()].append((compiled, rule))

    def _compile_guards(self, wild_leaves: dict[str, _TrieNode], global_file_names: list[str]) -> None:
        self._temp_names = frozenset(parts[-1] for parts, _ in (*self._temp_literal, *self._temp_wild))
        self._temp_glob_leaf = any(_has_glob(parts[-1:]) for parts, _ in self._temp_wild)
        self._wild_leaf_patterns = [(name, re.compile(fnmatch.translate(name)), node)
                                    for name, node in wild_leaves.items()]
        # The literal start/end of patterned leaf names keeps non-matching folders off the regex path.
        wild = "|".join(f"(?:{fnmatch.translate(name)})" for name in wild_leaves)
        self._wild_names = re.compile(wild) if wild else None
        prefixes, suffixes, wild_any = _wild_guards(list(wild_leaves))
        self._wild_prefixes, self._wild_suffixes, self._wild_any = prefixes, suffixes, wild_any
        # Folder-scoped file rules only run inside their named folder; global file rules (usually only
        # ``*.dmp``) screen by final/first character before touching regex, avoiding ~1M regex calls.
        self._global_prefixes, self._global_suffixes, self._global_any = _wild_guards(global_file_names)
        self._global_end_chars = frozenset(
            c for s in self._global_suffixes for c in (s[-1], s[-1].upper()))
        self._global_start_chars = frozenset(
            c for p in self._global_prefixes for c in (p[0], p[0].upper()))
        every = "|".join(f"(?:{names.pattern})" for names, _ in self._global_files)
        self._any_global_file = re.compile(every, re.IGNORECASE) if every else None

    def folder_key(self, parts: tuple[str, ...], siblings: set[str], node: Node, *,
                   ignore_age: bool = False) -> str | None:
        """The group of the folder at ``parts`` (its casefolded path components), or None."""
        return self.folder_key_lazy(parts[:-1], parts[-1], lambda: siblings, node, ignore_age=ignore_age)

    def folder_key_lazy(self, parent_parts: tuple[str, ...], leaf: str, get_siblings, node: Node, *,
                        ignore_age: bool = False) -> str | None:
        """Match ``(*parent_parts, leaf)`` via the reverse path trie, building ``siblings`` only on demand."""
        exact = self._trie.exact.get(leaf)
        has_wild = self._wild_match(leaf)
        if exact is None and not has_wild:
            return None
        best: tuple[int, Rule] | None = None
        if exact is not None:
            best = self._search_trie(exact, parent_parts, len(parent_parts) - 1, get_siblings, node, ignore_age, best)
        if has_wild:
            for _name, pattern, branch in self._wild_leaf_patterns:
                if pattern.match(leaf) is not None:
                    best = self._search_trie(branch, parent_parts, len(parent_parts) - 1,
                                             get_siblings, node, ignore_age, best)
        return best[1].key if best is not None else None

    def _search_trie(self, branch: _TrieNode, parent_parts: tuple[str, ...], index: int,
                     get_siblings, node: Node, ignore_age: bool,
                     best: tuple[int, Rule] | None) -> tuple[int, Rule] | None:
        if branch.rules:
            best = self._match_branch_rules(branch.rules, index, get_siblings, node, ignore_age, best)
        if index < 0:
            return best
        segment = parent_parts[index]
        nxt = branch.exact.get(segment)
        if nxt is not None:
            best = self._search_trie(nxt, parent_parts, index - 1, get_siblings, node, ignore_age, best)
        if branch.star is not None:
            best = self._search_trie(branch.star, parent_parts, index - 1, get_siblings, node, ignore_age, best)
        for pattern, child in branch.wild:
            if pattern.match(segment) is not None:
                best = self._search_trie(child, parent_parts, index - 1, get_siblings, node, ignore_age, best)
        return best

    def _match_branch_rules(self, entries: list[tuple[int, bool, Rule]], index: int, get_siblings,
                            node: Node, ignore_age: bool,
                            best: tuple[int, Rule] | None) -> tuple[int, Rule] | None:
        for priority, anchored, rule in entries:
            if best is not None and priority >= best[0]:
                break
            if self._rule_matches(anchored, rule, index, get_siblings, node, ignore_age):
                return (priority, rule)
        return best

    def _rule_matches(self, anchored: bool, rule: Rule, index: int, get_siblings,
                      node: Node, ignore_age: bool) -> bool:
        if anchored and index != 0:
            return False
        if not ignore_age and not self.old_enough(node, rule.details.minimum_age):
            return False
        if rule.beside and not _has_sign(rule, get_siblings()):
            return False
        return _has_evidence(node, rule)

    def may_be_stale_worktree(self, folder: Node) -> bool:
        """Fast age gate: skips folders untouched by the worktree rule before looking for ``.git``."""
        return self._worktree_rule is not None and self.old_enough(
            folder, self._worktree_rule.details.minimum_age)

    def is_temp_container(self, parts: tuple[str, ...]) -> bool:
        """Whether ``parts`` is a recognised temporary root whose stale direct children may be suggested."""
        if not parts or (not self._temp_glob_leaf and parts[-1] not in self._temp_names):
            return False
        length = len(parts)
        for pattern, anchored in self._temp_literal:
            count = len(pattern)
            if (length == count + 1 if anchored else length >= count) and parts[-count:] == pattern:
                return True
        return any(_ends_with(parts, pattern, anchored) for pattern, anchored in self._temp_wild)

    def temp_child_key(self, node: Node) -> str | None:
        """Suggest a stale direct entry inside an active system Temp folder."""
        if self._temp_rule is not None and self.old_enough(node, self._temp_rule.details.minimum_age):
            return self._temp_rule.key
        return None

    def may_name(self, name: str) -> bool:
        """Whether some folder rule could match a folder of the casefolded ``name``."""
        return name in self._trie.exact or self._wild_match(name)

    def _wild_match(self, name: str) -> bool:
        if self._wild_names is None:
            return False
        guarded = self._wild_any or name.startswith(self._wild_prefixes) or name.endswith(self._wild_suffixes)
        return guarded and self._wild_names.match(name) is not None

    def file_key(self, node: Node, folder_name: str) -> str | None:
        """The group of the file ``node`` (in a folder of the casefolded name ``folder_name``), or None."""
        scoped = self._folder_files.get(folder_name)
        if scoped is not None:
            found = self._match_file_rules(scoped, node)
            if found is not None:
                return found
        if self._any_global_file is None or not self._passes_global_char_guard(node.name):
            return None
        if not self._any_global_file.match(node.name):
            return None
        return self._match_file_rules(self._global_files, node)

    def _match_file_rules(self, entries: list[tuple[re.Pattern[str], Rule]], node: Node) -> str | None:
        name = node.name
        for names, rule in entries:
            if names.match(name) and self.old_enough(node, rule.details.minimum_age):
                return rule.key
        return None

    def _passes_global_char_guard(self, name: str) -> bool:
        if self._global_any or not name:
            return True
        if self._global_end_chars and name[-1] in self._global_end_chars:
            return True
        return bool(self._global_start_chars and name[0] in self._global_start_chars)

    def refuses(self, key: str, node: Node) -> bool:
        """Whether a rule the user wrote may not propose ``node`` (built-in rules name their places)."""
        return key.startswith(CUSTOM_PREFIX) and (self._guard is None or self._guard.refuses(node.path))

    def old_enough(self, node: Node, days: float) -> bool:
        """Folder.modified is the newest descendant, so a recent file disqualifies the whole folder."""
        cutoff = self._now - days * _DAY
        if self._expiry is not None and node.modified > cutoff:
            self._expiry.include(node.modified + days * _DAY)
        return 0 < node.modified <= cutoff


def _has_glob(parts: tuple[str, ...]) -> bool:
    return any(c in segment for segment in parts for c in "*?[")


def _regular_names(folder: Node) -> set[str]:
    return {child.name.casefold() for child in folder.children
            if not child.is_dir and not child.is_link and child.error is None}


class RebuildableMatcher:
    """Share clean-up recognizers for a read-only inventory, without minimum-age eligibility."""

    def __init__(self) -> None:
        rules = tuple(replace(rule, details=replace(rule.details, minimum_age=0))
                      for rule in RULES if rule.rebuildable)
        self._matcher = _Matcher(rules, time.time())
        self._signs = {sign.casefold() for rule in rules for sign in rule.beside}
        self._names: dict[Node, set[str]] = {}

    def matches(self, node: Node) -> bool:
        """Recognize recorded folder evidence; this does not authorize deletion or override policy."""
        if not node.is_dir or node.is_link or node.error or node.parent is None:
            return False
        if not self._matcher.may_name(node.name.casefold()):
            return False
        if node.parent not in self._names:
            if len(self._names) >= _REBUILD_NAMES_CACHE:
                self._names.pop(next(iter(self._names)))
            self._names[node.parent] = {child.name.casefold() for child in node.parent.children
                                        if child.name.casefold() in self._signs and not child.is_dir
                                        and not child.is_link and child.error is None}
        return self._matcher.folder_key(_parts(node.path), self._names[node.parent], node, ignore_age=True) is not None


def _has_evidence(node: Node, rule: Rule) -> bool:
    if rule.key != "build_output":
        return rule.key != "game_cache" or _game_cache_evidence(node)
    if node.name.casefold() == "__pycache__":
        return bool(node.children) and all(not child.is_dir and not child.is_link and child.error is None
                                          and child.name.casefold().endswith(".pyc")
                                          for child in node.children)
    if node.name.casefold() in (".pytest_cache", ".mypy_cache", ".ruff_cache"):
        return "cachedir.tag" in _regular_names(node)
    if node.name.casefold() in (".venv", "venv"):
        return "pyvenv.cfg" in _regular_names(node)
    if node.name.casefold() in (".conda", "conda-env"):
        return any(child.name == "conda-meta" and child.is_dir and not child.is_link and child.error is None
                   for child in node.children)
    return True  # Other build rules require a sibling project manifest and remain manual review.


def _game_cache_evidence(node: Node) -> bool:
    """Never infer a project just from a folder named Library or .godot."""
    name = node.name.casefold()
    if name not in ("shadercache", "imported"):
        return True
    project = node.parent.parent if node.parent is not None else None
    if project is None:
        return False
    if name == "imported":
        return "project.godot" in _regular_names(project)
    return any(child.name.casefold() == "projectsettings" and child.is_dir and not child.is_link
               and child.error is None and "projectversion.txt" in _regular_names(child)
               for child in project.children)


def _ends_with(parts: tuple[str, ...], pattern: tuple[str, ...], anchored: bool) -> bool:
    count = len(pattern)
    if len(parts) < count or (anchored and len(parts) != count + 1):  # anchored: only the root before it
        return False
    return all(fnmatch.fnmatchcase(part, wanted) for part, wanted in zip(parts[-count:], pattern, strict=True))


def _inside(node: Node, folders: set[int]) -> bool:
    above = node.parent
    while above is not None:
        if id(above) in folders:
            return True
        above = above.parent
    return False


def _has_sign(rule: Rule, siblings: set[str]) -> bool:
    return not rule.beside or any(sign.casefold() in siblings for sign in rule.beside)


def _insert_trie(root: _TrieNode, wild_leaves: dict[str, _TrieNode], parts: tuple[str, ...],
                 anchored: bool, priority: int, rule: Rule) -> None:
    leaf = parts[-1]
    if any(char in leaf for char in "*?["):
        node = wild_leaves.setdefault(leaf, _TrieNode())
    else:
        node = root.exact.setdefault(leaf, _TrieNode())
    for segment in reversed(parts[:-1]):
        if segment == "*":
            if node.star is None:
                node.star = _TrieNode()
            node = node.star
        elif any(char in segment for char in "*?["):
            pattern = fnmatch.translate(segment)
            existing = next((child for compiled, child in node.wild if compiled.pattern == pattern), None)
            if existing is None:
                existing = _TrieNode()
                node.wild.append((re.compile(pattern), existing))
            node = existing
        else:
            node = node.exact.setdefault(segment, _TrieNode())
    node.rules.append((priority, anchored, rule))


def _wild_guards(names: list[str]) -> tuple[tuple[str, ...], tuple[str, ...], bool]:
    """Literal prefixes and suffixes that screen out non-matching folder names before the regex."""
    prefixes: list[str] = []
    suffixes: list[str] = []
    any_name = False
    for name in names:
        prefix = re.split(r"[*?\[]", name, maxsplit=1)[0]
        suffix = re.split(r"[*?\]\[]", name)[-1]
        if prefix:
            prefixes.append(prefix)
        elif suffix:
            suffixes.append(suffix)
        else:
            any_name = True
    return tuple(dict.fromkeys(prefixes)), tuple(dict.fromkeys(suffixes)), any_name


def _is_git_worktree(folder: Node, parts: tuple[str, ...], git_file: Node) -> bool:
    """Confirm a linked Git worktree from recorded tree structure only (zero disk I/O).

    A linked worktree holds a small regular ``.git`` pointer file and either sits inside a recognised
    worktree container (``.claude/worktrees``, ``.codex/worktrees``, ``.worktrees``…) or outside any
    parent Git repository. Git submodules always live beneath a parent repository's ``.git`` /
    ``.gitmodules`` outside worktree containers, so they are excluded without opening files.
    """
    if not _MIN_GITDIR_SIZE <= git_file.size <= _GITDIR_LIMIT:
        return False
    if any(part in _WORKTREE_CONTAINERS for part in parts[-3:-1]):
        return True
    return not _inside_git_repo(folder)


def _inside_git_repo(folder: Node) -> bool:
    """Whether an ancestor folder holds a ``.git`` entry or ``.gitmodules`` (i.e. a parent repository)."""
    ancestor = folder.parent
    while ancestor is not None:
        for child in ancestor.children:
            if not child.is_link and child.error is None and child.name.startswith("."):
                folded = child.name.casefold()
                if folded in (".git", ".gitmodules"):
                    return True
        ancestor = ancestor.parent
    return False


def _parts(path: str) -> tuple[str, ...]:
    """The casefolded components of an absolute path, the root (``/``, ``C:\\``) as the first one."""
    pure = PurePath(path)
    return tuple(part.casefold() for part in pure.parts)
