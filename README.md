# FileTree

**Disk space analysis for engineers**

Scan your project before and after a build. Compare the JSON snapshots to see which folders grew.
Check Git worktrees, Docker data and package caches. Review cleanup suggestions in the app or export reports with the read-only CLI.

[English](README.md) | [繁體中文](README/README_zh-TW.md) | [简体中文](README/README_zh-CN.md) | [日本語](README/README_ja.md) | [한국어](README/README_ko.md)

[Website](https://jeffrey-tool-projects.github.io/FileTree/) | [Guide](docs/guide.md) | [Downloads](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)

[![FileTree in motion: a scan filling in, the dashboard, the treemap, clean-up suggestions and the question before anything moves](Description/Promo/Intro/preview_en.webp)](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_en.mp4)

[Watch the whole introduction](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_en.mp4): 73 seconds with captions, no sound. GitHub offers it as a download.

[Play the 10-minute guide beside its illustrations](https://jeffrey-tool-projects.github.io/FileTree/guide/) (Traditional Chinese) · [All videos](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/tag/promo-videos)

[Read all 100 steps in Traditional Chinese](Description/Promo/FileTree_100_Steps_zh-TW.pdf). The 53-page PDF includes a linked contents page and nine commands you can copy.

The [nine-scene PDF in Traditional Chinese](Description/Promo/Facebook/FileTree_9_Steps_zh-TW.pdf) follows one build check on a single page.

## What you can do

- **See where the space goes**: a folder tree with sizes, four kinds of chart, the 1,000 largest files, and space by file type and age.
- **Clean up with reasons**: every suggestion says what it is, how risky it is and what happens when it goes.
- **Find duplicates**: identical files, and similar photos, videos, audio and documents to compare side by side.
- **Reach a target** by checking suggestions in order of risk. See how much more space you need as you go.
- **See what grew**: compare with an earlier scan, follow a folder over time, or give a folder a size limit.
- **Search the whole scan**: by name, size, date or type, for example `size:>1GB ext:mp4,mkv`, then for text inside the files found.
- **Check drives and programs**: disk health, when a drive will be full, installed programs and what removed ones left behind.
- **Organise files**: rename, move, copy or archive to ZIP, with a preview of every path first.
- **Save reports**: CSV, JSON, Excel, HTML, PDF and pictures, from the window or the command line. **Ctrl+C** copies checked Smart cleanup entries.

![The treemap, with every file as a rectangle coloured by file type](Description/Intro/images/en/05-chart.png)

The window speaks English, Traditional Chinese, Simplified Chinese, Japanese and Korean, and has light, dark and high-contrast themes.

## Install

### Windows, without Python

1. Download `FileTree-<version>-windows-standalone.zip` from [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases).
2. Extract the **whole ZIP**.
3. Run `FileTree.exe` in the extracted folder. Keep the other files beside it.

There is also an MSI installer, which adds FileTree to the Start menu for all users.

### Linux and macOS, without Python

- **Linux (x86_64)**: download the AppImage from [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases), make it executable and run it.
- **macOS (Apple silicon)**: download the ZIP and extract `FileTree.app`. The app is not signed with a Developer ID or notarized by Apple, so macOS warns about it.

### With Python

Needs **Python 3.11 or newer** on Windows, macOS or Linux.

```bash
python -m pip install je_file_tree
je-file-tree
```

On Windows you can type `py -3` instead of `python`. The [guide](docs/guide.md#install-and-update) covers running from source, and the [build guide](nuitka.md) covers making your own stand-alone program.

## Get started

1. **Choose what to scan.** Click a drive, a Quick access card such as Downloads, or **Choose a folder…**. You can also drag a folder onto the window.
2. **Look at the dashboard.** One bar shows how the largest folders share the space, and the cards under it lead to what can be cleaned, duplicates, large files and problems. Click **Size** to open **Folder contents** at the scan root.
3. **Go deeper.** The folder tree is on the left and the pages are in the sidebar: **Folder contents**, **Chart**, **Search**, **Largest files** and more. Double-click a folder to open it. In **Folder contents**, use Ctrl+click or Shift+click to select multiple entries. Press Delete to review them before moving them to the Recycle Bin.

On Windows you can paste a long build folder path directly into FileTree. Use `longpath:true` to find entries that may give other programs trouble.

You can stop a scan at any time. FileTree keeps the results and marks the scan as incomplete. If a folder is unreadable, **Changes** skips uncertain totals for that folder and its parents and shows what it can confirm elsewhere.

- **Compare the current scan.** Choose **File → Compare with a saved scan…**. On **Changes**, use **Filter…** to narrow the list by path, change type or minimum size change. **Stop comparing** takes you back to the page you started from. Press **Tab** from the view buttons to move into the list. **Ctrl+C** copies the selected rows with their full folder names. Set **Growth limits…** for the whole scan or individual folders. FileTree checks them again when you rescan the same location.
- **Compare saved scans.** Press **Ctrl+K**, search for **Changes between scans** and press **Enter**. In **Compare computers**, drop two complete JSON scans or choose **Add saved scans…**, then open **Changes between scans…**. The overview holds up to 16 scans. You can disconnect the drives once the scans load. **Stop** cancels an import, recalculation or export and keeps the previous table. Use **Growth limits…** to check how much the whole scan or a folder grew and include the results in HTML. When results differ, filter the limits by status before printing.
- **Compare two folders.** Choose **File → Compare two folders…** to see the differences. You can stop checking file contents and retry or export the list.

Save reports, search results and charts under new names. FileTree protects comparison files across tabs in this window, even when you export a CSV from **Window → Notifications and capacity reports**. If FileTree can’t check a scan, let it finish loading and try again. Wait for saving to finish before closing the tab or dialog. Press **F1** for help.

![FileTree after a scan: pages in the sidebar, the folder tree next to it, and the scan dashboard with the largest folders and what can be cleaned](docs/images/main_window_en.png)

## Free up space safely

1. Use **Smart cleanup** to filter suggestions by path, risk or size. Open **Free up space** to set a goal.
2. Check entries or whole groups and review the paths, sizes, reasons and risks in list order. **Reset checks** restores the initial choices.
3. Confirm. The entries go to the Recycle Bin, or the Trash on macOS and Linux.

![The review table: every path with its risk and size, and the details of the selected entry](Description/Intro/images/en/10-review.png)

- Use **Add to review** to collect entries from several tools. You can remove rows from the queue without touching files. Media selections carry over between list and thumbnail views.
- The space comes back only **after you empty the bin**.
- **Delete** always asks first. System and program folders are asked about twice, and files that Windows manages are refused.
- After a move on Windows or Linux, **Undo** stays available for 30 seconds when the items can be restored, and under **Edit → Recent actions…** until you close FileTree.
- **Shift+Delete** skips the bin and cannot be undone. It asks every time, removes only what you approved and leaves anything that changed since the scan.
- Suggestions, schedules and background monitoring never remove anything by themselves.

## Command line

`je-file-tree-cli` scans without a window and only reads: it can export, compare and report, but never move or delete.

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --kind growth --limit 20 --csv growth.csv
je-file-tree-cli compare old.json tree.json --min-change 10M --limit 20 --csv changes.csv
je-file-tree-cli scan D:\ --json top-level.json --max-depth 1
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
je-file-tree-cli projects D:\Dev --sort generated --limit 20 --locations 10 --csv projects.csv --locations-csv paths.csv
je-file-tree-cli projects D:\Dev --sort reviewable --reviewable-only --locations 10 --locations-csv review.csv
je-file-tree-cli dev-tools C:\Users\demo --sort size --csv stores.csv
je-file-tree-cli compare before.json after.json --max-growth 1GiB --growth-budget dist=200MiB --html changes.html
```

Choose **Reviewable size** to rank projects by the size of builds eligible for review. **Eligible only** narrows the list and exported locations to candidates under the current policy.

Use `projects --locations 10` to find the largest Git and rebuildable paths in each project. `dev-tools` lists the folders used by each tool. For a build check, set `--max-growth` for the whole scan or `--growth-budget dist=200MiB` for a folder. Exit code `4` means a limit was exceeded. Choose **Growth limits… → Limit files → Save limits as…**, then reuse the file with `--growth-file growth-limits.txt`.

Filter tool storage by path and minimum size per location, then export just the matches.

Add `--ci-summary` to `projects` or `dev-tools` for a single JSON record without paths. CSV exports still include them. Use `scan --ci-summary --inventories` for both totals in one scan. Pass `--policy cleanup-policy.json` to use the same review rules as the window in project reports.

Choose **File → Export → Project and tool usage without paths** to share a printable HTML report. It keeps tool names and sizes and omits project names, paths and scan times.

Select several rows in Changes and choose **Growth limits… → Set multiple limits…** to give them a common limit. **F4** jumps to an issue.

Save an offline comparison with `compare --html changes.html` or `scan --compare old.json --changes-html changes.html`. To hide paths, saved times and search text, use `compare --shared-html changes-shared.html` or open the menu next to **Save HTML…** on the Changes page. Add `--ci-summary` to `scan` or `compare`, including the initial scan, to log one JSON summary without paths. Snapshots and CSV still include paths.

For `compare`, use `--breakdown` to count each byte once. `--kind growth --path-contains Photos` finds increases under paths containing Photos. `--limit 20` shows the 20 largest matches, and `--csv changes.csv` saves them all.
Both `scan --compare` and `compare` accept the same change filters and `--csv`. With `scan --compare old.json`, save the new scan under a different name, such as `--json today.json`. If names clash, the error before scanning lists the options involved. If a scan is replaced before FileTree opens it, check the input files and run the comparison again.

To limit which saved scans the CLI, `--open-scans` and `--open-changes` can read, set `FILETREE_SCAN_INPUT_ROOT` to the absolute path of a folder.
Add `--help` after a command for its options; the [guide](docs/guide.md#command-line) explains the output and exit codes.

Use `search --ci-summary` or `duplicates --ci-summary` for counts without file names or search text. A partial read keeps confirmed results, sets `complete` to `false` and returns `1`.

For build logs, use `search` with `--contains "BUILD FAILED" --max-matches 0` to flag any matching file. Use `--min-matches 1` to require at least one match. A complete check outside the range returns `4`.

When searching within files, select an encoding for older logs, or add `--encoding cp950` to `search --contains`. Files with a UTF-8 or UTF-16 signature keep their own encoding. Select one file to see its first matching line number. Click the line number or press Enter on that result to open Details. Enable Preview contents to see the text. Right-click a result to copy selected paths with line numbers or export all matching files and their first line numbers to CSV. In a terminal, add `--line-number --csv matches.csv`. If the first hit is outside the preview, choose **Show first match**.

To open the window on a folder, run `je-file-tree D:\Projects`. Open saved snapshots in a standalone window with `je-file-tree --open-scans old.json today.json`.
Use `je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt` to open the changes and growth checks together.
Run `je-file-tree --help` for launch examples or `je-file-tree-cli search --help` for terminal search options.
Run `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"` to open the Search tab with your filters filled in. Press Enter in the content field to search the listed files.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Choose a folder |
| F5 | Scan again |
| Esc | Stop the scan |
| Ctrl+F | Search |
| Ctrl+K | Find any command or page |
| Ctrl+T / Ctrl+W | Open / close a scan tab |
| Backspace | Open the folder above |
| Alt+Left / Alt+Right | Back / forward |
| Delete | Move the selected entries to the Recycle Bin |
| Shift+Delete | Delete the selected entries permanently |
| Ctrl+, | Settings |
| F1 | How to use |
| Ctrl+Q | Quit |

On macOS use ⌘ instead of Ctrl, and ⌘R to scan again. You can change the keys under **Options → Keyboard shortcuts…**.

## Good to know

- **Unreadable folders** are listed on their own page and are missing from the totals. On Windows, **Restart as administrator** lets FileTree read more of them, and scans NTFS drives faster.
- **Links** are listed but never followed, so nothing is counted twice.
- **Size** and **On disk** differ: files take whole clusters, compressed files take less, and files kept only online take nothing. FileTree does not download online files.
- **Results are a snapshot.** FileTree scans again only when you ask, or when you turn on **Options → Follow changes**. It can also keep the last result of a folder and read only what changed when you open it again; this is off by default.
- **Your data stays on your computer.** The only automatic connection is a daily check for a new version on PyPI, which you can turn off under **Options**.
- **If something goes wrong**, **Help → Problem report…** shows what FileTree recorded, with paths and names left out. Nothing is sent; you decide whether to share it.

## How FileTree compares

| Tool | What you can do |
|---|---|
| FileTree | Compare scans to see which folders grew. Set a target such as 30 GB and review cleanup suggestions by risk. On Windows, filter Steam and Epic games by drive. |
| WizTree | Read the NTFS master file table directly to locate large files and folders. |
| TreeSize Free | Browse folders by size and export a PDF report. Comparing usage over time requires Personal or higher. |
| WinDirStat | Explore treemaps, sunbursts and flame graphs. Compare file contents to find duplicates. |

## Learn more

- [Guide](docs/guide.md): every page, tool and setting, step by step.
- [Build guide](nuitka.md): make a stand-alone program.
- [Core API](docs/core-api.md) and [architecture](architecture.md): use FileTree from Python, or work on it.
- [Update log](docs/updates/README.md): what changed and how it was checked.

## Security and license

Please report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md). FileTree is released under the [MIT license](LICENSE).
