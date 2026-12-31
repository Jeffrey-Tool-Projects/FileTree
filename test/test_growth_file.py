"""Text limits travel from the editor to CI, with the same rules and protected file inputs."""

import json
import os
import threading

import pytest

from test_growth import _arguments, _run, builds as builds  # noqa: PLC0414 - shared snapshot and live scan fixture
from je_file_tree import cli
from je_file_tree.core import export, growth_input
from je_file_tree.core.compare import ComparisonCancelledError
from je_file_tree.core.growth import GrowthRule
from je_file_tree.core.growth_input import GrowthInputError, parse_limits
from je_file_tree.core.multi_scan import scan_roots


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_multiline_limits_follow_the_editor_and_preserve_folder_names(newline):
    text = newline.join(["\ufeff1.5KiB", "", "out/Windows x64/=4K", " with=equals=5", "中文=7", "#test=42B"])
    assert parse_limits(text) == [GrowthRule("", 1536), GrowthRule("out/Windows x64", 4096),
                                  GrowthRule(" with=equals", 5), GrowthRule("中文", 7), GrowthRule("#test", 42)]
    with pytest.raises(GrowthInputError) as problem:
        parse_limits(text, combined=True)
    assert (problem.value.reason, problem.value.line) == ("scope", 3)
    assert not parse_limits("\n  \n")
    assert [rule.line for rule in parse_limits(text)] == [1, 3, 4, 5, 6]
    assert hash(parse_limits(text)[0]) == hash(GrowthRule("", 1536))


@pytest.mark.parametrize("marker", ["\ufeff\ufeff", "\u2028", "\u2029"])
def test_limits_do_not_reinterpret_ambiguous_editor_characters(marker):
    with pytest.raises(GrowthInputError) as problem:
        parse_limits(marker + "dist=7")
    assert problem.value.line == 1 and problem.value.reason == "invalid"


@pytest.mark.parametrize("width", [1, 2, 3, 4, 5, 8, 12, 16, 32, 1024])
def test_rule_groups_preserve_line_numbers_and_literal_separators(monkeypatch, width):
    monkeypatch.setattr(growth_input, "_GROUP_CHARS", width)
    name = "專案\x85檔案📁/" + "long=" * 28
    text = f"\ufeff1G\r\n\r\n\n\r{name}=2M\r \t\r\nlogs=0"
    rules = parse_limits(text)
    assert [rule.line for rule in rules] == [1, 5, 7]
    assert [rule.path for rule in rules] == ["", name, "logs"]
    for extra, reason in [("logs=2", "duplicate"), ("\u2028", "invalid"), ("\u2029", "invalid")]:
        with pytest.raises(GrowthInputError) as problem:
            parse_limits(text + "\r\n\n" + extra)
        assert (problem.value.line, problem.value.reason) == (9, reason)


def test_a_bad_first_rule_never_splits_the_rest_of_a_large_file(monkeypatch):
    lengths = []
    original = growth_input.paced_entries

    def remember(lines, cancel):
        lengths.append(len(lines))
        return original(lines, cancel)

    monkeypatch.setattr(growth_input, "paced_entries", remember)
    with pytest.raises(GrowthInputError) as problem:
        parse_limits("bad=\n" + "ab=1\n" * 50_000)
    assert problem.value.line == 1
    assert len(lengths) == 1 and lengths[0] < 50_000


def test_cancellation_during_blank_lines_stops_before_the_next_invalid_rule(monkeypatch):
    cancel = threading.Event()
    monkeypatch.setattr(growth_input, "give_way", cancel.set)
    empty = "\r\n" * 50_000
    with pytest.raises(ComparisonCancelledError):
        parse_limits(empty + "invalid", cancel=cancel)
    assert parse_limits(empty + "0")[0].line == 1 + len(empty) // 2


@pytest.mark.parametrize("line", [0, -10, 1.5, True])
def test_source_lines_are_one_based_whole_numbers(line):
    with pytest.raises(ValueError):
        GrowthRule("logs", 8, line=line)


