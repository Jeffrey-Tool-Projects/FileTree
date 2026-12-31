"""One saved review policy applies to the project totals in every scan export."""

from __future__ import annotations

import json

import pytest

from test_ci_inventories import _count_calls, _run
from test_inventory_csv import _read
from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared workspace
from je_file_tree import cli, cli_reports
from je_file_tree.core.cleanup_policy import CleanupPolicy
from je_file_tree.core.projects import ProjectInventory


@pytest.mark.parametrize("bom", [False, True])
def test_one_read_for_all_outputs_matches_projects_and_leaves_sizes_unchanged(
        build_workspace, tmp_path, monkeypatch, capsys, bom):
    root, policy = build_workspace
    source = tmp_path / "private-review.json"
    source.write_text(policy.dumps(), encoding="utf-8-sig" if bom else "utf-8")
    old = tmp_path / "previous.json"
    _run(capsys, "scan", root, "--json", old)
    baseline = _run(capsys, "scan", root, "--compare", old, "--inventories")
    separate = _run(capsys, "projects", root, "--policy", source)
    calls = []
    for module, name in ((cli_reports, "read_selected_text"), (cli, "scan"), (ProjectInventory, "collect"),
                         (cli, "dev_tools"), (cli, "summarise_tools")):
        _count_calls(monkeypatch, module, name, calls)
    scan = cli._run_scan

    def change_policy_after_read(*args):
        source.write_text(CleanupPolicy().dumps(), encoding="utf-8")
        return scan(*args)

    monkeypatch.setattr(cli, "_run_scan", change_policy_after_read)
    html, projects, paths = [tmp_path / name for name in ("report.html", "projects.csv", "paths.csv")]
    current = _run(capsys, "scan", root, "--compare", old, "--policy", source, "--inventories",
                   "--inventory-html", html, "--projects-csv", projects, "--project-locations-csv", paths)
    assert calls == ["read_selected_text", "scan", "collect", "summarise_tools"]
    assert "private" not in json.dumps(current)
    totals = current["inventories"]["projects"]["totals"]
    assert totals == separate["totals"] and totals["reviewable_count"] == 3 and totals["reviewable_bytes"] == 710
    assert totals["generated_bytes"] == 8810
    rows = [row for row in _read(projects) if row["included_in_totals"] == "1"]
    assert sum(int(row["reviewable_bytes"]) for row in rows) == 710
    assert sum(int(row["size_bytes"]) for row in _read(paths) if row["reviewable"] == "1") == 710
    text = html.read_text("utf-8")
    assert "710 B" in text and "private" not in text and "node_modules" not in text
    for key in ("reviewable_count", "reviewable_bytes"):
        assert totals.pop(key) < baseline["inventories"]["projects"]["totals"].pop(key)
    assert current == baseline


@pytest.mark.parametrize("flag", ["--projects-csv", "--project-locations-csv", "--inventory-html"])
def test_policy_can_control_a_single_export_without_a_summary(flag, build_workspace, tmp_path, capsys):
    root, policy = build_workspace
    source, target = tmp_path / "policy.json", tmp_path / "report"
    source.write_text(policy.dumps(), encoding="utf-8")
    assert cli.main(["scan", str(root), flag, str(target), "--policy", str(source)]) == cli.OK
    assert "inventories" not in json.loads(capsys.readouterr().out)
    if flag == "--inventory-html":
        assert "710 B" in target.read_text("utf-8")
    elif flag == "--projects-csv":
        assert sum(int(row["reviewable_count"]) for row in _read(target) if row["included_in_totals"] == "1") == 3
    else:
        assert sum(int(row["reviewable"]) for row in _read(target)) == 3


@pytest.mark.parametrize("flag", ["--projects-csv", "--project-locations-csv", "--dev-tools-csv",
                                  "--inventory-html", "--folders", "--largest", "--json", "--treemap",
                                  "--file-types", "--html", "--excel", "--folder-page", "--csv", "--changes-html",
                                  "--shared-changes-html"])
