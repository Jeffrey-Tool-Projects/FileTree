# FileTree architecture

A short map of how FileTree is put together: the layers, what happens during a scan or a clean-up, and
where to add things. How each part works in detail, with the reasons and measurements, is in the
[design notes](docs/design-notes.md).

## 1. Purpose

FileTree is a disk-usage viewer. It scans a folder or drive, adds up every file and shows where the space
goes: a folder tree sorted largest first, charts, the largest files and the space per file type. It also
offers a safe way to free space: entries move to the Recycle Bin or Trash by default, and a permanent
delete happens only on an explicit request that is always confirmed.

## 2. Layers and directories

| Layer | Path | Depends on | Holds |
|---|---|---|---|
| Core | `je_file_tree/core/` | Standard library only | Scanning, analysis, layout, export, and the checks around every file operation |
| Readers | `je_file_tree/*.py` | Core; Pillow, py7zr, rarfile; FFmpeg if installed | Pictures, videos, audio and archives, read from files the core has already verified |
| Console | `je_file_tree/cli.py`, `cli_reports.py`, `report_files.py` | Core, `gui.strings` for report texts | Read-only commands without Qt |
| Window | `je_file_tree/gui/` | PySide6, core, readers | Everything on screen, the worker threads and the settings |
| Native module | `je_file_tree/_native.cpp` | Windows API | Optional fast folder reading and tree passes; without it the same steps run in Python |
| Tools | `tools/` | All of the above | Builds, packaging, README pictures, measurements and native validation |
| Tests | `test/` | All of the above | One file per area; Qt tests run on the offscreen platform |

Other folders: `docs/` (documents and pictures), `docs/updates/` (records of finished work), `README/`
(translated READMEs), `site/` (the project website) and `.github/workflows/` (tests, builds and releases).

Two rules hold the layers together:

- **The core never imports Qt or the window** (`test/test_layers.py`). It can be used and tested without a
  display; its supported functions are listed in the [core API](docs/core-api.md).
- **The window never does the work itself.** It starts a worker thread, which calls the core and hands back
  a finished result.

### Where to find things

| Area | Core | Window |
|---|---|---|
| Scan | `scanner.py`, `scan_paths.py`, `node.py`, `native_scan.py`, `mft_scan.py`, `multi_scan.py`, `exclusions.py`, `allocation.py` | `window_scans.py`, `scan_worker.py`, `scan_bar.py`, `live_refresh.py` |
| Changes after a scan | `change_watch.py`, `refresh.py` | `change_watch.py`, `folder_refresh.py` |
| Kept results | `last_result.py`, `reopen.py`, `windows_journal.py` | `last_results.py`, `index_options.py` |
| Space outside the files | `hidden_space.py`, `capacity.py` | `hidden_space_dialog.py`, `capacity_panel.py` |
| Results | `analysis.py`, `capacity.py`, `space_parts.py` | `results_view.py` with `results_build.py`, `results_lists.py`, `results_panes.py`, `results_summary.py`; `scan_dashboard.py`, `result_header.py`, `space_strip.py`, `result_navigation.py` |
| Folder tree and lists | `node.py`, `newest.py` | `tree_model.py`, `tree_filter.py`, `tables.py`, `grouped_list.py`, `entry_tiles.py` |
| Charts | `treemap.py`, `sunburst.py`, `tree_layout.py` | `charts.py`, `treemap_widget.py`, `bar_chart.py`, `sunburst_widget.py`, `tree_diagram.py` |
| Search | `search.py`, `search_terms.py`, `search_logic.py`, `content_search.py`, `search_export.py` | `search_panel.py`, `search_filters.py`, `search_builder.py`, `content_search.py`, `search_export.py` |
| Clean-up | `cleanup_catalog.py`, `cleanup.py`, `cleanup_policy.py`, `custom_rules.py`, `advice.py`, `reclaim.py` | `cleanup_panel.py`, `cleanup_review.py`, `reclaim_dialog.py`, `review_queue.py` |
| Moving and deleting | `operations.py`, `protected.py`, `system_files.py`, `windows_recycle.py`, `permanent_delete.py`, `operation_journal.py`, `trash_restore.py`, `bin_restore.py` | `trash_worker.py`, `permanent_delete.py`, `recent_actions.py`, `trash_undo.py`, `bin_dialog.py`, `put_back.py` |
| Duplicates | `duplicates.py`, `duplicate_links.py`, `similar_*.py` | `duplicates_panel.py`, `copy_comparison.py` |
| Media | `media_info.py`, `media_distribution.py`, `media_cache.py` | `media_distribution.py`, `media_gallery.py` |
| Rename, move, copy, archive | `namespace_moves.py`, `rename_template.py`, `organize_rules.py`, `verified_copy.py`, `zip_archive.py`, `compression.py` | `namespace_dialog.py`, `organize_dialog.py`, `copy_dialog.py`, `zip_dialog.py`, `compression.py` |
| History and budgets | `history.py`, `compare.py`, `growth.py`, `live_compare.py`, `folder_budgets.py`, `forecast.py` | `history.py`, `changes_panel.py`, `live_compare.py`, `folder_budget_store.py`, `forecast.py` |
| Background work | `background.py`, `automation.py`, `recurring.py`, `task_registry.py` | `background_monitor.py`, `task_center.py`, `task_sources.py` |
| Drives and programs | `disks.py`, `programs.py`, `leftovers.py`, `virtual_disks.py` | `volumes.py`, `disks_dialog.py`, `programs.py`, `virtual_disks.py` |
| Development inventories | `projects.py`, `dev_tools.py`, `inventory_csv.py` | `projects.py`, `project_locations.py`, `dev_tools.py`, `inventory_tables.py`, `inventory_export.py` |
| Scan reports | `report.py`, `report_page.py`, `inventory_page.py` and the shared `report_files.py` | `report_dialog.py`, `report_export.py` |
| Errors and problem reports | `run_log.py` | `diagnostics.py`, `problem_report.py` |
| Look and language | `formatting.py` | `themes.py`, `fluent_style.py`, `text_scale.py`, `i18n.py`, `strings/` |

