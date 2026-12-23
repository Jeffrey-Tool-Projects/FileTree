# FileTree design notes

How each part works in detail, why it was built that way, and what was measured. Start with the [architecture overview](../architecture.md); come here for the part you are about to change. What a user sees is in the [guide](guide.md) and the [technical notes](technical-notes.md).

Each note was written with the change it describes; `U-…` numbers point to the record in [docs/updates](updates/README.md). When you change a part, correct its note here in the same commit. Where a note and the code disagree, the code and its tests decide.

**Contents**

- [Scanning](#scanning)
- [Capacity accounting](#capacity-accounting)
- [Folder tree, lists and copying](#folder-tree-lists-and-copying)
- [Window, navigation and appearance](#window-navigation-and-appearance)
- [Charts, exports and printing](#charts-exports-and-printing)
- [Search](#search)
- [Clean-up suggestions](#clean-up-suggestions)
- [Removing and restoring entries](#removing-and-restoring-entries)
- [Duplicates and similar files](#duplicates-and-similar-files)
- [Media](#media)
- [Renaming, moving, copying and archives](#renaming-moving-copying-and-archives)
- [History, comparison and budgets](#history-comparison-and-budgets)
- [Background work](#background-work)
- [Drives, programs and other tools](#drives-programs-and-other-tools)
- [Network and path boundaries](#network-and-path-boundaries)
- [Building and releasing](#building-and-releasing)
- [Continuous integration and validation tools](#continuous-integration-and-validation-tools)

## Scanning

### Crawl, threads and pacing

**Scan.** `MainWindow.start_scan` opens the results page with its `ScanBar` and starts a `ScanWorker` (a
`QThread`) running `scan()`: worker threads (default 4, measured) share one stack of folders; each lists a
folder with `os.scandir`, turns entries into `Node`s without following links, and pushes subfolders back.
Folders matching `ScanOptions.exclude` (`exclusions.exclusion_test`: name patterns, or one folder by path;
the setting `exclusions`) are listed with `error == EXCLUDED`, size 0, and never read or counted as folders.
A file's size on disk (`Node.allocated`) comes from `allocation.allocation_for(root)`: `st_blocks` on POSIX;
on Windows by default the size rounded up to the volume's clusters, the system asked for compressed or sparse
files, 0 for files whose data is elsewhere (cloud placeholders, offline), never opening those.
Each finished folder's files are added to the running totals of every folder above it. The root is handed
out first (`started`), so `FolderTreeModel` shows the tree in live mode while it grows: each folder's
children are a sorted copy frozen until the next `refresh()` (a layout change that moves persistent indexes,
so expanded folders, selection and scroll position survive). `gui.live_refresh.LiveRefresh` calls it every
700 ms at the fastest; each call is timed until the event loop is about to wait, and the next one waits four
times that, up to 5 s, so live refreshes take at most about a fifth of the window's time however many rows
are expanded (U-20261118-01). A tick whose shown folders keep their members, sorted order and child presence
only notifies the root row and repaints the visible tree (U-20261017-76, U-20261118-01). The
calling thread reports progress about ten times a second and watches the cancel event. When every folder
is read, totals are added up again bottom-up and children sorted largest first; `analyse()` (largest
files, per-type totals) runs still off the GUI thread and `succeeded(ScanOutcome)` ends live mode. Stop
raises `ScanCancelledError` carrying the partial tree (unread folders marked `NOT_SCANNED`), shown as an
incomplete outcome. Signals of a replaced worker are ignored.

**Scan threads follow processor use.** `ScanOptions.adaptive` (the window's **Adjust scan threads to
processor use**, on by default, kept in `QSettings` as `auto_cpu`) makes `ScanOptions.workers` an upper
limit. `core.cpu_load.WorkerGovernor` reads whole-machine processor time (`GetSystemTimes`, `/proc/stat`),
subtracts this process's own, and allows about as many reading threads as other programs leave processors
free, from one to `workers`, moving one step per half-second reading. `_Crawler.run` asks it on its
progress loop and `_take` hands out a folder only while fewer than that many are being read; reads under
way always finish. Without a reading (macOS, BSD, a refused call) the chosen number is used. The field is
excluded from comparing `ScanOptions`: presets, workspace templates and restart hand-offs do not carry
it. Measurements are in `core/cpu_load.py`.

Scan workers transfer their first failure from priority setup/cleanup, pacing, reading or merging to
the caller after all owned threads join. Each taken task releases its busy count exactly once;
failure takes precedence over cancellation. The GUI terminal boundary logs unexpected exceptions
and emits one failure even during partial-result analysis; CLI errors retain its JSON/exit-3 protocol.
Local compaction path validation precedes pinning and keeps extended drive namespaces unchanged
through native opening, rejecting UNC/device/relative forms. Explorer is resolved through the native
Windows directory API, and quoted trailing backslashes are escaped.

Pool startup records each successfully started thread inside the same guarded run scope. If a later
start or calling-thread progress callback fails, stop dispatch and join the already started subset;
never attempt to join an unstarted thread or overwrite an earlier recorded worker failure.
Virtual-disk dialogs also retire their optional header worker immediately after an explicit joined
shutdown. A queued finished callback is idempotent; closing readiness does not depend on its delivery.

`scan(..., pause=event)` checks the pause event while crawler workers wait for their next folder.
In-flight reads finish, progress callbacks and live refresh continue, cancellation bypasses the pause,
and resuming retains the same nodes and totals. `ScanWorker` owns the event; the scan bar forwards
Pause/Resume through MainWindow. Its analysis phase disables pause and all workers still join on close.

`ScanOptions.gentle` lowers CPU and I/O priority only inside disposable crawler threads via
`core.priority`: Windows background mode (restored at exit), Linux per-thread nice / ioprio_set.
Errors and unsupported platforms are returned in `ScanResult.warnings`, separate from file coverage.
MainWindow persists the opt-in setting and shows warnings; CLI/scale measurements accept `--gentle`.
The GUI and reusable caller threads never receive priority changes.

MainWindow validates persisted scan concurrency (1–32, existing CPU-bounded default on invalid values) and
passes it through the shared ScanOptions factory for full and branch scans. Changes affect only
subsequent workers; welcome text explains UNC account/coverage behavior without initiating network I/O.

Scans start only on a user request (U-20261114-18): opening/dropping a folder, Rescan, a branch
rescan, or the FollowChanges opt-in above. Source operations never start one. Approved Trash and
permanent-delete batches update the tree in place (`ResultsView.forget`), with counted hard-link totals
planned by the operation worker (`core.hard_links.plan_hard_links`, `without=` the removed entries) and
applied with them; a branch rescan of a counted scan recounts the whole tree on a `CountWorker`. Every other change (path
moves, verified copies, duplicate links, compression, virtual-disk compaction, Undo restores, batches
with skipped/failed/refused entries) goes through `MainWindow._mark_changed`,
which merges the outermost changed folders into `_trash_rescans` and shows `gui.refresh_notice`
above the results. `MainWindow.refresh_changed` (the notice button) is the only caller that sets
`_refreshing`; `_rescan_after_trash` reads the queued folders through `rescan_folder` only while that
flag or FollowChanges is on, so later dialog closes, Undo expiry and scan endings no longer trigger
scans. Compression scopes keep their per-file allocation request in `_exact_rescans`. A whole scan
or shutdown clears the queue; Stop during a requested refresh leaves the remaining folders on offer.

Scan integration contract: `MainWindow.start_scan` returns after dispatch or queues the latest replacement;
folder errors are delivered asynchronously. `WelcomePage.drives_changed` publishes availability; the
ready-drive action uses `drive_rows` snapshots, while every scan revalidates its actual root independently.
`ThreadFence` invokes its continuation once on the GUI thread only after captured workers join; it grants
no source-operation approval and never starts a canceled replacement.

Source handoff contract: MainWindow.pending_source_workers cancels gentle scans and native change
readers across its operation-group tabs without a blocking join, and returns retained threads.
WorkerDialog forwards this dependency
provider to its owner; queue_worker waits for captured source readers and prior child workers before
checking the current request. Main-window branch scans, Trash, Undo and approved bin work use this
same gate. A discarded queued branch/Trash/Undo request clears its controller through a terminal
continuation without starting native execution or writing an approval journal. Native operation results
pass through after_threads before reporting and releasing their source-operation ownership.

For adaptive folder walks, _Crawler passes the root snapshot device to storage_kind once before creating threads. The CPU governor and thread pool use the same device ceiling bounded by the user's choice. Fixed workers and MFT table reads bypass the device probe.

All three scanner readers share _FolderRead.entries to check for cancellation while converting entries. A cancelled batch keeps only the processed prefix, propagates PARTIAL_FOLDER and leaves queued subfolders unread. OS calls and acquisition of native row buffers remain synchronous within the background worker.

Each ScanWorker owns a ScanFocus. The live tree publishes a node reference, never a path to open. Both the folder crawler and table walk may only promote a key already present in their pending dictionaries. Other entries keep depth-first order and their original paths or table references.

memory_load samples available physical memory from Windows GlobalMemoryStatusEx or Linux MemAvailable. Adaptive folder and media admission use 128 MiB per concurrent reader as a scheduling threshold. AnalysisQueue uses 512 MiB per simultaneous inventory and samples outside the queue lock. Both allow at least one job. Missing readings leave existing ceilings intact. These thresholds do not bound the size of the retained scan tree. `core/low_memory.py` is the user's low-memory mode: `limit_scan` caps new scans at two adaptive readers without file times, owners or the drive-table reader (identity snapshots stay), the window resizes `INVENTORIES` to one slot (`AnalysisQueue.resize`; admitted readers keep theirs) and `media_gallery.set_icon_budget` lowers decoded thumbnails to 16 MiB. `ScanControls.chosen_scan_options` keeps the user's own choices for presets, settings exports, restarts and workspace state; only `_scan_options` applies the limits.

**Background work gives way.** In CPython one thread runs Python at a time, and every call Qt makes into
Python (each cell the folder tree paints, every event handler) needs that lock, so a worker walking the
tree used to make the window queue behind it. `core.pacing.WINDOW` is a gate: `scan_worker.pace_workers`
(called once by `app.main`) closes it when the GUI thread's event loop wakes (`awake`) and opens it when the
loop is about to wait (`aboutToBlock`). Every walk over the tree calls `pacing.give_way()` once per folder
(the scan's workers, `_add_up`, the analysis, clean-up, search, compare, export, each file hashed), which
waits while the gate is closed, at most `PAUSE_LIMIT` (50 ms) and never on the thread that closed it, so
nothing can hang on it. A pass over a list built from the tree paces too, every `node.PACE_EVERY` (256)
entries: `outermost(..., pace=give_way)` and clean-up's emptiness pass held the window 0.3 s (U-20261119-06).
A folder of more than 256 entries is added up, sorted (`scanner._sort_size_first`) and matched by clean-up
a page at a time too: one folder of 41,610 entries took 42 ms to add up and 100 ms to match (U-20261119-07).
nothing can hang on it. Emergency/destruction joins go through `scan_worker.wait_for`, which opens the
gate first. Normal whole-root scan replacement uses `worker_lifecycle.ThreadFence`: GUI-owned timers poll
`QThread.wait(0)` until owned scans/watchers/gentle work have fully joined, then dispatch only the latest
request. Pending replacements retain the ordinary scan/source-operation exclusion and Stop discards them.
Old workers stay owned until joining; no thread is terminated. A page or dialog taken away while its reader may
still run is deleted through `worker_lifecycle.retire_widget`, after that thread has joined: Qt ends the whole
program when a running QThread is destroyed. Background receipts are finalized before
foreground dispatch. Folder validation runs in ScanWorker. Welcome DriveWorker discovers volumes once
per coalesced request, first when the page is shown (never from its constructor), and publishes immutable scalar DriveSnapshot values; language/unit/action updates
render the cache without storage I/O. Tab destruction still cancels/joins these owned workers.

### Native folder reader and NTFS file table

`ScanResult.reader` records how a scan read its folders (`table`, `native`, `python`) and, for a
Windows scan that fell back to Python, `slow_reason`/`slow_detail`: a scanner code (`options`,
`layout`, `volume`) or `native_scan.status()` (`missing`, `incompatible` with the interpreter and its
import message, `refused`, `disabled`). Multi-root scans keep the first slow drive's reason; the results
page shows it without querying anything.
`MainWindow` keeps lists of removal workers (`_trash_workers`, `_delete_workers`): removals of
non-overlapping entries run together across tabs (`removal_blocked`, `_already_removing`, by path), and
`OperationProgress.track/move/end` sums them. `core.permanent_delete.Approval` carries the question's read-only choice to the worker.
Outcome journal records are written in batches
(`JournalBatch`); approvals are still written before anything is removed.
`core/trash_items.py` lists the current user's bin of one drive without touching it: Windows `$I`
receipts in `<drive>\$Recycle.Bin\<SID>` (SID from the process token), freedesktop `.trashinfo`
records, or the plain macOS Trash; receipts without their payload are counted as orphans.
`gui/trash_view.py` shows it from *Recycle Bins*. `core/bin_restore.py` puts items back that FileTree did not
move there: the receipt names the original path, and the payload, the receipt and the original folder are
captured before the question (`check_items`), so the restore of Undo (`windows_restore`, `trash_restore`) checks
the same things again. A refusal carries a reason from `REASONS`; anything else is the system's own words.
`gui/put_back.py` owns the check, both questions and the `UndoWorker` (journal reason `put_back`); an approved
restore keeps its windows open, and `BinDialog` neither empties nor closes beside it. `gui/trash_retry.py` rescans entries a Trash move
kept as changed and calls `MainWindow.move_to_trash` again. `gui/notices.py` opens warnings and
reports beside the window without blocking; tests route them to the modal calls they patch.
`cards.py` gives every flat result list one card look: a model answers `TILE_ROLE` with a `Tile`
(`_TableModel.tile`), `RowTileDelegate` paints it, and `CardSwitch` puts a tile `QListView` beside the
table that shares its model and selection model, forwards its activation signals and is its focus
proxy, so callers keep working with the table. `entry_tiles.py` maps scanned entries to icons and
colours; `icon_tile.IconTile` is the card button of the start page and the highlights, painted by the same
`cards.paint_card`. `CardSwitch` opens the lists in `TABLE_FIRST` (largest files, unreadable paths, types,
ages) as tables and gives tiles a `tile_sort.TileSort` that drives the table's own sort indicator.
`semantic_colours` holds the colours that carry meaning (danger, folder, drive, tools, places); palettes that
encode data stay in their modules, and a test refuses colour literals anywhere else. `problem_menu` is the
Unreadable list's menu over recorded paths; `announce` sends finished scans, removals and scan problems to
screen readers as accessibility announcements; `media_retranslate` re-labels an open media page.
`folder_contents.FolderContents` shows the open folder as tiles (a `QListView` in icon mode painted by
`entry_tiles.EntryTileDelegate`) or as details (a second `QTreeView`); both are views of the tree's own
`FolderTreeModel` with their root index set to the open folder: no copy, lazy rows and *show more* pages as in the tree, columns
shared through `TreeColumns.add_view` and the sort indicator mirrored. Selecting a row there selects
the entry in the tree (and so in every view); selecting in the tree opens the entry's folder there. A
removal, branch rescan or refill calls `FolderContents.follow`, which falls back to the nearest folder
still in the scan. `ResultsView.restore_splitter` restores a valid saved three-pane state before first
display and marks the initial layout established, preserving saved proportions while disabling legacy
pane collapse; a state with another pane count (the former two-pane page) is refused and the first
display divides the page afresh. The welcome content
scrolls; an explicit path Scan button and Enter share
one enabled condition under the existing operation guard. `scan_bar.py` owns only a visible-page
one-second elapsed timer and a plain-text elided path; cooperative pause/analysis/stop feedback does
not join workers or query native storage. New presentation work is bounded, stays on the GUI thread
and uses captured data; source operations, worker ownership and the factory contracts remain unchanged.
`ThreadFence` zero-time joins preserve the current GUI pacing gate; only blocking `wait_for` opens
it explicitly. Nonblocking retirement must not let background traversal compete with an active GUI
event. Normal dispatcher idle transitions still release workers between events.

`je_file_tree/_native.cpp` (built by `setup.py` as the optional `je_file_tree._native`, Windows only,
stable ABI for Python 3.11+, static C++ runtime, imports only `python3.dll` and `KERNEL32.dll`) lists
one folder and reads each entry's metadata with the interpreter lock released, so the scanner's worker
threads overlap. It is read-only. `core.native_scan.reader()` hands it out only after its packed
snapshots equal `pack_snapshot(os.lstat(path))` on this interpreter and system (once per process,
choosing the one-call query of Windows 11 24H2, the handle query, or the handle query with the short
volume and file numbers Python 3.11 reports, and which time is `st_ctime`), and
`native_scan.agrees_on(root)` repeats the comparison for the folder each scan starts from, because
another volume or file system may identify files differently;
`FILE_TREE_NATIVE_SCAN=0`, a missing module or a disagreement mean the Python reader, with the same
tree. `scanner._read_native` builds plain files and folders from the rows; reparse points, sparse/
compressed/cloud files and anything the module could not read go through `_entry_node` as before, and
scans that capture Windows owners or exact allocation stay entirely in Python. Measured on 80,000
small files (warm cache, 8 logical processors): Python 2.70 s with 4 threads, native 0.93 s. Tests run
on the Python reader (their seams are `os.scandir` and `MountSurvey.listing`);
`test/test_native_scan.py` proves both readers record identical trees. Build it for development with
`python setup.py build_ext --inplace`; without a compiler everything works, only slower. The Windows
test jobs install the hash-locked backend (`.github/requirements/native.txt`), build the module and
run `tools/require_native_reader.py`, which fails when the scanner would still read in Python, so the
parity tests cannot be skipped unnoticed (`test/test_native_build.py`). `MANIFEST.in` puts the source
into the sdist, which is built on Linux where `setup.py` declares no extension. A release builds a
second wheel on Windows (`build-windows-wheel` in `release.yml`, tag `cp311-abi3-win_amd64`) that
`tools/check_native_wheel.py` installs into a fresh environment before `publish-pypi` uploads it beside
the pure wheel and the sdist; the job that builds it never holds the PyPI token. The Nuitka jobs
(`release.yml` and `build.yml`) build and require the module before compiling and require it again
inside the stand-alone folder (`require_native_reader --compiled`).

**Passes over a finished tree may be native.** After a scan the worker walks the tree for the summary, the
capacity ledger and the saved history; on a whole drive those loops took as long as the scan.
`core.native_tree.function(name)` hands out the optional `_native` function for a pass, or None (other
systems, no module, an older module, `FILE_TREE_NATIVE_TREE=0`), and each caller keeps the Python code it
stands in for: `analysis._native_summary` beside `_files_and_extensions`, `capacity._survey` beside
`_Counts.add`, `export.folder_json_pieces` beside `_folder_json`, and `export._iso_time` asking
`local_time_text` first. Every native pass does a bounded batch per call (`native_tree.BATCH`), so the
caller still looks at its cancel event and calls `give_way()` in between, and must produce exactly what
the Python code produces: `test/test_native_tree.py` compares the two, and `test/conftest.py` keeps every
other test on the Python passes. Local time is formatted with the C runtime functions `time.localtime`
itself uses, taken from the runtime library loaded in the process. Measurements: docs/updates
U-20261115-10.

**NTFS drives are read from their file table.** With `ScanOptions.mft` (the window's **Read NTFS drives
from the file table**, on by default, `QSettings` key `mft_scan`) and a scan that starts at a folder of a
lettered drive, `scanner._table_for` asks `core.mft_scan.open_table`. `MainWindow.rescan_folder`
clears the flag for one folder of a finished scan, which is listed so that it shows what just changed. It has `_native.mft_open` read
and index the master file table (four reading threads, read-only volume and `$MFT` handles) and returns
a `Table` whose rows, by file reference, have the native folder reader's format. `scanner._TableWalk`
builds the tree from them on the calling thread, without the crawler's workers, queue and governor,
which exist to overlap waits on the file system; it applies the rules of `_read_native` (hidden and
excluded entries, cluster rounding, running totals for the tree shown meanwhile) and honours cancel,
pause, progress and gentle priority itself. Rows carry snapshots built like those of a query; reparse
points and records without complete metadata are "ask Python" rows handled by `_entry_node`, and a
plain folder among them is read from the table by its current reference. `open_table` answers
None, and folders are listed, unless the path is on a lettered drive, the folder is a drive root or not
small (`is_small`: a listing probe bounded by 20,000 entries and half a second), the volume is NTFS and
readable (administrator), no record failed its update-sequence check and the table's snapshot of the starting
folder equals `os.lstat` (which also refuses a folder reached through a link or mounted volume). Operation checks are unchanged: they compare a fresh `os.lstat` with the recorded snapshot.
The table can describe folders the account may not list. Measurements: `core/mft_scan.py` and
docs/updates U-20261115-05.

The Python folder reader consumes each directory entry inside the pinned listing context. It stages only nodes and aggregates, committing the children after the context exits. A failed iterator discards the staged folder queue and counters.

Ordinary Windows os.DirEntry metadata always passes through no-follow os.lstat even when a cached
ID is valid, because enumeration can omit NTFS internal attributes. Full attributes remain in
NodeSnapshot for later native path validation; denied paths retain ordinary errors.
Non-DirEntry audited adapters retain their already checked metadata. POSIX caching/missing-ID
fallback remain unchanged. Owned 10k-file/1k-folder one-worker measurements retain baseline and
path-authority medians in docs/updates/scan-20261008-path-authority.json; no speed claim is made.

Directory workers and the NTFS table walk keep equal immutable values as one object (`scanner._SharedValues`): basenames, non-zero `modified` floats within a folder, and `size`/`allocated` ints above the small-int cache. Each pool belongs to one worker and one scan; names are capped at the smaller of 16,384 and the worker's share of 65,536 keys (amounts at twice that) and start over before the next folder once full, and the time pool starts over every folder. Native and table rows are released as they are taken (`_drain`), names and times are shared before each node is built, and the Python reader shares after the folder is read. Interrupted and oversized listings bypass sharing. A value is only replaced by an equal object of the same type; no path normalization, snapshot sharing or change to any identity check is involved.

`Node` has twelve slots (128 bytes, one CPython 16-byte size class below 144): `owner`, `accounting` and `is_link` are properties over one `_extra` slot holding the owner itself, or a private record only on links and counted nodes. Constructor arguments, `dataclasses.replace`, copying, pickling and `repr` behave as with separate fields; reading `is_link` costs a property call in whole-tree passes (U-20261217-98).

### Several roots and imported lists

`core.multi_scan.scan_roots` assembles up to 256 sequential normal crawler results under an empty-
named pathless virtual Node (no extra per-node field). Exact duplicate/ordinary overlaps collapse,
while native mount boundaries or different-device subfolders preserve explicit independent scopes.
Each physical child keeps its full absolute name; descendants retain actual paths. Live callbacks
attach the real roots, join normal workers and aggregate totals without reordering pending slots.
Failed roots retain errors, cancellation retains active/pending coverage, and hard-link accounting
is applied once across the combined tree. Virtual capacity has observed allocation but no summed
OS total/free/remainder; source operations refuse virtual scope. JSON adds a validated virtual
marker and SavedScan.root=None, CSV/report leave the root path blank. History refuses a virtual
root before touching storage. ScanWorker captures either one path or an immutable root tuple and
saves per-source history after a combined scan. MainWindow offers a bounded literal folder dialog
and a welcome ready-drive action, owns cancellation/join/rescan for the captured roots, and keeps
combined views read-only. Display helpers translate only the pathless root; menus, cleanup,
duplicate linking, copying, compression and compaction never derive authority from that label.
All four charts, search, exports and saved comparison preserve actual child paths. CLI --also
routes through the same API and adds actual roots while leaving virtual root/OS capacity null.

`core.csv_import.import_csv` turns a WizTree or FileTree CSV export into a `ScanResult` whose root is
virtual (path None) and whose nodes carry no snapshot, `reader == IMPORTED_READER`. `gui.csv_open.CsvOpener`
reads and analyses it on a `CsvWorker` and hands it to `show_imported`; snapshot checks in every file
operation refuse its entries, the virtual root hides move/removal, and `rescan_folder` ignores it. Starting a
scan stops a list still being read; a list finishing while a scan or file operation runs is dropped. A POSIX
root `/` becomes the top folder `\`; local times Windows cannot convert (before 1970) use today's offset.

### Rescanning a folder and following changes

**Rescan one folder.** The context menu's *Rescan this folder* runs a `ScanWorker` on that branch alone,
then `FolderTreeModel.replace` swaps it in (`Node.replace_with` corrects every total above it; persistent
indexes inside the old branch are dropped, the rest follow their nodes) and an `AnalyseWorker` recomputes
the largest files and per-type and per-age totals of the whole tree off the GUI thread.

`core.change_watch` captures complete physical metadata scopes on a worker, capped at one million
folders and 65,536 shared inodes. `windows_watch` reads only existing NTFS USN journals and uses
one recursive overlapped directory handle when unavailable; partial shared-file roots refuse that
fallback because external aliases are not covered. `linux_watch` uses one inotify descriptor with
anchored folder and captured shared-inode watches, exposing kernel limit failures. `mac_watch`
runs one FSEvents stream on the scanned folder (U-20261120-03): it reports folders, says when it
dropped events (whole root) or could not keep up (that folder, read whole), and, like the directory
handle, refuses partial roots with shared files because outside names are not reported. Bounded events
map to captured folder paths; overflow/gaps request full scans, malformed records fail visibly.
Native cancellation joins outstanding Windows I/O before freeing storage. Notifications are
observational rescan requests and never operation authority. Reviewed native CI confirms ordinary
and outside-alias events on both Windows USN and Linux inotify, with source preservation/joined cancellation.

`gui.change_watch.FollowChanges` owns one default-off monitor per result tab (U-20261120-01). A
`CaptureWorker` (a child thread, so scans and operations wait for it) reads the tree once for the
`WatchScope`; a `ChangeWorker` runs the native feed over it and coalesces events under a lock, so Qt
signal queues stay bounded. The feed reads nothing of the tree and has no Qt parent, so a folder is
read again while it keeps reporting (`queue_worker(readers=...)` lets a scan wait only for the
readers it stopped itself). A report names the folder whose own entries changed (`ChangeBatch.folders`),
or, past `MAX_CHANGED`, the folder holding many changes, read whole (`ChangeBatch.trees`). The
quarter-second timer (changes coalesced for half a second) defers during scans/analysis, source reviews, modal questions and Undo offers, maps
each path to the deepest scanned folder (`core.node.folder_holding`) and hands them all to
`gui.folder_refresh`: one `ListingWorker` lists each folder with `ScanOptions.keep` (its read
subfolders, by name and identity, stay unread) and `core.refresh.refill` puts the listing into the
same `Node` with the kept subfolders hung back, so a change in the scan root reads only the root's
own entries and the view keeps its place. A kept subfolder replaced meanwhile is read whole next; a
folder removed meanwhile makes its parent's listing be read. When a listing found, lost or replaced a
subfolder, or listed a file with another name, the scope is captured again (otherwise the running feed
still covers it all and carries on) and the new feed takes over only once armed; an NTFS journal feed
starts from the position held when the refresh began, so nothing between is missed, and an inotify
feed has the folders it watches newly read again once armed. Source operations (and their peers in the
OperationGroup) stop only the capture, which reads the tree (`FollowChanges.quiesce`, U-20261120-03):
the feed holds no handle that keeps an entry from moving, so it keeps reporting and the operation leaves
no gap; the scope is captured again once the operation is over. A feed lost during an operation counts
as its gap, which a finished Trash move, permanent delete or Undo withdraws (`FollowChanges.resume`), in
its tab and, through `MainWindow._tell_peers`, in every other tab of the OperationGroup, which offers only
its own folders holding the changed paths. A journal feed reads on at once while records wait, and a
file given or stripped of a name anywhere on the volume is looked up by file number (`OpenFileById`,
`FindFirstFileNameW`): only folders holding one of its names inside the scan are read. Directory
notifications use a 256 KiB buffer (64 KiB over a network). Only lost or overflowing feeds read the
whole root; there is no periodic full reconciliation. The window shows `ChangeBatch.reason` for such a
read in the status bar (`gui.change_watch.FULL_READ_REASONS`, kept in `last_full_reason`). New roots discard old data. Native failures
remain visible without retry loops; opt-out/tab close cancel/join through wait_for.

GUI Options → Follow changes is default off and persisted with `follow_changes`. Each tab owns a
CaptureWorker (reads the tree for `captured_scope`) and a ChangeWorker (`watch_scope`, one
lock-protected bounded batch); events never accumulate as Qt signals. The controller polls/coalesces
for one second, defers during source reviews/operations, scan/analysis, modal questions and live
Undo offers, then reads every reported folder's own entries again in one worker
(`scan(path, options=ScanOptions(keep=core.refresh.kept_subfolders(node)))`, then
`core.refresh.refill(node, result.root)`). `ChangeBatch.trees` (too many changes below one folder)
are read whole. The feed keeps reporting during that read; when the read found, lost or replaced a
subfolder (or listed a hard-linked file), the next feed, armed on a fresh scope, replaces it only once
ready, a journal feed reading on `since=` the held `Position`. Source operations stop only the
capture; the feed keeps reporting through them. `windows_watch.parse_usn(..., linked=set())` collects
files whose names changed so `_linked_folders` can look up their names by file number instead of
reading the whole root. Only lost events require a full-root scan; nothing reads the root on a timer. New roots discard old events; opt-out/tab close cancel and join through wait_for.
Unsupported/incomplete scopes and native errors stay visible in plain-text status, with no automatic
error retry loop. Notifications never grant mutation approval.

Normal FollowChanges.stop/configure/adopt calls retire readers without blocking; queued rearming
checks the current reader and cancellation state after old readers join. Shutdown accepts wait=False
to cancel native work before the owning window's closing fence; final destruction uses wait=True only
after the captured descendant threads have joined. History and comparison ready/failure callbacks are
identity-guarded join continuations;
they enable comparisons and publish captured saved scans only after termination. Recurring foreground
scan delivery/review validation and virtual-disk query completion use the same nonblocking join gate.

Windows journal polling still validates the watched directory and journal cursor every cycle. Empty ranges skip the payload read. A monotonic two-second deadline bounds idle mount checks, with immediate validation before resolving hard links or publishing relevant changes.

### Kept results

Opening a folder's last result (`core/last_result.py`, `core/reopen.py`, `core/windows_journal.py`, `gui/last_results.py`). Off by default, because the file holds every name; the local index below deliberately holds none.

- `ScanWorker` captures the finished tree into columns before the window gets it and writes them afterwards, so the window never waits for the disk and a later change to the tree cannot reach the file. Scans under 2 seconds are not kept.
- The place in the NTFS change journal is taken before the first folder is read. A scan from the file table, which can lag behind, is followed from a minute earlier.
- On opening, the journal since that place names the folders holding a changed entry. They are listed again in one pass (`scanner.list_folders`) and put into the tree before the window sees it. The result is then as current as a new scan; what changes meanwhile lies after the place the journal was read to.
- Hard links: a record of an added or removed name carries the folder of that name; a write is recorded under one name only. Files with several names, or with a record of a changed name, are found by file number. No name is looked up on disk, which took 2.6 ms per file (11,214 files on one system drive).
- A file held open is recorded at its first change and when it is closed. Files without a closing record are listed again each time. One opened before the journal begins can show an older size, as it does in a folder listing.
- Any doubt means a full scan: a journal that was replaced or no longer reaches back, another volume or folder at the path, a different choice of what is scanned, other rights, more than a quarter of the folders changed, or a damaged file.
- An earlier result that cannot be brought up to date is shown only when its scan took 10 seconds or more. It is dated above the results, removal waits for the running scan as always, and every operation still compares each entry with its recorded identity.
- Measured on the Windows folder (337,582 entries): scan 24.8 to 43.6 s, open 1.2 s and catch up 1.3 s with five hours of changes. Compared with a fresh scan, only four files being written at that moment differed.
- A drive written by another system leaves no record in the journal. Rescan reads everything.

### Local index

Optional local index (core/scan_index.py). ScanWorker publishes only complete single-source file fingerprints in one SQLite transaction. The most recent comparable root provides counts and added, modified and removed file totals. The worker pool batches header and hash hints under a separate lock. Every exact duplicate candidate still requires a new content read. Media readers sample completion time and CPU availability in automatic mode.

### Measurements

Scanning speed, measured on an SSD with a warm cache: 62,000 files in 0.67 s with 4 threads (1.27 s with
one); 740,000 entries in 6–8 s; analysis 0.65 s; treemap layout under 0.1 s (at most 20,000 tiles).

The window during a scan (125,000 entries, the folder tree repainted every 50 ms): 37 ms per repaint as
when idle, against 80 ms, and up to 2.1 s while the clean-up suggestions ran, before the workers gave way;
the scan itself took as long either way with an idle window (2.6 s).

Memory: about 250 bytes per entry (740,000 entries ≈ 185 MB); only the root stores a full path.

System-drive check (U-20261007-01): 2.02 million entries / 57.95 s with two workers, 634 MB resident
memory (about 301 incremental bytes/entry); 768 MiB diagnostic budget. Analysis/search about 2 s;
compact streaming folder JSON 92.8 MB / 4.33 s. Unreadable branches remain unaccounted.

With identity snapshots (U-20261007-03), the same system drive takes 207.60 s for 2.02 million entries
with two workers, 872 MB resident memory (419 incremental bytes/entry). Snapshot storage is 76 packed
bytes / 109-byte Python bytes object plus an 8-byte Node slot. Diagnostic budget: 1 GiB / 240 s.

The scale probe records the OS process high-water mark at scan completion and after optional phases. Run each trial in a fresh process because Windows PeakWorkingSetSize and POSIX ru_maxrss include earlier allocations. The cancellation budget still uses progress samples.

## Capacity accounting

### Ledger, allocation, hard links and owners

`core/capacity.py` builds a worker-computed estimated capacity ledger: OS total/used/available free,
unique allocation on the root device, hard-link overcount, included Trash allocation seen, foreign
allocation excluded and mount-boundary counts. Only complete whole-volume scans with known identities
can compute an unaccounted remainder; omitted bytes, filesystem metadata and other-volume totals remain
unknown. `gui/capacity_panel.py` shows the ledger and its limits. Tree edits invalidate it immediately;
whole-tree analysis after a branch rescan refreshes it. Replaced analysis signals are ignored and all
analysis threads are joined at close. CLI scan JSON includes the same ledger. Accuracy validation on
isolated owned NTFS/ext4/APFS volumes has passed its scoped native CI cases; independent shared/reserved bytes remain unknown. Different-device mounts are listed without
traversal. `core.mounts` reads the Linux process namespace before traversal and before publication, strictly parsing mountinfo
and decoding escaped whitespace/backslashes exactly once. The immutable directory boundary set is
rebased for ancestor aliases and shared by crawler threads. A `MountSurvey` opens each Linux directory
with O_DIRECTORY/O_NOFOLLOW and holds that descriptor through fd-based scandir and all entry stat calls.
A transient entry adapter retains original display/exclusion paths while metadata remains descriptor
relative. Per-folder mount IDs reject new same-device mounts before reading their contents. Linux 5.8+
uses libc statx with AT_EMPTY_PATH/NO_AUTOMOUNT/DONT_SYNC and only STATX_MNT_ID requested, validating
the returned mask and nonzero ID. Its fixed UAPI buffer is 256 bytes, mount ID at offset 144. Absent
libc symbol, unsupported/denied queries or missing masks fall back to checked proc fdinfo; no assumed
ID can bypass the guard. The native probe verifies both backends agree and records the active backend;
fstat device/inode checks reject replaced queued folders. Descriptors close on success, errors and stop.
Unreadable roots retain incomplete coverage. A final scope/root-mount check refuses changed namespaces
with `MountChangedError`; the GUI translates it, produces no successful outcome and writes no history.
Changes outside the selected scope are ignored. Linux requires proc mount IDs (kernel 3.15+). This
does not provide transactional consistency. Darwin also pins directory reads as described below.
Same-device boundaries are listed as links with a translated omission reason, so coverage remains
incomplete and the ledger counts those mounts without attributing their contents. An unknown table
stops before directory traversal. Explicit mount roots remain scannable. Other-platform volume reconciliation still requires validation. The isolated Linux bind case below passed CI.

Optional ScanOptions.exact_windows_allocation routes Windows allocation through no-follow
FILE_READ_ATTRIBUTES handles and FILE_STANDARD_INFO, validating full FILE_ID_INFO device/inode (or
legacy stat device/inode on Python before 3.12), size, mtime and non-link/cloud state; every handle
closes. Unknown/changed/unsupported results fall back to
the documented estimate. POSIX keeps existing stat blocks. GUI settings default off, persist and are
captured for subsequent full/branch workers. Native 9,695-file interleaved five-run medians off/on:
0.29709/0.66070 s. An owned 2 MiB XPRESS8K file with ordinary attributes/no reparse tag retained 73,728
allocated bytes on an exact rescan versus 2,097,152 default estimated bytes. Native NTFS and XPRESS8K
compression/restoration preserved SHA-256 contents with read/no-delete pins. Native compact /s followed
an owned junction outside the chosen folder, so future operations must use exact approved file paths.

`core.hard_links.account_hard_links` supplies optional once-per-observed-identity accounting after full
or interrupted scan rollup. ScanOptions.count_hard_links is off by default; ScanResult.hard_links records
alias reductions/unknowns. The survey uses existing stat snapshots (Windows already obtains missing
DirEntry identity through lstat), groups only multiple-link regular identities and refuses inconsistent
size/time/attribute/allocation records. The lexical first observed path contributes counted bytes;
others use one shared zero tuple. Node.size/allocated/counts/snapshots stay named/unchanged; separate
accounted_size/accounted_allocated fall back to named totals. A canceled survey makes no assignments;
callers must reapply after tree mutation. Shared extents and directory metadata remain unknown.
One optional accounting pointer measured 100k nodes at 222.828→230.820 bytes/entry (+8); the root and
changed folder totals allocate tuples. The root tuple marks active accounting even without aliases.
Baseline recorded-identity grouping: 9,770 files, five-run median
0.02091 s. Integrated one-worker 9,774-file interleaved scans off/on: 1.09788/1.14110 s, no extra OS query
or payload read. MainWindow persists the off-by-default option and captures it per worker. Two optional
tree columns expose counted bytes; charts and their category legends use counted weights, while file,
type, age and owner lists and parent/drive shares retain named totals. Summary.counted_categories is
computed in the existing analysis pass only when accounting is active. A counted-mode branch rescan or
completed Trash operation starts a whole-root scan, transferring contribution to surviving names;
compression's transient exact-allocation override is preserved. The captured old tree remains stable
until replacement. CSV appends counted bytes and a mode flag; folder JSON adds counted fields and a mode
flag without changing file-tree/1 or named saved-scan/history comparison. GUI HTML/XLSX reports append
counted entry and summary fields; older API label mappings retain their original columns. CLI exposes
--count-hard-links, counted totals and the accounting metadata alongside named byte totals.
`core.owners.owner_stats` traverses whole-root recorded files with cancellation/pacing, full byte/file/
owner-group counts and a 1,000-row largest-group limit. Unknown owners are separate; omitted data stays
unknown. It resolves only displayed account names on the worker and retains uid/SID on lookup failure.
`gui.users_panel` runs lazy analysis only on Users activation, owns/replaces/joins all threads, invalidates
totals after moves/branch replacement and reuses read-only numeric tables, Ctrl+C/current-list CSV.
It never assigns directory ownership to descendants or turns ownership into cleanup eligibility.
Native Windows 9,626-file interleaved five-run scans: capture off/on 0.41176/1.01844 s; aggregation/name
resolution 0.01346 s; all owners captured with one shared SID object. Results describe this fixture only.

`core.owner_id` captures regular-file POSIX uid from the existing stat, or optional Windows owner SID
through OWNER_SECURITY_INFORMATION/GetNamedSecurityInfoW with LocalFree ownership. Windows capture
skips cloud/offline/link records and rechecks no-follow metadata after querying; failures become unknown
owners without making readable content incomplete. ScanOptions.windows_owners is off by default and
captured with other options for full/branch scans. Node.owner is a shared immutable uid/SID key or None:
100k-node retention measured one slot at +8 bytes/entry versus +28 for a copied SID suffix, with a bounded
4,096-key canonical cache. Identity/operation snapshots and file timestamps are unchanged.

`ScanOptions.file_times` optionally appends two double timestamps to regular-file snapshots from the
existing stat: 76→92 bytes, with no Node slots or per-file timestamp syscall. Access/creation properties
read that suffix, while snapshot validators and live content verification compare stable identity/
size/change metadata only. Directory/link dates remain absent; POSIX ctime is not birthtime. The core
file_times query iterates recorded nodes with pacing/cancellation, a 1,000-row heap and full match/unknown
counts. It reads only the fixed NTFS policy registry value, validating DWORD bits including initialization;
disabled/unknown NTFS configuration refuses access-age matching, not creation matching. This config is
not an effective policy guarantee; POSIX/provider timestamp limits remain explicit. The GUI captures the
off-by-default option for each new full/branch worker, offers hidden tree columns and an owned modal
read-only File times query with date kind/day controls, Stop/close joining and stale-signal rejection.
Changed controls cancel/join the previous query. Exact-node activation cannot prepare cleanup. File CSV
adds optional accessed/created ISO columns (empty if absent); folder-only JSON/history is unchanged.

### Mount tables and directory listing

`core/darwin_mounts.py` implements the modern 2168-byte Darwin INODE64 statfs ABI from Apple's XNU
mount header. A private getfsstat array is bounded to 4096 entries and checked against a subsequent
count, refusing truncation/changing counts and malformed/unterminated paths. Intel uses explicit
INODE64/64 symbols; arm64 alone permits the modern unsuffixed symbols. No legacy layout is guessed.
MountSurvey now opens Darwin directories no-follow, verifies captured inode/device and fstatfs IDs,
and reads through the held descriptor. Exact mountpoint boundaries and final relevant scope/root
checks refuse changed scans without history publication; no filesystem transaction is implied.
Core remains stdlib-only, with no mount command or mutation. Buffer/refusal tests do not prove native
same-device mounts; native CI must establish the new ABI and traversal behavior. APFS failure phase
JSON additionally retains at most 64 KiB per native command stdout/stderr for actionable diagnostics.

`core/freebsd_mounts.py` adds the 2344-byte FreeBSD 12+ 64-bit statfs ABI with version 0x20140518,
bounded private getfsstat buffers and pinned fstatfs IDs. MountSurvey dispatches FreeBSD alongside
Linux/Darwin; unknown layouts and mount changes fail closed. Core remains stdlib-only.
The disposable FreeBSD 14.3 CI guest runs `tools/validate_freebsd_mounts.py`, accepting only explicit
CI/guest flags and fresh private source/target directories. Native nullfs source/target/type/FSID
are checked before normal unmount; uncertain mounts retain scratch. Static scans use one/four
workers; live mounts before opening refuse traversal, after opening retain the original descriptor
and refuse completion. Reviewed mounts-20261009-freebsd.json confirms all three cases,
source/underlying preservation and completed unmount/cleanup in native run 37808218838.
FreeBSD's null_stat rewrites st_dev to its own mount FSID: the diagnostic records actual IDs and
does not claim same-device evidence. This extends the mount contract without changing public
scan signatures or importing GUI/Qt.

`core/windows_directory.py` streams bounded FILE_ID_EXTD_DIR_INFO under ordinary scandir listing
permission, checked native file ID/volume and a no-follow handle pinned against rename/delete.
It rejects unsafe/corrupt chains, reparse/cloud directory scopes and changed identities, propagates
worker checks, and closes only its own handle. Callers must anchor ancestors. It makes no raw-volume
or privilege calls. Directory allocation is retained separately.
The experimental raw NTFS metadata audit (`core/mft.py`, `core/mft_reader.py`, `core/mft_scan.py`,
`ScanOptions.experimental_mft`, `ScanResult.backend` and their validation tools) was removed on
2026-11-14 by owner decision: on a live system volume it fell back to the ordinary scan, it was about
ten times slower, and a successful audit equalled the ordinary result by design
(docs/updates U-20261114-13 to -15). A different design, without a check per entry, reads whole drives
from the table since 2026-11-15 (see "NTFS drives are read from their file table").

## Folder tree, lists and copying

### Folder tree

**Show.** `ResultsView.show_outcome` hands the tree to `FolderTreeModel` (which wraps the `Node`s, sorts
per folder lazily, and never copies), the tables to their models, and the root to `TreemapWidget` (layout
and drawing cached in a pixmap, recomputed on resize or zoom). Selecting anything selects it in the tree and
outlines it in the treemap.

`FolderTreeModel` batches persistent-index row lookup by visible parent for selections of at least
sixteen distinct entries, storing requested file rows only. Small selections keep C list searches;
unopened branches are not visited. Index lookup verifies the current model root and active virtual
ancestors, so detached branches, foreign roots and obsolete nested archive members cannot be revived.
An existing real or virtual subtree can remain the model root without changing its original parent.
After a post-scan mutation, parents of resized entries and their ancestors retain a marker that
invalidates only their default scanner-order shortcut. Removal starts above each changed direct
parent, since its surviving children keep their relative sizes; replacement starts at the replaced
entry's parent. The model sorts marked sibling groups only when queried, retains the marker across
other column sorts, prunes detached markers and clears them on root reset. Untouched folders and
direct sibling deletions retain the original list fast path; no descendant traversal or physical
child-list rewrite is added.
Only completed-tree `sort()` emits `VerticalSortHint` on both layout signals, following the
[Qt same-parent, unchanged-membership contract](https://doc.qt.io/qtforpython-6.11/PySide6/QtCore/QAbstractItemModel.html).
Live sorts, refreshes and branch changes retain `NoLayoutChangeHint`, since their membership may change.
`hasChildren` reads an existing order snapshot or raw/archive child presence without creating a sort,
copy or presentation-group registration. Explicit live row queries freeze even initially empty groups
until refresh; merely checking the expander does not freeze an unqueried group.
Repeated row reads return an existing sorted/frozen sibling order before consulting raw/archive
children or sort metadata. Cache misses retain the lazy scanner-order shortcut. Existing root,
layout/structure and archive-preview notifications invalidate orders, including empty live snapshots.

`QTreeView` lays out every row of every expanded folder on each expand, sort and live refresh, calling
the Python model about twice per row; that dispatch alone is about 1.3–2.5 s for 150,000 rows, against
43–86 ms for a C++ model (U-20261119-02). `FolderTreeModel` therefore shows a real folder with more than
`PAGE_ROWS` entries a page at a time: its rows (`_shown_rows`) are the first pages of the sorted/frozen
order plus one display-only `MoreRows` entry (a `VirtualEntry`, never actionable) counting the rest.
Clicking it or pressing Enter calls `show_more` through one relayout; `TreeFilter.reveal` calls
`show_rows_for` so a chart or list target past a page gets its row. Pages persist per folder across
sorts and refreshes, and the stable `MoreRows` instance keeps persistent indexes on it. Archive preview
groups are never paged. Row lookups, selection mapping, repaint ranges and `filesystem_rows` read the
shown rows; `hidden_rows` lets `ExpandedTreeProxy` keep `MoreRows` while a hidden entry matches. List
copy/export skips rows answering `list_transfer.PLACEHOLDER_ROLE`. The tree's selected entries are read
from whole selected ranges (`TreeFilter.selected_nodes`), not through Qt's per-row `selectedRows()`.

Unit/capacity changes instead emit column- and role-specific
[same-parent `dataChanged` ranges](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QAbstractItemModel.html#PySide6.QtCore.QAbstractItemModel.dataChanged)
for the root row and previously queried nonempty sibling groups. The model records those parents
without indexing every file, prunes obsolete groups with structural cache invalidation and clears
them on root reset. Formatting retains frozen live orders and skips unchanged values.
`TreeFilter` connects its proxy source only while filtering is active; clearing the query releases
the mapping and owned source signal connections. `tree_projection.ExpandedTreeProxy` uses
`QAbstractProxyModel` with lazy per-parent lists of borrowed real nodes and their source row numbers.
The worker still decides membership over expanded subtrees; the GUI maps only explicitly queried
sibling groups from `FolderTreeModel.filesystem_rows`, preserving its sorted/frozen order. Whole
virtual archive groups return no real candidates without reading their members. No Node tree is copied.
Default cells use `entry_data`, and expansion reads `has_entry_children` / `can_preview` without
allocating source indexes for each displayed leaf. Native read-only flags are reused only for the
unmodified source implementation; source data/flag overrides and custom row predicates still delegate.
Cached source parents/row numbers make reverse mapping independent of a file's sibling position.
Row coordinates use compact 64-bit buffers. Forward mapping binary-searches those coordinates;
persistent-node remapping batches only its requested source positions with `indexes_for`, avoiding
a Python position dictionary for every visible file. Group buffers hold references, not cloned nodes.
Filtered-out ancestors and foreign/detached/virtual entries cannot become alternate roots.
Source layout/row changes remap surviving persistent nodes/columns with the source's layout hint;
membership invalidation uses `NoLayoutChangeHint`. Reset/destruction clears references and disconnecting
an inactive proxy drops all groups. Formatting forwards only materialized groups: binary searches
translate affected source row ranges to visible rows while preserving column/role bounds. Formatting
never reevaluates name predicates. The existing controller still cancels/requeries structural changes.
After validating a worker reply, the proxy stores its captured expanded-folder set as `searched`.
For an unsearched parent, including a collapsed root, `hasChildren` skips child mapping and only
preserves the source's lazy archive-fetch offer. The same shortcut applies to a physical file with
no scanned children even if its preview was expanded: virtual members never match the tree filter.
Captured non-directory entries with actual children keep their normal filtered mapping. Searched
directory groups and the top-level root container check their lazy filtered rows.
`None` means no worker snapshot is available and keeps Qt's
ordinary child-presence behavior for standalone proxies. Root reset drops captured references, retaining an empty
snapshot only when one previously existed; clearing the filter restores `None` after unbinding.
Its row predicate reads `FolderTreeModel.node_at(row, source_parent)` directly. This identity-only
lookup uses the same lazy `_ordered` cache and row bounds as Qt indexes, retaining frozen live rows
without allocating a temporary index or dispatching `NODE_ROLE` for each candidate. It returns no
filesystem node for virtual preview rows, virtual roots or missing rows. An empty source cannot be
accepted through a `None`-root identity comparison. The compatibility predicate remains available to explicit callers and custom overrides.
After the stale-worker/root/cancellation guards, `TreeFilter._ready` compares the full accepted-identity
sets. A bound proxy is invalidated only when those identities change; equal counts with different
identities still invalidate. Source sort/layout/reset/row notifications still rebuild source
mappings as needed; an unchanged worker reply does not repeat that work. An unbound proxy still binds
and restores the filtered view even when its retained identity set matches the new reply.
During the synchronous `setModel` and header-state restoration, a nested, exception-safe
`FolderTreeModel.preserve_sort` scope ignores identical sort requests, avoiding Qt's two redundant
relayouts. Different keys/directions still sort immediately. The scope ends before restoring expansion,
selection and current indexes; explicit refresh and ordinary repeated sorts retain live-snapshot semantics.

For ordinary complete-column selections, `TreeFilter` captures node references directly from selected
row intervals before rebinding. Source `plain_row_selection` requires the concrete standard model,
unchanged instance data/flags/entry behavior and the original node-role handler. Custom models,
proxy data/flags overrides and partial-column ranges retain Qt's `selectedRows` semantics. Source
and projection `row_nodes` read only their current sibling order; virtual entries are excluded.
Copy only selected node references before callbacks can sort or mutate the source, then use normal
identity-based restoration. No per-cell Qt expansion, descendants or filesystem work is added.

`FolderTreeModel.selection_rows` groups selected references by parent and resolves each group in a
temporary position map. At least sixteen distinct entries use one sibling pass; smaller groups
retain existing row lookup. Preserve input order/duplicates and existing caches without filling the
shared file-row cache with every selected file. Resolve only requested parents and their current
sorted/frozen rows; exclude missing, virtual and out-of-scope entries. Instance/subclass overrides
of `_row_of` or `_prime_rows` keep the prior `_cached_selection_rows` implementation. Generic
`indexes_for`, persistent-index priming and invalidation remain unchanged. Create only parent indexes.
`ExpandedTreeProxy.map_selection_rows` validates mapped parents/ancestors,
then projects coordinates through each group's increasing source-row buffer. The controller sorts
and merges adjacent row positions, constructing full-column selection indexes only at range endpoints.
Distinct parents and gaps never merge. One `QItemSelection` update restores the result; the current
index is restored separately. Source instance overrides of `index`, `parent`, `index_for` or
`indexes_for`, and proxy overrides of `index`, `parent` or `mapFromSource`, retain the index-based
mapping path alongside custom model/data/permission fallback. `FolderTreeModel.indexes_for` still
preserves input order and invalid positions for these callers. Virtual archive entries never authorize
file actions and remain excluded before either mapping path. No whole-tree or filesystem walk is added.

`TreeColumns` persists optional tree columns by stable keys in QSettings and builds the header menu
in the current language. The name remains visible with a readable initial width; extra columns scroll.
`FolderTreeModel` uses the worker-computed capacity ledger for logical percent-of-volume values,
rejecting unavailable capacity and foreign-device entries. Branch edits invalidate the denominator
until another ledger arrives; model relayouts preserve existing node indexes.

`gui.tree_filter` debounces a case-insensitive name query and inspects recorded children only beneath
expanded nodes on cancellable owned threads. Accepted node identities and ancestors form an O(1)
membership proxy without Qt recursive descendant filtering. FolderTreeModel owns numeric/name sorting
and persistent source indexes. The tree swaps to the proxy only while a query is active, preserving
header/expansion/selection state; ResultsView maps source targets and reads NODE_ROLE for proxy selection.
Cross-view navigation to a hidden target clears the filter. Model reset/layout/row changes invalidate
stale queries; closing joins every worker. The complete scan continues to drive all totals and exports.

`gui.newest_column.NewestColumn` fills the tree model's optional *Newest change inside* column
(`NEWEST`, hidden by default) with `core.newest.newest_inside` on a `NewestWorker`, only while a view shows
the column and never during a live scan; a root-totals fingerprint skips re-sorts, and a branch refresh
(`FolderTreeModel.branch_refreshed`) forces a new pass because the rescanned folder brings new nodes. `gui.tree_expand`
opens folders breadth first for *Expand all folders*, bounded by `EXPAND_LIMIT`, never links or archives.

`details_panel` is a persisted collapsible selection pane below the tree. Selection facts use existing
Node fields; only expanded, completed scans launch a debounced DetailsWorker. `core.details.breakdown`
keeps bounded category/age totals in a cancellable iterative pass, giving way per folder and separating
unusable dates. New selections/scan roots invalidate old replies; MainWindow joins workers on close.

`breadcrumbs` binds clickable ancestors and a bounded 100-visit folder history to the current scan.
ChartStack navigation updates all charts and records one visit; stepping history does not append it.
Detached nodes are pruned after edits, new scans reset references, and deep ancestor paths use a
scroll area with a collapsed menu instead of widening the chart. Shortcuts apply while Chart is visible.
The Up, Back, Forward and ancestor buttons take no focus, so `ResultsView.focus_chart` gives it to the
chart after each; `MainWindow._leave_path_box` moves focus from the path box or start page to the tree
when a scan begins. Enter meant for the chart therefore never reaches the path box (U-20261119-01).

### Result tables

Result-table `TableProxy` delegates sorting to `_TableModel` and matches an any-column fixed-string
filter against each row's cached, case-folded display text (`_TableModel.filter_text`, cleared by
`set_rows` and `refresh`); other filter kinds use Qt's own matching (U-20261017-74). A separate
row-ordinal permutation leaves captured records intact and evaluates each sort key once; strings
use UTF-16 code units to match QString, numbers retain raw values, and ties retain prior display order.
Replacement resets the permutation and reapplies the active column/direction. Sorting emits vertical
layout hints and remaps persistent cells by original ordinal (including duplicate row references),
so current/selected rows follow their records. Refresh rechecks active keys before repainting. Other
flat dialogs retain their existing Qt comparison proxies. No tree traversal or source I/O is added.

The controller records the freshly initialized tree/header's generated selection models and only
new models created during its own `setModel` calls. Qt deliberately retains replaced selection models
([ownership contract](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QAbstractItemView.html#PySide6.QtWidgets.QAbstractItemView.setModel)).
Keep the tree/header's active shared selection, immediately block and detach retired owned listeners,
then defer their destruction with `deleteLater`. Later caller-supplied models are not adopted, even
when parented to the tree; another view may still use them. Filter switching restores the current
node, visible selection, expansion and header state before normal interaction resumes.

Selected-folder list analyses use cooperatively cancellable `AnalyseWorker` instances. Changing
scope, starting/replacing a result or closing invalidates the active reply before retiring its
worker; closing also stops the scope debounce timer. Retired workers remain owned in the list-worker
set until finished and are joined by the normal closing fence. `core.analysis.summarise` accepts an
optional cancellation event, checking traversal, largest-file selection and age counting without
returning partial totals. Active native capacity calls finish before the worker retires; canceled
workers suppress capacity and summary replies. Scope replies also require membership in the current
scan tree, so detached branches cannot refill lists.

**Lists for one folder.** *Largest files*, *File types* and *Age* show the outcome's whole-scan lists, or,
with *Selected folder only* (the tab bar's corner), `analysis.summarise` of the folder selected in the tree,
run on an `AnalyseWorker` 250 ms after the selection settles. The outcome keeps the whole scan's totals up to
date after a move to the Recycle Bin, so switching back needs no recount.

`core.type_locations` computes largest matching files and direct containing-folder totals in one
cancellable iterative pass. Both heaps are bounded at 1,000; the denominator includes all matching
bytes, while nested folders do not overlap. TypeLocationsWorker replaces the GUI-thread type/age
drill-down walk. ResultsView rejects obsolete replies on scope/scan/branch changes and exposes the
folder table alongside matching largest files, with selection, context actions and clipboard support.

### Grouped lists

`group_cards.py` paints visible rows of `GroupedListModel`. Checks follow Qt row selection, while
a keeper is excluded from that selection. `copy_comparison.py` owns its preview lifecycle.
`dialog_cards.py` supplies the shared model-backed card and detail presentation for dialogs.
Explicit media analysis uses four readers with up to eight outstanding jobs in `core/media_distribution.py`.
The coordinator counts results in scan order and retries a hard link only when the earlier path failed.
Readers check sources before and after access, even when parsers cannot determine dimensions.
`picture_probe.py` passes bounded prefixes (64 KiB to 4 MiB) to Qt and Pillow, with separate SVG and
HEIF header handling. The 32 MiB preview limit does not apply to this survey. Native video metadata
parsers can return dimensions independently of duration. Optional FFprobe receives up to 4 MiB on
stdin, never a path. At most two child processes run at once, each with a five-second deadline.
The fallback resolves absolute PATH entries first, then the source checkout's virtual environment
or the compiled executable directory. It never searches the working directory implicitly.
For MP4 sizes, bounded seeks to track headers skip large sample tables. Recognized TypeScript and
Qt translation text stays out of video groups. SVGs form a vector group with declared dimensions and an optional viewBox.
PNG and ICO header fallbacks validate embedded metadata. Media details group all paths by outcome,
with reason and extension filters. Each extra hard link references the node counted toward the total.
Only verified sources enter size groups, including those missing dimensions. A parsed hard link
takes precedence over an unresolved one, then retryable aliases take precedence over unsupported
extensions so traversal order cannot disable a retry. Retrying revisits
read failures and eligible unknowns, including their aliases, then
regroups without reading the other files. Cancellation leaves the previous result available.
The details table resolves selected rows against its current sort order. The dialog returns those nodes
only on an explicit Trash request. After releasing the reader guard, the window checks the scan root and
passes the selection through the usual `move_to_trash` review and confirmation.
The command palette stores pinned action identifiers and checks current availability at dispatch.

`grouped_list.GroupedListModel` captures each group's membership as a tuple of original Node
references, with optional explicit keeper and bounded photo-icon roles. Group indexes use ID zero;
entry indexes use their one-based group number, avoiding per-cell Qt objects and row wrappers.
Only requested display/tooltip roles format sizes, dates and paths. Every captured row is immediately
addressable unless a subclass sets `batch_rows`: the clean-up model exposes a long group 4,000 members at
a time through `canFetchMore`/`fetchMore`, and `GroupTree.fetch_visible` loads the next batch once a
group's last loaded line is on screen. Checks on members not loaded yet live in `CleanupModel.tails`; a
whole-group check sets them, clearing the last loaded member clears them, and `selected_entries`,
totals and `CleanupRefresh` include them. Group headers have no Node role, and entries remain selectable read-only leaves even
when their Nodes represent folders. Resets discard prior groups/icons and clear stale selections.
A view marked with `open_groups_when_shown` (the clean-up list) that is hidden while it is filled
opens its groups when it is next shown: Qt lays out every line of an opened group even in a hidden view,
and 56,321 empty folders took 0.6-0.7 s on the GUI thread while the charts were in use (U-20261119-05).
`fill` configures column geometry before expanding group roots only. For at least 500 groups with
uniform row heights and no supplied icon collection, it schedules one native delayed layout before the ordered root
expansions, so Qt can retain its normal signals while
combining repeated geometry/layout work. Every captured row remains addressable immediately;
callbacks that request geometry can still cause Qt to perform its ordinary pending layout early.
Small, variable-height and thumbnail lists keep their original path; the event-pass full layout
remains and can pause on very large results. Precomputed leaf flags keep
Qt's necessary wide-layout index checks from repeatedly constructing enum values. Exact duplicates
retain their existing oldest-first order and explicit keeper labels; similar photos retain the
existing member bound, thumbnail display and separate authority from exact duplicate decisions.

Completed duplicate estimates call `GroupedListModel.set_group_labels` for only the displayed
groups. It validates the group count, retains captured member tuples, keepers, icons and units, and
notifies only each changed root title/tooltip cell. It performs no member sorting or model reset;
selection, persistent/current indexes, collapsed groups, scroll and column geometry remain intact.
Separate root notifications avoid Qt traversing intervening member rows in a broad root range.
The existing worker-identity guard rejects late estimates after replacement or cancellation, and
the updated savings/issues still gate extra-copy selection. `ListCapture` aborts on these data
notifications, preventing mixed estimate labels in an in-progress export. New results and changed
membership retain their reset behavior.

Grouped-list preference changes retain captured membership. `GroupedListModel.set_unit` validates
the unit and emits size-column display ranges for nonempty groups; `retranslate` notifies the
column headings through `titles`, the header's own `HeaderTitles` model (so a title change never relays
out the tree; U-20261017-73), and each explicit keeper name. Neither resets the model. CleanupPanel shares
title/explanation formatting between its initial rebuild and preference updates; its constructor
keeps the initial column geometry. DuplicatesPanel refreshes bounded exact/photo labels, folder
matches and status without re-sorting members, rebuilding thumbnails or replacing a running worker.
`_photo_groups` shares the existing group/member cap between initial capture and label refresh.
Normal Qt data/header notifications, including the header model's, still cancel mixed-format list captures. Selection, current
and persistent indexes, collapsed groups and column widths survive; viewport resize can clamp scroll.

For Qt 6.9+, `build_view` sets the [native update threshold](https://doc.qt.io/qt-6/qabstractitemview.html#updateThreshold-prop) to zero so grouped size ranges repaint
the bounded viewport without costly per-index visibility checks. Qt 6.8 uses `_LegacyGroupedView`:
only uniform-height multi-row size-display ranges schedule Qt's [ordinary delayed layout](https://doc.qt.io/qt-6/qabstractitemview.html#scheduleDelayedItemsLayout), and every
notification still delegates to Qt's base implementation. Repeated changes share the pending layout.
Legacy size refreshes and translated-view layouts can still pause on very wide expanded lists;
these updates provide no fixed latency guarantee.
Other roles and variable-height photo rows retain normal Qt handling. Both native paths are checked
on Windows; dependency minimums, workers, captured metadata and operation checks are unchanged.

`GroupedListModel.extra_selection` scans only captured displayed members by identity and builds
complete-column ranges around explicit keepers. Missing/foreign keepers contribute no ranges; every
repeated keeper reference is excluded. `DuplicatesPanel.select_extra_copies` admits only completed
issue-free displayed groups and replaces selection once with `ClearAndSelect`, retaining the current
index. Normal groups need at most two ranges rather than one Qt selection and signal per extra file.
Busy or absent estimates leave existing selection intact; file operations retain their normal checks.

GroupedListModel checks the captured keeper directly during layout. Immediate expansion spans headers after expanding rows, avoiding a second pass over all children. Batched expansion spans headers first to avoid flushing the scheduled layout.

CleanupReview uses FixedRowCards, a one-column QTableView over the same model and selection as the details table. Hidden headers and a fixed section height let Qt locate a distant row without a complete QListView layout. CardSwitch shares input, context menu and copy handling across both view types.

CleanupPanel records expansion changes by rule key. GroupedListModel.initially_expanded controls both immediate and deferred expansion. CleanupRefresh restores focus to the heading of a collapsed group so Qt cannot scroll the child into view and reopen it. Check restoration still verifies the rule and file identity independently.

### Copying lists

`list_transfer` snapshots Qt models only on the GUI thread with at most 128 work units and a cooperative
4 ms budget per turn; an individual Qt/model callback can exceed that budget. Selected-list capture
prepares range metadata and ancestor paths incrementally, then heap-merges candidate rows in the
original model order. Deduplicate by actual parent identity and row, retaining different parent
columns even when numeric ancestor paths coincide. Full-width ranges retain every cell's enabled/
selectable flag check without rebuilding Qt's global selection cache for each row. Partial ranges
use native `isRowSelected`; custom selection classes/Python instance/class method overrides keep the
original `selectedRows` delegation. Observe model/data/header/row/column changes, view rebinding and
view/selection destruction to invalidate mixed captures. Reentrant cancellation drops pending rows
and never restarts a timer or publishes partial text. Current-list CSV sends text batches over an eight-batch bounded
ListStream to ExportWorker and core.export_table_csv, which writes atomically with formula escaping.
Ctrl+C is scoped to each view and produces quoted TSV of selected rows. MainWindow cancels captures
before joining writers on close, preventing blocked queue consumers; failed writers stop producers.
`gui.clipboard_copy` extends ListCapture to escape and encode each TSV row as UTF-8 bytes during the
existing cooperative capture turns and publishes them as `text/plain;charset=utf-8` through
`QClipboard.setMimeData`, so no multi-megabyte `str` is converted to a QString on the GUI thread;
Qt decodes the bytes only for a reader that asks (U-20261017-70). An `atexit` hook hands a copy that is
still on the clipboard back to Qt as text before interpreter shutdown: Qt destroying the Python-created
QMimeData during finalization would otherwise crash the process. One application-owned controller supersedes pending copies across all
views, rejects stale/reentrant replies, and publishes only complete current results on the GUI thread.
Observed clipboard changes, application exit, view/ancestor close and explicit top-level hide cancel
pending preparation; the temporary event filter never consumes events. Finished/canceled captures
close their text buffers. The public synchronous `copy_table` helper retains its original contract.
Final byte extraction and native clipboard access remain synchronous and cannot be preempted;
yielding preparation does not establish that the whole operation or custom callbacks are pause-free.

Native clipboard measurement is isolated in `tools.measure_clipboard_tail` and
`tools.windows_private_clipboard`, gated to disposable hosted Windows runners. A fresh helper
creates a named create-only noninteractive station and desktop before importing Qt, with a
protected owner/System DACL. Exact names and noninteractive flags gate clipboard access. The real
copy shortcut/capture publishes to that private station; a separate base-interpreter child on the
same desktop validates and joins only the explicitly inherited private handles before reading
bounded CF_UNICODETEXT. Retain every capture/heartbeat sample (the longest gaps placed against the
reader's `GetClipboardData` call on the shared QPC clock), string-extraction
and setter durations, native readback hash, runtime/source identity, raw output and cleanup result.
Reader/GUI/helper bounds are 30/45/60 seconds; no interactive/existing-station fallback or elevation.
Destroy Qt only after a scope recheck, then retire this thread's remaining windows on the private
desktop (Qt keeps a theme observer window that blocks `SetThreadDesktop`), before restoring original
handles; an uncertain shutdown
scope ends only the owned helper without Qt finalization. Validate creation/cleanup before drawing
native performance conclusions; local modeled checks do not establish the hosted native path.

## Window, navigation and appearance

### Workspace, navigation and home page

`gui.app.main` creates a `ScanWorkspace` containing up to sixteen independently owned `MainWindow`
result tabs. Each tab retains its own `ResultsView`, scan/analyser/search/export lifetimes and captured
sources; close cancels and joins only that owner, while workspace Quit joins every tab. Closing the last
tab installs a fresh empty tab first (an empty idle tab simply stays), unless `close_with_last_tab` asks
the workspace to close as before. `OperationGroup`
checks all local source-operation owners on the GUI thread and synchronizes action availability without
processing events. Trash/Undo and modal copy/namespace/link/compression/compaction/bin reviews block peer
mutations; completed scans still undergo their normal per-source snapshot/approval checks. Language
retranslation crosses every tab. Only the running entry point schedules update services; factories are
passive. `create_window` remains the single-window integration factory; `create_workspace` is additive.

The GUI presentation follows `docs/ui-ux.md`: `result_overview.py` renders root scalar totals and
explicit live/finished/incomplete coverage, as one line in `result_header.py` above every page and as the
figures that open the overview. `space_strip.py` draws the parts `core/space_parts.py` reads from a
folder's direct entries; `result_navigation.py` synchronizes a sidebar or narrow
dropdown with existing result-page indexes and hides unavailable comparisons. Its `AnalysisTabs`
minimum geometry follows the active page, so inactive search controls cannot squeeze the tree.
`text_scale.py` separates the saved text choice (automatic or a fixed percentage) from the
effective percentage. `app.py` attaches a resize timer to the workspace and standalone windows.
Only visible top-level hosts set the application font. Tabs, previews and dialogs share that font
and reflow their own controls. Qt supplies logical geometry, so device scaling applies once.
`text_size.py` propagates changes to list rows, proportional columns, cards and the navigation.

The navigation column sits outside the splitter. Its fold preference and optional 150 ms animation
are independent of tree and details visibility. The center keeps the same result pages. The right
pane scrolls `DetailsPanel`, highlights and capacity. `workspace.py` lends its buttons to the active
tab's menu bar and takes them back before that tab is destroyed. Toolbar focus in either cleanup page
cannot direct a removal shortcut to a selection in the tree.

`welcome.py` arranges saved sections. `home_dashboard.py` and `activity.py` share local calendar
bounds and a cancellable reader of `ScanHistory.endpoints`. Only complete, comparable endpoints
produce rates. `background_monitor.py` keeps the last 200 notices in memory and forwards growth
alerts from scheduled results. A dashboard review opens an existing tab or the scheduled review
flow. Neither stored totals nor notices confer permission to modify files.

`Summary.top_folders` captures at most three direct nonlinked folders on the analysis worker;
`ScanOutcome.top_folders` carries them to `ResultHighlights`. The collapsible guidance renders those
references, the captured capacity coverage and `CleanupPanel.proposal_summary` only. Its buttons
reuse tree selection and existing analysis-page navigation. Structural mutations invalidate folder
highlights until the existing summary worker replies. Rendering never iterates children or queries
storage; language/unit changes retain selection and expansion.

**Result shortcuts.** Each results page shows its toolbar once it has an outcome and hides it on rescan.
Smart cleanup and Duplicates select the existing cleanup subpages. The remaining buttons share the window's
menu actions so availability, busy checks and review requirements stay in sync.

WelcomePage stores pinned folder paths separately from recent scans. ScanControls clears the requested destination on replacement, cancellation or explicit navigation. Only the current scan's successful result may launch a shortcut. Normal scans retain the dashboard default.

ScanDashboard reads at most three top folders from the current result. Its totals emit navigation requests only while a result exists. The allocation command requires the current capacity ledger. The details pane keeps its selectable labels.

DriveWorker publishes capacity before classifying storage. The GUI updates existing buttons by root and ignores superseded probes. The storage_kind module shares local and network hints with media readers. Labels do not grant access to a device or change scan paths.

ResultsView dispatches mouse navigation to the active breadcrumb history. Only explicit pane clicks save panes/tree or panes/details. The context action removes the corresponding override, allowing the existing width and text-size calculation to take over.

ScanWorkspace updates the visible Home page on scan activity and cleanup summary changes. Home stores only the guide preference in home/guide. The standard toolbar shares actions with More tools unless the user has customized it. A media shortcut can open a dialog on completion only in the active workspace tab or a standalone window. Page changes share navigation_motion with the sidebar.

Each ResultsView opens the dashboard once on first results in all three modes. A tab change consumes this default so a rescan or follow refresh preserves the selected page.

ResultNavigation lists the result pages followed by `layout_profiles.LAUNCHERS` (duplicates). The task center (`TaskCenter(embedded=True)`, hosted by `ResultsView.host_tasks`), scan history (`HistoryDialog` made a widget on `ResultsView.history_page`, rebuilt for the selected folder, cleared on a new scan and joined by `wait_for_lists`) and media (`MediaDialog` made a widget on `ResultsView.media_page`, `MEDIA_TAB`) are pages. The media page stays in `MainWindow._path_dialogs` while open, so it holds the scan exactly as the modal window did (new scans and file operations wait); its `finished` signal runs `DialogActions._media_closed`, which releases the scan before the requested refresh, search hand-off or Recycle Bin review. `MediaDialog.owner` keeps the window for the review queue and `pending_source_workers` after reparenting, and its file table claims Delete through `ShortcutOverride` ahead of the window's own Delete action. The review queue is the `REVIEW_TAB` page (`gui/review_page.ReviewPage`, hosted by `ResultsView.host_review`): it lists `ReviewQueue.entries()` and reloads on `ReviewController.changed`; it can only remove entries from the list or clear it, and its review button triggers `ReviewController.open`, so moving still goes through `move_to_trash(staged=...)` with the modal review, protected-folder question and confirmation. `tools/verify_workspace_matrix.py` checks navigation, overview cards and the task page in 5 languages at 1280×720–3840×2160 and 100–200% scale. Launcher keys share the NavigationProfile with pages, so they can be pinned, moved and hidden; choosing one emits `launch_requested`, ResultsView.open_target switches to the duplicate sub-page or emits `tool_requested`, and MainWindow._open_tool triggers the existing action with its guards. `gui/page_history.PageHistory` (Qt-free) records visited pages for Back/Forward (buttons and Alt+Shift+Left/Right). ScanDashboard shows `InsightCards`: `gui/overview_insights.insights` turns copied results (InsightSources) into eight cards, each with a target page or launcher; unknown values stay "not known" rather than zero.

LayoutDialog derives action availability from its pending library and current name. Its editable combo and toolbar list have localized accessible names. Only accepting the dialog writes changes.

### Commands while busy and folder context

Actions that read or change the scanned entries (`main_window._WAIT_FOR_SCAN`) stay enabled while a scan or a
source operation runs; `MainWindow._run_action` and `_explain_busy` intercept them and `gui.busy_notice` says
why they wait, in the status bar and next to the pointer. Actions that start a scan themselves
(`_WAIT_FOR_OPERATION`) wait only for operations. `move_to_trash`, `delete_permanently` and the context menu's
folder rescan explain the same way, so panel buttons never fail silently; authority checks are unchanged
(U-20261118-02).

`MainWindow.folder_context` resolves a typed `FolderContext` from the current result and selection,
checking scan ownership, shared operation busy state, closing, links and virtual roots. Files use
their containing folder. `DetailsPanel.set_folder_context` displays its copyable path and unavailable
reason without calling `set_node` or starting a details worker. Parameterless actions recheck the
context and reuse `show_history` and the workspace budget entry point. No source traversal is added.
The workspace's over/unknown count buttons share the singleton budget manager. Temporary filters
hide rows using `BudgetRow.status`, including waiting rows under unknown, while retaining identity
and drafts. `select_path` checks dirty input before matching at most 256 normalized existing paths;
existing rules retain exact limits and unmatched paths start a draft. Hidden edited rules retain
a visible name/status explanation. Filters neither persist nor query the store again.

### Dialogs and window sizes

`gui.dialog_windows` installs one application event filter at interface setup. It adds title-bar
controls as Qt polishes each dialog, keeping the owner, modality and close handlers intact. File and
colour pickers use Qt widgets. Input and colour dialogs keep their layout minimums, and message boxes
release Qt's fixed dimensions after text and detail changes. OS print and elevation prompts remain
system-managed.

`gui.window_fit.fit_window(window, width, height)` is how every top-level window and dialog takes its
opening size: the preferred size for a 1920 x 1040 available area, bounded to 92 % of the parent
screen's available geometry and grown by at most 1.5x on larger screens. `test_window_fit.py` rejects
a literal `resize(w, h)` in `gui/`; tests pin the design screen through `conftest._design_screen`.

### Themes, languages and accessibility

`themes` owns one QApplication controller. Light/Dark, and System resolved from the platform's
colour scheme (re-applied when it changes), use `fluent_style`: Fluent tokens fitted to the platform
accent captured at start-up, a complete palette, `FluentStyle` (Fusion with drawn close/clear glyphs)
and one application style sheet; widgets opt in through `role` properties or object names and carry
no style sheet of their own. The contrast each token keeps (`TEXT_CONTRAST`, `DISABLED_CONTRAST`,
`EDGE_CONTRAST`, `DIVIDER_CONTRAST`) is declared beside the surfaces and tested for every accent;
controls are outlined with `stroke_strong`, containers with `stroke`. `glyphs` draws the marks of check
boxes, radio buttons, menus and arrows once and registers them as an in-memory Qt resource the sheet
addresses: an override of `drawPrimitive` would cost every painted cell. `delegates.bar_colour` fades
share bars until the number on them is readable. System under high contrast keeps the native style and an empty palette.
Explicit themes also request the matching platform colour scheme (Qt 6.8+) for the title bar.
ThemeMenu persists the choice and startup restores it before constructing windows. Palette/style events discard chart caches.
`app._configure_interface` restores the `text_size` setting before creating windows. Zero represents
Auto in preferences and portable settings. The shared Ctrl++/Ctrl+-/Ctrl+0 commands select a fixed
size. `TextSizeController` starts from the captured base font, delivers Qt's posted font change,
rescales list geometry and emits `changed`. New text-dependent dimensions use `text_scaled` and the
widget's font metrics. `fit_window` bounds preferred sizes using available screen geometry.
`ScrollingPage` contains both the outer result page and its inner analysis view. When width runs
short, the results view folds unpinned side panes and keeps navigation outside the inner scroll area.
`DialogRow` stacks translated controls at their measured minimum widths. `DialogCheckBox` wraps
long captions while keeping the original text available to keyboard and accessibility clients.
`ChangeColours` colours treemap and sunburst from the changes the Changes tab already holds.
`SettingsDialog` shows the menu actions themselves (no second copy of a setting); `settings_file` holds the
portable keys with their validators and reads or writes them all or nothing (`file-tree-settings/1`).
The dialog uses the active tab's scan choices for export and import previews. Both directions enforce
the same 1,000,000-byte UTF-8 limit before replacing a file or applying settings.
`core.custom_rules` validates user-written clean-up rules (data in policy version 2). They run after the
built-in rules, always as manual review; `Guard` refuses protected and Windows-managed places and folders
holding one, and recurring proposals use `CleanupPolicy.built_in()`.
`core.problem_files` surveys recorded entries; on disk it reads only link texts and small local shortcuts
(`core.shell_link`) and checks their targets with `lstat`, never a network or absent drive.
`core.name_regex` prices a pattern before compiling it for search: Python's engine holds the interpreter while
it backtracks, so anything that could grow exponentially is refused. `_Bounds` prunes excluded and too deep folders.
`cli_reports` adds the console's read-only reports (`REPORTS`: search, duplicates, cleanup, leftovers, budget) over
the same scan, and `disks`, which scans nothing. Only a report file loads `gui.strings` (plain tables, no Qt). The console checks root and worker limits and distinct export paths before scanning.
`core.size_input` converts binary units to whole bytes for both the console and the search dialog.
Search depth starts at each physical source. Saved comparisons keep each source separate from the
combined total, including a source named `/`.
`chart_palette.CATEGORY_COLOURS` is the one dictionary of file-type colours in use; `PaletteController` swaps
its values and charts and legends redraw. The accent is the user's or the platform's (`ThemeController.accent_for`).
`core.preview` reads the bounded beginning of a recorded file through `archives.opened`; `PreviewPane` is off
until asked for, follows the selection after a pause and decodes pictures scaled and within a memory limit.
`command_palette.commands` reads the menus themselves; `WindowShortcuts` applies the validated choices of
`ShortcutController` over each window's defaults. Removing, stopping and quitting have fixed keys (`FIXED`).
`core.dev_tools.TOOLS` is data: path ends and the commands a tool has; the dialog copies them and never runs one.
`core.scan_overview` matches saved scans of several computers by relative folder path; it holds numbers and text
only, never `Node` objects, so it grants no operation.
`core.zip_archive` packs an unchanged scanned folder into a temporary sibling, reads every member back by
SHA-256 and publishes it with `rename_no_replace`; the original is moved only through `move_to_trash`.
`core.media_info` parses bounded container headers with the standard library; `core.similar_media` groups
candidates and reuses the similar-photo result, so they get no keeper, estimate or bulk selection.
`core.sftp` implements only the read-only requests of SFTP 3 (no request that opens or changes a file exists);
`core.remote_scan` runs the fixed system OpenSSH client (keys or agent only, known hosts only, no forwarding) and
walks with several requests under way. Its tree stays private and is written as a saved scan, so remote paths
never reach anything that acts on local entries.
`MainWindow` is assembled from plain mixin classes without state of their own: `window_scans.ScanControls`,
`window_exports.ExportActions`, `window_dialogs.DialogActions` and `window_menus.WindowMenus`; the setting keys
they share are in `window_settings`. Moving to the Recycle Bin, permanent deletion, the context menu, start-up and
closing stay in `main_window.py`, where the removal tests expect the single entry points.
`ResultsView` is assembled the same way: `results_build.ResultsBuilding`, `results_lists.ResultsLists`,
`results_panes.ResultsPanes` and `results_summary.ResultsSummary`; page numbers, widths and small helpers they
share are in `results_parts`. State, signals and what the window calls while a scan runs stay in
`results_view.py`, which also exports the page numbers.
Help texts are `strings/help_<language>.py`; their `{key}` fields are labels, filled by `help_dialog.help_text`,
so they always name menus as the window does. `openpyxl` is imported by the first Excel export.
`colours` selects label ink by sRGB contrast and blends colours; treemap tiles are flat (1 px gap,
rounded corners from 8 px) and folder fills blend the palette's text over its base by depth. Sunburst/age labels share this logic; bars use palette text roles.

`chart_accessibility` attaches one QObject event filter per chart, exposing translated accessible
names, current-root/selection facts and keyboard instructions. It navigates only cached/bounded layout
nodes, coordinates normal node-click selection, scrolls bar/card selections into view and leaves
modified shortcuts plus Tree diagram expand/collapse behavior intact. Enter never opens links/files;
Backspace follows the shared root-change flow. Language/unit changes refresh accessibility properties.

`gui.chart_legend.ChartLegend` lays out each category/age label as an indivisible rich-text label
and wraps only between entries using a small height-for-width layout. Labels retain literal
accessible text, inherited fonts and palette-based text ink. The layout needs only the bounded
category/age list; it never walks scan nodes. Ordinary labels replace inserted U+2060 word joiners,
which triggered expensive first-use Windows font fallback during result-page size calculation.

**Language.** `i18n.set_language` + `qt_translation.apply_qt_translation` (Qt's own buttons and dialogs),
then every widget's `retranslate()`. The choice is stored in `QSettings` with the unit, window layout and
recent folders.
English, Traditional/Simplified Chinese, Japanese and Korean have the same complete key/placeholder
contract. ja/ko system locales select their language on first use. Native Qt ja/ko catalogues provide
standard buttons/dialogs and all four non-English catalogues are required in runtime/package checks.
README/Nuitka parity and generated screenshots cover all five languages; OS fonts provide glyphs.
locale_font chooses installed Japanese, Korean, Traditional and Simplified Chinese UI families on each
retranslation (its type scale is `DISPLAY`, `TITLE`, `BODY`) while preserving
the captured system style, at the chosen text size, restoring that base for other languages. `apply_language_font` sets
it as the application font, so widgets created later and dialogs get it too: under an application
style sheet Qt no longer passes a window's font on to children created after it. Bold, scaled
labels use `emphasise`, which marks them so `apply_language_font` re-applies their font: on macOS a
widget with a font of its own does not take later application-font changes. It neither bundles nor
installs fonts; missing families retain normal system fallback across workspace and result tabs.

### Presets, templates and portable mode

`gui.workspace_templates` stores immutable `WorkspaceTemplate` values under a separate bounded,
strict QSettings key. It reuses the public `WorkspaceState` value codec and scan preferences while
requiring native fully qualified paths. `WorkspaceTemplatesDialog` attaches an editable per-root
preview table, coalesces availability checks on owned workers, and preserves unavailable roots.
`MainWindow.capture_scan_scope` and `prepare_scan_scope` separate next-scan inputs from existing
results. Explicit Start dispatches the exact pending single or combined scope. `ScanWorkspace`
owns replacement: existing tabs retire asynchronously under the same OperationGroup and
BackgroundMonitor, then joined pages are replaced with idle inputs and transient preferences.
Application close wins over validation and retirement. Background dispatch is guarded during
replacement; no template restores results, approvals or scanner authority. Restart still scans.

`ScanWorkspace.replacement_impact` owns a bounded `ReplacementImpact` of typed per-tab titles,
complete next-scan scopes, active state, scan ownership and result presence. The dialog only renders
that value. Tab changes and `MainWindow.scan_activity_changed` refresh it, including queued owners,
branch scans, terminal results and pending cancellation; replacement requests refresh it again.
Ownership, rather than thread running state, includes queued and stopping scans. The immutable
opening `WorkspaceState` remains the save source; the editable load draft and availability report
stay separate, and path edits invalidate the report without changing saved templates.

`gui.scan_presets` retains versioned named single-path choices in QSettings, using the existing
scan-preference codec and rejecting private backends or extra authority fields. The welcome page and
Options open its editor. Explicit loading updates scan inputs and ordinary preferences without
starting a worker or replacing results; concurrency/exclusions retain workspace-wide semantics.
Running workers retain immutable options. Invalid stored data is reported without replacement.
The editor is registered with read-only settings dialogs, outside source-operation exclusion, so
opening it does not suspend readers. Its explicit shutdown rejects the editor during application close.

Portable mode selects an explicit INI and storage directory before starting Qt services. Layout imports validate known identifiers independently of local roots and operation approvals. Each scan schedule owns its receipts. Expired windows cancel paused scans, and an invalid receipt disables just its plan.

### Taskbar, Explorer, drag and drop

**Taskbar (Windows).** `app.main` first gives the process FileTree's own AppUserModelID (`icon.claim_taskbar_button`), so run from Python its windows get their own taskbar button with FileTree's
icon instead of being filed under `python.exe`.

`shell_integration` installs a marked current-user Directory verb only on explicit Options dialog Save.
Native registry creation disposition prevents claiming an existing unowned key; ownership and key-shape
checks limit updates/removal to this verb. Commands quote the executable and absolute `launcher.py`
entry, whose source path bootstrap works independently of Explorer's working directory; Nuitka starts
its original executable. Native Properties uses ShellExecuteExW with a fixed verb and item path.
`ShellIntegrationDialog` owns one native settings worker at a time. Initial registry reads and an
explicit Save's captured enabled state/translated label run off the GUI thread. Controls stay disabled
until the read completes or the current write joins; failures remain literal inline text. Cancel before
Save never writes. Closing during a native call invalidates replies and retains the dialog/owning
window ownership through `WorkerDialog` and zero-time joins; a started Save continues and is never terminated
or rolled back by closing. Only a joined successful Save accepts the dialog. Registry ownership/schema
checks and explicit current-user opt-in remain in the unchanged native helper.
The window tracks settings dialogs independently from source-operation reviews, preserving existing
scan/live-monitor readers while settings are open; shutdown retains both kinds until their workers join.

File-manager subprocess boundaries reject Windows quote/control characters before constructing the
quoted Explorer operand. macOS uses fixed /usr/bin/open with a validated absolute path, so an
option-like relative name remains a single file operand. MSI version validation returns its checked
bounded numeric value to the compiler caller. Native desktop container evidence is fixed at /evidence;
the runner/probe reject other evidence arguments. Xvfb uses -displayfd on an inherited private pipe,
reports only a validated numeric display within ten seconds, and is terminated/joined on every exit.
No filesystem polling of a publicly writable X11 socket pathname is used as readiness authority.
Single-line workflow install commands quote the :all: operand as YAML text; hash checks remain required.

Folder-entry contract: drag/drop negotiation copies only local path strings and acknowledges Copy;
FolderDrops/FolderWorker select the first existing folder off the GUI thread. Requests coalesce,
new foreground scans cancel pending drops, and late validation cannot replace a newer scan. The owned
multi-folder WorkerDialog reserves pending slots under MAX_ROOTS, deduplicates normalized paths and
inserts successful checks in original selection order. Acceptance freezes only validated rows; its modal
operation guard is released before dispatching the combined scan. All query threads remain owned until
full join, including canceled queries. Background capacity/scheduled-scan completion uses the same
after_threads continuation before reporting or publishing attempt receipts.

### Administrator rights

**Administrator rights (Windows).** Before the window opens, `app.main` asks `elevation.relaunch_elevated`
to start a second copy through the "runas" verb (the UAC prompt) unless the `ask_admin_at_start` setting is
off or FileTree already is elevated; if that copy starts, this one exits, and a declined prompt just
continues. The File menu and the Problems tab (shown when folders were denied) offer the same restart, with
the scanned folder as its argument. A built program restarts itself; from Python it is `-m je_file_tree`.
Open-window requests use `ElevationDialog`/`ElevationWorker`: capture arguments on the GUI thread,
run exactly one native request off-thread, and retain modal settings ownership until a zero-time
join completes. Close/Escape cannot cancel an issued Windows request. Read the joined worker's
launch result even after dialog rejection, so a successfully started copy still retires the original
workspace. Decline/failure keeps it running; errors remain plain text. Duplicate requests and source
mutation conflicts are refused, and parent closing suppresses late UI callbacks while retaining the worker.
`native_shell` shares one Unicode Shell structure with Properties. Administrator launch initializes
STA COM with OLE1 DDE disabled, balances both S_OK/S_FALSE, and uses ShellExecuteExW/runas with
SEE_MASK_NOASYNC. It joins launch completion without waiting for the new process to exit or requesting
a process handle. Failed COM initialization never invokes the Shell. Startup remains pre-workspace;
Properties retains its existing native verb/lifetime and is not moved to a short-lived thread.
`ScanWorkspace.restart_arguments` captures nonclosing tabs in visual order and the active tab.
`startup_state.WorkspaceState` distinguishes blank, single-folder and combined scopes, including a
one-root combined scan. It shares the 16-tab bound with the workspace and the existing 256-root
combined-scan bound. Ordinary one-tab/one-folder launches retain their command; other scopes use
versioned internal JSON arguments with strict types, unique fields and a 1 MiB payload bound.
`app.main` validates before approval, then restores a fresh workspace and dispatches normal read-only
scan workers after all tabs exist. Invalid input gets a literal, locale-font-aware startup error.
Version 2 adds immutable `ScanOptions` snapshots: six flags per tab and shared exclusion/worker
defaults encoded once. `scan_preferences` validates exact booleans, the existing 1–32 worker bound,
pattern strings and consistent workspace defaults; unknown fields
are refused. Version 1 remains readable and uses saved preferences. Apply all flags through signal
blockers before scan dispatch. A shared transient `ScanDefaults` serves current/new tabs; explicit
exclusion/concurrency edits update it and saved settings. Imported flags do not cause preference
writes on restore/closing. Worker options stay immutable when runtime defaults change.
No result tree, mutation approval or execution receipt is transferred.
UAC identifies the executable being elevated, independently of the Qt title/AppUserModelID. Source
execution elevates Python/pythonw; its administrator-action tooltips explain this identity. Windows
Nuitka builds embed FileTree product/file descriptions and package-derived product/file versions.
These resources do not supply a signature or establish a verified publisher.

### Errors, logs and the problem report

**One log per run.** `core/run_log.py` writes `logs/run-<UTC time>-<process>.log` below the application data folder
(or the portable one). Every process has its own file, so windows and an elevated copy need no shared lock. A run
keeps one byte far behind the text locked; `earlier_runs` and `prune` leave a file alone while that lock is held.
The newest 10 are kept, each up to 256 KiB plus its closing line. A linked log folder is refused.

**What is recorded.** Unhandled Python errors of every thread with their stack (never local variables), warnings of
FileTree's own loggers, Qt messages from warning upwards, native crashes through `faulthandler`, and a window that
has not answered for 10 seconds. `faulthandler` dumps the failing thread only. On Windows it is also called for
exceptions that a system library then handles, and it reads stacks without Python's lock: dumping threads that are
still running could itself crash a healthy program. `StallWatch` is an ordinary thread for the same reason; while a
system call holds Python's lock its report waits until the call returns.

**When a run counts as crashed.** Its closing line is missing and it recorded an unhandled error, a native crash or a
fatal Qt message; a native crash after the closing line counts as well. A missing line alone may be a power cut or a
forced end, so it is only mentioned in the report. The next start then shows one line in the status bar.

**Start-up.** `app.main` calls `diagnostics.begin` before it creates the `QApplication`, because Qt ends the program
inside it when no display or platform plugin is available. Windows created by other code or by tests record nothing.

**The report.** `gui/problem_report.py` lists the version, system, screens and changed settings (never folder lists
or saved layouts) and the last runs. `run_log.redact` keeps program locations and error types and takes out paths,
file names, quoted texts of file errors, and the account's and computer's names. It cannot know every private word,
so the text is shown and can be edited first. Nothing is sent: the button for the report page opens a fixed address
without any content.

## Charts, exports and printing

### Charts

**Chart tab.** `ChartStack` holds the treemap, the bar chart (`BarChartWidget`: the `MAX_BARS` largest
entries of one folder, the rest on one line), the sunburst (`SunburstWidget`: `core.sunburst.layout`
gives arcs as fractions of the circle, at most `RINGS` rings, arcs thinner than `min_span` and past
`max_segments` left out, drawn into a cached pixmap), and the hierarchy tree (`TreeDiagramWidget`:
`core.tree_layout.layout` returns at most 240 folder cards, expands branches and pages wide sibling lists;
the GUI caches that layout and scrolls/zooms it). It shows one at a time, the treemap first
(`charts.DEFAULT_MODE`); the mode and tree direction are saved in `chart_mode` / `tree_orientation`.
Chart tooltips answer Qt's `QEvent.ToolTip` through `chart_tooltip.show_chart_tip`, once the mouse rests;
a `QToolTip.showText` per hover change cost 35-45 ms. The bar chart paints only the exposed lines, repaints
just the changed hover/selection lines and asks the style for its folder icon once (U-20261119-04).
All views offer the same interface (`set_view_root`, `zoom_out`, `set_selected`, `invalidate`,
`node_clicked`, `view_root_changed`, `context_menu_requested`); when one moves to another folder the stack
moves the others and signals the page once, so the results page drives the stack as a single chart.
The treemap draws `levels` levels (2 unless chosen, saved as `treemap_levels`); `treemap.layout(header=…)`
keeps a strip at the top of every opened folder that is at least three strips wide and tall, where the
widget prints the folder's name and size; colours come from the file type or, with `treemap_colours` =
`folder`, from a hue per top-level folder (the legend is hidden then). No tile is narrower than `min_side`
(the widget passes `MIN_SIDE`, 14 px): a folder's entries too small for that share one *group* tile
(`Tile.grouped` entries, `Tile.grouped_size` bytes, its node the folder), drawn grey and hatched, and a
folder opens only when at least one entry in it gets a tile of its own.

Treemap and sunburst share type/folder/modified-age preferences through ChartStack. `age_colours`
uses `analysis.AGES` and a scan/summary reference time without any extra tree walk. Unusable or future
dates are grey, grouped treemap tiles retain their separate grey presentation, and age labels choose
contrasting ink. Folder colours use the scanner's newest recorded modification. ResultsView shows the
matching legend and exposes colour controls for both charts; this does not infer access or inactivity.

`core/heatmaps.py` (Qt-free) builds the modification-day grid (iterative walk, give_way per folder; older, future and undated bytes kept apart) and the growth grid from `HistoryTrend.series` (each direct child's size per scan, kept up to 200,000 cells). `gui/insight_charts.py` provides HeatmapWidget and RingChart with hover share, keyboard selection and PNG/SVG export; `gui/chart_panels.ModifiedPanel` computes its grid on a worker the first time the File ages page is shown and is joined by `ResultsView.wait_for_lists`. The File types ring filters the type list; the Scan history dialog adds a growth tab.

### Exports, reports and printing

**Export.** CSV rows and nested folder JSON stream into a temporary sibling. JSON uses an iterator stack
proportional to depth, never a second folder tree or a recursive JSON encoder. Only a successful close
replaces the destination; failure preserves its existing contents and removes the temporary file.

`core.report` prepares immutable translated scalar tables from the recorded whole scan, with bounded
largest-folder/file and type lists, complete counts, overlap/coverage notes and cancellable traversal.
It writes escaped script-free HTML atomically with inline PNG bytes. GUI report adapters capture a
separate whole-root ChartStack on the GUI thread without changing navigation, encode owned QImages on
the worker; `report_files` holds the texts and the openpyxl writer, without Qt, for the window and the console.
`core.report_page` picks the scan's largest entries (a folder is never smaller than its contents, so the choice
always includes the way to them) and writes them as JSON next to the fixed script of `report_page_assets`, which
only sets `textContent`; the policy lists the hashes of that script and style. A ReportDialog owns/joins its
worker, rejects late replies and makes tree mutations unavailable while preparation/writing runs.
Excel tables retain numeric bytes/counts, escape formula-like/XML-control text and preserve oversized
integers as exact text. Every writer checks cancellation before atomic destination replacement.

`printing` captures the visible results before opening QPrintDialog, then QPrinter fits those pixels
on one printable page. PDF export uses the same fitted layout via QPdfWriter on ExportWorker, avoiding
native printer enumeration. Its temporary sibling is flushed and atomically replaced after successful
painting. Lossless image encoding keeps text/colours intact; PDF is a captured view, not a paginated
inventory. MainWindow disables these actions during scans/moves and joins PDF writes on close.

`graphics_export` captures PNG pixels or SVG geometry on the GUI thread, then ExportWorker performs
PNG encoding and atomic QSaveFile writes with direct-write fallback disabled. PNG captures the current
chart viewport; SVG renders bounded full bar rows or sunburst paths/text directly, bypassing the ring
pixmap. File/context actions track supported modes. MainWindow owns and joins each export on close.

## Search

**Search.** The Search tab (`SearchPanel`, Ctrl+F; conditions in `SearchFilters`, saved searches as JSON in the
`saved_searches` setting) waits for typing to pause, then runs `core.search.search` with a `Query`
on a `SearchWorker` thread: names are matched case-insensitively (plain text anywhere in the name, `*`/`?`
patterns against the whole name, several separated by `;`) and the 1,000 largest matches are shown with the
count and size of all. A new search stops the one before (it checks once per folder) and only the latest
result is shown. The box is disabled while a scan fills the tree; the search runs again after a scan, a
move to the Recycle Bin or a folder rescan. `SearchRangeDialog` validates a draft before updating
`SearchFilters`; optional exact integer byte bounds stay in the existing saved keys. Only custom date
mode stores ISO `date_start` / `date_through` keys. GUI calendar conversion computes each local midnight
independently and passes inclusive `modified_since` / exclusive `modified_before` timestamps in `Query`.
Relative presets keep rolling semantics. Invalid persisted bounds cancel current work, clear rows and
prevent saving; late workers cannot repopulate results. Valid new queries also clear stale rows.

SearchPanel owns query edits and worker identity. SearchFilters.state()/apply() remains the sole condition representation; SearchConditions derives labels and emits removal requests without storing a second query. Text edits cancel old work immediately, while the existing timer only delays launching new work. Stopping the panel also cancels that timer, so closing cannot launch a pending query. OptionalDateEdit owns an asynchronous CalendarDialog whose accepted ISO date changes only the parent range draft. SearchRangeDialog commits only after exact-byte and inclusive local-calendar validation; cancellation leaves the active query untouched.

Search predicates are conjunctive. GUI observation predicates require completed analyses for the active root. CLI rejects unavailable predicates. Copy plans keep the source and recheck space and identity before writing.

SearchWorker retains the matches already collected for ranking plus one inclusion byte per match. SearchExport writes that membership in traversal order on a separate worker and checks the row count and disjoint size before publication. New edits and source changes invalidate the export. CSV publication checks cancellation after closing the temporary file and before replacement.

`core/content_search.py` narrows captured matches to files containing a text through `archives.opened`; `gui/content_search.py`
owns its worker and keeps the chosen files (by identity) while an equal `Query` runs again. The panel keeps the plain
matches (`_matches`) apart from what it lists (`_result`). `_quiesce_source_readers` stops the reading, since queued
operations wait for every reader of the window.

`core/search_logic.py` parses typed predicates with NOT, AND, OR precedence and a budget of 32 terms, 128 tokens and 12 nesting levels. Missing observations remain unknown under negation. `core/search_terms.py` binds predicates to the scan and local calendar dates. The preset menu and `gui/search_builder.py` group top-level alternatives before narrowing a query. The builder validates drafts before replacing the search box, which uses UTF-16 length limits.

Core search checks cancellation during both traversal and top-k ranking. Only wide cancelable inputs take the batched iterator path. Post-stage checks discard partial matches and CSV contribution flags together.

## Clean-up suggestions

### Advice, rules and coverage

`core.advice.Adviser` answers *can it go?* for one entry from recorded paths and parents only:
`system_files` (managed), then `protected` (keep), then membership of the current clean-up groups or
of a suggested folder above (lower risk / manual review), else the user's own call; without
completed clean-up groups an unprotected entry is pending. Answers are cached (4,096) and grant no
authority. `ResultsView._refresh_advice` rebuilds the adviser on the GUI thread only when
`CleanupPanel` publishes a different result (it reads the suggested entries, never the tree; ancestor
totals are rolled up once by parent pointers for `Adviser.contained`) and hands it to
`FolderTreeModel` (the `ADVICE` column shown beside Name and Size, marking matched rule titles,
protected/managed status and ancestor contained summaries without relayout), `LargestFilesModel`
(Largest files and Search: advice column, size bar relative to the biggest row),
`ResultHighlights.show_files` (three captured largest files) and `DetailsPanel`.
`gui.advice_text` owns wording, colours and the drawn dot. `MainWindow.move_to_trash` is unchanged.
Because that hand-over changes list data, `MainWindow.export_list` starts its `ListCapture` only after
`ResultsView.advice_arriving(view)` is false: for Largest files and Search it waits for the running
clean-up analysis (`CleanupPanel.summary_changed`) instead of failing with a changed list; a replaced
outcome reports the failure and a closing window drops the request.

`cleanup.Rule.details` records category, minimum age, risk and stable explanation/rebuild keys.
The newest descendant disqualifies active folders. Exact cache namespaces and project/generated-file
evidence replace bare-name guesses; package stores are excluded. Manual-risk groups start unchecked
in `CleanupReview` even when selected in bulk; `cleanup_text` translates metadata in all
five languages. `CleanupGroup` carries the effective details through to the review.
An explicit Select all or Deselect all in CleanupReview changes the whole checkbox column and requests one estimate.
CleanupReview recomputes the wrapped recovery summary's minimum height on estimate/width changes
and activates layout before enabling Continue. Native review evidence refuses clipped summary geometry.

`core/coverage.py` surveys folder coverage on the cleanup worker, marking incomplete branches and all
their ancestors unsafe to remove as a whole. Unseen bytes remain unknown.

Before matching, `coverage_of` checks excluded, unread and inaccessible folders and propagates unknown
coverage to ancestors. Folder nodes start with `NOT_SCANNED`; successful reads clear it, hidden omissions
and failed entry stats leave the parent incomplete. A matching incomplete folder is never proposed whole;
empty-folder detection also requires successful reads. The worker returns coverage with its groups;
the panel displays a coverage banner and disables prechecks on partial scans. During a live refresh,
CleanupRefresh retains rows for display only and restores selection and deferrals by path and snapshot.
Unchanged groups avoid a model reset. Display totals survive live updates, including empty results.
Actionable proposals remain unavailable until publication. FollowChanges then batches events for at least
five seconds so a busy source cannot immediately interrupt review. Replaced workers are ignored and acting on incomplete branches requires their rescan.

Policy previews compare entries by node identity before and after each rule change. Project evidence gates engine caches. Changes beneath ProjectSettings invalidate the sibling Library branch when a Unity project is the scan root.

Cleanup catalog data lives in core/cleanup_catalog.py. Protection checks apply to recurring proposals and their revalidation as well as direct reports. Index open and reset reject shared or redirected SQLite files. Thumbnail updates repaint a single tile. See [review evidence](review-9-18/README.md).

The cuda_jit and cupy_kernel rules use separate retention settings and manual review. Default path suffixes and index or binary markers qualify candidates. The cancellable activity pass rejects mixed payloads, links and unreadable entries before offering a folder. A changed descendant invalidates the indexed classification of its ancestors.

The app_caches rule uses exact Epic cache leaves from [Epic Games Launcher support](https://www.epicgames.com/help/c-32735058/c-36403860/pc-a20673770). The macOS bundle directory resolves to the same product as the Windows launcher for retention and activity checks.

Clean-up 3.0 adds the manual rule `chat_caches` (Telegram Desktop tdata/user_data cache and media_cache, only when `_chat_cache_evidence` finds the binlog and nothing but extensionless entries) and OBS logs under updater_and_logs. Resolve CacheClip, Adobe Media Cache and Dropbox .dropbox.cache are informational app_storage rows only. `CleanupPolicy.filters` (`SuggestionFilter`: ignored extensions, size floor, newest entries kept per rule) runs at the end of `find_cleanup` for every rule and incremental update and can only remove suggestions; a suggested folder holding an ignored extension at any depth is dropped whole. It is saved as policy version 4 only when used.

CleanupPanel publishes rule keys and the observation time only for the current complete analysis with reviewable candidates. MainWindow stores one timestamp per built-in rule in local settings across roots. The policy editor snapshots those times on open. The history contains no paths or custom rule names and is excluded from policy exports.

The Windows Toolhelp reader in core.process_names is shared by virtual-disk runtime validation and advisory application checks. The latter maps exact executable basenames to a fixed product list and never infers a GPU workload from Python. POSIX uses a bounded, cancellable /bin/ps query with no argument listing. Neither application checks nor missing matches grant operation authority.

CleanupPanel and CleanupReview each own an ActivityRow. A button starts one background name lookup. The widget keeps only recognized labels and local check time, discards cancelled replies on scan reset or shutdown, and never feeds the result into selection, estimates or removal. CUDA and CuPy require manual verification.

### Policy and exclusions

`core.cleanup_policy` validates versioned JSON rule enable/age overrides and independent clean-up
exclusions. Excluded descendants block whole-ancestor proposals while remaining in scan accounting.
`CleanupPolicyDialog` previews before/after candidates on cancellable workers, invalidates replaced
replies and requires an unchanged preview to save. MainWindow persists the policy in QSettings and
refreshes suggestions; invalid stored settings disable every rule until reviewed. No custom commands
or risk overrides are accepted, and each review receives the effective age metadata.

Path and browser profile exclusions reuse policy preview and persistence, including subsequent scans
started inside an excluded path. Every physical root and its ancestors are checked by basename
and absolute path. Cleanup skips protected personal trees before collapsing empty parents.
The preview samples the largest additions and removals.
`core.app_storage` combines visible suggestions with read-only Premiere metadata and personal storage
roots from the captured tree. It splits partially excluded personal folders into visible subtrees without changing their classification.
The report uses scan-time accounted sizes for totals, filters and budgets alongside named lengths.
`CacheReportDialog` filters these rows without adding them to cleanup proposals. Only a button press
starts `docker_usage` on a separate worker. The local engine's global build-cache size remains outside
scan totals. Closing cancels both workers and retains the window guard until they join.

CleanupPolicy writes version 3 only for per-product cache ages. Older documents retain their existing format. The browser_cache and app_caches recognizers resolve product names from directory layouts. A retention pass marks young caches and descendants as omitted and blocks whole-parent suggestions. Policy changes invalidate incremental decisions and expiry deadlines allow a retained cache to become eligible without a filesystem change.

Recurring policy fingerprint format 2 includes sorted per-application retention overrides. Format 1 cannot distinguish schedules that used different retention settings, so their proposals and comparison baselines cannot be reused.

### Suggestions page and index

**Clean up.** The Clean up tab has two pages. *Suggestions* (`CleanupPanel`): after every scan a
`CleanupWorker` runs `core.cleanup.find_cleanup`, one walk that tests each folder against the rules' path
endings (indexed by their last name) and each file against their name patterns, suggesting a matching
whole folders before checking each candidate for recorded access in the last day and protected personal data.
It then adds `empty_folders` (only folders known to be empty, the
outermost); it runs again after a move to the Recycle Bin or a folder rescan. The rules are data
(`cleanup.RULES`). *Duplicates* is the page below; both list their groups with `grouped_list`.

CleanupWorker publishes a CleanupAnalysis only for an accepted generation. Successful refills invalidate affected top-level branches. A root projection preserves direct file evidence and original parent chains. Coverage includes all branches. Rule expiry, clock rollback and unknown changes invalidate reuse.

CleanupIndex caches per-directory listings, coverage inputs, inactive decisions and direct rule matches. Changed branches, ancestor and project dependencies invalidate the relevant rows. Policy exclusions and custom rules force a fresh pass. The published cleanup scope separates protected matches. Only visible candidate rows with a fresh matching identity and rule may re-enter review. Navigation preferences are per interface mode. Cooperative pause checkpoints never block GUI signal polling.

CleanupTools filters a presentation list distinct from policy reasons. CleanupModel derives check states and selected sizes from row ranges. Only visible entries reach Review all. Qt restores application dialog geometry and remembers supported column widths, visibility and sort order per view schema.

system_files caches compiled Windows namespace prefixes by Windows and ProgramData roots only. _partition_managed still checks each target before review. The offscreen tools.measure_cleanup_review probe exercises the live cleanup panel, guarded partition and estimate dialog on synthetic snapshots without dispatching moves.

### Storage attribution

Storage attribution uses the most specific known program or path classification. Growth compares direct folder bytes from complete compatible observations. Only current policy-eligible suggestions can enter review.

StorageBreakdown assigns direct folder changes to the nearest currently visible app boundary. File-only owners and removed folders have no safe historical app attribution. The manually requested Docker sample uses a single pinned local engine query. Shared sizes are displayed separately.

`storage_growth.growth_by_app` groups signed direct-folder changes under their nearest current owner. A per-report ancestor cache avoids repeated walks. Conflicting ownership and shared disk-image parents are excluded from app totals. The ranking and drilldown share rows from one inventory, and only current candidates can enter review. Conflicting observations at the latest timestamp suppress surge alerts while identical repeats count once.

### Free up space planner and savings

`core.reclaim.build_plan` turns a space target and the results already in memory (clean-up groups,
duplicate groups with an explicitly kept copy, the captured largest files and the `Adviser`) into
ranked steps: lower-risk clean-up first, then duplicate extras and review-needed rules by size, then
a separate list of files no rule covers. It reads recorded nodes only, counts an entry once (nested
entries add only the remainder), never proposes protected, OS-managed, root or linked entries or a
kept copy, and is bounded (200 entries per step, 100 options, 10x look-ups: measured 0.24 s against
3.4 s unbounded on 50,000 refused extras), so it runs on the GUI thread without a tree walk.
`gui.reclaim_dialog` (File → Free up space, and a Clean up button) pre-selects nothing and only
emits the ticked nodes; removal still goes through `MainWindow.move_to_trash` and its questions.

`core/savings.py` (also exported from `allocation`) estimates reviewed selections without reading file
contents: outermost paths, logical bytes, unique hard-link allocation, conservative recoverable file-data
range after emptying Trash, and current free space. A hard-linked file whose other names remain offers
zero recoverable data. Unknown identities/coverage make recovery unknown; shared extents and directory
metadata remain outside the estimate. Windows cluster-rounded allocation is explicitly an estimate.

CleanupReview retains at most two estimate workers so one stale OS disk query does not block a new selection. Later changes are coalesced into a single pending request with no captured list. Shutdown clears the pending request before joining the workers.

Savings calculations read allocation_identity from packed metadata without constructing a full Snapshot. Per-group duplicate estimates skip free-space queries and use the single measurement collected for the whole root. Cancellation before or after this query suppresses the result.

### Review and queue

Group selection emits `CleanupPanel.review_requested`; `MainWindow.move_to_trash` also intercepts manual
selections containing a current suggestion. `gui/cleanup_review.py` shows a lazy checkbox table of all
outermost proposed entries with four columns for selection, path, logical size and risk/protection. Unchecked entries
never reach the existing protection and Trash questions; rejection does nothing. A cancellable estimate
worker updates the count and logical/allocated/recovery/free-space fields; Continue waits for that result.
`ReviewModel.risk_text` and `details_text` derive presentation from the same nodes, reasons and protected
places, without hidden duplicate columns or copied row state. The copyable scan scope stays above the
table; bounded read-only `QPlainTextEdit` details retain complete paths, rule, recorded modification,
logical/allocated sizes, risk, protection, evidence and consequences. Keyboard selection is explicitly
enabled, Tab leaves both table and details, and fixed action buttons remain below the recovery summary.
The path column stretches while the other columns stay bounded. Containing folders can still be opened
from the dialog. `tools/verify_cleanup_ux.py` exercises hidden native keyboard review, acceptance and
cancellation over private fixtures in five languages, three palettes and two logical desktop sizes.

core.review_queue stores per-root proposals by scanned Node identity, captured path and snapshot. ReviewQueue.plan checks attachment, ancestry, and exact duplicate decisions before folding selected descendants into their highest queued ancestor. The queue has no filesystem mutation methods.

Each scan tab owns a ReviewController. It collects explicit selections from cleanup, verified duplicates, media, reclaim and leftover views in a ReviewQueue; media and reclaim stay open after adding. TreeModel.branch_refreshed invalidates queued ancestors on branch replacement or refill without walking their descendants. The controller checks active cleanup suggestions and duplicate decisions before review and after confirmation. CleanupReview opens queued entries checked except manual-review rules; Remove selected rows acts on the highlighted rows, never on the check marks, and keeps the review open. `MainWindow.move_to_trash(..., review=True)` sends any batch of several entries a suggestion tool chose through the same CleanupReview before the question; the confirmation buttons follow `entry_move_prompt.name_answers` (a reversible move is the default, anything else defaults to Cancel). Esc stops scans only; `stop_operations` stops removals and Undo from the progress bar. Only successful moves remove entries automatically within the same scan.

ReviewModel uses scanned file and folder counts including the selected directory itself. It reads the native Windows or Linux inventory limit and the same offer duration as TrashUndo. This preflight performs no filesystem reads and grants no undo authority. Only the worker can prepare an exact native inverse operation.

The GUI preflight reuses a negative namespace check only for consecutive simple leaf names below a canonical Windows drive folder outside managed trees and their ancestors. The first entry is checked independently. Refusal disables sharing for the remaining siblings. No decision survives the pass. The worker still resolves each parent and checks the actual target before moving it.

For plain sibling nodes in a list or tuple, outermost uses ordered identity keys. Mixed inputs keep the two-pass identity map and reuse an ancestor check for consecutive siblings. Paced workers retain the complete per-entry traversal and both yield points.

## Removing and restoring entries

### Moving to the Recycle Bin

**Free space.** Context menu or Delete → a first question when system or program folders are among the entries
(`protected.protection_of` against `protected_places()`, read once from the environment; the most specific
place decides, temporary folders are free) → one confirmation → background validation and
a Recycle Bin / Trash move per entry (`file_actions.trash_receipt`: on Windows `core.windows_recycle` asks the
Shell's IFileOperation through ctypes with Qt's flags, so Python's lock is released while the Shell works, and
`QFile.moveToTrash` is used only when that interface cannot be created; elsewhere `QFile.moveToTrash`) →
worker-prepared removed-entry statistics → `ResultsView.forget`
→ affected-parent rescans. The tree and the largest-files
list allow several rows to be selected; the entries acted
on are `node.outermost` of the selection without the scanned folder (an entry inside a chosen folder goes with
it). `FolderTreeModel.remove_many` applies all completed moves and invalidates stale drive capacity
in one general structural layout change, remapping persistent indexes with no sorting hint. The
[Qt structural-update protocol](https://doc.qt.io/qtforpython-6.10/overviews/qtwidgets-model-view-programming.html)
explicitly supports a single layout change for discontiguous removals. `core.node.detach_many`
deduplicates outermost entries and filters each affected parent's captured child list once, preserving
its list identity and survivor order. It subtracts each parent's combined named totals from ancestors
without traversing removed or unrelated descendants. Foreign, root and virtual preview entries are
excluded by the model. The single-entry `remove` delegates to the same path. The
largest files, per-type and per-age totals and treemap are updated once before the rescans. Entries the system
refuses stay and are named in a warning.

`Node.snapshot` holds compact packed device/file identity, kind, size, nanosecond timestamps, attributes
and link count (`core/snapshot.py`). Windows listings lack identity, so the scanner makes an additional
no-follow stat (10k calls measured at 0.67 s). After confirmation, `TrashWorker` runs `core.operations`:
ancestors must keep their identity and not become links; resolved protection must match the approval;
each selected entry and all folder descendants must retain metadata and child names. A changed/missing
or incomplete entry is skipped; successful, skipped and platform-failed entries are reported separately.
The GUI detaches only moved entries, keeps failed entries and queues rescans of affected parents. Scans
and model changes are blocked during the batch; Stop cancels remaining entries and close waits for it.
These are immediate no-follow checks; Qt's path-based Trash call is not an atomic transaction with the
identity check, so it does not provide an OS guarantee against concurrent malicious path substitution.

`TrashWorker` prepares one named `Summary` over only successful moved subtrees, using the displayed
outcome's frozen age reference. A synthetic root borrows their node references without reparenting or
reading source paths. `ResultsView.forget(nodes, removed=summary)` applies those deltas and scalar
ancestor updates without statistical subtree traversal; a mismatched age reference is refused before
model changes, and the window retains its normal affected-parent rescan path instead of applying it.
Counted hard-link scopes retain whole-root rebuilding. Stop cancels further moves but finishes totals
for completed moves. Explicit closing uses `cancel(discard_results=True)` to cancel statistics through
a separate event while preserving `MoveResult`, journal/copy errors and native worker ownership.

`TrashWorker` prepares an immutable, scalar `MoveSummary` before delivery. The persistent
`CleanupCompletion` header retains counts/logical bytes and opens scrollable transient details without
resizing the analysis workspace. Its records/undo/original-folder rescan actions reuse existing owners
and guards, closing details before dispatch. A hidden result page closes its popup. No obsolete Node
tree or capacity ledger is retained: only source identity, baseline free bytes/time and later scalar
observations are copied. Only newer same-root observations update the displayed free-space delta;
both recorded device/inode values must be nonzero. The delta explicitly includes unrelated activity
and never substitutes moved bytes for freed space.

For platform failures, `TrashWorker` calls the read-only `core.lock_holders` diagnostics: Windows
Restart Manager registers up to 256 scanned files; Linux compares `/proc/*/fd` identities. Warnings
name observed holders and disclose incomplete visibility. Cancellation stops additional queries;
no process is shut down, and macOS reports that diagnosis is unavailable.

`MainWindow._without_managed` partitions recorded Nodes once instead of searching a refused list
for every survivor. `_show_skipped` retains existing notices for at most eight entries with at most
1,024 characters and no markup-like text; other preflight, invalidated-root and worker-skip batches
go to `gui.skipped_dialog`. The shared `gui.entry_report.EntryReportDialog` owns the read-only
viewport, literal tooltip encoding, full-row details and cancelable clipboard lifecycle; report
subclasses supply models and translated title/summary text. The refusal `SkippedModel` exposes all captured pairs in original order, formats only requested paths/reasons
and has no file-operation Node roles. Escape tooltip payloads for Qt rich text while preserving
literal markup, tabs and newlines; details and clipboard use raw plain text. The modal table uses
the existing yielding, quoted TSV clipboard capture. Register it in `_path_dialogs` to serialize
source actions; shutdown cancels pending capture. Returning during owner closing aborts preflight,
and dismissing the notice does not grant operation approval. No source reads, moves or result cap
are added by this display path.

`gui.failed_dialog.FailedModel` supplies the same report viewport with all failed Nodes in
result order and their captured LockReports. It formats diagnostics only on request, keeps every
observed name/PID, and distinguishes missing/incomplete visibility and raw query errors. These
observations do not prove the native move failure cause. `_show_failed` preserves a brief notice
only when count, process count, query-error state, text length and literal text permit it; other
failures use the complete table. `_show_entry_report` centralizes modal ownership/capture cleanup
for both report types. No diagnostic query, process action, move retry or authority is introduced.
GUI failure-flow fixtures model both complete and unsupported holder diagnostics and explicitly
inspect the modal report. The unattended-test guard dismisses any unhandled failure report and
fails fixture teardown, preventing a platform-specific dialog from silently awaiting a user.

Bulk questions and reports that list every entry (Trash with copies, copy errors, case-only renames,
duplicate links) set their details through `gui.lazy_details.set_lazy_details`: the standard box
starts with a placeholder and builds the complete list when the details are first shown or the box is
copied, never as a native dialog; tests read it with `full_details` (U-20261018-80).
`gui.entry_move_prompt.confirm_entry_move` presents ordinary Trash and protected-folder Yes/No
questions with PlainText set before assigning captured names/paths. Preserve Qt's ordinary default
choice and the protected question's explicit No, standard dismissal results and application modality;
retire each owned box after dismissal. The existing MainWindow approval/source rechecks remain in
place. Flow tests inject explicit modeled replies; actual Qt presentation tests restore this presenter
and verify literal single/bulk/protected text and button/keyboard/close parity with static questions.
The isolated Linux desktop probe temporarily binds this presenter for one ordinary fixture approval,
rejects unexpected protected/foreign/additional requests and restores it on every exit. A Qt timer
declines unexpected modal dialogs during approval and result pumping; it never approves them or
changes the global static question API. Native source/review/journal/receipt checks still run.

TrashWorker routes every source move through move_batch's optional boundary veto. The Windows
gate reads only a fixed local NTFS/GUID scope, per-volume recycling preferences and disabling
policy, refuses unknown/incomplete/full scopes and repeats the observation before dispatch.
Core source/ancestor identity and cancellation are checked again after the veto; skipped rows
retain ordinary durable audit and parent rescan. Passing observations grant no new authority
and do not lock OS preferences or guarantee retention. Native private diagnostics additionally
run the real worker for refused rows, preserve full hashes/IDs and inspect its durable audit;
raw Qt size-boundary probing remains confined to fresh owned disposable fixtures.

A changed-media request captures the original entries by parent object and basename before any listing detaches nodes. The modal reader closes before the normal listing worker starts. A requested continuation validates directory identities before and after the batch and compares the returned root snapshots before publishing. Only a successful refill of the same root can reopen the media survey. The worker binds old observations to the current nodes by stable snapshot and retries changed headers and orphaned hard-link aliases. Neither pending removal requests nor selections are transferred.

### Permanent deletion

`MainWindow.delete_permanently` is the only way into permanent deletion (Shift+Del, File and context
menus; never from Clean up, duplicate or recurring suggestions). It refuses Windows-managed entries,
asks the protected-folder question, then one default-No question, and only then creates
`gui.permanent_delete.PermanentDeleteWorker`. `core.permanent_delete.delete_entries` walks the scan
record iteratively, bottom-up, never the disk: before each removal it rechecks the no-follow snapshot
(link state, kind, identity, and for files size, times, attributes, link count), protection and
containment under the recorded parents, and calls the single `remove_entry`. Windows opens the entry
itself, compares the open object identity and marks that object for deletion; POSIX anchors the
parent by descriptor and uses `unlinkat`/`rmdir` (a swap between check and unlink cannot be excluded
there). Links go as links; mount points, other volumes, read-only entries and incompletely scanned
folders are refused; later arrivals stay and keep their folder. The batch is journaled first
(`deleted`/`partial` statuses), offers no Undo, reports every refusal and failure, and offers the
parents of refused/failed entries for a requested rescan. `test/conftest.py` wraps `remove_entry` and refuses any path outside pytest's temporary
directory; AST tests pin the single entry point.

### Journal and recent actions

**Audit.** MainWindow captures rule/manual/duplicate reasons in a `JournalApproval`. After all review
and confirmation gates, one set of final selected Node identities serves duplicate reason lookup
and verified-copy proof restriction. Cleanup reasons are also narrowed to that reviewed selection;
unchecked entries leave the audit map. Chosen execution order and original frozen proof order remain
unchanged; full duplicate groups remain available to the worker for complete pre-operation checks.
The verified-copy confirmation uses its own selected-identity set to filter frozen path details,
retaining the existing default-No/plain-text question and all matching receipt paths. `TrashWorker`
writes all approved events before acting and appends each platform result immediately, preserving Qt's
optional destination in `MoveReceipt`/`MoveResult.destinations`; skipped entries are appended too.
A failed approval write prevents moves, while a failed result write preserves the observed success,
cancels remaining moves and warns about incomplete history. `core.operation_journal` owns atomic
append-only daily/4 MB JSONL segments under Qt's application-local data directory, with native
cross-process locks, fsync-before-replace and 90-day/50 MB retention of owned segments only.
`RecentActions` loads metadata on a worker, shows the latest 500 outcomes and reports damaged/unavailable
segments. An approved-only record is unknown after a crash; it is not a restoration receipt. CSV
exports are atomic worker writes with home-prefix redaction. Close joins all reads/exports.

Journal v2 reads v1 records with unknown sizes. Aggregate all retained outcomes and render up to 500 rows per month. Free-space changes include other disk activity and are never summed. Retry resolves the current identity and requires review. Restore uses the active undo offer.

JournalApproval freezes the checked rows’ origins beside their cleanup or duplicate reasons. Events with origins use journal version 3 and a bounded list of unique source identifiers. Other writes remain version 2. Readers accept versions 1–3. Undo preserves origins in its separate approval and result events. The per-item CSV appends review_sources with pipe-separated identifiers. Batch summaries retain their original byte accounting.

TrashWorker exposes the immutable BatchObservation used by the journal. CleanupCompletion and RecentActions use the same formatter for the reviewed ceiling, logical bytes moved and observed free-space change. A later scan updates only the separate scan comparison. The completion panel issues no extra disk queries.

### Undo and restoring

`core.trash_restore` freezes pre-Trash origin/parent identities and prepares only actual recognized
current-user freedesktop destinations with matching percent-decoded Path/DeletionDate receipts.
Linux descriptors/mount IDs anchor files/info/original parents; iterative complete payload snapshots
reuse bounded no-follow bin inventory (100k entries/128 levels), without traversing other bin items.
An explicitly selected plan is fully rechecked before native exclusive restore. Post-rename changes
attempt exclusive rollback; failure reports the actual retained original/Trash locations. Successful
restoration removes only its captured recognized `.trashinfo`; metadata failure reports restored=True
and a retained receipt, never a false payload-preservation claim. The rule in CLAUDE permits only
this scoped receipt cleanup, never payload deletion. Native fixture proof runs without Qt/elevation
in its own Linux CI job. `core.recycle_shell` owns a bounded current-user Shell enumeration, exact canonical original-path /
payload-identity matching and canonical `undelete` through a native context menu. It owns STA COM
initialization, interface/string/menu release and native collision UI without answering it.
`core.windows_restore` captures bounded no-follow payload/receipt/parent observations, rechecks them
before invocation and observes actual restored identity/location and receipt cleanup. It performs
no manual Windows payload or receipt deletion; unconfirmed native completion remains visible. Once the
restore is confirmed it waits at most `_RECEIPT_GRACE_SECONDS` (1 s) for the `$I` receipt, which Windows 11
keeps; the retained note goes to the journal, not to a warning. Matching ignores a Windows folder's own
index size on both sides (`trash_restore._unchanged`), so large folders and older journals still match. Native fresh CJK-folder validation confirmed identity/hash/empty-folder restoration
and recorded this Shell's retained receipt. `TrashWorker` captures origins before native Trash and prepares complete frozen inverse plans after
successful receipts. `gui.trash_undo` owns the 8s status-bar offer, frozen root/deadline and timer;
`gui.undo_worker` owns native restoration and new durable inverse approvals. Original audit records
remain intact; new undo records have distinct ids/batches and additive restored outcomes. Captured
parent references avoid GUI tree traversal and detached-path reuse. Offer expiry, new scans/actions,
path dialogs and close discard authority. MainWindow serializes inverse work with scanning/Trash,
offers source parents for a requested rescan after a restore and joins native work before close.
Late partial/receipt/audit results remain visible in plain text; a replaced tree receives no rescan.
An occupied copy redirect is refused without removing it. Native Windows owned-fixture GUI proof
confirmed button/action/hash/empty-folder/audit/rescan behavior; Native Linux CI verified normal GUI capture, exact private-bin restoration, receipt cleanup/container preservation
and source-parent rescan on fresh fixtures.

The GUI captures TrashOrigin before each actual approved Trash call, prepares frozen native plans
on its TrashWorker after successful receipts and offers them for 8 seconds. Failed optional capture
does not reverse or block the original approved Trash; reasons remain visible. GUI-only UndoEntry
retains the original immutable audit record and affected parent node; native plans never depend on
a detached Node.path. Expiry/root changes/new accepted actions/close discard offer authority.
UndoWorker checks expiry again before durable new inverse approvals and mutation, serializes native
restoration with scans/Trash/path dialogs and retains UndoBatch before queued delivery. Cancellation
skips unstarted entries; close joins native calls and reports late observed results. Automatic source
parent rescans wait for offer expiry or inverse completion; a replaced tree never receives a late
rescan. Parent references avoid a GUI-thread tree walk.

Native Linux GUI CI verified the normal capture/preparation/native-restore/receipt cleanup/container preservation/
parent-rescan path on newly owned private fixtures. Windows GUI native proof and both nine-job CI runs
passed; no existing user bin was emptied.

### Recycle Bins

`gui.bin_dialog` extends the volume survey with explicit Windows single-drive native emptying.
Two GUI questions capture drive/bytes/item count and permanent-operation scope; EmptyBinWorker
rechecks totals through core.trash_size before SHEmptyRecycleBinW. Empty/null, nonlocal, incomplete,
empty and changed totals are rejected. The modal view blocks Stop/close/activation while the native
call executes, joins owned threads and refreshes capacity/bins on completion or partial failure.
Welcome, Clean up and View share this entry point. No scanned path deletion is added.

Linux `BinApprovalWorker` inventories `core.bin_empty.prepare_bin_empty` before two default-No questions
listing every exact recognized current-uid files/info path, logical payload bytes and top-level count.
Canonical mount roots, private uid directories and full bounded no-follow metadata/receipt matching
are mandatory; unknown, special, foreign, linked scope or nested mount entries disable approval.
`empty_posix_bin` re-derives the entire plan before deletion and pins component directories with
O_NOFOLLOW plus descriptor mount IDs/ancestor identities. Reverse-order unlink/rmdir removes only
captured payloads and their matching receipts, never original paths or bin containers; payload links
are unlinked without following targets. Concurrency is not transactional: changed entries and partial
errors remain visible with removed counts. Survey Stop/close joins and suppresses late approval; active
emptying blocks Stop/close. Completion refreshes volume rows/bin labels and invalidates the old main
capacity ledger, including stale analyser replies; rescan rebuilds recorded tree/accounting.
The private ext4 validation tool tests native scoped removal and unchanged outside symlink targets.
macOS `core.finder_bin` surveys the private home `.Trash` and mounted `.Trashes/<uid>` through a
trusted complete `QStorageInfo` provider injected by the GUI. Unavailable/omitted/oversized root sets
disable global approval; physical scopes are deduplicated, total metadata capped at 100k entries/128
levels and no-follow descriptor surveys reject foreign/special/linked/mounted/changed entries.
`SCDynamicStoreCopyConsoleUser` must match the unelevated process uid (never root); its copied CFString
is released. The account home comes from pwd rather than an overridden HOME. Unknown/switched user
identity disables approval. Native console/account behavior is included in the pending Mac validation.
Two default-No plain-text questions list all scopes/roots, logical bytes/items and Finder-wide
irreversibility, independent of row selection. The worker compares a fresh entire plan, invokes only
fixed `/usr/bin/osascript -e 'tell application "Finder" to empty the trash'` and awaits replies without
shell/path interpolation or termination. Finder can also remove new arrivals. Automation/native errors
and remaining/inaccessible Trash produce visible failures and fresh metadata; Finder may continue after
an error. All lifecycle/capacity invalidation paths are shared with Windows/Linux.
Disposable POSIX fixture tests and mocked subprocess checks do not prove native macOS/Finder/APFS
semantics; #4/#21 remain blocked by the absent native environment.

`gui.bin_labels.BinLabels` owns cancellable metadata-query threads independently of scans and cleanup
suggestions. Manual Refresh, completed Trash operations and bin-manager close query at most 256 ready
mounted roots off the GUI thread, prioritizing the current scan's Qt-resolved drive. Labels begin
unqueried, distinguish partial/unknown totals from zero, and show known amounts/errors as plain text.
Welcome caches per-root values; Clean up receives only its scan's drive. Unit/language changes reformat
cached values without OS queries. Replacement/full scan cancels and invalidates old replies; closing
joins all owned threads. No bin totals are summed into tree accounting or cleanup eligibility.

`core.trash_size` exposes read-only Windows SHQueryRecycleBinW totals or iterative POSIX logical
payload inventories with cancellation, omitted metadata and explicit incomplete/error states.
`core.allocation.allocation_unit` distinguishes known Windows clusters/POSIX fragment granularity
from the scanner's fallback estimate. VolumesDialog owns a worker that refreshes Qt storage values,
retains up to 256 ready mounted roots and complete counts, queries bins and delivers scalar rows to a
numeric-sort proxy and native free-space delegate. Welcome/View entry points activate the same modal
flow; double-click joins the worker then asks MainWindow to scan a root. Closing discards late replies.

The 64 MiB sparse fixture reported successful Qt Trash but no native bin item; its emptying was
not approved or claimed. It remains in the allocation proof; recovery now uses a separate 8 MiB
sparse fixture. Post-Trash pending records persist actual receipts/free/bin metadata before native
emptying authorization, including an explicit incomplete phase when counts differ.

Private Windows validation records six sparse logical lengths after the actual recovery cases.
`windows_sparse_trash_probe` separates Qt success, source disappearance, native-bin retention,
read-only observed preferences and OS free changes; missing inventory grants no emptying authority.
`validate_windows_sparse_trash` repeats only that diagnostic on a fresh larger VHDX. Owned creation
and the fixed PowerShell RAW/no-host formatter whitelist exactly 512 MiB/2 GiB and check the selected
capacity. CI runs each command separately and always retains partial JSON. Existing user bins,
registry settings and backing images are never selected or modified by this diagnostic.

### Windows-managed files

`core.system_files` recognizes anchored Windows-managed namespaces and returns stable explanation/tool
keys. Details displays translated guidance with explicit GUI-only tool launch (fixed settings URIs or
absolute System32 executables, no cleanup commands). MainWindow hides/filters direct managed targets;
operations rejects managed resolved paths and managed descendants even after general protection approval.
Recognition never relies on an arbitrary basename, and extended local Windows path prefixes are normalized.

## Duplicates and similar files

### Exact duplicates

**Duplicates.** The Duplicates page (`DuplicatesPanel`) runs `core.duplicates.find_duplicates` on a
`DuplicatesWorker` only when asked: files of the same size (1 MB and up unless another size is chosen) are
hashed on a thread pool, first their first 64 KB, then, for those still alike, the whole file; hard links
(same device and file number) count once. Progress reaches the window at most ten times a second; Stop is
checked before every file and every 1 MB. The groups are dropped on a new scan and pruned (`Node.is_in`)
after a move to the Recycle Bin or a folder rescan.

`DuplicatesPanel.choose_kept_copy` replaces only its current decision, clears all previous
savings/checks, marks the captured member through `GroupedListModel.set_group_keeper`, refreshes
bounded group labels and starts the existing estimate/check worker. The model validates group and
member identity before mutation, retains every captured member tuple and notifies only old/new
keeper first-column display/font cells, including repeated identities. It never reads file metadata
or sorts members. Current/persistent indexes, selections, collapse and column state survive;
ordinary viewport resizing can clamp scroll to the available range. The original search result is
unchanged. Busy/late-worker guards, explicit-keeper bulk exclusions and operation review remain in
place; membership changes still use their existing rebuilds.

`duplicates.estimate_duplicate_savings` uses each group's explicit `kept` copy; undecided groups have
unknown allocation/recovery. `DuplicateGroup` retains the verified full digest and open-file metadata
proofs only for its members. Hashing checks no-follow path snapshots and handle identity/metadata
before/after reading, skipping known cloud placeholders. Windows handle change time is compared to
itself because path/handle ctime can differ. `DuplicateSavingsWorker` checks every member's coverage,
membership, protection, hard-link aliases and original proof before extras can be selected.
`DuplicatesPanel` requires a user choice, marks the kept path, recalculates estimates and discards stale
workers. After approval, `TrashWorker` fully rehashes and rechecks each group immediately before its
batch; a failed check skips all selected members and queues a rescan. Platform move failures can still
produce a partial batch; path-based Trash calls are not an atomic group transaction. All workers join
on close. The displayed extra-copy sum is explicitly logical; shared extents remain unknown.

`core.duplicate_folders` builds iterative bottom-up folder signatures from the verified file-group
digests, without extra content reads. Every nonempty file must be hashed and relative names, sizes and
empty-directory structure must agree; unknown/error/link branches invalidate ancestors. Outer matches
collapse covered nested pairs while preserving an additional outside copy. `DuplicateResult.folders`
is shown as bounded read-only comparison lines above file groups, cleared by tree edits. It is never
used as authorization to move whole folders.

Duplicate hashing feeds ordered results from a bounded deque into regrouping for both prefix and full-content rounds. The reader computes byte totals from equal-size buckets and closes its pending iterator on early exit. The worker pool joins all running reads before returning.

### Hard links instead of copies

`core.duplicate_links` previews exact explicit-keeper replacement pairs without payload reads or
mutations. It freezes path/scan/handle/parent observations and limits selection to 1,000 extras,
refusing protected/changed/special/cloud/already hard-linked decisions and other device/mount rows.
Full verification rereads both main files and every Windows ADS without a large-file length fallback,
checks the original duplicate digest, strict POSIX xattrs and bounded complete native resource forks.
Native macOS attribute payload has a 64 MiB aggregate cap; unavailable complete values are refused.
Cancellation never grants mutation authority. `core.duplicate_link_ops` executes explicitly reviewed
plans with fresh complete group/pair verification, anchored same-volume temporary hard links,
exclusive old-copy backups and exclusive publication. `core.link_io` permits retirement only of the
captured owned backup after complete re-verification and temporary-alias cleanup with another live
keeper name. Windows pins DELETE handles and uses disposition-on-close plus DELETE-sharing ADS
readers; POSIX unlinks only from the captured parent descriptor. Own keeper link-count/ctime changes
are carried forward; unrelated changes stop the group. Exclusive rollback never overwrites arrivals.
Outcomes retain actual published state and backup/alias paths after cancellation or failure. Both
keeper and extra parents need a fresh scan; freed capacity is unknown. The scoped CLAUDE exception
requires explicit review explaining shared future data/metadata and no Trash copy. Native owned
Windows multiple-copy/ADS/rollback/cancel/collision tests passed; Linux CI passed the native executor.
`gui.duplicate_link_dialog` owns frozen bounded explicit-keeper previews with literal path/refusal
tables and default-No review (shared future data/metadata/security; no Trash copy or automatic Undo).
Similar-photo/folder matches never enable linking. `gui.duplicate_link_worker` persists distinct batch
approvals before execution and original-extra-identity per-outcome audits via the additive completed
callback. Approval failure prevents mutation; result-audit failure cancels later work while preserving
published aliases. Both workers retain/guard results and cancel/join on stop or dialog/parent close;
late partials and retained paths remain visible. MainWindow's operation_busy includes owned path
dialogs to serialize scan/Trash/Undo; only the same current root receives a complete post-attempt
rescan, invalidating keeper/extra snapshots, capacity and duplicate decisions. Native Windows owned
CJK/ADS GUI proof verified three aliases, independent original audit identities and full-root refresh;
native Linux CI passed the same owned workflow, audits and complete-root refresh. Native macOS CI
verified ordinary core linking and full metadata; protected GUI approval remains #4.

The Duplicates panel offers *Link the extra copies* only for idle exact-file searches with explicit
keepers. `gui.duplicate_link_dialog` owns a frozen metadata-preview worker, lists every exact pair/
refusal and requires default-No plain-text approval with complete Details and shared-future-edits/no
Trash/no automatic Undo warnings. `gui.duplicate_link_worker` writes separate operation approvals
before execution and per-outcome audits with original identities, additive linked status and reason
duplicate_links. Approval failure prevents execution; result-audit failure retains actual success
and stops later rows. Workers retain outcomes before signals; stop/close joins native work and shows
late partial/retained paths in plain text. MainWindow serializes path dialogs with scan/Trash/Undo,
expires old Undo offers, then fully rescans the unchanged current root after any attempted batch.
Both keeper and extra snapshots, capacity and duplicate observations refresh; replaced roots cannot
receive an old refresh. Native Windows CJK/ADS GUI evidence verified three aliases, original audit
identities and full-root refresh. Native Linux CI passed the same fresh owned GUI/native workflow,
audits and full-root refresh.

### Similar photos, documents, audio, video and folders

`core.similar_photos` groups 64-bit signatures by an observed representative, without transitive
chains or exact-duplicate authorization. Disjoint d+1 bands guarantee a matching band for distance d;
the 0..8-bit index preserves the earliest matching representative, with linear fallback for 9..16.
Six-thousand random signatures, five interleaved runs at distance four: linear 2.36056 s versus bands
0.04139 s; a measured BK-tree was slower than linear and is absent from the implementation.
`photo_reader.py` keeps Pillow outside the stdlib-only core and decodes only recorded image categories
using fixed native formats, guarded source snapshots, EXIF orientation and the first animation frame.
It compares grey 9x8 neighbour pixels, re-reads only displayed members for memory-only thumbnails,
refuses changed/link/cloud entries, deduplicates observed hard-link names and caps source bytes,
pixels, successful signatures and thumbnails. Decoder calls finish before Stop/close can join.
DuplicatesWorker captures a separate photo mode and threshold; DuplicatesPanel reuses the grouped
list with bounded icon rows, disables exact keeper/extra selection and recovery estimates, and drops
photo results on tree edits. Mode changes/new scans invalidate worker identities, all workers join
at close, and manual file actions retain MainWindow's confirmation/protection/snapshot flow. Hash
collisions remain possible; group members need not match each other, only their representative.
Runtime requirements and all five build guides include Pillow; executable releases install a verified
pinned Windows 3.12 wheel from .github/requirements/photos.txt, outside the publishing job.

Burst searches read original EXIF time, fractional seconds, offset and camera information in the guarded photo decoder. Groups separate models, offsets and recorded body serial digests. Consecutive shots must be within two seconds and within the visual hash threshold of the first shot. File timestamps are never substituted. Results are review-only and the initial three-column view follows capture order.

`core/similar_documents.py` groups text-like files (text, code, CSV, JSON, XML/HTML, YAML, DOCX/ODT main part; first 2 MiB, read through `archives.opened`; damaged or unsupported archives are skipped) by 64-range one-permutation signatures: word shingles in the text mode, key/tag/column sequences in the structure mode. Candidates come from 16 LSH bands of 4 ranges, bucketed one band at a time; each bucket compares members with at most 64 representatives, and exceeding that sets `limited`. It returns SimilarPhotoResult so the duplicates panel shows the groups for review only. `duplicates_compare.recommend_chain` applies keep rules in order as tie-breakers and returns a keeper only when one member remains. `gui/image_overlay` composes the two compared previews as a difference or a slider blend.

Audio fingerprints sample up to 12 seconds from an 8 MiB prefix using optional FFmpeg. Folder structure, photo variants and spectral similarity never establish byte equality or recoverable space.

FFmpeg receives the verified open file through standard input when the user requests a timeline frame. The fd demux input permits seeking without passing a local path. A rejected seek retries sequentially after rewinding the underlying OS handle, sharing the eight-second deadline. The slider increases its tick size for durations beyond the signed 32-bit millisecond range while typed times retain millisecond precision.

The folder overlap worker indexes direct file names case-sensitively. It caps indexed memberships at 500,000, candidate lookups at two million and displayed pairs at 1,000, reporting partial coverage. Folder rows retain the two scanned nodes. LiveCompareDialog can compare their recorded trees without rescanning and only hashes selected pairs. Pruning the scan invalidates this dialog. Read-only name overlap supplies no file groups or savings.

The archive comparison worker hashes sorted normalized ZIP member paths, sizes and decompressed bytes with SHA-256 under the existing verified descriptor. It accepts stored and deflated regular files only. Per archive it limits reads to 32 MiB, the central directory read to 2 MiB, entries to 10,000 and expanded bytes to 256 MiB. The search stops after 10,000 archives. All groups stay in the heuristic result path without duplicate proofs.

### Comparing copies

CopyComparison keeps two or three distinct model rows visible. Locking the left position only changes navigation. Each opt-in image preview uses a separate scroll area linked by relative scrollbar travel. Hiding the middle pane clears its current reader and preview. All three panes join the existing WorkerDialog shutdown path. Only explicit exact-copy decisions can return a persistent keeper index.

The photo reader captures Pillow’s detected source format before generating PNG thumbnails. CopyComparison limits recommendations to visible group members. A preferred format ranks matching photos by pixel count without new file reads or changes to keeper authority.

VideoTimeline coalesces changes for 200 ms and runs a single cancellable reader for the visible copies. Keyframe sampling uses the existing 8 MiB pipe. Timeline requests use a verified seekable descriptor with the same FFmpeg concurrency cap and timeout. Keyframe ordinals do not imply matching timestamps. Changing the requested position or membership clears prior frames and cancels the reader. WorkerDialog joins it before dismissal.

## Media

MediaDistribution groups final outcomes by normalized extension after hard-link resolution. Each timed result carries its latest worker duration, including source validation and cache promotion. The aggregate sums overlapping work and excludes queue wait and batch hint lookup. A format opens a read-only filter in the diagnostics table and never grants removal eligibility. The benchmark verifies both classifications and per-format counts across fresh workers.

MediaDialog schedules one selected breakdown at a time behind earlier readers. GroupWorker groups only entries already included by the survey, using direct parent paths, local modification dates, duration bands or codecs. Camera and original capture date request a verified prefix of at most 1 MiB per raster source. A missing tag yields an unknown bucket. Source validation failures are omitted with a count. Photo tags remain in memory and do not enter the shared header cache. A cancelled or obsolete worker cannot replace the active rows.

MediaReaders.quick bypasses the external video reader after a native header miss. Deferred videos remain in size totals and are eligible for selective full retries. Deferred states never enter either cache. Quick mode bypasses cached video diagnoses while successful metadata remains reusable after source verification. The offscreen mixed-media benchmark uses PyAV solely to produce temporary fixtures and the application's existing FFprobe path for the full survey.

MediaCache retains up to 100,000 snapshot, suffix and parser-version keyed records in memory. Source checks bracket the use of every hint. ComparisonScope filters groups without authorizing changes. Metadata matches cap at 250,000 files. Optional FFmpeg samples at most three keyframes from an 8 MiB prefix for up to 10,000 videos over guarded pipes.

Media jobs capture one immutable cache key from the original name and snapshot. The same key drives memory lookup, SQLite lookup and publication. Workers recheck the node after descriptor validation and the coordinator checks again before accepting results. Version 3 invalidates earlier media hints. Identical serialized headers share decoding only within one lookup batch. Source verification remains per file.

Source verification compares packed snapshot metadata before decoding the current record. The Windows descriptor comparison alone can tolerate the path versus handle ctime difference. No-follow path checks, before/after handle comparisons, file identity, attributes and link counts are preserved.

The media coordinator prefetches at most 128 advisory headers per SQLite query. Runs of up to 32 independent hits are checked together; while each no-follow identity check averages under 200 µs they run on the coordinating thread (the pool's hand-off cost more than the checks), otherwise in the reader pool. A cache hit is shown only after `stat_snapshot` of its path matches the scanned snapshot; no hit skips that check. Each source still passes a no-follow path check, descriptor checks before and after use and a final path comparison. Cold probes and explicit retries run independently. Failed validation cannot promote a stale hint in the LRU.

MediaDialog shares the filtered model and selection between list and Gallery. A bounded paint queue processes one thumbnail at a time. Technical properties use guarded opens, a bounded prefix and explicit selection. Metadata probes have no authority to approve moves.

Gallery scrolling restarts a 120 ms single-shot timer, removes offscreen indexes and requests cancellation of a departed active tile. The dispatcher rechecks visibility before starting each thumbnail. Shutdown hides the view before cancellation so later paints cannot queue new reads.

`core/media_flags.py` derives 4K/8K (long side), orientation, long video, whole-file bit rate and unusually large picture flags from values the media survey already measured, and `export_media` writes every surveyed file (state, reason, retryable, size, pixels, length, codec, bit rate, flags) atomically as CSV. The media dialog shows bit rate and flag columns, filters by `flag:<name>` and exports through ExportWorker, which WorkerDialog joins before closing.

## Renaming, moving, copying and archives

### Moves, renames and rules

`core.namespace_moves` prepares bounded read-only source/destination plans and executes explicitly
approved same-volume namespace changes. `core.no_replace` captures every ancestor identity and anchors
Windows handles or descriptor-relative POSIX components. Windows os.rename, Linux renameat2
RENAME_NOREPLACE and macOS renameatx_np RENAME_EXCL provide exclusive native rename, without an unsafe
fallback. Revalidation refuses protected/unavailable/incomplete/changed sources and
protected/descendant/colliding/cross-volume targets; outcomes include both affected parents.
Verified post-rename inode receipts permit subsequent hard-link aliases despite rename ctime changes,
without changing the captured tree or ordinary Trash validation. An unexpected receipt attempts
exclusive rollback; failures retain visible paths. Concurrency is not transactional. `gui.namespace_dialog` owns immutable-request preview and approval
workers, exposes every outermost pair in a read-only copyable table, invalidates plans on input changes,
and requires a default-No plain-text question with all eligible pairs in Details. All shared tree,
Search and Largest context routes preserve exact Node selection and reject detached/root/busy scopes.
Options freeze during operations; stop/close cancel and join, while identity guards reject old replies.
Per-item outcomes remain visible, including errors received while closing/joining. Snapshot validation
also rejects changed cloud attributes/link counts even if content dates and lengths stay the same.
The operation worker rescans affected parents outside the current root
and reports counts/errors; after joining, MainWindow invalidates capacity/old analyser replies and
offers the current root for a requested rescan, which refreshes both affected parents within it. Native macOS remains unverified.

`NamespaceDialog` and its `CopyDialog` subclass display one plan in two resizable views sharing the same proxy and selection model. Fixed row heights and linked vertical scrolling align paths. Selection is for comparison and copying. Confirmation still covers all eligible entries in the original plan. Outcomes are keyed by node identity, independent of display order, and shown beside preview reasons.

`BatchQueue` extends `TaskControl` for a single approved plan. `queued_items` parks the worker before acquiring the next pair’s directory handles, preserving hard-link receipts and verified proofs across pauses. Cancellation wakes a parked worker. A stopped job still waiting for source readers publishes an empty canceled result synchronously and its dispatch guard prevents a later start.

`core/rename_template.RenameTemplate` validates rename patterns with padded numbers, date/time, parent and media tokens plus a bounded regex find with literal replacement; `prepare_namespace` accepts it as `pattern`, and the rename dialog builds one only for patterns beyond the four basic tokens. `je_file_tree/rename_facts.media_facts` reads pixels, camera, capture date, artist and title from at most 1 MiB of headers through `archives.opened` on the preview worker. `core/type_groups` maps files to six type folders (`group_by="type"`). `core/organize_rules` holds ordered OrganizeRule conditions (types, extensions, minimum size, minimum age) and turns each rule's files into one prepare_namespace preview, combined into a single NamespacePlan executed by the existing reviewed move path.

`gui/organize_dialog.OrganizeDialog` subclasses NamespaceDialog: a RuleEditor table builds an OrganizeTemplate, the preview worker runs `prepare_organize`, and confirmation, pause, stop, results, journal and export are the move dialog's own. Selected folders contribute their direct files (at most 1,000). Templates are kept in the settings key `organize_templates` as a validated JSON list (TemplateStore) and can be imported and exported as JSON. `media_info.MediaInfo.album` (MP4 ©alb, Vorbis/FLAC album, ID3 TALB) feeds the `{album}` rename token.

### Verified copies

`core.verified_copy` prepares exclusive ordinary-folder copy plans, including cross-volume targets,
and returns CopyProof observations after complete name/count/length comparison and SHA-256 comparison
below 64 MiB. Larger streams remain length-only. Reverification is mandatory before the existing
approved MainWindow Trash route; core copy APIs never remove/Trash/redirect originals. Protected
ordinary sources can be read, without granting Trash approval. Links/special/cloud/reparse/incomplete/
changed/mounted sources and protected/descendant/colliding targets are refused. Partial copies are
retained and named, cancellation preserves originals and failure stops the batch.
`core.copy_io` anchors directories and verifies no-follow source descriptors/path metadata across reads,
uses exclusive creation and bounded chunk reads, rejects destination filesystem/Linux mount changes,
and applies metadata after children. `core.copy_platform` wraps exclusive native Windows CopyFileExW
with PROGRESS_STOP (keeps partial data), bounded ADS queries/comparison, and macOS descriptor fcopyfile
with bounded resource-fork/attribute comparison. POSIX xattrs copy/compare strictly; native APIs have no
unsafe fallback. Files retain platform-supported metadata; Windows directory security inherits its
destination and POSIX setuid/setgid/sticky bits are omitted. Native macOS same-volume copying is
verified on owned CI fixtures; cross-volume and later Trash/redirect remain unverified.
Concurrency is observational, not transactional.

`gui.copy_dialog` reuses the owned namespace-preview lifecycle, refuses same-volume GUI pairs,
shows filename progress and retains CopyResult before queued delivery. Frozen CopyApproval proofs
are offered only after a successful uncanceled batch. No original Trash follows copying automatically.
A separate finish action routes through MainWindow.move_to_trash, existing protected-source
questions, a default-No plain-text copy/Trash confirmation and the existing operation journal.
TrashWorker anchors copied destinations/source parents, re-verifies immediately before each OS
Trash, stops remaining moves on failure, and optionally invokes core.copy_approval.redirect_copy
only after success. Native exclusive junction/symlink creation refuses occupied original paths;
redirect errors retain the copy/Trash receipt and report paths separately from verification errors.
Windows may retain an empty source directory on native junction failure. Destination parents
rescan on the copy worker; trashed sources leave the tree in place and the current root is offered
for a requested rescan. MainWindow tracks path dialogs and joins them on parent close before destroying scan trees.
TrashWorker retains MoveResult before queued delivery; parent close joins it and reports late copy
verification/redirect failures before dismissing the window.

### Archives and compression

`core.archives` reads guarded ZIP directory metadata and builds an iterative virtual inventory,
separate from real Node.children. Third-party 7z/RAR adapters in `archive_formats.py` keep the core
stdlib-only; they use metadata listing APIs, never extraction, CRC testing or external commands.
RAR requires an unrar/bsdtar PATH entry and otherwise remains a plain file with a tooltip reason.
No preview hydrates known cloud placeholders or follows source links. Physical metadata reads have a
32 MiB cumulative budget; encoded 7z headers also have a declared decoded-size guard before decoding.
Inventories cap entries/names/depth and reject member links, unsafe paths and conflicts with visible
omission counts. Declared uncompressed bytes are separate from allocation and verified content.
FolderTreeModel exposes expandable completed archive files and attaches display-only children through
an overlay; NODE_ROLE and node(index) return None for virtual rows, preventing all filesystem actions.
Charts, lists, history and exports continue traversing only real scan children. Virtual rows are marked
in all languages, have no allocation/share/date fields and are hidden while the real-entry text filter
is active. ArchiveController owns at most two lazy workers; the source context menu can stop a read.
New scans and tree edits invalidate replies/overlays, and close joins current decoder calls. Failed,
unavailable and encrypted-header archives remain plain files with reasons; a rescan permits retry.
Installed py7zr/rarfile decoder dependencies are collected by Nuitka; Windows 3.12 executable releases
install verified pinned wheels from .github/requirements/archives.txt outside the publishing job.

`core.compression.compression_plan` surveys recorded extension-based candidates on a worker, excludes
hidden/system/compressed/sparse/reparse/cloud/offline/unknown records and keeps the largest 1,000 files
with full counts. Potential savings are only 0..recorded candidate allocation, not a predicted rate or
recoverable-space guarantee. Windows filesystem/cluster queries retain unknown state; no file payloads
are read. `gui.compression.CompressionDialog` owns/cancels/joins its preview worker, reuses numeric
tables/Ctrl+C and routes exact recorded-file activation back to ResultsView. The Windows folder menu
offers NTFS/XPRESS8K compression and restoration for only the listed (at most 1,000) files. Restoration
lists all safe recorded types because WOF flags can be absent. A default-No plain-text question names
scope/mode/count/size/partial/performance/free-space risks; no command runs before approval.
`core.compression_ops` checks current fixed local NTFS, recorded folder identity and exact file paths,
pins all ancestors/files with read/no-delete handles and revalidates snapshots, single-link local
regular state, protection/system-managed exclusions and allocation. Per-file compact runs from the
OS system directory without a shell, recursion, wildcards or directory defaults; restoration invokes
both /u and /u /exe. Owned `CompactWorker` retains failures/partial results. Stop/close terminates,
waits and joins the current subprocess; the dialog cannot start another operation or select files.
On attempted operations MainWindow offers the exact branch/root for a requested rescan with a transient
per-file allocation override, preserving the user's default scan option. Matched before/after known allocation remains
separate from unknown measurements and is not guaranteed freed capacity.
`tools/validate_windows_compression.py` creates only fresh owned NTFS fixtures, checks SHA-256 and
restoration, an owned junction's untouched peer and hard-link refusal, and atomically writes evidence.
The Windows CI matrix runs this probe on Python 3.11–3.14 and preserves its artifacts.

## History, comparison and budgets

### History

`core.history.ScanHistory` writes stable completed full trees on the existing ScanWorker, before
publishing its outcome. Compatible file-tree/1 JSON has a bounded first-line owned history header and
one serialization fragment per line; history's reader uses an iterative stack for deep trees. Root
buckets are SHA-256 of normalized absolute selected paths. Defaults are enabled and a global 1 GiB cap;
QSettings options are captured for each future scan. Stopped scans and branch rescans do not save; read
errors are recorded as incomplete. Save failures report separately and preserve successful scan results.
After atomic publication, retention completes and the completed outcome stays complete even if Stop
arrives late. Oversized snapshots fail before publication. Oldest validated owned metadata is removed
across all buckets under the journal's native file-lock helper, never its recorded source paths. POSIX
retention is descriptor-relative with O_NOFOLLOW; Windows root/bucket handles use GENERIC_READ and no
FILE_SHARE_DELETE to pin paths and reject reparse points. Unrecognized/linked/damaged metadata is retained
and reported, not removed to satisfy the cap. Lower caps apply on the next save; disabled history remains
readable. `gui.history` owns bounded header/tree readers, a palette-based line chart, a read-only copyable
table and settings dialog. Selecting history loads a stable SavedScan on the dialog worker, closes/joins,
then reuses CompareWorker and the existing Changes tab. Stop/close rejects queued replies. History does
not schedule scans or authorize cleanup.

`core.history` also writes optional versioned measurement metadata for named logical bytes: the
actual scan inclusion rules and a known nonzero root device/inode. Both foreground and scheduled
workers pass their captured `ScanOptions`; legacy saves remain readable but have unknown trend
compatibility. Its `period` inventory filters parsed UTC instants before the 1,000-point cap.
`core.trends` extracts scalar folder sizes and direct-child contributions through the existing
iterative history loader, keeping one saved tree at a time. Unknown or incomplete records never become
zero. Adjacent differences require compatible metadata; the full-period net uses the actual endpoints
and is withheld when the period is capped. `gui.history` owns editable root-relative folder and local
inclusive-date controls, cancellable queries, a gap-aware chart, bounded contribution rows and the
existing historical comparison selection. Query work never walks the live source on the GUI thread.
`MainWindow.show_history` passes the loaded root to `HistoryDialog`; its initial query already uses
the selected relative folder, keeping the full path, chart and rows in the same scope. `gui.loaded_folder` owns a separate
`WorkerDialog` and cancellable direct-child page workers; it never enumerates descendants or source
directories. Accepted nodes become relative paths by their parent chain. History scheduling waits only
for its own retired history readers, so navigation does not block queries; dismissal fences every
descendant worker. `OptionalDateEdit` preserves literal drafts and optional calendar endpoints. Recent
periods use one captured local date and the same independently converted midnights as custom queries.
One `HistoryTrend` supplies chart/table point indices, exact details and separate size/change reasons;
duplicate timestamps and unknown sizes remain keyboard-selectable. Selection setters do not emit.
`format_change` uses the active unit, with exact-byte accessible text/tooltips. Full-root comparison
retains its original model, selection and saved-scan loading flow.

`core/capacity_events.py` (Qt-free) computes daily increments from root observations, fast-growing folders (watched folders at any growth) with a name-based `Cause` and its evidence, temporary-folder anomalies and space regrown within seven days after a clean-up. The Scan history dialog shows the largest daily increase and the fastest-growing subfolders (`history.capacity_text`). `ScanHistory(max_days=...)` also expires scans older than the chosen age after each save, keeping every root's newest entry, through the same anchored, identity-checked removal as the byte cap.

### Comparison

**Compare with a saved scan.** A saved scan is the Folder tree JSON export (`"format": "file-tree/1"`, with
`"saved"`, the time it was written). *Compare with a saved scan…* hands the file to a `CompareWorker`, which
reads it (`compare.load_saved` checks every field and raises `SavedScanError` with the reason) and
matches folders by their path below the scanned folder (`folder_key`, case-insensitive where the file
system is). The Changes tab, hidden until then, lists changed, new and gone folders; the comparison runs
again after each scan, move to the Recycle Bin and folder rescan until *Stop comparing*. Reading and
comparing took 0.68 s and 0.49 s on 86,000 folders, hence the worker.

`core.live_compare` matches exact relative names from two fresh scanner trees iteratively, preserves
unknown missing paths under unreadable scopes, and bounds displayed rows to 10,000 while keeping the
complete count. Explicit requested pairs reuse snapshot-guarded full-file hashing and revalidate both
paths after both reads. Metadata equality never establishes content equality. The independent modal
LiveCompareDialog owns/joins gentle scan/hash and CSV export workers, rejects canceled/closed replies,
and offers no copy, move or synchronization action.

### Folder budgets

`core.folder_budgets` holds immutable rule, dispatch ticket, observation and batch values. Scan
workers match bounded targets against the completed tree and target-specific coverage, then carry
only scalar observations. `gui.folder_budget_store` is the single workspace settings owner: a
QLockFile transaction allocates scan sequences and persists observations, rule versions and alert
episodes before any reminder is reported. The workspace manager edits rules and displays dated
observations; normal and scheduled successful scans publish through that owner. Partial, branch,
cancelled and failed scans have no budget publication. This feature grants no cleanup authority.
Retired scheduled workers discard late budget batches when their workspace owner quiesces or closes.

`MainWindow.size_unit_changed` and active-tab changes update only the budget dialog's display unit.
The dialog owns the unsubmitted form; store publications rebuild its bounded observation table with
selection signals blocked and preserve the selected rule identity without refilling that form.
`search_ranges.editable_size` uses integer arithmetic for exact binary-unit editor input; formatted
observation strings never feed persistence. Limit-version mismatch retains dated old usage with an
explicit waiting state and unknown excess. The settings schema and reminder state remain unchanged.

## Background work

### Monitor, schedules and proposals

`core.background` separates strict default-off monitor configuration, selected-root schedule claims
and bounded capacity warning transitions from GUI services. Versioned configuration stores no
commands or action permissions. Claim receipts bind root, timestamp and schedule fingerprint;
failed/canceled claims suppress same-period redispatch, missed periods coalesce once and clock
rollback postpones work. OS available capacity is distinct from scan allocation; unknown values do
not reset low-space latches. These metadata APIs never scan or mutate sources. Strict bounded
attempt serialization rejects action fields, duplicate normalized roots and overflowing timestamps.

`gui.background_monitor` is one passive workspace service with Options configuration and a native
tray. start_services activates only persisted opt-in; factories never show a tray or schedule scans.
CapacityWorker copies bounded OS available-capacity scalars without bin queries; crossings are
informational notifications plus plain-text status/tooltips. QLockFile and synchronized QSettings
claim before scheduled dispatch; malformed/locked/unpersistable receipts fail closed. ScheduledWorker
forces gentle/one-thread scans and normal bounded history, recording incomplete scopes/errors while
leaving foreground tabs untouched. Foreground scans/source reviews cancel and join gentle work.
Explicit Quit joins everything; window close hides only with enabled/available tray, and tray loss
restores the window. --background skips elevation and only hides a configured native tray session;
it never enables monitoring. `gui.autostart` exposes actual native registration and an explicit separate
login choice. `startup_windows` uses one HKCU Run value and a durable private receipt; `startup_posix`
uses owned canonical metadata, descriptor-anchored no-follow directories and exclusive publication.
Foreign/changed/shared/linked entries are refused; removal rechecks captured metadata. No shell,
global registration, immediate process launch, KeepAlive or elevation is used. The setting affects
future logins; native metadata presence does not prove OS login approval. Remaining desktop proof is #38.
`tools/validate_background` requires native Qt rendering, private sources/settings/history and retained
phase JSON/CJK captures. Linux's private X11 session starts an owned XEmbed tray and requires visible
notification capture; other platforms explicitly retain unavailable trays or dispatch-only evidence.
CI never registers host login jobs, and notification calls never imply actual OS permission.

`gui.background_monitor.BackgroundMonitor` belongs to ScanWorkspace. Factories are passive;
start_services starts monitoring only when persisted background_config explicitly enables it and
a system tray is available. Options → Background monitor reviews selected folders, threshold and
interval and a separate opt-in current-user login entry; no automatic clean-up follows acceptance. CapacityWorker copies
at most 256 OS capacity rows on its thread, without bin queries. Informational crossing warnings
appear as supported system notifications and plain-text status/tray tooltips; OS preferences may
suppress notifications. Unknown capacity never triggers a warning or falsely clears its latch.
QLockFile serializes QSettings claims before dispatch across processes. Failed/canceled attempts
remain throttled; bad/locked/unpersistable receipts never dispatch a source scan. ScheduledWorker
captures the current options but forces gentle=True/workers=1, refuses linked roots and saves only
normal bounded ScanHistory. A captured durable claim/interval and strict effective policy also prepare
bounded recurring observations from the last bound history on that worker; saving includes the new
baseline. Optional preparation errors retain normal saved history plus visible errors. Finished unread scopes retain incomplete history; cancellation keeps
a canceled receipt/partial result without publishing incomplete saved data. Results never replace
foreground tabs and never invoke source operations. Foreground scans/reviews cancel/join the gentle
worker; explicit Quit joins capacity and scans. Close-to-tray requires explicit opt-in and an actual
available tray; losing a tray restores a hidden workspace. Disabling restores the window and joins.
The GUI entry accepts --background, skips elevation and hides only when enabled/native tray is ready;
disabled/unavailable monitoring stays visible. The flag alone never enables monitoring or startup.

`core.recurring` captures immutable bounded candidate metadata and whole-captured-tree fingerprints
on workers, reusing recorded snapshots without payload/stat calls or Node fields. Effective policy
fingerprints include built-in definitions, risk and disabled/empty-folder overrides. Optional 100-row /
48-KiB Baseline metadata binds to the normal owned history header and retention cap; legacy history
stays readable and incomplete/truncated/mismatched baselines cannot prove new candidates. File-only
errors also flag saved history incomplete. Root device/inode binding refuses a replacement physical
scope at the same path. ProposalContext binds one schedule claim/date and expiry
at the next due time; validation rejects missed periods, replaced/failed/canceled receipts, changed
policy or any captured descendant metadata. Valid observations grant no action authority.
ScheduledWorker captures strict current policy and the durable claim/interval, reads the latest bounded
history/baseline and prepares observations on its thread before saving the bound baseline. Optional
proposal failures retain ordinary saved history plus a visible error; cancellation publishes neither.
Capture reserves the maximum history-date length within the 48-KiB bound before truncating candidate
rows. Their original count remains intact, so omitted rows cannot prove a new path. An oversized
header fails visibly even when no candidate rows remain, rather than looping or relaxing the limit.
BackgroundMonitor retains metadata-only current-session reports for at most 32 selected roots. The File
menu opens RecurringDialog under OperationGroup ownership: three read-only 100-row lists, plain dates/
coverage/expiry/unknowns, literal full-path tooltips and copy. A small settings/receipt binding check
refreshes status without walking sources on the GUI thread. Explicit review starts an ordinary new-tab
foreground scan. RecurringFlow discards canceled/replaced/closed intents; ValidationDialog joins its
worker under OperationGroup ownership, comparing the full captured digest and native no-follow tree.
Only actual current scan nodes matching bounded rows/effective rules reach the existing CleanupReview
queue. MainWindow retains protected-folder/Trash confirmations and rechecks metadata after modal review.
TrashWorker revalidates the whole source before the batch and expiry/settings/receipt before each item,
then applies ordinary per-item native source guards. ProposalSettings captures scalar backend/group/
fallback location on the GUI thread and constructs distinct QSettings instances on operation threads;
it preserves namespace fallbacks and refuses changed storage locations. Validation remains observational.

File → Scheduled scan proposals opens a metadata-only current-session view of at most 32 selected roots,
with new/current candidates and logical folder growth capped at 100 rows per list. Dates/expiry, omitted
rows, coverage and unknown comparisons remain visible. Literal full-path tooltips and Ctrl+C copy never
open recorded sources. OperationGroup guards the modal view across tabs. Status refresh checks bounded
settings/receipts only. Explicit review scans the same root in a new foreground tab and compares captured
fingerprints, coverage and the whole actual no-follow tree on a joinable guarded worker. Current effective
rules resolve displayed scalar rows to current actual scan Nodes only. Cancel/failure/replacement/owner
close discards the intent. The ordinary CleanupReview queue and protected/Trash questions remain required.
Metadata changes during review refuse dispatch; the operation worker rechecks the whole native tree
before a proposal batch and date/rules/schedule/receipt per item with thread-local QSettings instances.
Scalar settings capture preserves explicit backend/group and namespace fallback contracts, rejecting a
different reopened location. Observational validation never grants a filesystem transaction. Baselines persist under
normal history retention; reports appear after a scheduled scan in the current session.

The GUI entry point accepts `--background` for an explicitly enabled monitor. It skips elevation
and hides the workspace only when the saved opt-in configuration and native system tray are usable.
The flag alone never enables monitoring. Window close may keep an opted-in monitor in the tray;
`Workspace.quit_application` is the explicit exit boundary and joins every owned worker.
Per-user login registration passes only absolute FileTree launcher arguments and `--background`.
Its native entry names and strict ownership marker are persistent removal contracts; app preferences
never substitute for actual registration or authorize overwriting another application's entry.
Saved history keeps its existing folder-JSON format and optional versioned `recurring` scalar header.
Historical candidate metadata never reconstructs operation Nodes or approves actions; rule fingerprints,
physical root identity and dated schedule receipts are comparison/expiry contracts only.
`recurring.binding_status` checks small schedule/policy/receipt metadata without a tree walk;
`proposal_status` additionally checks the whole captured tree and belongs on a worker. Workspace-only
report viewing leaves the standalone create_window factory passive. Session reports are not persisted
as actions; only bounded observation baselines use the existing history format/retention contract.
Optional `MainWindow.move_to_trash(..., proposal=RecurringReview)` requires matched current nodes and
dated metadata, reuses the same editable queue/confirmations and never grants historical source authority.
`operations.validate_tree(root, cancel=...)` performs a read-only native snapshot/name recheck on a worker;
it does not replace immediate per-item guards or authorize mutations. A separate QSettings instance is
required for worker metadata reads, including integrations supplying explicit INI/plist/registry groups.

Calendar scheduling uses local wall time and persistent per-root claims under the existing monitor lock. The monitor keeps its start time while the schedule is unchanged so an unclaimed first period can survive a midnight delay. Optional condition probes run off the GUI thread and defer on unknown results. Reports retain summaries only.

`gui/schedule_transfer.py` reuses the strict versioned monitor document (64 KiB maximum). Imports neutralize the global monitoring and notice-history flags and display all roots and conditions as plain text. Only an accepted preview changes the draft in `BackgroundDialog`. Its existing outer acceptance path owns persistence. Export uses `QSaveFile` without direct-write fallback. Per-drive reserves, growth thresholds, login preferences, attempts and reports stay local.

A non-default priority selects schedule JSON v4. Versions 1 through 3 default to normal. The dispatcher checks eligible plans from high to low and rotates peers independently after successful claims. Priority is excluded from the schedule fingerprint so changing the order preserves receipts.

Schedule presets edit the interval, priority and report template in the dialog draft. A non-default template selects schedule JSON v5. Both export formats project the same summary fields and preserve incomplete coverage and unknown values. Local history retains the full summary independently.

After a scheduled scan saves history, `ScheduledWorker._findings` combines `capacity_events.findings` (temporary folders over 2 GiB or 5% of the scan, and regrowth after journal clean-up batches from `cleanup_batches`) on the worker; a read problem only skips them. `BackgroundMonitor._announce` notifies each finding once, across restarts (`capacity_temp_notice`, `capacity_surge_notice`, kept in the activity log). Foreground `analyse` stores temp anomalies on `ScanOutcome.temp`, counted on the overview's Problems card.
Announced findings are kept in settings and dropped when a later complete scan of their root no longer reports them. Each minute's `CapacityWorker` also records forecast samples into the store Drive overview uses (when forecast recording is on) and the monitor notifies once per volume forecast full within `FULL_SOON_DAYS`. Every `HEALTH_EVERY` (6 h) a `HealthWorker` reads `disks.physical_disks` off the GUI thread and the monitor notifies once per disk the OS reports as warning or unhealthy, re-arming when it is healthy again; temperature has no fixed limit.

### Task center

TaskCenter samples the owning tab without joining workers. `core/task_registry.py` (Qt-free) records every background task once: a live task with the same key absorbs a second request, dependants wait with a reason until their dependencies finish, `ready()` orders by priority then age, and `RateEstimator` shows time left only for a steady rate (four samples over three seconds, per-interval rates within 50%). Owners register `TaskControls`; the registry forwards pause, cancel, rerun and priority and never joins a thread. `gui/task_sources.TaskFeed` (a QObject owned by the window, sampling every second on its own timer, also while hidden) maps the window's scan, analysis, duplicate, survey, dialog, follow-changes and file-operation workers to tasks. Outcomes come from each worker's own `succeeded`/`done`, `cancelled` and `failed` signals; a worker that leaves without one is recorded as stopped (if a stop was asked) or `ended`, never as finished. `core/task_outcome.classify` reads operation results: skipped, refused, failed, journal and copy errors make a task `partial` (something succeeded) or `failed`, never done; workers without outcome signals (media reads, scheduled scans) are read from `result`/`error`/`state`/`cancel` when their thread ends. Work that can be shorter than one sample (Recycle Bin and permanent-delete workers, rename/move/organize operations, media reads, scheduled scans) is registered by its owner when created (`task_sources.track_for`). When a task ends, `TaskRegistry.finish` keeps only its history row and the owner's rerun; the feed's outcome callbacks hold workers weakly and forget them, so finished tasks never keep a worker, dialog or scanned tree alive. Controls are bound to the exact worker they were made for, and a queued clean-up analysis can be reprioritised through `AnalysisQueue.set_priority`; `gui/task_table.TaskTable` lists them and offers stop-all, naming tasks without cancellation. Journal exports add an `undo` column (`operation_journal.undo_status`). AnalysisQueue admits two concurrent inventories across tabs, preferring queued user actions. FollowChanges coalesces for 0.1, 0.5 or 30 seconds and retains pending batches across manual and paused states. An explicit drain still respects operation and dialog guards.

### Closing and thread ownership

GUI closing is asynchronous when work remains. MainWindow.close requests cancellation, disables
commands and displays a closing status while ThreadFence polls only zero-time joins. The owner stays
alive until scans, native readers, analysis and exports have finished; late Trash/Undo failures retain
their reporting path. MainWindow.shutdown_finished signals readiness for destruction. Integrations
must retain windows until this signal (or _close_ready in owned probes), rather than close/delete
immediately. ScanWorkspace retains retiring tabs and their operation guards, closes peers independently,
and finishes explicit Quit only after every tab and background service joins. No terminate, artificial
production processEvents loop or blocking native wait is used to initiate closure. Validation/screenshot
tools pump their owned Qt application until actual closing readiness before disposing fixtures.

Owned worker-dialog contract: WorkerDialog.defer_done first requests subclass shutdown(wait=False),
invalidates late replies and retains the first result. ThreadFence keeps the GUI loop live until every
descendant QThread joins. The existing done/reporting path then runs with joined workers, reports
retained outcomes and releases the modal source-operation guard. shutdown(wait=True) remains the
explicit destruction contract. queue_worker serializes replaced previews and approved execution behind
retained workers, with a captured current-plan/request/cancellation predicate before starting. Replaced
workers use retire_worker instead of synchronous GUI joins; stale volume replies check worker identity.

## Drives, programs and other tools

### Drives and disks

`core.forecast` keeps a bounded observation store (`forecast/volumes.json` beside `history/` and
`journal/`: format-versioned JSON, one sample per volume per 3 hours, 400 per volume with older
halves thinned, 256 volumes, 8 MiB read limit, atomic write; corrupt files read as empty, newer
formats are left untouched) and a pure forecast: Theil–Sen median slope over the last 30 days from
at most 80 evenly spaced samples (measured: 256 volumes x 400 samples take 0.48 s capped, 10.4 s
uncapped), a new series after a total-size change above 1 %, a clock passed in, and a 5-year horizon.
The Volumes worker records and forecasts off the GUI thread; `gui.forecast` owns the setting
(`forecast_enabled`), wording and the sparkline delegate. `BinDialog` reuses the survey without
recording. Nothing outside the store file is written or removed, and no clear action exists.

The volume overview, home dashboard and background worker derive the same SHA-256 key from mount path, OS device and filesystem. A per-volume 1–50% available-space threshold overrides the global threshold without enabling monitoring. The overview rounds required bytes up. `SpaceWarnings` uses integer comparisons and latches by root and volume key. Unknown readings preserve the latch and an absent or changed device releases it.

`VolumesWorker` adds the live reading to each in-memory series even when disk writes are throttled. `core/forecast.py` counts one observation per timestamp and restricts comparisons to the current volume size series. Signed 1/7/30-day changes use the closest measured baseline within three hours, without interpolation. The rate fit retains its strict 30-day cutoff. Size changes beyond tolerance bypass the save interval and clock rollback prunes future observations even when the new reading is throttled.

The capacity worker snapshots ready mount points separately from writable capacity. With local mount notifications enabled, only successful polls advance the baseline. A known device change at the same path counts as an arrival. A simultaneous low-space warning takes tray precedence while both events remain in activity history.

`core.disks` reads physical drives and their partitions read-only behind one provider function: a
fixed, shell-less System32 PowerShell storage query on Windows (constant script, 60 s timeout, 8 MiB
output cap), `lsblk`/`/sys/block` on Linux and `diskutil` plists on macOS. Parsers are pure; serials
are dropped and unreported fields stay unknown. `gui.disks_dialog.DisksDialog` runs the query on a
worker (View → Physical disks, unavailable during a scan) and shows health, counters and a to-scale
partition bar; its buttons use fixed entries of `gui.system_files.open_system_tool`. Nothing here
writes to a disk: formatting, partitioning and volume removal stay out of scope.

Physical disk samples are grouped by device address, bus, model and size. No serial numbers are collected. OS write counters can reset and do not measure lifetime SSD writes. See [Windows raw performance data](https://learn.microsoft.com/en-us/previous-versions/aa394308%28v%3Dvs.85%29) and [Linux block statistics](https://docs.kernel.org/block/stat.html). The forecast tooltip describes fit consistency, a heuristic based on elapsed coverage and residuals, without asserting probability.

`PhysicalDisk.endurance_remaining` derives a percentage only for an SSD with a reported [Windows wear indicator](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/msft-storagereliabilitycounter) in 0–100. Device health remains independent. `HealthHistory` keeps the six-field opt-in sample format and derives a seventh display column from adjacent OS write counters. A drop in the OS write counter, power-on hours or wear suppresses the difference. Missing writes never bridge a gap. A clock rollback discards later samples on the next recording.

### Programs, leftovers, projects and Git

`core.programs` reads only fixed HKLM/HKCU uninstall keys in both registry views, including optional
EstimatedSize KiB and InstallLocation, never uninstall command fields. It deduplicates mirrored records,
limits enumeration to 20,000 keys per view and reports inaccessible/omitted entries. Recognized scanned
Steam appmanifest ACF uses a bounded iterative quoted-KeyValues reader; Epic item JSON comes from the
scan and the fixed Windows ProgramData metadata folder. Manifest content reads are bounded to 1 MiB,
guard scan/path/descriptor snapshots through duplicate hashing's metadata checks and refuse known
cloud/link states. Iterative recorded-folder matching plus coverage delivers up to 1,000 rows/full
counts to `gui.programs.ProgramsPanel`, the results' Programs tab (File → Installed programs selects it).
Like Users it reads only when shown; a new outcome or mutation re-matches on the next showing. Rows whose
folder the scan did not record are measured by `core.programs.measure_folder` on an owned `MeasureWorker`:
iterative, read-only, no links/junctions/other volumes, never drive roots or their direct children,
partial past 2,000,000 entries; measurements are cached per folder until **Read again**. The size column
prefers scanned, then measured, then reported bytes, naming its source; overlapping installations are
never summed. Stop/close join both workers. Its only uninstall action opens a fixed ms-settings URI; no
uninstall subprocess or registry writes. Besides the scanned `steamapps`, `core.programs` reads every Steam
library from Steam's HKCU `SteamPath` and its `libraryfolders.vdf` (same bounded manifest reader).

`core.leftovers.find_leftovers` applies the leftover rules to the scan: children of recognised places
(`AppData\Roaming|Local|LocalLow|Local\Programs`, and `ProgramData`/`Program Files`/`Program Files (x86)`
right below a volume root) that are not on the keep lists, not claimed by an installed program (location
containment, normalised name/publisher/folder-name equality or prefix, or one shared significant word),
quiet for 30 days and completely read (`Coverage.can_clean`). The walk to the places is iterative, depth
bounded and skips Windows' own top-level folders. `installed_programs(..., leftovers=True)` passes all
programs plus the user's Store package names (`store_packages`, HKCU AppModel repository key names only);
no registrations or an interrupted scan make the result unavailable instead of listing everything. The keep
lists include Windows features and shared installer data without an uninstall entry (Hyper-V, WSL,
InstallShield Installation Information, VulkanRT…). An opened CSV list (`IMPORTED_READER`) gets
`leftovers=False`: it may come from another computer.
`gui.leftovers.LeftoversPage` is the Programs tab's second page (File → Leftovers of removed programs); its
only removal path is `ProgramsPanel.review_requested` → `MainWindow.move_to_trash`.

`core.projects` surveys recorded manifests/markers iteratively without filesystem reads. Its shared
RebuildableMatcher uses clean-up evidence without age eligibility; separate current-policy clean-up
results gate review by age, coverage and exclusions. Coverage construction accepts cancellation.
Generated and managed-store internals are skipped; bounded heaps keep the largest 1,000 project rows
with complete counts, and each row retains at most 1,000 eligible entries with a full eligible count.
Nested projects propagate known bytes to ancestors and overlap. ProjectsDialog owns/joins its worker,
rejects late/canceled replies, selects existing tree nodes and sends explicit eligible review requests
to MainWindow.move_to_trash. Standalone environments/Maven/global Gradle/Docker stores remain read-only.

`core.git_history` pipes fixed read-only rev-list --all object IDs into cat-file metadata, retaining
only 1,000 largest objects in a heap plus complete counts and a loose-object count. Bounded independent
stdout/stderr readers prevent pipe deadlocks; cancellation/deadline reaps only owned processes/readers.
Global Git routing/config environment is excluded, optional locks/maintenance/fsmonitor hooks are off,
and --no-lazy-fetch prevents missing-object downloads or fails on unsupported Git. Object names and
recoverable-space estimates are deliberately absent. GitHistoryDialog owns/joins its worker and explains
that reachable objects survive gc; no repository operations are offered.

### Virtual disks and special files

`core.virtual_disks` discovers recorded virtual-disk extension candidates and bounded current-user
WSL/default Docker locations from `core.virtual_disk_sources`. Iterative per-folder pacing and a
1,000-row largest-file heap retain full discovered/error/omitted counts without retaining every
candidate. Recorded node observations are estimates; outside-provider final-file no-follow metadata
and guarded Windows allocation queries preserve unknown/missing/cloud/link/change state. Paths
merge provider labels but never grant stopped-state/format/ownership or mutation authority. Guest
used bytes and virtual capacity stay unknown; no header/guest reads, launches, mounts or commands.
Native Windows inventory found two backing files without guest launches. The 100,000-candidate
in-memory fixture measured 2.853 seconds and 544,072 additional peak traced bytes for 1,000 rows.
Explicit `core.virtual_disk_info` queries captured ordinary VHD/VHDX headers separately, through
System32-only virtdisk.dll. Nonlinked parent anchors/file pins plus complete before/after snapshots
guard Version2 GetInfoOnly/ReadOnly access NONE and NO_PARENTS. Fixed ABI/version/size/device/vendor/
subtype/loaded checks reject unknown native state and all handles close. Frozen observations expose
provider physical bytes, virtual capacity, disk UUID and fixed/dynamic/differencing/mounted state;
they grant no compaction or stopped-machine authority. Guests remain unopened and their usage unknown.
Native owned fixed/dynamic VHD/VHDX fixtures passed without elevation, exact UUIDs/unchanged full hashes.
`gui.virtual_disks` wraps discovery in an owned modal table and explicit selected-header worker.
Backing-file observations, native capacity/provider bytes and unknown guest usage are separate numeric
columns with literal status/tooltips; unsupported/unknown/errors/counts/coverage stay visible. Only
original scan nodes may activate the tree. Stop/close suppresses late replies and joins both workers;
MainWindow tracks the dialog to serialize scans/file operations and process deferred rescans after
close. Six GUI tests and a fresh owned native CJK VHDX GUI proof preserve bytes/identity/UUID.
`core.virtual_disk_compaction` prepares a frozen read-only plan and executes one reviewed detached
dynamic VHD/VHDX through fixed synchronous CompactVirtualDisk (zero blocks, no guest attachment).
Complete source snapshots/local NTFS/protection and nonlinked parent identities are rechecked before
writable Version2/NO_PARENTS opening; native UUID/type/detachment/capacity are checked again on that
same handle. `core.virtual_disk_runtime` captures bounded native process metadata and fixed WSL
running-list metadata for current-user registrations; known guest/Docker workers, running WSL,
incomplete sources or changed signatures refuse execution. Conservative absence observations also
require user stopped-machine review and cannot prevent other programs starting guests. No UAC,
shutdown, guest launch, arbitrary command or fallback. Attempted/success/allocation/error remain
separate; active calls join, post-success failure cannot hide completion, zero saving is valid and
every attempted outcome requires rescan. Native owned blank VHDX proved zero-saving success and
preserved exact UUID/capacity/file identity/sibling arrivals, with unrelated host runtimes isolated.
`gui.virtual_disk_compaction` owns the selected frozen source's read-only preview, literal full-path/
UUID/capacity/backend review and default-No stopped-machine confirmation. Durable approved events
precede the native executor; actual outcomes persist before queued delivery and compacted audit
status survives later observation/audit failure. Preview/native close joins, canceled reviews grant
no authority and unobserved actual outcomes are reported before dismissal. The outer inventory owns
the child lifetime; attempted writes clear observations/disable stale review and trigger a complete
captured-root rescan after close. MainWindow serializes operations and expires prior Trash Undo on
execution request. Permission errors reuse manual administrator restart with fresh scan/approval;
no plan crosses that boundary. Seven GUI cases and native blank CJK VHDX execution/audit/UUID/capacity
proof passed, with the known unassigned fixture's unrelated host runtime isolated. Populated
privileged guest-data preservation remains #59.
Unsupported formats need their own backend rather than passing them
to VHD-only Windows tools.

Native read-only Windows discovery observed two existing WSL/Docker backing files with no guest
launches/commands. A 100,000-candidate in-memory fixture retained 1,000 rows in 2.853 seconds with
544,072 additional peak traced bytes; no filesystem or guest was accessed.

`gui.virtual_disks` opens from View on a completed/partial recorded result. Its bounded numeric,
sortable/copyable read-only table separates backing length/allocation, native capacity/provider bytes
and unknown guest usage. Original scanned nodes may activate the tree; external providers cannot.
Inventory reads no headers; the explicit selected-header button owns a separate Windows query worker.
Unknown/unsupported/error/omitted coverage stays visible. Plain-text status includes literal paths.
Stop/close cancels replies and joins current calls; MainWindow tracks the owned modal dialog and
serializes scans/file operations. Six GUI tests cover no automatic queries, separated observations,
external/error behavior, both worker lifetimes and routing/serialization. Native fresh owned CJK VHDX
GUI evidence verified its UUID and unchanged complete file hash/snapshot without attachment/elevation.
`virtual_disk_compaction.prepare_compaction(disk, *, cancel=None)` adds a read-only frozen
CompactionPlan(info, runtime) for a detached dynamic VHD/VHDX with an exact UUID. It refuses
fixed/differencing/unsupported, changed/linked/cloud/protected/system/read-only/compressed/encrypted
files and nonlocal/non-NTFS backing volumes. Extended local drive paths are pinned; UNC/device
paths never grant local authority. `virtual_disk_runtime.stopped_runtime` uses bounded native
Toolhelp process snapshots and, when current-user WSL registrations exist, fixed System32 wsl.exe
--list --running --quiet with bounded output/timeout. Incomplete registrations, known guest/Docker
workers, running WSL guests or failed metadata queries refuse execution. It never launches/stops a
guest. Conservative observations are not a lock against a machine starting; the user must confirm
the owning machine remains stopped. Docker backend/service processes must be absent even for
custom files found by scanning. Runtime registration signatures must remain unchanged.

View → Virtual disks → Compact selected VHD owns a separate read-only preview and explicit
default-No stopped-machine approval showing the complete literal path, UUID/capacity and native
zero-block backend. Its operation worker durably records original frozen path/identity approval
before invoking the core executor, then stores actual completion/allocation/error before queued
delivery. Approval write failure blocks execution; later audit failure cannot hide native success.
The journal supports compacted outcomes and an explicit virtual_disk_compaction reason; Recent
actions translates both, retaining unknown crash outcomes. Stop/close joins preparation/execution,
suppresses stale reviews and reports unobserved actual results before dismissal. The inventory owns
the child dialog, so MainWindow close joins it too. Every attempted writable operation clears stale
native information and disables another header/compaction review until a full captured-root rescan
after closing. Source mutations remain serialized; prior Trash Undo expires on execution request.
Permission errors use the existing explicit administrator restart only after closing; plans are not
transferred and require a new scan/review. Seven GUI cases cover approval/audit barriers,
late success/unknown observations, joined preview/native closure, stale authority and full-root
refresh. Native CJK GUI proof used a fresh known unassigned blank VHDX, isolated unrelated host
runtimes only for that owned fixture, and verified default-No review, zero-saving completion, durable
compacted audit, exact UUID/capacity and detachment without attachment/elevation. Populated owned
privileged guest-data preservation remains #59.
The fixed native backend follows [CompactVirtualDisk requirements](https://learn.microsoft.com/en-us/windows/win32/api/virtdisk/nf-virtdisk-compactvirtualdisk).
DiskPart and Optimize-VHD apply to supported VHD formats,
not VMDK/VDI/QCOW2:
[DiskPart requirements](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/compact-vdisk),
[Optimize-VHD requirements](https://learn.microsoft.com/en-us/powershell/module/hyper-v/optimize-vhd).

Read-only virtual-disk matching canonicalizes extended Windows UNC/drive registrations while
retaining the original captured row. Unknown device/volume-GUID prefixes remain explicit; no
network path is queried again when a registration matches a recorded file, and no authority changes.

`core.special_files` surveys existing packed snapshot attributes on a cancellable iterative walk,
giving way per folder and retaining at most 1,000 largest matches plus full matching totals. It uses
no filesystem reads or new Node fields. The modal GUI SpecialFilesDialog owns/joins its worker,
rejects canceled/closed replies and supports sorting, clipboard and selection in the existing tree.
Recall/offline rows expose logical full content length; provider/local-content ratio and allocation
after download are unknown. Low allocation without flags retains an unknown cause, including on POSIX.

## Network and path boundaries

`core.updates` validates only FileTree stable x.y.z metadata and makes one bounded verified-TLS
request to the fixed PyPI host; it follows no redirects and installs nothing. `gui.updates` owns
an opt-out hourly/startup timer, QLockFile daily claim around synced QSettings, UpdateWorker and
translated fixed-link notice. Only gui.app.main starts scheduling; constructors, tests, screenshots
and CLI remain passive. Attempts are persisted before networking, including failures; disabling
cancels publication and asynchronous close retains the owned request until its closing fence joins.
No scan data is sent.

The owner-approved CLI path boundary retains explicit local scan roots, saved-comparison inputs and
report destinations under current OS permissions. The headless command provides scanning/reporting,
not source move/removal or a working-directory sandbox. Saved tree paths remain labels, not extra
filesystem authority. Source traversal uses the no-follow mount/identity guards; export uses an
exclusive temporary sibling and atomically replaces only the selected report. The native validation
and measurement CLIs accept explicit evidence destinations while creating their own source fixtures.
Six pythonsecurity:S8707 findings were individually reviewed as accepted local capabilities, with
per-issue reasons retained in SonarCloud and sonar-20261009-cli-review.json. They are accepted decisions,
not code repairs or false-positive dismissals. Rules, source scope and gate thresholds remain active.
Historical analysis snapshots can retain ERROR after issue review; the live project/PR gate endpoint
reflects the reviewed state. Require matching current PR revision and completed fresh analysis, the
analysisId gate, the live PR gate and current GitHub checks before merge.

## Building and releasing

### Website and releases

The project website (https://jeffrey-tool-projects.github.io/FileTree/) is static: `tools/build_site.py`
writes one page per language from `site/content/<language>.json` into one template, with the README
screenshot of that language, and `.github/workflows/pages.yml` publishes it to GitHub Pages when `main`
changes the site, its tool or those screenshots. It loads no external fonts, scripts or trackers;
`test/test_site.py` keeps the languages' structure and the relative links whole.
The builder renders to a temporary sibling first. For a new build, use an empty output directory.
Repeat builds require the FileTree marker in `.nojekyll` and refuse unexpected files.
Outside the workspace it is published as `je_file_tree` on PyPI (command `je-file-tree`): the names
`file_tree` and `file-tree` belong to FSL's `file-tree`, which installs a module and a command of that
name, so they must not come back. `.github/workflows/release.yml` releases on every pull request merged
into `main`: `tools/bump_version.py` raises the version in `pyproject.toml` and
`je_file_tree/__init__.py` together. The `release` producer installs only hash-locked wheels
from `.github/requirements/publish.txt`, builds with `python -m build --no-isolation` and checks
both distributions before pushing the version commit/tag. It retains `pypi-dist` with missing files
treated as an error. Independent `publish-pypi` and `build-exe` jobs consume that version; only the
former sees `PYPI_API_TOKEN`, installs the same locked wheels and uploads the producer's exact files.
A missing token or failed PyPI upload is reported without blocking Windows compilation/publication.
The Windows runner compiles one standalone folder with `tools/build_nuitka.py`.
`tools/package_standalone.py` atomically archives the complete Windows `.dist` folder with all
libraries/plugins/catalogues into `FileTree-<version>-windows-standalone.zip`; MSI and package drafts
use the same compiled folder. Users extract the whole folder and launch its `FileTree.exe`.
`publish-release` depends on the producer and required Windows/opt-in native builds, independently
of `publish-pypi`. `tools/publish_release.py` requires nonempty exact-version folder ZIP/MSI/draft and
Python distributions before contacting GitHub. Its CLI version is reconstructed from bounded ASCII
integers before it enters fixed GitHub CLI argument lists. It creates a draft only for an existing tag, uploads
all files, checks remote names/sizes/uploaded state, and then publishes. Retrying a failed publication
resumes its draft; public assets are never overwritten. `test/test_publish_release.py` covers missing
folder archives, upload errors, incomplete remote receipts and draft recovery. The automatic release
does not build or attach a single-file executable. `test/test_workflow_actions.py`
guards locked installs, the producer's backend, publisher token isolation and compatible lock pins.
The source distribution carries no tests (`MANIFEST.in`,
`test/test_sdist_manifest.py`).

Every release PR merged into `main` automatically runs GitHub Actions on Windows to compile one complete program folder from the new version tag. The release provides `FileTree-<version>-windows-standalone.zip` and an MSI built from the same folder. Extract the whole ZIP and run its `FileTree.exe`; keep all libraries, plugins and translations beside it. The GitHub release stays a draft until all required files are uploaded and their names, sizes and upload state are verified. PyPI uploads run independently: a missing token or upload failure is reported but does not block the Windows release. A failed upload can be resumed by rerunning the failed `publish-release` job; already public releases are never overwritten.

Windows release signing can be explicitly enabled through Azure Artifact Signing with OIDC; missing enabled configuration or invalid signature/timestamp/publisher stops Windows artifact and GitHub release publication. The version commit/tag is created first; PyPI upload and Windows compilation then run independently. A later Windows failure does not roll back the version or a successful PyPI upload. The standalone executable is verified before packaging, and the MSI before upload and manifest hashing. Development builds stay unsigned. Account setup and native successful signing remain unavailable; see [Windows signing setup](windows-signing.md).

### What a compiled program contains

Windows builds explicitly embed `--product-name=FileTree` and `--file-description=FileTree`, with `--product-version` and `--file-version` taken from the package version. Elevation relaunches that actual executable. Python source instead elevates Python/pythonw and UAC identifies that interpreter; changing a window title cannot change it. These resource settings do not establish a verified publisher or a signed build.

The chart SVG exporter imports PySide6.QtSvg; Nuitka follows this import and includes the Qt SVG library. It uses the same PySide6 dependency as the window.

Printing and view PDF export import PySide6.QtPrintSupport, collected by the existing PySide6 plugin. Native printing needs the system printer service; PDF output uses Qt's PDF engine.

Excel reports import `openpyxl` outside the stdlib-only core. Install `requirements.txt` before compiling; Nuitka follows this import and its `et-xmlfile` dependency. The executable release installs the universal wheels at verified hashes from `.github/requirements/reports.txt`, independently of the publishing job's tooling lock. HTML embeds Qt-encoded PNGs and needs no browser or image dependency.

Archive previews lazily import `py7zr` and `rarfile` outside the stdlib-only core. Install `requirements.txt` before compiling; Nuitka follows the adapter imports and their decoder dependencies. Native Windows/Linux/macOS Python 3.12 release wheels are pinned with verified hashes in `.github/requirements/archives.txt`. External RAR tools are not bundled: `unrar` or `bsdtar` must be on PATH; previews never run them or extract files.

Similar-photo search imports `Pillow` only when requested, outside the stdlib-only core. Nuitka follows the image adapter and its native decoders. The native Windows/Linux/macOS Python 3.12 build pins its verified binary wheels in `.github/requirements/photos.txt`; install `requirements.txt` before local compilation. No external image programs or model assets are bundled.

Regenerate compiler runtime hashes with py -3 tools/lock_compiler_wheels.py: every exact dependency version is retained, published wheel hashes cover native platforms, and source/yanked distributions are excluded. This does not change the isolated PyPI publishing lock.

On Windows FileTree scans faster with its small C++ module `je_file_tree._native` (80,000 small files with four threads: 2.70 s in Python, 0.93 s with the module). Nuitka does not compile it; it copies the built module when one lies next to the package. Build it before compiling, with the compiler of section 1.2 of the build guide:

The last command stops with an error when the module is missing or does not agree with this Python. Without these steps the build works all the same and scans with the Python reader, with the same results. The module needs no Visual C++ redistributable on the user's machine: it carries its C++ runtime and loads only `python3.dll` and `KERNEL32.dll`. The release workflow runs these steps and then `python -m tools.require_native_reader --compiled build/standalone/start_file_tree.dist`, which stops the release when the build folder lacks the module.

On Windows, `tools/build_nuitka.py` loads `tools/filetree.nuitka-package.config.yml` for both folder and one-file builds. It includes the stable ABI library `python3.dll` from the build interpreter's base installation at the distribution root. A versioned library such as `python312.dll` alone cannot satisfy the reader's import. The compiled check requires both the reader and the stable ABI library.

The program gets FileTree's own icon on Windows, Linux and macOS (the script draws it into `build/`). Any other
option is passed on to Nuitka unchanged, for example a different icon:
`python tools/build_nuitka.py --windows-icon-from-ico=icon.ico` (Windows), `--linux-icon=icon.png` or
`--macos-app-icon=icon.icns`. The script generates a native multi-size ICNS for macOS using Qt's
PNG encoder, avoiding Nuitka's optional PNG conversion dependency.

### Windows installer and package drafts

This writes `FileTree-0.1.0-windows-standalone.zip` in the repository root, containing a versioned folder with the EXE, all libraries, plugins and translation catalogues. It requires exactly one completed `.dist` folder with `FileTree.exe` under `build/standalone`, rejects links/junctions and writes the archive atomically. The release workflow compiles this folder once and uses it for both the standalone ZIP and MSI.

This writes `FileTree-0.1.0-windows-x64.msi`. The compiler version is checked; payload links,
unsupported MSI versions, changed runtime inventories and failed builds refuse publication. WiX
validation remains enabled. The per-machine package includes all runtime files and a Start-menu
shortcut, supports major upgrades, and uses no custom actions/startup registration. Its installer
requires administrator approval. Before replacing an existing MSI, the builder uses WiX to unpack
the new cabinet into temporary storage. It checks each installation path and SHA-256 digest against
the standalone files without starting Windows Installer. A mismatch leaves the previous MSI intact.
The release workflow attaches it from
the same tag. The Desktop builds workflow shares the release's pinned tooling through
`tools/install_compiler.py`; it compiles a standalone program and retains its ZIP/MSI plus native
install/upgrade/removal evidence. Package-version upgrade validation copies the compiled payload
to fresh runner scratch and adds only an owned marker; the original output is preserved and never
launched. Native install/upgrade/removal checks passed for all 104 upgraded files; these checks do
not prove GUI launch or OS consent. The draft command requires the matching MSI and standalone ZIP
in the current directory. It creates a fresh `package-drafts` folder with actual hashes/ProductCode,
winget manifests, a Scoop manifest and a Chocolatey package source. Read-only MSI inspection never
installs anything. Native winget validation passed; no store is submitted. CI retains the drafts and
release attaches their ZIP. Store accounts and matching published release URLs remain required.

`tools/build_msi.py` compiles one complete Windows standalone `.dist` inventory with pinned WiX
6.0.2 into an atomic versioned x64 MSI. `tools/installer/FileTree.wxs` fixes the upgrade identity,
machine-wide Program Files destination and advertised Start-menu shortcut, harvests every runtime
file and defines no custom actions/startup registration. MSI version limits and no-follow payload
identities/hashes are rechecked before publication; Windows Installer validation is not suppressed.
The existing release tag's standalone build supplies the MSI; the release uploads/downloads it
beside the EXE/ZIP. `tools/validate_msi.ps1` installs only fresh disposable hosted-runner fixtures,
refuses existing directories/shortcuts/related products, checks hashes and uninstalls its exact
hash-checked MSI. It never executes the fixture PE or proves compiled-app launch; native phase/log
evidence is retained. An owned 1.2.3-to-1.2.4 upgrade changes a library fixture and requires exactly
the new related product/version, unchanged source hashes and removal of the upgraded installation.
Store publishing and signing require external accounts/credentials.
`tools/install_compiler.py` is the shared pinned desktop compiler/runtime installation contract
for native Windows/Linux/macOS. Compiler runtime locks retain exact versions and all published
non-yanked wheel SHA-256 values. `tools/lock_compiler_wheels.py` regenerates only the three
fixed runtime locks from bounded PyPI metadata with four read-only request workers; unsupported
pins/releases, changed lock inputs and missing/invalid hashes fail before writes. It downloads or
executes no packages and leaves the isolated PyPI publishing lock unchanged. Native pip still requires
hashes and wheels only; only Nuitka may be an sdist, at a locked hash (`nuitka.txt`) and built without isolation
by the setuptools and wheel of `compiler.txt`.
Release and Desktop builds share this installer. The latter keeps unsigned compiled ZIP/MSI and owned installation
evidence without a release token. `validate_msi.ps1 -DisposableRunner -CompiledPayload` accepts only
the fixed hosted workspace's sole standalone output, copies no-follow contents into fresh runner
scratch, verifies every original/installed hash, checks a package-version upgrade, and uninstalls
only the captured MSI. It refuses existing products/shortcuts and never launches the application.

The Windows MSI builder decompiles its newly generated package into private scratch with WiX 6.0.2, maps cabinet identifiers to the FileTree installation tree, and compares file paths and SHA-256 digests to the original standalone inventory before replacement.

`tools/prepare_packages.py` prepares unpublished winget/Scoop/Chocolatey review drafts for a canonical
MSI version from the exact ordinary MSI and complete standalone ZIP. `tools/msi_metadata.py` uses
read-only Windows Installer database access, a fixed parameterized property query and bounded summary
metadata; no install session or custom action is run. Identity/version/architecture/upgrade identity,
runtime/plugin/catalogue ZIP layout and before/after SHA-256 identities must match. A fresh output
folder is published exclusively under an anchored parent; existing or concurrent arrivals are retained.
Draft provenance records actual hashes/ProductCode and published=false. CI archives drafts; the release
attaches their ZIP without store credentials or submissions. URLs require those exact published assets.

Draft generation uses the native reader checker’s runtime paths and validates ZIP payload CRCs before writing any package metadata. This complements the native module build check and does not install an MSI.

Release signing: build-exe alone has OIDC id-token permission under the windows-signing environment.
check_signing validates explicit azure-artifact configuration without echoing IDs; absent mode stays
unsigned, invalid enabled configuration fails. The pinned local signing composite checks exact
nonlinked one-file/standalone/MSI paths, uses Azure CLI OIDC only with pinned Azure actions, SHA-256
and RFC 3161 timestamps, and refuses invalid native trust/timestamp/expected-subject verification.
Executable signing precedes ZIP/MSI construction; MSI signing precedes upload and store hashes.
Third-party runtimes are not resigned. No keys/accounts/settings or native signing evidence exist.

Windows folder and one-file builds load tools/filetree.nuitka-package.config.yml to supply python3.dll from sys.base_prefix at the distribution root. The reader imports this stable ABI DLL. The independent compiled-reader gate still rejects a missing DLL or extension.

### Linux and macOS packages

The compiler bundle is `build/app/start_file_tree.app`; packaging stages a separate `FileTree.app` in the ZIP and verifies its complete content before and after extraction. The package command writes its complete ZIP and proof into
a fresh `desktop-package` folder. Native ditto extraction must preserve every ordinary file and
internal framework link. Bundle identity/version/executable are checked; external links are refused.

Use the actual sole `.dist` folder from your build if its name differs. Native x86_64 Linux packaging
preserves the whole Qt runtime and translations in the AppDir, with a literal AppRun launcher and
generated icon. Packaging tool 1.9.1 and runtime 20251108 are SHA-256 pinned; the runtime is supplied
explicitly instead of downloading latest. No FUSE mount is needed during packaging. Native image
extraction must reproduce the complete runtime, and source hashes/identities must remain unchanged.
The AppImage and proof publish together into a fresh `desktop-package`; existing arrivals are refused.

Desktop builds CI uses Ubuntu 22.04 x86_64 and macOS 15 arm64 and retains these development artifacts
for seven days without a release token or application launch. Release builds both packages from the version
tag and requires them alongside the Windows build. Packaging does not include Developer ID signing,
notarization or verification of Finder permissions. AppImage login registration uses its original executable outside the mount.

`tools/package_posix.py` packages completed native compiler outputs without launching FileTree.
`gui/icon.icns_bytes` supplies native ICNS with Qt-encoded PNG blocks at 128/256/512/1024 pixels;
build_nuitka passes that file directly on macOS, avoiding optional external PNG conversion.
Linux x86_64 uses fixed SHA-256-pinned appimagetool 1.9.1 and type2 runtime 20251108, supplied explicitly,
with complete Qt runtime/catalogues, generated icon and literal AppRun. The tool runs without FUSE;
the owned image is extracted into fresh scratch and the full AppDir compared. macOS uses fixed
`/usr/bin/ditto` to archive/extract an identity/version/executable-checked bundle; internal framework
links and metadata are copied into an owned canonical FileTree.app, compared before archiving, then
compared again after extraction. The compiler's actual start_file_tree.app stays untouched. Internal
links remain links and external/special entries are refused. Every source hash/mode/identity/time
and anchored ancestor is rechecked. Artifact/proof publish as one exclusive fresh directory; arrivals
and source changes refuse publication. Proof distinguishes extraction/source checks from app launch,
signing/notarization, Finder consent and publishing. `.github/workflows/posix-build.yml` is a read-only
reusable native build for a checked-out ref. Release builds all platforms from the version tag.
Publication requires successful Windows, Linux and macOS jobs. The publisher checks the versioned
Linux x86_64 AppImage and macOS arm64 ZIP alongside the Windows and Python files before upload.
Compiled Linux autostart uses the runtime's
absolute ordinary executable `APPIMAGE` origin instead of an ephemeral mount; source and other
platform registrations ignore that environment variable.

Native macOS arm64 Desktop build 37788683269 at 763182a compiled the actual bundle,
preserved all 167 source entries and verified canonical FileTree.app extraction. Reviewed proof
CRC/size is retained in docs/updates/desktop-20261008-macos.json. The app was not launched/published;
Finder consent, signing/notarization and the POSIX release gate remain external requirements.

Native macOS arm64 compilation and bundle packaging passed Desktop builds run [37788683269](https://github.com/Jeffrey-Tool-Projects/FileTree/actions/runs/37788683269): all 167 source entries were preserved and extraction matched. This proves compilation/packaging of that checked commit; the app was neither launched nor published. Finder/consent validation and Developer ID/notarization remain unavailable, so the POSIX release gate stays disabled.

## Continuous integration and validation tools

### Test runs and static analysis

The Tests workflow supports manual dispatch as well as push/pull-request checks. If a pushed
commit has no execution record, `gh workflow run test.yml --ref dev` requests the complete suite
and owned native probes on that ref. This does not invoke the release workflow; a dispatch request
alone never establishes a passing result or native evidence.

Full-suite and Qt 6.8 jobs invoke `tools.run_pytest` once and always retain native test context.
Its opt-in `tools.pytest_context` plugin atomically replaces the current case/phase and a bounded
phase-entry Python thread snapshot. The parent retains actual child exit status and native output;
tee-sys capture and Qt's stderr sink preserve fatal messages without replacing Qt handlers. Built-in
Python fault handling remains active, but Windows Qt fail-fast can bypass its fault-time traceback.
Snapshots cannot establish the fault's cause. Windows reader conflicts get bounded diagnostic-only
publication retries; fixture teardown still runs on write failure. Keep launched-child and actual
pytest PID roles distinct for Windows virtual environments. See `docs/testing.md` for evidence limits.

The pytest session checks QThread.wait before scheduling a top-level widget for deletion. A timeout reports the owning widget and pending thread instead of proceeding with destruction. Shared QObject diagnostics use the original stderr descriptor for Python tracebacks under tee capture.

Development tooling uses pytest >=9.2.0 and Ruff 0.17.6. The hash-locked CI test requirements
match that pytest floor; the local Ruff requirement, locked CI wheel and dedicated lint job share
one exact version. `test/test_workflow_actions.py` rejects a partial Ruff update across those files.

An independent Qt 6.8 compatibility matrix runs the grouped display/layout probe, keeper/estimate,
photo and list-capture regressions on Windows and Linux with Python 3.13. Its wheel-only hash lock is
`.github/requirements/qt68.txt`; `tools/compile_qt68_lock.py` regenerates it from the regular test
pins, preserving non-Qt versions and markers while applying the four explicit Qt 6.8.3 overrides.
The regular test/runtime locks keep their current Qt. A preflight writes the observed Python/Qt
versions, threshold capability and lock digest, then refuses a mismatched or modern Qt runtime.
Always-run artifacts retain that observation and JUnit results on both runners. The two-group,
20k-member regression bounds synchronous index callbacks before allowing Qt's event-pass layout;
it therefore catches the old visibility walk rather than depending on wall-clock timing.

SonarCloud automatic analysis reads `.sonarcloud.properties`: application code, tooling, workflows,
versioned documentation metadata and root launcher/project metadata are main sources; the dedicated
test directory is test code. No exclusion, suppression or reduced quality gate is configured.
The source/test paths are disjoint and include all currently tracked Python/PowerShell/JSON/YAML/shell
and TOML files. Adding another source root requires extending this explicit source list.
Authenticated scanner context confirms these main roots and sonar.tests=test are active. The GitHub
ALM binding points to the public FileTree repository. With the owner's approval, the project visibility
was changed to public using POST /api/projects/update_visibility and verified via /api/components/show.
Sonar's [subscription contract](https://docs.sonarsource.com/sonarqube-cloud/administering-sonarcloud/managing-subscription/subscription-plans)
places public projects outside the private LOC allowance. Source exclusions, issue suppressions and
quality-gate changes are not quota remedies. Before merge, require a completed fresh analysisId,
the current revision/PR and API findings/gate evidence. The credential stays in the process environment;
sonar-20261009-visibility.json records the pre-approval diagnosis and sonar-20261009-public.json records
the approved change and verification. Neither snapshot contains credential values.
The first completed post-change PR analysis at 837998a is retained in sonar-20261009-gate.json;
it confirms quota recovery and identifies a security-gate failure, not merge readiness.
CI uses .github/requirements/test.txt and the desktop image uses runtime.txt, both generated with
uv pip compile --universal --python-version 3.11 --generate-hashes --only-binary :all:.
The runtime lock is constrained by the test lock so application versions align; update both from
dev_requirements.txt/requirements.txt when inputs change. pip requires hashes and refuses source builds.
The pinned desktop base image installs system prerequisites at build time, then defaults to the mapped
unprivileged DESKTOP_UID:DESKTOP_GID; the runner also supplies an explicit matching --user.

### Windows volumes and shares

`tools.windows_owned_volume` provides administrator-only fresh validation VHDX/NTFS fixtures, never
an existing path/disk selector. It enables only the current token's volume privilege, creates a fresh
UUID and derives the physical number from its live virtual-disk handle. A fixed PowerShell script
refuses boot/system/nonvirtual/non-RAW/nonempty/wrong-size disks before formatting; Windows assigns
the drive letter. Every validation mutation rechecks handle/device mapping and OS volume GUID.
`validate_windows_volume.py` checks capacity/allocation/hard links/compression/sparse savings and
`windows_bin_probe` confines GUI surveys/questions and real native Shell emptying to the owned drive.
It verifies No, changed approvals, two questions, close guards and metadata refresh. Detach joins
before captured scratch/image cleanup; a failed detach retains the image. The dedicated Windows CI
job saves JSON for seven days. Native Windows private-volume proof passed, including exact capacity,
allocation/hard-link bounds/compression/sparse guards, No/arrival refusal, two questions and one scoped
native bin-empty call, active-close refusal, joined metadata refresh and owned detach/cleanup. The
unreadable System Volume Information branch retained incomplete/null remainder; zero OS bin items
still had observed metadata bytes, so bin allocation remains a subset. The new `windows_recovery_probe` measures individual one/last/all hard-link names and compressed/
sparse files, recording OS free before Trash, after Trash and after native emptying, plus reviewed
savings bounds and the remaining alias identity/full hash/link count. It shares a joined private-bin
dialog with native device/GUID checks, one exact drive and two questions. Each completed case saves
phase evidence; raw free deltas do not independently measure file data or directory/bin metadata.
Native one/last/all hard-link, compressed and 8 MiB sparse recovery passed on both fresh formats
with confirmed cleanup; observed sparse net/empty recovery was 65,536 bytes. Provider placeholders, shared
extents, independent reserved bytes and APFS stay unverified/unknown. Phase JSON survives later native
failures, with detachment/cleanup confirmed only on complete success; the private-bin probe reuses the
application's bool/tuple-compatible Qt Trash receipt adapter.
Validation ledger serialization retains scalar coverage counts and the unsafe-folder count rather
than deep-copying/serializing Node authorization graphs; unknown buckets remain null.
The validation fixture accepts only a fresh VHD/VHDX format choice, never an existing image selector.
Successful body/detach/handle-close may enter a callback guarded by original scratch/image identities,
anchors and file pins; failed bodies skip it, failed callbacks retain the image and initial stat
failure still closes the creation handle. `windows_compaction_probe` captures fresh guest full main/
ADS hashes, namespace/IDs/lengths/link counts and written/zeroed blocks, then uses production preview/
runtime/executor and durable operation-worker audit while detached. Only the captured UUID is
reattached read-only without a drive letter/formatting and compared through its original volume GUID.
Read-only detach failure retains the image. CI runs both fresh formats and saves separate phase JSON;
populated VHD/VHDX native proof passed with full guest records/audit and confirmed cleanup.
Observed backing reductions were 31,518,720 bytes and zero respectively. Each format has a separate command
step so PowerShell cannot mask earlier failure. After setup/detachment, the original pinned backing
identity is queried read-only and its current UUID becomes the fresh review baseline; creation UUID
is retained separately as evidence. Production frozen UUID/snapshot checks remain unchanged.
Guest usage/guaranteed recovery remain unknown.

Validation tooling is separate from the supported library API. An already elevated disposable Windows
runner can run `py -3 tools/validate_windows_volume.py --output windows-volume.json`; its native result
passed on the administrator Windows CI runner. It accepts no image/disk/bin selector, creates only a new owned VHDX/UUID, validates the
live native physical mapping and formats only an empty RAW nonboot/non-system virtual disk through
a fixed script. The OS assigns its drive letter; device and volume GUID are rechecked before fixture
mutations. It compares OS capacity, FILE_STANDARD_INFO allocation, hard-link/sparse/compressed savings
and the private-bin allocation subset. The native bin proof confines surveys and explicit fixture
responses to that drive while actual Shell query/Trash/emptying, approval recheck and GUI worker
lifetime/refresh remain native. No real user bin is queried or emptied. Detachment failure retains
the scratch image; successful cleanup checks captured directory/image identities. Actual provider
placeholders, shared extents, independent reserved bytes and APFS remain unmeasured. Phase JSON is
saved before later native checks; only complete evidence confirms detachment/cleanup. Fixture Trash
uses the application's bool/tuple-compatible Qt receipt adapter.
Validation ledger JSON retains scalar coverage counts and the unsafe-folder count, preserving unknown
buckets without deep-copying or serializing Node authorization graphs.
Native evidence confirmed exact OS capacity, one/all hard-link bounds, compressed/sparse allocation,
No preservation, refusal of an arrival between approvals, two literal drive questions, one scoped
Shell empty call, active close refusal, joined refresh and confirmed owned detach/cleanup. An access
denied System Volume Information branch correctly retained incomplete coverage/null remainder.
Bin payload/metadata is a subset of allocation, not an extra total; after emptying, 136 observed
metadata bytes remained with zero OS items. Actual per-case hard-link/compression/sparse free recovery,
cloud providers, independently reserved/shared bytes and APFS remain separate validation scope.

`validate_windows_volume.py --kind vhd --output windows-volume-vhd.json` selects only a fresh owned
VHD fixture; the default remains VHDX and no existing image/device/drive selector is accepted. The
populated compaction stage passed native CI for both VHD and VHDX with complete guest data and
confirmed cleanup; observed backing allocation reductions were 31,518,720 bytes and zero. After
owned setup, the original pinned stopped backing file is queried read-only for its fresh review UUID.
Creation/review UUIDs are separately retained; production execution checks remain unchanged. It captures complete main/ADS hashes and
guest namespace/identities/lengths/link counts for fresh files, including a hard link and written then
zeroed blocks. After successful body/detachment/handle-close, an owned callback rechecks and pins the
original scratch/image identities before production preview/runtime/native compaction and durable
approval/outcome. Only the exact owned UUID is reattached read-only/NO_DRIVE_LETTER without formatting,
and every guest record is compared through the recorded volume GUID root. Guest usage stays unknown.
Hook or read-only detach failure retains the image; failed bodies never enter the hook. A created
handle now closes even if initial image stat fails. Phase JSON precedes later native stages; confirmed
cleanup is written only after successful callback/detach and captured cleanup. The Windows CI job
runs both fresh formats and preserves their separate JSON evidence for seven days.

`windows_recovery_probe` adds per-case one/last/all hard-link names, compressed and sparse private
NTFS measurements through production savings, native Trash and reviewed native bin emptying.
It records OS free before Trash, after Trash and after emptying, exact remaining alias identity/full
hash/link counts, and per-case phase evidence. Raw free deltas include unmeasured directory/bin
metadata and are not a guaranteed file-data recovery bound. Native one/last/all hard-link, compressed and 8 MiB sparse recovery passed on both fresh formats
with confirmed cleanup; observed sparse net/empty recovery was 65,536 bytes.

`tools.windows_sparse_trash_probe` compares fresh sparse logical lengths of 8/16/32/48/64/96 MiB
on only the verified private NTFS volume. It captures complete source SHA-256/snapshots, Qt receipts,
native bin counts/bytes, bounded read-only private-bin inventory, OS free deltas and observed
per-volume registry preferences. Missing native items stay unknown and never authorize emptying;
only the single expected native item gets the existing two-question owned-bin workflow. Pending
JSON precedes approval, and settings are never interpreted as effective quota or changed.
The normal validator retains 512 MiB VHD/VHDX fixtures; validate_windows_sparse_trash.py adds only
a fresh fixed 2 GiB VHDX for comparison. Creation and RAW/private formatting accept exactly these
two capacities and prove the selected size; no existing disk/image/drive selector is available.
Native size-boundary conclusions require CI artifacts; mocked tests do not establish OS behavior.

The Windows owned SMB job creates a fresh loopback share with read access limited to the runner's
current account and one nonpersistent unused drive mapping. `validate_windows_share.ps1` refuses
non-hosted/nonadministrative sessions, existing roots/shares/mappings and redirected fixture entries.
`windows_share_probe.py` compares UNC/mapped scans and native allocation units with the local tree at
one/four workers, verifies denied-listing incomplete coverage and no empty-folder proposals, and
pauses new reads while removing only that receipt-checked share mid-scan. Source identity/content and
the exact owned denied-directory DACL are rechecked before guarded fixture cleanup. Partial JSON is
retained on failure. This fixture cannot establish slow remote-link performance or owner share behavior.

`tools/validate_windows_share.ps1 -DisposableRunner` is a hosted-Windows-only native validation
entry point, never a caller-selected source/share cleanup API. It persists `windows-share.json`,
including transport scope, completion/failure and owned cleanup; `windows_share_probe.py` is its
receipt-checked helper. Mid-scan disconnect removes only the newly created share registration,
after pausing new reads; it never deletes scanned payloads. Loopback timings do not imply remote
performance, and source preservation does not establish complete coverage after native failures.
Only the fresh denied-directory fixture's DACL is initialized before capturing the native denial
baseline; original/restored descriptors are retained and exact equality is required. Set-Acl's
legacy-to-automatic inheritance conversion must not be counted as successful restoration.
The disconnect helper emits ordered ASCII `FILETREE_SMB_STEP` JSON records on stderr around runner,
identity, owned-root/receipt/entry checks, share queries, share ownership and removal. The same native
commands and 30-second deadline remain in place. `windows_share_probe` retains outcome, actual exit
code, elapsed time, the last 64 KiB of each output stream, truncation flags and up to 64 parsed steps.
Malformed step records do not replace the native error. A zero exit without a final complete trace
is refused; even a completion marker cannot turn a process timeout into success. Each scan attempts
the helper at most once and always resumes paused reads. Later scan-verification refusal retains
helper success separately from the failed proof.
The Python helper emits partial JSON with a nonzero exit on disconnect failure. `Invoke-Probe`
locally controls native-exit handling, saves that JSON before propagating failure, and leaves it in
`windows-share.json` through outer cleanup. Failed diagnostics never grant source/share cleanup
authority or a retry. Mocked PowerShell helper tests disable module auto-loading and replace SMB
commands; only disposable hosted CI runs real share operations. A native timeout with these step
observations is still required to diagnose the original intermittent wait.
The mocked helper tests retain separate `FILETREE_TEST_PHASE` startup/import/parse/extraction/case
markers, runtime, process outcome and bounded outputs in uniquely named JSON files. The Windows
matrix always uploads `windows-mocked-share-script-<python>` for seven days. Its subprocess still
runs once with a 20-second deadline, explicit module imports and SMB-command mocks; complete markers
cannot turn a timeout into success. A missing first marker only establishes that no harness-entry
marker was captured. These records do not establish the cause of a native SMB disconnect wait.
`Start-DisconnectClock` and the mocked harness bracket their separate Stopwatch starts with UTC
FILETIME samples in `FILETREE_SMB_CLOCK` / `FILETREE_TEST_CLOCK` records. `windows_trace_clock`
keeps missing/invalid/ambiguous origins explicit and computes creation-to-origin integer offsets
only when the already observed child PID, identity PID and creation time agree. Clock failures
never change the existing exit/timeout or step-completion verdict. Receipt read, JSON parse and
identity comparison have separate markers; buffering zero/one raw outputs preserves the original
pipeline semantics, guarded by a frozen pre-change function and real PowerShell 5/7 parity cases.
Both helpers now use `tools/observed_process.run_observed`: one captured child, unchanged 30/20-second
deadlines and no retry. After five seconds of waiting on a still-live Windows child, start a
fixed Python observer. If the target remains live, take at most one later sample five seconds before
the original deadline, only when at least five seconds separate the scheduled samples. Every wait
subtracts elapsed monotonic time. Collect observer results only after the target exits, preserving
the first report shape and adding an optional one-entry `later_samples` list. Both observers use the
runtime's base interpreter when available. This avoids a
Windows virtual-environment launcher's extra parent; the observer uses only the standard library.
Two readers drain its stdout/stderr concurrently, retaining at most 64 KiB per stream and discarding
overflow while reporting truncation; this prevents pipe capacity from stopping the bounded capture.
Finish cancels/joins the timer, stops/joins only the observer if still live, joins readers and closes
their streams, retaining partial output and separate read errors. Partial reader-start failure also
reaps the observer and closes both pipes; caller interruptions are cleaned up and re-raised.
Its Toolhelp parent check still accepts only a sibling child of the same
parent, whose original Popen handle is still retained. Read process CPU/creation times and at most
16 thread wait chains of 16 nodes through WCT; pin each thread handle and verify its process before
querying, refusing recycled/foreign IDs. Before the wait chains, name at most the newest 160 loaded
modules in load order from a read-only Toolhelp module snapshot (file names only, U-20261017-54), so
a stall's pending load is visible. A `thread-states` record then reads one `SystemProcessInformation`
snapshot: process I/O counters and, oldest thread first (at most 48), kernel state, wait reason,
context switches and the module of each thread's own start address, queried through a pinned,
process-verified thread handle (U-20261017-59). Use no cross-process traversal flags, object names,
memory dumps, privilege changes, debugger attachment or target mutation. The observer emits each
record immediately and has its own five-second kill timer, so a stalled native diagnostic cannot
hold up helper termination. Retain partial/error/truncation status separately from actual helper
exit, output and timeout; every communicate uses only the original deadline's remainder.
Access-denied, unsupported waits and missing observations remain unknown, never successful proof.
WCT query entry/return and record emission also carry UTC FILETIME samples, allowing later phase
correlation without interpreting `wait_time_raw` as elapsed wall time. UTC resolution, clock changes
and instrumentation overhead limit that correlation; deadlines still use the original monotonic clock.
Reviewed native SMB proof at `5034a0c` records four complete UNC/mapped one/four-worker parity
cases across 1,026 files, matching 4,096-byte allocation units, four denied-listing cases, and a
real share removal after six files were observed. The latter records 254 errors/incomplete coverage
and zero empty-folder proposals; exact DACL restoration and final source identity/hashes passed.
`docs/updates/share-20261009-native.json` retains provenance and observed timings, with no slow
remote-link or concurrency speed claim. Both push/PR Tests runs at that head passed all 14 jobs.

Native tree parity compares all fields/coverage and normalizes only the known internal NTFS
DIRECTORY representation between independently confirmed ordinary nonlinked directory snapshots.
Both original snapshots are preserved. Unknown/other attributes, cloud/reparse flags, identities,
links, sizes and exact optional date bytes remain strict; linked/mount-boundary nodes do not receive
this equivalence. Native run 37795477143 proved the only remaining snapshot difference was
attributes 16 versus 268435472 before this explicitly bounded comparison rule.

`tools/measure_streams.py` is an independent Windows metadata survey, not a scanner extension.
It times ordinary gentle scans, bounds its additional file/directory sample and enumerates named
streams through FindFirstStreamW/FindNextStreamW, always closing search handles. Reparse/changed/error
entries are unknown; it neither opens stream contents nor treats logical stream lengths as allocation.

### Linux

`tools/validate_linux_volume.py` launches a fixed `sudo unshare --mount --propagation private` probe
on the Linux test runner. It refuses the host namespace and nonfresh scratch roots, builds only its own
64 MiB ext4 loop image, flushes fixtures and compares statvfs reservations, st_blocks, unique hard-link
allocation, logical Trash payload versus ledger receipt/payload allocation, and measured free changes
for duplicate copies, both hard-link removals and sparse files. A real same-device directory bind mount
must be omitted with incomplete coverage. Live same-device binds created before opening a queued folder
must prevent traversal; binds created after opening must leave metadata pinned to the original folder
and prevent successful publication. CI records interleaved five-run medians for statx-guarded, fdinfo-guarded and path-based
folder reads over 1,001 folders/2,000 files, with one/four workers. The child unmounts before the parent removes the owned scratch
directory and atomically saves JSON evidence. Native NTFS/APFS, compression, cloud placeholders, shared
extents remain unverified; this harness does not promote the ledger
or recovery ranges to guarantees.

`tools/linux_desktop` is a separate native desktop test harness: a digest-pinned container wraps Xvfb
and a private D-Bus session. A separate Qt service declares the strict FileManager1 string-array/string
signature; the client introspects it and verifies an actual wire call. Owned Trash fixtures go through
MainWindow review, protection, journal and QFile, checking freedesktop path/content receipts. Native CJK
glyph support and a screenshot provide rendering evidence. CI mounts the repo read-only, limits runtime
resources and retains evidence even on failures. This tooling introduces no application dependency.
An isolated disconnected-bus process exercises QDesktopServices with a logging xdg-open to verify
the containing-folder fallback. MainWindow accepts dropped folder references only as Copy, rejecting
Move-only sources so scan initiation never authorizes a file manager to remove its original.
Owned Openbox and Thunar processes plus xdotool exercise external X11 drag negotiation while Qt
continues processing events; the probe verifies the completed root and original payload identity.

The disconnected-bus fallback helper is Linux-only, rejects CLI target/output selectors before Qt
construction and derives only the fixed owned fixture/record names from its private HOME scratch.
It rejects a linked, foreign-owned or non-private scratch directory before invoking the file manager.
The parent probe creates those exact fixtures and passes no path arguments to this helper.

### macOS and FreeBSD

The macOS 15 arm64 CI job runs the full suite plus `validate_macos_sources.py` in a separate native
cocoa process. This tool exclusively creates disposable temporary sources, uses production verified
copy/link APIs, hashes complete resource forks/xattrs, preserves source identity and renders CJK/all
chart modes. Phase JSON/PNG survive later failures; host Trash and Finder automation are not invoked.
Same-volume source proofs do not establish cross-volume behavior, Finder consent or APFS recovery.
Reviewed macOS 15.7.9 arm64 / Qt 6.11.2 cocoa artifacts confirm these scoped same-volume
copy/link/CJK/source-preservation checks, with complete owned-fixture cleanup.

`tools/validate_macos_sources.py --evidence DIRECTORY` requires native macOS and a non-overridden
cocoa Qt platform. It accepts no source, image, volume or bin selector: every source is a newly owned
temporary fixture. Production copy_folders/verify_copy and prepare_links/execute_links must preserve
complete main/resource-fork/xattr bytes and expected native identities. Length-only attributes fail
the proof. A separate GUI scan renders zh-TW/all chart modes and must leave the source proof unchanged.
Phase JSON is written even after failure; only complete plus owned_fixture_cleanup=true confirms the
scoped native proof. No Trash/Finder operations, cross-volume proof or APFS recovery is implied.

Native macOS 15.7.9 arm64 / Qt 6.11.2 cocoa CI evidence confirms the production same-volume
copy and duplicate-link APIs on owned fixtures, including complete resource-fork/xattr hashes,
keeper identity, empty folders and unchanged GUI sources across zh-TW/all four chart modes.
Cross-volume copies, Finder interaction/Trash and protected GUI link approval remain unverified.

`tools/macos_owned_image.py` creates one UUID-named APFS sparse image in a fresh private directory;
it accepts no image/device/volume selector. Native partition-map entries identify the image disk,
separately from the synthesized APFS container. Before each phase/detach it checks image and scratch
identities, native image mapping, exact private mountpoint/name and volume UUID. No forced detach is
used; uncertain attachments are retained and never recursively cleaned up. Attachment-refusal errors
include bounded observed device/mountpoint pairs and allowed private paths, retained in phase JSON.
This diagnosis does not add an attach/detach attempt, retry, alternate mountpoint or cleanup permission.
`validate_macos_volume.py`
compares statvfs-bracketed capacity, ordinary file st_blocks, sparse/compressed/native clone fixtures,
one/last/all hard-link recovery estimates and private current-uid bin logical versus allocated bytes.
Actual free-space deltas retain deferred reclamation/metadata uncertainty; unknown shared/reserved
bytes stay null. It additionally exercises production cross-volume fcopyfile/resource-fork verification
between its own host scratch and image. No Finder automation, real user bin or cloud provider is used.
Each completed phase/failure and verified cleanup are atomically retained by native macOS CI; local
refusal tests alone do not establish native APFS behavior. macOS savings explicitly retain uncertainty.
The hosted APFS step runs three independent fresh-image processes and preserves all outcomes; a
failure in any sample fails the step. The first proof remains under `macos-evidence/apfs`, with the
other proofs under `sample-2` and `sample-3` and exit codes/paths in `apfs/samples.tsv`. Subsequent
samples never reopen or recover a retained image; each creates its own private image and directory.
Recovery retains each completed case before the next one. An all-name hard-link batch rechecks full
payload/identity metadata and subtracts only its own preceding removals from expected link counts.
The APFS diagnostic runs after the existing cocoa/background probes so its failure preserves their
independent native evidence. The first native image confirmed bin/capacity/sparse/compression/clone
metadata with successful detach/cleanup, including a null remainder when clone allocation exceeded
OS used bytes; complete recovery/cross-volume evidence remains required by #75/#76.
Native run 37738787491 subsequently completed all seven APFS recovery cases and cross-volume
fcopyfile/resource-fork/source-preservation proof with verified detach/cleanup. The first clone
released zero bytes, its final peer 8 MiB: distinct inode allocation cannot determine shared recovery.
It also completed the native cocoa wrapped-summary check and its screenshot was inspected.
`tools/macos_apfs_peer.py` derives a container only from this image's native checked physical store,
checks installed diskutil options and adds one fresh private peer with 16 MiB reserve/64 MiB quota.
Native volume-list UUID/name/device and configured byte values must match before accepting evidence.
Its statvfs/ledger samples retain raw shared-container effects and null independent reservation bytes;
capacity rows are never summed. The image holder recognizes only its registered fresh mountpoints
and normally detaches the complete owned image. Reviewed apfs-20261009-native.json confirms
the native 16 MiB reserve/64 MiB quota and complete detach/cleanup at 85490ec. The peer remains
unmounted with null capacity/ledger; shared extents and independent reserved bytes remain unknown.
Native diskutil rejected the initial custom mountpoint because it requires root. The peer is now
created with -nomount: its configured reserve/quota are cross-checked through the owned container's
UUID/device list, while peer statvfs/ledger remain null. Only the existing primary's actual capacity
and ledger are sampled; no privilege helper or default host mountpoint is used.

The fresh APFS sparse image is 1 GiB so the container permits the primary volume and its
unmounted reservation peer. Apple documents `nx_max_file_systems` as container bytes divided
by 512 MiB, rounded up; the former 512 MiB fixture allowed only one volume. No existing image
is resized, and native ownership/detach checks remain mandatory.

FreeBSD phase evidence uses the existing `_atomic_file(..., encoding="utf-8")` contract.
The initial evidence write is inside the owned cleanup lifetime, so a write error before the first
mount still attempts verified scratch cleanup. Regression tests exercise the real atomic writer
and the initial-write failure path without asserting native mount equivalence.

The owned macOS image tool tries a detach that returns exit 16 at most six times, rechecking the exact
private image/device/mountpoint before each call. Each ordinary detach includes `-verbose` for native
diagnostics, with the same target, six-attempt bound (waits of 0.5, 1, 2, 4 and 8 seconds) and 60-second per-command timeout. Successful
stdout is retained up to 64 KiB with explicit truncation; failures keep capped stdout/stderr. This
human-readable output is never ownership, device-selection or cleanup authority.
A detach that met any exit 16 then keeps `refusal_log` (DiskArbitration unified-log entries and
entries naming the device around the refusals) on its last attempt, read only after the attempts end.
Other native failures and ownership changes refuse
immediately; no force option or host unmount is used. Native image absence and unmounted fixture root
must still be verified before cleanup. Failed APFS cleanup retains bounded native stdout/stderr and
the disposable scratch path; retained fixtures never become a successful cleanup claim. The phase
JSON also keeps an ordered `detach_attempts` list (at most three attempts), distinguishing ownership
refusal, native failure/success and final absence-verification failure. Each native failure retains
its real code and capped stdout/stderr even if a later ownership check refuses before another call.
Attempt observations retain checked image/scratch identities, capped image entities and the last
validated primary-volume metadata. Only after a native busy result and subsequent refusal with a
fresh, wholly unmounted, same-image/device registration may the tool read `diskutil info -plist`
once for the previously validated primary volume still uniquely present in that registration.
The read is joined with the existing 60-second command bound; retain UUID match/mismatch/unknown,
device/container/physical-store observations and bounded read failures. A UUID observation alone
never grants another detach. `macos_detach_identity` separately validates the raw metadata into a
frozen complete binding: canonical nonzero UUID, exact name/filesystem/primary node, matching
container/parent and unique physical stores belonging to the owned image. Snapshot every unique
device/hint while mounted (64 maximum, eight stores); missing, malformed or oversized topology
cannot authorize recovery. After an actual preceding detach exit 16 only, the wholly unmounted
candidate must equal that complete binding. Re-read the full image registration after the volume
query, require the same devices/hints with no mounts, and recheck image/scratch identity and every
owned mountpoint before continuing the existing normal detach loop. No extra attempt, force flag,
attach or host unmount is added. Unexpected first-attempt unmounts still refuse. Changed, missing,
duplicate or foreign primary/image mappings skip the query; any topology change refuses recovery.
Diagnostic fields stay capped at 512
characters and device arguments at 128, with explicit unknown/truncation states; clipped JSON is
never used as authority. Retain the original busy error and mounted-check refusal alongside the
fresh registration. Native image absence and normal cleanup guards remain mandatory after success.
The captured native busy/UUID match is in `apfs-20261017-uuid-refusal.json`; recovery is verified
natively (U-20261017-60), and the refusal returned once on 2026-12-22,
which led to the longer waits (U-20261222-07).

After the sixth native busy refusal only, `tools.macos_busy_observer` records read-only image/device
associations. It checks the private image/scratch identity and fresh complete registration/volume
binding on both sides of one literal-file `lsof` query. Five native reads share a ten-second command
budget (two seconds per call); anonymous output files bound RAM, with capped retained bytes and
explicit truncation/timeout/refusal states. `-f --` prevents filesystem-wide selection: only the
owned image and its already registered device paths are arguments. Retain NUL fields/stdout/stderr
losslessly in base64, and only hashes for the global hdiutil inventory. Unelevated observations are
always incomplete; helper PIDs and open-file associations are not cause or cleanup authority. Keep
the original exit 16, three attempts and delays, and retained failed fixture. No query occurs before
or between those attempts. A separate always-run macOS CI probe holds one fresh ordinary temporary
file and verifies its own PID, preserved bytes and cleanup through the same literal-file backend;
it creates no mount and cannot establish APFS busy recovery. Usage/limits are in `docs/testing.md`.

### Background and long runs

Native background validation atomically persists each phase before workspace/tray/service creation,
scheduled work, recurring review, optional notification, capture and quit/join calls. A failure retains
the last phase and completed fields; complete/owned cleanup are published only after session and
scratch cleanup finish. A repeating 60-second faulthandler traceback identifies synchronous Qt/native
blocking that an event-pump deadline cannot interrupt. The macOS CI step is bounded to five minutes;
its always-run artifact upload retains partial evidence rather than declaring a native pass.
The macOS step repeats four fresh native processes with separate `background/attempt-N` phase,
capture and `probe.log` artifacts. Bash pipefail preserves each Python failure through tee; the
five-minute step bound includes all attempts, and a blocked attempt cannot be counted as a pass.
Retained Cocoa stacks at `7ca3a2c` locate blocked recurring review in `MainWindow.move_to_trash`'s
`QMessageBox.question`: three attempts completed, the fourth did not return. The owned review probe
sets AA_DontUseNativeDialogs before creating its dialogs so its Qt controls are available to the
button driver, then restores the previous process attribute even on failure. It still exercises the
actual production question and real No click, source-policy guards, queue ownership and source hashes.
Evidence explicitly names `confirmation_backend=qt_widget` and `os_native_alert_verified=false`;
OS-native alert interaction needs owner desktop validation. Production dialog defaults remain intact.
Notification opt-in and source/permission/lifetime checks stay intact; registration/dispatch never
prove real login or display permission. Reviewed `b3159ca` push/PR artifacts each completed all four
fresh Cocoa widget-review attempts with real No, unchanged sources, joined workers and owned cleanup;
both APFS validators also completed verified cleanup. The two Tests runs passed all 14 jobs.
`docs/updates/background-20261009-native-widget.json` retains run/job/artifact/JSON hashes and
the scoped confirmation result; OS-native alert interaction and owner login/display remain #38.

`tools/validate_background.py` requires actual windows/cocoa/xcb/wayland rendering and owns fresh
literal CJK sources plus private settings/history. Phase evidence retains native capacity, completed
history, unchanged source identity/hash and foreground tabs, close/restore/explicit-Quit joins, or the
visible paused unavailable-tray state. Notification opt-in is explicit in the probe; Linux's isolated
XEmbed desktop additionally requires a visible native QBalloonTip screenshot. Dispatch alone never
claims notification permission or successful user login. No startup registration or bin/source action
is invoked by this proof. Windows/macOS artifacts retain unavailable states without claiming support.

`tools/validate_change_watch.py --output PATH` accepts only an evidence destination and creates
fresh owned sources. It records the actual backend, native notification, cancellation/join and
unchanged keeper identity/SHA-256. Linux/readable-USN additionally write through an owned outside hard-link
alias. Complete JSON plus owned_fixture_cleanup=true is required for success; failed native lifetime
checks retain fixtures. Reviewed CI JSON confirms ordinary/external-alias events on both Windows
existing USN and Linux inotify, with source preservation and joined cancellation. Local Windows evidence used
recursive directory notifications. No journals are created.

The optional tools.measure_workspace_soak harness runs the application workspace offscreen with private settings. Each cycle checks the published scan totals and candidate paths against a controlled mutation and records process samples with psutil. Successful shutdown emits the final completion record.

The workspace cycle probe requires an actual canceled scan signal, a completed replacement scan, and closing the media page of the workspace while it reads: the page must leave `_path_dialogs` (releasing the scan), return to the previous page, and both the page and its reader must be deleted before each cycle counts. Its offscreen process uses private temporary settings and fixtures. Stop-call latency and observed thread completion are reported separately.

### Layout measurements

`tools.measure_grouped_layout` isolates grouped model updates on bounded, owned in-memory nodes
using the production view builder. It separately records synchronous handling and three cumulative
Qt event passes, optional counters on the actual instantiated model and subsequent state checks.
Uninstrumented runs use the ordinary model/view classes. No source filesystem access or application
update policy changes occur; event passes are not frame/input-latency guarantees. See `docs/testing.md`.
