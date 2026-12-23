"""The script and the style sheet of ``report_page``: plain text, the same in every page, allowed by hash.

The script writes names with ``textContent`` only. The page's policy also refuses markup made from text
(``require-trusted-types-for 'script'``), so a later change cannot quietly start doing it.
"""

from __future__ import annotations

STYLE = """
:root{color-scheme:light dark;--ink:#20252d;--quiet:#566070;--paper:#fff;--band:#f3f5f9;--line:#d5dae3;
--bar:#7ba3dc;--link:#1a56b8}
@media (prefers-color-scheme:dark){:root{--ink:#e6e9ef;--quiet:#a7b0bf;--paper:#171a20;--band:#22262f;
--line:#3a414e;--bar:#3f6fb0;--link:#8db8f5}}
body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:80rem;padding:1.5rem;color:var(--ink);
background:var(--paper)}
h1{font-size:1.25rem;margin:0 0 .5rem}h2{font-size:1.5rem;margin:1rem 0 0;overflow-wrap:anywhere}
h2:focus{outline:none}h2:focus-visible{outline:2px solid var(--link);outline-offset:4px}
a{color:var(--link)}p{margin:.25rem 0}#path,#shown{color:var(--quiet);overflow-wrap:anywhere}
nav ol{display:flex;flex-wrap:wrap;gap:.25rem;list-style:none;margin:0;padding:0}
nav li{overflow-wrap:anywhere}nav li+li::before{content:"\\203a" / "";color:var(--quiet);margin-inline-end:.25rem}
.wrap{overflow:auto;max-height:75vh;margin:1rem 0;border:1px solid var(--line)}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:.875rem}
th,td{padding:.4rem .6rem;border-bottom:1px solid var(--line);text-align:start;vertical-align:top;font-weight:400}
thead th{position:sticky;top:0;z-index:1;background:var(--band);font-weight:600;white-space:nowrap}
#entries tbody th{min-width:9rem;width:40%;overflow-wrap:anywhere}
#entries td,#entries thead th+th{text-align:end;white-space:nowrap;font-variant-numeric:tabular-nums}
#entries td[colspan]{text-align:start}
thead button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
thead button::after{content:"";display:inline-block;width:1em;text-align:end}
[aria-sort=ascending] button::after{content:"\\2191" / ""}[aria-sort=descending] button::after{content:"\\2193" / ""}
.share{display:flex;align-items:center;justify-content:end;gap:.5rem}.share span{min-width:4.5em}
.bar{width:6rem;height:.6rem;background:var(--band);border:1px solid var(--line)}
.bar div{height:100%;background:var(--bar)}
.note{color:var(--quiet)}
summary{cursor:pointer;padding:.4rem 0}.table{overflow:auto;max-height:75vh}
.table td{overflow-wrap:anywhere}
@media (forced-colors:active){.bar div{background:Highlight;forced-color-adjust:none}}
@media print{.wrap,.table{max-height:none;overflow:visible}}
"""