@pytest.mark.parametrize("source", ["existing", "new"])
@pytest.mark.parametrize("total", [8, 1300])
def test_cancel_discards_the_last_batch_of_whole_or_partial_limits(source, total, monkeypatch):
    cancel = threading.Event()
    seen = []
    original = growth_input.folder_key

    def key(path):
        seen.append(path)
        if len(seen) == 7:
            cancel.set()
        return original(path)

    monkeypatch.setattr(growth_input, "folder_key", key)
    rules = (GrowthRule(f"dist/{i}", 5) for i in range(total))
    text = "\n".join(f"logs/{i}=1" for i in range(total))
    with pytest.raises(ComparisonCancelledError):
        parse_limits(text, existing=rules if source == "existing" else (), cancel=cancel)
    assert 7 <= len(seen) <= growth_input.PACE_EVERY


@pytest.mark.parametrize("live", [False, True])
def test_limits_from_a_file_and_inline_arguments_produce_the_same_report(tmp_path, builds, capsys, live):
    path = tmp_path / "工程 上限.txt"
    path.write_bytes("\ufeff3KiB\r\n\r\ndist=3K\r\n新增=1\r\nwith=equals=3".encode())
    args = _arguments(builds, live)
    target = tmp_path / "share.html"
    options = ("--breakdown", "--shared-changes-html" if live else "--shared-html", target, "--limit", 1)
    inline = ("--max-growth", "3KiB", "--growth-budget", "dist=3K", "--growth-budget", "新增=1",
              "--growth-budget", "with=equals=3")
    status, rows, errors = _run(capsys, *args, *options, *inline)
    original = target.read_bytes()
    assert status == cli.OVER_BUDGET and not errors
    code, data, errors = _run(capsys, *args, *options, "--growth-file", path)
    assert code == status and not errors and data[-1] == rows[-1]
    assert target.read_bytes() == original and path.name.encode() not in original
    expected = _run(capsys, *args, *inline, "--ci-summary")
    assert _run(capsys, *args, "--ci-summary", "--growth-file", path) == expected
    assert expected[1][0]["growth_budget"] == {"checked": 4, "exceeded": 1, "unknown": 0, "max_over_by": 1024}


def test_multiple_files_add_to_inline_limits_in_a_stable_order(builds, tmp_path, capsys):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("dist=4096\n", "utf-8")
    b.write_text("removed=1\n", "utf-8")
    args = _arguments(builds, False)
    code, (report,), err = _run(capsys, *args, "--growth-file", a, "--max-growth", 0, "--growth-file", b)
    assert code == cli.INCOMPLETE and not err
    assert [item["path"] for item in report["growth_budget"]["budgets"]] == ["", "dist", "removed"]
    b.write_text("\n\n./dist/=1\n", "utf-8")
    code, docs, err = _run(capsys, *args, "--growth-file", a, "--growth-file", b)
    assert code == cli.INVALID_ARGUMENTS and not docs and "b.txt" in err and "line 3" in err


@pytest.mark.parametrize(("contents", "reason"), [
    (b"", "at least one"), (b" \r\n\t", "at least one"), (b"\xff", "UTF-8"), (b"dist=1\n\n../x=4", "line 3"),
    (b"dist=2\n./dist/=1", "line 2"), (b"=1", "line 1"), (b"logs=1\n0.7B", "line 2"),
    (b"1T", "line 1"), (b"dist=2\nout=1K\n", "line 2"),
])
def test_bad_limits_stop_before_scanning_or_exporting(tmp_path, capsys, monkeypatch, contents, reason):
    source, target = tmp_path / "secret-build.txt", tmp_path / "result.html"
    source.write_bytes(contents)
    target.write_bytes(b"previous")
    monkeypatch.setattr(cli, "_run_scan", lambda *_args: pytest.fail("attempted a scan"))
    args = ("scan", tmp_path, "--compare", "secret-input.json", "--changes-html", target, "--growth-file",
            source, "--max-growth", "1G", "--growth-budget", "out=3")
    code, docs, err = _run(capsys, *args)
    assert code == cli.INVALID_ARGUMENTS and not docs and reason in err and source.name in err
    code, docs, err = _run(capsys, *args, "--ci-summary")
    assert code == cli.INVALID_ARGUMENTS and not docs
    assert json.loads(err) == {"kind": "error", "reason": "invalid_arguments"}
    assert target.read_bytes() == b"previous" and source.read_bytes() == contents


