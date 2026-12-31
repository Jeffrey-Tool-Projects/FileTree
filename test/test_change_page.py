"""Comparison reports keep their totals, preview, language, source inputs and incomplete status."""

import csv
import json
import os
import re
import subprocess
import sys
import threading

import pytest

from conftest import make_tree
from je_file_tree import cli
from je_file_tree.core import export
from je_file_tree.core.change_page import ChangePage, ScanStamp, write_change_page
from je_file_tree.core.change_report import ChangeFilter, ChangeReport
from je_file_tree.core.compare import ComparisonCancelledError, FolderChange
from je_file_tree.core.growth import GrowthCheck
from je_file_tree.core.scanner import scan
from je_file_tree.report_files import LANGUAGES, change_labels


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("shared", [True, False])
def test_limits_have_script_free_status_filters_independent_of_folder_rows(language, shared, tmp_path):
    checks = (
        GrowthCheck("private-over", 1, 3, 14, 11, 10, None),
        GrowthCheck("private-within", 7, 2, 3, 1, 0, None),
        GrowthCheck("private-missing", 4, None, None, None, None, "missing"),
        GrowthCheck("private-also", 0, 1, 3, 2, 2, None),
    )
    before = ScanStamp("private-root", "2026-01-01", 64)
    after = ScanStamp("private-root", None, 78)
    changes = ChangeReport(1, (FolderChange("private-over", None, 3, 14),))
    target = tmp_path / "limits.html"
    labels = change_labels(language)
    write_change_page(ChangePage(before, after, changes, budgets=checks), target, labels, shared=shared)
    page = target.read_text("utf8")
    assert labels["saved_limit_stats"].format(count=4, over=2, unknown=1) in page
    assert labels["delta_show_limits"] in page and labels["delta_print_limits"] in page
    assert '<a href="#changes"' in page and 'id="changes" tabindex="-1"' in page
    assert page.count('aria-controls="check-rows"') == 4 and page.count('id="check-rows"') == 1
    assert page.count(' checked>') == 1 and 'id="show-all" aria-controls="check-rows" checked>' in page
    for status, key, count in (("all", "delta_limit_all", 4), ("over", "budget_over", 2),
                               ("unknown", "budget_unknown", 1), ("within", "budget_within", 1)):
        assert f'<label for="show-{status}">{labels[key]} <b>{count}</b></label>' in page
    assert re.findall(r'<tr data-check="([^"]+)">', page) == ["over", "within", "unknown", "over"]
    assert page.index("</fieldset>") < page.index('id="changes"')
    assert ("private-" in page) != shared
    assert "<script" not in page and "https://" not in page and "http://" not in page


def test_no_irrelevant_options_for_identical_or_absent_statuses(tmp_path):
    target = tmp_path / "report.html"
    stamp = ScanStamp("input", None, 0)
    labels = change_labels("en")
    checked = GrowthCheck("", 1, 0, 0, 0, 0, None)
    for cases in ((), (checked,)):
        write_change_page(ChangePage(stamp, stamp, ChangeReport(0, ()), budgets=cases), target, labels)
        page = target.read_text("utf-8")
        assert "<input" not in page and "<fieldset" not in page
        assert ('href="#changes"' in page) == bool(cases)
        assert (labels["saved_limit_stats"].format(count=1, over=0, unknown=0) in page) == bool(cases)