def test_policy_file_and_hard_links_are_protected_before_scanning(
        flag, tmp_path, build_workspace, monkeypatch, capsys):
    root, policy = build_workspace
    source = tmp_path / "private.json"
    alias = tmp_path / "result"
    original = policy.dumps().encode("utf8")
    source.write_bytes(original)
    alias.hardlink_to(source)
    previous = tmp_path / "before.json"
    _run(capsys, "scan", root, "--json", previous)
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("must refuse before scanning"))
    for output in (source, alias):
        args = ["scan", str(root), "--compare", str(previous), "--ci-summary", "--inventories",
                "--policy", str(source), flag, str(output)]
        assert cli.main(args) == cli.INVALID_ARGUMENTS
        streams = capsys.readouterr()
        assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "invalid_arguments"}
        assert output.read_bytes() == original and source.samefile(alias)


@pytest.mark.parametrize("stage", ["scan", "write"])
@pytest.mark.parametrize("protected", ["policy", "limits", "snapshot"])
def test_alias_appearing_during_scan_or_publication_cannot_overwrite_an_input(
        stage, protected, tmp_path, build_workspace, monkeypatch, capsys):
    root, policy = build_workspace
    source = tmp_path / "private.json"
    source.write_text(policy.dumps(), encoding="utf8")
    limits, previous = tmp_path / "limits.txt", tmp_path / "old.json"
    limits.write_text("1GiB", encoding="utf8")
    _run(capsys, "scan", root, "--json", previous)
    original = {"policy": source, "limits": limits, "snapshot": previous}[protected]
    data = original.read_bytes()
    target, first = tmp_path / "report.html", tmp_path / "first.csv"
    first.write_bytes(b"prior")
    module, hook = (cli, "_run_scan") if stage == "scan" else (cli, "write_inventory_page")
    run = getattr(module, hook)

    def move(*args, **kwargs):
        if stage == "write":
            target.hardlink_to(original)
        result = run(*args, **kwargs)
        if stage == "scan":
            target.hardlink_to(original)
        return result

    monkeypatch.setattr(module, hook, move)
    args = ["scan", str(root), "--policy", str(source), "--compare", str(previous), "--growth-file",
            str(limits), "--inventory-html", str(target), "--folders", str(first), "--ci-summary"]
    assert cli.main(args) == cli.IO_ERROR
    streams = capsys.readouterr()
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "comparison_failed"}
    assert target.samefile(original) and target.read_bytes() == data and not list(tmp_path.glob(".file-tree-*.tmp"))
    assert (first.read_bytes() == b"prior") == (stage == "scan")


@pytest.mark.parametrize("extra", [(), ("--dev-tools-csv", "stores.csv"), ("--json", "snapshot.json")])
def test_unused_policy_cannot_be_mistaken_for_a_scan_exclusion(extra, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("must refuse before scanning"))
    assert cli.main(["scan", ".", "--policy", "does-not-exist.json", *extra]) == cli.INVALID_ARGUMENTS
    assert "--policy requires" in capsys.readouterr().err and not list(tmp_path.iterdir())


@pytest.mark.parametrize(("case", "status"), [("missing", cli.IO_ERROR), ("wrong", cli.INVALID_ARGUMENTS),
                                               ("changed", cli.INVALID_ARGUMENTS), ("oversize", cli.INVALID_ARGUMENTS),
                                               ("format", cli.INVALID_ARGUMENTS), ("utf8", cli.INVALID_ARGUMENTS)])
def test_policy_must_be_valid_before_scan_and_never_leaks_to_ci_logs(
        case, status, tmp_path, build_workspace, monkeypatch, capsys):
    root, policy = build_workspace
    source = tmp_path / ("private.txt" if case == "wrong" else "private.json")
    if case != "missing":
        payload = {"format": b'{"client":"private"}', "oversize": b" " * 256001, "utf8": bytes([255])}
        source.write_bytes(payload.get(case, policy.dumps().encode("utf8")))
    if case == "changed":
        original = cli_reports.read_selected_text

        def replace_before_read(*args, **kwargs):
            source.rename(tmp_path / "old-policy.json")
            source.write_text(CleanupPolicy().dumps(), encoding="utf8")
            return original(*args, **kwargs)

        monkeypatch.setattr(cli_reports, "read_selected_text", replace_before_read)
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("must refuse before scanning"))
    assert cli.main(["scan", str(root), "--inventories", "--ci-summary", "--policy", str(source)]) == status
    streams = capsys.readouterr()
    reason = "scan_failed" if status == cli.IO_ERROR else "invalid_arguments"
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": reason}
