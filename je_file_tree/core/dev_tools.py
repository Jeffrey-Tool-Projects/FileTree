"""Places development tools keep rebuildable data, with each tool's own clean-up command to run yourself.

A tool's folder is recognised by the end of its path in the scanned tree, the way clean-up rules are. The size is
the recorded one. FileTree never runs these commands: they ask, skip what is in use and keep their own books,
which deleting the folders behind a tool's back does not.
"""

from __future__ import annotations

import fnmatch
import os
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from je_file_tree.core.coverage import Coverage, coverage_of
from je_file_tree.core.node import Node
from je_file_tree.core.pacing import give_way, paced_entries


@dataclass(frozen=True, slots=True)
class Tool:
    """One tool's store: where it lies, the command that shows what it holds and the one that cleans it.

    ``clean`` is empty when the catalogue offers no clean-up command.
    """

    key: str
    name: str
    folders: tuple[str, ...]
    inspect: str
    clean: str


@dataclass(slots=True)
class ToolUse:
    """What a tool's stores take in the scan."""

    tool: Tool
    nodes: list[Node] = field(default_factory=list)
    size: int = 0
    allocated: int = 0
    incomplete_nodes: set[Node] = field(default_factory=set)

    @property
    def incomplete(self) -> bool:
        """At least one store has a skipped or unreadable entry, even below the store root."""
        return bool(self.incomplete_nodes)


@dataclass(frozen=True, slots=True)
class ToolFootprint:
    """Known usage across a tool's outer stores, with no retained nodes or paths."""

    key: str
    stores: int
    size: int
    allocated: int
    incomplete: bool


@dataclass(frozen=True, slots=True)
class ToolSummary:
    """Distinct tools before filtering and aggregate usage for every match."""

    detected: int
    rows: tuple[ToolFootprint, ...]

    @classmethod
    def from_uses(cls, uses: Sequence[ToolUse], *, detected: int | None = None) -> ToolSummary:
        """Reuse a detailed inventory already collected for a preview or CSV."""
        rows = tuple(ToolFootprint(use.tool.key, len(use.nodes), use.size, use.allocated, use.incomplete)
                     for use in uses)
        return cls(len(rows) if detected is None else detected, rows)


@dataclass(slots=True)
class _Counter:
    tool: Tool
    stores: int = 0
    size: int = 0
    allocated: int = 0
    incomplete: bool = False

    def row(self) -> ToolFootprint:
        """Freeze the final counters without keeping a tool catalogue entry."""
        return ToolFootprint(self.tool.key, self.stores, self.size, self.allocated, self.incomplete)


@dataclass(frozen=True, slots=True)
class ToolQuery:
    """Choose recorded outer stores first, then apply the total-size threshold to each tool."""

    tools: tuple[str, ...] = ()
    min_size: int = 0
    path: str = ""
    min_store_size: int = 0

    def __post_init__(self) -> None:
        if any(type(size) is not int or size < 0 for size in (self.min_size, self.min_store_size)):
            raise ValueError("Tool and store sizes must be nonnegative byte counts")

    def select(self, uses: Sequence[ToolUse], *, cancel: threading.Event | None = None) -> list[ToolUse] | None:
        """Reuse the original inventory and nodes. Only changed groups need new totals and lists."""
        result: list[ToolUse] = []
        fragment = self.path.replace("/", os.sep).casefold()
        for group in uses:
            if cancel is not None and cancel.is_set():
                return None
            if (self.tools and group.tool.key not in self.tools) or group.size < self.min_size:
                continue
            filtered = group
            if fragment or self.min_store_size:
                filtered = ToolUse(group.tool)
                for node in paced_entries(group.nodes, cancel):
                    if not _matches(node, fragment, self.min_store_size):
                        continue
                    _count(filtered, node, incomplete=node in group.incomplete_nodes)
            if filtered.nodes and filtered.size >= self.min_size:
                result.append(filtered)
        if cancel is not None and cancel.is_set():
            return None
        return sorted(result, key=_tool_order)


def _tool_order(use: ToolUse) -> tuple[int, str]:
    return -use.allocated, use.tool.name


