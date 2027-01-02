"""Clean-up suggestions: the rules against a built tree, and empty folders."""

from __future__ import annotations

import errno
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import make_tree
from je_file_tree.core.cleanup import EMPTY_FOLDERS, Rule, RuleDetails, _Matcher, empty_folders, find_cleanup
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.multi_scan import scan_roots
from je_file_tree.core import scanner
from je_file_tree.core.scanner import EXCLUDED, ScanCancelledError, ScanOptions, scan

OLD = 1_600_000_000  # far more than 90 days before the tests run


@pytest.fixture
def home(tmp_path: Path) -> Path:
    root = tmp_path / "me"
    root.mkdir()
    make_tree(root, {
        "AppData": {"Local": {
            "Temp": {"setup.tmp": b"t" * 300},
            "Google": {"Chrome": {"User Data": {"Default": {"Cache": {"data_1": b"c" * 200}, "Bookmarks": b"b"}}}},
            "CrashDumps": {"app.dmp": b"d" * 50},
            "pip": {"Cache": {"wheel": b"w" * 70}},
        }},
        "Projects": {
            "site": {"package.json": b"{}", "node_modules": {"lib": {"index.js": b"j" * 40, "empty": {}}},
                     "dist": {"bundle.js": b"x" * 30}},
            "tool": {"Cargo.toml": b"", "target": {"debug": {"tool.exe": b"e" * 60}}},
            "notes": {"target": {"goals.txt": b"g" * 5}},  # no Cargo.toml or pom.xml: someone's own folder
        },
        "Downloads": {"old.msi": b"m" * 400, "new.msi": b"n" * 10, "report.pdf": b"p" * 20},
        "memory.dmp": b"d" * 25,
        "Empty": {"a": {"b": {}}, "c": {}},
        "Kept": {"x": {}, "file.txt": b"f"},
    })
    age_tree(root)
    os.utime(root / "Downloads" / "new.msi", None)
    return root


def age_tree(root: Path) -> None:
    """Make a fixture inactive, including the directories' own modification times."""
    for folder, directories, files in os.walk(root, topdown=False):
        for name in (*directories, *files):
            os.utime(Path(folder) / name, (OLD, OLD))
        os.utime(folder, (OLD, OLD))


def _groups(root: Path) -> dict[str, list[str]]:
    result = find_cleanup(scan(root).root)
    assert result is not None
    return {group.key: sorted(node.name for node in group.nodes) for group in result}


def test_each_rule_finds_its_places(home: Path) -> None:
    groups = _groups(home)
    assert groups["temp"] == ["Temp"]
    assert groups["browser_cache"] == ["Cache"]
    assert groups["crash_dumps"] == ["CrashDumps", "memory.dmp"], "a dump folder, and a dump file anywhere"
    assert groups["package_caches"] == ["Cache"]
    assert groups["build_output"] == ["dist", "node_modules", "target"], "notes/target has no Cargo.toml"
    assert groups["old_installers"] == ["old.msi"], "new.msi was changed lately, report.pdf is no installer"
    assert groups[EMPTY_FOLDERS] == ["Empty", "x"], "the outermost empty folder; the one in node_modules is its group's"


def test_groups_come_largest_first_with_their_totals(home: Path) -> None:
    result = find_cleanup(scan(home).root)
    assert result is not None
    assert [group.size for group in result] == sorted((group.size for group in result), reverse=True)
    temp = next(group for group in result if group.key == "temp")
    assert temp.size == 300


def test_an_anchored_rule_matches_at_the_root_only(tmp_path: Path) -> None:
    make_tree(tmp_path, {"inner": {"tmp": {"x": b"x"}}})
    rules = (Rule("temp", folders=("/inner",)), Rule("other", folders=("/tmp",)))  # noqa: S108 - a pattern
    result = find_cleanup(scan(tmp_path).root, rules=rules)
    assert result is not None
    assert [group.key for group in result] == [], "/inner is not at the file-system root, nor is inner/tmp"


