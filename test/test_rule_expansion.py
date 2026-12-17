"""End-to-end coverage for the rule catalogue and read-only preview."""

import os
import threading
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog
import pytest

from test_cleanup import age_tree, OLD
from test_gui import _wait
from je_file_tree.core.advice import MANAGED, PROTECTED
from je_file_tree.core.cleanup import DETAILS, find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting, load_policy
from je_file_tree.core.custom_rules import CustomRule
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog
from je_file_tree.gui.policy_impact import ImpactDialog, compare_rules, risk_label

_TEAMS = "AppData/Local/Packages/MSTeams_8wekyb3d8bbwe/LocalCache/Microsoft/MSTeams/EBWebView/WV2Profile_tfw"


def _fixture(root, relative):
    folder = root / relative
    folder.mkdir(parents=True)
    (folder / "data").write_bytes(b"cache")


def test_protection_takes_precedence_over_cache_grades():
    assert risk_label("shader_caches", DETAILS["shader_caches"]).startswith("A")
    assert risk_label("package_caches", DETAILS["package_caches"]).startswith("B")
    assert risk_label("teams_web", DETAILS["teams_web"]).startswith("C")
    assert risk_label("game_cache", DETAILS["game_cache"], PROTECTED).startswith("D")
    assert risk_label("browser_cache", DETAILS["browser_cache"], MANAGED).startswith("E")


def test_named_application_caches_preserve_user_data_and_require_project_evidence(tmp_path):
    expected = {
        "teams_web": {f"{_TEAMS}/{folder}" for folder in ("Cache/Cache_Data", "Code Cache", "GPUCache")},
        "game_cache": {"ProgramData/Blizzard Entertainment/Battle.net/Cache",
                       "AppData/Local/UnrealEngine/Common/DerivedDataCache", "game/Library/ShaderCache",
                       "project/.godot/imported"},
        "compiler_cache": {"android/.cxx", ".cache/deno/gen", "Library/Caches/deno/gen", "AppData/Local/deno/gen",
                           ".gradle/caches/transforms-3", ".gradle/caches/transforms-4"},
    }
    protected = {f"{_TEAMS}/IndexedDB", f"{_TEAMS}/WebStorage", "personal/Library/ShaderCache", "personal/.cxx",
                 "personal/.godot/imported", ".cache/deno/npm", "game/Assets", "project/images",
                 "AppData/Local/UnrealEngine/Common/Zen", ".gradle/caches/modules-2",
                 "ProgramData/Blizzard Entertainment/Battle.net/Games"}
    for relative in set.union(*expected.values()) | protected:
        _fixture(tmp_path, relative)
    (tmp_path / "game/ProjectSettings").mkdir()
    (tmp_path / "game/ProjectSettings/ProjectVersion.txt").touch()
    (tmp_path / "android/build.gradle.kts").touch()
    (tmp_path / "project/project.godot").touch()
    age_tree(tmp_path)
    groups = find_cleanup(scan(tmp_path).root)
    assert all(group.details.risk == "manual" for group in groups)
    assert {g.key: {Path(n.path).relative_to(tmp_path).as_posix() for n in g.nodes} for g in groups} == expected
    os.utime(tmp_path / _TEAMS / "GPUCache/data", None)
    policy = CleanupPolicy((RuleSetting("game_cache", False, 30),), ("gen",))
    revised = find_cleanup(scan(tmp_path).root, policy=policy)
    assert {g.key: len(g.nodes) for g in revised} == {"teams_web": 2, "compiler_cache": 3}


@pytest.mark.parametrize("path", ("game/Library", "game/Library/ShaderCache"))
def test_a_project_fragment_cannot_claim_unseen_project_evidence(tmp_path, path):
    _fixture(tmp_path, "game/Library/ShaderCache")
    (tmp_path / "game/ProjectSettings").mkdir()
    (tmp_path / "game/ProjectSettings/ProjectVersion.txt").touch()
    age_tree(tmp_path)
    assert not find_cleanup(scan(tmp_path / path).root)


def test_preview_select_rule_inspect_all_paths_and_invalidate_on_edit(qapp, tmp_path, monkeypatch):
    for index in range(7):
        _fixture(tmp_path, f"sample{index}/.cache/deno/gen")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    dialog = CleanupPolicyDialog(CleanupPolicy(), root, "B")
    save = dialog.buttons.button(QDialogButtonBox.StandardButton.Save)
    inspected = []

    def inspect(view):
        model = view.table.model()
        inspected.extend((model.index(i, 0).data(), model.index(i, 2).data()) for i in range(model.rowCount()))
        assert view.path.text() == inspected[0][1]
        return 0

    monkeypatch.setattr(ImpactDialog, "exec", inspect)
    try:
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        dialog.search.setText("deno/gen")
        row = dialog.table.currentRow()
        assert not dialog.table.isRowHidden(row)
        assert dialog.table.item(row, 1).text() == "Compiler and transform caches"
        assert dialog.table.item(row, 3).text() == "B · Check first · rebuild or download"
        assert not dialog.paths.isEnabled()
        dialog._controls["compiler_cache"][0].setChecked(False)
        dialog.preview()
        _wait(qapp, save.isEnabled)
        assert dialog.table.item(row, 4).text() == "7 items · 35 B"
        assert dialog.table.item(row, 5).text() == "0 items · 0 B"
        dialog.paths.click()
        assert len(inspected) == 7 and all(change == "Removed" for change, path in inspected)
        dialog.search.setText("no.such.pattern")
        assert not dialog.paths.isEnabled()
        dialog.search.clear()
        dialog.defaults.click()
        assert not save.isEnabled() and not dialog.paths.isEnabled()
        assert dialog.table.item(row, 4).text() == "—"
        dialog.preview()
        _wait(qapp, save.isEnabled)
        assert all(sign == "policy_change_same" for _, sign in dialog._impacts["compiler_cache"].paths)
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_policy_export_and_import_keep_custom_rules_and_protect_exclusions(qapp, tmp_path, monkeypatch):
    target = tmp_path / "policy.json"
    policy = CleanupPolicy((RuleSetting("teams_web", False, 60),), ("personal",),
                           (CustomRule("Old backups", files=("*.bak",)),))
    dialog = CleanupPolicyDialog(policy, None, "auto")
    try:
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(target), ""))
        dialog.search.setText("*.bak")
        assert "Old backups" in dialog.table.item(dialog.table.currentRow(), 1).text()
        dialog.export_button.click()
        assert load_policy(target.read_text(encoding="utf-8")) == dialog.policy()
        dialog.defaults.click()
        assert dialog.policy().setting("teams_web").enabled
        assert dialog.policy().exclusions == policy.exclusions and dialog.policy().custom == policy.custom
        dialog.preview()
        dialog.import_button.click()
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()
        assert dialog.policy().setting("teams_web") == policy.setting("teams_web")
        assert dialog.policy().custom == policy.custom
    finally:
        dialog.reject()
        dialog.deleteLater()


