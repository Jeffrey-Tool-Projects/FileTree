"""Build the FileTree website for GitHub Pages: ``py -3 tools/build_site.py --output _site``.

One page per language, written from ``site/content/<language>.json`` into the same template, with the
README screenshot of that language. Nothing is fetched: the pages load no external fonts, scripts or
trackers. English is the site's root; the other languages live in folders named after their code.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPOSITORY = "https://github.com/Jeffrey-Tool-Projects/FileTree"
# (content file, folder under the site root, README, guide)
LANGUAGES = (
    ("en", "", "README.md", "docs/guide.md"),
    ("zh-TW", "zh-TW", "README/README_zh-TW.md", "docs/guide_zh-TW.md"),
    ("zh-CN", "zh-CN", "README/README_zh-CN.md", "docs/guide_zh-CN.md"),
    ("ja", "ja", "README/README_ja.md", "docs/guide_ja.md"),
    ("ko", "ko", "README/README_ko.md", "docs/guide_ko.md"),
)
# The hero treemap: the demo home folder of the README pictures, sized to scale (16.7 GB in all), each
# folder in the colour its main file type has in FileTree's charts. (name, size, colour, area in a grid of
# 6 columns and 8 rows: 48 cells for 16.7 GB, about 0.35 GB each)
TILES = (
    ("Videos", "6.3 GB", "#be8912", "1 / 1 / 7 / 4"),
    ("Games", "5.7 GB", "#d9534f", "1 / 4 / 6 / 7"),
    ("Downloads", "2.1 GB", "#dc7434", "6 / 4 / 8 / 7"),
    ("Projects", "1.1 GB", "#1fa2a8", "7 / 1 / 9 / 3"),
    ("Music", "998 MB", "#8e6cc8", "7 / 3 / 9 / 4"),
    ("Pictures", "493 MB", "#3fa34d", "8 / 4 / 9 / 6"),
    ("Documents", "50 MB", "#3b82c4", "8 / 6 / 9 / 7"),
)
# Line icons on a 24-unit grid, drawn like the app's own (``gui/fluent_icons.py``).
ICONS = {
    "folder": '<path d="M3.5 6.5h6l2 2h9v10h-17z"/>',
    "chart": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M11 4.5v15M11 12h9.5"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>',
    "cleanup": ('<path d="M10 6l1.6 5.4L17 13l-5.4 1.6L10 20l-1.6-5.4L3 13l5.4-1.6z'
                'M18.5 2.7l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>'),
    "recycle": '<path d="M5 7h14M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10.5 11v5M13.5 11v5"/>',
    "drive": ('<rect x="2.5" y="7.5" width="19" height="9" rx="2.5"/><path d="M6 12h6"/>'
              '<circle cx="17.5" cy="12" r=".8"/>'),
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "code": '<path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5M13.5 5l-3 14"/>',
    "copy": ('<rect x="8.5" y="8.5" width="11" height="11" rx="2"/>'
             '<path d="M15.5 8.5v-3a1 1 0 0 0-1-1h-9a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3"/>'),
}
# The keys of the shortcut table (the same everywhere); each language names their actions in this order.
KEYS = ((("Ctrl", "O"),), (("F5",),), (("Esc",),), (("Ctrl", "F"),), (("Backspace",),),
        (("Alt", "Left"), ("Alt", "Right")), (("Delete",),), (("Ctrl", "+"), ("Ctrl", "-")), (("Ctrl", "0"),),
        (("Ctrl", ","),), (("Ctrl", "K"),), (("F1",),), (("Ctrl", "Q"),))
TINTS = {"folder": "#e3a21a", "chart": "#3b82c4", "search": "#1fa2a8", "cleanup": "#3fa34d",
         "recycle": "#f2836b", "drive": "#8e6cc8"}


def icon(name: str, label: str = "") -> str:
    """An inline line icon; decorative unless it has a label."""
    hidden = ' aria-hidden="true"' if not label else f' role="img" aria-label="{html.escape(label)}"'
    return (f'<svg class="icon" viewBox="0 0 24 24"{hidden} fill="none" stroke="currentColor" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


def load(code: str) -> dict[str, Any]:
    """The texts of one language."""
    return json.loads((SITE / "content" / f"{code}.json").read_text(encoding="utf-8"))


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def head(text: dict[str, Any], code: str, prefix: str) -> str:
    """The document head: title, description, other languages and the style sheet."""
    alternates = "".join(
        f'<link rel="alternate" hreflang="{other}" href="{prefix}{folder + "/" if folder else ""}">'
        for other, folder, _readme, _guide in LANGUAGES)
    return f"""<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(text["title"])}</title>