def test_temp_pattern_in_last_component_only_suggests_stale_children(tmp_path: Path) -> None:
    for name in ("cache-local", "documents"):
        folder = tmp_path / name
        folder.mkdir()
        make_tree(folder, {"stale": {"data": b"x"}})
        age_tree(folder)
        (folder / "active.txt").write_bytes(b"new")
    rules = (Rule("temp", folders=("cache-*",), details=RuleDetails(minimum_age=7)),)
    groups = find_cleanup(scan(tmp_path).root, rules=rules)
    assert [(group.key, [node.path for node in group.nodes]) for group in groups] == [
        ("temp", [str(tmp_path / "cache-local" / "stale")])]


def test_prefix_only_folder_rule_returns_boolean_for_non_match():
    matcher = _Matcher((Rule("example", folders=("cache-*",)),), now=OLD)
    assert matcher.may_name("documents") is False


def test_folders_not_known_to_be_empty(tmp_path: Path) -> None:
    make_tree(tmp_path, {"skipped": {}, "plain": {}})
    root = scan(tmp_path, options=ScanOptions(exclude=("skipped",))).root
    skipped = next(child for child in root.children if child.name == "skipped")
    assert skipped.error == EXCLUDED
    assert [node.name for node in empty_folders(root)] == ["plain"], "a skipped folder was never read"
    assert empty_folders(scan(tmp_path / "plain").root) == [], "the scanned folder itself is not suggested"


@pytest.mark.parametrize("path", [
    "Apple/MobileSync/Backup", "Library/Application Support/MobileSync/Backup",
    "AppData/Roaming/Apple Computer/MobileSync/Backup", "Library/Containers/com.apple.mail/Data/Library/Mail Downloads",
])
def test_empty_personal_storage_protects_parents_and_descendants(tmp_path, path):
    protected = tmp_path / path
    (protected / "device" / "leaf").mkdir(parents=True)
    (protected.parent / "safe").mkdir()
    (tmp_path / "other" / "empty").mkdir(parents=True)
    age_tree(tmp_path)
    assert _groups(tmp_path) == {EMPTY_FOLDERS: ["other", "safe"]}
    assert not _groups(protected)
    assert not _groups(protected / "device")
    multi = scan_roots([protected, tmp_path / "other"]).root
    assert [n.name for group in find_cleanup(multi) for n in group.nodes] == ["empty"]


def test_a_matching_folder_with_an_excluded_branch_is_not_suggested(tmp_path: Path) -> None:
    make_tree(tmp_path, {"node_modules": {"unread": {"valuable.txt": b"content"}, "known.js": b"x"}})
    root = scan(tmp_path, options=ScanOptions(exclude=("unread",))).root
    coverage = coverage_of(root)
    assert not coverage.complete
    assert coverage.skipped_folders == 1
    assert not coverage.can_clean(root.children[0])
    assert find_cleanup(root) == []


def test_a_matching_folder_with_an_inaccessible_branch_is_not_suggested(tmp_path: Path, monkeypatch) -> None:
    make_tree(tmp_path, {"node_modules": {"locked": {"private": b"x"}}})
    from je_file_tree.core.mounts import MountSurvey

    original = MountSurvey.listing

    def denied(self, path, snapshot):
        if os.fspath(path).endswith("locked"):
            raise PermissionError(13, "denied")
        return original(self, path, snapshot)

    monkeypatch.setattr(MountSurvey, "listing", denied)
    root = scan(tmp_path).root
    assert coverage_of(root).inaccessible_folders == 1
    assert find_cleanup(root) == []


def test_live_and_cancelled_branches_cannot_look_empty(tmp_path: Path) -> None:
    make_tree(tmp_path, {"node_modules": {"file": b"x"}})
    cancel = threading.Event()

    def cancel_before_read(root):
        assert root.error == scanner.NOT_SCANNED
        assert not coverage_of(root).complete
        assert find_cleanup(root) == []
        cancel.set()

    with pytest.raises(ScanCancelledError) as caught:
        scan(tmp_path, cancel=cancel, on_root=cancel_before_read)
    root = caught.value.partial.root
    assert coverage_of(root).pending_folders == 1
    assert find_cleanup(root) == []