TOOLS: tuple[Tool, ...] = (
    Tool("docker", "Docker", ("Docker/wsl", "AppData/Local/Docker", "/var/lib/docker",
                              "Library/Containers/com.docker.docker"), "docker system df", "docker system prune"),
    Tool("podman", "Podman", (".local/share/containers/storage",), "podman system df", "podman system prune"),
    Tool("pip", "pip", ("AppData/Local/pip/Cache", ".cache/pip", "Library/Caches/pip"), "pip cache info",
         "pip cache purge"),
    Tool("uv", "uv", ("AppData/Local/uv/cache", ".cache/uv"), "uv cache dir", "uv cache prune"),
    Tool("conda", "conda", ("anaconda3/pkgs", "miniconda3/pkgs", "miniforge3/pkgs"), "conda clean --all --dry-run",
         "conda clean --all"),
    Tool("npm", "npm", ("AppData/Local/npm-cache", "AppData/Roaming/npm-cache", ".npm"), "npm cache verify",
         "npm cache clean --force"),
    Tool("yarn", "Yarn", ("AppData/Local/Yarn/Cache", ".cache/yarn", "Library/Caches/Yarn"), "yarn cache dir",
         "yarn cache clean"),
    Tool("pnpm", "pnpm", ("AppData/Local/pnpm/store", ".local/share/pnpm/store", "Library/pnpm/store"),
         "pnpm store path", "pnpm store prune"),
    Tool("cargo", "Cargo", (".cargo/registry", ".cargo/git"), "cargo --version", ""),
    Tool("rustup", "rustup", (".rustup/toolchains",), "rustup toolchain list", "rustup toolchain uninstall <name>"),
    Tool("go", "Go", ("go/pkg/mod", "AppData/Local/go-build", ".cache/go-build", "Library/Caches/go-build"),
         "go env GOMODCACHE GOCACHE", "go clean -cache -modcache"),
    Tool("gradle", "Gradle", (".gradle/caches",), "gradle --status", ""),
    Tool("maven", "Maven", (".m2/repository",), "mvn help:effective-settings",
         "mvn dependency:purge-local-repository"),
    Tool("nuget", "NuGet", (".nuget/packages", "AppData/Local/NuGet/v3-cache"), "dotnet nuget locals all --list",
         "dotnet nuget locals all --clear"),
    Tool("homebrew", "Homebrew", ("Library/Caches/Homebrew", ".cache/Homebrew"), "brew cleanup --dry-run",
         "brew cleanup"),
    Tool("xcode", "Xcode", ("Library/Developer/Xcode/DerivedData", "Library/Developer/CoreSimulator"),
         "xcrun simctl list devices", "xcrun simctl delete unavailable"),
    Tool("huggingface", "Hugging Face", (".cache/huggingface",), "hf cache ls", "hf cache prune"),
    Tool("ollama", "Ollama", (".ollama/models",), "ollama list", "ollama rm <model>"),
    Tool("playwright", "Playwright", (".cache/ms-playwright", "AppData/Local/ms-playwright",
                                      "Library/Caches/ms-playwright"),
         "npx playwright --version", "npx playwright uninstall --all"),
    Tool("bazel", "Bazel", (".cache/bazel", "AppData/Local/bazel"), "bazel info output_base",
         "bazel clean --expunge"),
)


def dev_tools(root: Node, *, tools: tuple[Tool, ...] = TOOLS, coverage: Coverage | None = None,
              cancel: threading.Event | None = None) -> list[ToolUse] | None:
    """What each recognised tool's stores take beneath ``root``, the largest first; None once cancelled."""
    found: dict[str, ToolUse] = {}
    for tool, folder in _stores(root, tools, cancel):
        recorded = coverage if coverage is not None else coverage_of(folder, cancel=cancel)
        if recorded is None:
            return None
        if tool.key not in found:
            found[tool.key] = ToolUse(tool)
        _count(found[tool.key], folder, incomplete=folder in recorded.unsafe)
    for use in found.values():
        if cancel is not None and cancel.is_set():
            return None
        # The original stack visited the last sibling first. Keep that order for ties in previews and CSV.
        use.nodes.reverse()
        use.nodes.sort(key=lambda node: -node.size)
    return None if cancel is not None and cancel.is_set() else sorted(found.values(), key=_tool_order)