SCRIPT = """
"use strict";
(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const {rows, labels} = data;
  const NAME = 0, SIZE = 1, ALLOCATED = 2, FILES = 3, FOLDERS = 4, MODIFIED = 5, KIND = 6, UNREADABLE = 7;
  const FOLDER = 1, LINK = 2, ROOT = 0, SHARE = -1;
  const opened = new Map(), parents = new Int32Array(rows.length).fill(-1);
  for (const [row, first, count, restCount, restBytes] of data.folders) {
    opened.set(row, {first, count, restCount, restBytes});
    parents.fill(row, first, first + count);
  }
  const collator = new Intl.Collator(data.language, {numeric: true});
  const numbers = new Intl.NumberFormat(data.language);
  const dates = new Intl.DateTimeFormat(data.language, {dateStyle: "medium", timeStyle: "short"});
  const tenths = new Intl.NumberFormat(data.language, {minimumFractionDigits: 1, maximumFractionDigits: 1});
  const element = id => document.getElementById(id);
  const make = (tag, text, className) => {
    const made = document.createElement(tag);
    if (text !== undefined) made.textContent = text;
    if (className) made.className = className;
    return made;
  };
  const fill = (text, values) => text.replace(/\\{(\\w+)\\}/g, (all, key) => key in values ? values[key] : all);
  const size = bytes => {
    const units = ["B", "KB", "MB", "GB", "TB", "PB"];
    let power = 0, value = bytes;
    while (value >= data.base && power < units.length - 1) { value /= data.base; power += 1; }
    return (power ? tenths : numbers).format(value) + " " + units[power];
  };
  const nameOf = row => rows[row][NAME] || labels.page_whole;
  const pathOf = row => {
    const parts = [];
    for (let at = row; at >= 0; at = parents[at]) if (rows[at][NAME]) parts.unshift(rows[at][NAME]);
    return parts.reduce((path, part) =>
      path && !path.endsWith(data.separator) ? path + data.separator + part : path + part, "");
  };
  const columns = [
    [NAME, labels.name], [SIZE, labels.size], [SHARE, labels.share],
    [ALLOCATED, labels.on_disk], [FILES, labels.files], [FOLDERS, labels.folders],
    [MODIFIED, labels.modified]];
  let sorted = SIZE, ascending = false, current = ROOT;

  const order = (first, count) => {
    const key = sorted === SHARE ? SIZE : sorted, turn = ascending ? 1 : -1;
    const listed = Array.from({length: count}, (_, index) => first + index);
    return listed.sort((a, b) => turn * (key === NAME ? collator.compare(rows[a][NAME], rows[b][NAME])
                                                      : rows[a][key] - rows[b][key]) || a - b);
  };
  const nameCell = row => {
    const cell = make("th");
    cell.scope = "row";
    if (opened.has(row)) {
      const link = make("a", rows[row][NAME]);
      link.href = "#" + row;
      cell.append(link);
    } else {
      cell.append(rows[row][NAME]);
    }
    const kind = rows[row][KIND], notes = [];
    if (kind === LINK) notes.push(labels.page_link);
    if (rows[row][UNREADABLE]) notes.push(labels.page_unreadable);
    else if (kind === FOLDER && !opened.has(row) && rows[row][FILES] + rows[row][FOLDERS]) {
      notes.push(labels.page_left_out);
    }
    for (const note of notes) cell.append(" ", make("span", "(" + note + ")", "note"));
    return cell;
  };
  const shareCell = (bytes, whole) => {
    const share = whole ? bytes / whole : 0, cell = make("td"), line = make("div", undefined, "share");
    const bar = make("div", undefined, "bar"), filled = make("div");
    filled.style.width = (share * 100).toFixed(2) + "%";
    bar.append(filled);
    line.append(bar, make("span", tenths.format(share * 100) + " %"));
    cell.append(line);
    return cell;
  };
  const entry = (row, whole) => {
    const line = make("tr"), [, bytes, allocated, files, folders, modified, kind] = rows[row];
    const counts = kind === FOLDER ? [numbers.format(files), numbers.format(folders)] : ["", ""];
    line.append(nameCell(row), make("td", size(bytes)), shareCell(bytes, whole), make("td", size(allocated)),
                make("td", counts[0]), make("td", counts[1]),
                make("td", modified ? dates.format(modified * 1000) : ""));
    return line;
  };
  const rest = (folder, whole) => {
    const line = make("tr"), cell = make("th", undefined, "note");
    cell.scope = "row";
    cell.textContent = fill(labels.page_rest, {count: numbers.format(folder.restCount)});
    line.append(cell, make("td", size(folder.restBytes)), shareCell(folder.restBytes, whole));
    for (let blank = 0; blank < 4; blank += 1) line.append(make("td", ""));
    return line;
  };
  const showHeader = () => {
    element("entries").tHead.rows[0].replaceChildren(...columns.map(([key, label]) => {
      const cell = make("th"), button = make("button", label);
      cell.scope = "col";
      if (key === sorted) cell.ariaSort = ascending ? "ascending" : "descending";
      button.type = "button";
      button.addEventListener("click", () => {
        ascending = key === sorted ? !ascending : key === NAME;
        sorted = key;
        showHeader();
        showEntries();
        element("entries").tHead.querySelectorAll("button")[columns.findIndex(column => column[0] === key)].focus();
      });
      cell.append(button);
      return cell;
    }));
  };
  const showEntries = () => {
    const folder = opened.get(current), whole = rows[current][SIZE], body = element("entries").tBodies[0];
    const lines = folder ? order(folder.first, folder.count).map(row => entry(row, whole)) : [];
    if (folder && folder.restCount) lines.push(rest(folder, whole));
    if (!lines.length) {
      const line = make("tr"), cell = make("td", labels.page_empty);
      cell.colSpan = columns.length;
      line.append(cell);
      lines.push(line);
    }
    body.replaceChildren(...lines);
  };
  const showTrail = () => {
    const steps = [];
    for (let at = current; at >= 0; at = parents[at]) {
      const item = make("li");
      if (at === current) {
        item.append(make("span", nameOf(at)));
        item.firstChild.ariaCurrent = "page";
      } else {
        const link = make("a", nameOf(at));
        link.href = "#" + at;
        item.append(link);
      }
      steps.unshift(item);
    }
    element("trail").firstElementChild.replaceChildren(...steps);
  };
  const show = () => {
    const wanted = /^#\\d+$/.test(location.hash) ? Number(location.hash.slice(1)) : ROOT;
    current = opened.has(wanted) ? wanted : ROOT;
    const row = rows[current];
    element("folder").textContent = nameOf(current);
    element("path").textContent = current === ROOT ? "" : pathOf(current);
    element("facts").textContent = [size(row[SIZE]), labels.files + ": " + numbers.format(row[FILES]),
                                    labels.folders + ": " + numbers.format(row[FOLDERS])].join(" \\u00b7 ");
    showTrail();
    showEntries();
    element("entries").closest(".wrap").scrollTop = 0;
  };
  element("shown").textContent = fill(labels.page_shown, {
    shown: numbers.format(rows.length - 1), total: numbers.format(data.total)});
  showHeader();
  show();
  addEventListener("hashchange", () => { show(); element("folder").focus(); });
})();
"""