@pytest.fixture
def pair(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    make_tree(tmp_path, {"old": {"output": {"old": b"1"}, "logs": {"trace": b"x" * 8192}},
                         "new": {"output": {"bundle": b"1" * 4097}, "logs": {}, "empty": {}}})
    first, second = tmp_path / "before.json", tmp_path / "after.json"
    export.export_json(scan(old).root, first)
    export.export_json(scan(new).root, second)
    return first, second, new


def _run(capsys, *args):
    code = cli.main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, [json.loads(line) for line in captured.out.splitlines()], captured.err


@pytest.mark.parametrize("live", [True, False])
def test_html_preview_is_bounded_and_limits_still_use_unfiltered_whole_scopes(tmp_path, pair, capsys, live):
    first, second, root = pair
    html, csv_file = tmp_path / "change.html", tmp_path / "every.csv"
    args = ("scan", root, "--compare", first, "--changes-html") if live else ("compare", first, second, "--html")
    code, documents, errors = _run(capsys, *args, html, "--csv", csv_file, "--language", "zh-TW",
                                   "--max-growth", "0", "--growth-budget", "output=1KiB",
                                   "--growth-budget", "misspelled=3MiB", "--breakdown", "--limit", "1")
    assert not errors and code == cli.OVER_BUDGET
    preview = documents[-1]
    assert preview["growth_budget"]["unknown"] and preview["growth_budget"]["over"]
    assert preview["listed"] == 1 and preview["count"] == 3 and preview["changes"][0]["path"] == "logs"
    page = html.read_text("utf-8")
    labels = change_labels("zh-TW")
    assert 'lang="zh-TW"' in page and labels["saved_matches"].format(shown="1", count="3") in page
    assert labels["delta_unknown_path"] in page and labels["budget_over"] in page
    assert labels["budget_within"] in page and labels["saved_breakdown_hint"] in page
    assert 'title="-4,096 B"' in page and 'title="3,072 B"' in page
    assert ">logs</bdi>" in page and ">empty</bdi>" not in page
    assert (labels["delta_live"] in page) is live
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        assert [row[0] for row in list(csv.reader(stream))[1:]] == ["logs", "output", "empty"]


def test_scan_and_comparison_pages_are_separate_and_partial_information_stays_unknown(pair, tmp_path, capsys):
    first, _second, root = pair
    scan_page, changes = tmp_path / "scan.html", tmp_path / "changes.html"
    code, documents, errors = _run(capsys, "scan", root, "--compare", first, "--exclude", "output",
                                   "--html", scan_page, "--changes-html", changes, "--growth-budget",
                                   "output=1KiB", "--path-contains", "nothing", "--language", "ko")
    assert not errors and code == cli.INCOMPLETE and documents[-1]["partial"]
    labels = change_labels("ko")
    page = changes.read_text("utf-8")
    assert labels["delta_title"] in page and labels["delta_title"] not in scan_page.read_text("utf-8")
    assert labels["delta_incomplete"] in page and labels["delta_empty"] in page
    assert labels["delta_baseline"] not in page
    assert labels["budget_reason_incomplete"] in page and labels["budget_within"] not in page
    assert labels["delta_overlap"] in page and labels["budget_unknown"] in page


@pytest.mark.parametrize("language", LANGUAGES)
def test_names_are_literal_and_large_counts_are_exact_in_every_language(tmp_path, language):
    huge = 2**78 + 177
    before = ScanStamp(None, "2026-03-01", 0)
    after = ScanStamp("R&D <builds>", "2026-03-31", huge)
    row = FolderChange('A < B "c"\nΔ\ud800\u202e', None, None, huge)
    budget = GrowthCheck("nested/cache", 0, None, 5, None, None, "before_depth_limit")
    page = ChangePage(before, after, ChangeReport(1, (row,)), ChangeFilter(path_contains="<test>"),
                      depth=2, budgets=(budget,))
    target = tmp_path / "report.html"
    labels = change_labels(language)
    write_change_page(page, target, labels)
    text = target.read_text("utf-8")
    assert f'lang="{language}"' in text and labels["delta_depth"] in text
    assert labels["multi_roots"] in text and f'+{huge:,} B' in text
    assert r'A &lt; B &quot;c&quot;\u000aΔ\ud800\u202e' in text
    assert "R&amp;D &lt;builds&gt;" in text and "&lt;test&gt;" in text
    assert "<script" not in text and "http://" not in text and "https://" not in text
    assert "Content-Security-Policy" in text and "default-src 'none'" in text


@pytest.mark.parametrize("language", LANGUAGES)
def test_shared_page_omits_all_private_fields_and_reuses_budget_numbers(tmp_path, language):
    before = ScanStamp(r"D:\private-root\private-team", "2061-08-01T10:24:00Z", 0)
    after = ScanStamp("private-after", "private-saved\n<note>", None)
    filters = ChangeFilter(path_contains="private-filter\ud800")
    rows = (FolderChange("private-unbudgeted", None, 0, 1500),
            FolderChange("private-task/one", None, None, 801),
            FolderChange("private-task/two", None, 707, 0),
            FolderChange("", None, 7, 8))
    budgets = (GrowthCheck("", 111, 0, None, None, None, "after_incomplete"),
               GrowthCheck(r"private-task\two", 2, 707, 0, -707, 0, None),
               GrowthCheck("private-task/one", 10, None, 801, 801, 791, None),
               GrowthCheck("private-missing", 100, None, None, None, None, "missing"))
    page = ChangePage(before, after, ChangeReport(10, rows), filters, budgets=budgets)
    labels = change_labels(language)
    target = tmp_path / "share.html"
    write_change_page(page, target, labels, shared=True)
    text = target.read_text("utf-8")
    assert "private-" not in text and "2061-08" not in text and r"\ud800" not in text
    assert labels["delta_shared_note"] in text and labels["delta_hidden"] in text
    assert labels["delta_incomplete"] in text and labels["delta_unknown_path"] in text
    assert labels["budget_over"] in text and labels["budget_within"] in text
    assert labels["saved_matches"].format(shown=4, count=10) in text
    assert 'title="-707 B"' in text and 'title="+801 B"' in text and 'title="791 B"' in text
    start = '<th scope="row"><bdi dir="auto">'
    paths = [row.partition("</bdi>")[0] for row in text.split(start)[1:]]
    identifiers = [labels["delta_folder_id"].format(number=i) if i else labels["changes_whole_scan"]
                   for i in (0, 1, 2, 3, 4, 2, 1, 0)]
    assert paths == identifiers
    assert page.report.rows is rows and page.filters is filters
    assert "<script" not in text and "default-src 'none'" in text


@pytest.mark.parametrize("live", [False, True])
def test_cli_can_publish_both_versions_without_redacting_other_outputs(pair, tmp_path, capsys, live):
    first, second, root = pair
    normal = tmp_path / "local.html"
    csv_path = tmp_path / "list.csv"
    args = (("scan", root, "--compare", first, "--changes-html", normal, "--shared-changes-html") if live
            else ("compare", first, second, "--html", normal, "--shared-html"))
    code, documents, error = _run(capsys, *args, tmp_path / "share-%%.html", "--csv", csv_path,
                                   "--path-contains", "oUtPuT", "--growth-budget", "output=1KiB")
    assert not error and code == cli.OVER_BUDGET
    assert documents[-1]["changes"][0]["path"] == "output" and "output" in csv_path.read_text("utf-8-sig")
    private = normal.read_text("utf-8")
    public = (tmp_path / "share-%.html").read_text("utf-8")
    assert "oUtPuT" in private and ">output</bdi>" in private
    assert "output" not in public.casefold() and tmp_path.name not in public
    assert public.count(">Folder 1</bdi>") == 2
    assert 'title="+4,096 B"' in public and 'title="+4,096 B"' in private
    assert change_labels("en")["delta_shared_note"] not in private


@pytest.mark.parametrize("shared", [False, True])
def test_export_rechecks_the_original_scan_and_cleans_up_a_cancelled_write(tmp_path, pair, monkeypatch, shared):
    original = pair[0]
    page = ChangePage(ScanStamp("x", "", 1), ScanStamp("y", "", 1), ChangeReport(0, ()))
    destination = tmp_path / "result.html"
    previous = b"existing report"
    destination.write_bytes(previous)
    source = export.ReportInput(str(original.resolve()), original.stat())
    target = export.ReportTarget.checked(destination, [source])
    cancel = threading.Event()
    publish = export.check_publication

    def stop(file):
        publish(file)
        cancel.set()

    monkeypatch.setattr(export, "check_publication", stop)
    with pytest.raises(ComparisonCancelledError):
        write_change_page(page, target, change_labels("en"), cancel=cancel, shared=shared)
    assert destination.read_bytes() == previous and not list(tmp_path.glob(".file-tree-*.tmp"))
    monkeypatch.setattr(export, "check_publication", publish)
    destination.unlink()
    os.link(original, destination)
    before = original.read_bytes()
    with pytest.raises(export.ReportTargetError):
        write_change_page(page, target, change_labels("en"), shared=shared)
    assert original.read_bytes() == before == destination.read_bytes()
    assert not list(tmp_path.glob(".file-tree-*.tmp"))


@pytest.mark.parametrize(("before", "after", "shown"), [
    (115, 142, "↑ 23.5 %"), (2, 105, "↑ 5,150.0 %"), (10**6, 1, "↓ &gt;99.9 %"),
    (2**60, 2**60 - 1, "↓ &lt;0.1 %"), (0, 0, None), (0, 17, None), (None, 17, None),
])
def test_net_percentage_uses_the_baseline_without_a_zero_divisor(tmp_path, before, after, shown):
    target = tmp_path / "comparison.html"
    stamp = ScanStamp("old", "2026-12-15T21:00:00+00:00", before)
    page = ChangePage(stamp, ScanStamp("new", None, after), ChangeReport(0, ()))
    labels = change_labels("en")
    write_change_page(page, target, labels)
    html = target.read_text("utf-8")
    assert "2026-12-15 21:00:00 UTC" in html
    if shown is None:
        assert labels["delta_baseline"] not in html
    else:
        assert shown in html


def test_refuse_overlaps_and_missing_baselines_before_reading_inputs(tmp_path, pair, capsys, monkeypatch):
    first, second, root = pair
    monkeypatch.setattr(cli, "scan", lambda *_args, **_kwargs: pytest.fail("unexpected scan"))
    monkeypatch.setattr(cli, "select_import", lambda *_args, **_kwargs: pytest.fail("unexpected import"))
    for bad in (("compare", first, second, "--html", first),
                ("compare", first, second, "--html", second),
                ("compare", first, second, "--shared-html", second),
                ("compare", first, second, "--html", "changes.html", "--shared-html", "changes.html"),
                ("compare", first, second, "--html", tmp_path / "%%.csv", "--csv", tmp_path / "%.csv"),
                ("scan", root, "--compare", first, "--changes-html", first),
                ("scan", root, "--shared-changes-html", "no-comparison.html"),
                ("scan", root, "--compare", first, "--shared-changes-html", first),
                ("scan", root, "--compare", first, "--shared-changes-html", "example.csv", "--csv", "example.csv"),
                ("scan", root, "--compare", first, "--changes-html", second, "--html", second),
                ("scan", root, "--changes-html", second)):
        code, docs, error = _run(capsys, *bad)
        assert code == cli.INVALID_ARGUMENTS and not docs and json.loads(error)["kind"] == "error"


@pytest.mark.parametrize("option", ["--html", "--shared-html"])
def test_console_html_does_not_import_qt(tmp_path, pair, option):
    target = tmp_path / "changes.html"
    source = ("from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
              "assert not any(m.startswith('PySide6') for m in sys.modules); sys.exit(code)")
    run = subprocess.run([sys.executable, "-c", source, "compare", *pair[:2], option, target],  # noqa: S603
                         capture_output=True, check=False)
    assert run.returncode == cli.OK and not run.stderr and target.is_file()
