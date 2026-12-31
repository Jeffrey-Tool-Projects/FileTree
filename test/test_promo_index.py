"""Offline video, material and chapter links work directly from a copy of the Promo folder."""

from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest

from tools import make_promo_index as hub
from tools.promo_media import PLAYER, kept_local


class _Index(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.refs = []
        self.ids = []
        self.tracks = {}
        self.choices = []
        self.posts = {}
        self.times = []
        self.topics = []
        self.pages = []
        self.overview = []
        self.current = None
        self.recording = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for attribute in ("href", "src", "poster"):
            if attribute in values:
                self.refs.append(values[attribute])
        if "id" in values:
            self.ids.append(values["id"])
        if "data-key" in values:
            self.tracks[values["data-key"]] = values["href"]
        if tag == "option":
            self.choices.append(values["value"])
        if tag == "section":
            self.current = values["data-for"]
        if tag == "pre":
            self.posts[self.current] = ""
            self.recording = True
        if tag == "a" and "data-terms" in values:
            if "data-overview" in values:
                self.overview.append(len(self.topics))
            self.topics.append((values["href"], values["data-terms"]))
            self.pages.append(int(values["data-page"]))
        elif tag == "a" and "#t=" in values["href"]:
            self.times.append(values["href"])

    def handle_data(self, data):
        if self.recording:
            self.posts[self.current] += data

    def handle_endtag(self, tag):
        if tag == "pre":
            self.recording = False


def test_git_ignores_every_video_and_the_player_that_embeds_two():
    rules = (hub.ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"Description/**/*.mp4", f"Description/Promo/Facebook/{PLAYER}"} <= set(rules)
    assert all(kept_local(hub.PROMO / clip.movie) for clip in hub.CLIPS)
    assert not kept_local(hub.PROMO / "Intro" / "preview_en.webp")


def test_video_library_is_current_and_all_its_references_are_local():
    assembled = hub.render()
    assert (hub.PROMO / "index.html").read_text(encoding="utf-8") == assembled
    assert len(assembled.encode("utf-8")) < 100_000
    assert all(line == line.rstrip() for line in assembled.splitlines())
    index = _Index(assembled)
    assert len(index.ids) == len(set(index.ids))
    assert index.choices == list(index.tracks) == [clip.key for clip in hub.CLIPS]
    assert len(index.tracks) == len(set(index.tracks.values())) == 9
    here = {path.relative_to(hub.PROMO).as_posix() for path in hub.PROMO.rglob("FileTree*.mp4")}
    assert here <= set(index.tracks.values()), "the library lists every video made on this computer"
    assert "Facebook/播放影片.html" in index.refs
    assert index.refs.count("Facebook/FileTree_9_Steps_zh-TW.pdf") == 3
    assert index.refs.count(hub.guide_text.BOOK_FILE) == 4
    assert {"guide-step", "guide-alt"} <= set(index.ids)
    sample = '<a href="FileTree_Build_Check_zh-TW.zip" download>'
    assert sample + "練習檔 ZIP</a>" in assembled.split('<nav class="chapters"', 1)[0]
    assert sample + "快照與搜尋練習 ZIP</a>" in assembled.split("<footer", 1)[1]
    for link in index.refs:
        ref = urlsplit(link)
        assert ref.path and not ref.scheme and not ref.netloc and not ref.path.startswith("/")
        target = (hub.PROMO / ref.path).resolve()
        assert target.is_relative_to(hub.PROMO) and (target.is_file() or kept_local(target)), link
        if ref.fragment and target.suffix == ".html" and target.is_file():
            assert f'id="{ref.fragment}"' in target.read_text(encoding="utf-8")


def test_chapter_links_match_the_post_and_the_player_even_without_javascript():
    index = _Index(hub.render())
    seconds = (0, 72, 150, 210, 300, 390, 450, 516)
    assert index.times == [f"{index.tracks['full']}#t={stamp}" for stamp in seconds]
    for point, (title, _scenes) in zip(seconds, hub.guide_text.CHAPTERS, strict=True):
        assert f"{point // 60:02d}:{point % 60:02d}　{title}" in index.posts["full"]


def test_all_topic_links_follow_the_published_subtitles_and_visible_examples():
    guide = hub.guide_text
    index = _Index(hub.render())
    source = hub.PROMO / (hub.CLIPS[0].stem + ".srt")
    cues = source.read_text(encoding="utf-8-sig").strip().split("\n\n")
    assert set(hub.WINDOW_TERMS) <= set(guide.SCENES)
    assert len(index.topics) == len(cues) == len(guide.SCENES) == 100
    assert index.pages == [guide.BOOK_PAGE[name] for name in guide.SCENES]
    assert [page for page, (_, terms) in zip(index.pages, index.topics, strict=True) if "CACHE MISS" in terms] == [14]
    for number, (name, cue, (link, terms)) in enumerate(zip(guide.SCENES, cues, index.topics, strict=True)):
        start = number * guide.SECONDS
        assert link == f"{index.tracks['full']}#t={start}"
        assert cue.splitlines()[1].startswith(f"00:{start // 60:02d}:{start % 60:02d},000 --> ")
        for pair in guide.EXAMPLES.get(name, ()):
            assert all(value in terms for value in pair)
    assert [link for link, terms in index.topics if "node_modules" in terms] == [f"{index.tracks['full']}#t=234"]
    assert [link for link, terms in index.topics if "--min-store-size" in terms] == [f"{index.tracks['full']}#t=246"]
    assert [link for link, terms in index.topics if "--inventory-html" in terms] == [f"{index.tracks['full']}#t=426"]
    for name, (title, command, _tip) in hub.PRACTICE.items():
        slot = guide.SCENES.index(name)
        assert title in index.topics[slot][1] and command in index.topics[slot][1]
    assert [i for i, (_, terms) in enumerate(index.topics) if "--ci-summary" in terms] == [
        i for i, name in enumerate(guide.SCENES) if name in hub.PRACTICE and name != "preview"]
    assert [link for link, terms in index.topics if "--line-number" in terms] == [f"{index.tracks['full']}#t=144"]



def test_each_local_bookmark_in_the_readme_matches_the_recorded_pip_step():
    readme = (hub.PROMO / "README.md").read_text(encoding="utf-8")
    for key, scenes in (("full", hub.guide_text.SCENES), ("overview", hub.guide_text.OVERVIEW)):
        offset = scenes.index("dev_tools") * hub.guide_text.SECONDS
        assert f"{offset // 60:02d}:{offset % 60:02d}](index.html#{key}={offset})" in readme
    assert "500 MiB" in hub.guide_text.CAPTIONS["dev_tools"][1]
    offset = hub.guide_text.SCENES.index("reports") * hub.guide_text.SECONDS
    assert f"{offset // 60:02d}:{offset % 60:02d}](index.html#full={offset})" in readme
    assert "FileTree_Inventory_zh-TW.html" in readme
    html = hub.render()
    assert html.count('class="bookmark" hidden') == html.count('class="mark"') == len(hub.CLIPS)
    assert html.count('class="resume"') == html.count('class="unmark"') == len(hub.CLIPS)
    assert "localStorage" not in html and "sessionStorage" not in html


def test_overview_uses_only_its_sixteen_recorded_steps_in_order():
    guide = hub.guide_text
    index = _Index(hub.render())
    names = tuple(guide.SCENES[i] for i in index.overview)
    assert names == guide.OVERVIEW
    source = hub.PROMO / (hub.CLIPS[1].stem + ".srt")
    cues = source.read_text(encoding="utf-8-sig").strip().split("\n\n")
    for name, cue in zip(names, cues, strict=True):
        assert cue.splitlines()[2] == guide.SUBTITLES.get(name, guide.CAPTIONS[name][1])


def test_topic_labels_and_search_terms_remain_literal_text(monkeypatch):
    marker = 'user "label" & <script>window.bad = 1</script>'
    monkeypatch.setitem(hub.guide_text.CAPTIONS, "git", (marker, marker))
    monkeypatch.setitem(hub.WINDOW_TERMS, "git", marker)
    page = hub.render()
    assert "<script>window.bad" not in page
    assert marker in _Index(page).topics[hub.guide_text.SCENES.index("git")][1]


@pytest.mark.parametrize("clip", hub.CLIPS, ids=lambda clip: clip.key)
def test_clip_and_post_stay_together(clip):
    html = hub.render()
    index = _Index(html)
    assert index.tracks[clip.key] == clip.movie
    section = html.split(f'data-for="{clip.key}"', 1)[1].split("</section>", 1)[0]
    assert f'href="{clip.movie}"' in section and f'href="{clip.post}"' in section
    assert f'lang="{clip.language}"' in section
    expected = (hub.PROMO / clip.post).read_text(encoding="utf-8-sig").rstrip("\n")
    assert expected == index.posts[clip.key]
    assert "FileTree" in expected and "https://jeffrey-tool-projects.github.io/FileTree/" in expected
    if clip.language == "en":
        assert "for engineers" in expected
    else:
        assert hub.intro_text.TEXTS[clip.language]["title"][1] in expected
    if clip.intro:
        assert f'href="Intro/preview_{clip.language}.webp"' in section and "無聲" in section
    else:
        assert f'href="{clip.stem}.srt"' in section
    if clip.key in {"feed", "reels"}:
        assert f'href="{clip.stem}.jpg"' in section
    assert ('href="Facebook/FileTree_9_Steps_zh-TW.pdf"' in section) == (clip.key in {"feed", "reels"})
    assert (f'href="{hub.guide_text.BOOK_FILE}"' in section) == (clip.key in hub.GUIDES)


def test_post_is_plain_text_and_a_failed_update_preserves_the_published_index(tmp_path, monkeypatch):
    monkeypatch.setattr(hub, "inside_repository", lambda path: path)
    text = 'build & logs </pre><script>x</script> $template "標記"\n\n中文 🎬'
    for clip in hub.CLIPS:
        post = tmp_path / clip.post
        post.parent.mkdir(exist_ok=True)
        post.write_text(text + "\n", encoding="utf-8-sig", newline="\r\n")
    hub.publish(tmp_path)
    page = tmp_path / "index.html"
    original = page.read_bytes()
    assert b"<script>x</script>" not in original
    assert set(_Index(original.decode("utf-8")).posts.values()) == {text}
    before = page.stat().st_mtime_ns
    hub.publish(tmp_path)
    assert page.stat().st_mtime_ns == before
    (tmp_path / hub.CLIPS[-1].post).write_text("  \n", encoding="utf-8")
    with pytest.raises(ValueError, match="Empty post"):
        hub.publish(tmp_path)
    assert page.read_bytes() == original
    assert not list(tmp_path.glob(".video-index-*"))