<meta name="description" content="{_e(text["description"])}">
<meta name="color-scheme" content="dark">
<link rel="icon" href="{prefix}assets/icon.svg" type="image/svg+xml">
{alternates}
<link rel="stylesheet" href="{prefix}assets/style.css">
<script src="{prefix}assets/site.js" defer></script>
</head>"""


def header(text: dict[str, Any], code: str, prefix: str) -> str:
    """The bar on top: name, sections, languages, source."""
    nav = text["nav"]
    current = ' aria-current="page"'
    languages = "".join(
        f'<a href="{prefix}{folder + "/" if folder else ""}" lang="{other}"'
        f'{current if other == code else ""}>{_e(load(other)["name"])}</a>'
        for other, folder, _readme, _guide in LANGUAGES)
    links = "".join(f'<a href="#{key}">{_e(nav[key])}</a>' for key in ("features", "use", "install", "faq"))
    return f"""<header class="bar">
<a class="brand" href="{prefix}{_folder(code)}">
<img src="{prefix}assets/icon.svg" alt="" width="24" height="24">FileTree</a>
<nav class="sections" aria-label="{_e(nav["label"])}">{links}</nav>
<nav class="languages" aria-label="{_e(nav["languages"])}">{languages}</nav>
<a class="source" href="{REPOSITORY}">GitHub</a>
</header>"""


def _folder(code: str) -> str:
    folder = next(folder for other, folder, _readme, _guide in LANGUAGES if other == code)
    return folder + "/" if folder else ""


def hero(text: dict[str, Any]) -> str:
    """The treemap the page opens with: the headline in the free tile, the folders sized to scale."""
    words = text["hero"]
    tiles = "".join(
        f'<div class="tile" style="grid-area:{area};--tile:{colour};--i:{number}" role="listitem" '
        f'title="{name} {size}"><span class="tile-name">{name}</span><span class="tile-size">{size}</span></div>'
        for number, (name, size, colour, area) in enumerate(TILES))
    return f"""<section class="hero" aria-labelledby="headline">
<div class="treemap">
<div class="pitch">
<h1 id="headline">{_e(words["headline"])}</h1>
<p class="lede">{_e(words["lede"])}</p>
<div class="actions">
<a class="button primary" href="{REPOSITORY}/releases/latest">{_e(words["download"])}</a>
<a class="button" href="#install">{_e(words["pip"])}</a>
</div>
<p class="platforms">{_e(words["platforms"])}</p>
</div>
<div class="folders" role="list" aria-label="{_e(words["treemap"])}">{tiles}</div>
</div>
</section>"""


def screen(text: dict[str, Any], code: str, prefix: str) -> str:
    """The window itself, with each pane named under its own column."""
    words = text["screen"]
    panes = "".join(f"<li><h3>{_e(title)}</h3><p>{_e(body)}</p></li>" for title, body in words["panes"])
    return f"""<section class="screen" aria-labelledby="screen-title">
<h2 id="screen-title">{_e(words["title"])}</h2>
<p class="section-lede">{_e(words["lede"])}</p>
<figure><img src="{prefix}assets/main_window_{code}.png" width="1200" height="800"
alt="{_e(words["alt"])}" loading="lazy"></figure>
<ol class="panes">{panes}</ol>
</section>"""


def features(text: dict[str, Any]) -> str:
    """What FileTree does, as cards with tinted icons like the app's own."""
    words = text["features"]
    cards = "".join(
        f'<li class="card" style="--tint:{TINTS[item["icon"]]}"><span class="badge">{icon(item["icon"])}</span>'
        f'<h3>{_e(item["title"])}</h3><p>{_e(item["text"])}</p></li>' for item in words["items"])
    return f"""<section id="features" aria-labelledby="features-title">
<h2 id="features-title">{_e(words["title"])}</h2>
<ul class="cards">{cards}</ul>
</section>"""


def use(text: dict[str, Any]) -> str:
    """The three steps of a first scan, then the keys worth knowing."""
    steps = "".join(f"<li><h3>{_e(item['title'])}</h3><p>{_e(item['text'])}</p></li>"
                    for item in text["steps"]["items"])
    actions = text["keys"]["actions"]
    if len(actions) != len(KEYS):
        raise ValueError(f"{text['code']}: {len(actions)} shortcut actions for {len(KEYS)} shortcuts")
    keys = "".join(
        "<tr><td>" + '<span class="or">/</span>'.join(
            '<span class="combo">' + "".join(f"<kbd>{_e(key)}</kbd>" for key in combo) + "</span>"
            for combo in combos) + f"</td><td>{_e(action)}</td></tr>"
        for combos, action in zip(KEYS, actions, strict=True))
    return f"""<section id="use" aria-labelledby="use-title">
<h2 id="use-title">{_e(text["steps"]["title"])}</h2>
<ol class="steps">{steps}</ol>
<h3 class="keys-title">{_e(text["keys"]["title"])}</h3>
<table class="keys"><tbody>{keys}</tbody></table>
<p class="note">{_e(text["keys"]["mac"])}</p>
</section>"""