## 3. Entry points and public interfaces

| Start with | Goes to | Result |
|---|---|---|
| `je-file-tree [folder]`, `python -m je_file_tree`, `python start_file_tree.py` | `gui.app.run` | Opens the window and scans the folder if one is given |
| `je-file-tree --help`, `je-file-tree --version` | `gui.startup_info.show_information` | Shows examples or the installed version before loading settings, requesting elevation or starting a scan. Windowed launchers display a dialog. `je-file-tree-cli --version` uses the same package version. |
| `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"` | `gui.startup_search.startup_search` | Scans a local folder, opens Search and waits for an explicit content search |
| `je-file-tree --open-scans old.json today.json` | `gui.app._open_scans` | Opens the existing comparison dialog on 1 to 16 local snapshots and exits when it closes |
| `je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt` | `gui.startup_changes.open_changes` | Opens one saved comparison with optional limits, without showing the overview |
| `je-file-tree-cli <command>`, `python -m je_file_tree.cli` | `cli.main` | Newline-delimited JSON on standard output and an exit code. Writes reports to explicitly requested destinations. |
| `python tools/build_nuitka.py` | Nuitka | A stand-alone program in `build/`; see the [build guide](nuitka.md) |

The functions other Python code is meant to call:

- `core.scanner.scan(path, *, options, progress, cancel)` returns a `ScanResult` with the tree, the folders
  that could not be read and the time taken.
- `core.analysis.summarise(root, limit)` returns the largest files and the totals per type in one pass.
- `core.treemap.layout(root, rect, ...)` returns the tiles of a treemap.
- `core.export.export_*` write CSV and JSON.

In the window, `gui.app.create_window` makes one window and `create_workspace` a window with scan tabs.
Both are passive: only the real entry point records errors (`gui.diagnostics`), starts the update check, the tray
icon and the schedules.

`gui.startup_search` claims direct search requests before a positional argument can become a scan
root. It resolves the folder before any elevation request and validates single-line inputs against the
same UTF-16 limits and content encodings as the GUI. The workspace's first tab holds the draft for
one scan. Stopping, replacing or failing that scan or navigating away discards the draft. On success,
`SearchPanel.prepare` runs the ordinary metadata query. With `--contains` it limits candidates to
files, fills the editable content field and waits for Enter or the search button. The command does
not save the draft as a named search. `je-file-tree-cli search` remains the unattended path.

`gui.scan_overview.startup_files` separates `--open-scans` from workspace startup before the
first positional argument can become a scan root. It preserves input order, accepts
`--portable` and applies the same local JSON path checks as drag and drop. The standalone
dialog reads its own presentation settings. Its worker handles bad files independently
and joins on close. Files named on the command line are marked as such and checked against
`core.scan_overview.configured_input_root` before they are read; files added in the window are not. This route skips the administrator prompt, workspace restoration,
last-folder scan, update check, tray icon and schedules.

`gui.startup_changes` handles `--open-changes` and claims malformed `--growth-file` requests before
the workspace can start. A cancellable worker selects both local JSON inputs, reads the optional
limit file, loads the pair in order and checks that the saved scopes are complete and compatible.
It shares `core.scan_overview.configured_input_root` with the CLI. The progress window appears only
on a slow read. On success, `SavedChangesDialog` receives both directions of the growth check and
retains the three input identities for exports even when a user clears all limits. A rejected
argument returns 2, an unreadable or invalid pair or limits file returns 3 and a stopped import
returns 130. Closing the comparison returns 0 regardless of growth. Build jobs still use the CLI.

## 4. Main flows

### Scan

1. `MainWindow.start_scan` starts a `ScanWorker`, a thread that calls `core.scanner.scan`.
2. The scanner picks the fastest reader that works for this folder: the NTFS file table (Windows, as
   administrator), the native folder reader (Windows), or Python's `os.scandir`. All three produce the same
   tree.
3. Reading threads share one list of folders to read. Each folder becomes a `Node` with its files; links are
   recorded, never followed, and a folder that cannot be read is recorded as a problem, never fatal.
4. The window shows the tree while it grows. `LiveRefresh` limits how often it is redrawn, so a busy scan
   does not slow the window down.
5. After the last folder, the same worker adds up the totals, sorts, runs `analysis`, saves the scan to the
   history and publishes one `ScanOutcome`. `ResultsView.show_outcome` hands it to the pages.

Stopping gives an incomplete outcome with everything read so far. A new scan replaces the old one only after
the old worker has really finished.

