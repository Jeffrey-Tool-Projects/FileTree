"""Build a searchable offline A4 guide from the published FileTree recording.

Run ``python tools/make_guide_book.py --browser msedge`` with imageio-ffmpeg, Playwright, PySide6
and Traditional Chinese fonts available. The browser prints local files in offline mode.
"""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path
from string import Template
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import guide_text as guide, make_promo_index as library  # noqa: E402
from tools.output_folder import inside_repository  # noqa: E402

TEMPLATE = Path(__file__).with_name("guide_book.html")
FRAMES = 30 * guide.SECONDS
CLEANUP_CHAPTER = 5
STARTS = tuple(next(iter(scenes)) for _, scenes in guide.CHAPTERS)
SUMMARIES = (
    "安裝、選取範圍、確認漏讀",
    "容量分布、內容搜尋、行號",
    "比對副本、相似檔與媒體規格",
    "Git、套件快取、批次更名",
    "試算目標、待審清單、還原",
    "建置增量、快照、隱藏路徑",
    "容量上限、提醒、多台電腦",
    "常用設定、快速鍵、命令列",
)
# End a chapter with a hands-on exercise when only one scene remains on its final page.
PRACTICE = {
    2: ("從日誌追查建置問題", "解壓練習檔 ZIP，在 FileTree-Build-Check 資料夾執行。", (
        ("text_search", "只有 build-141.log 符合，count 為 1。若加上 --max-matches 0，結束碼為 4。"),
        ("preview", "按「第 4 行 · 詳細資訊」查看 notes.txt。命令列的 matches[0].line 也是 4。"),
        ("cache", "在 build-142.log 找到第一筆快取未命中，行號是 2049。")),
        "搜尋 *.log，把編碼切回自動，搜尋 CACHE MISS。按「第 2,049 行 · 詳細資訊」，勾選「預覽內容」，"
        "按「查看符合處」就能跳到第 2,049 行，確認 renderer.lib 後來已重新建置。"),
    4: ("找出要優先檢查的快取", "把範例路徑換成自己的專案目錄或使用者家目錄。", (
        ("projects", "查看 totals.reviewable_bytes。先確認專案是否還在使用。"),
        ("dev_tools", "查看 totals.store_count。500 MiB 門檻套用到每個位置。"),
        ("problem_files", "在 Windows 檢查完整路徑達 260 個 UTF-16 單位的項目。")),
        "專案與工具可能使用同一份快取。兩份盤點的容量不能直接相加。"),
    5: ("先算下一次建置還缺多少空間", "保留使用中的虛擬磁碟，在「釋放空間」試算。另查重複檔案時，請換成自己的目錄。", (
        ("duplicates", "extra_bytes 是每組保留一份之後其他副本的邏輯大小。實際釋放量可能不同。"),),
        "檢查備份與回滾需求後再決定如何處理。勾選只會試算。移入資源回收筒的檔案仍會占用空間。"),
    7: ("比較兩次建置與容量上限", "先在自己的目錄盤點。再到解壓後的 FileTree-Build-Check 資料夾比較快照。", (
        ("reports", "同一次掃描分別提供 inventories.projects 和 inventories.dev_tools。"),
        ("compare", "Artifacts 從 4 GB 增到 31 GB。兩項上限都超過，預期結束碼為 4。")),
        "這條指令讀取兩份示範快照和上限檔。更換基準版本前，請確認建置環境和掃描範圍一致。"),
}


def _time(name: str) -> str:
    second = guide.SCENES.index(name) * guide.SECONDS
    return f"{second // 60:02d}:{second % 60:02d}"


def _toc() -> str:
    rows = []
    for n, ((title, _), first, note) in enumerate(zip(guide.CHAPTERS, STARTS, SUMMARIES, strict=True), 1):
        rows.append(f'<a href="#chapter-{n}"><b>{n:02}</b><strong>{escape(title)}</strong>'
                    f'<span>{escape(note)}</span><time>{_time(first)}</time><em>{guide.BOOK_PAGE[first]:02}</em></a>')
    return "\n".join(rows)