def test_hidden_omissions_cannot_turn_a_folder_into_a_cleanup_candidate(tmp_path: Path) -> None:
    make_tree(tmp_path, {"node_modules": {".hidden": b"important"}})
    root = scan(tmp_path, options=ScanOptions(include_hidden=False)).root
    assert coverage_of(root).skipped_folders == 1
    assert find_cleanup(root) == []


def test_stat_failures_cannot_turn_a_matching_folder_into_an_empty_one(tmp_path: Path, monkeypatch) -> None:
    make_tree(tmp_path, {"node_modules": {"private": b"x"}})
    original = scanner._entry_node

    def denied(*, follow_symlinks):
        assert not follow_symlinks
        raise PermissionError(errno.EACCES, "unreadable")

    def failed(entry, *args):
        if entry.name == "private":
            entry = SimpleNamespace(name=entry.name, path=entry.path, stat=denied)
        return original(entry, *args)

    monkeypatch.setattr(scanner, "_entry_node", failed)
    result = scan(tmp_path)
    assert result.errors == [(str(tmp_path / "node_modules" / "private"), scanner.ACCESS_DENIED)]
    root = result.root
    assert root.children[0].error == scanner.PARTIAL_FOLDER
    assert coverage_of(root).inaccessible_folders == 1
    assert find_cleanup(root) == []


def test_false_positive_names_profiles_package_stores_and_authored_cache_are_kept(tmp_path: Path) -> None:
    make_tree(tmp_path, {
        "Cache": {"notes.txt": b"mine"}, "node_modules": {"source.js": b"mine"},
        "target": {"goals.txt": b"mine"}, "dist": {"draft.txt": b"mine"},
        "__pycache__": {"source.py": b"mine"}, ".pytest_cache": {"notes.txt": b"mine"},
        ".m2": {"repository": {"private.jar": b"offline"}},
        ".nuget": {"packages": {"private.nupkg": b"offline"}},
        ".gradle": {"caches": {"private.jar": b"offline"}},
        ".cache": {"google-chrome": {"Bookmarks": b"state", "Cookies": b"state"}},
        "Google": {"Chrome": {"User Data": {"Default": {"Bookmarks": b"state", "Cookies": b"state"}}}},
    })
    age_tree(tmp_path)
    assert _groups(tmp_path) == {}


def test_one_recent_file_disqualifies_a_whole_cache_folder(home: Path) -> None:
    cache = home / "AppData/Local/Google/Chrome/User Data/Default/Cache"
    (cache / "active").write_bytes(b"currently used")
    assert "browser_cache" not in _groups(home)


def test_unknown_or_future_dates_never_qualify(home: Path) -> None:
    root = scan(home).root
    for entry in root.iter_nodes():
        entry.modified = 0
    assert find_cleanup(root) == []
    for entry in root.iter_nodes():
        entry.modified = 4_000_000_000
    assert find_cleanup(root) == []


def test_every_default_rule_has_evidence_risk_age_and_rebuild_instructions() -> None:
    from je_file_tree.core.cleanup import RULES

    for rule in RULES:
        assert rule.details.minimum_age > 0
        assert rule.details.evidence == rule.key and rule.details.rebuild == rule.key
        assert rule.details.risk in ("low", "manual")


