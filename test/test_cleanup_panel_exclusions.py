"""Lasting exclusions go through the same editable preview as other clean-up policy changes."""

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QDialog, QDialogButtonBox

from test_cleanup import age_tree
from test_gui import _wait, window as window  # noqa: PLC0414 - explicit fixture re-export
from je_file_tree.core.cleanup import find_cleanup
from je_file_tree.core.cleanup_policy import CleanupPolicy, load_policy
from je_file_tree.core.scanner import scan
from je_file_tree.gui.cleanup_policy_dialog import CleanupPolicyDialog
from je_file_tree.gui.scan_worker import analyse
from je_file_tree.gui.window_settings import CLEANUP_POLICY_KEY


def _select(panel, name):
    group, row = next((g, i) for g, group in enumerate(panel.groups)
                      for i, node in enumerate(group.nodes) if node.path == str(name))
    index = panel.model.index(row, 0, panel.model.index(group, 0))
    panel.view.selectionModel().select(index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)


def test_exclude_profile_after_preview_preserves_other_profile_and_scan(window, qapp, tmp_path, monkeypatch):
    root = tmp_path / "source"
    browser = root / "AppData/Local/Google/Chrome/User Data"
    profile = browser / "Default"
    shared = profile / "Shared Dictionary/cache"
    other = browser / "Profile 1/Cache"
    for folder in (shared, profile / "Cache", other, browser / "ShaderCache"):
        folder.mkdir(parents=True)
        (folder / "data").write_bytes(b"example")
    age_tree(root)
    window.results.show_outcome(analyse(scan(root)))
    panel = window.results.cleanup
    _wait(qapp, lambda: not panel.busy)
    _select(panel, browser / "ShaderCache")
    assert not panel.exclude_profile.isEnabled()
    _select(panel, shared)
    assert panel.exclude_profile.isEnabled() and panel.exclude.isEnabled()
    proposals = []

    def edit(dialog):
        save = dialog.buttons.button(QDialogButtonBox.StandardButton.Save)
        _wait(qapp, save.isEnabled)
        proposals.append(dialog.policy().exclusions)
        return QDialog.DialogCode.Rejected if len(proposals) == 1 else QDialog.DialogCode.Accepted

    monkeypatch.setattr(CleanupPolicyDialog, "exec", edit)
    panel.exclude.click()
    assert proposals == [(str(shared),)] and not panel._policy.exclusions
    panel.exclude_profile.click()
    _wait(qapp, lambda: not panel.busy)
    assert proposals[-1] == (str(profile),)
    assert load_policy(window.settings.value(CLEANUP_POLICY_KEY)).exclusions == proposals[-1]
    assert {node.path for group in panel.groups for node in group.nodes} == {str(other), str(browser / "ShaderCache")}
    assert window.results.tree_model.root.size == 4 * len(b"example")
    assert window.exclusions() == []


def test_excluding_parent_protects_scans_started_in_its_descendants(tmp_path):
    profile = tmp_path / "Default"
    nested = profile / "data"
    nested.mkdir(parents=True)
    (nested / "old.dmp").write_bytes(b"dump")
    age_tree(tmp_path)
    root = scan(nested).root
    assert find_cleanup(root)
    assert find_cleanup(root, policy=CleanupPolicy(exclusions=(str(profile),))) == []


def test_policy_prefill_deduplicates_and_rejects_extra_lines(qapp, tmp_path):
    policy = CleanupPolicy(exclusions=("*.private",))
    dialog = CleanupPolicyDialog(policy, None, "B")
    try:
        path = str(tmp_path / "cache")
        dialog.propose_exclusions((path + "\n*.dmp",))
        assert dialog.policy().exclusions == policy.exclusions
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled()
        dialog.propose_exclusions((path, path))
        assert dialog.policy().exclusions == ("*.private", path)
    finally:
        dialog.reject()
        dialog.deleteLater()
