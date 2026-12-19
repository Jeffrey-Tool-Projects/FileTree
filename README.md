# FileTree

**Find out what's filling up your disk.**

FileTree scans a folder or drive and shows which files and folders take the most space.
Browse the results like File Explorer, with every folder and file sized, and use the chart and largest-file list to decide what to keep or clean up.

[English](README.md) | [繁體中文](README/README_zh-TW.md) | [简体中文](README/README_zh-CN.md) | [日本語](README/README_ja.md) | [한국어](README/README_ko.md)

Website: [https://jeffrey-tool-projects.github.io/FileTree/](https://jeffrey-tool-projects.github.io/FileTree/)

![FileTree: folder tree and views on the left, the open folder's contents with sizes in the middle, scan totals on the right](docs/images/main_window_en.png)

## Install

### Windows: no Python needed

1. Download `FileTree-<version>-windows-standalone.zip` from [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases).
2. Extract the **whole ZIP**.
3. Run `FileTree.exe` inside the extracted folder. Keep the other files beside it.

An MSI installer is also available for installation through Windows.

### Linux and macOS without Python

Download the Linux x86_64 AppImage or the macOS Apple silicon ZIP from [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases). Make the AppImage executable on Linux. On macOS, extract the ZIP to get `FileTree.app`. The app lacks Developer ID signing and notarization.

### Windows, macOS or Linux: with Python

Requires **Python 3.11 or newer**. pip installs the dependencies: PySide6, openpyxl, py7zr, rarfile and Pillow.

```bash
python -m pip install je_file_tree
je-file-tree
```

On Windows, you can use `py -3` instead of `python`.
For running from source or building a standalone app, see the [detailed guide](docs/guide.md) and [build guide](nuitka.md).

## Get started

1. **Choose a folder or drive**, click a Quick access card such as Downloads, or drag a folder into the window.
2. **Wait for the scan**, then browse it like File Explorer: the folder tree is on the left, the open folder's contents appear in the middle as tiles with icons, sizes and share bars (or as a details list), and the scan's totals are on the right. Double-click a folder to open it. Pick **Chart** or another view on the left; bigger chart blocks mean more space used. Every list shows its rows as cards too; the button at its top right switches to a table.
3. **Review anything you want to remove**, then right-click → **Move to Recycle Bin**. FileTree asks for confirmation, displaying filenames and paths as written.

You can stop a scan at any time; the results collected so far stay visible and are marked incomplete.
Unexpected scan failures are reported as errors; results are never marked complete after a worker fails.
If worker startup fails, already started workers finish before the error is shown.
Starting a new scan cancels pending folder-list calculations and discards their old results.

## What you can do

- Set exact folder limits in Folder budgets. Read usage and excess in your chosen size unit, with a separate observation time and clear waiting or unknown states. Open trends or budgets for the selected folder from Details. Click an over-limit or unknown count to open matching budgets.
- Save named workspace templates from the tabs captured when the manager opens. Edit a separate load preview, review live replacement counts, and load idle tabs.
- Result highlights name the largest folders and the largest files, with cleanup candidates and scan limits. A marker with its own shape and colour (blue and orange in the colour-blind palette), its label and the **Removal advice** column in Largest files and Search say whether a file is cleanable, needs a check first, is your call, or should be kept.
- **Check your drives**: View → **Physical disks…** lists each physical drive with its type, health, temperature and wear when reported, and its partition layout. It is read-only and can open the Windows disk tools.
- **Plan how to free space**: Edit → **Free up space…** asks how much you need and lists what the scan found as ranked steps, safest first. Nothing is ticked for you, and what you tick still goes through the Recycle Bin review and questions.
- **See when a drive will fill up**: Drive overview shows a free-space forecast per drive, such as about 2 GB per day and the estimated date it is full, from used-space samples FileTree records when the overview opens. Recording can be turned off there.
- **See installed programs and their size**: the **Programs** tab lists the programs and Steam/Epic games installed on Windows with their drive, per-drive filter, and the space each takes, from the scan when it holds the folder, otherwise measured in the background or as the installer reported it. Uninstalling stays with Windows.
- **Find what removed programs left behind**: the **Possible leftovers** page of the **Programs** tab (**Tools → Leftovers of removed programs**) lists folders in AppData, ProgramData and Program Files that no installed program, Steam/Epic game or Microsoft Store app matches and that nothing changed for 30 days, marking saved games and program files. Check each folder; removal asks first and uses the Recycle Bin. Windows features such as Hyper-V and WSL, and shared installer data, are never listed.
- **Inspect AI and Git space usage**: dedicated **AI** and **Git** tabs in the left sidebar list AI tool temp/caches, model stores and AI worktrees as well as Git repositories, stale/active linked worktrees and submodules, with direct links to review stale items, inspect Git history and adjust clean-up days.
- **Delete permanently, only when you say so**: Shift+Del deletes the selected entries without the Recycle Bin. If the confirmation shows a shorter list or path, expand the details to review every selected path and size. FileTree asks every time, deletes only what you approved, and leaves anything that changed since the scan; read-only entries go only if you tick that box in the question. A progress bar with a Stop button at the bottom of the window shows how far a deletion or a Recycle Bin move has got, and the window keeps responding meanwhile; you can start another removal of other entries while one runs.
- **See what's in the Recycle Bin**: **Recycle Bins…** → **Show contents…** lists each drive's deleted items with their original folder, size and deletion time; **Open the Recycle Bin** opens the system window to restore them. When a move skips entries that changed after the scan, FileTree says so and offers **Rescan and try again**.
- Save named scan presets from the welcome page or Options, then load a path and its scan choices for reuse. Opening the editor keeps other tabs scanning.
- Keep the last cleanup counts visible, with operation records, available Undo and an explicit rescan of the original folder. Undo restores even large folders and takes about a second per entry.
- Scan only when you ask: after a clean-up or another file operation, FileTree updates the results it can and offers a rescan of the changed folders instead of scanning again by itself.
- **Leave room for other programs**: a scan reads with fewer threads while other programs are using the processor and returns to its normal number when the processor is free. Turn it off in Options.
- **Low-memory mode**: Options → Low-memory mode makes new scans read at most two folders at once and skip access times, owners and the drive table, runs one duplicate, media or document search at a time and keeps fewer thumbnails. Everything is still checked before any file changes.
- **Scan NTFS drives faster**: run FileTree as administrator and scan a drive or folder on an NTFS drive, and it reads the drive's file table instead of opening every folder. Turn it off in Options.
- **Find large files and folders**: see the biggest items first, including after cleaning or rescanning a folder. Charts show their share of the space. Browsing and filtering reuse sorted rows and sort unopened subfolders only when needed.
- **Search and filter**: find files by name, type, size or last change. Sorting, units and tree filters keep visible selections. Tree filters reuse unchanged results, map each opened group once, and skip hidden archive members. Tree filters keep large selections and their gaps while retaining less cached data. Large result lists sort with one value calculation per row. Custom ranges accept exact sizes and inclusive local dates; saved searches keep those bounds. Search depth 1 includes the immediate contents of each selected folder.
- **Review clean-up suggestions**: inspect caches, temporary files, stale Git worktrees, AI tool temporary folders and duplicates before acting. Suggestions include data programs can create again: application caches (VS Code, Discord, Teams…), graphics shader caches and development tool caches, as well as stale Git worktrees, AI tool temp/caches (Claude, Codex, Gemini, Cursor…), old app logs and updater leftovers (default 3 days, configurable shorter or longer in Clean-up policy). Flagged items and the folders containing them are marked directly in the folder tree's **Removal advice** column. Large lists keep selections when changing units or language; large batches of skipped or failed entries remain available in complete, copyable tables. Keeper choices and space estimates keep your selection and view position. Grouped results open together and retain every listed file. The review table keeps selection, path, logical size and risk together; complete evidence and consequences remain scrollable and copyable.
- **See what grew**: compare scans to find folders using more space than before. Scan history adds a growth heat map of the folder's subfolders; File types shows a ring chart whose slices filter the list, and File ages a heat map of bytes changed per day. Hover for value and share, use the arrow keys, and right-click to save PNG or SVG. Click a day in the heat map to list that day's largest changed files, and colour the treemap and sunburst by size under **Colours → By size**.
- **Track a folder over time**: choose a loaded folder and a recent or custom period in Scan history. Select chart points or rows to read sizes, signed changes and unknown reasons. In the loaded-folder picker, Enter opens a folder; Use this folder confirms the current folder. It also names the largest daily increase and the fastest-growing subfolders with their likely cause and the name it rests on; Scan history settings can drop scans older than a chosen number of days, always keeping each folder's newest.
- **Save reports**: export results to CSV, JSON or Excel. Large selected-list copies prepare rows and text in batches; a newer copy in any list replaces the pending one.
- **Use your language**: switch between English, Traditional Chinese, Simplified Chinese, Japanese and Korean.
- In **Picture and video sizes**, select a group and choose **View files** to review individual files or move selected items to the Trash. Sizes default to MB. The file list marks 4K/8K, portrait or landscape, videos over an hour, high bit rates and unusually large pictures, and can show only one of them. **Export list…** writes every surveyed file, failures and their reasons included, to CSV.
- **Media details** — Filter by category, reason or extension. SVG canvases appear separately. Each hard link shows the path counted toward the total.
- Drag a dialog’s edge to resize it, or use its title bar to minimize, maximize or restore it.
- **View → Text size** follows the window by default. Choose a fixed size from 90% to 200% to keep text the same as you resize. FileTree remembers your choice.
- **Measure another computer**: scan a folder over SSH with your own keys, read-only, and compare the result.
- **Archive old folders**: pack one into a ZIP that is read back and compared before you decide about the original.
- **Compare computers**: put the folder trees exported on several computers side by side.
- **See what development tools keep**: Docker, pip, npm, Cargo and more, with their own commands to copy.
- **Find any command**: press Ctrl+K and type; choose your own shortcuts in Options. It also opens any result page, including ones the sidebar keeps hidden; commands that cannot run now say so.
- **Customize your workspace.** Reorder home sections, compare folder growth and open pending reviews. Collapse the sidebar, tree or details independently. Pin frequent commands in Ctrl+K and search settings by keyword. The sidebar starts with the overview, in sections; Standard lists the everyday pages and Ctrl+K reaches the rest.
- **Look before you remove**: Details can preview pictures, the beginning of texts and what an archive holds.
- **Find problem files**: empty files, dead links and shortcuts, paths too long and names Windows does not allow.
- **Write your own clean-up rules**: name folders or files to look for; what they find is always yours to review.
- **Find every setting in one place**: Options → Settings… (Ctrl+,) has a search box, and exports and imports your choices. Export uses the active tab’s scan settings.
- **Explorer folder menu (Windows)**: add Scan with FileTree from Options. Settings stay responsive; an active Save finishes before closing.
- **Sizes as macOS counts them**: **View → Size unit → 1 KB = 1,000 bytes** shows every size with 1,000 bytes per KB instead of Windows' 1,024.
- **When a folder last changed inside**: right-click the folder-tree header and show **Newest change inside** to see the latest change anywhere below each folder. **View → Expand all folders** (Shift+F4) opens up to 2,000 folders at once.
- **Open a file list instead of scanning**: **File → Open CSV file list…** (Shift+F3) shows a CSV exported by WizTree or FileTree, from this or another computer, as read-only results; nothing in it can be moved or deleted. Lists of a Linux or macOS drive root work too, and leftovers of removed programs are not looked for in them.
- **Small conveniences**: drag entries to Explorer to copy them; Ctrl + mouse wheel over a list changes the text size; name search ignores accents ("cafe" finds "café"); on Windows the taskbar button shows scan progress.

Applied search conditions stay above the results. Remove one condition or clear them all, and choose dates from a calendar.

Use arrow keys to select budget rows and Tab to reach the editor. Reopening search brings the name field into view.

## After your first scan

After scanning, use **Smart cleanup**, **Duplicates** or **Free up space** above the results. Smart cleanup also checks WebView2, Gradle and Homebrew caches and generated folders in Swift, Zig and web projects. Duplicates can also group documents with similar text or the same structure for review; the comparison window chains keep rules (for example resolution, then oldest) and overlays two pictures as a difference or with a slider.

### Select what to review

1. In **Smart cleanup**, filter by path or rule. **Select → Select all** checks the filtered results. Choose **Review selection** for checked items or **Review all** for every filtered suggestion, including unchecked ones.
2. In the review window, **Select all** includes manual-review items. **Deselect all** clears every check. Moving files still requires confirmation.

- The scan overview shows disk use, free space, clean-up suggestions, extra copies and problems. Adjust table spacing under View and right-click column headers to choose columns.
- Exclude a path or browser profile across scans. App storage totals follow the scan’s hard-link setting.
- Search cleanup rules, preview paths and size changes, and export your policy. New manual rules cover Teams, Battle.net, Unreal, Unity, Godot, Deno, Gradle and Android build caches. Manual rules also cover Telegram Desktop caches (only with the cache database present) and OBS logs; Resolve CacheClip and Dropbox .dropbox.cache folders are listed for information only. Suggestion filters skip chosen extensions (also inside suggested folders), entries below a size and each rule's newest entries.
- Media analysis reuses validated headers during this session. Compare files across folders or drives by content, names, size, suffix or sampled video frames. Frame sampling needs FFmpeg. Similarity is for review only.

### Background scans and reports

- Open Options → Background tasks to see every running task in one list with progress, speed, time left (shown once the speed is steady), priority and why a task waits. Pause, stop, rerun or stop all from there, and choose live, balanced, power saving, manual or paused updates.
- Live cleanup reuses unchanged folders. It rechecks affected folders for built-in rule changes and runs a full analysis when exclusions, custom rules or age thresholds require it. The previous summary stays visible while changes are batched for at least five seconds between automatic updates.
- Opt in to daily, weekly or monthly background scans. Set idle and power conditions, alerts for folder budgets or cleanup amounts, and optional local CSV reports. Scans never delete files.
- Application usage shows storage by source and folder growth between comparable saved scans from the past 24 hours.
- Options → Local scan index lets you keep media headers and hash hints, set a storage limit, or rescan the last indexed folder at startup. The previous counts remain unverified until a fresh scan.
- In the media file list, switch to Thumbnails or select one or two files to inspect and compare their technical details. Extra video properties require FFprobe. Failed files show the error as reported, also in exports; **Clear thumbnails** frees the decoded thumbnails (at most 64 MiB are kept).
- Choose 1, 7, 30 or 90 days or custom dates in App storage to rank folder growth by app. Inspect runtime versions and unmatched profiles. Check local Docker image, container, volume and build cache totals on demand.
- View → Interface mode offers Simple, Standard and Advanced layouts with separate navigation preferences. Smart cleanup remembers unchanged checks across filters. Hidden and protected rows stay out of review. Pause active analyses from Background tasks or the media dialog. The scan dashboard shows eight cards (space used, can be cleaned, duplicate copies, pictures and videos, large files, changed this month, problems, waiting for review); each opens its page or tool in one click. Previous/next page buttons and Alt+Shift+Left/Right step through visited pages, and the navigation also lists duplicates, pictures and videos, the review queue, scan history and background tasks. Background tasks, scan history, pictures and videos and the review queue open as pages of the workspace. While the pictures and videos page is open it holds the scan, so new scans and file operations wait until you close it. The review queue page lists what is waiting, removes entries from the list or clears it, and **Review and move to the Recycle Bin…** opens the usual review and confirmation.
- In Physical disks, optionally keep 90 health readings per device profile. Drive overview flags sudden growth. Hover over a forecast to see remaining days and trend consistency.
- Compare identical bytes across extensions, rotated or centre-cropped photos, audio fingerprints and folder layouts. Similarity and sharpness are review hints only.
- Combine `size:>1GB ext:mp4,mkv modified:30d` in Search, or `alloc:>1GB namelen:>100 pathlen:>=240` for space on disk and name or path length. Media, duplicate and cleanup filters need completed analyses. Copy files or move by year, month or extension after preview, then export results as CSV.
- Use View → Layouts and quick actions to save up to 12 layouts. Launch with `--portable` to keep settings and history in FileTreeData beside the executable (source builds use the package folder). Up to eight opt-in scan schedules can export HTML and CSV reports. They never delete files.
- Type a new name to save a layout, or choose an existing one to load or remove it. Confirm with OK.
- Protected paths are excluded from scheduled and CLI cleanup suggestions. Large galleries refresh individual thumbnails, and an expired scan window releases the queue.
- On repeat media analyses, FileTree loads header hints in batches and checks each file before showing its cached dimensions. Thumbnails reload when you quickly clear a filter.
- Each new scan tab opens the scan dashboard when its first results arrive. Hiding the dashboard or choosing another view takes precedence. Rescans keep your view.
- Choose Smart cleanup, Largest files, Duplicates or Picture and video sizes on Home, then select a folder. Pin frequently used folders for one-click scans.
- On the scan dashboard, select a total to open the chart, disk allocation details, largest files or root folder. Bars show each leading folder’s share of the scan.
- Home shows capacity first, then adds detected NVMe, SSD, HDD, USB, removable or network labels to drive cards.
- Use mouse Back and Forward in folders and charts. FileTree remembers tree and details visibility independently. Right-click either pane button to restore automatic layout.
- Home shows a collapsible guide and counts of scanning tabs and tabs with cleanup suggestions. In Standard mode, open More tools for less common analyses. Settings controls both sidebar and page animations.
- Select a waiting folder in the live tree to read it next. In-progress reads finish normally.
- Automatic scans adapt to drive type, CPU load and available memory. Low memory also limits automatic media reads and simultaneous background analyses. Turn this off in Options to use a fixed worker count. Stopping a scan keeps processed entries and marks interrupted folders as incomplete. A pending system call may delay stopping.
- Use **Add to review** from Smart cleanup’s selection menu, the duplicate context menu, media details or Free up space. Open the review queue above the results and check what to move. Removing entries from the queue leaves files untouched. A new scan clears the queue for that tab.
- Recent actions shows where each queued item came from, including after an undo attempt. The item CSV lists those sources in `review_sources`.
- The completion panel shows free space on the scan root’s volume immediately before and after the batch, separately from changes between scans. Moving files to Trash may free no space.
- Check each queued item’s details before moving it. FileTree warns when the system lacks Undo or the folder exceeds the entry limit. Verified items can be offered for Undo for 30 seconds; the button counts down. Entries you queued open checked (manual-review rules stay unchecked); select rows to remove them from the list. Free up space and the media page stay open after adding, and Programs → Possible leftovers can add folders too. Several entries chosen in any suggestion tool always get this review table before the question.
- Smart cleanup lists NVIDIA CUDA and CuPy compilation caches for manual review after 30 days by default. Adjust retention separately, stop GPU jobs first and allow time for recompilation. Folders with unrecognized contents are skipped.
- In Smart Cleanup or review, select a supported cache and check running apps. The timestamped name match leaves selections intact. A missing match does not mean files are idle.
- In cleanup rules, choose an app or browser cache and set its minimum age in days. Use the lowest setting, “Use rule”, to inherit the category again. Preview before saving. Disabled rules stay disabled.
- The cleanup rules table shows the last local match across scan locations for each built-in rule. Only complete Smart Cleanup analyses with reviewable items update it. Previews leave it unchanged.
- Exit Epic Games Launcher before reviewing its web cache. The cache rule matches only the Windows and macOS folders listed by Epic, leaving similarly named backups out.
- In Images and Videos, open By format to compare success rates, cache hits and cumulative check time. Open a row for individual results. Vectors count as successes. Skips and shared hard links are excluded from the rate.
- In Images and Videos, use Group by to explore direct parent folders, modification dates, video durations and codecs. Camera and capture date read photo tags on demand. Open a group to preview files or send a selection for review.
- Quick mode reads built-in video headers and reuses verified results without launching FFprobe. Full mode (default) can use FFprobe for missing dimensions. Retry unresolved files in full without rereading successful items.
- When media checks detect changes, choose Refresh changed files. FileTree relists affected folders and reopens the original survey with updated files. Reader settings carry over and selections start empty.
- Compare up to three copies. Lock the left copy as a reference and enable picture previews to zoom and scroll together. **Previous group** and **Next group** (Ctrl+PgUp/Ctrl+PgDown) step through the duplicate groups; Alt+K keeps the right copy and Alt+Q adds it to the review queue.
- Choose a preferred image format in a similar-photo group to see its highest-resolution match. The detected format alone cannot establish which photo is the original.
- Use the timeline to compare a chosen time across videos with optional FFmpeg. Keyframe search still samples up to three frames from the first 8 MiB. Slow or unsupported inputs may not display a frame.
- Use **Matching ZIP contents** to compare member paths and bytes without extracting files to disk. Empty folders and metadata are ignored. Review matches manually.
- **Similar folders** finds pairs sharing at least 80% of their combined distinct direct file names, with at least two files each. Open a pair to inspect the scanned trees and verify selected files.
- **Possible photo bursts** groups similar images from the same camera model taken up to two seconds apart. Photos without an EXIF model or original capture time are skipped. Review each group manually.
- **Export all matches (CSV)** includes results beyond the 1,000 displayed rows in scan order. Sum `counted_bytes` to match the summary without counting nested results twice.
- In Search, choose **Add filter → Combine filters…** to preview `(ext:jpg OR ext:png) AND size:>=10MB`. Each added filter applies to the previous group. Use `NOT name:"draft*"` to exclude drafts.
- Batch rename, move and copy previews show sources on the left and destinations on the right. Sorting, scrolling and selection stay in sync. Confirmation processes every eligible row. Compare the status and result columns afterward. Rename patterns also accept {n:3}, {date}, {time}, {year}, {month}, {day}, {parent}, {width}, {height}, {camera}, {taken}, {artist} and {title}, plus a regex find with literal replacement; moves can group files by type (Pictures, Videos, Documents, Installers, Archives, Other). {album} is available too. **Organize with rules…** edits ordered rules (types, extensions, size, age, destination, grouping), saves templates and previews every move before you confirm.
- After confirming a batch rename, move or copy, use **Pause** to finish the current pair and its checks before starting another. **Resume** rechecks the next pair. **Stop** also works while queued or paused. Completed changes remain in place.
- Hover over a drive’s forecast to compare used space over 1, 7 and 30 days. Each comparison shows the actual interval or explains why a reading is missing. Refreshing uses current space even between saved readings.
- In Folder changes, pick an app ranked by net change to see the increases and decreases behind its total. The ranking covers changed, visible folders with an unambiguous current owner. The root total also includes vanished folders.
- Physical disks shows rated endurance remaining when an SSD reports wear. Enable health history to compare OS write counters between readings. A counter decrease is flagged and missing readings remain unavailable.
- In the drive overview, select a drive, set its free space threshold (1–50%) and apply it. Preview the required space and shortfall before saving. Global restores the shared threshold. Home uses the same limits. Tray notifications require background monitoring.
- Background monitoring can export schedules to JSON, including paths and schedule-specific rules. Review all roots and conditions before replacing the draft. Saving the main dialog applies the schedules and shared free-space threshold. Monitoring, login startup and notification history keep their local settings.
- In Background monitoring, turn on mount notifications to hear about volumes that appear after the first check. This local preference stays out of schedule exports. After each scheduled scan it also reports a temporary folder that grew unusually large and space taken again soon after a clean-up.
- Set a high, normal or low priority for each schedule. Ready schedules of equal priority take turns. Import previews show the priority before you replace the draft.
- Apply a general, gaming, development, media or advanced preset to edit frequency, priority and report columns. CSV and HTML export remains a separate choice.
- When you scroll the media gallery, offscreen thumbnails drop out of the queue. Reading resumes on visible items when scrolling stops.
- Smart Cleanup keeps groups collapsed across filtering and follow-changes updates, even while another tab is open. When a focused file stays inside a closed group, focus returns to its heading and unchanged checks are retained.
- Open **Recent actions** to see UTC monthly and batch totals, free space before and after a move, and CSV export options. Eligible failed moves can be reviewed again.

[Eight-phase report and verification results (Traditional Chinese)](docs/expansion-2026-12-15-zh-TW.md)

## Command line

The package also installs `je-file-tree-cli` for scans without the window. It has a `scan` command (export folders, largest files or a JSON tree, and compare with an earlier JSON) and the reports `search`, `duplicates`, `cleanup` and `budget`. Each takes the folder to scan and options such as `--workers`, `--limit`, `--exclude`, `--also`, `--no-hidden` and `--count-hard-links`. Export filenames may contain `%d` (date) and `%t` (time), such as `folders_%d_%t.csv`. `scan` can also save the treemap as a PNG (`--treemap map.png`), the space per file type (`--file-types types.csv`), limit folder depth (`--max-depth 2`) and order rows (`--sort size|allocated|modified|name`).

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --limit 20
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
```

`python -m je_file_tree.cli` runs the same commands, and `python -m je_file_tree [folder]` opens the window. Run `je-file-tree-cli <command> --help` for every option; the [detailed guide](docs/guide.md) explains them.

## How FileTree compares

| Tool | What you can do |
|---|---|
| FileTree | Compare scans to see which folders grew. Set a target such as 30 GB and review cleanup suggestions by risk. On Windows, filter Steam and Epic games by drive. |
| WizTree | Read the NTFS master file table directly to locate large files and folders. |
| TreeSize Free | Browse folders by size and export a PDF report. Comparing usage over time requires Personal or higher. |
| WinDirStat | Explore treemaps, sunbursts and flame graphs. Compare file contents to find duplicates. |

## Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Choose a folder |
| Shift+F3 | Open a CSV file list |
| F5 | Rescan |
| Ctrl+F5 | Rescan the selected folder |
| F2 | Rename the selected entries |
| Shift+F4 / F4 | Expand / collapse all folders in the folder tree |
| Esc | Stop the scan |
| Ctrl+F | Search |
| Backspace | Open the folder above |
| Alt+Left / Alt+Right | Back / Forward in the folder contents |
| Delete | Move selected items to the Recycle Bin |
| Ctrl++ / Ctrl+- | Larger / smaller text |
| Ctrl+0 | Text at the system size |
| Ctrl+, | Settings |
| Ctrl+K | Find a command |
| F1 | Open help |
| Ctrl+Q | Quit |

On macOS, use ⌘ instead of Ctrl; use ⌘R to rescan.

## Things to know

- Moving files to the Recycle Bin or Trash **does not free disk space until you empty it**.
- Clean-up suggestions need your review. Background monitoring is off by default and does not clean up automatically.
- Folders that cannot be read appear under **Problems**; their contents are missing from the totals.
- Scans do not follow symbolic links or junctions. File size and space used on disk can differ.
- On Windows, FileTree normally reads folders with its fast native reader. If a scan had to use the slower Python reader, a notice at the top right of the results says why (for example, the reader was built for another Python version).
- Closing the last tab leaves FileTree open on an empty start page. To quit with the last tab instead, turn on **Options → Close FileTree with its last tab**.
- FileTree does not ask for administrator rights at startup unless you turn on Options → Ask for administrator rights at start; folders it cannot read offer Restart as administrator. A restart requested from the window waits in the background; complete or dismiss the Windows prompt to finish. Restart reopens scan tabs in order and rescans their folder lists with each tab’s current scan choices.
- Advanced actions such as emptying Trash or linking duplicate copies have separate confirmations and consequences; read the [detailed guide](docs/guide.md) first.

## Project layout

| Path | What it holds |
|---|---|
| `je_file_tree/core/` | Scanning, search, clean-up rules, comparisons and other logic without Qt |
| `je_file_tree/gui/` | The PySide6 window, dialogs and views |
| `je_file_tree/cli.py`, `cli_reports.py` | The `je-file-tree-cli` command |
| `je_file_tree/_native.cpp` | Source of the native folder reader used on Windows |
| `start_file_tree.py` | Starts the window from a source copy; also the file Nuitka compiles |
| `test/` | pytest suite |
| `tools/` | Build, packaging, version and site scripts |
| `docs/`, `README/` | Guides, update log and translated READMEs |
| `site/` | Source of the project website |

## Learn more

- [Detailed usage and technical notes](docs/guide.md): all features, command-line examples, settings and limitations.
- [Build guide](nuitka.md): create a standalone app with Nuitka.
- [Core API](docs/core-api.md) and [architecture](architecture.md): integrate with or develop FileTree.
- [Update log](docs/updates/README.md): changes and validation records.

## Security

Report vulnerabilities privately. The policy, supported versions, and operator notes are in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE).
