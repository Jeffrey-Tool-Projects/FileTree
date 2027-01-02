"""Console reports are read-only JSON: usable conditions first, complete counts, and no way to act on them."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading

import pytest

from conftest import make_tree
from test_cleanup import age_tree
from je_file_tree import cli, cli_reports
from je_file_tree.cli_reports import budget_argument, days_argument, depth_argument, size_argument
from je_file_tree.core.cleanup_policy import CleanupPolicy, RuleSetting
from je_file_tree.core.custom_rules import CustomRule


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "資料"
    (root / "a" / "b").mkdir(parents=True)
    (root / "a" / "one.bin").write_bytes(b"x" * 3000)
    (root / "a" / "b" / "two.bin").write_bytes(b"x" * 3000)
    (root / "a" / "b" / "note.txt").write_bytes(b"hello")
    old = root / "plan.bak"
    old.write_bytes(b"old")
    os.utime(old, (1_600_000_000, 1_600_000_000))
    return root


def _run(capsys, *args):
    code = cli.main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, [json.loads(line) for line in captured.out.splitlines()], captured.err


def test_readme_and_guide_commands_match_the_installed_parser():
    root = Path(__file__).resolve().parents[1]
    parser = cli._parser()
    for path in (root / "README.md", *(root / "README").glob("README_*.md"), *(root / "docs").glob("guide*.md")):
        commands = [line for line in path.read_text(encoding="utf-8").splitlines()
                    if line.startswith("je-file-tree-cli ")]
        args = [parser.parse_args(shlex.split(row, posix=False)[1:]) for row in commands]
        assert {arg.command for arg in args}.issuperset(("projects", "dev-tools", "compare", "scan"))
        assert any(getattr(arg, "growth", None) for arg in args)
        assert any(arg.command == "projects" and arg.locations == 10 and arg.locations_csv for arg in args)
        if path.name.startswith("guide"):
            assert any(arg.command == "scan" and arg.project_locations_csv for arg in args)
            assert any(arg.command == "search" and arg.encoding == "cp950" and arg.ci_summary for arg in args)
            assert any(arg.command == "search" and arg.line_number and arg.contains and not arg.ci_summary
                       for arg in args)
            assert any(arg.command == "search" and arg.csv == "matches.csv" and arg.limit == 1
                       and arg.line_number and arg.encoding == "cp950" for arg in args)
            assert {arg.command for arg in args if getattr(arg, "ci_summary", False)} == {
                "projects", "dev-tools", "scan", "compare", "search", "duplicates"}


@pytest.mark.parametrize("text, value", [("0", 0), ("500", 500), ("10K", 10240), ("1.5k", 1536), ("2MiB", 2 << 20),
                                         ("1KB", 1024), ("2 mb", 2 << 20), ("1GB", 1 << 30), ("2tb", 2 << 40),
                                         ("1g", 1 << 30), (" 3 b", 3), ("9223372036854775807", (1 << 63) - 1),
                                         ("0.0000000000009094947017729282379150390625TiB", 1)])
def test_sizes(text, value):
    assert size_argument(text) == value


@pytest.mark.parametrize("parse, texts", [
    (size_argument, ["", "x", "-1", "1.5", "1Z", "nan", "inf", "9" * 30, "1e400", "K", "1e1000000",
                     "1e-9999999", "1.0000000000000000000000000000001", "5ib", "5bib"]),
    (days_argument, ["", "0", "-2", "nan", "inf", "x", "99999999"]),
    (depth_argument, ["0", "-1", "1.0", "x", "²"]),
    (cli_reports._location_limit, ["", "0", "-1", "101", "1.1", "²", "ten"]),
    (budget_argument, ["", "x", "=5", "path", "path=", "path=big"]),
])
def test_unusable_arguments_are_refused(parse, texts):
    for text in texts:
        with pytest.raises(argparse.ArgumentTypeError):
            parse(text)


def test_search(source, capsys):
    code, documents, _err = _run(capsys, "search", source, "--name", "*.bin", "--min-size", "2K", "--limit", "1")
    assert code == cli.OK and documents[0]["kind"] == "scan"
    found = documents[1]
    assert found["kind"] == "search" and found["count"] == 2 and found["listed"] == 1 and found["bytes"] == 6000
    assert found["complete"] and set(found["matches"][0]) == {"path", "folder", "bytes", "allocated_estimate_bytes",
                                                              "modified"}
    _code, documents, _err = _run(capsys, "search", source, "--name", r"^(one|two)\.bin$", "--regex",
                                  "--exclude-names", "two*", "--max-depth", "2", "--kind", "files")
    assert [os.path.basename(match["path"]) for match in documents[1]["matches"]] == ["one.bin"]


def test_search_depth_starts_at_each_selected_folder(source, tmp_path, capsys):
    other = tmp_path / "other"
    other.mkdir()
    (other / "top.txt").write_bytes(b"x")
    code, documents, _err = _run(capsys, "search", source, "--also", other, "--max-depth", "1")
    assert code == cli.OK
    assert {row["path"] for row in documents[1]["matches"]} == {
        str(source / "a"), str(source / "plan.bak"), str(other / "top.txt")}
    _, documents, _err = _run(capsys, "search", source, "--also", other, "--min-depth", "2", "--max-depth", "2")
    assert {row["path"] for row in documents[1]["matches"]} == {str(source / "a" / "one.bin"), str(source / "a" / "b")}


@pytest.mark.parametrize("args", [(), ("--name", "(a+)+", "--regex"), ("--name", " ; "),
                                  ("--min-size", "2K", "--max-size", "1K"),
                                  ("--min-depth", "3", "--max-depth", "2")])
def test_search_conditions_are_checked_before_scanning(source, capsys, monkeypatch, args):
    monkeypatch.setattr(cli, "scan", lambda *_args, **_kwargs: pytest.fail("nothing is scanned"))
    code, documents, err = _run(capsys, "search", source, *args)
    assert code == cli.INVALID_ARGUMENTS and not documents and json.loads(err)["kind"] == "error"


def test_owner_searches_record_owners(source, capsys, monkeypatch):
    seen = []
    real = cli.scan
    monkeypatch.setattr(cli, "scan", lambda root, **kwargs: seen.append(kwargs["options"]) or real(root, **kwargs))
    _run(capsys, "search", source, "--owner", "nobody-at-all")
    _run(capsys, "search", source, "--name", "x")
    assert [options.windows_owners for options in seen] == [True, False]


def test_duplicates(source, capsys):
    code, documents, _err = _run(capsys, "duplicates", source, "--min-size", "1")
    found = documents[1]
    assert code == cli.OK and found["groups"] == 1 and found["extra_bytes"] == 3000 and found["listed"] == 1
    assert sorted(os.path.basename(path) for path in found["entries"][0]["paths"]) == ["one.bin", "two.bin"]
    assert _run(capsys, "duplicates", source)[1][1]["groups"] == 0  # under 1 MiB by default


@pytest.mark.parametrize(("command", "options"), [
    ("duplicates", ("--min-size", "1")),
    ("search", ("--name", "*.bin", "--contains", "xxx")),
])
def test_changed_candidate_after_complete_scan_keeps_confirmed_results(source, capsys, monkeypatch, command, options):
    other = source / "third.bin"
    other.write_bytes(b"x" * 3000)
    scan = cli.scan

    def changed(*args, **kwargs):
        result = scan(*args, **kwargs)
        other.write_bytes(b"rewritten")
        return result

    monkeypatch.setattr(cli, "scan", changed)
    code, (summary, report), err = _run(capsys, command, source, *options)
    assert code == cli.INCOMPLETE and not err
    assert not summary["partial"] and not summary["errors"] and report["complete"] is False
    if command == "duplicates":
        assert report["groups"] == 1 and report["unreadable_files"] == 1
        assert report["entries"][0]["copies"] == 2 and report["extra_bytes"] == 3000
    else:
        assert report["count"] == report["contents"]["read"] == 2
        assert report["contents"]["unreadable"] == 1


@pytest.mark.parametrize("outcome", ["online", "shortened", "unreadable"])
def test_partial_content_search_is_distinct_from_a_complete_negative_result(source, capsys, monkeypatch, outcome):
    from je_file_tree.core.content_search import ContentMatches  # noqa: PLC0415

    def unchecked(*_args, **_kwargs):
        return ContentMatches(**{outcome: 1})

    args = ("search", source, "--name", "note.txt", "--contains", "never in sample")
    code, (_, report), _ = _run(capsys, *args)
    assert code == cli.OK and report["complete"] and not report["count"]
    monkeypatch.setattr(cli_reports, "search_contents", unchecked)
    code, (summary, report), _ = _run(capsys, *args)
    assert code == cli.INCOMPLETE and not summary["partial"] and not report["complete"] and not report["count"]


def test_cleanup_uses_the_policy_validated_before_scanning(source, capsys, tmp_path, monkeypatch):
    policy = tmp_path / "policy.json"
    policy.write_text(CleanupPolicy(custom=(CustomRule("Mine", files=("*.bak",)),)).dumps(), encoding="utf-8")
    scan = cli.scan

    def scan_after_edit(*args, **kwargs):
        policy.write_text("{}", encoding="utf-8")
        return scan(*args, **kwargs)

    monkeypatch.setattr(cli, "scan", scan_after_edit)
    code, documents, _err = _run(capsys, "cleanup", source, "--policy", policy)
    assert code == cli.OK
    assert any(group["rule"] == "custom:Mine" for group in documents[1]["groups"])


def test_cleanup_lists_candidates_and_changes_nothing(source, capsys, tmp_path):
    before = sorted(path.name for path in source.rglob("*"))
    policy = tmp_path / "policy.json"
    policy.write_text(CleanupPolicy(custom=(CustomRule("Mine", files=("*.bak",)),)).dumps(), encoding="utf-8")
    code, documents, _err = _run(capsys, "cleanup", source, "--policy", policy)
    groups = {group["rule"]: group for group in documents[1]["groups"]}
    assert code == cli.OK and groups["custom:Mine"]["risk"] == "manual" and groups["custom:Mine"]["count"] == 1
    assert sorted(path.name for path in source.rglob("*")) == before
    policy.write_text("{}", encoding="utf-8")
    assert _run(capsys, "cleanup", source, "--policy", policy)[0] == cli.INVALID_ARGUMENTS
    assert _run(capsys, "cleanup", source, "--policy", tmp_path / "missing.json")[0] == cli.IO_ERROR
    other = tmp_path / "policy.txt"
    other.write_text(CleanupPolicy().dumps(), encoding="utf-8")
    assert _run(capsys, "cleanup", source, "--policy", other)[0] == cli.INVALID_ARGUMENTS  # not a policy file
    (tmp_path / "folder.json").mkdir()
    assert _run(capsys, "cleanup", source, "--policy", tmp_path / "folder.json")[0] == cli.INVALID_ARGUMENTS
    policy.write_text(" " * 300_000, encoding="utf-8")
    assert _run(capsys, "cleanup", source, "--policy", policy)[0] == cli.INVALID_ARGUMENTS


def test_budgets_tell_over_within_and_unknown_apart(source, capsys, tmp_path):
    code, documents, _err = _run(capsys, "budget", source, "--budget", f"{source / 'a'}=1K", "--budget", f"{source}=1M")
    rows = documents[1]["budgets"]
    assert code == cli_reports.OVER_BUDGET and documents[1]["over"] and documents[1]["complete"]
    assert [(row["bytes"], row["over_by"]) for row in rows] == [(6005, 6005 - 1024), (6008, 0)]
    code, documents, _err = _run(capsys, "budget", source, "--budget", f"{source}=1M")
    assert code == cli.OK and not documents[1]["over"] and not documents[1]["unknown"]
    code, documents, _err = _run(capsys, "budget", source, "--budget", f"{source / 'gone'}=1M",
                                 "--budget", f"{tmp_path / 'elsewhere'}=1M")
    assert code == cli.INCOMPLETE and documents[1]["unknown"] and not documents[1]["complete"]
    assert [(row["bytes"], row["reason"], row["over_by"]) for row in documents[1]["budgets"]] == [
        (None, "missing", None), (None, "outside_scan", None)]


def test_over_budget_wins_the_exit_code_even_when_another_limit_is_unknown(source, capsys):
    code, (summary, report), _ = _run(capsys, "budget", source, "--budget", f"{source}=1K",
                                       "--budget", f"{source / 'gone'}=1M")
    assert code == cli_reports.OVER_BUDGET and not summary["partial"]
    assert report["over"] and report["unknown"] and not report["complete"]


def test_incomplete_scans_say_so(source, capsys):
    code, documents, _err = _run(capsys, "search", source, "--name", "bin", "--exclude", "b")
    assert code == cli.INCOMPLETE and documents[1]["complete"] is False


def test_projects_report_preserves_filtered_totals_and_policy_only_affects_review(tmp_path, capsys):
    root = tmp_path / "開發"
    root.mkdir()
    make_tree(root, {"app": {"go.work": b"1", ".git": b"222", "native": {"CMakeLists.txt": b"3",
                     "cmake-build-test": {"out.obj": b"output"}}}, "test": {"go.mod": b"x"},
                     "hidden": {"package.json": b"{}" * 50}, "fake": {"go.mod": {}}})
    age_tree(root)
    args = ("projects", root, "--kind", "Go", "--kind", "cmake", "--sort", "generated", "--limit", "1")
    code, (summary, document), err = _run(capsys, *args)
    assert code == cli.OK and summary["kind"] == "scan" and not err
    assert document["kind"] == "projects" and document["complete"] and document["sort"] == "generated"
    assert (document["detected"], document["count"], document["listed"]) == (4, 3, 1)
    row, = document["entries"]
    assert row["path"] == str(root / "app") and row["kinds"] == ["git", "go"]
    assert row["bytes"] == 11 and row["reviewable_count"] == 1 and row["complete"]
    assert "locations" not in row
    totals = document["totals"]
    assert totals["scopes"] == 2 and totals["bytes"] == 12
    assert totals["git_bytes"] == totals["other_bytes"] == 3 and totals["generated_bytes"] == 6
    assert totals["reviewable_count"] == 1 and totals["complete"]
    code, (_, details), err = _run(capsys, *args, "--locations", 10)
    assert code == cli.OK and not err
    row, = details["entries"]
    assert row["location_count"] == 2 and row["reviewable_bytes"] == details["totals"]["reviewable_bytes"] == 6
    native, pointer = row["locations"]
    assert native["kind"] == "generated" and native["reviewable"] and native["complete"]
    assert pointer["kind"] == "git_pointer" and not pointer["folder"] and not pointer["reviewable"]
    assert pointer["path"] == str(root / "app/.git") and pointer["bytes"] == 3
    single, = _run(capsys, *args, "--locations", 1)[1][1]["entries"]
    assert single["location_count"] == 2 and single["locations"] == [native]
    policy = tmp_path / "policy.json"
    policy.write_text(CleanupPolicy((RuleSetting("build_output", False, 7),)).dumps(), encoding="utf-8")
    code, (_, narrowed), err = _run(capsys, *args, "--min-size", "7", "--path-contains", "NATIVE", "--policy", policy)
    assert code == cli.OK and not err and narrowed["count"] == 1
    assert narrowed["totals"]["generated_bytes"] == 6 and narrowed["totals"]["reviewable_count"] == 0
    assert not _run(capsys, *args, "--min-size", "12")[1][1]["count"]
    policy.write_text("{}", encoding="utf-8")
    assert _run(capsys, *args, "--policy", policy)[0] == cli.INVALID_ARGUMENTS
    assert (root / "app/native/cmake-build-test/out.obj").read_bytes() == b"output"


def test_dev_tools_report_limits_preserve_store_totals_without_running_commands(tmp_path, capsys, monkeypatch):
    make_tree(tmp_path, {".cargo": {"git": {"a": b"abc"}, "registry": {"b": b"12345"}},
                         ".cache": {"pip": {"download": b"1234"}},
                         ".gradle": {"caches": {".cache": {"uv": {"item": b"123"}}}}})
    monkeypatch.setattr(subprocess, "Popen", lambda *_a, **_k: pytest.fail("external tools must not run"))
    args = ("dev-tools", tmp_path, "--tool", "Cargo", "--tool", "pip", "--sort", "size", "--store-limit", 1)
    code, (_, document), err = _run(capsys, *args, "--limit", 1)
    assert code == cli.OK and not err and document["kind"] == "dev-tools"
    assert (document["detected"], document["count"], document["listed"]) == (3, 2, 1)
    assert document["totals"]["store_count"] == 3 and document["totals"]["bytes"] == 12
    row, = document["entries"]
    assert row["tool"] == "cargo" and row["store_count"] == 2 and row["listed"] == 1 and row["bytes"] == 8
    assert row["stores"][0]["path"] == str(tmp_path / ".cargo/registry") and row["stores"][0]["bytes"] == 5
    assert _run(capsys, *args, "--min-size", 8)[1][1]["count"] == 1
    assert _run(capsys, "dev-tools", tmp_path, "--tool", "uv")[1][1]["count"] == 0


@pytest.mark.parametrize("report", ["projects", "dev-tools"])
def test_unknown_branch_under_an_inventory_row_is_visible(tmp_path, capsys, report):
    make_tree(tmp_path, {"go.mod": b"123", ".cache": {"pip": {"unread": {"x": b"4"}, "package": b"5"}}})
    code, (summary, document), _err = _run(capsys, report, tmp_path, "--exclude", "unread")
    assert code == cli.INCOMPLETE and summary["partial"] and not document["complete"]
    assert not document["totals"]["complete"] and not document["entries"][0]["complete"]
    if report == "dev-tools":
        assert not document["entries"][0]["stores"][0]["complete"]


@pytest.mark.parametrize("report, args", [("search", ("--name", "x")), ("duplicates", ()), ("cleanup", ()),
                                          ("projects", ()), ("dev-tools", ())])
def test_a_stopped_report_prints_nothing_and_returns_130(source, capsys, monkeypatch, report, args):
    real = cli.scan

    def stop_after(root, **kwargs):
        result = real(root, **kwargs)
        kwargs["cancel"].set()
        return result
    monkeypatch.setattr(cli, "scan", stop_after)
    code, documents, _err = _run(capsys, report, source, *args)
    assert code == cli.INTERRUPTED and len(documents) == 1


def test_a_stopped_budget_returns_nothing(source):
    cancel = threading.Event()
    cancel.set()
    root = cli.scan(source).root
    args = argparse.Namespace(budget=[(str(source), 1)])
    assert cli_reports.report_budget(args, root, cli.coverage_of(root), cancel) == ({}, None)


def test_projects_help_survives_a_windows_console_pipe():
    result = subprocess.run(  # noqa: S603 - fixed module and help arguments
        [sys.executable, "-m", "je_file_tree.cli", "projects", "--help"],
        env={**os.environ, "PYTHONIOENCODING": "cp1252", "LANGUAGE": "C"}, capture_output=True, check=True)
    assert "--locations" in result.stdout.decode("utf-8")


def test_no_option_moves_or_deletes_and_qt_is_never_imported(source):
    help_text = ""
    for command in (*cli_reports.REPORTS, "scan", "compare", "disks"):
        shown = subprocess.run([sys.executable, "-m", "je_file_tree.cli", command, "--help"],  # noqa: S603
                               capture_output=True, text=True, encoding="utf-8", check=True).stdout.lower()
        help_text += shown
    assert not any(f"--{word}" in help_text for word in ("delete", "remove", "trash", "move", "clean", "apply", "fix"))
    code = ("from je_file_tree.cli import main; import sys; code = main(sys.argv[1:]); "
            "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)")
    for args in (("search", "--name", "bin"), ("duplicates",), ("cleanup",), ("budget", "--budget", f"{source}=1G"),
                 ("projects",), ("dev-tools",)):
        result = subprocess.run([sys.executable, "-c", code, args[0], str(source), *args[1:]],  # noqa: S603
                                capture_output=True, text=True, encoding="utf-8", check=False)
        assert result.returncode == 0, result.stderr