def _panel(key: str) -> str:
    title, description = guide.CAPTIONS[key]
    caption = guide.SUBTITLES.get(key, description)
    n = guide.SCENES.index(key) + 1
    source = f"frame-{n:03}.jpg"
    # Keep the film's title and sentence selectable, including when the image cannot be read.
    details = "　".join("、".join(pair) for pair in guide.EXAMPLES.get(key, ()))
    alt = details or f"示範畫面　{title}"
    return f"""<article id="step-{n}">
  <div class="row"><time>{_time(key)}</time><h3>{escape(title)}</h3><small>{n:03} / 100</small></div>
  <img alt="{escape(alt)}" src="{source}" width="1440" height="708">
  <p>{escape(caption)}</p>
</article>"""


def command(key: str) -> str:
    """The exact, read-only command a reader can copy from a worksheet."""
    if key == "compare":
        args = "compare old.json today.json --growth-file growth-limits.txt --ci-summary"
    elif key == "cache":
        args = 'search Search --name "*.log" --contains "CACHE MISS" -n'
    else:
        args = library.PRACTICE[key][1]
    return f"je-file-tree-cli {args}"


def _exercise(chapter: int) -> str:
    title, intro, items, note = PRACTICE[chapter]
    commands = []
    for key, hint in items:
        commands.append(f'<div><code>{escape(command(key), quote=False)}</code>'
                        f'<p>{escape(hint)}</p></div>')
    if chapter == CLEANUP_CHAPTER:
        commands.append("""<div class="numbers">
  <div>建置需求<b>70 GB</b></div><span>−</span><div>目前可用<b>46 GB</b></div><span>＝</span>
  <div>還需要<b>24 GB</b></div>
</div><p>用 <b>size:&gt;5GB ext:zip,7z</b> 找到兩份舊產物，共 27 GB。若能全數釋放，建置後還剩 3 GB。</p>""")
    return f"""<aside>
  <div class="row"><b>跟著做</b><h3>{escape(title)}</h3></div>
  <p>{escape(intro)}</p>
  {''.join(commands)}
  <p class="note">{escape(note)}</p>
</aside>"""


def _page(number: int, chapter: int, keys: tuple[str, ...]) -> str:
    first = keys[0] == STARTS[chapter - 1]
    title = escape(guide.CHAPTERS[chapter - 1][0])
    name = f'<h2 id="chapter-{chapter}">{title}</h2>' if first else f'<b>{title}</b>'
    panels = "".join(_panel(key) for key in keys)
    if len(keys) == 1:
        panels += _exercise(chapter)
    return f"""<section class="paper">
  <header><div>FileTree</div><span>第 {chapter} 章</span>{name}<a href="#contents">回目錄</a></header>
  {panels}
  <footer><span>工程師的磁碟空間分析工具</span><span>影片時間為分和秒，畫面使用示範資料</span>
    <strong>{number:02} / {len(guide.BOOK_PAGES) + 1}</strong></footer>
</section>"""


def markup() -> str:
    """One linked table of contents, every caption and timestamp, and four hands-on exercises."""
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    pages = "\n".join(_page(page, chapter, pair) for page, (chapter, pair) in enumerate(guide.BOOK_PAGES, 2))
    return template.substitute(mark=(ROOT / "site/icon.svg").read_text(encoding="utf-8").strip(),
                               contents=_toc(), pages=pages, site=escape(guide.SITE),
                               logstep=guide.SCENES.index("preview") + 1, pipstep=guide.SCENES.index("dev_tools") + 1,
                               growthstep=guide.SCENES.index("growth") + 1,
                               logs=guide.BOOK_PAGE["preview"], pip=guide.BOOK_PAGE["dev_tools"],
                               growth=guide.BOOK_PAGE["growth"], total=len(guide.BOOK_PAGES) + 1)