@pytest.mark.parametrize(("key", "relative", "payload"), [
    ("cuda_jit", "AppData/Roaming/NVIDIA/ComputeCache", "0/abc123"),
    ("cuda_jit", ".nv/ComputeCache", "1/def456"),
    ("cupy_kernel", ".cupy/kernel_cache", "a" * 32 + ".cubin"),
    ("cupy_kernel", ".cupy/kernel_cache", "b" * 40 + ".hsaco"),
])
def test_gpu_cache_review_is_inactive_scoped_and_read_only(tmp_path, key, relative, payload):
    folder = tmp_path / relative
    binary = folder / payload
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"compiled")
    if key == "cuda_jit":
        (folder / "index").write_bytes(b"metadata")
    assert not find_cleanup(scan(tmp_path).root)
    age_tree(tmp_path)
    root = scan(tmp_path).root
    before = find_cleanup(root)
    group, = before
    assert group.key == key and group.details.risk == "manual" and group.details.minimum_age == 30
    assert [node.path for node in group.nodes] == [str(folder)]
    disabled = CleanupPolicy((RuleSetting(key, False, 30),))
    preview = compare_rules(before, find_cleanup(root, policy=disabled), threading.Event())
    assert preview[key].paths == [(group.nodes[0], "policy_change_minus")]
    assert not find_cleanup(root, policy=CleanupPolicy(exclusions=(str(binary),)))
    assert binary.read_bytes() == b"compiled"
    for name in ("source.cu", "weights.safetensors", "model.gguf", "credentials.json", "README.txt"):
        item = binary.parent / name
        item.write_bytes(b"keep")
        age_tree(tmp_path)
        assert not find_cleanup(scan(tmp_path).root)
        item.unlink()


def test_compute_cache_rejects_missing_index_system_accounts_and_unqualified_names(tmp_path):
    for path in ("ComputeCache", "kernel_cache", "AppData/Local/NVIDIA/ComputeCache",
                 "Windows/System32/config/systemprofile/AppData/Roaming/NVIDIA/ComputeCache",
                 "Windows/ServiceProfiles/LocalService/AppData/Roaming/NVIDIA/ComputeCache"):
        _fixture(tmp_path, path)
        (tmp_path / path / "data").rename(tmp_path / path / "abc123")
        (tmp_path / path / "index").touch()
    _fixture(tmp_path, ".nv/ComputeCache")
    (tmp_path / ".nv/ComputeCache/data").rename(tmp_path / ".nv/ComputeCache/abc123")
    age_tree(tmp_path)
    assert not find_cleanup(scan(tmp_path).root)


def test_gpu_rules_preview_independent_retention_without_preselection(qapp, tmp_path):
    from je_file_tree.gui.cleanup_review import ReviewModel

    cuda = tmp_path / ".nv/ComputeCache"
    cupy = tmp_path / ".cupy/kernel_cache"
    cuda.mkdir(parents=True)
    cupy.mkdir(parents=True)
    (cuda / "index").write_bytes(b"index")
    (cupy / ("f" * 64 + ".ltoir")).write_bytes(b"kernel")
    age_tree(tmp_path)
    root = scan(tmp_path).root
    policy = CleanupPolicy((RuleSetting("cupy_kernel", True, 60),))
    groups = find_cleanup(root, policy=policy, now=OLD + 40 * 86400)
    assert [group.key for group in groups] == ["cuda_jit"]
    groups = find_cleanup(root)
    reasons = {node: group for group in groups for node in group.nodes}
    assert len(reasons) == 2 and not ReviewModel(list(reasons), reasons, [], "B").selected_nodes()
    dialog = CleanupPolicyDialog(CleanupPolicy(), root, "B")
    try:
        dialog._controls["cuda_jit"][0].setChecked(False)
        dialog._controls["cupy_kernel"][1].setValue(60)
        dialog.preview()
        _wait(qapp, dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled)
        assert dialog._impacts["cuda_jit"].after is None
        assert dialog._impacts["cupy_kernel"].after.size == 6
        assert (cuda / "index").read_bytes() == b"index"
    finally:
        dialog.reject()
        dialog.deleteLater()
