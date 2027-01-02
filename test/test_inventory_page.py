"""Only counts, exact sizes and catalogue tool names reach the shareable inventory."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import subprocess  # nosec B404 - fixed import check in a fresh process
import sys
import threading

import pytest

from test_ci_inventories import _count_calls, _run
from test_inventory_csv import _read, codebase as codebase  # noqa: PLC0414 - shared fixture
from test_project_review import build_workspace as build_workspace  # noqa: PLC0414 - shared fixture
from je_file_tree import cli
from je_file_tree.core import export, inventory_page
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.dev_tools import dev_tools
from je_file_tree.core.inventory_page import InventoryPage, prepare_inventory, write_inventory_page
from je_file_tree.core.projects import ProjectInventory
from je_file_tree.core.report import ReportCancelledError
from je_file_tree.core.scanner import scan
from je_file_tree.report_files import LANGUAGES, inventory_labels


def _html(page, target, language="en"):
    assert write_inventory_page(page, inventory_labels(language), target) == 1
    return target.read_text(encoding="utf-8")


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_report_is_portable_and_omits_scan_identities(codebase, tmp_path, language):
    root = scan(codebase).root
    page = prepare_inventory(root)
    assert (page.known_bytes, page.incomplete, page.stopped) == (21, False, False)
    project = page.projects
    assert (project.count, project.scopes, project.size, project.generated, project.other) == (3, 2, 13, 6, 7)
    assert {t.key: (t.stores, t.size) for t in page.tools} == {"pip": (1, 4), "cargo": (2, 4)}
    html = _html(page, tmp_path / "private-work.html", language)
    labels = inventory_labels(language)
    assert html.startswith(f'<!doctype html><html lang="{language}">')
    assert "default-src 'none'" in html
    for key in ("inv_title", "inv_complete", "inv_scope", "inv_review", "inv_overlap"):
        assert labels[key] in html
    assert all(word in html for word in ("Cargo", "pip", "21 B", "13 B", "46.2 %", "53.8 %"))
    forbidden = ("<script", " href=", " src=", "url(", "<form", "<img", "<svg", "資料,工程", "unknown",
                 "go.mod", "mobile", "inner", "private-work", "wheel", "Package.swift", "pip cache", "--version")
    assert all(word not in html and word not in repr(page) for word in forbidden)
    with pytest.raises(FrozenInstanceError):
        project.size = 10


def test_reusing_previews_detaches_nodes_from_pages_and_rejects_custom_tool_names(codebase, tmp_path):
    root = scan(codebase).root
    coverage = coverage_of(root)
    projects = ProjectInventory(root, coverage=coverage, review_limit=0).collect(limit=1)
    assert len(projects.rows) == 1
    uses = dev_tools(root, coverage=coverage)
    large = 2**61 + 37
    for use in uses:
        use.allocated = large if use.tool.key == "pip" else 0
        use.tool = replace(use.tool, name="private client", clean="private action")
    page = InventoryPage.from_results(projects, uses, coverage)
    assert page.projects.count == 3 and page.tools[0].key == "pip"
    projects.totals.size = 12345
    root.name = "changed later"
    uses[0].nodes.clear()
    html = _html(page, tmp_path / "out.html")
    assert f"{large:,} B" in html and html.index("pip") < html.index("Cargo")
    assert all(word not in html for word in ("private", "changed later", "12,345 B"))
    assert page.projects.size == 13 and sum(row.stores for row in page.tools) == 3
    uses[0].tool = replace(uses[0].tool, key="customer-name")
    with pytest.raises(ValueError, match="built-in"):
        InventoryPage.from_results(projects, uses, coverage)


def test_recorded_errors_do_not_escape_and_unknown_bytes_are_not_claimed(codebase, tmp_path):
    root = scan(codebase).root
    pip = next(item for item in root.children if item.name == ".cache").children[0]
    next(item for item in pip.children if item.name == "wheel").error = "customer <script> confidential"
    page = prepare_inventory(root)
    assert page.incomplete and not page.stopped
    assert page.inaccessible == page.skipped == page.pending == 0
    assert [t.key for t in page.tools if t.incomplete] == ["pip"]
    text = _html(page, tmp_path / "test.html")
    assert "confidential" not in text and "<script" not in text
    assert "Only known usage" in text and text.count("Incomplete") == 2


def test_empty_and_zero_sized_inventories_are_distinct(tmp_path):
    target = tmp_path / "report.html"
    empty = prepare_inventory(scan(tmp_path).root)
    folder = tmp_path / ".cache" / "pip"
    folder.mkdir(parents=True)
    (tmp_path / "go.mod").touch()
    recorded = prepare_inventory(scan(tmp_path).root)
    assert not empty.tools and not empty.projects.count and recorded.projects.count == len(recorded.tools) == 1
    assert empty.known_bytes == recorded.known_bytes == 0
    labels = inventory_labels("en")
    text = _html(empty, target)
    assert labels["inv_no_tools"] in text and labels["inv_no_projects"] in text and "<table" not in text
    text = _html(recorded, target)
    assert "pip" in text and "<table" in text and "—" in text and "0 B" in text
    assert labels["inv_no_tools"] not in text and labels["inv_no_projects"] not in text


def test_policy_applies_to_review_alone_and_canceled_preparation_leaves_no_output(build_workspace):
    folder, policy = build_workspace
    root = scan(folder).root
    first = prepare_inventory(root)
    restricted = prepare_inventory(root, policy=policy, coverage=coverage_of(root))
    assert first.projects.review_size - restricted.projects.review_size == 8100
    assert first.projects.generated == restricted.projects.generated and first.tools == restricted.tools
    stop = threading.Event()
    stop.set()
    for coverage in (None, coverage_of(root)):
        with pytest.raises(ReportCancelledError):
            prepare_inventory(root, coverage=coverage, cancel=stop)


def test_label_text_is_escaped_and_late_stop_keeps_the_old_target(tmp_path, codebase, monkeypatch):
    target = tmp_path / "build.html"
    page = prepare_inventory(scan(codebase).root)
    labels = inventory_labels("en") | {"inv_title": "<b>Summary</b>", "language": 'en" onclick="no'}
    write_inventory_page(page, labels, target)
    original = target.read_bytes()
    assert b"&lt;b&gt;Summary&lt;/b&gt;" in original and b' onclick="no' not in original
    cancel = threading.Event()
    monkeypatch.setattr(export, "check_publication", lambda _file: cancel.set())
    for _ in range(2):
        with pytest.raises(ReportCancelledError):
            write_inventory_page(page, inventory_labels("en"), target, cancel=cancel)
        assert target.read_bytes() == original and not list(tmp_path.glob(".file-tree-*.tmp"))


@pytest.mark.parametrize("partial", [True, False])
def test_csv_html_ci_and_comparison_share_one_walk_each(capsys, codebase, tmp_path, monkeypatch, partial):
    before = tmp_path / "snapshot.json"
    _run(capsys, "scan", codebase, "--json", before)
    original = before.read_bytes()
    if not partial:
        (codebase / "mobile" / "another").write_bytes(b"plus")
    options = ["--compare", before, "--path-contains", "private-filter"]
    if partial:
        options.extend(["--exclude", "unknown"])
    code = cli.INCOMPLETE if partial else cli.OVER_BUDGET
    if not partial:
        options.extend(["--max-growth", "1"])
    without = _run(capsys, "scan", codebase, *options, "--inventories", code=code)
    calls = []
    for module, name in ((cli, "scan"), (ProjectInventory, "collect"), (cli, "dev_tools"), (cli, "summarise_tools")):
        _count_calls(monkeypatch, module, name, calls)
    for name in ("summarise", "prepare_report", "prepare_tree", "render_png"):
        monkeypatch.setattr(cli, name, lambda *_a, **_k: pytest.fail("unexpected regular report work"))
    csv = tmp_path / "projects.csv"
    locations = tmp_path / "locations.csv"
    stores = tmp_path / "tools.csv"
    result = _run(capsys, "scan", codebase, *options, "--inventories", "--projects-csv", csv,
                  "--dev-tools-csv", stores, "--project-locations-csv", locations, "--language", "zh-TW",
                  "--inventory-html", tmp_path / "inventory-%d.html", code=code)
    assert calls == ["scan", "collect", "dev_tools"] and without == result
    assert before.read_bytes() == original and result["count"] == 0
    assert len(_read(csv)) == len(_read(stores)) == 3 and len(_read(locations)) == 1
    page, = tmp_path.glob("inventory-????????.html")
    text = page.read_text(encoding="utf8")
    assert "工程用量報表" in text and "pip" in text and "Cargo" in text and "private-filter" not in text
    assert ("不完整" in text) is partial and ("掃描完整" in text) is (not partial)
    assert "資料,工程" not in text and "pip" not in json.dumps(result)


def test_stopped_scan_saves_only_known_quantities_and_no_review_advice(capsys, codebase, tmp_path, monkeypatch):
    result = scan(codebase)
    path = tmp_path / "stopped.html"

    def stop(_args, cancel):
        cancel.set()
        return result, True

    monkeypatch.setattr(cli, "_run_scan", stop)
    data = _run(capsys, "scan", codebase, "--inventory-html", path, "--inventories", code=cli.INTERRUPTED)
    assert data["inventories"] is None
    labels = inventory_labels("en")
    html = path.read_text(encoding="utf8")
    assert "pip" in html and labels["inv_stopped"] in html and labels["inv_no_review"] in html
    assert labels["project_review_size"] not in html and labels["inv_complete"] not in html


@pytest.mark.parametrize("other", ["--compare", "--project-locations-csv", "--html", "--dev-tools-csv", "--json"])
def test_conflicting_outputs_and_inputs_rejected_before_scan(capsys, codebase, tmp_path, monkeypatch, other):
    target = tmp_path / "my-file"
    target.write_bytes(b"original")
    monkeypatch.setattr(cli, "scan", lambda *_a, **_k: pytest.fail("must validate before scanning"))
    args = ["scan", str(codebase), "--ci-summary", "--inventory-html", str(target), other, str(target)]
    assert cli.main(args) == cli.INVALID_ARGUMENTS and target.read_bytes() == b"original"
    streams = capsys.readouterr()
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "invalid_arguments"}


def test_html_alone_has_no_qt_dependency_or_new_stdout_fields(codebase, tmp_path, capsys):
    target = tmp_path / "report.html"
    assert cli.main(["scan", str(codebase)]) == cli.OK
    summary = json.loads(capsys.readouterr().out)
    code = ("import sys; from je_file_tree.cli import main; code = main(); "
            "sys.exit(77 if 'PySide6' in sys.modules or 'openpyxl' in sys.modules else code)")
    run = subprocess.run([sys.executable, "-c", code, "scan", str(codebase), "--inventory-html",  # noqa: S603
                          str(target)], capture_output=True, check=False)
    assert run.returncode == 0 and not run.stderr
    assert json.loads(run.stdout).keys() == summary.keys() and "pip" in target.read_text(encoding="utf8")


def test_inventory_example_in_every_guide_is_standalone(monkeypatch, tmp_path, codebase, capsys):
    guides = sorted((Path(__file__).resolve().parents[1] / "docs").glob("guide*.md"))
    assert len(guides) == 5
    monkeypatch.chdir(tmp_path)
    for guide in guides:
        args, = (line.split()[1:] for line in guide.read_text(encoding="utf8").splitlines()
                 if line.startswith("je-file-tree-cli scan ") and "--inventory-html" in line)
        args[args.index(r"D:\Dev")] = str(codebase)
        assert "--ci-summary" not in args and cli.main(args) == cli.OK
        assert "inventories" not in json.loads(capsys.readouterr().out)
        assert "工程用量報表" in Path("inventory.html").read_text("utf8")


def test_interrupt_during_publication_and_io_failure_have_distinct_exit_codes(
        capsys, tmp_path, codebase, monkeypatch):
    original = inventory_page.write_bytes
    target = tmp_path / "inventory.html"
    target.write_bytes(b"old")

    def stop(*args, cancel, **kwargs):
        cancel.set()
        original(*args, cancel=cancel, **kwargs)

    args = ["scan", str(codebase), "--ci-summary", "--inventory-html"]
    assert cli.main([*args, str(tmp_path / "missing" / "private.html")]) == cli.IO_ERROR
    streams = capsys.readouterr()
    assert not streams.out and json.loads(streams.err) == {"kind": "error", "reason": "scan_failed"}
    monkeypatch.setattr(inventory_page, "write_bytes", stop)
    assert cli.main([*args, str(target)]) == cli.INTERRUPTED
    assert capsys.readouterr() == ("", "") and target.read_bytes() == b"old"