def extract(movie: Path, work: Path) -> None:
    """Pick a settled frame 4.8 seconds into each scene and keep the stage above the caption band."""
    import imageio_ffmpeg  # noqa: PLC0415 - only used for publishing

    select = rf"select=eq(mod(n\,{FRAMES})\,144),crop=1920:944:0:0,scale=1440:708:flags=lanczos,setsar=1"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-v", "error",  # noqa: S603
                    "-threads", "2", "-filter_threads", "2", "-i", str(movie), "-an", "-vf", select,
                    "-fps_mode", "vfr", "-q:v", "2", "-threads", "2", str(work / "frame-%03d.jpg")],
                   stdin=subprocess.DEVNULL, check=True)
    if len(list(work.glob("frame-*.jpg"))) != len(guide.SCENES):
        raise ValueError("The film and the guide have different scene counts")


def print_book(work: Path, browser: str) -> Path:
    """Print locally, after checking that every page and text block fits the printable layout."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415 - optional authoring dependency

    source, target = work / "book.html", work / guide.BOOK_FILE
    source.write_text(markup(), encoding="utf-8", newline="\n")
    with sync_playwright() as pw:
        engine = pw.chromium.launch(channel=browser, headless=True)
        try:
            page = engine.new_page(offline=True)
            page.emulate_media(media="print")
            page.goto(source.resolve().as_uri(), wait_until="load")
            page.evaluate("() => Promise.all(Array.from(document.images, img => img.decode()))")
            page.evaluate("() => document.fonts.ready")
            defects = page.evaluate("""() => {
                const bad = [];
                for (const [i, sheet] of Array.from(document.querySelectorAll('.paper')).entries()) {
                    const footer = sheet.querySelector('footer').getBoundingClientRect();
                    const blocks = sheet.querySelectorAll('article, aside, p, code, h1, h2, h3, nav');
                    for (const box of blocks) {
                        if (box.scrollWidth > box.clientWidth + 1 || box.scrollHeight > box.clientHeight + 1
                            || box.getBoundingClientRect().bottom > footer.top + 1)
                            bad.push([i+1, box.tagName, box.textContent.trim().slice(0, 40)]);
                    }
                }
                return bad;
            }""")
            if defects:
                raise ValueError(f"Book content exceeds its page: {defects[:5]}")
            page.pdf(path=target, format="A4", print_background=True, prefer_css_page_size=True,
                     tagged=True, outline=True)
        finally:
            engine.close()
    return target


def verify(target: Path) -> None:
    """Check the actual PDF, including selectable text and its page numbers."""
    from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415 - only needed for publication

    pdf = QPdfDocument()
    try:
        pdf.load(str(target))
        if pdf.pageCount() != len(guide.BOOK_PAGES) + 1:
            raise ValueError("The printed guide has an unexpected page count")
        for index, (chapter, keys) in enumerate(guide.BOOK_PAGES, 1):
            raw = pdf.getAllText(index).text()
            if len(keys) == 1 and not all(command(key) in raw.splitlines() for key, _ in PRACTICE[chapter][2]):
                raise ValueError(f"Check the copyable commands on page {index + 1}")
            contents = "".join(raw.split())
            for key in keys:
                title, line = guide.CAPTIONS[key]
                sentence = guide.SUBTITLES.get(key, line)
                if not all("".join(word.split()) in contents for word in (_time(key), title, sentence)):
                    raise ValueError(f"Check the printed text and Traditional Chinese fonts on page {index + 1}")
    finally:
        pdf.close()


def main() -> None:
    """Publish the checked PDF without changing the movie, chapters or source subtitles."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("msedge", "chrome", "chromium"),
                        default="msedge" if sys.platform == "win32" else "chromium")
    options = parser.parse_args()
    from PySide6.QtGui import QGuiApplication  # noqa: PLC0415

    library_dir = inside_repository(library.PROMO)
    target = library_dir / guide.BOOK_FILE
    if target.is_symlink():
        raise ValueError(f"Refusing linked output {target}")
    app = QGuiApplication([])
    with tempfile.TemporaryDirectory(dir=library_dir) as folder:
        work = Path(folder)
        extract(library_dir / library.CLIPS[0].movie, work)
        book = print_book(work, options.browser)
        verify(book)
        book.replace(target)
    app.quit()


if __name__ == "__main__":
    main()
