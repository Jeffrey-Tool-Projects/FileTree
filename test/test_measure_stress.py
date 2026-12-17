"""The stress tool's synthetic tree has consistent totals and runs the whole-tree passes."""

from __future__ import annotations

from tools.measure_stress import run_synthetic, synthetic_tree


def test_synthetic_tree_totals_match_its_files():
    root = synthetic_tree(2500, 1000)
    files = [child for folder in root.children for child in folder.children]
    assert len(root.children) == 2 and len(files) == 2000, "whole folders of --per-folder files"
    assert root.file_count == 2000 and root.size == sum(node.size for node in files)
    assert all(folder.size == sum(child.size for child in folder.children) for folder in root.children)


def test_synthetic_run_reports_every_step(capsys):
    run_synthetic(3000, 1000)
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split('"step": "')[1].split('"')[0] for line in lines] == [
        "build", "summary", "coverage", "cleanup", "heatmap"]
    assert all('"ok": true' in line for line in lines[1:])