On Windows, `core.scan_paths.read_path` gives read-only OS calls an extended path when needed.
Keep the ordinary path for `Node`, exclusions, progress, comparisons and exports. Content readers
check identity on that same extended path before and after the read. Changes to file names and
contents still go through the existing operation-specific checks.

### Showing results

Models such as `FolderTreeModel` wrap the scanned `Node` objects and never copy the tree; rows are created
when they are needed. Charts are laid out with a limit on the number of shapes and drawn once into a cached
picture. The dashboard's **Size** and folder count both open the scan root in **Folder contents**.
The tree follows the current entry. The folder's tiles and details keep the same selection for
keyboard and context menu actions. Both use the window's existing removal confirmations.

During a scan, `busy_notice.py` shows the reason a command must wait in the status bar and in
one nonmodal warning per scan tab. Further clicks update the same warning.

Analyses that walk the whole tree, such as clean-up suggestions, search, comparison and duplicates, each run
on their own worker. Each walk calls `core.pacing.give_way()` once per folder, so the window goes first.
The Changes page opens when a comparison starts. Its worker shares a cancellation event with the
file reader, JSON decoder, coverage check and folder comparison. The CLI and the desktop use
the same saved scan reader. It checks the opened file against the selected regular file before
reading its contents. The resolved path and file identity stay with the scan for export checks.
For CLI comparisons, `cli` resolves the optional `FILETREE_SCAN_INPUT_ROOT` directory
once per command. It checks the saved inputs against that directory and records their resolved
names and file identities before reading the first scan. The reader checks each selection again
when opening it. The setting leaves scan and export locations unchanged.
The offline command passes both loaded scans to the report writer. The default mode of
`tools.measure_comparison` passes two in-memory scans to the same writer so its allocation
measurement covers the report. The separate `--load` mode measures file import.

For each decoded object, `core.compare.load_saved` checks cancellation and releases unused
folder statistics before building the index. Stopping or replacing a comparison cancels the
previous worker. Only the current worker can publish rows and re-enable list export. A controlled
stop before the second folder lookup on a 50,000-folder tree avoided 49,999 remaining visits.

Ordinary scans use `json.loads`. On `RecursionError`, `core._scan_json.decode_nested` walks
the same text with a bounded stack of open containers and pending object keys. The standard
decoder reads each scalar. Both paths use the same object hook, folder checks and file identity.
The retry checks cancellation during descent and assembly, limits container depth and charges
expanded paths against a byte budget before adding them to the work list. The folder index
shares a display path with its lookup key only when the strings match exactly.

Each folder read from JSON or history retains a reference to its parent's lookup key.
The coverage and breakdown passes reuse that key after checking the prefix and the
last separator. A combined source ends in NUL and belongs directly to the root.
Constructing a `SavedScan` checks the reader's cancellation callback while marking
unknown totals. The callback is an initialization argument and is never retained.

`ResultsView` remembers the page where the latest request started in case loading fails.
Closing Changes returns to the last page outside Changes where a comparison started.
If the user moved to another page in the meantime, that page stays selected.

Before a scan, `CommandPalette` can already open the computer overview. It matches each
search word against the menu path and tooltip. The localized tooltip names JSON and the
button for comparing a saved pair, so both searches reach the same action. The built-in
guide inserts the translated menu and control labels through `help_dialog.label`.

The Changes tiles and table share a selection and a `TableSortProxy` row map.
`ChangesModel` orders rows and keeps persistent indexes on the same folders during a sort.
Comparison views escape lone UTF-16 surrogates before Qt displays or copies their
text, using the same spelling as CSV. Matching, sorting and file operations keep
the original paths. The escaped text is only for display.
Both comparison tables size the three numeric columns from the font and give remaining
space to the folder column. `PathTailDelegate` shortens long paths only while painting.
Lists with a text search box use `TableProxy`, which adds cached text matching to that row map.

`core.formatting` converts recorded sizes using the selected base for both
comparisons and budget readings. From 2⁵³ bytes in magnitude, it uses integer
arithmetic to round scaled values to the nearest tenth, with ties going to
the even digit. The byte value used for comparison and export stays intact.

The Changes summary measures its wrapped text at the current width, including long paths
with no spaces. The list reserves room for a row and its header or for one tile.
The analysis pane reserves enough height to scroll that item into view while Changes is open.
The three read-only comparison tables use Qt's widget focus traversal for Tab and Shift+Tab.
The arrow keys navigate rows, and moving focus leaves the selection in place.
`CardSwitch` puts the tile view next to its table in the tab order when first shown.
Only the visible view receives focus, even when other controls were built before the tiles.

`ChangesPanel` keeps all confirmed changes for the summary and charts. A filter reads
the same list in batches through `ChangeFilter.matching`, without reopening either source.
The panel publishes the visible rows together, then the current list can be exported.
Starting a comparison or stopping the current one cancels any pending filter.

### Clean-up suggestions

`CleanupWorker` runs `core.cleanup.find_cleanup` after a scan. The rules are data in
`cleanup_catalog.py`, adjusted by the user's policy and own rules. Protected places, folders that were not
read completely and places that also hold other data are never suggested. A suggestion gives no permission
to remove anything.

