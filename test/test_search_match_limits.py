"""Search count limits check all matches and keep unknown or interrupted reads distinct."""

from __future__ import annotations

import csv
import json
import subprocess
import sys

import pytest

from je_file_tree import cli, cli_reports
from je_file_tree.core.scanner import scan


@pytest.fixture
def logs(tmp_path):
    root = tmp_path / "private-build"
    root.mkdir()
    (root / "private-1.log").write_bytes(b"start\nprivate failure\nprivate failure\n")
    (root / "private-2.log").write_text("PRIVATE failure", encoding="utf-16")
    (root / "private-3.log").write_text("successful", encoding="utf-8")
    (root / "private-4.log").write_bytes(b"\0private failure")
    (root / "archive").mkdir()
    (root / "archive" / "notes.txt").write_bytes("啟動\r\n建置警告".encode("cp950"))
    return root


def _run(capsys, logs, *flags, expected=cli.OK, summary=True):
    code = cli.main(["search", str(logs), *flags, *(["--ci-summary"] if summary else [])])
    out, err = capsys.readouterr()
    assert code == expected, (out, err)
    assert not err
    rows = [json.loads(line) for line in out.splitlines()]
    if summary:
        assert len(rows) == 1 and "private" not in out.casefold()
        assert rows[0]["kind"] == "search_summary"
    else:
        assert len(rows) == 2 and rows[-1]["kind"] == "search"
        assert "match_check" not in rows[0]
    return rows[-1]


@pytest.mark.parametrize("summary", [True, False])
@pytest.mark.parametrize(("minimum", "maximum", "passed"), [
    (None, 0, False), (0, 1, False), (1, 2, True), (2, 2, True),
    (2, None, True), (3, None, False), (0, None, True), (None, 3, True),
])
def test_checks_total_matching_files_once_each_before_limit(logs, capsys, summary, minimum, maximum, passed):
    flags = ["--name", "*.log", "--contains", "private failure", "--limit", "1"]
    if minimum is not None:
        flags.extend(["--min-matches", str(minimum)])
    if maximum is not None:
        flags.extend(["--max-matches", str(maximum)])
    row = _run(capsys, logs, *flags, expected=cli.OK if passed else cli.OVER_BUDGET, summary=summary)
    assert row["count"] == 2 and row["contents"]["not_text"] == 1
    assert row["complete"] and row["match_check"] == {"min": minimum, "max": maximum, "passed": passed}
    if not summary:
        assert row["listed"] == len(row["matches"]) == 1


@pytest.mark.parametrize(("flags", "count"), [
    (["--name", "ext:txt", "--contains", "警告", "--encoding", "cp950", "-n"], 1),
    (["--name", "missing"], 0),
    (["--name", "*.log"], 4),
    (["--kind", "folders"], 1),
    (["--name", "*"], 6),
    (["--name", "ext:log", "--exclude-names", "private-4.log"], 3),
])
def test_inclusive_exact_count_and_absence_of_limits_by_default(capsys, logs, flags, count):
    base = _run(capsys, logs, *flags)
    assert "match_check" not in base
    checked = _run(capsys, logs, *flags, "--min-matches", str(count), "--max-matches", str(count))
    assert checked.pop("match_check") == {"min": count, "max": count, "passed": True}
    assert checked == base and checked["count"] == count
    assert _run(capsys, logs, *flags, "--min-matches", str(count + 1),
                expected=cli.OVER_BUDGET)["match_check"]["passed"] is False


@pytest.mark.parametrize("summary", [True, False])
def test_failed_limit_still_writes_every_selected_row_with_first_line(capsys, logs, tmp_path, summary):
    dest = tmp_path / "results.csv"
    row = _run(capsys, logs, "--name", "*.log", "--contains", "private failure", "--max-matches", "0",
               "--csv", str(dest), "-n", "--limit", "1", expected=cli.OVER_BUDGET, summary=summary)
    assert row["match_check"]["passed"] is False and row["count"] == 2
    with dest.open(encoding="utf-8-sig", newline="") as stream:
        assert sorted(r["first_match_line"] for r in csv.DictReader(stream)) == ["1", "2"]


@pytest.mark.parametrize("summary", [True, False])
@pytest.mark.parametrize("partial", ["scan", "read"])
def test_partial_work_never_returns_a_pass_or_a_definitive_failure(logs, capsys, monkeypatch, summary, partial):
    flags = ["--name", "*.log", "--contains", "private failure", "--max-matches", "0"]
    if partial == "scan":
        flags.extend(["--exclude", "archive"])
    else:
        original = cli.scan

        def changed(*args, **kwargs):
            result = original(*args, **kwargs)
            (logs / "private-1.log").write_bytes(b"replaced after scan")
            return result

        monkeypatch.setattr(cli, "scan", changed)
    data = _run(capsys, logs, *flags, expected=cli.INCOMPLETE, summary=summary)
    assert data["complete"] is False and data["count"] > 0
    assert data["match_check"] == {"min": None, "max": 0, "passed": None}
    if summary:
        assert data["partial"] == (partial == "scan")


@pytest.mark.parametrize("during_scan", [True, False])
def test_stopped_search_observes_limits_without_assuming_zero(logs, capsys, monkeypatch, during_scan):
    result = scan(logs)

    def stop(_args, cancel):
        cancel.set()
        return result, during_scan

    monkeypatch.setattr(cli, "_run_scan", stop)
    data = _run(capsys, logs, "--name", "*", "--min-matches", "2", expected=cli.INTERRUPTED)
    assert data["interrupted"] and not data["complete"] and data["count"] is None
    assert data["match_check"] == {"min": 2, "max": None, "passed": None}


@pytest.mark.parametrize("bad", [
    ["--min-matches", "2", "--max-matches", "1"], ["--min-matches", "-1"],
    ["--max-matches", "1.5"], ["--min-matches", ""], ["--max-matches", "private"],
])
def test_bad_limits_neither_scan_nor_expose_the_query(logs, capsys, monkeypatch, bad):
    monkeypatch.setattr(cli, "_run_scan", lambda *args: pytest.fail("Invalid search started scanning"))
    code = cli.main(["search", str(logs), "--name", "private", *bad, "--ci-summary"])
    out, err = capsys.readouterr()
    assert code == cli.INVALID_ARGUMENTS and not out
    assert json.loads(err) == {"kind": "error", "reason": "invalid_arguments"}


def test_no_capture_or_ranking_for_a_checked_summary(logs, capsys, monkeypatch):
    def no_rows(*args, **kwargs):
        pytest.fail("Unneeded detailed result rows")

    monkeypatch.setattr(cli_reports.heapq, "nlargest", no_rows)
    monkeypatch.setattr(cli_reports, "_entry", no_rows)
    original = cli_reports.search_contents

    def count(*args, **kwargs):
        assert kwargs["capture"] is False
        return original(*args, **kwargs)

    monkeypatch.setattr(cli_reports, "search_contents", count)
    _run(capsys, logs, "--contains", "private failure", "--min-matches", "1")


def test_process_status_is_suitable_for_build_scripts(logs):
    args = [sys.executable, "-m", "je_file_tree.cli", "search", str(logs), "--contains",
            "private failure", "--max-matches", "0", "--ci-summary"]
    run = subprocess.run(args, capture_output=True, check=False, timeout=60)  # noqa: S603
    assert run.returncode == 4 and not run.stderr and b"private" not in run.stdout
    assert json.loads(run.stdout)["match_check"]["passed"] is False