def install(text: dict[str, Any]) -> str:
    """Two ways in: the stand-alone Windows program, or the Python package."""
    words = text["install"]
    windows, python = words["windows"], words["python"]
    return f"""<section id="install" aria-labelledby="install-title">
<h2 id="install-title">{_e(words["title"])}</h2>
<div class="ways">
<div class="card" style="--tint:{TINTS["drive"]}"><span class="badge">{icon("drive")}</span>
<h3>{_e(windows["title"])}</h3><p>{_e(windows["text"])}</p>
<a class="button primary" href="{REPOSITORY}/releases/latest">{_e(windows["button"])}</a>
<p class="note">{_e(windows["note"])}</p></div>
<div class="card" style="--tint:{TINTS["search"]}"><span class="badge">{icon("code")}</span>
<h3>{_e(python["title"])}</h3><p>{_e(python["text"])}</p>
<div class="command"><pre><code>python -m pip install je_file_tree
je-file-tree</code></pre>
<button type="button" class="copy" data-copied="{_e(python["copied"])}">
{icon("copy")}<span>{_e(python["copy"])}</span></button></div>
<p class="note">{_e(python["note"])}</p></div>
</div>
</section>"""


def safety(text: dict[str, Any]) -> str:
    """What FileTree promises before anything leaves the disk."""
    words = text["safety"]
    items = "".join(f"<li>{icon('check')}<span>{_e(item)}</span></li>" for item in words["items"])
    return f"""<section id="safety" aria-labelledby="safety-title">
<h2 id="safety-title">{_e(words["title"])}</h2>
<p class="section-lede">{_e(words["lede"])}</p>
<ul class="promises">{items}</ul>
</section>"""


def faq(text: dict[str, Any], readme: str, guide: str) -> str:
    """Common questions, each opening in place; then where to read more."""
    words = text["faq"]
    items = "".join(f"<details><summary>{_e(item['q'])}</summary><p>{_e(item['a'])}</p></details>"
                    for item in words["items"])
    return f"""<section id="faq" aria-labelledby="faq-title">
<h2 id="faq-title">{_e(words["title"])}</h2>
<div class="questions">{items}</div>
<p class="more"><a href="{REPOSITORY}/blob/main/{guide}">{_e(words["guide"])}</a>
<a href="{REPOSITORY}/blob/main/{readme}">{_e(words["readme"])}</a></p>
</section>"""


def footer(text: dict[str, Any]) -> str:
    """License and the project's own pages."""
    words = text["footer"]
    return f"""<footer>
<p>{_e(words["license"])}</p>
<p><a href="{REPOSITORY}">{_e(words["source"])}</a> <a href="{REPOSITORY}/releases">{_e(words["releases"])}</a>
<a href="{REPOSITORY}/issues">{_e(words["issues"])}</a></p>
</footer>"""


def page(code: str, readme: str, guide: str, depth: int) -> str:
    """One language's whole page."""
    text = load(code)
    prefix = "../" * depth
    body = "".join((hero(text), screen(text, code, prefix), features(text), use(text), install(text),
                    safety(text), faq(text, readme, guide)))
    return (f'<!DOCTYPE html>\n<html lang="{code}">\n{head(text, code, prefix)}\n<body>\n'
            f'<a class="skip" href="#main">{_e(text["nav"]["skip"])}</a>\n{header(text, code, prefix)}\n'
            f'<main id="main">{body}</main>\n{footer(text)}\n</body>\n</html>\n')


def build(output: Path) -> list[Path]:
    """Write every page and its assets into ``output`` (emptied first); returns the pages written."""
    if output.exists():
        shutil.rmtree(output)
    assets = output / "assets"
    assets.mkdir(parents=True)
    for name in ("style.css", "site.js", "icon.svg"):
        shutil.copyfile(SITE / name, assets / name)
    pages = []
    for code, folder, readme, guide in LANGUAGES:
        shutil.copyfile(ROOT / "docs" / "images" / f"main_window_{code}.png", assets / f"main_window_{code}.png")
        target = output / folder / "index.html" if folder else output / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page(code, readme, guide, 1 if folder else 0), encoding="utf-8")
        pages.append(target)
    (output / ".nojekyll").write_text("", encoding="utf-8")  # serve the files as they are
    return pages


def main(argv: list[str] | None = None) -> int:
    """Build the site into the folder given with ``--output``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    arguments = parser.parse_args(argv)
    for written in build(arguments.output):
        sys.stdout.write(f"{written}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
