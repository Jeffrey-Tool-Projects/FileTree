"""Build the local FileTree video library from its existing footage and plain-text posts."""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from html import escape
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import build_site, guide_text, intro_text  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402

PROMO = ROOT / "Description" / "Promo"
TEMPLATE = Path(__file__).with_name("promo_index.html")
LANGUAGES = {"zh-TW": "繁體中文", "zh-CN": "简体中文", "en": "English", "ja": "日本語", "ko": "한국어"}
FORMATS = {"feed": "4:5 · 1080 × 1350", "reels": "9:16 · 1080 × 1920"}
GUIDES = ("full", "overview")

# Names and controls visible in the recorded window that the short captions omit.
WINDOW_TERMS = {
    "choose_place": "開啟資料夾 Ctrl+O", "live_scan": "停止掃描",
    "fast_scan": "MFT", "chart": "treemap 矩形樹狀圖", "search": "Ctrl+F",
    "conditions": "size:>3GB ext:zip,iso", "models": "模型檔",
    "text_search": "搜尋檔案內容 ext:txt Release checklist CP950 Big5 --encoding 16 MiB",
    "preview": "預覽檔案內容 行號 符合的行 預覽文字編碼 查看符合處 CACHE MISS build-142.log 2049",
    "git": "worktree", "projects": "專案與可重建資料 shop-site node_modules Node.js 匯出位置 CSV",
    "dev_tools": "開發工具 pip npm 儲存路徑 --min-store-size", "disks": "SMART S.M.A.R.T.",
    "compare": "增量上限 快照比較 儲存上限檔", "filter_changes": "比較快照 每個位元組只計一次",
    "growth": "隱藏路徑 分享報表", "settings": "Ctrl+,",
    "reports": "工程用量報表 匯出 CSV Excel HTML --inventory-html",
    "cli_scan": "CI 命令列", "cli_tools": "CLI 命令列",
}

# These are read-only exercises for the player. Keep the recorded examples and subtitles unchanged.
PRACTICE = {
    "text_search": ("找出建置失敗的記錄", r'search Search --name "*.log" --contains "BUILD FAILED" --ci-summary',
                    "兩份記錄中只有 build-141.log 出現 BUILD FAILED。出現兩次也只算一份，count 為 1。"),
    "preview": ("查看警告首次出現的行號",
                'search Search --name ext:txt --contains "警告" --encoding cp950 --line-number',
                "在第二筆 JSON 查看 matches[0].line。notes.txt 的警告在第 4 行。報表會列出完整路徑，分享前請先檢查。"
                f"圖解 PDF 第 {guide_text.BOOK_PAGE['preview']} 頁可練習用「查看符合處」找出 CACHE MISS。"),
    "duplicates": ("統計重複的建置產物", r"duplicates D:\Dev --min-size 1MiB --ci-summary",
                   "groups 是重複組數。extra_bytes 是各組保留一份後，其餘副本的邏輯大小。請先確認用途。"),
    "projects": ("統計可審查的專案", r"projects D:\Dev --reviewable-only --ci-summary",
                 "count 是有候選項目的專案數。可審查的邏輯大小請看 totals.reviewable_bytes。"),
    "dev_tools": ("找出大型 pip 快取", r"dev-tools C:\Users\demo --tool pip --min-store-size 500MiB --ci-summary",
                  "每個位置分別套用 500 MiB 門檻。符合的儲存位置數量請看 totals.store_count。"),
    "problem_files": ("檢查 Windows 長路徑", r"search D:\Dev --name longpath:true --ci-summary",
                      "count 包含檔案與資料夾。完整路徑達 260 個 UTF-16 單位就會列入。"),
    "reports": ("一次盤點專案與工具", r"scan D:\Dev --inventories --ci-summary",
                "分別查看 inventories.projects 和 inventories.dev_tools。兩者可能共用資料，請勿相加。"),
}


@dataclass(frozen=True)
class Clip:
    """A relative media stem, its canonical post and the visible playlist information."""

    key: str
    title: str
    duration: str
    stem: str
    post: str
    language: str = "zh-TW"

    @property
    def intro(self) -> bool:
        """Each localized short has its own silent recording and animated preview."""
        return self.key.startswith("intro-")

    @property
    def movie(self) -> str:
        """The original MP4 referenced by both the player and the direct link."""
        return self.stem + ".mp4"