def test_application_generated_data_is_found_but_never_a_bare_cache_name(tmp_path: Path) -> None:
    from je_file_tree.core.cleanup import RebuildableMatcher
    root = tmp_path / "me"
    root.mkdir()
    make_tree(root, {"AppData": {
        "Roaming": {
            "Code": {"Cache": {"Cache_Data": {"f_0001": b"a" * 10}}, "Code Cache": {"js": {"x": b"a" * 10}},
                     "User": {"settings.json": b"{}"}},
            "discord": {"GPUCache": {"data_0": b"a" * 10}},
            "SomeApp": {"Cache": {"notes.txt": b"mine"}},  # only a name: someone's own folder
        },
        "Local": {
            "NVIDIA": {"DXCache": {"shader.bin": b"s" * 10}},
            "D3DSCache": {"abc": {"x": b"s" * 10}},
            "JetBrains": {"PyCharm2024.1": {"caches": {"index": b"i" * 10}, "options": {"ui.xml": b"o"}}},
            "EpicGamesLauncher": {"Saved": {"webcache_4147": {"x": b"w" * 10}}},
            "Vivaldi": {"User Data": {"Default": {"Cache": {"x": b"v" * 10}, "Bookmarks": b"b"}}},
            "Microsoft": {"Windows": {"Explorer": {"iconcache_32.db": b"i" * 10},
                                      "WER": {"ReportArchive": {"report": {"Report.wer": b"r"}}}}},
            "uv": {"cache": {"wheel": b"u" * 10}},
        },
    }})
    age_tree(root)
    groups = _groups(root)
    assert groups["app_caches"] == ["Cache_Data", "Code Cache", "GPUCache", "webcache_4147"]
    assert groups["shader_caches"] == ["D3DSCache", "DXCache"]
    assert groups["dev_caches"] == ["caches"]
    assert groups["browser_cache"] == ["Cache"], "a Chromium profile under any vendor, not SomeApp/Cache"
    assert groups["thumbnails"] == ["iconcache_32.db"]
    assert groups["crash_dumps"] == ["ReportArchive"]
    assert groups["package_caches"] == ["cache"]
    found = {name for names in groups.values() for name in names}
    assert not {"notes.txt", "settings.json", "Bookmarks", "options"} & found
    epic = scan(root).root
    for name in ("AppData", "Local", "EpicGamesLauncher", "Saved", "webcache_4147"):
        epic = next(child for child in epic.children if child.name == name)
    assert RebuildableMatcher().matches(epic), "the inventory recognizes the same Epic cache as cleanup"


def test_stale_git_worktrees_are_found_while_active_worktrees_submodules_and_repos_stay_out(
        tmp_path: Path, monkeypatch) -> None:
    from je_file_tree.core.cleanup import STALE_WORKTREES
    from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
    from je_file_tree.core.node import Node

    root = tmp_path / "workspace"
    root.mkdir()
    make_tree(root, {
        "main-repo": {".git": {"HEAD": b"ref: refs/heads/main\n"}, "README.md": b"r" * 20},
        "old-feature-wt": {
            ".git": b"gitdir: D:/workspace/main-repo/.git/worktrees/old-feature-wt\n",
            "src.py": b"s" * 200,
            "node_modules": {"pkg": {"index.js": b"n" * 500}},
        },
        "active-wt": {
            ".git": b"gitdir: D:/workspace/main-repo/.git/worktrees/active-wt\n",
            "app.py": b"a" * 100,
        },
        "with-submodule": {
            ".git": {"HEAD": b"ref: refs/heads/main\n"},
            "vendor": {".git": b"gitdir: ../.git/modules/vendor\n", "lib.c": b"c" * 150},
        },
        "not-a-gitdir": {".git": b"just notes\n", "file.txt": b"x" * 50},
    })
    age_tree(root)
    os.utime(root / "active-wt" / "app.py", None)
    scanned = scan(root).root
    monkeypatch.setattr("os.open", lambda *_args, **_kwargs: pytest.fail("cleanup must never open files"))
    monkeypatch.setattr("os.stat", lambda *_args, **_kwargs: pytest.fail("cleanup must never stat disk"))
    groups = {group.key: group for group in find_cleanup(scanned) or ()}
    assert [node.name for node in groups[STALE_WORKTREES].nodes] == ["old-feature-wt"]
    assert groups[STALE_WORKTREES].details.risk == "manual"
    assert not groups[STALE_WORKTREES].details.rebuildable
    assert "build_output" not in groups, "matched worktree is suggested whole, not descended into"
    disabled = CleanupPolicy((RuleSetting(STALE_WORKTREES, False, 14),))
    assert not any(group.key == STALE_WORKTREES for group in find_cleanup(scanned, policy=disabled) or ())
    # Container worktrees inside a parent repo still match while submodules inside a parent repo do not.
    synthetic = Node("/remote", True, modified=OLD, children=[])
    repo = Node("repo", True, modified=OLD, parent=synthetic, children=[])
    repo.children.append(Node(".git", True, modified=OLD, parent=repo, children=[]))
    claude = Node(".claude", True, modified=OLD, parent=repo, children=[])
    wts = Node("worktrees", True, modified=OLD, parent=claude, children=[])
    wt = Node("stale-branch", True, size=90, modified=OLD, parent=wts, children=[])
    wt.children.append(Node(".git", False, size=60, modified=OLD, parent=wt))
    sub = Node("plain-sub", True, size=90, modified=OLD, parent=repo, children=[])
    sub.children.append(Node(".git", False, size=60, modified=OLD, parent=sub))
    wts.children.append(wt)
    claude.children.append(wts)
    repo.children.extend((claude, sub))
    synthetic.children.append(repo)
    synthetic_groups = {group.key: [n.name for n in group.nodes] for group in find_cleanup(synthetic) or ()}
    assert synthetic_groups[STALE_WORKTREES] == ["stale-branch"]