`CleanupTools` combines rule or path, risk and minimum logical size filters on individual suggestions.
The cleanup tab totals its matches. The dashboard and planner continue to use all active suggestions.
`CleanupPanel` keeps checks hidden by a filter separate from matching rows that have yet to load.
Large groups start with a short prefix. Each fetch doubles the number of rows shown until the
batch reaches 4,000 rows. Extending the check marks on a new batch cannot trigger another fetch.
The model anchors checked rows beyond a batch to the last loaded check. Review, the queue, keyboard
commands and the context menu use the same selection. `selected_entries` reads checked ranges
in group and row order, placing each checked continuation immediately after its group.
`ListCapture` asks the cleanup model for any remaining rows after the last loaded row of a group.
Clipboard and CSV capture share the same time budget. A change to a group heading or the start of
a live refresh cancels the capture so it cannot combine two versions of the list.

`ReclaimDialog` keeps the ranked steps while the target changes, updating their running totals and
the estimate for the current checks. Only a change to the underlying candidates needs a new plan.

`ReviewQueue` decides which entries can join the current scan’s queue. The planner and media list
use that result to report new and existing entries and keep rejected rows selected for another attempt.
The queue checks identities and sources again before review.
The media table and thumbnail grid share one selection model. The two queue views and the media
model use `table_selection` to read whole-row ranges. Partial or split columns fall back to Qt's
row membership check. The queue page removes entries in display order. In the review dialog,
highlighting controls list removal independently of the checkboxes.

### Moving to the Recycle Bin

Every request, whether from a key press, a suggestion, duplicates, the review queue or a tool, goes through
`MainWindow.move_to_trash`:

1. `system_files.py` refuses entries Windows manages.
2. Suggestions and batches open a review table. `ReviewModel` restores the opening check policy
   only for rows still present. Highlighted rows control removal from the queue. Only checked rows
   go to confirmation. Each change clears the previous estimate while the new one is pending.
3. `protected.py` asks an extra question for system and program folders, then the normal confirmation follows.
4. `TrashWorker` writes what was approved to the journal, then compares each entry with its scan record just
   before moving it. Anything that changed is skipped and reported.
5. Moved entries leave the tree and the totals; failures stay and are listed. The affected folders can be
   scanned again on request.

Undo, where the system allows it, restores an entry only to its exact original place and never overwrites.
*Put back* in the Recycle Bin contents window does the same for items FileTree did not move there, after a
question that names them; it captures an item from the bin itself and then uses the same restore.

### Permanent deletion

`MainWindow.delete_permanently` is the only way in. It always asks, with "No" as the default answer, and
`core.permanent_delete` removes only the approved entries whose identity still matches the scan. Suggestions,
schedules and settings can never start it. The full rules are in `CLAUDE.md`.

### Background monitor

`gui.background_monitor` is off until the user turns it on. A scheduled scan runs with one thread at low
priority, saves its history and writes proposals. Proposals are observations: the folder is scanned again,
and the user reviews and confirms, before anything can move.

### Closing

Closing asks every worker to stop and waits without blocking: `worker_lifecycle.ThreadFence` checks the
threads from a timer. A page or dialog whose worker may still run is deleted through `retire_widget`, after
the thread has ended, because Qt ends the whole program when a running thread object is destroyed.

When `queue_worker` discards a request before it starts, the thread cannot emit
`finished`. The folder comparison dialog uses the discard callback to restore
its actions after a queued verification is stopped. A running verification and
a CSV export report their outcomes separately.

`MainWindow` registers the scan overview while it is open. On application quit, the overview
propagates cancellation to the pair comparison and dismisses its own dialogs, including
file pickers. The window waits for its workers through the same thread fence. A late
selection cannot launch a new import or export after shutdown begins.

Each `ChangesPanel` tracks the displayed scan and any pending replacement, including
scans from history. `ExportActions` reads these from the tabs in `OperationGroup.windows`
on the GUI thread. A standalone window contributes just its own comparison.
`gui.report_output` looks up the owning window through the widget's Qt parents.
It collects file identities and pending filenames before and after the save dialog.
If the originating widget is gone or its window has begun closing, the selection
is discarded. The window still waits for exports it has already started.
A list waiting for cleanup results includes any new sources when
capture starts. The worker resolves pending names and checks the destination.
If it cannot identify a scan that is still loading, the export stops. Both the
workspace and the comparison dialogs tell the user to wait for loading to finish
or stop the comparison before trying again. Loaded scans keep their identities
so that the source drive can be disconnected.
Ending a comparison releases its inputs only for future requests.

Full search results, folder comparisons, remote scan snapshots, media lists and
analysis charts use the same report picker. The GUI captures the data to save.
The writing thread checks the target and keeps the checked path through publication.
Charts in the workspace use the owning window's export workers so the chart widget
can be replaced while its image is being written.

Full search exports use the nodes and byte contributions captured in traversal
order. The content worker counts regular files and streams them to the reader.
It ranks the matches once and hands the list and CSV rows to the GUI together.
When the same query runs on a refreshed tree, the worker keeps only the original
nodes still present in the new result. A replacement with the same path must be
checked again. The GUI withholds the old rows and export while the worker runs.

