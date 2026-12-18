"""Every default clean-up rule: a hit, an age refusal, a missing-marker refusal and a read-only run.

Stage 21 acceptance (``progress.md`` #173): each rule has a hit, an exclusion and a simulated run, and
saves, raw footage, sign-in data and projects next to a candidate are never selected. Each case builds
its own made-up home under pytest's temporary folder from the rule's first path pattern; the few rules
that need positive evidence (a Telegram ``binlog``, a CUDA ``index``, hashed CuPy binaries, ``.pyc``
files, ``pyvenv.cfg``, ``conda-meta``) get exactly that. Stale Git worktrees have their own tests.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.cleanup_catalog import RULES, STALE_WORKTREES
from je_file_tree.core.scanner import scan

OLD = 1_600_000_000  # far older than every rule's minimum age
CASES = [rule for rule in RULES if rule.key != STALE_WORKTREES]
# Evidence some rules ask for inside the matched folder before they suggest it.
EVIDENCE = {
    "AppData/Roaming/Telegram Desktop/tdata/user_data/cache": {"binlog": b"b", "0a1b2c": b"c" * 64},
    "AppData/Roaming/NVIDIA/ComputeCache": {"index": b"i"},
    ".cupy/kernel_cache": {"0123456789abcdef0123456789abcdef.cubin": b"k" * 64},
    "__pycache__": {"module.cpython-312.pyc": b"p" * 64},
    ".venv": {"pyvenv.cfg": b"home = /usr\n"},
    ".conda": {"conda-meta/history": b"h"},
}
# Rules that keep a whole folder holding anything but their own generated files.
ONLY_GENERATED = {".cupy/kernel_cache", "__pycache__"}
# What a person keeps beside generated data: none of it may ever be part of a suggestion.
PROTECTED = {
    "Saved Games/Game/slot1.sav": b"save",
    "Documents/My Games/Game/Saves/profile.sav": b"save",
    "Videos/Shoot/A001_C002.braw": b"raw footage",
    "Pictures/Raw/IMG_0001.CR3": b"raw photo",
    "AppData/Local/Google/Chrome/User Data/Default/Login Data": b"sign-in",
    "AppData/Local/Google/Chrome/User Data/Default/Cookies": b"sign-in",
    "AppData/Roaming/Telegram Desktop/tdata/key_datas": b"sign-in",
    "Projects/app/src/main.py": b"print('mine')\n",
    "Projects/app/README.md": b"# mine\n",
}


def _id(rule) -> str:
    return f"{rule.key}:{(rule.folders or rule.files)[0]}"


def _target(home: Path, rule) -> Path:
    """Build the rule's first pattern inside ``home`` with any evidence it needs; return the candidate."""
    if rule.files:
        parent = home / (rule.in_folder or "Example")
        parent.mkdir(parents=True, exist_ok=True)
        target = parent / rule.files[0].replace("*", "example")
        target.write_bytes(b"x" * 64)
        return target
    pattern = rule.folders[0].lstrip("/")
    folder = home / pattern.replace("*", "Example")
    folder.mkdir(parents=True, exist_ok=True)
    if pattern not in ONLY_GENERATED:
        (folder / "0123456789abcdef").write_bytes(b"x" * 64)
    for name, data in EVIDENCE.get(pattern, {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    for marker in rule.beside[:1]:
        (folder.parent / marker).write_bytes(b"[project]\n")
    # The person's own files sit right beside the generated folder too.
    (folder.parent / "keep-me.txt").write_bytes(b"mine")
    return folder


def _protect(home: Path) -> list[Path]:
    paths = []
    for relative, data in PROTECTED.items():
        path = home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(data)
        paths.append(path)
    return paths


def _age(root: Path) -> None:
    for folder, directories, files in os.walk(root, topdown=False):
        for name in (*directories, *files):
            os.utime(Path(folder) / name, (OLD, OLD))
        os.utime(folder, (OLD, OLD))


def _state(root: Path) -> dict[str, tuple[int, int, bytes]]:
    return {str(path): (path.stat().st_size, path.stat().st_mtime_ns, path.read_bytes())
            for path in sorted(root.rglob("*")) if path.is_file()}


def _selected(root: Path) -> dict[str, list[Path]]:
    groups = find_cleanup(scan(root).root)
    assert groups is not None
    return {group.key: [Path(node.path) for node in group.nodes] for group in groups}


def _covers(chosen: list[Path], path: Path) -> bool:
    return any(path == node or path.is_relative_to(node) for node in chosen)


@pytest.mark.parametrize("rule", CASES, ids=_id)
def test_each_rule_hits_its_own_data_and_never_what_is_kept_beside_it(tmp_path: Path, rule) -> None:
    home = tmp_path / "home"
    target = _target(home, rule)
    kept = [*_protect(home), *home.rglob("keep-me.txt")]
    _age(home)
    before = _state(home)
    selected = _selected(home)
    assert _state(home) == before, "a suggestion run reads only: nothing is moved, written or touched"
    assert _covers(selected.get(rule.key, []), target), f"{rule.key} did not suggest {target}"
    everything = [node for nodes in selected.values() for node in nodes]
    assert not [path for path in kept if _covers(everything, path)]
    if rule.beside:
        assert not _covers(everything, target.parent / rule.beside[0])


@pytest.mark.parametrize("rule", CASES, ids=_id)
def test_each_rule_leaves_recent_data_alone(tmp_path: Path, rule) -> None:
    home = tmp_path / "home"
    target = _target(home, rule)
    _age(home)
    recent = target if target.is_file() else next(path for path in target.rglob("*") if path.is_file())
    os.utime(recent, None)
    if target.is_dir():
        os.utime(target, None)
    assert not _covers(_selected(home).get(rule.key, []), recent)


@pytest.mark.parametrize("rule", [rule for rule in CASES if rule.beside], ids=_id)
def test_a_project_folder_name_without_its_project_file_is_someone_s_own(tmp_path: Path, rule) -> None:
    home = tmp_path / "home"
    target = _target(home, rule)
    for marker in rule.beside:
        (target.parent / marker).unlink(missing_ok=True)
    _age(home)
    assert not _covers(_selected(home).get(rule.key, []), target)


def test_one_home_holding_every_rule_suggests_every_group_and_nothing_kept(tmp_path: Path) -> None:
    home = tmp_path / "home"
    targets = {}
    for index, rule in enumerate(CASES):
        root = home if not rule.beside else home / "Projects" / f"p{index}"  # one project file per project
        targets[(rule.key, index)] = _target(root, rule)
    kept = [*_protect(home), *home.rglob("keep-me.txt")]
    _age(home)
    before = _state(home)
    selected = _selected(home)
    assert _state(home) == before
    assert {key for key, _ in targets} <= set(selected)
    everything = [node for nodes in selected.values() for node in nodes]
    assert all(_covers(selected[key], target) for (key, _), target in targets.items())
    assert not [path for path in kept if _covers(everything, path)]


@pytest.mark.parametrize("pattern", sorted(ONLY_GENERATED))
def test_a_generated_folder_holding_something_else_is_kept_whole(tmp_path: Path, pattern: str) -> None:
    rule = next(rule for rule in CASES if rule.folders[:1] == (pattern,))
    home = tmp_path / "home"
    target = _target(home, rule)
    (target / "notes.txt").write_bytes(b"mine")
    _age(home)
    assert not _covers(_selected(home).get(rule.key, []), target / "notes.txt")