def test_ai_temp_active_temp_children_and_silent_bloat_are_found_without_touching_models(tmp_path: Path) -> None:
    root = tmp_path / "me"
    root.mkdir()
    make_tree(root, {
        ".claude": {"debug": {"trace.log": b"d" * 50}, "shell-snapshots": {"s1.sh": b"s" * 40},
                    "settings.json": b"{}"},
        ".codex": {"tmp": {"run.tmp": b"t" * 30}, "shell_snapshots": {"sh": b"s" * 20}},
        ".gemini": {"tmp": {"x": b"g" * 30},
                    "antigravity": {"brain": {"conv1": {"scratch": {"out.txt": b"b" * 25}}},
                                    "browser_recordings": {"clip.webp": b"w" * 80}}},
        ".ollama": {"models": {"blobs": {"llama": b"m" * 900}}, "logs": {"server.log": b"l" * 20}},
        ".cache": {"huggingface": {"hub": {"weights.bin": b"w" * 900}, "xet": {"chunk": b"x" * 20}},
                   "bazel": {"out": b"z" * 40}, "ms-playwright": {"chromium": b"p" * 60}},
        "ComfyUI": {"temp": {"preview.png": b"c" * 35}},
        "AppData": {
            "Local": {
                "Temp": {"active.tmp": b"now", "stale-extract": {"old.bin": b"o" * 45},
                         "claude-session-1": {"log": b"a" * 35}},
                "SquirrelTemp": {"old.nupkg": b"u" * 50},
                "discord-updater": {"installer.exe": b"i" * 60},
                "cursor-updater": {"installer.exe": b"c" * 60},
            },
            "Roaming": {
                "Claude": {"Cache": {"Cache_Data": {"f_0": b"c" * 40}}, "config.json": b"{}"},
                "Code": {"logs": {"2025": {"main.log": b"l" * 30}}},
            },
        },
        "web": {"package.json": b"{}", ".next": {"cache": b"n" * 40}, ".turbo": {"t": b"t" * 20}},
        "cpp": {"CMakeLists.txt": b"", "cmake-build-debug": {"app.o": b"o" * 40}},
    })
    age_tree(root)
    os.utime(root / "AppData/Local/Temp/active.tmp", None)
    groups = _groups(root)
    assert set(groups["ai_temp"]) >= {"debug", "shell-snapshots", "tmp", "shell_snapshots", "scratch",
                                      "browser_recordings", "logs", "xet", "ms-playwright", "temp",
                                      "claude-session-1", "cursor-updater", "Cache_Data"}
    assert groups["temp"] == ["stale-extract"], "active Temp still flags stale entries inside it"
    assert set(groups["updater_and_logs"]) == {"SquirrelTemp", "discord-updater", "logs"}
    assert set(groups["dev_caches"]) == {"bazel"}
    assert set(groups["build_output"]) == {".next", ".turbo", "cmake-build-debug"}
    found = {name for names in groups.values() for name in names}
    assert not {"models", "hub", "settings.json", "config.json", "active.tmp"} & found