The GUI and `search --contains --line-number` count line breaks before each
confirmed hit as the decoder advances. A split CRLF counts once. The reader
keeps one unsigned line number per matching file in traversal order. The worker
maps those numbers back to the ranked nodes by identity. The search context menu
captures the paths and first line numbers of the selection before opening. A
refresh can detach the selected nodes while the menu is open. Count-only CI reports
skip both line accounting and the per-file arrays. No log text is saved.

`gui.search_panel` shows the first matching line above a single hit or for one
selected row. Cards and the sorted table use the same selection model. A single
selection follows that file in the tree unless a tree filter hides it. The line
button or explicit activation opens Details. `gui.preview_pane` keeps the preview
switch unchanged and reveals the line, jump control or highlighted text through
both scroll areas while focus remains in the preview.

The GUI and `search --csv` send the original traversal rows to `core.search_export`.
A separate content-search menu action and CLI `--line-number` opt in to the
`first_match_line` column. With unchanged rows, the writer consumes the packed
line numbers in order. After a refresh it walks surviving files by identity.
A reordered list falls back to a single lookup table for the remaining rows.
The save dialog checks its result again on return. Changing filters cancels the
worker before publication. A CSV explicitly requested with `--ci-summary` contains
the full paths even though the console lists only totals.

Search and previews use `core.text_encoding` for the supported encodings, signature
precedence and binary checks. The details pane asks the current tab for the query,
encoding and first line only for visible content matches. A manual preview override is local
to the selection and repeats the guarded, bounded read. `gui.preview_lines` maps the
first folded match on each displayed line back to UTF-16 positions in the original
text. Navigating the highlights requires no additional file reads.

The ordinary preview still reads only the first 64 KiB of text. Only a click
on **Show first match** starts a guarded excerpt read on the preview worker.
It uses the original search encoding, decoder, matcher and 16 MiB ceiling,
checks the line against the completed search and retains only a bounded text
window. The excerpt carries its original starting line into `gui.preview_lines`.
A new selection or search invalidates pending and displayed excerpts.
If a hidden tab loses its excerpt or needs a different automatic encoding, it
defers the ordinary preview until the tab is visible. A stop, a changed
selection or turning previews off cancels the deferred read.

Consecutive matches with the same parent can reuse a directory prefix.
The writer drops that prefix when the parent changes or is missing, or when a
name is empty or contains a slash, backslash or colon.

The workspace owns the notifications and capacity dialog. The dialog asks the
active tab for all comparison sources and captures the selected table before
opening the picker. Its CSV writer can run while another tab loads growth data.
Closing the dialog or quitting the workspace dismisses nested prompts, cancels
both jobs and waits for their threads to finish.

When an export must preserve saved inputs, the caller passes a `core.export.ReportTarget`
through to the writer. It carries the destination name and the identities of the opened
inputs. Text, binary and PDF writers check it again before replacing the file. The chart
writer performs the same check before committing its `QSaveFile`. A conflict discards the
temporary output. Each report commits independently.

## 5. Extension points

- **A language**: a module in `je_file_tree/gui/strings/`, an entry in `i18n.LANGUAGES`, a Qt catalogue in
  `qt_translation.CATALOGUES`, translations of the README, guide and build guide, a screenshot
  (`tools/make_screenshots.py`), and the captions in `tools/intro_text.py` for the introduction video
  (`tools/make_intro_media.py`).
- **A file-type group**: `analysis.CATEGORY_EXTENSIONS`, a colour in `chart_palette.CATEGORY_COLOURS` and a
  `category_<name>` text in every language.
- **A clean-up rule**: an entry in `core/cleanup_catalog.py` with its reason, risk and age, and its texts in
  every language.
- **An export format**: a function in `core/export.py` that writes atomically, its handler in
  `window_exports.py` and its action in `window_menus.py`.
- **A result page**: a widget added in `ResultsView._assemble`, fed from `ScanOutcome`.
- **A chart**: a widget with the treemap's interface, added to `charts.MODES` and `ChartStack`, with
  `chart_<mode>` and `chart_<mode>_tip` texts in every language. Its button appears by itself.

## 6. Cross-project boundaries

FileTree is stand-alone: no other repository in the workspace imports it or runs its command line, and it
depends on none of them. What it promises to the outside:

- **Package.** PyPI name `je_file_tree`, commands `je-file-tree` and `je-file-tree-cli`. The names
  `file_tree` and `file-tree` belong to another project and must not come back.
- **Core API.** The functions and fields in [docs/core-api.md](docs/core-api.md). New fields may be added;
  existing ones keep their meaning.
