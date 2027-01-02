# FileTree core Python API

`je_file_tree.core` scans folders and works with the results from your own Python code. It uses only the
standard library: no Qt, no window, no display. Installing the package still brings PySide6 for the
desktop program.

1. Import functions from the modules in the table below, for example
   `from je_file_tree.core.scanner import scan`.
2. Work on a finished scan. While a scan runs, its tree, totals and children still change.
3. Run long calls on your own worker thread if your program has a window.

- [What is supported](#what-is-supported)
- [Example](#example)
- [Main functions](#main-functions)
- [Cancellation, errors and ownership](#cancellation-errors-and-ownership)
- [Optional scan details](#optional-scan-details)
- [Sizes, hard links and saved scans](#sizes-hard-links-and-saved-scans)
- [Several folders at once](#several-folders-at-once)
- [Following changes](#following-changes)
- [Photos and archives](#photos-and-archives)
- [Moving, renaming and copying](#moving-renaming-and-copying)
- [Recycle Bin and Trash](#recycle-bin-and-trash)
- [Undoing a move to the Trash or Recycle Bin](#undoing-a-move-to-the-trash-or-recycle-bin)
- [Replacing duplicates with hard links](#replacing-duplicates-with-hard-links)
- [Virtual disks](#virtual-disks)
- [Schedules and recurring proposals](#schedules-and-recurring-proposals)
- [Update check](#update-check)
- [Native directory and mount readers](#native-directory-and-mount-readers)
- [Opening FileTree's window from other code](#opening-filetrees-window-from-other-code)

## What is supported

The import paths, argument names and result attributes listed here are the supported public API.
Call optional arguments by keyword and consume results by attribute; new fields may be added.
Breaking changes must be documented in release notes. Leading-underscore helpers, worker classes,
packed identity snapshots, GUI internals and tree mutation helpers are implementation details.
Capacity and recovery estimates are experimental measurements with the limits described below.

The desktop program and its worker threads are described in the [architecture overview](../architecture.md); the [design notes](design-notes.md) explain the parts behind these functions.

## Example

This example creates its own temporary fixture and reports, then cleans up that fixture. Replace the
fixture creation with your own existing path to inspect real data; keep report files outside the scan.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from je_file_tree.core.analysis import summarise
from je_file_tree.core.compare import compare, load_saved
from je_file_tree.core.coverage import coverage_of
from je_file_tree.core.duplicates import find_duplicates
from je_file_tree.core.export import export_files_csv, export_folders_csv, export_json
from je_file_tree.core.scanner import ScanOptions, scan
from je_file_tree.core.search import Query, search
from je_file_tree.core.search_export import export_matches

with TemporaryDirectory() as scratch:
    reports = Path(scratch)
    folder = reports / "data"
    folder.mkdir()
    (folder / "first.bin").write_bytes(b"example" * 1000)
    (folder / "copy.bin").write_bytes(b"example" * 1000)

    result = scan(folder, options=ScanOptions(workers=2, exclude=(".git",)))
    coverage = coverage_of(result.root)
    summary = summarise(result.root, limit=10)
    found = search(result.root, Query(text="*.bin", min_size=1024), limit=1, capture=True)
    duplicates = find_duplicates(result.root, min_size=1024, workers=2)

    written = export_matches(found, reports / "matches.csv", Event())
    print("preview rows:", len(found.matches), "exported rows:", written)
    export_folders_csv(result.root, reports / "folders.csv")
    export_files_csv(summary.largest, reports / "largest.csv")
    export_json(result.root, reports / "before.json")
    saved = load_saved(reports / "before.json")
    (folder / "new.bin").write_bytes(b"more data")
    changes = compare(scan(folder).root, saved)

    print("logical bytes:", result.root.size, "complete:", coverage.complete)
    print("matches:", found.count, "duplicate groups:", len(duplicates.groups))
    print("folder changes:", [(entry.path, entry.change) for entry in changes])
```

## Main functions

| Module | Public entry points | Result and meaning |
|---|---|---|
| `scanner` | `scan(path, *, options=None, progress=None, cancel=None, progress_interval=0.1, on_root=None, pause=None)`; `ScanOptions(include_hidden=True, workers=..., exclude=(), gentle=False, file_times=False, windows_owners=False, exact_windows_allocation=False, count_hard_links=False, adaptive=False, mft=False)` | `ScanResult.root`, `.errors` as `(path, reason)` pairs, `.warnings` for priority failures, `.elapsed` in seconds including pauses |
| `node` | `Node.path`, `.iter_nodes()`, `.iter_files()` | Nodes are returned by scans; `name`, `is_dir`, `is_link`, `size`, `allocated`, `file_count`, `dir_count`, `modified`, `error`, `children`, `parent` describe the snapshot; optional `accessed`/`created` return timestamps or None; `owner` is a file's POSIX uid, captured Windows SID bytes or None |
| `analysis` | `summarise(root, limit=1000, *, now=None, cancel=None)`, `largest_files`, `extension_stats`, `category_stats`, `age_stats` | `Summary.largest`, `.extensions`, `.ages`, `.now` retain named totals; optional `.counted_categories` supplies counted chart bytes with named counts, or None when accounting is off |
| `hard_links` | `account_hard_links(root, *, cancel=None)`; `ScanOptions(count_hard_links=False)` | Optional `ScanResult.hard_links` describes `.aliases`, `.logical_overcount`, `.allocation_overcount`, `.unknown`; worker-only recorded-stat accounting without OS/payload queries; `Node.accounted_size/accounted_allocated` preserve named size/allocation; lexical first observed name contributes, proven aliases count zero; inconsistent/unknown groups stay named; reapply after tree mutation; canceled surveys retain previous accounting |
| `similar_photos` | `group_similar(signatures, distance=4, *, cancel=None)` | `PhotoSignature(node, value)` holds a 64-bit hash; groups expose `.files` and `.distances` relative to the first representative, not pairwise/equal-content proofs; 0..16-bit threshold, iterative indexed grouping, `PhotoSearchCancelledError` on Stop |
| `archives` | `read_archive(node, *, reader=zip_members, cancel=None)` | Worker-only guarded ZIP metadata by default; injected readers yield `ArchiveMember`; `ArchiveInventory.children` contains display-only `VirtualEntry` trees, `.files`/`.size` declared totals and `.rejected` omissions; real children/totals unchanged, no extraction; `ArchiveCancelledError` on Stop, OSError on changed/unavailable/unsafe metadata |
| `search` | `search(root, query, limit=1000, cancel=None, *, now=None, capture=False)`, `Query` | `SearchResult.matches` contains the largest matches, `.count` counts all matches, `.size` counts overlapping matching paths once. Set `capture=True` to retain traversal rows for export. Cancellation returns `None`. |
| `search` | `matching_files(root, query, *, cancel=None, now=None)` | An iterator of matching files in traversal order, skipping links and folders. Stop consuming and discard results if the event is set. |
| `content_search` | `search_contents(files, text, *, byte_limit=BYTE_LIMIT, cancel=None, progress=None, capture=True)` | Accepts a file iterable. `ContentMatches.count` and `.size` cover all text matches. With `capture=False` the `.files` list stays empty. `.online`, `.unreadable` and `.shortened` describe incomplete answers. Cancellation returns `None`. |
| `search_export` | `export_matches(result, target, cancel)` | Writes all captured matches in traversal order and returns the number of rows. Pass a `threading.Event` as `cancel`. |
| `duplicates` | `find_duplicates(root, *, min_size=..., workers=4, progress=None, cancel=None)` | `DuplicateResult.groups`, `.files_read`, `.bytes_read`, `.skipped`; each `DuplicateGroup` has `.size`, `.files`, `.extra` (logical extra-copy size) |
| `duplicates` | `summarise_duplicates(root, *, min_size=..., workers=..., cancel=None)` | `DuplicateTotals.groups` and `.copies` count verified groups and all files in them. `.extra` is the logical size of copies beyond one per group. `.skipped` counts unreadable candidates. |
| `compare` | `load_saved(file, *, max_bytes=None, cancel=None, expected=None)`, `compare(root, saved, *, coverage=None, interrupted=False, cancel=None, max_depth=None, breakdown=False)`, `compare_saved(before, after, *, max_depth=None, breakdown=False, cancel=None)`, `iter_changes`, `iter_saved_changes` | `SavedScan.root`, `.saved`, `.folders`, `.size`, `.max_depth`, `.partial`, `.source` and `FolderChange.path`, `.node`, `.before`, `.after`, `.change` |
| `growth` | `GrowthRule(path, limit, *, line=None)`, `check_growth(before, after, rules, *, coverage=None, interrupted=False, cancel=None)` | One `GrowthCheck` per rule in input order. `.change` and `.over_by` are `None` when `.reason` identifies an unknown result. |
| `growth` | `summarize_growth(checks, *, cancel=None)` | A `GrowthSummary` with counts and the largest known excess in bytes. No paths are stored. |
| `growth_input` | `parse_limits(text, *, combined=False, existing=(), cancel=None)`, `read_limits(file, *, input_root=None, cancel=None)` | Parse limits in input order. A `GrowthInputError` has a one-based `.line` and a `.reason`. File reads return the UTF-8 text and a `ReportInput` to protect during export. |
| `change_page` | `ScanStamp(path, saved, size)`, `ChangePage(before, after, report, filters=ChangeFilter(), depth=None, breakdown=False, budgets=())`, `write_change_page(page, target, labels, *, cancel=None, shared=False)` | Offline HTML with totals, growth checks and the ranked preview. A shared copy hides paths and timestamps. |
| `projects` | `ProjectQuery(kinds=(), min_size=0, order="size", path="")`, `projects(root, *, policy=None, partial=False, limit=1000, query=ProjectQuery(), coverage=None, cancel=None)` | `Projects.count` counts all recognised projects, `.matched` counts all matches, `.rows` is bounded and `.totals` combines only the outermost matches. |
| `dev_tools` | `dev_tools(root, *, tools=TOOLS, coverage=None, cancel=None)` | Each `ToolUse` holds the outer stores in `.nodes`, their known sizes in `.size` and `.allocated`, and locations with gaps in `.incomplete_nodes`. |
| `dev_tools` | `summarise_tools(root, *, tools=TOOLS, coverage=None, query=ToolQuery(), cancel=None)` | `ToolSummary.detected` counts the tools found before filtering. Each matching `ToolFootprint` in `.rows` has `key`, `stores`, `size`, `allocated` and `incomplete`. |
| `change_report` | `ChangeFilter(kind="all", min_change=0, path_contains="")`, `ChangeFilter.matching(rows, *, cancel=None)`, `collect_changes(rows, *, limit, filters=ChangeFilter(), csv=None, cancel=None)` | `ChangeReport.count` includes all matches. `.rows` holds up to `limit` matches in descending order of absolute change. |
| `history` | `ScanHistory(directory, *, max_bytes=DEFAULT_LIMIT, max_days=0)`, `.save(root, *, cancel=None)`, `.read(root_path, *, limit=1000, cancel=None)`, `load_history(entry, *, cancel=None)` | Application-owned folder metadata only; atomic saved JSON, global oldest-first retention, bounded listing and iterative deep-tree loading; caller keeps the tree stable and excludes stopped scans |
| `programs` | `registered_programs(*, cancel=None)`, `installed_programs(root, *, partial=False, cancel=None)` | Read-only Windows registrations and bounded game metadata; `Programs.rows`, `.count`, `.issues`; exact recorded-folder matches, separate reported estimates, unknown/unreadable coverage; `None` on cancellation |
| `file_times` | `files_older_than(root, days, *, clock="accessed", now=None, cancel=None, policy=None)`, `access_policy()` | Bounded recorded-file date query, complete counts/unknowns and NTFS configuration limits; `None` on cancellation |
| `owners` | `owner_stats(root, *, cancel=None)` | `OwnerInventory.rows` (largest 1,000 owner groups), `.count`, `.files`, `.size`, `.unknown_files`, `.unknown_size`, `.incomplete`; `OwnerStat` includes raw identity/name, logical/named allocation/file totals and logical share; `None` on cancellation |
| `compression` | `compression_plan(root, *, cancel=None, include_compressed=False)` | Read-only `CompressionPlan.rows` (largest 1,000 type candidates; all safe recorded types for restoration), full `.count`, `.logical`, `.allocated`, `.total_files`, `.unknown_files`, `.incomplete`, Windows `.filesystem`/`.unit` and positively identified `.ntfs`; potential saving only 0..recorded candidate allocation; `None` on cancellation |
| `compression_ops` | `compress_files(root, files, mode, *, cancel=None, progress=None)` | Caller confirms ≤1,000 exact recorded files; `ntfs`, `xpress8k`, `uncompress`; local Windows NTFS only, current snapshots and ancestor pins; refuses links/cloud/sparse/protected/hard-linked files; no recursive commands; `CompressionResult` retains partial counts, matched before/after allocation, unknowns, failures and cancellation |
| `owner_id` | `owner_identifier(owner)`, `owner_name(owner)` | Stable uid/SID text and read-only name lookup with raw-identity fallback; None remains unavailable, never inferred from the process account |
| `allocation` | `allocation_for(root, *, exact_windows=False)`, `blocks_allocation()`, `windows_allocation(cluster, *, exact=False)`, `cluster_size(path)`, `compressed_size(path)` | A file-allocation callable takes `(DirEntry, stat_result)`; optional per-file Windows handle measurements include unflagged WOF, with estimates on failure; Windows-only helpers must be called on Windows |
| `export` | `export_folders_csv(root, target, max_depth=None, sort=None, *, split=False)`, `export_files_csv(files, target, *, split=False)`, `export_changes_csv(changes, target, *, cancel=None)`, `export_json(root, target, max_depth=None, *, partial=False)`, `ReportTarget.checked(path, sources, *, message=None)` | CSV exports return the row count. Folder and file exports append `accounted_size_bytes`, `accounted_allocated_bytes`, `hard_link_accounting` (0/1). JSON returns `None`, adds counted folder fields and a top-level mode flag, retaining named `size` and `file-tree/1`. All exports write atomically to an existing directory. |

`Query` accepts `text`, `min_size`, `max_size`, `changed_within`, `unchanged_for`, `category` and `kind`
(`"any"`, `"files"` or `"folders"`). Sizes are bytes; age spans are seconds. Conditions combine with AND.
Names match without case sensitivity: plain text is a substring, wildcards match the whole name and
`;` separates alternative patterns. An empty query has no matches. Search excludes the root itself.

`analysis.Summary.top_folders` is an additive tuple containing up to three largest direct nonlinked
folders. `summarise` computes it on the same caller/worker as the existing statistics; older positional
construction remains valid because the new field defaults to an empty tuple.

## Cancellation, errors and ownership

Pass a `threading.Event` as `cancel`, then set it from another thread or a signal handler.
`scanner.ScanCancelledError.partial` holds a `ScanResult` when available; its unread folders carry an
error and must not be interpreted as empty. `search` returns `None` on cancellation;
`duplicates.DuplicateSearchCancelledError` aborts duplicate hashing without a result.
`analysis.summarise(..., cancel=event)` raises `analysis.AnalysisCancelledError` during tree traversal,
largest-file selection or age counting; it never returns partial statistics. Omitting the event
preserves ordinary synchronous summary behavior.
Scan progress callbacks run on the calling thread; duplicate progress callbacks run on hashing threads,
so dispatch them to your application's UI and synchronize shared state. Root and progress callbacks
must not mutate the scan tree.

An invalid scan root raises `NotADirectoryError`; root access or metadata failures may raise `OSError`.
Unreadable descendants are recorded and scanning continues. Use `coverage.coverage_of(root).complete`
as well as `ScanResult.errors` to distinguish a complete traversal from excluded, hidden, unreadable
or pending data. `compare.SavedScanError` is a `ValueError` for unreadable or invalid saved scans.
Exports propagate `OSError`; their temporary sibling is removed and a pre-existing target is preserved
if writing fails. Separate exports are independently atomic. Returned nodes reference the original
tree; do not detach, replace or change them while an analysis is running.

Worker failures are re-raised by `scan` after its worker pool joins; the first failure wins over
cancellation. Existing signatures, result fields and CLI JSON keys remain.
Partial pool-start failures join only successfully started threads. Calling-thread progress failures
also stop/join the pool and cannot replace an earlier recorded worker failure.

### Search and duplicate counts

Use `search(root, query, limit=0)` to avoid retaining matches. With `capture=True`,
all rows are available for export even at that limit. To look inside files, pass the
`matching_files` iterator to `search_contents` with the same cancellation event. The
worker reads a bounded number of batches ahead, preserves input order and checks
each file against its scan record. Each file has a default read limit of 16 MiB.
An extra byte distinguishes a longer file from one that ends exactly at that limit.
`.binary` is the count of non-text files, separate from incomplete reads.

`summarise_duplicates` uses the same size, first-block and whole-file checks as the
full search. It skips building folder signatures and stores no action proofs. Hard links
contribute one file per physical identity. Cancellation raises `DuplicateSearchCancelledError`.
Both CLI summaries omit names and paths. Check `partial` for the original traversal and
`complete` for the final report, since files may change after the traversal.

## Optional scan details

`ScanOptions(file_times=True)` retains optional regular-file access/creation dates from the stat already
read. `Node.accessed`/`created` return timestamps or None, with no new Node slots; directory/link dates
and unavailable birthtime are unknown. POSIX ctime is never creation time. `files_older_than(root, days,
clock="accessed"|"created", cancel=event)` returns up to 1,000 largest matching nodes with full counts,
known matched bytes and unknown/future-date counts. It does not read scanned payloads or modify entries.
NTFS disabled/unknown update configurations refuse access-age matching; timestamps never prove use.
File CSV adds accessed/created ISO dates, empty if absent; folder JSON/history remains folder-only.

Regular-file POSIX uid is captured from the existing scan stat. `ScanOptions(windows_owners=True)`
opts into per-file Windows security queries and a no-follow metadata recheck; defaults false because
the calls are costly. Links/cloud/offline/failed/changed queries have owner None. Owner metadata uses
one shared immutable key slot, separate from operation snapshots. `owners.owner_stats` groups recorded
non-link files by owner, never by an ancestor directory's owner. It runs account-name lookups only for
the largest displayed groups; run on your worker and keep the tree stable. Names may require network
account lookup and cancellation waits through the current OS call. Unknown owners form a separate
group; traversal omissions remain unknown. Named hard-link allocation is not counted once, ownership
does not establish actual use or cleanup permission, and folder-only exports/history omit file owners.
Windows capture follows the documented buffer ownership of
[GetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-getnamedsecurityinfow);
raw identities follow the [SID structure](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-sid).

## Sizes, hard links and saved scans

`Node.size` is logical size; folder totals count each file name, including hard-link names. `allocated`
uses POSIX `st_blocks * 512`; ordinary Windows files are estimated by cluster rounding, with system
allocation queried for compressed/sparse files. Online-only cloud data is counted without downloading
it during scanning. Directory metadata, shared extents and filesystem snapshots are not measured.
`ScanOptions(exact_windows_allocation=True)` opts into no-follow per-file FILE_STANDARD_INFO queries,
checking 64-bit volume/128-bit file identity (legacy stat identity on Python before 3.12), size/mtime
and known link/cloud state. It also measures
XPRESS/WOF files with no ordinary compression flag. Failed/unsupported/changed queries retain the
ordinary documented estimate; POSIX stat-block behavior is unchanged. Native per-file allocation does
not deduplicate hard-link names or shared extents. GetCompressedFileSizeW alone is not a general
allocation query: for ordinary files it can return logical length rather than allocated clusters.
The handle path follows [FILE_STANDARD_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_standard_info)
and [FILE_ID_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info).
Symbolic links, Windows junctions and different-device directory mounts are listed without traversal;
Linux mount surveys also omit same-device directory binds and ancestor aliases; pinned directory
descriptors reject live mount changes and incomplete mount-ID queries. Darwin now uses bounded
native INODE64 getfsstat buffers and fstatfs IDs on pinned directories, refusing unknown/truncated
tables and changed scope/root mounts. FreeBSD uses version-checked native tables and filesystem IDs.
Other POSIX same-device native
validation remains pending. The scan is a sequence of observations, not a
transactional filesystem snapshot.

`allocation.estimate_savings(nodes, *, root=None, cancel=None)` returns `Savings` (or `None` if canceled):
`.logical`, `.allocated`, `.recoverable_min`, `.recoverable_max`, `.free_now`, `.uncertain`. Overlapping
paths collapse; hard-linked allocation counts once and other surviving names can make recoverable data
zero. Recovery has no positive guaranteed lower bound; an unknown maximum is `None`, not zero.
Windows and macOS mark `.uncertain` explicitly: cluster estimates or APFS shared extents/snapshots
cannot be resolved from ordinary scan metadata. Native OS free changes are a separate observation.
`duplicates.estimate_duplicate_savings` applies this estimate to each group's explicit `kept` Node;
use `dataclasses.replace(group, kept=chosen_member)` to make a choice. Undecided groups have an unknown
recovery maximum, not an implicit oldest keeper. `DuplicateGroup.digest` and `.proofs` record the
verified search snapshot; `duplicate_decisions.check_group(..., rehash=True)` validates every member
and rehashes the whole group without changing files. Failed checks require rescanning/searching.
`DuplicateResult.folders` lists matching nonempty folder trees derived from those hashes, without extra
content reads. Each group has `.folders`, `.size` and `.files`; missing hashes/errors/links prevent a
match. Names and empty-folder structure are compared exactly. These are read-only snapshot results.
`capacity.capacity_ledger(root, *, partial=False, coverage=None)` reports OS capacity, coverage and an estimated
remainder only for compatible complete whole-volume scans. Both estimates still need isolated-volume
validation and neither authorizes removing files. Duplicate hashing checks snapshots around each read
and skips known offline/recall placeholders; unrecognized provider states may still trigger retrieval.

The accounted root's `accounting` tuple marks active mode even without aliases. Its counted properties
fall back to named bytes when accounting is absent. Layouts use counted weights; file/type/age/owner
lists and saved-scan comparisons retain named totals. After mutation, callers must reapply accounting
on a stable tree in a worker. GUI branch refresh and Trash completion instead rescan the whole root,
so removing the contributing name transfers its bytes to a surviving name.

CLI `scan --count-hard-links` adds `accounted_logical_bytes`, `accounted_allocated_estimate_bytes` and
`hard_link_accounting` metadata without changing existing named totals. GUI report labels include
`accounted_bytes` and `accounted_allocated` to append counted columns and summary rows; older label
mappings retain the original report columns. Counts and capacity recovery remain distinct estimates:
once-per-observed-identity accounting does not measure shared extents or directory metadata.

Saved JSON (`file-tree/1`) stores folders and aggregate logical sizes, not a restorable file inventory or
removal authorization. `compare` matches relative folder paths, normalizing case on Windows; it compares
sizes, not contents. Missing values are `None`; `.change` treats a missing side as zero. Partial or
depth-limited reports only describe recorded coverage. A bounded JSON export stores its non-negative
`max_depth` at the top level. The root is level zero. A combined scan counts each source as level one.
Comparisons stop at the shared depth and retain aggregate sizes. For older exports, a positive
`folders` count on a last-level folder without listed children reveals a cutoff. Without that
evidence, `load_saved` treats the depth as unrestricted (`None`).

`load_saved` accepts an optional non-negative integer byte limit. When set, it checks the size of
the open regular file and rejects a short read or an extra byte. The computer overview and the
offline command use a 512 MiB limit per input. Folder matching treats each recorded child name
as one component. A literal backslash in a POSIX name stays part of the name on Windows too.

`load_saved` and `history.load_history` set `SavedScan.source` to an `export.ReportInput`
with the local file's resolved name and the identity of the file they opened. This field
does not affect equality or appear in the saved JSON. `scan_overview.import_scan` exposes
the same information in `ImportedScan.source`. It passes the original `os.stat_result` to
`load_saved` as `expected` so a file replaced between selection and opening raises
`SavedScanError` before parsing.

Both readers reuse indexed parent keys to mark uncertain totals. During this step
`load_saved` raises `ComparisonCancelledError` on cancellation and `load_history` raises
`HistoryCancelledError`. The scan keeps no reference to the cancellation event. You can
still construct `SavedFolder(path, size, depth)` directly. When no matching parent key
was recorded, the comparison derives the parent from the actual key.

Use `export.ReportTarget.checked(path, sources)` for a report that must preserve its inputs.
This checks the destination immediately and keeps the sources for a second check just before
the writer replaces the file. Pass the returned object directly to the writer. Converting
it to a string or a `Path` loses the source information.

```python
from je_file_tree.core.compare import iter_saved_changes, load_saved
from je_file_tree.core.export import ReportTarget, export_changes_csv

before = load_saved("before.json")
after = load_saved("after.json")
sources = (scan.source for scan in (before, after) if scan.source is not None)
target = ReportTarget.checked("changes.csv", sources)
export_changes_csv(iter_saved_changes(before, after), target)
```

The same checked target works with `live_compare.export_comparison(rows, target)`,
`remote_scan.RemoteResult.save(target)`, `search_export.export_matches(result, target, cancel)`
and `media_flags.export_media(entries, target, *, cancel=None)`. Each accepts a string
or an `os.PathLike[str]`. Only a `ReportTarget` carries the inputs to the final check.

For a full search CSV, pass `capture=True` to `search` and keep the tree stable until
`export_matches` returns. The [example](#example) previews one match and exports both.
The CSV records each entry's size in `size_bytes`. If a matching ancestor already
contributes that size to the total, the entry's `counted_bytes` is zero.
A missing capture, inconsistent row count or changed total raises `ValueError`.
Cancellation raises `InterruptedError` before publication and leaves any previous
file in place.

`export.check_report_target(path, sources)` performs one check. It raises `ValueError`
for an input filename, an alias of the same file, a link or a special file.
`ReportTarget.checked` and `export.check_publication` report those rejections as
`export.ReportTargetError`, a subclass of `ValueError`. An operating system error
during these checks remains an `OSError` unless you supplied a custom `message`.
In that case the check raises `ReportTargetError` with your message and chains
the original error. A scan created in memory can have `source=None`. The check
never opens paths recorded in the folder tree.
The final check and the operating system's replacement are separate calls. Other programs
can still change the destination between them.

When implementing another writer, call `export.check_publication(target)` before
replacing the destination. It checks a `ReportTarget` and leaves ordinary paths alone.
For binary data, `export.write_bytes(target, data, *, cancel=None, cancelled=InterruptedError)`
already handles the temporary file, final check and replacement. Set `cancel` to a
`threading.Event` and pass an exception class as `cancelled` if your caller needs its own
cancellation signal.

`scan_overview.overview` counts distinct paths within the common depth as it ranks them
by the largest known size across scans. It checks for duplicates in the loaded scans
and keeps the spelling of the first visible occurrence. It builds per-scan sizes and
unknown columns only for the top `limit` paths (1,000 by default). Cancelling returns
`None`. Run `python -m tools.measure_comparison --overview` to check the rows against
a full sort and measure peak Python allocations after loading.

Pass a `threading.Event` as `cancel` to `load_saved`, `scan_overview.import_scan` or a live
`compare`. Setting the event stops work at the next checkpoint and raises
`compare.ComparisonCancelledError`. Cancellable reads use regular files and check between
1 MiB blocks and after each decoded JSON object. A long string or the final sort can still
delay cancellation. Callers receive no partial index or change list.

`load_saved` drops unused export statistics while decoding each folder. The index retains
the logical size and the coverage data needed for comparison. The input file remains intact.
If the standard decoder reaches its recursion limit, the reader retries on the same text.
It checks for cancellation as it enters and leaves containers. The retry accepts at most
16,386 open JSON containers. A regular export uses two for the document and root and
two per level below the root, allowing 8,192 levels. Extra nested metadata counts too.
The retry also limits the expanded path and lookup strings to an estimated 512 MiB per
index, including pending folders. Equal strings share storage. This is separate from
`max_bytes` and does not cap total process memory. Exceeding either limit raises
`SavedScanError`.

Run `python -m tools.measure_comparison --load` to create a temporary export and import it
twice. The first pass measures process CPU time. The second measures peak Python allocations.
The tool checks both results against the original folder sizes.

`iter_changes` and `iter_saved_changes` take the same arguments as `compare` and `compare_saved`
respectively. They yield unsorted `FolderChange` objects as the walk proceeds. Keep both inputs
stable until the iterator finishes. Validation runs during iteration. Either walk can raise
`ComparisonCancelledError` after it has yielded some rows. Discard those rows if a complete
report is required.

After any breakdown subtotals are ready, `iter_saved_changes` checks the newer
scan for added and resized folders. Each matching key accounts for one folder in
the older scan, even if its size is unchanged. If any older keys remain, the
iterator looks for removals in the older scan's order. It stops when it has
accounted for every older key or exhausted the visible folders. A depth limit
can hide keys in both scans.

`compare_saved` takes two `SavedScan` objects in chronological order. It reads no source paths.
Every returned `FolderChange.node` is `None`. Use `.before` and `.after` to tell missing folders
apart from empty ones. The result lists the largest increase first and the largest decrease last.
The optional depth can narrow the comparison. The function raises `SavedScanError` for incomplete
inputs or a single folder paired with a combined scan. Set `partial=True` when exporting a scan with
omissions, including ones below the export depth. Recorded folder errors and the history flag
also mark a loaded scan as incomplete.

Set `breakdown=True` on `compare`, `compare_saved` or their iterators to count each byte once.
Each size excludes the immediate child folders listed within the comparison depth. At the
last visible level the size includes the whole subtree. A directory can have zero bytes of
its own and still have children. The sum of all unfiltered changes equals
`after.size - before.size`, including when growth and shrinkage cancel out at the root.
The breakdown rejects a missing parent or child totals greater than their parent's size.
It uses an extra subtotal for each visible parent with visible children in either scan.
These subtotals reuse the same parent keys as the folder index.
The default comparison keeps inclusive folder sizes and needs no subtotal pass.
On a live tree the walk subtracts visible folders while scheduling their visits. The sum
of deltas is meaningful for a complete pair. Partial live comparisons omit uncertain rows.

`growth.check_growth` takes a baseline `SavedScan` and a later `SavedScan` or live `Node`.
Use `GrowthRule("", 1 << 30)` for a 1 GiB limit on the whole tree and
`GrowthRule("dist/assets", 0)` for no growth below a relative path. Each rule uses
the inclusive size at the actual recorded depth, independently of the comparison display.
Combined roots accept the empty path only. If only one side contains a folder and both
scans cover its path, a missing side contributes zero to the change but keeps a `None`
size. Two missing sides give `reason="missing"`. Other reasons identify which side was
incomplete, interrupted or too shallow. A live rule blocked by a link or a file reports
`after_linked` or `after_not_folder`. A saved tree only records folders and cannot identify
such replacements. Cancellation raises `ComparisonCancelledError`.

Pass the resulting sequence to `growth.summarize_growth`. The `checked` count includes
every rule, so `exceeded + unknown + within == checked`. The largest measured excess
is `max_over_by`. It is zero if every known result is within its limit, and `None`
if no result is known. A cancelled summary raises `ComparisonCancelledError`.

Use `size_input.binary_size("1.5MiB")` to parse the same limit as the CLI and the
comparison dialog. The result is an integer byte count (1,572,864 in this case).
Negative sizes, fractions of a byte and values above `2**63 - 1` raise `ValueError`.

`growth_input.parse_limits("1GiB\ndist=200MiB")` produces a whole-scan rule and a
folder rule. Each parsed rule records its one-based `.line`, counting blank lines.
This source location does not affect equality, hashing or the exported measurements.
The last `=` separates the path and the limit. Use LF, CRLF or CR line endings.
The parser accepts one initial BOM and rejects Unicode line and paragraph separators.
It splits groups of lines on demand and honours cancellation even in blank sections.
One long rule stays intact across group boundaries. Blank lines count toward the
location in `GrowthInputError` but contribute no rules.
Pass existing rules to detect repeated scopes across files. Only new rules are
returned. Empty input clears limits in the dialog. The CLI rejects an empty file.
`read_limits` checks the optional resolved input directory and an 8 MiB file limit.
An unsuitable or replaced input raises `GrowthFileError`, a subclass of `OSError`.
Use its returned `ReportInput` alongside the scan sources for all report targets.

Build a `ChangePage` with two `ScanStamp.snapshot(saved)` values, or use
`ScanStamp(root.path, None, root.size)` for a complete live scan. Use `size=None` for
an incomplete side. Supply the same filters, effective depth and counting method as
the ranked `ChangeReport`. The HTML includes the full matching count even when the
preview is empty or bounded. Get translated text with `je_file_tree.report_files.change_labels(language)`.
`write_change_page` accepts a checked `ReportTarget`, rechecks it at publication and
raises `ComparisonCancelledError` on an explicit stop.

When checks have more than one status, the page includes a group of radio buttons.
The selection affects which limits appear on screen and in print. The ranked changes
and summary counts stay the same. The file contains every check regardless of selection.

Set `shared=True` to omit scan roots, saved timestamps and the literal path filter.
Each folder in the preview gets a report-local number. A matching growth check uses
the same number according to `folder_key`. The whole-scan row keeps its translated
label. Numbers can change between reports. Sizes, limits, counts, coverage warnings
and growth results remain visible. The writer leaves `ChangePage` and its sources
untouched, so a second call can save a full report with a different target.

Pass either iterator to `core.change_report.collect_changes` to select a preview.
For example, to find the 20 largest increases on paths containing “Photos” in a saved pair,
use the following calls.

```python
from je_file_tree.core.change_report import ChangeFilter, collect_changes
from je_file_tree.core.compare import iter_saved_changes

filters = ChangeFilter(kind="growth", path_contains="Photos")
report = collect_changes(iter_saved_changes(before, after), limit=20, filters=filters)
```

To keep the input order, iterate over `filters.matching(rows)`. It yields the original
`FolderChange` objects as it reads them. It applies no ranking or limit. Pass a cancellation
event to both the producer and `matching` to stop either step with `ComparisonCancelledError`.

`growth` and `shrink` test the sign of the change. `added` and `removed` test for a missing
size, so a new empty directory matches `added`. `min_change` is an inclusive threshold in
bytes on the absolute change. `path_contains` matches literal text using Unicode case folding.
All filters apply before ranking. Equal magnitudes put increases first, then sort by path.
Without `csv`, the collector keeps only the leading matches. With `csv`, it sorts all
matches in memory and saves them in that order. Pass a `ReportTarget.checked(...)` result
as `csv` to keep both checks in effect.

For a cancellable report, pass the same event to the iterator and the collector. The
collector sorts batches of up to 8,192 matches and merges them while writing the CSV.
It keeps the first `limit` original changes in each batch as preview candidates. For
the remaining matches it stores the path and both sizes. Memory use still grows with
the number of matches. The collector checks for cancellation between batches and
during the write. If it detects a stop before replacing the destination, it raises
`ComparisonCancelledError` and leaves the previous file intact. A stop after
replacement leaves the export successful.
Run `python -m tools.measure_comparison --csv` to measure peak Python allocations
beyond the two loaded scans and check the full file and the preview against a single sort.

For a live `compare`, you can pass the coverage of the same unchanged tree. The comparison
skips unreliable totals, including the ancestors of unreadable folders. A missing row can
indicate an addition or removal only if the nearest recorded parent had a complete listing.
A failed entry at a former folder path keeps that folder and its descendants unknown
even when the latest scan could not identify the entry as a directory. Other recorded
siblings remain comparable. A comparison may reuse one missing branch's coverage
decision while visiting its descendants, in either direction.
Pass `interrupted=True` to `compare` or `iter_changes` for a scan that stopped early.
If no folder records where the scan stopped, the comparison returns no changes.
Set the `cancel` event to stop the comparison itself.
When a partial saved scan has a depth limit or lacks the locations of the gaps, the result
contains no confirmed changes. Both comparison functions reject a mismatch between single
and combined scans.

`export_changes_csv` writes an iterable of `FolderChange` objects in the given order. Each row
has `path`, `before_bytes`, `after_bytes` and signed `change_bytes`. The root has an empty path.
A missing size produces an empty cell. An empty folder has a numeric zero. Spreadsheet formula
protection applies to the path so that negative changes remain numbers.
Calling the CSV writer directly raises `InterruptedError` when it detects cancellation
and leaves the previous destination intact.

CSV is UTF-8 with a BOM and byte-valued size
columns; JSON is UTF-8. Formatting, whitespace and object field order are not an API contract.

## Project and tool inventories

`ProjectInventory(root, policy=None, partial=False, coverage=None, location_limit=0, *, as_of=..., review_limit=1000)`
with `.collect(query=..., limit=..., csv=..., locations_csv=..., cancel=...)`
can stream all matching projects and all contributing locations to separate UTF-8
CSV files while keeping just the ranked preview. Each file is published atomically.
`ProjectQuery.kinds` matches any selected kind, `path` searches the recorded path and
`min_size` is a logical byte floor. Valid kinds and orders are in `PROJECT_KINDS` and `PROJECT_ORDERS`.
Each `Project` records `git`, `generated` and `other` bytes. `generated_share` is the
fraction of known logical bytes, or zero for an empty folder. A nested project can
appear on its own row while its size already contributes to an outer project. Only
`included_in_totals` rows count towards `Projects.totals`, including those outside the preview.
Review counts use the current policy, protection and coverage. Stopped scans offer no review targets.
Each inventory captures a single timestamp for age tests at construction, including later
CSV traversals from the same preview. Supply `as_of` in Unix seconds to use a specific
reference time. Construct a new inventory to apply a later cutoff.

`ProjectQuery(order="reviewable")` ranks all matches by `reviewable.size` before `limit`.
`ReviewEntries.nodes` retains the largest `review_limit` eligible nodes (0–1,000), breaking ties by discovery
order. Its `count` and `size` include every eligible node. Set `review_limit=0` to skip
the node list while keeping the requested location previews, index and CSV details.
In the CLI, `--sort reviewable`
uses the same ranking. Each JSON row and the totals include `reviewable_count` and
`reviewable_bytes` regardless of whether location previews are enabled. The byte count
describes logical sizes. Actual space released depends on storage and the user's choices.

Set `location_limit` to 1–100 to populate `Project.locations` with the largest known
Git and generated paths by logical size. Ties retain discovery order. Each `ProjectLocation`
holds the original `node`, nearest detected project `owner`, `kind` (`generated`, `git` or
`git_pointer`), `reviewable` and `incomplete`. A pointer contributes only its own bytes.
`Project.location_count` and
`Project.reviewable.size` cover the whole project even if a location or review preview
is truncated. `ProjectTotals.review_size` counts the outermost matching scopes.
The CLI option `projects --locations N` adds the preview to JSON. The project CSV
includes `location_count` and `reviewable_bytes` on every row.

Use `projects --locations-csv FILE` or `scan --project-locations-csv FILE` to list each
Git or generated path once across all matching projects. `project_path` names the outermost
matching scope. `owner_path` names the innermost detected project, including a nested
project excluded by a filter. `share_of_project` is the fraction of the outer scope's logical
bytes. By default summing `size_bytes` yields `totals.git + totals.generated`. The number of rows
equals `totals.location_count` even when either preview is capped. Like the project CSV,
this file distinguishes entry coverage from scan coverage. Review status is informational.

`ProjectQuery(reviewable_only=True)` or `projects --reviewable-only` excludes projects with
no eligible paths. `locations`, `location_count` and the locations CSV cover only eligible
paths, so summing `size_bytes` now yields `totals.review_size`. The first eligible path can
appear in the preview even when larger ineligible paths filled the original preview.
Project sizes, Git bytes and generated bytes still describe the full matching scopes.
Use `ProjectQuery.accepts` for path, kind and size checks and `details` on the completed row
for the eligibility filter. A query with no matches has zero scopes.

For repeated queries over the same unchanged tree and policy, pass `build_index=True` to
`ProjectInventory.collect`. If `result.index` is available, its `collect(query=..., limit=..., cancel=...)`
method applies new filters and rankings to all recorded projects, even those outside the
original preview. The index includes the review decisions made at inventory time and
is discarded above 4,096 projects or 16,384 combined review and location references. Query the original
inventory again if `index` is `None`. Discard both objects after a rescan or policy change.

`dev_tools` groups a nested store with its outer store. Use
`ToolQuery(tools=(), path="", min_store_size=0, min_size=0).select(uses, cancel=...)`
on those recorded groups to query them again. `tools` holds tool keys. `path` matches a
literal, case-insensitive fragment of each store path. `min_store_size` is the inclusive
logical byte floor per location. `min_size` applies to the remaining total per tool.
The result retains the original nodes, with tool groups ranked by estimated disk usage.
Incomplete locations affect only their group. Check the original coverage for skipped
folders anywhere in the scan. Cancellation returns `None`. The CLI uses the same
sequence for `dev-tools --path-contains … --min-store-size … --min-size …`.

Use `summarise_tools(root, query=query, coverage=coverage)` for counts without individual paths.
It applies the same filters while walking the tree, skips nested stores and keeps one counter
per matching tool. The returned rows are immutable and retain no nodes. A filter on a path
requires a temporary full path only for eligible stores. Without a filter, the walk matches
folder names using a short suffix. With a detailed inventory already in hand,
`ToolSummary.from_uses(selected, detected=len(uses))` gives the same counters without another
walk. Pass the unfiltered inventory or summary to `InventoryPage.from_results`.

Use `inventory_csv.write_stores` to write one row per matching location. Each
`share_of_tool` is relative to that tool's filtered total. Both inventory CSVs distinguish row coverage (`complete`)
from whole-scan coverage (`scan_complete`). A supplied `coverage` must describe exactly the
unchanged tree being surveyed. The inventory functions return `None` on cancellation.
Within wide directories, coverage, project recognition and tool discovery check
cancellation between batches of `node.PACE_EVERY` entries. No interrupted inventory
replaces a previously exported CSV.

`projects --ci-summary` and `dev-tools --ci-summary` print a single `file-tree-cli/1`
object (`projects_summary` or `dev_tools_summary`) after requested exports finish.
They include scan coverage counts, `detected` before filtering, `count` after filtering
and `totals` for all matches. `projects_summary` always includes `reviewable_only` and
`totals.location_count`. On a partial scan, `known_bytes` describes the scan, `partial`
is true and `totals.complete` separately describes the matched scopes. If a scan with
partial results or the inventory traversal is interrupted, `detected`, `count` and
`totals` are null. With no result there may be no output. A read or export failure
reports `inventory_failed`. The terminal omits paths, names, filter text, saved times
and individual entries. CSV exports and the runner's own logs may contain paths.

`scan --ci-summary --inventories` adds `inventories` to the normal `scan_summary` or
live `comparison_summary` record. Its `projects` and `dev_tools` each contain `detected`,
`count` and `totals` as above, using the full current scan and the default or selected policy.
Change filters and display limits have no effect on either inventory. The two views
may overlap, for example when a project contains a tool cache. Use the scan's own
`logical_bytes` or the live comparison's `after_bytes` for the overall size.
`inventories.partial` applies to the current scan even when the earlier snapshot
was incomplete. A stopped scan with a partial record returns `inventories: null`.
Interrupting a later inventory traversal stops publication and returns 130.
An export failure retains `scan_failed` or `comparison_failed`, depending on the command.
Offline `compare` lacks the scanned file metadata needed for these inventories.

`scan --policy cleanup-policy.json` requires `--inventory-html`, `--projects-csv`,
`--project-locations-csv` or `--ci-summary --inventories`. The same validated policy governs
all review counts and sizes. It has no effect on scan exclusions, growth limits, recorded
sizes or tool detection. The console reads the selected regular UTF-8 JSON file once
before scanning (up to 256,000 bytes, optional BOM). Report targets must preserve the
original input file and any hard links to it.

### Project and tool usage without paths

`je_file_tree.core.inventory_page.prepare_inventory(root, policy=None, coverage=None,
stopped=False, cancel=None)` takes keyword options and returns an immutable `InventoryPage`.
Run it on a worker. When an unfiltered project and tool inventory already exists, use
`InventoryPage.from_results(projects, tools, coverage, stopped=False)` instead.
Counts cover all projects even with a bounded preview. Each outermost project contributes
once to the sizes. The tool view counts each outer store once and may overlap the project view.

Pass that page, `je_file_tree.report_files.inventory_labels(language)` and a target to
`write_inventory_page(page, labels, target, cancel=None)`. It returns 1 after publishing
one standalone HTML file. Both preparation and writing raise `ReportCancelledError` when
cancelled. Supply a `ReportTarget` when protecting active comparisons. Unknown tool keys
are rejected during collection and displayed names always come from the built-in catalogue.
The output includes counts, exact sizes, the unit base and tool names. It omits project names,
paths, commands, error text, timestamps and policy settings. A stopped scan can produce a
partial report with known sizes and no review estimate. Set `stopped=True` for that case.

## Windows paths during scans and reads

Pass an ordinary folder path to `scan` or `scan_roots`. The native reader and Python listings use
`core.scan_paths.read_path` for long, absolute drive and UNC names. It counts UTF-16 units and
reserves room for a directory search. It leaves existing device prefixes, relative names and
non-Windows paths alone. A long child may cross the limit before its parent, so prepare each
path passed to the OS, including the no-follow metadata query.

Keep `Node.path` and watch events in the recorded form. Progress, exclusions, reports and
snapshot comparisons must agree on the spelling. Verified reads, duplicate detection, live
comparison and media cache checks still validate the recorded identity. This helper supplies no
permission for a file operation. Windows may impose other limits on individual name components.

## Several folders at once

`je_file_tree.core.multi_scan.scan_roots(paths, *, options=None, progress=None, cancel=None,
on_root=None, pause=None)` accepts a bounded sequence of 1–256 explicit roots and returns ScanResult.
It uses joined normal crawlers sequentially, collapses duplicate/overlapping ordinary paths and
keeps explicitly selected native mount scopes independent. Its virtual root has name="", path=None,
no snapshot and absolute-named physical children. Ordinary Node.path values remain strings. This
root is display/accounting scope only and is refused by source mutation revalidation.
Failed roots remain error children; cancellation raises ScanCancelledError with active/previous/
pending roots. Global hard-link accounting runs once across all captured roots when requested.
CapacityLedger.status="multiple_roots" has no OS total/used/free/remainder but preserves observed
allocation and coverage. JSON adds virtual:true only at the pathless root; load_saved validates the
marker/name and returns SavedScan.root=None. CSV/report root paths are blank. ScanHistory.save
rejects this root before creating history storage; save physical roots individually.

CLI `scan ROOT --also ROOT` accepts repeatable additional roots and uses the same bounded API.
Single-root scan records retain the actual `root`; every scan record adds an actual `roots` list.
Combined records use `root: null`, capacity status `multiple_roots` and null OS capacity fields;
missing/incomplete roots still produce exit 1. Atomic folder/file/JSON exports and saved comparison
support the virtual tree. GUI workers capture root tuples, preserve joined cancellation/close,
rescan those sources and save only individual physical roots with captured snapshots to history.
Combined GUI results are read-only; translated virtual display labels never become OS paths.

## Following changes

`change_watch.watch(root, on_change, cancel, *, ready=None)` is a blocking, joinable metadata feed
for complete physical Windows/Linux scan roots. Run it on a worker; callbacks run there too.
`ChangeBatch.folders` contains captured folder paths, never untrusted event targets; `full=True`
requires a new full scan after overflow, cursor loss or uncertainty. `captured_scope` refuses
virtual/incomplete roots and bounds scopes at one million folders and 65,536 shared inodes.
Windows reads an existing NTFS USN journal without creating/deleting one; unavailable journals
fall back to one recursive ReadDirectoryChangesW handle. Partial roots with captured shared files
require readable USN, because recursive directory notifications cannot cover outside aliases.
Linux uses one inotify descriptor, anchored folder watches and captured shared-inode watches;
kernel resource limits are visible failures. macOS uses one FSEvents stream on the scanned
folder (`mac_watch.parse_fsevents` maps its directory events, `MustScanSubDirs` to `trees`, dropped or
wrapped events and root/mount changes to a full scan); partial roots with shared files are refused.
Unsupported/corrupt records raise OSError/ValueError.
Cancellation closes native resources; Windows cancels and joins outstanding kernel I/O before
releasing its buffers. Setup/rearm races remain observational, and notifications confer no source
operation authority. This core API remains independent of the GUI.

## Photos and archives

The non-core `je_file_tree.photo_reader.find_similar_photos(root, *, min_size=1048576, distance=4,
cancel=None, variants=False, bursts=False, progress=None)` uses [Pillow image decoding](https://pillow.readthedocs.io/en/stable/reference/Image.html)
on guarded recorded sources. `SimilarPhotoResult` has `.groups`, `.files_read`, `.skipped`, `.distance`,
`.thumbnails` (Node-to-PNG bytes) and `.limited`. Successful signatures cap at 100,000, each source at
128 MiB/40 million pixels, thumbnails at 1,000; unsupported/changed/cloud/link/oversize images are
skipped, and cancellation waits through the current decoder call. These are heuristic review hints;
they cannot be supplied to exact duplicate keeper/savings/rehash decisions. Thumbnails stay in memory.

Archive adapters outside the core use [py7zr's metadata list API](https://py7zr.readthedocs.io/en/latest/api.html)
and [rarfile's header inventory API](https://rarfile.readthedocs.io/api.html). They never call extraction
or test member CRCs. `MetadataReader` limits cumulative physical reads to 32 MiB; inventories cap
100,000 entries, 1,024-character names and 128 levels. These are inventory limits, not a guarantee of
decoder peak memory or header validity; cancellation waits through the decoder's current call.
Virtual entries must never authorize filesystem actions or be inserted into real scan children.

## Moving, renaming and copying

`namespace_moves.prepare_namespace(root, nodes, *, directory=None, pattern=None, collision="skip",
cancel=None)` returns a frozen `NamespacePlan` or None on cancellation. Choose exactly one existing
move directory or rename pattern; raw selections are bounded to 1,000 and collapse to outermost rows.
Only `{name}`, `{stem}`, `{ext}`, `{n}` are literal tokens; destination names cannot escape their
directory. `collision="rename"` previews available numbered suffixes, never chooses new names during
execution. `NamespaceItem.reason` is empty only for eligible rows; all other rows remain reviewable.
`execute_namespace(plan, *, cancel=None, progress=None)` requires explicit user approval of the plan.
It revalidates full source coverage, refuses protected/unavailable/special/link/incomplete/changed
sources and protected/descendant/colliding/cross-volume targets, and anchors captured parent identities.
Native exclusive rename has no overwrite/copy fallback. Results expose moved/skipped/failed rows,
canceled and both affected parent paths, including failures for conservative refresh. Stop between
entries retains completed moves. Verified post-rename receipts update only trusted inode expectations
for later hard-link names, never Node snapshots. A changed receipt attempts exclusive rollback; failure
reports the retained destination path for manual inspection. Native failures preserve sources;
concurrent filesystem mutation is not transactional. Native macOS remains unverified.
POSIX semantics: [Linux exclusive rename](https://www.man7.org/linux/man-pages/man2/rename.2.html),
[Apple rename flags/signature](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/stdio.h).
Windows behavior: [os.rename](https://docs.python.org/3/library/os.html#os.rename).

`verified_copy.prepare_copy(root, nodes, directory, *, collision="skip", cancel=None)` returns a
frozen NamespacePlan or None on cancellation. Ordinary folders only; raw selections are bounded to
1,000, outermost pairs retain eligibility reasons and literal reviewed destinations. Protected
ordinary sources may be read, but their later Trash approval remains the existing protected flow.
Linked/special/cloud/reparse/incomplete/changed/mounted sources and protected/descendant/colliding
destinations are refused. Explicit suffix choices never change during execution.
`copy_folders(plan, *, cancel=None, progress=None)` exclusively creates folders/files and compares full
child topology, counts, lengths and every main file/Windows ADS smaller than 64 MiB via SHA-256.
At/above the threshold, contents are length-only. Empty folders remain; hard-link names become separate
copies. Native Windows CopyFileExW preserves file metadata/ADS and PROGRESS_STOP retains partial data.
Failed/unsupported ADS enumeration prevents verification; directory streams are unsupported.
POSIX xattrs copy/compare strictly. Native macOS fcopyfile copies metadata/resource forks; native attrs
below 64 MiB compare values, larger values compare length only, with a 64 KiB attribute-name inventory.
Windows directory security inherits the destination; POSIX setuid/setgid/sticky bits are omitted.
Parent descriptors/Windows handles and path/descriptor snapshots reject links/replacements. Checked
Linux descriptor mount IDs reject same-device destination binds; other POSIX same-device validation
remains unknown. Failure stops the batch and preserves every original; partial paths remain visible.
`CopyResult` exposes verified CopyProofs, skipped/failed rows, partial paths and canceled.
`verify_copy(proof, *, cancel=None)` rechecks source coverage, captured destination root/volume and all
comparisons. Proofs are observations, never deletion permission or future-stability guarantees: repeat
verification immediately before the existing separately approved MainWindow.move_to_trash worker.
The copy functions never Trash/delete/redirect originals. Concurrent mutation remains nontransactional;
native macOS same-volume copy metadata is verified on owned CI fixtures; cross-volume and later
Trash/redirect remain unverified. The GUI routes separate original Trash approval through MainWindow.
Native references: [Windows CopyFileExW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-copyfileexw),
[Apple fcopyfile](https://github.com/apple-oss-distributions/copyfile/blob/main/copyfile.3).

`copy_approval.CopyApproval(proofs, redirect=False)` freezes proofs selected for separate Trash
approval. `matches(root, nodes)` refuses unrelated trees, duplicate proofs and changed source paths.
`redirect_copy(proof)` is only for a successful approved Trash after immediate copy re-verification.
It anchors source parents/copied destination and captured volume, then exclusively creates a native
Windows junction or POSIX descriptor-relative symlink at the vacated original path. No overwrite
or deletion fallback exists; native junction failure may leave an empty original-path directory.
The caller retains successful Trash receipts and reports redirect errors separately; never claim
an original was preserved after an already successful Trash. MoveResult.copy_errors holds
source, copied destination, verify/redirect phase and literal error details.

`operations.summarise_moves(result)` returns immutable `MoveSummary` counts, logical moved bytes,
refusal-reason frequencies and auxiliary-error counts from captured data without opening paths or
walking descendants. `MoveResult.summary` is additive and defaults to `None`; GUI operation workers
populate it before delivery. It contains no source-operation authority and makes no free-space claim.

`operations.validate_tree(root, cancel=...)` compares no-follow snapshots and complete directory names
for an ordinary physical captured root, returning a refusal key or None. It belongs on a worker and
does not authorize mutations or replace `revalidate` immediately before each selected source move.

## Recycle Bin and Trash

`core.windows_trash.recycle_reason(node, cancel=None)` returns an additional Windows Trash veto
or None on other platforms/passing observations. Only a current fixed drive-letter NTFS scope,
volume GUID, typed current-user MaxCapacity/NukeOnDelete and non-disabling user/machine policy
qualify for further checks. Missing/unsupported preferences, incomplete source sizes or native
bin metadata are refused. Named source bytes plus existing native bin logical bytes and 1 MiB
headroom must fit the observed preference. Volume/preferences are freshly checked twice. These
are conservative refusal observations, never authoritative effective quota or retention guarantees;
concurrent OS policy/bin changes are not transactionally locked. Nothing changes registry settings.
`move_batch(..., before_move=None)` adds an optional Node veto after source validation, then
rechecks source/ancestor identity and cancellation. It never replaces normal source approval.
TrashWorker supplies this gate for ordinary, duplicate and copy-then-Trash source moves; refused
rows remain attached, are audited as skipped and receive normal parent refresh/translated reasons.
The private sparse diagnostic runs the actual production worker for each observed veto, verifies
durable skipped status and full source preservation, then independently probes raw Qt only on
its newly owned disposable payload. Native Windows 10.0.26100 / Qt 6.11.2 CI verified production
capacity vetoes at 64/96 MiB on both private 512 MiB formats: source snapshot/full SHA-256 preserved,
durable skipped receipts, and no Qt dispatch. All six sizes passed the guard on the private 2 GiB
volume. Separate raw-Qt diagnostics retain no-bin outcomes as unknown; preferences are not effective quota.

`bin_empty.prepare_bin_empty(root, *, cancel=None)` returns a frozen `BinEmptyPlan`, or `None` on
cancellation. Linux only: root must be a canonical mounted volume, scopes are derived current-user
freedesktop Trash directories, and `.usage.complete` is required. Linked/private-permission/owner/mount
failures and unrecognized/orphan receipts make approval incomplete. Inventories are capped at 100,000
entries, 128 levels and 64 KiB per receipt; logical payload bytes exclude directory/receipt allocation.
`empty_posix_bin(plan)` is a permanent-delete exception solely for these reviewed OS-bin scopes,
requiring the GUI's two questions naming exact files/info paths, bytes/items and irreversibility.
It rechecks the full plan, pins no-follow descriptors and validates current mount/ancestor identities;
original receipt paths and payload link targets are never followed. OS-bin containers remain.
`BinEmptyResult.removed` counts removed top-level payloads; `.failures` retains at most 20 errors.
Concurrent mutation can cause partial completion; no cancellation is offered after deletion starts.
This API does not authorize arbitrary source removal or report guaranteed recoverable bytes.

`finder_bin.prepare_finder_empty(provider, *, cancel=None)` is macOS-only and returns a frozen
`FinderEmptyPlan`, or `None` on cancellation. `provider()` must return every native mounted root
without omitted/unavailable scopes; the GUI uses `QStorageInfo` and rejects such omissions/errors.
Recognized private current-uid home/volume Trash is surveyed without payload reads, physical scopes
deduplicated and metadata bounded globally to 100k entries/128 levels. Incomplete scopes disable
approval. The unelevated process uid must match `SCDynamicStoreCopyConsoleUser`, never root or another
switched user; pwd supplies the account home, independent of HOME. Unknown identity disables approval.
`empty_finder_bin(plan, provider)` requires two explicit Finder-wide questions listing all
current-user scopes, mounted roots, logical bytes/items and permanent consequences. It rechecks the
whole plan, calls only fixed Finder osascript without path arguments/direct deletion, and surveys
remaining contents. Changed plans, OS/automation errors and remaining/inaccessible data raise visible
errors. Active execution is awaited; Finder can remove new arrivals and may continue after an error.
Returned `TrashUsage` is a fresh logical observation, never guaranteed recovery. Native macOS remains
unverified; POSIX fixture and mocked command checks establish only portable approval/control behavior.

## Undoing a move to the Trash or Recycle Bin

`trash_restore.capture_origin(path, snapshot)` checks an existing scanned entry against its recorded
stable snapshot and captures no-follow parent identities **before** the OS Trash call. After successful
Trash, `prepare_restore(origin, trashed, volume, *, cancel=None)` requires its actual current-user
private recognized freedesktop files/info destination on the mounted Linux volume. No other bin
payload is enumerated. Top-level identity/size/mtime/type/attributes/link count must match the original;
only the OS move's ctime change is allowed. Entire payload/receipt observations are bounded to 100k
entries/128 levels. `receipt_destination(contents, *, topdir=None)` strictly decodes Path/DeletionDate,
refusing malformed escapes/NUL/dot traversal/duplicates/missing dates/oversized metadata; relative
paths require a mounted topdir and home-Trash paths remain absolute. Parsed paths never grant action
authority; they must exactly match the captured original.

`restore(plan, *, cancel=None)` is an explicit caller-approved native exclusive same-volume restore,
with no copy/overwrite/deletion fallback. Current uid, recognized scope, original/files/info identities,
mount IDs, exact receipt and every no-follow payload snapshot are rechecked. Occupied/arriving original
paths are refused. Unexpected post-rename observations attempt exclusive rollback; errors identify
actual original/Trash locations. RestoreResult exposes restored, source, trashed, error and
receipt_retained. Only a successful restoration permits removal of its unchanged recognized receipt;
cleanup failure is restored=True with an error and retained metadata. Cancellation stops before native
rename; native rename/rollback/receipt cleanup is joined rather than interrupted. Concurrency remains
observational. The GUI wraps these captured plans in an expiring explicit offer.
Specification: [freedesktop Trash](https://specifications.freedesktop.org/trash/1.0/).

Cancellation before native restoration returns restored=False, receipt_retained=True and a nonempty
error detail, including exceptions without a message.

`windows_restore.prepare_windows_restore(origin, *, actual=None, cancel=None)` captures a frozen
WindowsRestorePlan using only the current-user Recycle Bin Shell namespace. The native original-name
and deleted-from properties and payload identity must exactly match TrashOrigin. An actual Qt
receipt restricts lookup; without one, the bounded 100k-item enumeration must yield a unique match.
Payload snapshots are complete and bounded to 100k entries/128 levels; parent anchors, ordinary
nonlinked/noncloud types and a bounded actual `$I` receipt snapshot are required. Receipt contents
are never parsed into action authority.

`restore_windows(plan, *, window=0, cancel=None)` rechecks all observations and vacant original path,
then invokes only the matched Shell item's canonical `undelete` in an owned STA. Interfaces,
strings and context-menu resources are released on every exit. The native call requests synchronous
execution; a bounded 15s observation verifies actual identity/location and receipt cleanup. Receipt
waiting does not repeatedly traverse a restored payload. Native collision/error dialogs are left to
the user; no answer or suppression is automated. Return fields use RestoreResult: observed restored
payloads remain restored=True even if receipt cleanup or payload verification reports an error.
Unconfirmed returns explicitly warn that native work may still be active. No manual Windows payload
rename, receipt deletion, overwrite, copy or rollback fallback exists. Native validation of a freshly
owned CJK folder confirmed identity, hash and empty-directory preservation; this Shell retained its
receipt, truthfully reported with an error. Portable tests cover delayed cleanup and retained-receipt
timeouts, collisions, changed observations, cancellation and native resource lifetimes.

Reference: [canonical Shell restore](https://devblogs.microsoft.com/oldnewthing/20110901-00/?p=9753),
[invocation flags](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/ns-shobjidl_core-cminvokecommandinfo).

Operation-journal status `restored` is additive to `approved`, `moved`, `skipped`, `failed`; an explicit
inverse operation has new id/batch/reason `undo` and leaves original Trash records unchanged. Failed
inverse approval writes prevent restoration; failed outcome writes preserve observed success and
cancel remaining entries. An approved-only inverse remains unknown after interruption. Recorded
history is metadata, never authority to restore an arbitrary path. Occupied original-path redirects
are refused without unlinking them; successful copies remain intact.

## Replacing duplicates with hard links

`duplicate_links.prepare_links(root, groups, *, cancel=None)` returns a frozen LinkPlan of at most
1,000 exact extra-copy rows, or None on cancellation. Each DuplicateGroup needs an explicit kept
member, digest and handle proofs. Protected/changed/unknown/special/linked/cloud/already hard-linked
members refuse the whole decision; other-device or same-device Linux mount-boundary extras remain
refused rows. Repeated members across decisions are rejected. Groups/proof maps and paths/snapshots
are copied before future checks; original inputs remain untouched. Preview reads metadata only.

`verify_link_pair(plan, pair, *, cancel=None)` checks membership, exact frozen paths, current scan
containment, every scan/handle/parent/device/mount observation and then compares complete main data
with SHA-256 and the recorded BLAKE2 duplicate digest. Every Windows named data stream is fully
hashed, irrespective of length; names/lengths are checked before/after. POSIX attributes must exactly
match, including native macOS resource forks below 64 MiB; aggregate native attribute payload is
capped at 64 MiB before allocation. Larger native attributes are refused, not
accepted from length alone. LinkVerification exposes pair, digest and bytes_read (both payloads and
Windows ADS). Unknown/unavailable/changed metadata, content mismatches and cancellation raise
OSError/ValueError while leaving payloads untouched. This is read-only evidence, never authorization
for later replacement/deletion/linking; a mutation executor must recheck at its operation boundary.
Native macOS owned CI verified complete resource-fork/xattr hashes and ordinary core linking;
protected GUI approval remains unverified.

`duplicate_link_ops.execute_links(plan, *, cancel=None, progress=None, completed=None)` executes only an explicitly
reviewed plan while the caller keeps its scan tree stable. It fully rechecks each original group and
each pair before linking; subsequent extras accept only the keeper's observed own link-count/ctime
changes. Same-volume native hard links and native exclusive renames retain the old extra under a
unique sibling backup and publish without overwriting arrivals. Complete main data, every Windows
ADS and supported attribute payload are compared again before retiring only that captured backup.
Windows retirement uses an identity-checked DELETE handle and FileDispositionInfo (one BOOLEAN),
with DELETE-sharing ADS readers; POSIX uses the anchored parent descriptor. There is no copy,
overwrite, directory-removal or arbitrary original-path deletion fallback. These native contracts
follow [SetFileInformationByHandle](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-setfileinformationbyhandle)
and [FILE_DISPOSITION_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_disposition_info).

LinkResult exposes outcomes, affected keeper/extra parents and canceled. LinkOutcome exposes pair,
linked, error and retained paths. A published alias remains linked=True on later verification or
retirement failure. Cancellation stops unstarted work; rollback is exclusive, and collisions preserve
arrivals and report actual retained backup/temporary paths. Cleanup refuses a temporary alias that
could be the last name. An error stops remaining extras in its group. Old copies are not kept in
Trash; edits and metadata/security changes through one linked name affect every name. Callers must
obtain explicit approval and refresh affected scan observations; no freed-space amount is guaranteed.
Concurrency remains observational. Native owned Windows fixtures verified multiple aliases, full
ADS retirement, cancellation, rollback, arrivals and partial publication. The optional completed
callback observes every stored outcome before the next row; callbacks should not raise and may set
cancel after an audit write failure. Unsupported native link APIs are explicit refusals.

## Virtual disks

`virtual_disks.find_virtual_disks(root, *, registrations=None, partial=False, cancel=None)` returns
VirtualDisks(rows, count, issues, incomplete), or None on cancellation. It walks recorded folders
iteratively with per-folder pacing; extension candidates include VHD/VHDX/VMDK/VDI/QCOW2. It keeps a
heap of at most 1,000 largest backing-file rows, while counting all discovered entries and recording
unknown rows, omissions/provider errors and incomplete scan coverage. Registrations may explicitly
override provider discovery with at most 1,000 DiskRegistration entries. Exact normalized paths merge
provider labels into scan rows without copying/modifying the scan tree. Scanned observations remain
recorded estimates; outside provider paths use final-file no-follow metadata and guarded Windows
allocation queries. Missing/linked/cloud/changed external entries remain visible with unknown sizes.

VirtualDisk exposes path, kind, source, name, node (None outside the scan), size, allocated, snapshot,
issue, distro, guest_used and virtual_size. The last two remain None: file length/provider allocation
never proves used guest bytes or virtual capacity. Discovery opens no disk headers/guest payload,
starts no command/VM, and grants no compaction authority. Provider labels do not prove format,
ownership or stopped state; future operations must independently recheck every native observation.
`virtual_disk_sources.registered_disks(*, cancel=None)` returns DiskRegistrations(rows, issues), or
None on cancellation. It reads at most 256 HKCU WSL registrations, requires a known WSL2 version,
literal name/absolute BasePath/literal VHDX basename, and preserves registry failures/omissions.
It adds only existing inferred default Docker disk paths; custom paths require scanning their folder.
Non-Windows supplies no implicit provider paths. These locations follow Microsoft's
[WSL disk-location guidance](https://learn.microsoft.com/en-us/windows/wsl/disk-space)
and Docker's [default WSL storage location](https://docs.docker.com/desktop/features/wsl/).

`virtual_disk_info.inspect_virtual_disk(disk, *, cancel=None)` explicitly queries native Windows
VHD/VHDX header observations separately from automatic discovery. It requires a captured ordinary
record without an issue, anchors every nonlinked parent, pins the backing file against rename/delete
and checks the complete snapshot before opening a native header. System32-only virtdisk.dll uses
OpenVirtualDisk Version2 GetInfoOnly/ReadOnly, access NONE and NO_PARENTS, never write/attach/detach
permissions or a fallback. Fixed ABI sizes/offsets are tested independently. Every successful native
handle closes on success/failure/cancellation. Query sizes/version, Microsoft vendor/device, subtype,
loaded BOOL and nonzero capacity must be valid; final snapshot/cancellation checks prevent stale replies.
It returns frozen VirtualDiskInfo(disk, parents, virtual_size, physical_size, subtype, loaded, identifier),
with dynamic true only for subtype 3 (2 fixed, 4 differencing). A zero identifier becomes None.
Physical bytes describe the provider, not guest usage or guaranteed reclaimable allocation. Inspection
permits fixed/differencing/loaded observations but grants no operation approval or stopped-machine
proof. It launches no guest, command or elevation and never attaches a disk. Fresh owned fixed/dynamic
VHD/VHDX tests passed natively on Windows without elevation, exact UUIDs and complete unchanged hashes.
The native structures and flags follow the [Windows SDK header](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/virtdisk.h)
and [read-only open parameters](https://learn.microsoft.com/en-us/windows/win32/api/virtdisk/ns-virtdisk-open_virtual_disk_parameters).

`execute_compaction(plan, *, machine_stopped, cancel=None)` requires literal True after explicit
default-No review and durable approval audit by the caller. It rechecks captured nonlinked parent
identities, complete backing snapshot, runtime and read-only native observations before writable
Version2 access NONE/NO_PARENTS opening. Parent timestamps may change with unrelated sibling
arrivals; identities remain anchored. The same writable handle freshly verifies native format,
exact UUID, dynamic subtype, detachment and capacity, then invokes synchronous CompactVirtualDisk
with flags 0/Version1 reserved 0. No shell, arbitrary program, UAC, attachment, shutdown or fallback.
The caller joins active calls. Returns CompactionOutcome(attempted, compacted, before, after, error):
native success remains true even after a failed later observation; unknown allocation remains None.
A writable open may repair metadata before later failure; every attempted outcome needs a rescan.
Zero-block compaction may reclaim nothing. Allocation observations do not measure guest usage or
guarantee free-space recovery. Native fresh blank VHDX execution proved zero-saving success, exact
UUID/dynamic capacity/detachment and unchanged identity; unrelated sibling arrivals were preserved.
The owned fixture's runtime was isolated from unrelated host guests; this does not prove privileged
populated-disk compaction or replace runtime refusal tests.

Read-only virtual-disk provider matching normalizes extended Windows UNC and drive forms to the
corresponding ordinary path, preserving the original captured row/node/snapshot. Volume-GUID
and other device prefixes remain explicit. This lexical match never grants mutation authority;
actual UNC allocation, permission and disconnect behavior remains unverified without a share.

## Schedules and recurring proposals

`background.MonitorConfig(enabled=False, threshold=10, interval_hours=24, roots=())` validates
up to 32 explicitly chosen absolute roots, a 1–50% threshold and 1–720-hour schedule. Its other fields hold
each schedule's conditions, name, clean-up policy, priority and report template. `dumps` /
`load_config` use strict bounded versioned JSON; duplicate/unknown keys, paths and invalid options
fail closed. `schedule_id` fingerprints roots/interval independently of the warning threshold.
`claim_scan(config, root, now)` prepares a ScanAttempt before dispatch; callers must persist and
serialize it first. Key the attempts map by each `ScanAttempt.key` canonical metadata path.
`due_roots(config, attempts, now)` returns each due selected root once, including after missed periods,
without replaying a backlog. Claimed/failed/canceled attempts suppress repeated
same-period work; clock rollback postpones dispatch, and changed schedules invalidate old receipts.
`SpaceWarnings.observe(rows, threshold=10)` consumes at most 256 validated CapacityObservation rows
and returns informational below-threshold crossings. Unknown capacity never means zero or resets a
low-space latch; actual recovery permits a new crossing warning. Invalid batches leave latches intact.
These core APIs perform no scans, notification dispatch, startup installation or source mutation;
the separate GUI service supplies scans/notifications. Opt-in removable autostart remains #38.

`background.dump_attempts` / `load_attempts` strictly serialize at most 32 scalar claim receipts,
bounded at 128 KiB. Unknown action fields and duplicate normalized roots are refused. Timestamp
validation rejects non-finite/oversized values without overflowing display or schedule arithmetic.

`gui.autostart.registration()` reads native registration without creating metadata; `set_enabled(bool)`
applies only an explicit dialog choice. Windows uses one fixed HKCU Run value and a separate strict
durable ownership receipt before publication. POSIX uses descriptor-anchored no-follow private user
directories, canonical desktop/plist metadata and exclusive link publication; changed/foreign/linked/
shared entries are refused. Removal rechecks the captured content/identity; concurrency is observational.
Absolute literal launcher arguments avoid shell/working-directory dependency. Moving an installed
program requires explicit removal before registering a different program. Registration affects future
logins; no immediate launchctl/bootstrap, process launch or kill, KeepAlive, elevation or global startup
entry is used. Inspection reports metadata presence, not OS startup-policy approval or successful login.

`recurring.capture(root, policy, now, cancel=...)` records bounded Candidate rows, explicit five-field
coverage and an order-independent SHA-256 digest of every captured path/snapshot/size/error. It performs
no filesystem reads or mutations, adds no Node fields and checks cancellation/pacing on the worker.
Missing identities leave its signature unknown; the recorded root device/inode must also match before
historical comparisons can describe the same physical scope. Baselines contain at most 100 largest observed rows /
48 KiB; omitted paths still count and cannot prove absence. Strict `load_baseline` refuses unknown
fields, duplicate keys/paths, outside roots, invalid totals/dates/rules and action/approval fields.

`recurring.prepare(root, policy, ProposalContext, previous=..., saved=..., cancel=...)` derives new
candidate paths/rules and up to 100 largest logical folder growth rows only when both complete candidate
inventories and effective policy match the saved baseline's exact root/date. Legacy/partial/mismatched/
truncated histories keep comparison unknown. Rule fingerprints include built-in recognizers/details,
effective disabled/empty-folder settings and exclusions. No historical absence grants cleanup authority.
`proposal_status(proposal, root, policy, config, attempt, now, cancel=...)` rejects next-period expiry,
clock rollback, changed/disabled schedules, any replaced or non-complete receipt, changed rules,
incomplete/missing identity or changed captured descendants. None means current observations only.
`binding_status(proposal, policy, config, attempt, now)` performs the small settings/date/receipt part
without a tree walk; a caller still needs worker-side captured-tree validation and ordinary source review.

`ScanHistory.save(root, baseline=...)` optionally binds observations to the owned header's actual
root/size/date; their bytes share the existing cap and retention. `load_recurring(entry)` rejects a
changed entry or mismatched root/size/date/coverage. Existing `load_history` and export compatibility
remain unchanged; file-only errors now also flag incomplete history. ProposalCancelledError never
publishes a partial proposal. These APIs neither dispatch scans nor invoke source operations.

## Update check

`core.updates.check_due(last_attempt, now)` uses elapsed 24-hour intervals, treating malformed
stored values as no previous attempt and refusing invalid current times; backward clocks do not
accelerate checks. `newer_release(payload, current)` validates bounded UTF-8 PyPI project metadata,
refuses foreign/malformed projects and compares only FileTree stable x.y.z releases, ignoring
prereleases/local forms and yanked versions. `fetch_release(current, cancel)` makes one fixed
verified-TLS metadata request, refuses redirects/encoding changes and bounds response bytes/read
time. It returns a newer version or None; OSError/ValueError/HTTP protocol failures are observable.
No paths, file content, package downloads or installation are involved. Importing invokes no network.

## Native directory and mount readers

`core.windows_directory.directory_entries(path, expected, check=None)` streams checked
`WindowsEntry` metadata from FILE_ID_EXTD_DIR_INFO: native 128-bit file identity, name, sizes,
attributes/reparse tag and four nanosecond dates. `expected` is a captured directory `Snapshot`.
An ordinary scandir permission check precedes the metadata handle; reparse/cloud directories,
identity changes, invalid bounds, unsafe names and native failures refuse. Only the owned handle
is closed; consumers must anchor ancestors and consume/close the iterator on their worker.
Checks propagate before each batch/entry. This performs no raw access or privilege changes.
Directory allocation remains a separate native observation.

Windows ordinary scanning re-queries native os.DirEntry metadata through os.lstat even when
a cached ID is nonzero, retaining full native attributes for later path revalidation. Path failures
remain incomplete. Already audited adapter metadata is not replaced after raw checks. POSIX cached
stat and existing missing-identity fallback remain unchanged.

FreeBSD 12+ on 64-bit systems reads bounded, version-checked native mount tables and pins folder
descriptors with fstatfs IDs; nullfs boundaries must be omitted or refuse completion.
Unknown ABI versions, incomplete metadata and relevant namespace changes fail the scan. The
disposable guest diagnostic validates static/live mounts independently of synthetic buffer tests.
Native FreeBSD nullfs rewrites st_dev; it is not proof of same-device boundaries.

## Opening FileTree's window from other code

GUI integration `app.create_workspace(settings, folder=None)` adds a ScanWorkspace with independent
result-tab MainWindow instances. `add_tab(folder=None)` returns a new owner or None at the sixteen-tab
limit/close; `current` is the active owner, `close_tab(index)` joins that owner, and closing the last tab
leaves an empty one unless the user chose to close FileTree with it. Workspace close joins all owners. These factories schedule no network requests; the GUI entry
point invokes start_services after showing the workspace. Existing create_window retains its return
type and behavior. Shared OperationGroup exclusion is additional to exact source revalidation and
never authorizes filesystem operations. Combined scan roots remain one read-only tab.