def test_new_rules_default_to_three_days_and_accept_shorter_or_longer_ages(tmp_path: Path) -> None:
    from je_file_tree.core.cleanup import DETAILS, STALE_WORKTREES
    from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting

    day = 86400.0
    now = 1_800_000_000.0
    for key in (STALE_WORKTREES, "ai_temp", "updater_and_logs"):
        assert DETAILS[key].minimum_age == 3
    root = tmp_path / "ages"
    root.mkdir()
    make_tree(root, {
        "wt-2d": {".git": b"gitdir: D:/repo/.git/worktrees/wt-2d\n", "a.py": b"x" * 20},
        "wt-4d": {".git": b"gitdir: D:/repo/.git/worktrees/wt-4d\n", "a.py": b"x" * 20},
        ".claude": {"debug": {"d.log": b"d" * 20}},
        "AppData": {"Local": {"SquirrelTemp": {"u.nupkg": b"u" * 20}}},
    })
    for folder, age in ((root / "wt-2d", 2), (root / "wt-4d", 4),
                        (root / ".claude", 2), (root / "AppData/Local/SquirrelTemp", 2)):
        stamp = now - age * day
        for current, dirs, files in os.walk(folder, topdown=False):
            for name in (*dirs, *files):
                os.utime(Path(current) / name, (stamp, stamp))
            os.utime(current, (stamp, stamp))
    scanned = scan(root).root
    default_groups = {g.key: [n.name for n in g.nodes] for g in find_cleanup(scanned, now=now) or ()}
    assert default_groups == {STALE_WORKTREES: ["wt-4d"]}, "default 3 days skips 2-day items and flags 4-day items"
    shorter = CleanupPolicy(tuple(RuleSetting(key, True, 1)
                                  for key in (STALE_WORKTREES, "ai_temp", "updater_and_logs")))
    short_groups = {group.key: sorted(node.name for node in group.nodes)
                    for group in find_cleanup(scanned, now=now, policy=shorter) or ()}
    assert short_groups[STALE_WORKTREES] == ["wt-2d", "wt-4d"]
    assert short_groups["ai_temp"] == ["debug"]
    assert short_groups["updater_and_logs"] == ["SquirrelTemp"]
    longer = CleanupPolicy((RuleSetting(STALE_WORKTREES, True, 10),))
    long_groups = {g.key: [n.name for n in g.nodes] for g in find_cleanup(scanned, now=now, policy=longer) or ()}
    assert STALE_WORKTREES not in long_groups


def test_extended_caches_respect_recency_and_keep_profile_data(tmp_path):
    paths = {
        "browser_cache": [".cache/microsoft-edge/Profile 3/GPUCache", "Library/Caches/Chromium/Default/Code Cache"],
        "package_caches": [".gradle/caches/build-cache-1", "Library/Caches/Homebrew/downloads"],
        "app_caches": ["AppData/Local/Vendor/App/EBWebView/Default/Cache/Cache_Data"],
        "shader_caches": ["AppData/Local/AMD/Dx9Cache"],
        "dev_caches": ["AppData/Local/JetBrains/Idea/index"],
        "updater_and_logs": [".npm/_logs"],
    }
    recent = ".cache/microsoft-edge/Default/Code Cache"
    protected = [".gradle/caches/build-cache-notes", "Library/Caches/Homebrew/custom", "notes/GPUCache",
                 "AppData/Local/Vendor/App/EBWebView/Default/Local Storage", recent]
    for rel in [item for items in paths.values() for item in items] + protected:
        folder = tmp_path / rel
        folder.mkdir(parents=True)
        (folder / "data").write_bytes(b"test")
    age_tree(tmp_path)
    os.utime(tmp_path / recent / "data", None)
    groups = find_cleanup(scan(tmp_path).root)
    assert {group.key: {Path(node.path).relative_to(tmp_path).as_posix() for node in group.nodes}
            for group in groups} == {key: set(items) for key, items in paths.items()}


def test_more_generated_folders_require_project_manifest_and_manual_review(tmp_path):
    builds = {"Package.swift": ".build", "build.zig": ".zig-cache", "mix.exs": "_build", "package.json": ".vite"}
    for marker, folder in builds.items():
        make_tree(tmp_path, {marker + "-project": {marker: b"", folder: {"cache": b"x"}},
                             marker + "-other": {folder: {"notes": b"keep"}}})
    age_tree(tmp_path)
    group, = find_cleanup(scan(tmp_path).root)
    assert group.key == "build_output" and group.details.risk == "manual"
    assert group.size == len(builds) and {n.name for n in group.nodes} == set(builds.values())
