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
| Scan | `scanner.py`, `node.py`, `native_scan.py`, `mft_scan.py`, `multi_scan.py`, `exclusions.py`, `allocation.py` | `window_scans.py`, `scan_worker.py`, `scan_bar.py`, `live_refresh.py` |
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
| History and budgets | `history.py`, `compare.py`, `live_compare.py`, `folder_budgets.py`, `forecast.py` | `history.py`, `changes_panel.py`, `live_compare.py`, `folder_budget_store.py`, `forecast.py` |
| Background work | `background.py`, `automation.py`, `recurring.py`, `task_registry.py` | `background_monitor.py`, `task_center.py`, `task_sources.py` |
| Drives and programs | `disks.py`, `programs.py`, `leftovers.py`, `projects.py`, `dev_tools.py`, `virtual_disks.py` | `volumes.py`, `disks_dialog.py`, `programs.py`, `projects.py`, `virtual_disks.py` |
| Scan reports | `report.py`, `report_page.py`; `report_files.py` outside the core | `report_dialog.py`, `report_export.py` |
| Errors and problem reports | `run_log.py` | `diagnostics.py`, `problem_report.py` |
| Look and language | `formatting.py` | `themes.py`, `fluent_style.py`, `text_scale.py`, `i18n.py`, `strings/` |

## 3. Entry points and public interfaces

| Start with | Goes to | Result |
|---|---|---|
| `je-file-tree [folder]`, `python -m je_file_tree`, `python start_file_tree.py` | `gui.app.run` | Opens the window and scans the folder if one is given |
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

### Showing results

Models such as `FolderTreeModel` wrap the scanned `Node` objects and never copy the tree; rows are created
when they are needed. Charts are laid out with a limit on the number of shapes and drawn once into a cached
picture. Selecting an entry in one place selects it everywhere.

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
order. Consecutive matches with the same parent can reuse a directory prefix.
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
