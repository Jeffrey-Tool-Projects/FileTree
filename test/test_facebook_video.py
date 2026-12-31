"""The publishable mobile clips, posts, covers and captions belong together."""

import base64
import html
import re
import struct
from pathlib import Path

from PySide6.QtGui import QImage, QImageReader
from PySide6.QtPdf import QPdfDocument
import pytest

from tools import make_facebook_video as facebook

_CLIPS_HERE = all((facebook.OUTPUT / f"FileTree_{name}_zh-TW.mp4").is_file() for name in facebook.FORMATS)
_PLAYER_HERE = _CLIPS_HERE and (facebook.OUTPUT / facebook.PLAYER).is_file()
_NOT_IN_GIT = "the videos are not in Git; tools/make_facebook_video.py makes them"


@pytest.mark.skipif(not _CLIPS_HERE, reason=_NOT_IN_GIT)
@pytest.mark.parametrize(("format_name", "height"), [("Feed", 1350), ("Reels", 1920)])
def test_mobile_clip(format_name: str, height: int) -> None:
    movie = (facebook.OUTPUT / f"FileTree_{format_name}_zh-TW.mp4").read_bytes()
    metadata = movie[:movie.index(b"mdat")]
    assert b"soun" in metadata and b"avc1" in metadata
    scale, ticks = struct.unpack_from(">II", metadata, metadata.index(b"mvhd") + 16)
    assert ticks / scale == pytest.approx(facebook.DURATION, abs=.05)
    width, rows = struct.unpack_from(">HH", metadata, metadata.index(b"avc1", metadata.index(b"stsd")) + 28)
    assert (width, rows) == (facebook.WIDTH, height)


@pytest.mark.parametrize(("format_name", "height"), [("Feed", 1350), ("Reels", 1920)])
def test_mobile_post(format_name: str, height: int) -> None:
    stem = facebook.OUTPUT / f"FileTree_{format_name}_zh-TW"
    size = QImageReader(str(stem.with_suffix(".jpg"))).size()
    assert (size.width(), size.height()) == (facebook.WIDTH, height)
    assert stem.with_suffix(".srt").read_text(encoding="utf-8-sig") == facebook.subtitles()
    post = (facebook.OUTPUT / f"Facebook_{format_name}_zh-TW.txt").read_text(encoding="utf-8-sig")
    assert all(word in post for word in ("工程師的磁碟空間分析工具", "建置", "Artifacts", "24 GB", "27 GB",
                                        "size:>5GB ext:zip,7z", "https://", "#FileTree"))


def _stills(page: str) -> list[tuple[str, str, str, str, str]]:
    return re.findall(
        r'<li data-at="(\d+)"><img [^>]*src="data:image/jpeg;base64,([^"]+)"[^>]*>'
        r'<div><time datetime="PT\1S">([^<]+)</time><strong>.*?</strong><p>([^<]+)<br>([^<]+)</p></div></li>',
        page,
    )


@pytest.mark.skipif(not _PLAYER_HERE, reason=_NOT_IN_GIT)
def test_nine_scene_story_matches_the_video_without_script_or_media() -> None:
    page = (facebook.OUTPUT / facebook.PLAYER).read_text(encoding="utf-8").split("<script>", 1)[0]
    story = page.split('<details id="story"', 1)[1].split("</details>", 1)[0]
    stills = _stills(story)
    assert len(stills) == len(facebook.SCRIPT) == len({scene[1] for scene in stills})
    assert f'<code id="query">{html.escape(facebook.QUERY)}</code>' in story
    assert 'data-step="' + str(facebook.STEP) + '"' in story
    assert "<summary>" in story and "hidden" not in story.split("<ol ", 1)[1].split("</ol>")[0]
    for index, (second, encoded, label, first, last) in enumerate(stills):
        raw = base64.b64decode(encoded, validate=True)
        frame = QImage.fromData(raw)
        assert (frame.width(), frame.height()) == (640, 800)
        assert int(second) == index * facebook.STEP and label == f"00:{int(second):02d}"
        assert (html.unescape(first), html.unescape(last)) == facebook.SCRIPT[index][2:]


def test_printable_facebook_story_is_a_single_searchable_page(qapp) -> None:
    pdf = QPdfDocument()
    try:
        pdf.load(str(facebook.OUTPUT / facebook.STORY_PDF))
        assert pdf.pageCount() == 1
        text = "".join(pdf.getAllText(0).text().split())
        assert "工程師的磁碟空間分析工具" in text
        assert "".join(facebook.QUERY.split()) in text
        for index, (_, _, a, b) in enumerate(facebook.SCRIPT):
            assert f"00:{index * facebook.STEP:02d}" in text
            assert "".join((a + b).split()) in text
    finally:
        pdf.close()


@pytest.mark.skipif(not _PLAYER_HERE, reason=_NOT_IN_GIT)
def test_offline_player_includes_each_cut_and_its_original_assets(tmp_path: Path) -> None:
    page = (facebook.OUTPUT / facebook.PLAYER).read_text(encoding="utf-8")
    clips = re.findall(r"<article>(.*?)</article>", page, flags=re.DOTALL)
    assert len(clips) == len(facebook.FORMATS)
    for version, clip in zip(facebook.FORMATS, clips, strict=True):
        assert '<button type="button">改播 MP4</button>' in clip
        assert '<button type="button" class="copy" aria-label=' in clip
        assert '<p class="copy-status" role="status">' in clip
        assert f'aria-describedby="{version.lower()}-error"' in clip
        assert f'id="{version.lower()}-error" role="alert"' in clip
        sources = re.findall(r'<source type="video/(\w+)" src="data:video/\1;base64,([^"]+)">', clip)
        assert [mime for mime, _ in sources] == ["webm", "mp4"]
        alternate = base64.b64decode(sources[0][1], validate=True)
        assert alternate.startswith(b"\x1aE\xdf\xa3") and b"V_VP9" in alternate and b"A_OPUS" in alternate
        (tmp_path / f"{version}.webm").write_bytes(alternate)
        stem = facebook.OUTPUT / f"FileTree_{version}_zh-TW"
        assert base64.b64decode(sources[1][1], validate=True) == stem.with_suffix(".mp4").read_bytes()
        poster = clip.split('poster="data:image/jpeg;base64,')[1].split('"')[0]
        assert base64.b64decode(poster, validate=True) == stem.with_suffix(".jpg").read_bytes()
        downloads = re.findall(r'href="data:[^"]+?;base64,([^"]+)" download="([^"]+)"', clip)
        post = facebook.OUTPUT / f"Facebook_{version}_zh-TW.txt"
        assert [name for _, name in downloads] == [post.name, stem.with_suffix(".srt").name]
        for encoded, name in downloads:
            text = base64.b64decode(encoded, validate=True).decode("utf-8-sig").replace("\r\n", "\n")
            assert text == (facebook.OUTPUT / name).read_text(encoding="utf-8-sig")
        assert html.escape(post.read_text(encoding="utf-8-sig").strip()) in clip
        dos = post.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (tmp_path / post.name).write_bytes(dos)
    for index, (_, encoded, *_) in enumerate(_stills(page), 1):
        (tmp_path / f"scene-{index:02d}.jpg").write_bytes(base64.b64decode(encoded, validate=True))
    matches = page == facebook.player(facebook.OUTPUT, tmp_path, facebook.OUTPUT)
    assert matches, "rebuild the offline player"
    assert page == facebook.player(facebook.OUTPUT, tmp_path, tmp_path)
