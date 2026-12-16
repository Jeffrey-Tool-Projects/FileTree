"""FileTree built-in cleanup rules, explanations and review levels."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from je_file_tree.core.cache_retention import cache_product

EMPTY_FOLDERS = "empty_folders"
STALE_WORKTREES = "stale_worktrees"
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
    app_days: tuple[tuple[str, int], ...] = ()

    def age_for(self, path: str) -> float:
        if not self.app_days:
            return self.minimum_age
        return dict(self.app_days).get(cache_product(path), self.minimum_age)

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
    "cuda_jit": RuleDetails("cache", 30, "manual", "cuda_jit", "cuda_jit", True),
    "cupy_kernel": RuleDetails("cache", 30, "manual", "cupy_kernel", "cupy_kernel", True),
    "compiler_cache": RuleDetails("cache", 30, "manual", "compiler_cache", "compiler_cache", True),
    "package_caches": RuleDetails("cache", 30, "manual", "package_caches", "package_caches", True),
    "offline_cache": RuleDetails("application_state", 30, "manual", "offline_cache", "offline_cache"),
    "app_caches": RuleDetails("cache", 7, "low", "app_caches", "app_caches", True),
    "shader_caches": RuleDetails("cache", 7, "low", "shader_caches", "shader_caches", True),
    "dev_caches": RuleDetails("cache", 30, "manual", "dev_caches", "dev_caches", True),
    "build_output": RuleDetails("build", 7, "manual", "build_output", "build_output", True),
    "old_installers": RuleDetails("downloads", 90, "manual", "old_installers", "old_installers"),
    "media_caches": RuleDetails("cache", 30, "manual", "media_caches", "media_caches", True),
    "chat_caches": RuleDetails("cache", 30, "manual", "chat_caches", "chat_caches", True),
    "sync_caches": RuleDetails("cache", 30, "manual", "sync_caches", "sync_caches", True),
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
        # OBS Studio's rolling logs and crash reports; recordings are saved elsewhere and never matched.
        *(f"{base}/obs-studio/{place}" for base in ("AppData/Roaming", ".config", "Library/Application Support")
          for place in ("logs", "crashes")),
    )),
    # DaVinci Resolve's render cache folder, rebuilt from the original footage, which is never matched.
    # Adobe's Media Cache stays informational in the application storage list: it can hold other files.
    Rule("media_caches", details=DETAILS["media_caches"], folders=("CacheClip",)),
    # Telegram Desktop's downloaded-media and storage caches (Settings → Advanced → Manage local storage).
    # The account keys elsewhere in ``tdata`` are never matched.
    Rule("chat_caches", details=DETAILS["chat_caches"], folders=tuple(
        f"{base}/tdata/{account}/{cache}"
        for base in ("AppData/Roaming/Telegram Desktop", ".local/share/TelegramDesktop",
                     "Library/Application Support/Telegram Desktop")
        for account in ("user_data", "user_data#*") for cache in ("cache", "media_cache"))),
    # Dropbox keeps recently deleted and changed files here for a few days and clears it by itself.
    Rule("sync_caches", details=DETAILS["sync_caches"], folders=(".dropbox.cache",)),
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
    Rule("cuda_jit", details=DETAILS["cuda_jit"], folders=(
        "AppData/Roaming/NVIDIA/ComputeCache", ".nv/ComputeCache")),
    Rule("cupy_kernel", details=DETAILS["cupy_kernel"], folders=(".cupy/kernel_cache",)),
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
        *(f"AppData/Local/EpicGamesLauncher/Saved/{cache}"
          for cache in ("webcache", "webcache_4147", "webcache_4430")),
        "Library/Caches/com.epicgames.EpicGamesLauncher/webcache")),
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
