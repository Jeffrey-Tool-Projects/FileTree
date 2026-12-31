"""The website builds one complete page per language, with the same sections in every language."""

from fnmatch import fnmatchcase
import importlib
import json
import re
import tomllib
from pathlib import Path

import pytest

site = importlib.import_module("tools.build_site")
_CONTENT = site.SITE / "content"


def _shape(value: object) -> object:
    """The structure of a content file: keys and list lengths, without the words."""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shape(item) for item in value]
    return type(value).__name__


def test_every_language_has_the_english_structure() -> None:
    english = _shape(json.loads((_CONTENT / "en.json").read_text(encoding="utf-8")))
    codes = [code for code, _folder, _readme, _guide in site.LANGUAGES]
    assert sorted(path.stem for path in _CONTENT.glob("*.json")) == sorted(codes)
    for code in codes:
        text = json.loads((_CONTENT / f"{code}.json").read_text(encoding="utf-8"))
        assert text["code"] == code
        assert _shape(text) == english, code
        assert len(text["keys"]["actions"]) == len(site.KEYS), code
        assert {item["icon"] for item in text["features"]["items"]} <= set(site.TINTS), code


def test_the_build_writes_every_page_with_its_screenshot_and_assets(tmp_path: Path) -> None:
    pages = site.build(tmp_path / "out")
    root = tmp_path / "out"
    assert (root / ".nojekyll").is_file()
    for name in ("style.css", "site.js", "icon.svg"):
        assert (root / "assets" / name).is_file()
    sections = None
    for (code, folder, readme, guide), page in zip(site.LANGUAGES, pages, strict=True):
        assert page == (root / folder / "index.html" if folder else root / "index.html")
        text = page.read_text(encoding="utf-8")
        assert f'<html lang="{code}">' in text
        assert (root / "assets" / f"main_window_{code}.png").is_file()
        assert f"blob/main/{readme}" in text and f"blob/main/{guide}" in text
        assert (Path(site.ROOT) / readme).is_file() and (Path(site.ROOT) / guide).is_file()
        found = (text.count('<li class="card"'), text.count("<details>"), text.count("<tr>"),
                 len(re.findall(r'hreflang="', text)), text.count('class="tile"'))
        sections = sections or found
        assert found == sections, code  # the same sections, cards, questions and shortcuts everywhere
        assert "{" not in re.sub(r"<style.*?</style>", "", text).split("<body>", 1)[1], code


def test_pages_link_each_other_and_their_assets_relatively(tmp_path: Path) -> None:
    pages = site.build(tmp_path / "out")
    for page in pages:
        text = page.read_text(encoding="utf-8")
        for link in re.findall(r'(?:href|src)="([^"#]+)"', text):
            if link.startswith(("https://", "http://")):
                continue
            target = (page.parent / link).resolve()
            assert target.exists(), f"{page}: {link}"


def test_project_metadata_points_to_the_site_repository() -> None:
    metadata = tomllib.loads((site.ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    for field in ("Code", "Homepage"):
        assert metadata["project"]["urls"][field] == site.REPOSITORY


def test_site_build_refuses_unrelated_output_without_deleting_files(tmp_path: Path) -> None:
    output = tmp_path / "out"
    output.mkdir()
    index = output / "index.html"
    index.write_bytes(b"another site")
    (output / ".nojekyll").touch()
    with pytest.raises(ValueError, match="output"):
        site.build(output)
    assert index.read_bytes() == b"another site"


def test_rebuild_refuses_unexpected_files_even_with_marker(tmp_path: Path) -> None:
    output = tmp_path / "out"
    page = site.build(output)[0]
    page.write_bytes(b"previous page")
    extra = output / "assets" / "notes.txt"
    extra.write_bytes(b"keep")
    with pytest.raises(ValueError, match="Unexpected entry"):
        site.build(output)
    assert extra.read_bytes() == b"keep" and page.read_bytes() == b"previous page"


def test_repeat_build_keeps_previous_pages_if_rendering_fails(tmp_path: Path, monkeypatch) -> None:
    output = tmp_path / "out"
    pages = site.build(output)
    assert site.build(output) == pages
    before = [path.read_bytes() for path in pages]

    def fail(*args):
        raise ValueError("bad translation")

    monkeypatch.setattr(site, "page", fail)
    with pytest.raises(ValueError, match="bad translation"):
        site.build(output)
    assert [path.read_bytes() for path in pages] == before


def test_a_language_with_a_missing_shortcut_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    original = site.load

    def short(code: str) -> dict:
        text = original(code)
        text["keys"]["actions"] = text["keys"]["actions"][:-1]
        return text

    monkeypatch.setattr(site, "load", short)
    with pytest.raises(ValueError, match="shortcut actions"):
        site.use(short("en"))


@pytest.mark.parametrize("output", ["..", ".", "site", "site/out"])
def test_the_command_line_refuses_output_outside_the_repository_or_in_site(
        output: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        site.main(["--output", output])
    assert "--output must be a folder inside the repository" in capsys.readouterr().err


def test_a_film_link_outside_its_marks_is_refused() -> None:
    marked = '<p>a<!-- film --> <a href="./x.mp4">film</a><!-- /film --></p>'
    assert site.without_film(marked) == "<p>a</p>"
    with pytest.raises(ValueError, match="film marks"):
        site.without_film(marked + '<a href="./x.mp4">film</a>')


def test_illustrated_guide_and_downloads(tmp_path: Path) -> None:
    root = tmp_path / "out"
    pages = site.build(root)
    guide = root / "guide"
    for page in pages:
        link = re.search(r'href="([^"]+)" hreflang="zh-Hant"', page.read_text(encoding="utf-8"))
        assert link and (page.parent / link[1]).resolve() == guide
    text = (guide / "index.html").read_text(encoding="utf-8")
    assert '<video' not in text and '#t=' not in text and '.mp4' not in text, 'the videos are not in Git'
    assert 'getElementById(\'movie\')' not in text and '<strong>查看專案明細</strong>' in text
    workflow = (site.ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    triggers = re.findall(r'^      - "(Description/Promo/[^"]+)"', workflow, re.MULTILINE)
    for example in ("FileTree_Inventory_zh-TW.html", "FileTree_Changes_zh-TW.html",
                    "FileTree_Changes_Shared_zh-TW.html",
                    "FileTree_Changes_Filter_zh-TW.html", "FileTree_Build_Check_zh-TW.zip",
                    "FileTree_100_Steps_zh-TW.pdf"):
        assert f'href="./{example}"' in text
        assert any(fnmatchcase(f"Description/Promo/{example}", pattern) for pattern in triggers), example
        assert (guide / example).read_bytes() == (site.ROOT / "Description" / "Promo" / example).read_bytes()
    assert 'href="#illustrations"' in text and 'id="illustrations"' in text
    figures = re.findall(r'<img [^>]*src="images/(\d+)-[^"]+".*?<figcaption>圖 (\d+)', text)
    assert figures and figures == [(f"{i:02}", str(i)) for i in range(1, len(figures) + 1)]
    for link in re.findall(r'(?:src|href|poster)="([^"]+)"', text):
        if not link.startswith(("https://", "#")):
            assert (guide / link.split("#")[0]).is_file(), link