CLIPS = (
    Clip("full", "全功能教學", "10:00", "FileTree_Full_zh-TW", "FileTree_Intro_zh-TW.txt"),
    Clip("overview", "功能總覽", "01:36", "FileTree_zh-TW", "FileTree_Overview_zh-TW.txt"),
    *(Clip(cut.lower(), f"Facebook {name}", "00:36", f"Facebook/FileTree_{cut}_zh-TW",
           f"Facebook/Facebook_{cut}_zh-TW.txt") for cut, name in (("Feed", "動態消息"), ("Reels", "Reels"))),
    *(Clip(f"intro-{code}", f"入門影片 · {name}", "01:13", f"Intro/FileTree_intro_{code}",
           f"Intro/FileTree_intro_{code}.txt", code) for code, name in LANGUAGES.items()),
)


def _timestamp(start: int) -> str:
    return f"{start // 60:02d}:{start % 60:02d}"


def _practice(name: str) -> tuple[str, str]:
    if name not in PRACTICE:
        return "", ""
    title, arguments, tip = PRACTICE[name]
    command = f"je-file-tree-cli {arguments}"
    how = ("下載上方的「練習檔 ZIP」並解壓，在 FileTree-Build-Check 資料夾開啟終端機。"
           if name in ("text_search", "preview") else "請換成自己的目錄。")
    block = f"""<details class="practice">
  <summary>指令練習 · {escape(title)}</summary>
  <p>裝好 Python 套件後，{how}CI 平台仍可能記錄指令。</p>
  <code tabindex="0">{escape(command, quote=False)}</code>
  <div><button type="button" hidden>複製指令</button><p role="status"></p></div>
  <p>{escape(tip)}</p>
</details>"""
    return f"指令練習 {title} {command}", block


def _topics() -> str:
    """Keep a clickable transcript even when a browser blocks scripts or local requests."""
    links = []
    for index, name in enumerate(guide_text.SCENES):
        title, line = guide_text.CAPTIONS[name]
        sentence = guide_text.SUBTITLES.get(name, line)
        examples = [part for pair in guide_text.EXAMPLES.get(name, ()) for part in pair]
        practice, block = _practice(name)
        terms = " ".join((name.replace("_", " "), WINDOW_TERMS.get(name, ""), *examples, practice)).strip()
        start = index * guide_text.SECONDS
        overview = " data-overview" if name in guide_text.OVERVIEW else ""
        links.append(
            f'<a href="{CLIPS[0].movie}#t={start}" data-page="{guide_text.BOOK_PAGE[name]}" '
            f'data-terms="{escape(terms)}"{overview}>'
            f'<span>{_timestamp(start)}</span><div><b>{escape(title)}</b><small>{escape(sentence)}</small></div></a>'
            f'{block}'
        )
    return "\n".join(links)


def _chapters() -> str:
    marks = []
    start = 0
    for title, scenes in guide_text.CHAPTERS:
        marks.append(f'<a href="{CLIPS[0].movie}#t={start}"><span>{_timestamp(start)}</span>{escape(title)}</a>')
        start += guide_text.SECONDS * len(scenes)
    count = len(guide_text.SCENES)
    chapters = "\n    ".join(marks)
    return f"""<div class="lookup">
    <div class="chapter-tools">
      <h3>播放章節</h3>
      <button type="button" id="exercises" aria-pressed="false" aria-controls="topics" hidden>指令練習</button>
    </div>
    <label class="search" hidden>
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
      <input id="search" type="search" aria-label="搜尋完整教學的功能、指令或時間" aria-controls="topics"
             placeholder="搜尋功能、指令或時間" autocomplete="off" enterkeyhint="search" spellcheck="false">
    </label>
  </div>
  <nav class="chapters" aria-label="完整教學章節">
    {chapters}
  </nav>
  <details id="transcript">
    <summary>瀏覽全部 {count} 段示範</summary>
    <p id="hits" role="status"></p>
    <nav id="topics" aria-label="逐段播放完整教學" data-step="{guide_text.SECONDS}">
{_topics()}
    </nav>
  </details>"""


def _poster(clip: Clip) -> str:
    if clip.intro:
        return f'<span class="language" lang="{clip.language}">{escape(LANGUAGES[clip.language])}</span>'
    if clip.key in FORMATS:
        return f'<span class="thumb"><img src="{clip.stem}.jpg" alt=""></span>'
    picture = "03-chart" if clip.key == "full" else "01-overview"
    return f'<span class="thumb"><img src="images/{picture}.png" alt=""></span>'


def _row(clip: Clip) -> str:
    name = ""
    if not clip.intro:
        extra = {"full": "8 個章節", "overview": "重點導覽"}.get(clip.key)
        info = "16:9 · " + extra if extra else FORMATS[clip.key]
        name = f'<span>{escape(clip.title)}<small>{info}</small></span>'
    slogan = intro_text.TEXTS[clip.language]["title"][1]
    return (
        f'<a class="item" href="{clip.movie}" data-key="{clip.key}" data-title="{escape(clip.title)}" '
        f'data-slogan="{escape(slogan)}" data-language="{clip.language}">'
        f'{_poster(clip)}{name}<span class="time">{clip.duration}</span></a>'
    )


