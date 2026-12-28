"""WizTree-style console exports: treemap PNG, file types, depth limit and order, all without Qt."""

from __future__ import annotations

import csv
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from conftest import make_tree
from je_file_tree import cli
from je_file_tree.core.node import Node
from je_file_tree.core.treemap_png import CATEGORY_HEX, render_png


def _png(data: bytes) -> tuple[int, int, bytes]:
    """Width, height and the unfiltered RGB rows of a PNG written by ``render_png``."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    position, compressed = 8, b""
    while position < len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        body = data[position + 8:position + 8 + length]
        crc = struct.unpack(">I", data[position + 8 + length:position + 12 + length])[0]
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        if kind == b"IDAT":
            compressed += body
        position += 12 + length
    return width, height, zlib.decompress(compressed)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_the_treemap_png_is_valid_and_coloured_by_type():
    picture = Node("picture.jpg", False, size=800)
    code = Node("main.py", False, size=200)
    root = Node("root", True, size=1000, children=[picture, code])
    for child in root.children:
        child.parent = root
    width, height, raw = _png(render_png(root, 64, 32))
    assert (width, height) == (64, 32) and len(raw) == 32 * (1 + 64 * 3)
    colours = {raw[row * 193 + 1 + column * 3:row * 193 + 4 + column * 3] for row in range(32) for column in range(64)}
    assert bytes.fromhex(CATEGORY_HEX["images"][1:]) in colours
    assert bytes.fromhex(CATEGORY_HEX["code"][1:]) in colours
    with pytest.raises(ValueError, match="treemap size"):
        render_png(root, 0, 10)


def test_the_core_colours_match_the_windows_standard_palette():
    from je_file_tree.gui.chart_palette import PALETTES, STANDARD
    assert PALETTES[STANDARD] == CATEGORY_HEX


def test_console_writes_treemap_types_depth_and_order_without_qt(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    make_tree(data, {"small": {"a.txt": b"a" * 10}, "big": {"inner": {"b.mp4": b"b" * 500}, "c.mp4": b"c" * 100},
                     "song.mp3": b"s" * 50})
    out = tmp_path / "out"
    out.mkdir()
    source = "from je_file_tree.cli import main; import sys; code=main(sys.argv[1:]); "
    source += "assert not any(m.startswith(('PySide6', 'je_file_tree.gui')) for m in sys.modules); sys.exit(code)"
    result = subprocess.run([sys.executable, "-c", source, "scan", str(data),  # noqa: S603
                             "--treemap", str(out / "map_%d.png"), "--treemap-size", "320x200",
                             "--file-types", str(out / "types.csv"), "--folders", str(out / "folders.csv"),
                             "--json", str(out / "tree.json"), "--largest", str(out / "largest.csv"),
                             "--max-depth", "1", "--sort", "name"],
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    (image,) = out.glob("map_*.png")
    assert _png(image.read_bytes())[:2] == (320, 200)
    types = _rows(out / "types.csv")
    assert [(row["extension"], row["size_bytes"], row["files"]) for row in types] == [
        (".mp4", "600", "2"), (".mp3", "50", "1"), (".txt", "10", "1")]
    folders = [row["path"] for row in _rows(out / "folders.csv")]
    assert folders == sorted((str(data), str(data / "big"), str(data / "small")), key=str.casefold)
    assert "children" not in json.dumps(json.loads((out / "tree.json").read_text(encoding="utf-8"))["root"]
                                        ["children"][0])
    assert [Path(row["path"]).name for row in _rows(out / "largest.csv")] == ["c.mp4", "b.mp4", "a.txt", "song.mp3"]


@pytest.mark.parametrize("args", [["--treemap-size", "0x10"], ["--treemap-size", "wide"], ["--max-depth", "-1"],
                                  ["--sort", "colour"], ["--types-sort", "largest"]])
def test_bad_export_options_are_refused(tmp_path: Path, capsys, args) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scan", str(tmp_path), *args])
    assert exit_info.value.code == cli.INVALID_ARGUMENTS
    capsys.readouterr()


def test_exports_to_one_file_name_all_conflicting_options_after_expansion(tmp_path: Path, capsys) -> None:
    same = str(tmp_path / "same%.csv")
    escaped = str(tmp_path / "same%%.csv")
    args = ["scan", str(tmp_path), "--file-types", same, "--folders", same, "--folder-page", escaped]
    assert cli.main(args) == cli.INVALID_ARGUMENTS
    reason = json.loads(capsys.readouterr().err)["reason"]
    assert all(option in reason for option in ("--file-types", "--folders", "--folder-page"))
    assert "different filename" in reason and same not in reason


@pytest.mark.parametrize("option", ["--treemap", "--compare"])
def test_empty_filenames_are_reported_before_duplicate_outputs(tmp_path: Path, capsys, option: str) -> None:
    same = str(tmp_path / "same.csv")
    args = ["scan", str(tmp_path), "--folders", same, "--largest", same, option, ""]
    assert cli.main(args) == cli.INVALID_ARGUMENTS
    reason = json.loads(capsys.readouterr().err)["reason"]
    assert option in reason and "--folders" not in reason
