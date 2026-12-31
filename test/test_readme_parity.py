"""Translated documents follow the English one: same sections, same commands, same tables (and pictures)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import pytest

from tools.promo_media import kept_local

_ROOT = Path(__file__).resolve().parents[1]
_ENGLISH = _ROOT / "README.md"
_TRANSLATIONS = sorted((_ROOT / "README").glob("README_*.md"))
_NUITKA = _ROOT / "nuitka.md"
_NUITKA_TRANSLATIONS = [_ROOT / f"nuitka.{language}.md" for language in ("zh-TW", "zh-CN", "ja", "ko")]
_GUIDE = _ROOT / "docs" / "guide.md"
_GUIDE_TRANSLATIONS = [_ROOT / "docs" / f"guide_{language}.md" for language in ("zh-TW", "zh-CN", "ja", "ko")]
_PAIRS = [(english, path) for english, translations in (
    (_ENGLISH, _TRANSLATIONS), (_NUITKA, _NUITKA_TRANSLATIONS), (_GUIDE, _GUIDE_TRANSLATIONS)) for path in translations]
_LINKED = [_ENGLISH, *_TRANSLATIONS, _GUIDE, *_GUIDE_TRANSLATIONS, _NUITKA, *_NUITKA_TRANSLATIONS,
           _ROOT / "architecture.md", *(_ROOT / "docs").glob("*.md")]
_CODE_BLOCK = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _heading_levels(text: str) -> list[int]:
    without_code = _CODE_BLOCK.sub("", text)
    return [len(match.group(1)) for match in re.finditer(r"^(#{1,6}) ", without_code, re.MULTILINE)]


def _table_rows(text: str) -> int:
    return len(re.findall(r"^\|", _CODE_BLOCK.sub("", text), re.MULTILINE))


def _table_cells(text: str) -> list[list[str]]:
    """Read cell boundaries outside inline code, including the final delimiter."""
    rows = []
    for line in _CODE_BLOCK.sub("", text).splitlines():
        if line.startswith("|"):
            assert line.endswith("|"), line
            cells = re.split(r"\|(?=(?:[^`]*`[^`]*`)*[^`]*$)", line)
            rows.append([cell.strip() for cell in cells[1:-1]])
    return rows


def test_every_language_is_there() -> None:
    assert [path.name for path in _TRANSLATIONS] == ["README_ja.md", "README_ko.md",
                                                   "README_zh-CN.md", "README_zh-TW.md"]


def _readme_pictures(language: str) -> list[str]:
    media = "Description/Intro"
    return [f"Description/Promo/Intro/preview_{language}.webp", f"{media}/images/{language}/05-chart.png",
            f"docs/images/main_window_{language}.png", f"{media}/images/{language}/10-review.png"]


def _pair_id(pair: tuple[Path, Path]) -> str:
    return pair[1].name


def test_every_nuitka_guide_is_there() -> None:
    assert all(path.is_file() for path in [_NUITKA, *_NUITKA_TRANSLATIONS])


@pytest.mark.parametrize("pair", _PAIRS, ids=_pair_id)
def test_same_sections(pair: tuple[Path, Path]) -> None:
    english, translation = pair
    assert _heading_levels(_read(translation)) == _heading_levels(_read(english))


@pytest.mark.parametrize("pair", _PAIRS, ids=_pair_id)
def test_same_commands(pair: tuple[Path, Path]) -> None:
    english, translation = pair
    assert _CODE_BLOCK.findall(_read(translation)) == _CODE_BLOCK.findall(_read(english))


@pytest.mark.parametrize("pair", _PAIRS, ids=_pair_id)
def test_same_tables(pair: tuple[Path, Path]) -> None:
    english, translation = pair
    assert _table_rows(_read(translation)) == _table_rows(_read(english))
    assert [len(row) for row in _table_cells(_read(translation))] == [
        len(row) for row in _table_cells(_read(english))
    ]


@pytest.mark.parametrize("translation", _TRANSLATIONS, ids=lambda path: path.name)
def test_shortcut_keys_preserved(translation: Path) -> None:
    keys = {"Ctrl+O", "F5", "Esc", "Ctrl+F", "Delete", "F1", "Ctrl+Q"}
    translated = {row[0] for row in _table_cells(_read(translation))}
    assert keys <= translated


@pytest.mark.parametrize("translation", _TRANSLATIONS, ids=lambda path: path.name)
def test_pictures_in_its_own_language(translation: Path) -> None:
    language = translation.stem.removeprefix("README_")
    assert _IMAGE.findall(_read(translation)) == [f"../{picture}" for picture in _readme_pictures(language)]


def test_the_english_readme_shows_the_english_pictures() -> None:
    assert _IMAGE.findall(_read(_ENGLISH)) == _readme_pictures("en")


@pytest.mark.parametrize("path", [_GUIDE, *_GUIDE_TRANSLATIONS], ids=lambda path: path.name)
def test_the_guide_shows_every_picture_in_its_own_language(path: Path) -> None:
    language = path.stem.removeprefix("guide").removeprefix("_") or "en"
    english = [picture.replace("/en/", f"/{language}/") for picture in _IMAGE.findall(_read(_GUIDE))]
    assert _IMAGE.findall(_read(path)) == english
    folder = _ROOT / "Description" / "Intro" / "images" / language
    assert {picture.rpartition("/")[2] for picture in english} == {picture.name for picture in folder.glob("*.png")}


@pytest.mark.parametrize("path", [_ENGLISH, *_TRANSLATIONS, _GUIDE, *_GUIDE_TRANSLATIONS], ids=lambda path: path.name)
def test_every_picture_is_described(path: Path) -> None:
    assert all(words.strip() for words in re.findall(r"!\[([^\]]*)\]\(", _read(path)))


def _anchors(path: Path) -> set[str]:
    """The section names GitHub gives a document's headings: letters, digits, hyphens and underscores stay."""
    counts: dict[str, int] = {}
    names = set()
    for heading in re.findall(r"^#{1,6} (.+)$", _CODE_BLOCK.sub("", _read(path)), re.MULTILINE):
        name = "".join("-" if char == " " else char for char in heading.strip().lower()
                       if char in " -_" or unicodedata.category(char)[0] in "LMN")
        repeated = counts.get(name, 0)
        counts[name] = repeated + 1
        names.add(f"{name}-{repeated}" if repeated else name)
    return names


@pytest.mark.parametrize("document", sorted(set(_LINKED)), ids=lambda path: path.name)
def test_links_lead_to_an_existing_file_and_section(document: Path) -> None:
    broken = []
    for link in _LINK.findall(_CODE_BLOCK.sub("", _read(document))):
        if re.match(r"[a-z]+:", link):
            continue  # a web address
        name, _, anchor = link.partition("#")
        target = (document.parent / name).resolve() if name else document
        missing_section = anchor and target.suffix == ".md" and target.exists() and anchor not in _anchors(target)
        if not target.exists() or kept_local(target) or missing_section:
            broken.append(link)
    assert not broken