@pytest.mark.parametrize("failure", ["directory", "missing", "large", "outside", "bad-root"])
def test_unreadable_file_keeps_details_out_of_ci(failure, tmp_path, builds, capsys, monkeypatch):
    allowed = tmp_path / "approved"
    allowed.mkdir()
    path = tmp_path / "private-growth.txt"
    if failure == "directory":
        path.mkdir()
    elif failure != "missing":
        path.write_bytes(b"dist=1\n")
    if failure == "large":
        monkeypatch.setattr(growth_input, "MAX_LIMIT_BYTES", 2)
    if failure in ("outside", "bad-root"):
        monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(allowed) if failure == "outside" else "relative")
    monkeypatch.setattr(cli, "_run_scan", lambda *_args: pytest.fail("ran scan without valid limits"))
    monkeypatch.setattr(cli, "load_saved", lambda *_a, **_kw: pytest.fail("read baseline first"))
    code, rows, err = _run(capsys, *_arguments(builds, True), "--growth-file", path, "--ci-summary")
    assert code == cli.IO_ERROR and not rows
    assert json.loads(err) == {"kind": "error", "reason": "comparison_failed"}


def test_baseline_only_never_reads_a_growth_file_and_an_allowed_pair_can_use_one(builds, tmp_path, capsys,
                                                                               monkeypatch):
    source = tmp_path / "limits.txt"
    code, rows, err = _run(capsys, "scan", builds[2], "--growth-file", source)
    assert code == cli.INVALID_ARGUMENTS and not rows and "require --compare" in err
    source.write_text("dist=4K", encoding="utf-8")
    monkeypatch.setenv("FILETREE_SCAN_INPUT_ROOT", str(tmp_path))
    assert _run(capsys, *_arguments(builds, False), "--growth-file", source)[0] == cli.OK


@pytest.mark.parametrize("option", ["--csv", "--json", "--projects-csv", "--changes-html", "--shared-changes-html"])
@pytest.mark.parametrize("alias", [False, True])
def test_growth_file_and_hardlinks_are_protected_before_scanning(option, alias, tmp_path, builds, monkeypatch, capsys):
    source = tmp_path / "growth.txt"
    source.write_bytes(b"dist=4K")
    target = source
    if alias:
        target = tmp_path / "other.txt"
        target.hardlink_to(source)
    monkeypatch.setattr(cli, "_run_scan", lambda *_a: pytest.fail("attempted scan"))
    code, rows, err = _run(capsys, *_arguments(builds, True), "--growth-file", source, option, target)
    assert code == cli.INVALID_ARGUMENTS and not rows and "--growth-file" in err
    assert source.read_bytes() == b"dist=4K" and os.path.samefile(source, target)


def test_growth_file_identity_survives_a_rename_during_report_writing(tmp_path, builds, monkeypatch, capsys):
    source, target = tmp_path / "limits.txt", tmp_path / "changes.csv"
    source.write_bytes(b"dist=4K")
    convert = export.spreadsheet_text

    def aligned(value):
        if source.exists():
            source.rename(target)
        return convert(value)

    monkeypatch.setattr(export, "spreadsheet_text", aligned)
    code, rows, err = _run(capsys, *_arguments(builds, False), "--growth-file", source, "--csv", target)
    assert code == cli.IO_ERROR and not rows and "different file" in err
    assert target.read_bytes() == b"dist=4K"
    assert not list(tmp_path.glob(".file-tree-*.tmp"))


def test_combined_scans_accept_only_whole_limits_from_a_file(tmp_path, builds, capsys):
    old = tmp_path / "multi.json"
    first, second = builds[2], tmp_path / "extra"
    second.mkdir()
    export.export_json(scan_roots([first, second]).root, old)
    source = tmp_path / "limits.txt"
    for args in (("compare", old, old), ("scan", first, "--also", second, "--compare", old)):
        source.write_bytes(b"0\n")
        assert _run(capsys, *args, "--growth-file", source)[0] == cli.OK
        source.write_bytes(b"0\ndist=10")
        code, rows, err = _run(capsys, *args, "--growth-file", source)
        assert code == cli.INVALID_ARGUMENTS and not rows and err