def _link(asset: str, name: str) -> str:
    return f'<a href="{escape(asset)}" target="_blank" rel="noopener">{name}</a>'


def _links(clip: Clip) -> str:
    links = [_link(clip.movie, '另開 MP4 <span aria-hidden="true">↗</span>')]
    if clip.intro:
        links.append(_link(f"Intro/preview_{clip.language}.webp", "動圖 WebP"))
    else:
        links.append(_link(clip.stem + ".srt", "字幕 SRT"))
    if clip.key in GUIDES:
        links.append(_link(guide_text.BOOK_FILE, "100 段圖解 PDF"))
    if clip.key in FORMATS:
        links.append(_link(clip.stem + ".jpg", "封面 JPG"))
        links.append(_link("Facebook/FileTree_9_Steps_zh-TW.pdf", "九幕圖解 PDF"))
    links.append(_link(clip.post, "文案 TXT"))
    if clip.key == "full":
        links.append('<a href="FileTree_Build_Check_zh-TW.zip" download>練習檔 ZIP</a>')
    return "\n".join(links)


def _sheet(clip: Clip, folder: Path) -> str:
    post = (folder / clip.post).read_text(encoding="utf-8-sig").rstrip("\n")
    if not post.strip():
        raise ValueError(f"Empty post in {clip.post}")
    title = escape(clip.title)
    audio = "無聲" if clip.intro else "配樂"
    spec = FORMATS.get(clip.key, "16:9 · 1920 × 1080")
    action = {"feed": "貼文", "reels": "短文"}.get(clip.key, "介紹")
    chapter_list = "  " + _chapters() if clip.key == "full" else ""
    opened = "" if clip.key in GUIDES else " open"
    return f"""<section class="sheet" data-for="{clip.key}" aria-labelledby="title-{clip.key}">
  <div class="headline">
    <div>
      <h2 id="title-{clip.key}">{title}</h2>
      <p class="meta">{clip.duration} · {spec} · {audio}</p>
    </div>
    <button type="button" class="copy" aria-label="複製{title}{action}" hidden>
      {build_site.icon("copy")}複製{action}
    </button>
  </div>
  <p class="notice" role="status"></p>
  <nav class="links" aria-label="{title}素材">
    {_links(clip)}
    <button type="button" class="mark" title="在目前的網址記下播放秒數" hidden disabled>標記播放位置</button>
  </nav>
  <div class="bookmark" hidden>
    <button type="button" class="resume"></button>
    <button type="button" class="unmark">清除標記</button>
    <span role="status"></span>
  </div>
{chapter_list}
  <details class="post"{opened}>
    <summary>查看{action}全文</summary>
    <pre lang="{clip.language}" tabindex="0">{escape(post, quote=False)}</pre>
  </details>
</section>"""


def _tiles() -> str:
    return "\n".join(
        f'<span style="grid-area:{area};background-color:{colour}">{escape(name)}<b>{size}</b></span>'
        for name, size, colour, area in build_site.TILES
    )


def render(folder: Path = PROMO) -> str:
    """Read the canonical posts without fetching any file in the browser."""
    icon = (ROOT / "site" / "icon.svg").read_text(encoding="utf-8").strip()
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        mark=icon.replace("<svg ", '<svg aria-hidden="true" '),
        grid=_tiles(), book=guide_text.BOOK_FILE,
        choices="\n".join(f'<option value="{clip.key}">{escape(clip.title)}</option>' for clip in CLIPS),
        playlist="\n".join(_row(clip) for clip in CLIPS if not clip.intro),
        languages="\n".join(_row(clip) for clip in CLIPS if clip.intro),
        sheets="\n".join(_sheet(clip, folder) for clip in CLIPS),
    )


def publish(folder: Path = PROMO) -> None:
    """Replace the generated index as one file and leave the original media alone."""
    library = inside_repository(folder)
    destination = library / "index.html"
    contents = render(library).encode("utf-8")
    if destination.is_symlink():
        raise ValueError(f"Refusing linked output {destination}")
    if destination.is_file() and destination.read_bytes() == contents:
        return
    with tempfile.TemporaryDirectory(dir=library, prefix=".video-index-") as work:
        temporary = Path(work) / destination.name
        temporary.write_bytes(contents)
        temporary.replace(destination)


if __name__ == "__main__":
    publish()
