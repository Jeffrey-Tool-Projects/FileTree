"""The offline guide works without a video decoder, the repository or a web server."""

from collections import Counter
from html import escape
import re
import shlex

from PySide6.QtCore import QModelIndex
from PySide6.QtPdf import QPdfDocument, QPdfLinkModel
import pytest

from je_file_tree import cli
from tools import guide_text as guide, make_guide_book as book, make_promo_index as library

BOOK = library.PROMO / guide.BOOK_FILE


def test_each_frame_has_exactly_one_panel_and_a_matching_page_number() -> None:
    html = book.markup()
    assert re.findall(r'src="(frame-\d+\.jpg)"', html) == [f"frame-{n:03}.jpg" for n in range(1, 101)]
    assert re.findall(r'<article id="step-(\d+)">', html) == [str(n) for n in range(1, 101)]
    assert [name for _, keys in guide.BOOK_PAGES for name in keys] == list(guide.SCENES)
    assert len(guide.BOOK_PAGE) == len(guide.SCENES) == 100
    assert {chapter for chapter, keys in guide.BOOK_PAGES if len(keys) == 1} == set(book.PRACTICE)
    for page, (chapter, keys) in enumerate(guide.BOOK_PAGES, 2):
        assert all(key in guide.CHAPTERS[chapter - 1][1] and guide.BOOK_PAGE[key] == page for key in keys)
    assert html.count('href="#contents"') == len(guide.BOOK_PAGES)
    for target in re.findall(r'href="#([^"]+)"', html):
        assert html.count(f'id="{target}"') == 1


def test_practice_commands_match_the_cli_and_can_be_copied_from_one_line() -> None:
    html = book.markup()
    keys = [key for _, _, commands, _ in book.PRACTICE.values() for key, _ in commands]
    assert set(keys) == set(library.PRACTICE) | {"cache", "compare"}
    assert html.count("<code>") == len(keys) == 9
    parser = cli._parser()
    for key in keys:
        line = book.command(key)
        assert f"<code>{escape(line, quote=False)}</code>" in html and "\n" not in line
        program, *args = shlex.split(line, posix=False)
        assert program == "je-file-tree-cli"
        options = parser.parse_args([arg.strip('"') for arg in args])
        assert options.command in {"search", "projects", "dev-tools", "duplicates", "scan", "compare"}
        assert not getattr(options, "csv", None)
        if key in {"preview", "cache"}:
            assert options.root == "Search" and options.line_number
        else:
            assert options.ci_summary


def test_printed_captions_timestamps_and_copyable_commands_match_the_film(qapp) -> None:
    book.verify(BOOK)


def test_printed_contents_and_shortcuts_open_the_right_pages_and_can_return(qapp) -> None:
    pdf = QPdfDocument()
    try:
        pdf.load(str(BOOK))
        assert pdf.pageCount() == 53
        links = QPdfLinkModel()
        links.setDocument(pdf)
        links.setPage(0)
        cover = "".join(pdf.getAllText(0).text().split())
        assert "工程師的磁碟空間分析工具" in cover
        assert all("".join(title.split()) in cover for title, _ in guide.CHAPTERS)
        expected = [guide.BOOK_PAGE[key] - 1 for key in (*book.STARTS, "preview", "dev_tools", "growth")]
        rows = range(links.rowCount(QModelIndex()))
        pages = [links.data(links.index(row, 0), QPdfLinkModel.Role.Page.value) for row in rows]
        urls = [links.data(links.index(row, 0), QPdfLinkModel.Role.Url.value).toString() for row in rows]
        assert Counter(pages) == Counter([*expected, -1])
        assert [url for url in urls if url] == [guide.SITE]
        for index in range(1, pdf.pageCount()):
            links.setPage(index)
            assert links.rowCount(QModelIndex()) == 1
            assert links.data(links.index(0, 0), QPdfLinkModel.Role.Page.value) == 0
            size = pdf.pagePointSize(index)
            assert size.width() == pytest.approx(595, abs=2) and size.height() == pytest.approx(842, abs=2)
    finally:
        pdf.close()


def test_incomplete_book_is_rejected_before_publishing(qapp, tmp_path) -> None:
    partial = tmp_path / "broken.pdf"
    partial.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(ValueError, match="page count"):
        book.verify(partial)
