# FileTree guide

FileTree is a disk space analyzer for engineers. This guide covers project scans, comparisons, cleanup reviews, scheduled reports and the command line.
For a short introduction, see the [README](../README.md).

[English](guide.md) | [繁體中文](guide_zh-TW.md) | [简体中文](guide_zh-CN.md) | [日本語](guide_ja.md) | [한국어](guide_ko.md)

**In a hurry?** The [introduction video](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_en.mp4) goes through the main pages in 73 seconds. It has captions and no sound; GitHub offers it as a download. The pictures below come from the same made-up folder.

[The illustrated guide in Traditional Chinese](https://jeffrey-tool-projects.github.io/FileTree/guide/) walks through a development machine step by step. Its 03:54, 04:06 and 07:06 links play project details, pip filtering and report export. **暫停並回到圖解** pauses playback and returns to the link you chose. The [100-step PDF](../Description/Promo/FileTree_100_Steps_zh-TW.pdf) covers every feature.

**Contents**

- [Install and update](#install-and-update)
- [Your first scan](#your-first-scan)
- [Find your way around the window](#find-your-way-around-the-window)
- [Read the results](#read-the-results)
- [Search](#search)
- [Free up space](#free-up-space)
- [Duplicates and similar files](#duplicates-and-similar-files)
- [Pictures and videos](#pictures-and-videos)
- [Rename, move, copy and archive](#rename-move-copy-and-archive)
- [See what changed](#see-what-changed)
- [Scan in the background](#scan-in-the-background)
- [Drives, programs and other tools](#drives-programs-and-other-tools)
- [Exports and reports](#exports-and-reports)
- [Settings](#settings)
- [Command line](#command-line)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [What the numbers mean](#what-the-numbers-mean)
- [Privacy and stored data](#privacy-and-stored-data)
- [Troubleshooting](#troubleshooting)
- [More documents](#more-documents)

## Install and update

Everything except the Python packages is on the [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) page.

| System | What to get | How to start it |
|---|---|---|
| Windows (64-bit) | `FileTree-<version>-windows-standalone.zip` | Extract the whole ZIP and run `FileTree.exe`. Keep the other files beside it, and move the folder as a whole. |
| Windows (64-bit) | The MSI installer | Installs for all users under Program Files, adds a Start menu entry, and can be upgraded or removed in Windows settings. Needs administrator approval. |
| Linux (x86_64) | The AppImage | Make it executable and run it. |
| macOS (Apple silicon) | The macOS ZIP | Extract `FileTree.app` and open it. It has no Developer ID signature or notarization, so macOS warns about it. |
| Any, with Python 3.11 or newer | `je_file_tree` from PyPI | See below. |

With Python:

```bash
python -m pip install je_file_tree
je-file-tree
```

From a copy of the source:

```bash
git clone https://github.com/Jeffrey-Tool-Projects/FileTree.git
cd FileTree
python -m pip install -r requirements.txt
python start_file_tree.py
```

**The fast folder reader.** On Windows, FileTree reads folders with a small native module that is several times faster than Python. The released programs and the PyPI package for 64-bit Windows include it. In a source copy, build it with a C++ compiler:

```bash
python -m pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

The last command tells you whether it is in use. Without it, scans give the same results, only slower.

**Updates.** Once a day FileTree asks PyPI whether there is a newer version and, if so, shows a link in the status bar. It never downloads or installs anything. Turn this off under **Options → Check for updates daily**.

**Portable use.** Start FileTree with `--portable` to keep settings and history in a `FileTreeData` folder beside the program.

## Your first scan

Pick a place to scan in any of these ways:

- click a drive, a **Quick access** folder or a recently scanned folder on the home page;
- click **Choose a folder…** (Ctrl+O), or drag a folder onto the window;
- type or paste a path at the top and press Enter. Network paths such as `\\server\share` work too;
- choose **File → Scan several folders…**, or **Scan all drives** on the home page, to see several places as one result;
- start FileTree with a folder: `je-file-tree D:\Projects`.

**Long paths on Windows.** Paste an absolute path into the top bar or pass it to `scan`. You can scan deep build trees, preview files, search text and check for duplicates without changing Windows settings. FileTree keeps the usual paths in filters, results and exports. Use `longpath:true` to find paths that reach 260 UTF-16 units, including the drive and separators. Some characters, such as emoji, count twice. File Explorer, other programs and file operations may still have length limits.

![The home page: common tasks, drives with their free space, and Quick access folders](../Description/Intro/images/en/01-home.png)

**While it scans**, the tree fills in with the biggest folders first. **Pause** and **Resume** hold the scan, and **Stop** (Esc) ends it and keeps what was read, marked as incomplete. Select a waiting folder in the tree to have it read next. If you click a command that needs the finished scan, a pop-up and the status bar explain why it has to wait. You can keep browsing while the message is open.

![A scan in progress: the folders found so far, with their sizes still growing](../Description/Intro/images/en/02-scan.png)

**When it finishes**, the scan dashboard opens. The result is a snapshot: FileTree does not scan again until you press **Rescan** (F5), rescan one folder (Ctrl+F5), or turn on [Follow changes](#see-what-changed). After you move or delete something, the numbers are updated without a new scan where possible, and **Rescan changed folders** is offered for the rest. On the dashboard, click **Size** to open **Folder contents** at the scan root.

![The scan dashboard: totals, one bar with the largest folders, and cards for what to look at next](../Description/Intro/images/en/03-overview.png)

**Several scans at once.** Ctrl+T opens a new scan tab and Ctrl+W closes one; up to 16 tabs can be open. Closing the last tab leaves an empty start page unless you turn on **Options → Close FileTree with its last tab**.

**Open the last result at once.** Turn on **Options → Kept results and scan index… → Keep the last result of a folder and open it at once**. A folder you open again then shows its last result, and only what changed since is read again. This needs a local NTFS drive and Windows' own record of changes, which on a busy drive reaches back only some hours. Otherwise the earlier result is shown with its date while the folder is scanned, or, when a scan takes less than 10 seconds, the folder is simply scanned. Rescan (F5) always reads everything. Changes made while the drive was used by another system are found only by a rescan.

**Administrator rights (Windows).** FileTree starts without asking for them. Folders it could not read are listed under **Unreadable**, where **Restart as administrator** starts it again with more access and brings back your tabs. As administrator it can also read an NTFS drive's file table in one pass, which is much faster on large drives. To be asked at every start, turn on **Options → Ask for administrator rights at start**.

**Other sources**

- **File → Open CSV file list…** (Shift+F3) shows a list exported by WizTree or FileTree instead of scanning. It is read-only: nothing in it can be moved or deleted.
- **File → Scan a remote folder (SSH)…** measures a folder on another computer with your own OpenSSH setup. It uses keys or an agent only, needs a known host key, runs no command there and opens no file. Save the result as JSON to compare it.

## Find your way around the window

| Part | What it is for |
|---|---|
| Title row | The folder's name and the state of the scan, then the tools you use most: **Smart cleanup**, **Free up space**, **Picture and video sizes**, **Check for problem files** and **More tools**. |
| Sidebar | The pages of the result, grouped as Browse, Analyse, Clean up and Tools. **More pages** holds the ones it does not show; right-click a page to show, hide or pin it. |
| Folder tree | Every folder with its size, largest first. |
| Page | The page you chose, in the middle. |
| Details | More about the selected entry, the scan's highlights and capacity. The two buttons at the right of the title row show or hide the tree and this pane. |

In a narrow window the sidebar becomes a list at the top, and the tree and details fold away until there is room again.

**The pages**

| Page | What it shows |
|---|---|
| Scan dashboard | Totals, one bar with the largest folders, and cards that lead to what can be cleaned, duplicates, media, large files, recent changes, problems and the review queue. |
| Folder contents | The open folder, like File Explorer. |
| Chart | The folder as a treemap, bars, a sunburst or a tree. |
| Search | Files and folders anywhere in the scan. |
| Largest files | The 1,000 largest files. |
| File types | Space per extension and kind. |
| Age | Space by when files last changed. |
| Changes | What grew or shrank since a saved scan. |
| Unreadable | Folders that could not be read, and why. |
| Users | Space per file owner. |
| Clean up, Duplicates, Review queue | See [Free up space](#free-up-space). |
| Programs, AI, Git | Installed programs, AI tool data and Git repositories in the scan. |
| Picture and video sizes, Scan history, Background tasks | The larger tools, opened as pages. |

**Find anything with Ctrl+K.** Type part of a command or page name and press Enter. You can pin the commands you use often.

**Interface mode.** **View → Interface mode** offers Simple, Standard and Advanced. Standard shows the everyday pages; Advanced shows all of them. **View → Layouts and quick actions** saves up to 12 arrangements of your own.

**Appearance.** Under **View** you can choose the theme (System, Light, Dark or High contrast), an accent colour, chart colours for colour-blind viewers, the text size (90% to 200%, or following the window), the table spacing, the size unit and the language.

![The scan dashboard in the dark theme](../Description/Intro/images/en/12-dark.png)

**Tables and cards.** Most lists can be shown either way with the two buttons at their top right, and remember your choice. Right-click a table's header to choose its columns. Ctrl+C copies the selected rows with their headings. In lists such as **Changes** and **Search**, press **Tab** from the view switch to enter the list. In **Tiles**, **Shift+Tab** returns to the switch. Moving focus leaves the selected row unchanged.

## Read the results

### Folder tree

Click a column title to sort. **On disk** is the space really taken, and **% of parent** is the share of the folder above. Right-click the header for more columns, such as **Newest change inside** or **% of drive**. A folder with more than 2,000 entries shows them in steps: open its last row for more. The box above the tree filters the folders that are already open; use [Search](#search) to look everywhere.

ZIP, 7z and RAR files can be opened in the tree to see what they hold. Nothing is extracted, and these rows are not counted. RAR needs `unrar` or `bsdtar`.

### Folder contents

Shows the open folder as **Tiles** or **Details**. Double-click or press Enter to open a folder, Backspace to go up, and Alt+Left or Alt+Right to go back and forward. You can drag entries to File Explorer or Finder to copy them there.

Ctrl+click to select individual files or folders. Shift+click to select a range. Switching between **Tiles** and **Details** keeps your selection. Click the recycle bin icon beside the path or press Delete. The number next to the icon shows how many entries you selected. Review the selection before you confirm.

![Folder contents as tiles: each folder with its size and share, details on the right](../Description/Intro/images/en/04-contents.png)

### Chart

| View | Good for |
|---|---|
| Treemap | Spotting big files: every file is a rectangle, sized by the space it takes. |
| Bars | Exact comparison of the entries of one folder. |
| Sunburst | The whole hierarchy: the folder in the centre, deeper levels in rings around it. |
| Tree | Following branches as cards you can expand. Ctrl+wheel zooms. |

Click an entry to select it in the folder tree, double-click a folder to go into it, and use **Up** or the path to go back. **Colours** paints the treemap and sunburst by file type, folder, size, age, or change since a compared scan.

![The treemap, with every file as a rectangle coloured by file type](../Description/Intro/images/en/05-chart.png)

### Largest files, file types and age

These pages cover the whole scan. Turn on **Selected folder only** to limit them to the folder selected in the tree. Double-click a file type or an age to list its largest files and the folders that hold them. The age page has a heat map of bytes changed per day; click a day to list its files.

![The largest files, each with its size, removal advice and folder](../Description/Intro/images/en/06-largest.png)

### Users

Shows space per file owner. On Windows, owners are only known if you turned on **Options → Capture Windows file owners** before the scan.

### Details

Shows the selected entry's sizes, dates and contents by type and age. **Preview contents** shows a picture, the start of a text file or the contents of an archive.

To inspect a search result, select the file and turn on **Preview contents**. For files without a signature the preview starts in UTF-8, or in the encoding you selected for that content search. Switching encoding in the preview checks the file again and affects only that selection. A UTF-8 or UTF-16 signature takes priority.

The preview highlights the first match on each matching line. Use the arrows to move between these lines. The regular preview reads up to 64 KiB and displays up to 400 lines of 2,000 characters each.

If the first match is outside this preview, choose **Show first match**. FileTree checks the file again and reads up to 16 MiB using the search encoding. The excerpt can include up to two lines on either side. Line numbers refer to the original file. The counter covers matching lines in the excerpt. Choose **Back to start** to see the beginning of the file.

![Search results for a name, with the conditions above and the largest matches first](../Description/Intro/images/en/07-search.png)

## Search

Press Ctrl+F and type part of a name, or a pattern. Search always covers the whole scan.

| Type | To find |
|---|---|
| `backup` | Names that contain "backup". Case and accents do not matter. |
| `*.iso;*.zip` | Names that match either pattern in full. |
| `size:>1GB ext:mp4,mkv` | Videos over 1 GB. |
| `modified:30d` | Files changed in the last 30 days. |
| `alloc:>1GB` | Entries that take more than 1 GB on disk. |
| `width:>=3840 duration:>60m` | 4K videos longer than an hour, after the media page has read them. |
| `duplicate:true`, `cleanup:low`, `cache:true` | Entries found by a finished duplicate or clean-up search. |
| `empty:true`, `longpath:true`, `namelen:>100`, `pathlen:>=240` | Empty folders, and long names or paths. |
| `(ext:jpg OR ext:png) AND NOT name:"draft*"` | Combined conditions. **Add filter → Combine filters…** builds them for you. |

**Edit conditions** opens boxes for size, date, type and kind. **Custom ranges…** adds exact sizes and dates, a regular expression, names to leave out, an owner and folder depth. Active conditions are listed above the results, and each can be removed on its own.

**Search inside files** looks for a text in the files the search found: type it below the conditions and press Enter. The list then keeps only the files that contain it; **Show all matches** brings the others back. Upper and lower case are the same. At most the first 16 MB of each file are read. Files that are not text and files kept only online are left out, so nothing is downloaded, and a line above the list says how many were left out and why. Folders among the matches are not opened: search for `*` to include every file.

**Save…** keeps a search under a name. The list shows the 1,000 largest matches; **Export all matches (CSV)…** writes all of them.

## Free up space

Nothing on these pages is removed until you review it and confirm.

### Removal advice

The **Removal advice** column in the tree, Largest files and Search answers whether an entry can go:

| Advice | Meaning |
|---|---|
| Cleanable | A lower-risk suggestion that programs can create again. |
| Check first | A suggestion that needs your judgement. |
| Your call | No rule covers it. |
| Keep | Part of the system, an installed program or its settings. |
| OS-managed | Windows manages it. FileTree never moves it. |

### Smart cleanup

**Smart cleanup** groups suggestions by rule and explains the risk and consequences. Combine a path or rule name with a risk level and a minimum size. The size filter applies to each entry, including entries exactly at 1, 10 or 100 MiB or 1 GiB. The summary shows the number of matches and their total logical size. Moving them to the bin does not immediately free that space. The filters wrap on narrow screens and move back together when you widen the window.

Choose **Review selection…** for checked matches or **Review all…** for every match. **Reset filters** clears the search, risk and size filters in one step. It keeps your sort order and leaves your clean-up policy unchanged.

Filters keep your checks. Only matching entries go to review or the review queue, even in groups too long to fit on screen. Clear the filters to see the other checks again.

Long groups load more entries as you scroll. If you check a whole group, the selection count and size already include the matches below the last loaded row. You can open review straight away. Smart cleanup sends checked entries to review in the order shown. New entries join the end of the review queue in that same order.

In the list, **Ctrl+A** (**⌘A** on macOS) checks every match, including entries in collapsed groups. It leaves review to you. In the search box the shortcut selects the text.

Use **Ctrl+C** (**⌘C** on macOS) to copy the checked matches with column headings. **Current list (CSV)…** saves every match in the current order, with group headings. Neither action requires scrolling to the end.

![Clean-up suggestions in groups, each with its size and reason](../Description/Intro/images/en/09-cleanup.png)

| Suggestion | Left alone for | Risk |
|---|---|---|
| Browser, application, thumbnail and graphics shader caches | 7 days | Lower |
| Temporary files, build output, empty folders | 7 days | Check first |
| AI tool caches, stale Git worktrees, old logs and updater leftovers | 3 days | Check first |
| Package, development tool, compiler, game engine and chat caches; offline web content; crash dumps | 30 days | Check first |
| Installers in Downloads | 90 days | Check first |

"Left alone for" is how long an entry must be unchanged before it is suggested. Entries marked *Check first* always start unticked. Protected folders, folders that were only partly read, and stores that hold more than a cache are never suggested. Close the program that owns a cache before you remove it; **Check running apps** in the review looks for it by name.

From the same page you can:

- **defer** a selection until the next analysis, or **always exclude** a path or browser profile;
- open **App storage…** to see space per application, including backups and mail that you should manage in their own apps;
- open **Clean-up policy…** to change the rules, as described under [Clean-up policy](#clean-up-policy).

### Free up space planner

**Free up space** lists lower-risk steps first. Choose 1, 5, 10 or 50 GB, enter a custom amount, or set the percentage of the drive you want to keep free. For a percentage, the planner uses the capacity and free space reported by the scan. Large files outside the cleanup rules appear separately for you to judge.

As you check entries, the planner updates the selected count, estimated size and gap to the goal. You can change the goal without losing your checks, collapsed groups or place in the list. Choose **Review and move to Recycle Bin…** to check the paths before confirming. If your chosen unit would round a positive amount to zero, the planner shows it in a smaller unit.

### Review queue

Use **Add to review** in a list or tool to collect entries from the current scan. In **Review queue**, highlight one or more rows and choose **Remove selected from the list** to leave them out. **Clear review queue** removes every row. Both actions leave the files in place. Starting a new scan clears the queue.

In **Free up space** and **Picture and video sizes**, check the result after you add entries. You can see how many were new, already in the queue or unable to join. Entries that could not be added stay selected so you can check them or try again.

The review table shows each path, size, rule, reason, risk and consequence. Only checked entries go to confirmation. **Deselect all** lets you start with an empty selection. If you see **Reset checks**, it restores the checks the remaining entries had when the review opened.

To remove entries from the queue, highlight the rows and choose **Remove selected rows from list**. The files stay where they are. Check the paths and sizes of the entries you want to move, then choose **Continue to confirmation**.

![The review table: every path with its risk and size, and the details of the selected entry](../Description/Intro/images/en/10-review.png)

### Move to the Recycle Bin

Press Delete, or right-click and choose **Move to Recycle Bin**. FileTree then:

1. asks first, naming the entries and their size, and asks a second time for system and program folders;
2. compares every entry with the scan and leaves out anything that changed, saying so and offering **Rescan and try again**;
3. moves the rest while you keep working. A progress bar with **Stop** is at the bottom of the window.

![The question before moving six entries to the Recycle Bin, with their names and sizes](../Description/Intro/images/en/11-question.png)

Space comes back only when the bin is emptied. If a move fails, FileTree names programs that have the file open where the system can tell.

**Undo** appears for 30 seconds on Windows and Linux when the items can be restored to where they were. It never overwrites anything. **Edit → Recent actions…** lists what was moved, skipped or failed, with the reasons, and exports it as CSV. Until you close FileTree, you can also put items back from there: select one and choose **Undo this move**, or undo the whole move.

### Delete permanently

Shift+Delete removes the selected entries without the Recycle Bin. **This cannot be undone.**

- FileTree asks every time. No setting skips the question, and its default answer is No.
- Only what you approved is removed. Entries that changed since the scan stay, and so do files that arrived in a folder later.
- Links are removed as links; what they point to is not touched.
- Entries that Windows manages are refused. Read-only entries go only if you tick **Also delete read-only entries**.
- It is never offered from clean-up or duplicate suggestions.

### Empty the Recycle Bin

**View → Recycle Bins…** shows what each drive's bin holds. **Show contents…** lists the items with their original folder. Select some and choose **Put back…** to return them to where they were deleted from, up to 100 at a time. FileTree names every item first and starts only when you confirm. It never overwrites what is there now, and it tells you which items cannot go back and why, for example because the original folder is gone. **Open the Recycle Bin** opens the system's window for those. On macOS, only the system's window can restore items. Emptying asks twice and names the drive, size and item count. On macOS, emptying goes through Finder and covers all mounted drives.

## Duplicates and similar files

Open **Duplicates**, choose a kind and the smallest size to compare, and start the search. Identical files are compared by content, never by name alone.

![Two groups of identical files, with the kept copy ticked](../Description/Intro/images/en/08-duplicates.png)

To remove extra copies:

1. In each group, select the file to keep and choose **Keep selected copy**. FileTree does not choose for you, though it can suggest one, such as the earliest or the one with the highest resolution.
2. Choose **Select extra copies**. Only groups with a kept copy that pass the checks are selected.
3. Press Delete. Every copy is read and compared again before anything moves.

**Compare copies…** shows up to three copies side by side, with previews that zoom together and an overlay for pictures.

**Link the extra copies…** replaces extra copies with hard links to the kept file. The names stay, but they share one content from then on: a change through one name changes them all. The old copies are not kept in the bin.

The other kinds find candidates, not proof. Always look before you decide:

| Kind | Finds |
|---|---|
| Similar photos; Cropped or rotated photos; Possible photo bursts | Pictures that look alike, or were taken within two seconds of each other. |
| Similar audio and video; Audio fingerprints; Video keyframes | Recordings with the same length and title, or similar sound or pictures. Fingerprints and keyframes need FFmpeg. |
| Similar text documents; Similar document structure | Documents with nearly the same text or layout. |
| Same bytes, different extensions; Same name; Same size; Similar names | Files that agree in one property. |
| Identical folders; Similar folders; Same folder layout | Folders with the same or mostly the same contents. |
| Matching ZIP contents | ZIP files whose members are the same. |

**Search scope…** limits a search to different folders, different drives or two folders you choose.

## Pictures and videos

**Picture and video sizes** groups media files by resolution, format, folder, date, duration, codec or camera. Choose **Read pictures and videos** to start. While this page is open it holds the scan, so new scans and file operations wait; **Close this page** releases it.

- Double-click a group, or choose **View files**, to see its files as a list or as thumbnails. Notes mark 4K and 8K, portrait, very long, high bit rate and unusually large files. Switching between these views keeps your selection. **Add to review** uses the same selected files in either view.
- Select two files to compare their technical details.
- **Media details** explains files that could not be read; **Retry failed and unknown files** tries them again.
- **Export list…** writes every file to CSV, including the failures.

FileTree reads the common formats itself. **Full** mode can also use FFprobe, if it is installed and on PATH, for formats such as WMV, FLV and MPEG. **Quick** mode does without it.

## Rename, move, copy and archive

Right-click the selected entries. Every one of these tools shows a table with the source and destination of each entry first, and changes nothing until you confirm. An existing file is never overwritten: choose whether to skip it or add a number.

| Command | What it does |
|---|---|
| Move to folder… | Moves within the same drive, optionally into subfolders by year, month, extension or type. |
| Rename… | Renames by a pattern, or by finding text with a regular expression. |
| Organize with rules… | Sorts files into folders by ordered rules (type, extension, size, age). Rules can be saved as templates. |
| Copy to folder… | Copies and then compares the copy with the original. |
| Move to another drive… | Copies, verifies, and only then offers to move the originals to the Recycle Bin. It can leave a link at the old place. |
| Archive to ZIP… | Packs one folder, reads the ZIP back and compares it before you decide about the original. |
| NTFS compression… | Compresses or uncompresses the listed files of a folder on a local NTFS drive (Windows). |

Rename patterns take `{name}`, `{stem}`, `{ext}`, `{n}` or `{n:3}`, `{date}`, `{time}`, `{year}`, `{month}`, `{day}` and `{parent}`, and for media `{width}`, `{height}`, `{camera}`, `{taken}`, `{artist}`, `{title}` and `{album}`.

**Pause** finishes the current file first. **Stop** keeps what is already done.

## See what changed

- **Scan history.** Complete scans are kept on your computer, up to 1 GB in all. **File → Scan history…** draws a folder's size over time, names the largest daily increase and the fastest-growing subfolders, and compares any earlier scan with the current one. Change the limit, or turn history off, under **Options → Scan history settings…**.
- **Compare with a saved scan.** Save the folder tree with **File → Export → Folder tree (JSON)…**. Later, choose **File → Compare with a saved scan…**. The **Changes** page opens while FileTree reads the file. You can keep working on another page or choose **Stop comparing**. FileTree checks for cancellation as it reads the folder records, even in large JSON files. When the comparison finishes, return to **Changes** to see which folders grew, shrank, appeared or disappeared. You can then export the current list to CSV.
  - On **Changes**, select a folder and switch between **Tiles** and **Details**. Both views keep the same order and selection, even when you sort a long list. **Ctrl+C** copies the selected row with its column headings. Exporting the current list saves all rows in display order.
  - In both comparison tables, the folder column takes the space left by the size columns. Long paths show the end first. Hover over a path to see it in full. Copying a row or exporting the list keeps the full path.
  - If the summary wraps onto several lines, scroll down on **Changes** to reach the list. The list has its own scrollbar. You can read a full tile or table row even with larger text.
  - Use **↑** and **↓** to move between rows. **Tab** moves to the next control outside the table and **Shift+Tab** to the previous one. The selected row stays selected. This also works in **Compare computers** and **Changes between scans**.
  - You can open another scan from **Changes**. If it fails to load, the previous comparison stays visible. **Stop comparing** returns you to the page where you started, even after several comparisons. If you have switched to another page, you stay there.
  - Choose **Filter…** on **Changes**. For example, enter `Photos/`, choose **Size increased**, set the minimum to `1.5` **MiB** and choose **Apply**. Paths ignore case. Use `/` between folders. The counter shows matches and the total number of confirmed changes. Choose **×** to clear the filters.
  - On **Changes**, choose **Growth limits…**. Enter `1GiB` for the whole scan and `dist=200MiB` on the next line for the `dist` folder. Apply the limits to include the checks in both HTML reports. Filtering the list does not change the calculations. A folder missing from both scans or a path with incomplete coverage gives an unknown result. Rescanning the same location checks the limits again. Changing the baseline or location, or ending the comparison, clears them.
  - Select **Depth** to compare just the root (`0`), its immediate folders (`1`) or more levels. Choose **Count each byte once** to exclude each compared subfolder from its parent. The deepest level still includes all its contents. The summary shows the effective depth when the saved scan is shallower. **×** restores the default depth and counting method as well as clearing list filters.
  - Share a comparison with **Save HTML…** on **Changes** or in the two-scan dialog. The page includes the total number of matches and the 1,000 largest changes by absolute size. Folder totals reflect the selected depth and counting method. Path and size filters affect only the listed changes. For every matching row, export the list as CSV.
  - The current list export includes only the visible matches. The summary and charts still cover the whole comparison. This tab reuses the filters when you scan again. **Stop comparing** clears them.
  - Choose a different file when exporting scan results. FileTree checks **Changes** in every tab of this window, including scans you selected from history and replacements still loading. Once a scan has loaded, you can disconnect its drive and save elsewhere. Once no tab uses a scan, you can reuse its name for new exports. Exports already requested still protect the original.
  - If FileTree can’t check a scan that is still loading, saving stops even if the destination has a different name. Wait for the scan to finish loading or choose **Stop comparing** in the tab that opened it. Then save again.
- **Compare two folders.** **File → Compare two folders…** lists what differs between two folders and can verify selected files by content. It changes nothing.
  - Select the files you want to check and choose **Verify selected contents**. If a CSV is still saving, verification waits. You can press **Stop** while it waits. When the export finishes, the list is still there and you can verify again or save another CSV.
- **Compare computers.** Choose **File → Compare computers…** to see up to 16 saved scans side by side. At the selected depth, the table shows up to 1,000 folders, ranked by each folder’s largest known size across scans. The status line gives the full count. CSV and HTML include the rows shown. Choose a separate file for the report. FileTree rejects a destination that points to any loaded scan, even if you changed its label.
  - `je-file-tree --open-scans old.json today.json` opens this window directly. From the project root, use `python -m je_file_tree --open-scans old.json today.json`. Supply 1 to 16 local JSON paths in the order you want. The viewer skips the startup scan, administrator prompt and background services. An unreadable snapshot is listed with its error, and the others remain available. If `FILETREE_SCAN_INPUT_ROOT` is set, a snapshot named in the command that lies outside that folder is listed with an error too and is not read. To save a copy with numbered folders, open **Changes between scans…**, focus **Save HTML…** and press **↓**.
  - To go straight to **Changes between scans**, run `je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt`. Use two complete local snapshots in order. Omit `--growth-file growth-limits.txt` to compare without limits. The direct comparison checks both files and the optional limits file against `FILETREE_SCAN_INPUT_ROOT` when set. An invalid rule stops the import and reports its line. Swapping the scans reverses the growth checks. Use `je-file-tree-cli compare` to check the exit code in CI.
  - Before your first scan, press **Ctrl+K**, search for **Changes between scans** or **Compare computers JSON**, then press **Enter**. **F1** shows the menu paths and the steps for comparing scans.
  - Drop one or more local `.json` files into **Compare computers**, or select them with **Add saved scans…**. FileTree reads the files in place. If you include a web link or a file of another type, the entire drop is ignored. Use the main window to drop folders for a new scan.
  - You can add scans or change the depth while files are loading. FileTree keeps the scans it has already read and uses your last depth setting. Files appear in the order you added them. The status area lists unreadable files and tells you if you selected more than 16. FileTree skips a file it cannot read and continues with the rest. If the table fails to load, change the depth to try again with the scans already in the list.
  - Choose **Stop** to cancel the current import or recalculation without closing the window. This discards the unfinished batch, including queued files. The previous table keeps its scans, names, depth, sort order and selection. You can keep working even if you’ve disconnected the original drive.
  - In either comparison window, scroll through the status area to read long file names and error messages. To copy the full message, click the status area or press **Tab** from **Close**, then press **Ctrl+A** and **Ctrl+C**.
  - Click a column heading to sort by folder, by the size on one computer or by **Difference**. The sort follows that scan when you rename it or add or remove other scans. Removing the scan you sorted by restores the original order. CSV and HTML always use the initial ranking.
  - The folder column keeps the end of a long path in view. When you scroll to the right, hover over the row number to see the full path. Hover over a computer heading or a size to read it in full. Drag the edge of a size column’s heading to adjust its width.
  - Select rows or press **Ctrl+A** in the table to select all displayed rows. **Ctrl+C** copies the column headings and the selected rows in display order. Changing the selection or sorting again while copying cancels the copy and leaves the clipboard unchanged.
  - If a name contains an unpaired UTF-16 surrogate, the comparison shows it as text such as `\udcff`. You’ll see the same spelling in the copied rows and CSV. FileTree matches folders using the original names.
  - The overview saves CSV and HTML in the background. CSV records exact byte counts. Choose **Stop** before the new report replaces the old file to keep that file intact. A completed save stays in place. If a save fails, you can copy the error message and retry from the same table.
  - Both the overview and **Changes between scans** protect all scans loaded in **Compare computers**, even those outside the selected pair. They also check files in use or loading on **Changes** in every tab of this window.
- **Changes between scans…** In **Compare computers**, add two or more JSON scans and choose this button. The first two scans open in the order you added them. Swap them to reverse the comparison, or choose another pair. Both must be complete. Compare two single folders or two combined scans. Only the selected pair sets the available depth.
  - Filter by path, kind of change, minimum size or depth, then choose **Apply**. Use `/` between folder names. The totals always cover both whole scans.
  - Select **Count each byte once** to see which folders account for the change. Deeper files count towards the last visible level. **Reset filters** brings back all changes for this pair.
  - Choose **Growth limits…** and enter one limit per line. Use `1GiB` for the whole scan and `dist=200MiB` for the `dist` folder. Select a single folder row before opening the dialog to use **Insert selected folder**, then type the size. Combined scans take one total limit only.
  - To check several folders at once, select their rows with **Ctrl** or **Shift**, then open **Growth limits… → Set multiple limits…**. Enter a limit per folder. Use `0` to flag any increase. **Add to draft** keeps existing limits and adds eligible folders in list order. The whole-scan row and paths that cannot be represented on one line are skipped. Review the checks, then choose **Apply**. Undo once to remove the entire addition before applying.
  - The live comparison supports the same steps in its list and tiles. Filtering keeps the selected folders that remain visible. File actions in the live comparison menu apply only to the folder under the pointer. Inserting a single folder that already has a rule selects its limit for editing.
  - **Apply** includes every check in both HTML versions, even if the filter hides all changes. A folder absent from both scans or beyond the saved depth shows as unknown. Swapping the scans reverses the calculation. Each pair keeps its own limits until the comparison window closes. To remove limits, clear the lines and apply.
  - The table shows up to 1,000 matches with the largest changes first. The CSV includes every match, even those beyond the preview. It keeps exact byte counts.
  - **Stop** cancels a comparison or CSV export. Even during sorting, FileTree checks for cancellation between batches. Quitting FileTree also closes the scan windows and their file pickers. Cancelling before the new file replaces the old one leaves the previous CSV intact. A completed save stays in place.
  - If the comparison fails, check the message and choose **Apply** to try again. If saving the CSV fails, you can save again from the same preview.
- **Folder budgets.** **Tools → Folder budgets…** gives a folder a size limit and shows how far it is over.
- **Follow changes.** **Options → Follow changes** watches the scanned folder and reads changed folders again while FileTree is open.

## Scan in the background

**Options → Background monitor…** is off until you enable it. It can:

- warn when a drive runs low, is forecast to be full within 7 days, or reports a health problem;
- scan chosen folders daily, weekly, monthly or every few hours, only when the computer is idle, on external power or not busy, if you want;
- notify you about exceeded budgets, large clean-up suggestions and folders that suddenly grew;
- save CSV and HTML reports.

Scheduled scans only suggest. They never move or delete anything. **File → Scheduled scan proposals…** lists what they found, and scans again before you review it.

**Options → Background tasks…** lists everything that is running, with its progress and time left, and lets you pause, stop or run it again.

Open **Window → Notifications and capacity reports**, select a tab and choose **Export CSV…**. You can switch tabs while FileTree saves the table you selected. If the name belongs to a scan being compared in any tab of this window, choose a different file. Wait for the save to finish before closing the dialog.

## Drives, programs and other tools

| Tool | Where | What it tells you |
|---|---|---|
| Drive overview | View | Space on every drive and when it is likely to be full. The forecast needs a few days of readings. Set a free-space threshold per drive. |
| Physical disks | View | Type, health, temperature, wear and partitions of each disk. Read-only. |
| Programs | Sidebar, or Tools → Installed programs | Installed programs and Steam and Epic games with their size (Windows). Uninstalling stays with Windows. |
| Possible leftovers | Programs page | Folders that no installed program claims and that have not changed for 30 days. A guess: check each one. |
| AI, Git | Sidebar | AI tool caches and model stores; repositories, worktrees and their size. |
| Projects and rebuildable data | Tools | Projects in the scan, with source, `.git` and rebuildable data apart. |
| Development tools | Tools | What Docker, pip, npm, Cargo and others keep, with their own clean-up commands to copy. FileTree does not run them. |
| Git history | Tools | The largest objects in a repository's history. |
| Virtual disks | Tools | VHD, VMDK, WSL and Docker disk files. A VHD or VHDX that is not in use can be compacted after a review (Windows). |
| Check for problem files | Tools | Empty files, dead links, paths that are too long and names Windows does not allow. |
| Cloud and special files | Tools | Online-only, compressed and sparse files. |
| File times | Tools | Files not opened for a long time, if access times were captured during the scan. |

On Windows, **Options → Explorer integration…** adds **Scan with FileTree** to the folder menu of File Explorer.

## Exports and reports

All of these are under **File → Export**. A file is replaced only when the new one is complete. If the tab closes while you are choosing a file, FileTree ignores the selection. To keep the report, wait for the save to finish before closing the tab.

| Export | Holds |
|---|---|
| Folder list, Largest files, Current list (CSV) | Rows for a spreadsheet. The current list keeps your filter and order. |
| Folder tree (JSON) | The whole tree, for comparing later or for other programs. |
| Scan report (HTML or Excel) | Summary, largest folders and files, types and ages. The HTML report also has pictures of the charts. |
| Project and tool usage without paths (HTML) | Offline, printable sizes for Git, rebuildable data, source files and tool stores. |
| Folder page to click through (HTML) | One offline page for any web browser. Folders open with a click, and you can sort each list. It holds the 100,000 largest entries and says how many it leaves out. |
| Chart on screen (PNG), Bars or sunburst (SVG) | The chart as you see it. |
| Current view (PDF) | One page, as printed with Ctrl+P. |

FileTree protects scans in use or loading on **Changes** in every tab of this window. This also applies when you export all search results, a folder comparison or the media list, save a remote scan as JSON, or right-click an analysis chart to save it as PNG or SVG. If the filename conflicts, choose another file.

## Settings

**Options → Settings…** (Ctrl+,) shows every setting in one searchable window, and can export and import them. The most important ones:

| Setting | Default | What it does |
|---|---|---|
| Include hidden files | On | Counts hidden files. |
| Skip while scanning… | None | Leaves out folders by name, such as `node_modules` or `*.cache`, or by path. They are listed with size 0. |
| Scan workers… | Up to 4 | How many folders are read at once (1 to 32). |
| Adjust scan threads to storage and CPU load | On | Uses fewer threads on hard disks and while other programs are busy. |
| Gentle scanning | Off | Scans at a low priority. |
| Low-memory mode | Off | Reads two folders at once, runs one large analysis at a time and keeps fewer thumbnails. |
| Read NTFS drives from the file table | On | As administrator, reads large NTFS drives in one pass. |
| Kept results and scan index… | Off | Keeps the last result of up to 5 folders to open it at once; **Open the last folder on startup** opens the latest. Also holds the local index of hashes and media headers. |
| Count observed hard links once | Off | Adds totals that count a file with several names only once. |
| Measure Windows per-file allocation | Off | Measures the exact space of compressed files. Slower. |
| Capture file access/creation times; Capture Windows file owners | Off | Records more about each file, for File times and Users. |
| Follow changes | Off | Keeps the result current while FileTree is open. |

**Scan presets…** saves a folder with its scan options. **Window → Workspace templates…** saves a set of tabs.

### Clean-up policy

**Options → Clean-up policy…** lists every clean-up rule. You can turn rules on or off, change how many days they wait, exclude paths, and never suggest certain extensions, small entries or the newest entries of a rule. **Your rules** adds rules of your own by folder or file name; what they find always needs your review. You must preview the effect on the current scan before you can save. A policy can be exported and imported as JSON, and also be used from the [command line](#command-line).

## Command line

`je-file-tree-cli`, or `python -m je_file_tree.cli`, works without a window and without Qt. It only reads: no option moves, deletes or changes anything.

| Command | What it does |
|---|---|
| `scan` | Scans, exports and compares with an earlier JSON export. |
| `compare` | Compares two saved folder trees without scanning the source folders. |
| `search` | Finds entries by name, size, age, type, owner and depth, and with `--contains` files by the text inside them. |
| `duplicates` | Lists files with the same content. |
| `projects` | Ranks projects and shows the shares used by Git, rebuildable data and other files. |
| `dev-tools` | Lists each development tool and its storage locations without running any commands. |
| `cleanup` | Lists clean-up candidates with their rule and risk. |
| `leftovers` | Lists folders that uninstalled programs may have left behind. |
| `budget` | Checks folders against size limits. |
| `disks` | Lists the physical disks, their health and the space on their volumes. It scans nothing. |

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --kind growth --limit 20 --csv growth.csv
je-file-tree-cli compare old.json tree.json --min-change 10M --limit 20 --csv changes.csv
je-file-tree-cli compare old.json tree.json --breakdown --max-depth 2
je-file-tree-cli compare old.json tree.json --kind growth --path-contains Photos
je-file-tree-cli scan D:\ --json top-level.json --max-depth 1
je-file-tree-cli scan D:\ --folders folders_%d_%t.csv --exclude node_modules --workers 2
je-file-tree-cli scan D:\ --treemap map.png --file-types types.csv --max-depth 2 --sort size
je-file-tree-cli scan D:\ --html report.html --folder-page folders.html --excel report.xlsx
je-file-tree-cli scan C:\ --also D:\ --json drives.json
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli search D:\Dev --name "*.log" --contains "BUILD FAILED" --ci-summary
je-file-tree-cli search D:\Dev --name "*.log" --contains "警告" --encoding cp950 --ci-summary
je-file-tree-cli search D:\Dev --name "*.log" --contains "警告" --encoding cp950 --line-number
je-file-tree-cli search D:\Dev --name "*.log" --contains "警告" --encoding cp950 --line-number --limit 1 --csv matches.csv
je-file-tree-cli duplicates D:\Dev\dist --min-size 1MiB --ci-summary
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
je-file-tree-cli projects D:\Dev --sort generated --limit 20 --locations 10 --csv projects.csv --locations-csv paths.csv
je-file-tree-cli projects D:\Dev --sort reviewable --reviewable-only --locations 10 --locations-csv review.csv
je-file-tree-cli dev-tools C:\Users\demo --sort size --csv stores.csv
je-file-tree-cli compare before.json after.json --max-growth 1GiB --growth-budget dist=200MiB --html changes.html
je-file-tree-cli projects D:\Dev --kind go --kind dotnet --sort generated-share --min-size 10MiB
je-file-tree-cli dev-tools C:\Users\demo --tool pip --tool cargo --store-limit 5
je-file-tree-cli dev-tools C:\Users\demo --tool pip --path-contains AppData/Local --min-store-size 500MiB --csv pip.csv
je-file-tree-cli projects D:\Dev --reviewable-only --ci-summary
je-file-tree-cli dev-tools C:\Users\demo --tool pip --tool cargo --ci-summary
je-file-tree-cli scan D:\Dev --ci-summary --inventories
je-file-tree-cli scan D:\Dev --inventory-html inventory.html --language zh-TW
je-file-tree-cli scan D:\Dev --policy cleanup-policy.json --projects-csv projects.csv
je-file-tree-cli scan D:\Dev --projects-csv projects.csv --project-locations-csv paths.csv --dev-tools-csv stores.csv --json tree.json
je-file-tree-cli disks
```

With `scan`, use `--html` for the standard report, `--folder-page` for an expandable tree, `--excel` for a workbook or `--inventory-html` for project and tool usage. Choose the report language with `--language` (`en`, `zh-TW`, `zh-CN`, `ja` or `ko`). The standard CLI report shows the treemap only.

`scan --max-depth 1` saves the root and its immediate subfolders in `--json` and `--folders`. Use `0` for the root alone. Folder sizes still include deeper files. Comparisons stop at the shallowest saved limit. The `changes` record gives that limit as `max_depth`, or `null` for all levels.

If either scan is incomplete, `scan --compare` marks `changes` as `partial` and returns exit code 1 (130 if you stopped the scan with Ctrl+C). The Changes page omits uncertain totals. If FileTree can identify the skipped folders, you can still see confirmed changes elsewhere. Otherwise the list stays empty. In Compare computers, the table and HTML report label uncertain sizes and differences as unknown. The CSV leaves those cells blank.

For example, if `Photos/Archive` was unreadable, FileTree leaves the change in `Photos` unknown. A confirmed increase in `Music` can still appear. You can stop a comparison while FileTree checks which totals it can use, including when you open a scan from history.

Use regular JSON files. Before reading either scan, `compare` checks that both files are available and within the size limit. If a file is replaced between this check and opening it, the command stops with exit code 3 and leaves any existing CSV untouched. Check the two files before trying again.

By default, saved scans can be in different folders or on different drives. To restrict CLI inputs, set `FILETREE_SCAN_INPUT_ROOT` to the absolute path of an existing folder. Both files for `compare` and the baseline for `scan --compare` must resolve inside that folder or its subfolders. An invalid setting or an input outside the folder stops the command with exit code 3 before scanning or writing reports. The setting also covers the files named after `--open-scans` and `--open-changes`. It leaves scan locations, output paths and files you choose in the window unchanged.

With `scan --compare old.json`, use a separate file for each export, including the new JSON. FileTree checks the names after expanding date and time placeholders. If an output would replace the input or a hard link to it, the command exits with code 2 before scanning or changing any report. Look for the conflicting options in the `reason` field on standard error. If it names `--compare` and `--json`, keep `--compare old.json` and change only the output to `--json today.json`.

FileTree checks the destinations again after the scan and just before saving each report. If you move an input to a report’s destination during the export, FileTree stops when it detects the conflict and leaves that input intact. Reports already saved stay in place. A conflict detected during processing returns exit code 3.

With `scan --compare`, use `--kind`, `--min-change` and `--path-contains` to filter the changes. `--csv growth.csv` saves every match, even if `--limit 20` shows only 20. These filters leave the scan and other reports intact. If the scan is incomplete, the CSV includes only confirmed changes. Check `partial` in the `changes` record or the exit code before using the file.

Run `compare old.json tree.json` with the earlier scan first. Use two single-folder scans or two combined scans. FileTree matches relative folder paths and keeps each combined source separate. It rejects scans marked incomplete. Each input can be up to 512 MiB.

If the standard JSON reader reaches its nesting limit, FileTree switches to reading one level at a time. This supports up to 8,192 folder levels below the root in a normal FileTree export. Long folder names can reach a separate 512 MiB limit on expanded paths sooner. To save a shallower copy, add `--json top-level.json --max-depth 1` after the scan location. Choose a different name from the original.

Use regular files. FileTree checks the size again when it opens each file. A folder named `a\b` on Linux stays distinct from the folder `b` inside `a`, even when you compare the scans on Windows.

The `changes` record lists the largest changes by absolute size. `--min-change 10M` keeps increases and decreases of at least 10 MiB. `--max-depth 1` limits the detail to the root and its immediate subfolders. `count` is the number of matching changes and `listed` is the number shown after `--limit` (default 1,000). An empty path represents the root. A missing folder has a `null` size. Use `net_change` for the total change in bytes. By default, each size includes the folder’s descendants, so adding the rows can double-count bytes.

Add `--breakdown` to count each byte once. If `Trips/Taipei` grows by 4 MiB, only `Trips/Taipei` shows that gain. With `--max-depth 1`, `Trips` includes the extra 4 MiB instead. Each folder above the last level shows the bytes of its own files. In this mode, zero can mean all the bytes are in subfolders. The signed changes add up to `net_change` when you include every row without filters.

Use `--kind growth` for increases or `--kind shrink` for decreases. These include folders that appeared or disappeared with a nonzero size. `--kind added` and `--kind removed` check whether the folder existed, so they also find empty folders. The default is `--kind all`. `--path-contains Photos` matches that text anywhere in the recorded path, ignoring case. Use `/` between levels. Filters apply before ranking and exporting. `net_change` still covers the whole scan.

Add `--csv changes.csv` to save every match after filtering. `--limit` only shortens the terminal list. The CSV has four columns, `path`, `before_bytes`, `after_bytes` and `change_bytes`. A blank size means the folder was absent. `0` means the folder existed and the selected calculation gave zero bytes. Use a new filename or an existing regular file distinct from both inputs.

For a long list, `--limit` also saves memory. Without a CSV request, FileTree keeps only that many changes for ranking. Both saved scans still need to fit in memory. A CSV request sorts all matching rows together.

The following options apply to commands that scan a folder.

| Option | Meaning |
|---|---|
| `--also ROOT` | Scan another folder as well. Repeat it for more. |
| `--exclude NAME` | Leave out folders by name or path. Repeat it for more. |
| `--no-hidden` | Leave out hidden files. |
| `--workers N` | Scan threads, 1 to 32 (2 by default). |
| `--gentle` | Scan at a low priority. |
| `--count-hard-links` | Also count files with several names once. |
| `--limit N` | How many rows to print (1,000 by default). |

`%d` and `%t` in an export's file name become the date and time, and `%%` is a percent sign. Run a command with `--help` for its other options.

Use `search --contains` alone to look inside files. Add `--name "*.log"` to limit the search to logs. FileTree looks for literal text without matching case. It reads up to 16 MiB per file, skips online-only files and reports binary files separately. `--kind folders` cannot be combined with a content search.

Use `je-file-tree --version` or `je-file-tree-cli --version` to check the installed version. From a source checkout, run `python -m je_file_tree --help` for window examples or `python -m je_file_tree.cli search --help` for search options. Help and version requests exit without starting a scan.

To prepare a search from a terminal or shortcut, run `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"`. Replace `Search` with a local folder. For an older build, try `je-file-tree --open-search Search --name ext:txt --contains "警告" --encoding cp950`. The normal scan lists candidate files. Review or edit the text, then press Enter in the content field to search them. Without `--name` all files in the scan are candidates. Omit `--contains` and `--encoding` to search by name alone. To keep text out of shell history, enter it in the window. For JSON or a CI check, use `je-file-tree-cli search`.

After a content search, a single result immediately shows its first matching line number above the list. With several results, select one card or row. You can sort the list or switch views. Use the line number button or press Enter on the selected result to open Details. This keeps your preview setting. To read the text, turn on **Preview contents**.

Select the encoding next to the content field and press Enter in that field. Changing the text or encoding cancels the previous read and restores the full list for export. For files without a signature, `auto` checks the first non-ASCII sample for UTF-8 and otherwise uses the system encoding (Latin-1 on a UTF-8 system). Some byte sequences are valid in more than one encoding. For a Windows log in Traditional Chinese, try `--encoding cp950`. Use `utf-16le` or `utf-16be` for UTF-16 logs without a signature. The CLI requires nonempty `--contains` text with `--encoding`. A decoding error in explicit mode counts toward `contents.unreadable`. UTF-8 and UTF-16 signatures take precedence.

To locate an error in a long log, select a content search result and open Details. You can see the first matching line number even if the preview is off or the match is beyond the displayed text. To get that number in a report, add `--line-number` or `-n` to `search --contains`. Each listed file gets a `line` field starting at 1. A match spanning lines uses its starting line. The report omits the line’s text.

Right-click a content match and choose **Export all matching files with line numbers (CSV)…** to include matches beyond the visible list. In a terminal, `search --csv matches.csv` saves all confirmed matches in tree order, even with `--limit 1`. Add `--line-number` to a content search for the `first_match_line` column. Sum `counted_bytes` to avoid double-counting files inside matching folders. `--ci-summary` limits the console to totals. The CSV still contains full paths.

Select one or more content search results and right-click **Copy paths with first matching line numbers**. Each line looks like `D:\Dev\build.log:22001`. Check the full paths before sharing.

A complete folder scan can still be followed by an incomplete content check. Look at `partial` in the scan record and `complete` in the next record. If a file changes or cannot be read, `duplicates` counts it in `unreadable_files`. For `search --contains`, check `contents.unreadable`, `contents.online_only` and `contents.only_beginning_read`. A nonzero count in these fields leaves the report incomplete and returns `1`. Confirmed matches remain available. `--limit` shortens only the list. An unknown budget also leaves the report incomplete. If another folder exceeds its budget, the exit code stays `4`.

With `--ci-summary`, `search` and `duplicates` each print one JSON record. `partial` describes the scan and `complete` covers the whole check. `search_summary` includes `count` and `bytes`. A content search also reports `contents`. `duplicates_summary` includes `groups`, `copies` (all files in those groups), `extra_bytes` (logical bytes beyond one copy per group) and `unreadable_files`. Hard links count once. `extra_bytes` does not estimate free space. Totals cover all matches, regardless of `--limit`. An interrupted check reports `null` for unavailable counters. Output omits paths, owner names and query text. Your shell or CI runner may still log the command itself.

With `search`, use `--min-matches` and `--max-matches` together or separately. Both bounds are inclusive and apply to the full `count` before `--limit`. A content search counts each matching file once. To check for exactly one log containing `BUILD SUCCESSFUL`, set both bounds to `1`.

```text
je-file-tree-cli search D:\Dev --name "*.log" --contains "BUILD FAILED" --max-matches 0 --ci-summary
je-file-tree-cli search D:\Dev --name "*.log" --contains "BUILD SUCCESSFUL" --min-matches 1 --max-matches 1 --ci-summary
```

When a bound is set, `match_check` reports `min`, `max` and `passed` in either output format. An omitted bound is `null`. A complete search returns `0` for a pass and `4` for a failure. A partial search returns `1` and leaves `passed` at `null`. An interrupted summary also leaves it at `null` and returns `130`. CSV output still contains all confirmed matches.

The output is one JSON record per line, for scripts to read; errors go to standard error. The exit code tells how it went:

| Exit code | Meaning |
|---|---|
| 0 | Everything was read. |
| 1 | Something was left out or could not be read, a budget's size is unknown, or `leftovers` found no list of installed programs. |
| 2 | An argument is wrong. |
| 3 | A scan, comparison or export failed. |
| 4 | Folder usage exceeds its budget, growth exceeds a limit, or the search count is outside the requested range. |
| 130 | Interrupted with Ctrl+C. |

### Project and tool inventories

Under **Tools → Projects and rebuildable data**, filter by path, project type or minimum size. FileTree ranks all matches before showing up to 1,000. Click a heading to sort the visible rows. The percentage uses known logical bytes. In **Development tools**, select a tool to see every location. Double-click a location to select that folder in the tree.

FileTree recognises Go, .NET, Visual Studio, CMake, Swift, Dart, Zig, Elixir, OCaml, Haskell, Ruby and PHP alongside Git, Python, Node.js, Rust, JVM and Conda. A project can have several kinds. A name such as `obj` or `vendor` alone does not make a folder rebuildable. Review eligibility still depends on age, coverage, protection and the selected policy.

Select a project and click **Show locations** to see its 100 largest Git and rebuildable paths. Double-click a row to find it in the tree. A Git pointer file contributes only its own size. Review includes eligible paths beyond this preview. Above 1,000 candidates, the button sends the largest 1,000 for review. Check the list before moving anything.

With `projects`, repeat `--kind` to match any listed kind. `--path-contains` searches the full path. `--sort generated` ranks by bytes and `--sort generated-share` by fraction. `--policy` adjusts `reviewable_count`. With `dev-tools`, repeat `--tool` to match several tools. `--min-size` applies to each project or the sum for each tool. `--store-limit` caps the preview at 100 locations per tool by default.

In **Development tools**, use Ctrl+F to search storage paths, pick a tool or set a minimum logical size per location. The CLI applies `--path-contains` and `--min-store-size` to recorded locations before testing each tool's remaining total against `--min-size`. Shares use the matching locations for that tool. CSV includes all matches across tools, regardless of the selected row. Clearing the filters restores the original inventory without scanning again. Copied commands use the tool's own settings and may affect locations outside the filter.

`projects --locations 10` includes up to ten paths in each JSON entry. The range is 1–100. `location_count` counts all recorded Git and rebuildable paths. `reviewable_bytes` is the logical size of all eligible items. Both fields appear in the project CSV.

**Export locations CSV** includes all Git and rebuildable paths in the matching projects, even beyond the preview. In the CLI use `projects --locations-csv paths.csv` or `scan --project-locations-csv paths.csv`. Each path appears once. `project_path` is the outermost matching project, `owner_path` the nearest detected project. `share_of_project` is the fraction of the outer project’s logical size. `reviewable=1` means a person can review this item under the current policy.

Rank by **Reviewable size** (`--sort reviewable`) to compare the logical size of all eligible items. **Eligible only** (`--reviewable-only`) hides projects with no candidates and restricts location previews, `location_count` and the locations CSV to eligible paths. Each matching project retains its full known size, including Git data. `reviewable_bytes` appears on every JSON row and in the totals even without `--locations`. Actual free space depends on the storage layout and what you choose to remove. As you filter or export, the age check uses the time when you opened the inventory. Reopen it to refresh eligibility.

Use `--ci-summary` with `projects` or `dev-tools` to log one JSON record without paths or names. `detected` counts all recognised projects or tools. `count` and `totals` cover all matches before display limits. On a partial scan, check `totals.complete` for coverage of those matches. If interrupted, the inventory totals are `null` when a partial record is available. Read or export errors return `inventory_failed` (3). CSVs keep their paths.

With `scan --ci-summary --inventories`, one scan gives you `inventories.projects` and `inventories.dev_tools`. Add `--compare` to check growth at the same time. Both inventories cover the current scan, even when you filter changes. A tool cache can sit inside a project, so keep their sizes separate. Check `inventories.partial` for the current scan. If a stopped scan produces a partial record, `inventories` is `null`.

Use **File → Export → Project and tool usage without paths** or `scan --inventory-html inventory.html` for a printable page. It covers the current scan, including matches outside the preview. Sizes count only the outermost project folders. Tool rows are ranked by estimated size on disk. Review estimates use the current window settings or the policy you supply in the CLI. Without a policy file, the CLI uses the default rules. Stopping a scan leaves those estimates unavailable.

For matching rules across the window and CI, export the cleanup policy as `cleanup-policy.json`. Use `scan --policy cleanup-policy.json` with `--inventory-html`, `--projects-csv`, `--project-locations-csv` or `--ci-summary --inventories`. FileTree reads the policy once before scanning. Only review eligibility changes. Disk usage and scan scope stay the same. Keep the policy separate from every output.

The page keeps built-in tool names, counts and exact sizes. It leaves out project names, paths and scan times. CSV exports and normal console output still contain paths. Add `--ci-summary` to omit paths in the log. The page works offline without scripts. If you print to PDF, disable browser headers and footers to avoid adding the page’s local file path.

`detected` counts all recognised items. `count` and `totals` cover every match before `--limit`. Nested projects appear individually. Sum only rows with `included_in_totals=1` in the CSV. The exports contain every match, including stores beyond the preview. `complete` describes the row and `scan_complete` describes the scan. `--projects-csv` and `--dev-tools-csv` reuse the same scan as `--json`.

### Checking build growth

Save `before.json` before the build. After it finishes, run the next scan from a directory outside the project so that reports stay outside the measured tree.

```powershell
je-file-tree-cli scan D:\Dev\app --json before.json
je-file-tree-cli scan D:\Dev\app --compare before.json --json after.json --breakdown --change-depth 2 --max-growth 1GiB --growth-budget dist=200MiB --changes-html changes.html
```

Both `compare` and `scan --compare` check net logical growth. Equality passes. Repeat `--growth-budget` with distinct relative folder paths on single-root scans. Combined scans accept `--max-growth` for the total. `1G`, `1GB` and `1GiB` each mean 1,073,741,824 bytes.

For repeatable builds, save the following two lines as `growth-limits.txt` (UTF-8). You can also paste them into **Growth limits…**.

```text
1GiB
dist=200MiB
```

```powershell
je-file-tree-cli compare before.json after.json --growth-file growth-limits.txt
```

In either comparison window, choose **Growth limits… → Limit files → Open limits…** to preview this file. An invalid file leaves your draft intact. Undo restores the text you had before opening the file. Choose **Save limits as…** to write a separate copy. **Apply** updates the comparison.

Use **F4** for the next issue and **Shift+F4** for the previous one. The editor selects the size of an exceeded limit, the path of an unknown folder or the first invalid line. To edit any result, double-click its path or size, or focus that cell and press **Enter**.

When you open or paste a large set of limits, the editor can show a long run of empty lines as one line with a count. Keep this line intact to preserve the blanks when copying or saving. Error messages still use the original line numbers.

When the HTML report shows more than one status, select a status or use the arrow keys to filter the limits. Printing includes the visible limits and the folder changes below them. Use **Jump to folder changes** to skip a long list. The HTML file keeps every limit. To hide paths, save a separate shared copy.

The file works with `compare` and `scan --compare`. Blank lines are ignored. Each file must contain a rule and be at most 8 MiB. Repeat `--growth-file` to combine files. Inline rules come first, then files in command order. Each scope can appear only once. If set, `FILETREE_SCAN_INPUT_ROOT` also covers the limits files. Choose separate output names for reports.

`growth_budget.budgets` lists the change and `over_by` for each rule. An empty path means the root. A folder missing on one covered side counts as an addition or removal. If missing on both sides, unreadable or beyond an export’s depth, the change stays `null`. Inspect `reason` and `unknown`. A complete comparison returns `4` for any known excess, `1` for an unresolved check alone and `0` when all checks pass. An incomplete live comparison returns `1`. Offline comparison rejects incomplete files.

Live comparisons leave a folder rule unresolved if the new path passes through a link (`after_linked`) or a file (`after_not_folder`). Saved scans only describe folders, so offline comparisons cannot distinguish these replacements from removal.

Filters and preview limits do not affect these checks. Use `--breakdown` to count each byte once. Set the display depth with `scan --compare … --change-depth 2` or `compare … --max-depth 2`. The `scan --max-depth` option still controls the JSON and folder CSV exports.

Use `compare --html` for a comparison page or `scan --compare … --changes-html` alongside the ordinary `scan --html` report. The comparison page includes all requested growth limits and the same `--limit` preview as JSON. An incomplete scan leaves the net change unknown. `--language` selects `en`, `zh-TW`, `zh-CN`, `ja` or `ko`. The page uses no scripts or external resources. Check paths and folder names before sharing.

Before attaching a report to an issue, open the menu next to **Save HTML…** and choose **Save HTML with paths hidden…**. This works for a live comparison and for two saved scans. The command line can write both versions from one comparison.

```text
je-file-tree-cli compare before.json after.json --growth-budget dist=200MiB --html local.html --shared-html changes-shared.html
je-file-tree-cli scan D:\Dev\app --compare before.json --shared-changes-html changes-shared.html
```

Only `changes-shared.html` hides the scan roots, saved times, folder names and search text. Match a numbered folder in the growth limits to the same number in the changes table. The numbers are local to one report. Exact sizes, counts and limits remain visible. Review them before sharing. JSON, CSV, console output and other reports retain paths. The command saves files locally.

To keep paths and saved times out of the comparison log, add `--ci-summary` to `compare` or `scan --compare`. The command emits one `comparison_summary` JSON record. It skips ranking if no comparison HTML or CSV is requested. File exports and exit codes keep their usual behavior.

```text
je-file-tree-cli compare before.json after.json --ci-summary --max-growth 1GiB --growth-budget dist=200MiB --shared-html changes-shared.html
```

`count` includes all matching changes. `growth_budget` gives the number of limits checked (`checked`), exceeded (`exceeded`) or unverifiable (`unknown`). `max_over_by` is the largest excess in bytes, `0` if all known checks pass, or `null` if no check has a known result. Incomplete totals and net changes are `null`. Errors are reduced to `invalid_arguments` (2) or `comparison_failed` (3). The CI runner may still log the command line.

Use `--ci-summary` on the initial scan, too. Run the first command before building, the second after building. Without `--compare`, `scan` emits one `scan_summary` record after saving any requested files. On a partial scan, `known_bytes` counts the bytes seen so far, while `logical_bytes`, `files` and `folders` are `null`. Read or export failures return `scan_failed` (3). Keep both snapshots private.

```text
je-file-tree-cli scan D:\Dev\app --json before.json --ci-summary
je-file-tree-cli scan D:\Dev\app --compare before.json --json after.json --ci-summary --max-growth 1GiB --growth-budget dist=200MiB --shared-changes-html changes-shared.html
```

## Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Choose a folder |
| Shift+F3 | Open a CSV file list |
| F5 / Ctrl+F5 | Scan again / scan the selected folder again |
| Esc | Stop the scan |
| Ctrl+T / Ctrl+W | Open / close a scan tab |
| Ctrl+F | Search |
| Ctrl+K | Find a command or page |
| Backspace | Open the folder above |
| Alt+Left / Alt+Right | Back / forward in folders and charts |
| Alt+Shift+Left / Alt+Shift+Right | Previous / next page |
| Shift+F4 / F4 | Expand / collapse all folders in the tree |
| F2 | Rename the selected entries |
| Delete | Move the selected entries to the Recycle Bin |
| Shift+Delete | Delete the selected entries permanently |
| Ctrl+C | Copy the selected rows |
| Ctrl+P | Print the current view |
| Ctrl++ / Ctrl+- / Ctrl+0 | Larger / smaller / system text size |
| Ctrl+PgUp / Ctrl+PgDown | Previous / next group when comparing copies |
| Ctrl+, | Settings |
| F1 | How to use |
| Ctrl+Q | Quit |

On macOS use ⌘ instead of Ctrl, and ⌘R to scan again. Change the keys under **Options → Keyboard shortcuts…**. In charts, the arrow keys move the selection, Enter opens a folder and Backspace goes up.

## What the numbers mean

- **Units.** 1 KB is 1,024 bytes, as in Windows Explorer. **View → Size unit** can fix the unit or count 1,000 bytes per KB, as macOS does. FileTree rounds values in KB and larger units to one decimal place, including very large readings from saved scans and folder budgets. For exact byte counts, export the comparison as CSV or hover over a budget amount.
- **Size and On disk.** Size is the length of the files. On disk is what they take: whole clusters, less for compressed files, nothing for files kept only online. It can be an estimate.
- **Links.** Symbolic links, junctions and mounted folders are listed but not followed.
- **Hard links.** A file with several names is counted once per name unless you turn on **Count observed hard links once**.
- **Incomplete results.** What could not be read is unknown, not zero. The scan is marked as incomplete, and incomplete folders are never suggested for clean-up as a whole.
- **Scan and system totals differ.** The file system needs space of its own, some folders cannot be read, and files change during the scan. **Capacity details** shows the difference for a whole drive as **Unaccounted**. On a local NTFS drive in Windows, **Space outside the files…** below it lists what the difference is made of: restore points, space reserved by Windows, the file table and other parts, with a button for the Windows tool that manages each. Restore points need administrator rights. What cannot be read is shown as unknown.
- **Estimates of freed space** are cautious. Hard links, compression and data shared between files can make the real gain smaller.

## Privacy and stored data

- The only automatic connection is the daily update check on PyPI. It sends no paths, names or file contents. Turn it off under **Options → Check for updates daily**.
- FileTree connects anywhere else only when you ask it to, such as for a scan over SSH. Files kept only online are not opened or downloaded.
- Settings are kept in the usual place for programs: on Windows, in the registry under `HKEY_CURRENT_USER\Software\JE-Chen\FileTree`. With `--portable` they are kept beside the program.
- Scan history, the drive forecast and the list of recent actions are kept in FileTree's folder for application data. They hold paths, sizes and dates, never file contents. Recent actions are kept for 90 days or 50 MB.
- Kept results are stored only if you turn them on. They hold the names, sizes and dates of all entries of up to 5 folders, never file contents, in FileTree's cache folder. The button beside the setting removes them.
- Each run writes a small log of errors, warnings and freezes to the same folder. The last 10 are kept. They can hold paths and are never sent. **Help → Problem report…** shows them with paths and names left out, for you to read, copy or save.

## Troubleshooting

| What you see | What to do |
|---|---|
| Folders are missing from the totals | Look at **Unreadable**. On Windows use **Restart as administrator**; on macOS, give FileTree Full Disk Access in System Settings. |
| The scan is slow on Windows | A notice in the details pane says if the slow reader is in use and why. Scan local drives as administrator, and turn off **Measure Windows per-file allocation** and **Capture Windows file owners**. |
| The scan is slow on a hard disk or network share | Try fewer scan workers. More threads can make these slower. |
| The computer is slow during a scan | Turn on **Gentle scanning** or **Low-memory mode**. |
| Free space did not grow after a clean-up | Empty the Recycle Bin. |
| Some entries were skipped | They changed after the scan. Choose **Rescan and try again**. |
| A file cannot be moved | A program has it open. FileTree names it where the system can tell; close it and try again. |
| A very large file is refused | It does not fit in the drive's Recycle Bin, so Windows would delete it for good. Make the bin larger in its properties, or delete the file permanently. |
| A command does nothing | The status bar says what it is waiting for, usually a running scan or the open media page. |
| Text is too small or too large | **View → Text size**, or Ctrl++ and Ctrl+-. |
| Some videos have no resolution | Install FFmpeg, which includes FFprobe, put it on PATH and choose **Retry failed and unknown files**. |
| FileTree closed by itself or froze | Start it again and open **Help → Problem report…**. Read the text, then paste it into a report on GitHub. |

## More documents

- [Build guide](../nuitka.md): make a stand-alone program with Nuitka.
- [Core API](core-api.md): scan, search and compare from Python, without Qt.
- [Architecture](../architecture.md) and [technical notes](technical-notes.md): how FileTree works inside, its safety rules and measurements.
- [Interface design](ui-ux.md) and [test notes](testing.md): for contributors.
- [Update log](updates/README.md): what changed and how it was checked.
- [Security policy](../SECURITY.md) and [MIT license](../LICENSE).

To work on FileTree, install the development packages and run the checks:

```bash
python -m pip install -r dev_requirements.txt
python -m pytest
python -m ruff check .
python tools/make_screenshots.py
```