def summarise_tools(root: Node, *, tools: tuple[Tool, ...] = TOOLS, coverage: Coverage | None = None,
                    query: ToolQuery = ToolQuery(), cancel: threading.Event | None = None) -> ToolSummary | None:
    """Count stores and bytes in one pass, without retaining or sorting the matching folders.

    Store filters precede the per-tool size floor. Detected counts include tools with no remaining
    store. Coverage describes matching stores only. A stopped traversal publishes no totals.
    On 60,000 sibling workspaces with known coverage, the cursor and counters used 21 KB of
    additional Python memory, down from 13.1 MB for the previous full inventory (Windows, 2026-12-31).
    """
    detected: set[str] = set()
    counts: dict[str, _Counter] = {}
    fragment = query.path.replace("/", os.sep).casefold()
    for tool, folder in _stores(root, tools, cancel):
        detected.add(tool.key)
        if query.tools and tool.key not in query.tools:
            continue
        if not _matches(folder, fragment, query.min_store_size):
            continue
        recorded = coverage if coverage is not None else coverage_of(folder, cancel=cancel)
        if recorded is None:
            return None
        if tool.key not in counts:
            counts[tool.key] = _Counter(tool)
        entry = counts[tool.key]
        entry.stores += 1
        entry.size += folder.size
        entry.allocated += folder.allocated
        entry.incomplete |= folder in recorded.unsafe
    if cancel is not None and cancel.is_set():
        return None
    ordered = sorted(counts.values(), key=lambda entry: (-entry.allocated, entry.tool.name))
    return ToolSummary(len(detected), tuple(entry.row() for entry in ordered if entry.size >= query.min_size))


def _matches(folder: Node, fragment: str, minimum: int) -> bool:
    return folder.size >= minimum and (not fragment or fragment in (folder.path or "").casefold())


def _stores(root: Node, tools: tuple[Tool, ...], cancel: threading.Event | None) -> Iterator[tuple[Tool, Node]]:
    """Visit each outer store once without retaining paths for every sibling."""
    if not root.is_dir or root.is_link or (cancel is not None and cancel.is_set()):
        return
    patterns: dict[str, list[tuple[tuple[str, ...], bool, Tool]]] = {}
    depth = 0
    for tool in tools:
        for folder in tool.folders:
            parts = tuple(part.casefold() for part in folder.strip("/").split("/"))
            depth = max(depth, len(parts))
            patterns.setdefault(parts[-1], []).append((parts, folder.startswith("/"), tool))
    # 60,000 sibling workspaces needed 13.1 MB of temporary storage even when none held a store.
    # Only branching folders need a cursor. A chain of 12,000 single children needs just one.
    roots = root.children if root.path is None else (root,)
    stack: list[tuple[Iterator[Node], tuple[str, ...] | None]] = [(iter(paced_entries(roots, cancel)), None)]
    while stack:
        entries, above = stack[-1]
        folder = next(entries, None)
        if folder is None:
            stack.pop()
            continue
        while folder.is_dir and not folder.is_link:
            if cancel is not None and cancel.is_set():
                return
            give_way()
            parts = _parts(folder.path) if above is None else (*above, folder.name.casefold())
            tool = _tool_at(parts, patterns)
            if tool is not None:
                yield tool, folder
                break  # a store inside a store belongs to the outer one
            if not folder.children:
                break
            # One extra component prevents a middle-of-path match for an anchored rule.
            above = parts[-depth:] if depth else ()
            if len(folder.children) > 1:
                stack.append((iter(paced_entries(folder.children, cancel)), above))
                break
            folder = folder.children[0]


def _tool_at(parts: tuple[str, ...], patterns: dict[str, list[tuple[tuple[str, ...], bool, Tool]]]) -> Tool | None:
    for pattern, anchored, tool in patterns.get(parts[-1], ()) if parts else ():
        start = len(parts) - len(pattern)
        if start < 0 or (anchored and start != 0):
            continue
        if all(fnmatch.fnmatchcase(part, wanted) for part, wanted in zip(parts[start:], pattern, strict=True)):
            return tool
    return None


def _parts(path: str | None) -> tuple[str, ...]:
    return tuple(part.casefold() for part in (path or "").replace("\\", "/").split("/") if part)


def _count(use: ToolUse, node: Node, *, incomplete: bool) -> None:
    use.nodes.append(node)
    use.size += node.size
    use.allocated += node.allocated
    if incomplete:
        use.incomplete_nodes.add(node)