- **Console output.** One JSON document per line, with the exit codes listed in the
  [guide](docs/guide.md#command-line).
  Reports distinguish the coverage of the scan from the completeness of the requested
  analysis. A changed file can leave a content or duplicate check incomplete even after
  a full scan. For `search` and `duplicates`, `--ci-summary` emits the scan counts and an
  explicit list of counters in a single record. It excludes query text and names.
  Optional `search --min-matches` and `--max-matches` check the total before display
  limits in either output format. `match_check.passed` remains `null` on an incomplete
  report or interruption. A complete result outside the inclusive range returns
  exit code 4 after writing any requested CSV. Checks reuse the existing count.
  `search.matching_files` passes filtered candidates to `content_search.search_contents`
  in traversal order. Work is bounded to four batches per worker. File-group counts
  reuse the duplicate reader without folder comparison, proofs or per-file output.
  The `compare` command reads two saved scans through `core.scan_overview.import_scan`.
  It passes their folder indexes to `core.compare.iter_saved_changes` without opening the recorded paths.
  Both the command and the computer overview cap each input at 512 MiB during the read.
  For `scan --compare`, the CLI expands every output name before checking it against the
  saved input with `core.export.check_report_target`. A collision stops the command before
  the scan starts. The CLI names the options involved in the JSON error's `reason`
  field. It keeps option names out of the core validators. After scanning, the CLI
  checks all destinations against the opened file's identity before writing any
  reports. The offline command checks both opened inputs.
  Both `compare` and `scan --compare` pass their iterators to `core.change_report.collect_changes`.
  It applies the requested kind, size and path filters before counting and ranking matches.
  Both commands keep up to `--limit` rows by absolute change. With `--csv`, the CLI sorts
  all matches once for `core.export.export_changes_csv` and returns the leading rows.
  Live comparisons pass only confirmed changes to the collector. The JSON record and
  exit code signal incomplete coverage. Filters leave the scan and its other exports
  unchanged. Offline `net_change` still uses the two root sizes.
  The optional `growth_budget` record compares whole subtrees independently of the preview,
  CSV filters and breakdown. `core.growth.check_growth` reads recorded sizes at their original
  depth. Missing paths on both sides and unknown coverage have no signed change. Complete
  comparisons return 4 on a known excess and 1 for unresolved checks without an excess.
  Live `--change-depth` limits the comparison independently of `--max-depth` on exports.
  Live rules share a walk down the named branches. Each rule holds an iterator over
  its remaining path components. A link or file blocking a rule makes its result unknown.
- **Comparison views and HTML.** `gui.change_filters.ChangeView` keeps the requested depth,
  counting method and list filters together. The live panel reuses its loaded scan.
  Only depth and counting changes rerun `CompareWorker`. A successful worker publishes
  the settings and rows together. Charts use the full comparison at the effective depth.
  List filters only affect the preview and exported list. The saved-pair dialog keeps its
  ranked preview for HTML. It reuses that preview for CSV only if it contains every match.
  `core.change_page` streams a script-free, printable page through the normal atomic export
  path. It takes two small source descriptions, the same `ChangeReport` as the preview and
  any growth checks. The live window captures those inputs before opening the file chooser.
  `core.growth.summarize_growth` gives the editor, CLI and HTML writer the same counts.
  For mixed results, native radio buttons and CSS filter the limits on screen and in print.
  The page retains every check. The filter never changes the independent folder preview.
  The console takes `--html` on `compare` and `--changes-html` on `scan --compare` so a scan
  can save its own HTML report at the same time. Both protect all loaded input files.
  `--shared-html` and `--shared-changes-html` use the same preview for a separate local
  copy. `gui.change_export` offers both choices in the live and saved comparison views.
  The renderer omits root names, saved times and filter text, then numbers the folders
  in display order. It retains only the growth checks' lookup keys so a matching change
  can reuse its number. The scan, JSON, CSV and regular report keep their original data.
  `gui.saved_growth` previews per-pair limits by looking up complete saved indexes.
  Both scan directions keep a separate result until the comparison window closes.
  Applying a limit preserves the sorted preview and selection. The HTML writer
  takes the same measurements even when no changes match the list filters.
  For a live tree, `CompareWorker` records `Coverage` alongside the rows. `GrowthLookup`
  reuses it, waits 160 ms after an edit, and runs at most one lookup at a time.
  Only the latest draft can enable Apply. A rescan rechecks limits against the
  same saved baseline and root locations. The HTML writer captures those checks
  before the file chooser opens so later edits cannot change the exported values.
  `core.growth_input` parses the editor text and `--growth-file`. The CLI reads
  each UTF-8 file through the same bounded reader as saved scans, including the
  configured input root and identity checks. It validates scopes across direct
  options and files, then protects each input through report publication.
  Limit checks and wide live folders use `core.pacing.paced_entries`. They discard
  partial results on cancellation, including a stop during the last batch.
  `gui.growth_files` reads or atomically saves an editor draft on a worker.
  Opening replaces the text in a single undoable edit only after all checks finish.
  `GrowthLookup` processes large pasted drafts in the background and prepares both
  directions for a saved pair. The accepted preview retains its input identities
  so that changing direction or rescanning keeps the original limit files protected.
  `gui.growth_navigation.RuleNavigator` indexes exceeded and unknown rows in input
  order. It uses `GrowthRule.line` and Qt document blocks to select the original
  size or folder in the draft, even after blanks or path normalization.
  `core.growth_input` splits bounded groups at complete line endings. The input
  stays in memory but a bad first line never creates a list for the rest of the file.
  `gui.growth_editor.LimitEditor` folds runs of empty lines in large files and pastes.
  A Qt character property identifies a folded line through undo and redo. The editor
  maps source lines to visible blocks and restores the blanks for copying and saving.
  `gui.change_selection` captures the original paths of selected rows in display order.
  Filter changes restore only surviving rows from the same comparison. The live table and
  tile view share this selection. Their file menu targets the clicked item alone.
  `gui.growth_selection` checks multi-folder additions in short event-loop turns. It
  keeps existing rules and lets the editor append the new ones as one undoable edit.
  A closed editor or a newer draft discards an outstanding selection.
  With `--ci-summary`, the CLI emits one aggregate record from an explicit set of fields
  and replaces argument and I/O diagnostics with fixed error codes. For an initial scan,
  `scan_summary` is emitted after requested exports succeed and separates known bytes
  from incomplete totals. For a comparison without row exports, `comparison_summary`
  counts filtered changes directly, skipping the ranked preview. The CI runner controls
  any logging of the command line itself.
- **Project and tool inventories.** `projects` and `dev-tools` consume the same recorded
  tree and coverage as the scan summary. Project accounts fold into their parents before
  ranking. Only the outermost matching rows enter totals. The CSV marks them with
  `included_in_totals`. Tool grouping stops at each outermost recognised store before
  applying tool filters. Eligibility for manual review continues to use `find_reviewable`.
  Both dialogs run traversal and CSV writes on workers, discard outdated results and
  protect comparison inputs at file selection and publication. The CLI can also write both
  inventories with `scan --projects-csv … --project-locations-csv … --dev-tools-csv …` in the same scan.
  The dialog uses one `ProjectInventory.as_of` timestamp for age checks across filters,
  index queries and exports. Reopening the dialog starts a new inventory. The dialog
  asks for an optional `ProjectIndex` with the first inventory. Each recorded
  project refers to its nearest parent by discovery order. Further filters recompute
  disjoint totals and rankings from these records. Independent heaps keep the largest
  1,000 review candidates and up to 100 Git and generated paths. The CLI requests
  `review_limit=0` to skip the dialog's node list. Location previews and CSV rows keep
  their own limits. A completed child can pass its heap to an empty parent. Other nested heaps merge into
  the parent while full counts and sizes travel separately. Ranking by reviewable size
  uses all eligible bytes. The eligible-only filter takes its path preview from the
  candidate heap and excludes empty matches before ranking. A location belongs to one outermost matching
  scope and retains its nearest detected project. The optional location CSV streams at
  discovery time, independently of both preview limits. An eligible descendant qualifies
  every enclosing project that passed the other filters. Project summaries stream as each
  account closes. The location view navigates to recorded nodes.
  Project review still uses the central review queue. Either 4,096 projects or 16,384
  combined review and location references can fit in the index. Above either limit,
  the next query walks the recorded tree again.
  Neither the CLI nor the ordinary `projects()` API builds the index by default.
  For `projects --ci-summary` and `dev-tools --ci-summary` the CLI emits coverage and
  aggregate counts after any requested CSV writes. It skips building JSON rows and
  limits the project preview to one internal row without locations. An interrupted
  report has null inventory totals and the ordinary cancellation status.
  Adding `--inventories` to a live `scan --ci-summary` reuses the recorded tree and the
  same project and store traversals as the optional CSV files. This extra field describes
  only the current scan, independent of the comparison's change filters and earlier coverage.
  Both paths into the CLI call `project_counts` and `tool_counts` for the same numeric schema.
  The shared outer-store walk keeps an iterator for each branching ancestor. A report
  that needs only tool totals uses `summarise_tools` to accumulate sizes, counts and gaps
  without collecting or sorting store nodes. When CSV needs those nodes, the same
  `ToolSummary` comes from the completed groups. A stopped traversal discards its counters.
  `scan --inventory-html` uses those same traversals even with CSV exports, CI counts and
  a comparison in one command. `InventoryPage.from_results` reduces both inventories to
  immutable counters and built-in tool keys. The script-free page shows exact sizes and
  tool names. Its writer receives no scanned nodes, commands, filters or project names.
  The window passes its current cleanup policy and coverage into `prepare_inventory` on
  `ReportWorker`. This route skips detailed report tables and chart capture. Both routes
  use the standard output guard and an atomic file replacement.
  The optional `scan --policy` uses the same policy loader as `projects` and `cleanup`.
  It captures the input identity when reading, validates targets before and after scanning,
  and protects that identity alongside the baseline and growth rules at publication.
  `ToolQuery.select` filters the recorded outer stores by path and per-location size,
  then checks the remaining total per tool. The dialog keeps the original inventory and
  whole-scan coverage while a worker builds each filtered view. The view and its CSV
  share those groups. Changing filters invalidates the pending results and export action.
  Project and store filters share `InventoryFilters`. For at least 4,096 locations,
  `StoreModel` orders captured row ordinals on a worker. Only the current order reaches
  `_TableModel._apply_order`, which remaps persistent cells on the GUI thread.
- **Saved scans.** JSON with `"format": "file-tree/1"`. Older saved scans must stay readable.
  A bounded export records `max_depth`. Comparisons stop at the shallowest recorded limit.
  Folder errors mark the affected totals as unknown. A live comparison or a computer overview
  can still use fully read branches. The CLI and the Changes page pass the scan's interruption
  flag to `core.compare` so an interrupted tree with no recorded gaps yields no changes.
  Offline `compare` requires two complete inputs. With `--breakdown`, the comparison subtracts
  the sizes of visible children in each input before computing deltas. This keeps changes to
  files directly in a parent visible even when its overall size stayed the same.
  The computer overview accepts drops of local JSON paths as a copy operation.
  It checks the URLs without opening files on the UI thread. Dropped paths
  and picker selections use the same queue, in the order they were added.
  The 16 places include files waiting to be read. A depth change reuses the imported
  scans and their file identities. A burst of changes uses the latest requested depth.
  The dialog retains the displayed scans and depth until the next table is ready.
  Stop cancels the current batch and clears its queue. It restores the displayed
  inputs without reopening a file or replacing the model and its selection.
  A failed import leaves the remaining queue intact. The status area shows
  the scan limit and failed imports before the folder count. Both comparison
  dialogs display status messages as selectable, scrollable plain text.
  If aggregation fails, the dialog keeps the scans and clears the table.
  Changing depth retries the calculation with those scans.
  The overview checks earlier scans for each path within the shared depth.
  It counts the first visible occurrence and ranks it by the largest known
  size across scans. Only the top 1,000 paths need full rows for the table
  and its exports.
  The table model formats cells on demand and sorts by the original Python integers.
  The folder column uses the remaining width and keeps the tail of the path
  visible. The row header uses the current folder cell for its tooltip, including
  when the table is sorted or the folder column has scrolled out of view.
  The model tracks the sorted column by scan identity or by its role as the path or
  difference column. Removing that scan restores the original order. Export
  reads the original rows from the overview. Copy uses the visible order.
  The overview supplies a row of display text to `gui.list_transfer.ListCapture`
  using the same column formatters as the table. Other models and proxies supply individual cells
  for loaded rows. A full-width selection needs one enabled, selectable
  cell in the row. Qt decides whether a partial selection covers a row.
  Selection or model changes cancel the capture before clipboard publication.
  A dialog-owned worker formats and writes this snapshot as CSV or HTML. It checks
  the destination before writing and again before replacement. Stop leaves the
  previous file intact up to replacement. A completed save takes precedence
  over a pending stop. Closing the overview cancels outstanding work and lets
  the event loop run until the worker exits.
  The overview opens `gui.saved_changes.SavedChangesDialog` with the same loaded scans.
  Its worker takes two complete scans, computes their common depth and passes
  `iter_saved_changes` to `collect_changes`. Neither the overview's depth nor its row
  limit restricts the comparison. The iterator tracks how many older keys remain.
  Each shared key and each removal reduces that count by one. Once it reaches
  zero, the iterator can stop looking for removals. A preview keeps the largest
  1,000 matches by absolute change. If the preview contains every match, the
  request retains that immutable report.
  The worker exports its ranked rows directly, even if the user sorts the table.
  A new preview or a change to the pair or filters discards the previous report.
  For larger exports the worker sorts batches of up to 8,192 matches in memory.
  Only the first 1,000 changes in each batch can enter the merged preview.
  For the remaining changes the worker keeps just the path and the two sizes in separate lists.
  It checks for cancellation between batches, then merges every match into the atomic CSV writer.
  The workers return error text or a translation key. They keep exceptions and
  tracebacks out of the result. A failed preview leaves no rows to export. A failed
  export leaves the preview available for another attempt. Both dialogs use
  `ReportTargetError` to distinguish rejected destinations from failures in
  calculation, formatting or writing.
  The overview retains the imported JSON file's identity when the user renames its label.
  The CLI and both dialogs check report destinations with `core.export.check_report_target`.
  This protects every loaded scan, including those outside the selected pair, against
  replacement through its filename or a hard link. Both dialogs include the workspace's
  active comparison files alongside their own inputs for the lifetime of each export.
  History, growth reports and comparisons build keys one name at a time with `core.compare.child_key`.
  This preserves literal backslashes in names from POSIX scans.
- **Windows of the program used from other code.** Closing is asynchronous. Keep a `MainWindow` until it
  emits `shutdown_finished`; do not delete it straight after `close()`.
- **`--background`.** It hides the window only if the user turned the monitor on and a tray exists. It never
  turns monitoring on.
- **Autostart and Explorer entries.** They carry FileTree's own marker, and only entries with that marker
  are changed or removed.
- **Network.** The only automatic request is the daily release check on PyPI (`core/updates.py`). Error logs and
  the problem report are never sent.
- **Releases.** Merging a pull request into `main` starts `.github/workflows/release.yml`: it raises the
  version, builds every platform, publishes to PyPI and attaches the packages to a GitHub release.
- **Website.** `tools/build_site.py` builds static pages from `site/content/`, and
  `.github/workflows/pages.yml` publishes them.

## 7. Design constraints

- **Nothing is removed without a confirmation**, and nothing that changed since the scan is touched.
- **Links are never followed.** Unreadable folders are recorded and make the result incomplete; an unknown
  size is never shown as zero.
- **No recursion over the tree.** Deep folders must not reach Python's recursion limit.
- **Workers give way to the window**, and no thread is ever killed.
- **Files FileTree writes** go to a temporary file first and are then moved into place.
- **Memory** is counted per entry, because a drive can hold millions. `Node` stays small, and only the root
  stores a full path.
- **Measure before optimising**, and keep the numbers next to the code they justify. Current measurements
  are in the [design notes](docs/design-notes.md#measurements).

## 8. When to update this file

Update it in the same commit when a layer, an entry point, a main flow, an extension point, a constraint or
a boundary in §6 changes. Keep it short: details of a single part go to the
[design notes](docs/design-notes.md), what a user sees goes to the [guide](docs/guide.md), and the record of
the change goes to [docs/updates](docs/updates/README.md).
