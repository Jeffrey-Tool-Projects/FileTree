# FileTree — Detailed usage and technical notes

Clean-up review shows four columns: selection, path, logical size and risk, including protected-path reasons. The scan scope is copyable. Select a row to read its full path, rule, modification time, logical size, allocation estimate, protection, evidence and consequences in the scrollable details. Arrow keys navigate the table; Space toggles the checkbox column. Tab leaves the table and details, and Ctrl+A / Ctrl+C copies the complete details. Lower-risk proposals and explicit manual selections keep their existing initial checks; rules requiring manual review start unchecked. Uncheck entries to keep them. Continue returns only checked outermost entries to the existing protection and Trash confirmations; Cancel approves nothing. The summary distinguishes logical size from recoverable data, retains a zero lower bound and unknown estimates, and explains that moving to Trash does not immediately free space.

Expand Details to view growth trends or set a budget for the displayed, copyable target folder. A selected file uses its containing folder. Existing budgets open at the saved rule with the exact limit. Unsaved input blocks switching to another target. Unscanned, busy, closing, linked and combined-root selections explain why folder actions are unavailable; the workspace budget manager remains available. Each action rechecks the current scan and selection. Closing the dialog keeps the scan tab, selected entry and tree scroll position.

The workspace over-limit and unknown counts are keyboard buttons. They open the same manager with a temporary status filter; unknown includes rules waiting for a scan. All budgets restores every rule. A filter with no matches has a different message from an empty rule store. Filtering, language changes, unit changes and incoming observations keep the editing identity and draft. If the edited rule is hidden, its name and status remain explained above the form. Filters do not persist or start scans.

The budget table follows the active scan tab's size unit and keeps exact bytes in tooltips and accessible descriptions. Observation time has its own column. Limits remain exact when you select, edit and save a rule, including fractional binary units. Never-scanned rules differ from rules waiting for a full scan after a limit change. The latter retain their dated previous usage, but excess stays unknown until a new full scan. Refreshes, language changes and display-unit changes keep unsubmitted input. An existing editor refuses to replace unsaved input when another folder is requested. Choose folder only fills the path; New starts another draft, and Close or Escape discards unsubmitted input. Field errors focus the relevant input. The form scrolls in small windows while its action buttons remain available.

Folder budgets are available beside New tab and in File for the selected real directory. Add a name, absolute folder path and exact limit in B, KiB, MiB, GiB or TiB; Update and Delete change only the saved rule. A path change starts a new rule. After a complete top-level or successful scheduled scan, the table records dated logical bytes, exact excess and over-limit status. Missing, linked and incompletely scanned folders remain unknown; unrelated scans leave prior observations untouched. Changing a limit waits for another full scan. An over-limit episode is recorded once and rearmed only by a known value at or below the limit, including after restarting FileTree. The persistent workspace status shows over-limit and unknown counts. Budgets do not start scans, remove files or schedule background work. Up to 256 distinct native absolute paths are stored under a settings lock.

Workspace templates are available beside New tab and in the Window menu. Add and Update save the workspace captured when the manager opened in visual tab order, including edited pending inputs, the active tab (labelled Active in the preview), blank tabs, single roots and combined roots, plus six per-tab scan flags and shared concurrency/exclusions. Select a saved name to preview every root and its options. Edit paths and press Check paths; checks run in the background. Replace tabs explicitly closes existing scans and results, waits for their workers, then installs idle tabs. Cancel leaves existing tabs unchanged. No scan starts until Start; typing in the path field switches a combined input to a single folder. Unavailable roots remain visible and disable Start for that tab. Open the manager again to repair and recheck every root, then replace tabs. Add and Update always save that opening snapshot, even after preview edits or ongoing scans. Preview edits apply only to this load and invalidate the path check. The summary beside Replace tabs updates live with existing tabs, active scans and results to close, plus the checked preview’s unavailable paths. The scrollable details retain complete, copyable paths and label the active tab. Use Tab to reach the name, save actions, preview, Check paths, Replace tabs and Cancel; arrow keys navigate preview cells. Imported preferences do not rewrite saved defaults. Templates contain no results or operation approvals. Storage is bounded to 32 unique names of 80 characters, 16 tabs, 256 roots per combined tab and 1 MiB. Paths must be fully qualified for this operating system; ambiguous paths and malformed settings are reported without overwriting stored data.

Preset editors are read-only settings dialogs: they do not pause ongoing scans or background readers, and application shutdown closes them before disposal. Free-space comparisons require known nonzero recorded device and inode identifiers; unavailable identities remain unknown.

After a Trash batch, a compact result header keeps moved logical bytes and moved/skipped/failed counts in the tab until the next batch or dismissal. Open its scrollable details for refusal reasons, operation records, existing time-limited Undo and an explicit rescan of the original folder. Details close before opening another action. Later scans of the same recorded root may show the observed free-space change since the earlier scan, with observation times in the tooltip; it includes other activity and is not attributed to cleanup. Missing comparable observations stay unknown. Emptying the bin remains a separate reviewed operation.

Named scan presets retain one absolute path and the existing six scan flags, worker count and exclusions. Add or Update captures the current options; Rename keeps the saved options. Loading fills the path and choices without starting a scan or replacing results; press Scan path explicitly. Workers and exclusions keep their workspace scope. Presets never contain operation approvals or administrator consent. Invalid stored data is reported and retained.

Highlights below the result cards use worker-captured statistics only. They distinguish pending, completed-empty and partial analyses, preserve collapse/selection state across language and unit changes, and do not query storage on the GUI thread.

[Project introduction and quick start](../README.md)

Unexpected worker or analysis failures report an error after owned scan threads finish; they never publish a successful result. CLI failures retain the existing error JSON and exit code 3. Windows virtual-disk compaction accepts only absolute fixed-local-drive paths, retaining an extended drive prefix throughout pinning and opening, and refuses UNC/device/relative paths. Show in file manager uses the system Windows Explorer and quotes drive roots correctly.

Administrator restart also captures each tab’s current hidden-file, gentle-scan, file-time, Windows-owner, exact-allocation and hard-link-count choices. Exclusions and concurrency remain workspace-wide and are encoded once. Imported choices are applied before scans without emitting setting-write signals; shared imported defaults remain in memory, including for new tabs. An explicit exclusion/concurrency edit updates the running workspace and saves that choice. Restored flags alone do not replace saved preferences when closing. Running workers retain their original immutable options if preferences change later. Legacy scope-only handoffs still use saved preferences; unknown fields and operation approvals are refused.

Administrator restart preserves the explicit root lists of every open scan tab, their visual order and the active tab. Blank tabs stay blank. Single-folder and combined scans remain distinct, including combined scans with one root. Closed/closing tabs are excluded. The new process performs fresh scans using captured choices; operation approvals and result objects are not transferred. Invalid restart data is reported as plain text before another administrator prompt. The internal handoff is versioned and bounded to the existing 16 tabs and 256 roots per combined scan; malformed, duplicate, unknown or ambiguous fields are refused.

From an open window, Restart as administrator captures the current restart arguments and opens a waiting dialog. One owned worker waits for Windows while Qt events continue. Complete or dismiss the Windows prompt; closing the waiting dialog or pressing Escape waits for that request to finish. A successful launch still closes the original window/workspace even if its waiting dialog was closed; a failed or declined launch keeps the original copy running. Errors remain literal text, with no automatic retry. Repeated requests and active source-operation conflicts are blocked. Application closing retains the worker until it joins and suppresses late status updates. The optional startup prompt still runs before the workspace exists.

Standard row-position lookup keeps temporary maps per requested parent; large groups no longer populate the shared file-row cache. Input order, repeated nodes, existing caches and frozen live rows remain intact. Small groups retain the threshold of sixteen distinct entries; custom row lookup or batch preparation keeps the previous cached mapping path. Generic index lookup and persistent-index restoration continue using their existing cache.

Restoring ordinary tree selections groups the recorded nodes by parent, resolves their row positions and projects only numeric coordinates into filtered groups. Qt indexes are created for adjacent-range endpoints rather than every selected entry. Hidden ancestors, virtual members and gaps remain excluded; custom index mappings retain their existing delegation. Current items, whole-row selection, expansion and header state are preserved.

Ordinary whole-row selections read their recorded node references directly from selected ranges before switching models. They avoid expanding every selected cell into Qt indexes, while still copying the selected references before callbacks can reorder or replace rows. Partial-cell selections, custom data/permissions and changed node-role handlers retain Qt row-selection checks. Virtual archive rows remain excluded; only selected sibling intervals are read, with no subtree traversal.

When switching tree filters, adjacent selected rows within the same folder restore as one whole-column range. Gaps and folder boundaries stay separate; hidden and virtual entries remain excluded. This reduces range bookkeeping for large contiguous selections without reducing the selection.

Ordinary Recycle Bin/Trash and protected-folder confirmation questions display the listed filenames
and paths as plain text. Markup-like names and ampersands remain literal; tabs and line breaks are
preserved. Every question before a file operation names its action on the button (for example *Move to Recycle Bin*
or *Delete permanently*) beside *Cancel*. A Recycle Bin move can be undone, so Enter performs it; a
protected folder, a permanent delete and other hard-to-undo operations default to *Cancel*. Escape and
closing the window always cancel, and declining the final confirmation starts no move. Esc and the
toolbar's *Stop* end a scan only; the *Stop* beside a running removal's progress bar ends that removal.

After completed moves to Trash or a folder rescan, the default largest-first tree order follows
updated folder sizes. Selections and expanded folders stay attached to entries that remain.

Changing size units or refreshing volume shares keeps selections, expanded folders and the active
filter. Only the displayed values change.

Clearing and reapplying tree filters retains visible selections and expanded folders.
Switching between the filtered and full tree keeps the current row order without redundant sorting.
Live scans still refresh normally, and changing the sort column or direction still applies immediately.
When a new query matches the same entries, the tree retains its existing view and selection. Changed
matches still update normally, even when the number of matches stays the same. Sorting or refreshing
the scan does not trigger a second tree rebuild when the background query returns unchanged matches.
Repeated browsing and filter mapping read an existing sorted or frozen sibling order directly. Scan refreshes, new sort columns/directions, completed moves/rescans and archive preview updates rebuild the relevant order through their existing model notifications. Live groups, including empty ones, keep the same frozen rows until the next model refresh.

The filtered tree maps each queried sibling group once from the source model's current sorted or frozen rows. It borrows real nodes, formats normal cells directly and caches source row positions for reverse mapping. Sorts, source updates and membership changes preserve surviving selections and current items; formatting updates forward only the affected visible rows and columns. Custom source data, permissions and filter predicates still delegate. Explicit archive row counts skip wholly virtual previews.

Tree-filter membership reads current sorted or frozen row identities directly, avoiding temporary Qt
indexes and data-role dispatch for each row. Virtual previews and an empty scan remain excluded.
Checking a folder's expander does not sort, copy or freeze its unopened children. During filtering,
the worker's expansion snapshot also prevents mappings for unsearched groups. Eligible archives keep
their on-demand preview offer. Explicit row queries freeze live membership, including initially empty
groups; arrivals become visible after the next scan refresh.
An already expanded archive preview also skips hidden-member mapping during tree filtering. A
physical file with no scanned children keeps only its on-demand preview offer; clearing the filter
restores its open preview. Physical scan sizes/counts stay unchanged, and virtual members remain
read-only and excluded from file actions.
Visible items are restored together as a full-row selection. Changing tree filters drops display-only
archive selections while keeping physical files and scan totals unchanged.

Large selections stay attached to their files when the folder tree is sorted. Rescans and archive
preview refreshes discard selections whose entries are no longer in the current tree or preview,
including nested archive entries. Archive previews remain read-only and never count as filesystem
entries for file actions or scan totals.

After approved moves to Trash, file-type and age totals update in the background. Stop retains completed
moves and finishes their statistics. Completed entries update the tree together, keeping selections
outside the removed entries. Failed moves remain visible. Closing can cancel those calculations;
completed moves and operation errors still follow the normal completion handling.

FileTree scans only when you ask: when you open or drop a folder, press *Rescan* (F5), choose *Rescan
this folder*, or turn on *Follow changes*. It does not scan again by itself after an operation. Entries
you moved to the Recycle Bin or deleted leave the results at once. When something else changed on disk
(a rename, move or copy, linked duplicates, compression, a compacted virtual disk, an Undo, or a batch
with skipped or failed entries), a line above the results says how many scanned folders changed and
offers **Rescan changed folders**; until you press it, the sizes shown for those folders are the scanned
ones. A whole rescan clears the line; *Stop* during the refresh leaves the remaining folders on offer.
When one tab moves entries to the Recycle Bin, deletes them or undoes a move, the other tabs whose
scans include them offer just those folders the same way.

Chart legends wrap between complete entries as the pane narrows. Each category or age label keeps
its color marker and text together, including Chinese, Japanese and Korean; labels follow the current
font and language. Changing the chart or color mode updates the entries and their accessible names.

Closing or canceling an owned analysis/operation dialog requests cancellation and finishes asynchronously after its workers join. The dialog remains owned and prevents competing source operations during an active native call; repeated close input keeps the first decision. Retained partial outcomes/errors are reported before dismissal. Replaced previews queue behind canceled reads and only the latest request starts; a queued, canceled operation never runs. Qt widgets/models remain on the GUI thread. Explicit whole-application shutdown still joins workers before destruction.

Source operations and branch rescans also wait asynchronously for canceled background readers. Trash, Undo and approved bin operations start after the owned readers join; their results release the operation guard only after their own worker joins. Stop discards queued Trash, Undo or branch requests without calling their native operation.

Switching change monitoring retires old readers asynchronously and starts only the latest requested reader after they join. History/comparison results, recurring-review handoff and virtual-disk query completion also wait asynchronously for worker termination before enabling the next action.

Drag/drop negotiation uses copied local path references without filesystem queries. Owned workers validate the first actual dropped folder and explicit multi-folder selections; repeated drops coalesce and a newer scan invalidates pending drops. Multi-folder checks reserve bounded slots, preserve selection order and defer dismissal until canceled checks join. Background capacity/scan completion also uses asynchronous join continuations.

Folder validation and welcome-drive discovery run on owned workers; rendering and action updates use copied drive values. Replacing a scan requests cancellation and waits asynchronously for the old scan, native watcher and gentle scan to join before dispatching the latest request. Repeated replacements coalesce; Stop discards a pending replacement. Slow native calls remain owned until they finish, while the GUI event loop continues handling events. These changes do not establish a throughput improvement.

**See where your disk space goes.** FileTree scans a folder or a whole drive, adds up every file inside
it, and shows you the biggest folders and files first — in a folder tree, a colourful treemap and a list
of the largest files. When you find something you no longer need, move it to the Recycle Bin right from
the window.

In **Options → Follow changes** (off by default), each result tab follows its complete physical Windows, Linux or macOS scan independently. A background native USN/directory-notification/inotify/FSEvents feed coalesces bounded changes for half a second; then FileTree reads again only the folders whose own entries changed, keeping the subfolders they already hold, so a file saved directly in the scanned folder does not rescan the whole scan. Several changed folders are read in one go; a folder with very many changes below it is read whole. The view keeps its place, expanded folders and selection. Scans, analysis, source-operation reviews, modal questions and live Undo offers defer refresh. The feed keeps watching while folders are read, and during moves, deletes and other operations, and hands over to a fresh one afterwards; an NTFS journal feed reads on from where it was, so nothing in between is missed. A hard link made anywhere on the drive reads only the folders holding one of its names in the scan. Only lost or overflowing events read the whole root again; nothing does so on a timer. When it happens, the status bar says why (too many changes at once, lost notifications, a reset NTFS journal, untraceable hard-link names, the scanned folder itself renamed or replaced, a switched feed, or changes missed during a file operation). A Recycle Bin move, a permanent delete and an Undo, in this tab or another, leave the results directly (a feed overflowing meanwhile does not read the whole root), and only the folders left on offer are read again. With hard links counted, the whole tree is recounted in memory after a refresh. Incomplete or combined roots and unsupported scopes cannot start following; native failures remain visible without automatic retry. Partial Windows roots with shared files require readable USN to cover outside aliases. Opt-out and tab close cancel and join the monitor. Notifications grant no source-operation authority. The independent Python API is `change_watch.watch` (or `captured_scope` and `watch_scope`); native CI verified Windows USN and Linux inotify, including Windows/Linux outside-alias writes.

**Options → Background monitor…** is off by default. Enable it to keep FileTree in the system tray when closing the window; **Quit** always joins all work and exits. If a tray is unavailable the window stays visible; losing a tray restores a hidden window. Once a minute, a worker reads OS available capacity and reports below-threshold crossings (10% by default) through supported system notifications and status/tooltips. OS preferences may suppress notifications; unknown capacity stays unknown. Choose up to 32 folders and a 1–720-hour interval for one-thread gentle scans saved to enabled local history. Scans leave result tabs and sources untouched; incomplete coverage stays explicit. Durable claims across processes prevent duplicate attempts; failed/canceled periods stay throttled and missed periods coalesce once. Foreground scans/source reviews cancel and join gentle work. Disabling joins workers and restores the window. `py -3 start_file_tree.py --background` skips elevation and hides only with already-enabled monitoring and an available tray; the flag never enables it. No automatic clean-up is performed. Core APIs `background.MonitorConfig`, `claim_scan`, `due_roots` and `SpaceWarnings` remain independent.

**Start this monitor when I sign in** is a separate opt-in in the same dialog. It shows actual native registration and its location: a fixed current-user Windows HKCU Run value, Linux `$XDG_CONFIG_HOME/autostart/je-file-tree-background.desktop` (default `~/.config`), or macOS `~/Library/LaunchAgents/io.github.jechen.FileTree.background.plist`. Uncheck and accept to remove the owned entry; disabling monitoring also clears this choice. It applies to future logins, without launching a second copy or ending this session. Foreign/changed entries, linked POSIX directories/files and shared metadata are refused with visible errors; registrations use literal absolute arguments and no shell. Move the program by first removing its previous login entry and then registering the new location. Windows commands over 260 UTF-16 characters and Linux paths with percent signs (or executable paths with equal signs) are refused. OS startup policy can suppress launch. Native fixture validation does not prove a real login launch.

Native CI retains phase JSON and CJK screenshots for owned background/history/capacity sources. The isolated Linux X11 desktop requires an actual tray and visible notification capture. Windows/macOS report available or unavailable tray behavior explicitly; notification dispatch alone does not prove OS display permission. These probes never register a host login job or mutate existing user sources. The recurring-review probe uses Qt widget confirmations on each native platform, clicks the real No button and restores the process dialog setting afterwards; OS-native alert interaction remains unverified. Reviewed Cocoa reruns completed eight owned Qt review/No sessions and two APFS cleanups: [native widget evidence](updates/background-20261009-native-widget.json).

The independent Python API `recurring.capture` / `prepare` combines captured scan metadata, effective clean-up policy and a bound saved history to describe new candidates and the largest folder growth. It keeps at most 100 rows / 48 KiB of historical observations; missing, partial, mismatched or truncated baselines stay unknown. The metadata budget reserves the saved-history timestamp; a header that cannot fit is explicitly refused. `ScanHistory.save(..., baseline=...)` stores optional observations under the normal retention cap; `load_recurring` checks their history binding. File-only scan errors also flag incomplete history. Dated proposals expire at the next scheduled period and reject changed rules, receipts or captured paths. These APIs never scan or move sources.

File → Scheduled scan proposals shows reports prepared by gentle scheduled workers: new junk since the previous bound scan, current candidates and largest logical folder growth. Each list holds at most 100 rows and supports full-path tooltips and Ctrl+C. Dates, expiry, total/retained candidates, coverage and unknown comparisons remain visible; rule/schedule/receipt changes update the status. Reports appear after a scheduled scan in the current session; baselines persist under local-history retention. Invalid proposal metadata keeps the ordinary saved history and a visible error. No source is moved automatically. Rescan and review current candidates opens an ordinary foreground scan in a new tab, validates the entire captured/native tree on a worker, then uses the existing editable clean-up queue and protected-folder/Trash confirmations. Changed/partial/expired proposals cannot continue. Canceling the rescan or closing its tab discards the review intent. The move worker rechecks the whole native tree before the batch and date/rules/schedule/receipt before each item; ordinary native per-source validation still applies. These checks are observational, not a filesystem transaction.

[English](guide.md) | [繁體中文](guide_zh-TW.md) | [简体中文](guide_zh-CN.md) | [日本語](guide_ja.md) | [한국어](guide_ko.md)

Source-operation approval dialogs default to No. Recovery summaries describe capacity, not a promise of newly available space; moving an item to Trash alone does not free it.

Native macOS arm64 compilation and bundle packaging passed Desktop builds run [37788683269](https://github.com/Jeffrey-Tool-Projects/FileTree/actions/runs/37788683269): all 167 source entries were preserved and extraction matched. This proves compilation/packaging of that checked commit; the app was neither launched nor published. Finder/consent validation and Developer ID/notarization remain unavailable, so the POSIX release gate stays disabled.

Windows release signing can be explicitly enabled through Azure Artifact Signing with OIDC; missing enabled configuration or invalid signature/timestamp/publisher stops Windows artifact and GitHub release publication. The version commit/tag is created first; PyPI upload and Windows compilation then run independently. A later Windows failure does not roll back the version or a successful PyPI upload. The standalone executable is verified before packaging, and the MSI before upload and manifest hashing. Development builds stay unsigned. Account setup and native successful signing remain unavailable; see [Windows signing setup](windows-signing.md).

Every release PR merged into `main` automatically runs GitHub Actions on Windows to compile one complete program folder from the new version tag. The release provides `FileTree-<version>-windows-standalone.zip` and an MSI built from the same folder. Extract the whole ZIP and run its `FileTree.exe`; keep all libraries, plugins and translations beside it. The GitHub release stays a draft until all required files are uploaded and their names, sizes and upload state are verified. PyPI uploads run independently: a missing token or upload failure is reported but does not block the Windows release. A failed upload can be resumed by rerunning the failed `publish-release` job; already public releases are never overwritten.

![FileTree showing a home folder: the folder tree on the left, the treemap on the right](images/main_window_en.png)

Japanese and Korean use an installed language-appropriate font while preserving the system font size and style; fonts are neither downloaded nor bundled. Missing fonts fall back to the system font.

**Problems** lists the paths the scan could not read. Select one or many rows and right-click to show the nearest scanned folder in the tree, open the path in the file manager, copy the paths or rescan that folder. Problems and File types have the same filter box as Largest files. The Pictures and videos page follows a language switch while it is open; **Close this page** releases the scan it holds, so new scans and file operations can go on. Largest files, Problems, File types and Age open as tables; the switch above each list still shows tiles, and the choice is remembered. In tiles, **Sort by** and the arrow beside it sort the list like the table's column titles.

**Largest files** lists the 1,000 largest files of the scan. When the list is full, its filter says so, and while you type, **Search the whole scan** carries the text to Search, which reads every file.

From the tree, Search or Largest files, select real entries and right-click → **Move to folder…** or **Rename…**. The modal preview lists every outermost source/destination and refusal reason, up to 1,000 selected entries. Choose an existing folder, or a filename pattern with literal `{name}`, `{stem}`, `{ext}`, `{n}` tokens. Existing names default to **skip**; an explicit numbered-suffix choice previews the exact alternative names. Changing options invalidates approval; choose **Preview paths** again. **Apply reviewed paths…** asks a default-No plain-text question with every eligible pair in Details; refused/unchanged rows stay visible and are skipped. Execution freezes options, rechecks complete source coverage and captured parent identities, and uses native same-volume exclusive rename without copying or overwriting. Protected, linked, special, known unavailable, changed and cross-volume entries are refused. Stop/close waits through the current rename and preserves completed changes. Per-item failures and actual paths remain visible; an unexpected post-rename receipt attempts exclusive rollback, with retained destinations reported if rollback fails. Concurrent filesystem mutation is not transactional. Outside destination parents are rescanned on the owned worker with counts/errors shown; closing invalidates old capacity metadata and offers the current root for a rescan, which refreshes all affected parents within it when you press **Rescan changed folders**. A canceled refresh stays on offer. The Python API provides `namespace_moves.prepare_namespace` / `execute_namespace` with moved/skipped/failed outcomes and both parent paths. Native macOS remains unverified; use the separate **Move to another drive…** workflow for verified copies.

Select scanned folders in the tree, Search or Largest files and right-click → **Move to another drive…**. Choose an existing folder on another volume; review every exact pair and explicit skip/suffix collision choice. **Copy and verify reviewed folders…** asks a default-No plain-text question and freezes the options. Progress names the current file. Stop/close cancels and joins the worker; originals and partial destinations remain, with actual paths/errors shown. Successful copies enable **Move verified originals to Recycle Bin…**, which uses the existing protected-folder approval and a separate default-No Trash question listing the source/copy pairs and 64 MiB verification limit. The Trash worker verifies every copy again immediately before moving its original; a failed check stops remaining moves. **Leave a junction/symbolic link** is off by default and captured for the batch. Only successful Trash creates this original-path redirect; a collision never overwrites an arrival. A failed redirect keeps the verified copy and the original in Trash, reports the exact paths, and may leave an empty original-path directory on Windows. No automatic Trash follows copying. Outside destination parents are rescanned on the worker; moved entries leave the results after Trash, and the current root is offered for a rescan. Closing the main window joins active path-operation dialogs and reports copy-gate errors received while joining Trash. Native Windows C→D copies/ADS and junctions on owned fixtures are verified; native macOS remains unverified.

The Python API adds `verified_copy.prepare_copy` / `copy_folders` / `verify_copy` for explicitly reviewed exclusive ordinary-folder copies, including cross-volume destinations. Previews retain every outermost pair/refusal and explicit skip/suffix collision choices, up to 1,000 selections. Protected ordinary sources can be read; their eventual Trash approval remains the existing protected-source flow. Linked, special, known unavailable/reparse, incomplete, changed and mounted payloads are refused. No existing name is overwritten. Copies preserve empty folders and create separate copies of hard-link names. Complete child names, file counts and lengths are compared; every main file/Windows named stream smaller than 64 MiB is SHA-256 compared, while larger values are length-only. Native Windows copying preserves ADS; stream-query failures prevent verification. POSIX extended attributes are copied and compared strictly; macOS uses native descriptor copying/resource-fork comparison, with attributes at/above 64 MiB length-only. File metadata uses platform support; Windows directory security inherits the destination and POSIX setuid/setgid/sticky bits are not transferred. Known filesystem boundaries and Linux same-device mount IDs are checked at destination descriptors. Failure stops the batch, keeps every original and reports retained partial destinations; cancellation keeps partial data too. A verified proof must be rechecked before the separately approved existing Trash action. This API never trashes, deletes or redirects originals. Observations are not a concurrent filesystem transaction. Owned native macOS CI verified same-volume copies with complete resource-fork/xattr hashes and empty folders; [owned APFS evidence](updates/apfs-20261009-native.json) also verifies cross-volume native copies with source and empty-folder preservation. Later Finder Trash/redirect remains unverified.

After a successful approved Trash move on Windows or Linux, the status bar offers **Undo (count)** for 30 seconds, counting down the seconds left, when exact native restoration plans can be captured. Click once to restore those captured items; it never restores automatically. Missing/unsafe/changed metadata and occupied originals, including cross-drive copy redirects, make Undo unavailable with reasons shown. Expiry, a new scan, another approved Trash or a path-operation dialog discards the old offer. After a restore, the source parents are offered for a rescan; nothing is scanned until you press **Rescan changed folders**. An owned worker rechecks the frozen plans and records new inverse approvals before acting, while the original Trash audit remains intact; **Recent actions** includes explicit Undo and restored outcomes. Scans and other mutations cannot overlap restoration. Stop skips unstarted items; close joins native work and reports late native/partial/receipt/audit errors with exact paths in plain text. No original-path arrival is overwritten, and redirects are never removed to enable Undo. Windows owned CJK-folder validation verified the button, native restoration, preserved hash/empty folder, separate moved/restored audit entries and source-parent rescan; when the Shell restores an entry but keeps its Recycle Bin receipt (Windows 11 does), the entry counts as restored: Recent actions keeps the note and no warning box opens, while entries that were not restored are still named in a warning as **Not restored**. A mixed batch from all four review sources, with one occupied original, was verified on the real Recycle Bin with `tools/validate_windows_mixed_batch.py`. Native Linux CI verified normal GUI capture, recognized private-bin preparation, restoration, receipt cleanup/container preservation and affected-parent rescan on fresh owned fixtures. macOS Undo is unavailable.

The read-only `duplicate_links.prepare_links` / `verify_link_pair` API previews up to 1,000 extra-copy replacements from explicit duplicate keepers. Each row freezes exact paths, scan/handle proofs and parent identities; protected/changed/unknown/linked/special/cloud/already hard-linked decisions are refused, and other-volume or same-device Linux bind-mount extras remain refused rows. Verification rechecks the current tree and every observation, fully SHA-256 hashes both main payloads and every Windows ADS at every size, and checks the original duplicate BLAKE2 digest. POSIX extended attributes must match; macOS attributes/resource forks at or above 64 MiB, or with aggregate payload over 64 MiB, are refused rather than treated as length-only. Cancellation leaves all payloads untouched. This API performs no linking, replacement or deletion and grants no later mutation authority. The explicitly reviewed `duplicate_link_ops.execute_links` API fully rechecks each group/pair, creates a native same-volume hard link and exclusively retains the old extra under an owned sibling backup before publication. It re-verifies complete payloads before retiring only that captured backup. Failures attempt exclusive rollback without overwriting arrivals; outcomes report actual published aliases and retained backup/temporary paths. Cancellation stops unstarted work and preserves partial results. Old copies are not kept in Trash, and edits or metadata/security changes through any name affect all linked names. Both keeper/extra parents require a fresh scan; recovered capacity is unknown. Native owned Windows tests verified multiple copies, ADS retirement, cancellations and collisions. The reviewed GUI workflow is described below; owned native macOS CI verified ordinary core linking, keeper identity and complete resource-fork/xattr hashes; protected GUI approval remains unverified.

In **Clean up → Duplicates**, find exact duplicates and explicitly choose each **Kept copy**. **Link the extra copies…** opens a read-only preview of all exact keeper/extra paths and refused rows, up to 1,000 extras. Similar photos and folder matches cannot enable this operation. **Link reviewed extra copies…** asks a default-No plain-text question with every pair/refusal in Details, shared future content/metadata/security edits, no Trash copy and no automatic Undo. The owned worker persists a separate operation approval before any replacement and records the original extra identity plus each actual published result; approval errors prevent execution, and outcome-audit errors preserve completed links and stop later work. Progress names the current file. Stop/close cancels hashing and unstarted rows, joins native calls and shows actual linked/not-linked status, retained backup/temporary paths and late errors in plain text. Paths cannot be changed during this modal operation; scans, Trash and Undo are serialized. After any attempted batch, closing invalidates old capacity results and offers the full current root for a rescan, which refreshes both keeper/extra observations and duplicate results on request. A replaced root never receives the old rescan. Native Windows owned CJK/ADS fixtures and full-root refresh are verified; Native Linux CI passed the same owned GUI workflow, audits and full-root refresh.

The Python API adds `trash_restore.capture_origin` / `prepare_restore` / `restore` for explicit same-volume freedesktop undo on Linux. Capture the original scanned snapshot and parent identities before Trash, then prepare only its actual recognized current-user private `files`/`info` destination and exact `.trashinfo` path/date. Preparations read bounded no-follow metadata (100k entries/128 levels). Restoration rechecks full payload/receipt/parent/owner/mount observations and uses native exclusive rename; existing or arriving original-path names are never overwritten. Changed post-rename observations attempt exclusive rollback. Only the matching receipt is removed after successful restore; metadata cleanup failure reports truthful restored/retained status and actual paths. No payload deletion/copy fallback exists. Windows `windows_restore.prepare_windows_restore` / `restore_windows` matches the exact original path and native identity in the current user’s Shell bin, rechecks bounded payload/receipt observations and invokes only canonical `undelete`. An absent Qt destination requires a unique identity match. Occupied originals, changed entries and cancellation are refused; native errors and unconfirmed completion remain visible. No Windows payload or `$I` receipt is manually moved/deleted. Native owned-folder validation restored the same identity, SHA-256 contents and empty folder; this Windows Shell retained its receipt, reported as restored with a warning. native Linux proof runs on disposable private fixtures in a dedicated CI job. No existing user Trash scope is used. Canceled restoration reports a visible reason while retaining the payload/receipt. Native CI verified success, collision refusal, changed-payload refusal and replaced-info-parent refusal on owned fixtures.

The read-only `virtual_disks.find_virtual_disks` Python API finds recorded `.vhdx`, `.vhd`, `.vmdk`, `.vdi` and `.qcow2` candidates, plus current-user WSL2 registrations and existing inferred Docker Desktop default disk paths. It preserves every discovered count while retaining at most 1,000 largest backing-file rows, yields per folder and supports cancellation. Recorded scan lengths/allocation remain estimates; external registered files use final-file no-follow metadata and Windows allocation queries. Linked, cloud, missing or changing external files stay visible as unknown. Provider labels are location hints, never proof of a valid disk format, ownership or stopped state. Discovery opens no headers, guests or commands, and no VM is started, stopped, mounted or compacted. Provider read errors, omitted rows and incomplete scan coverage remain explicit. Custom Docker locations can be found by scanning their folder. Explicit `virtual_disk_info.inspect_virtual_disk` separately queries captured ordinary VHD/VHDX headers on Windows with native metadata-only/read-only flags and without opening parent disks. It pins file/parent identities, refuses changed/unavailable records, verifies the native format/vendor and reports virtual capacity, provider physical bytes, fixed/dynamic/differencing type, mounted state and disk identifier. These observations grant no compaction authority or stopped-machine proof; provider physical bytes are not guest-used bytes, which remain unknown. Native fresh owned fixed/dynamic VHD and VHDX tests passed with unchanged complete file hashes and exact identifiers, without attachment or elevation. Tools → Virtual disks opens a bounded, copyable read-only table with full counts, issues and scan coverage. Select a VHD/VHDX and choose Query selected VHD header for an explicit Windows native query. File length, recorded allocation, virtual capacity, provider bytes and unknown guest usage have separate numeric columns. Unsupported formats and native errors stay visible. Show recorded entry activates only an original scanned node; external provider rows have no tree action. Stop/close joins inventory and current native calls and rejects late replies; the owned modal dialog serializes scans and file operations. Native CJK GUI validation used only a fresh owned VHDX, preserved its complete hash/snapshot and verified its exact UUID. The separate Python `virtual_disk_compaction.prepare_compaction/execute_compaction` API now provides frozen read-only reviews and explicitly approved native zero-block compaction for detached dynamic VHD/VHDX on fixed local NTFS. It rechecks file/parent identities, complete snapshots, runtime registration/stopped observations and native UUID/type/capacity before mutation. Known Docker/guest processes, running WSL, incomplete providers and changed records refuse execution; fixed System32 WSL metadata queries never launch/stop a guest. Callers must confirm the owning machine remains stopped, durably audit default-No approval, join active calls and rescan every attempted operation. Native success, later errors and unknown allocation remain separate; zero saving is valid and guest usage stays unknown. A fresh owned blank VHDX proved native zero-saving success and exact UUID/capacity/file identity while preserving an unrelated arrival. Tools → Virtual disks → Compact selected VHD opens a separate read-only preview. Review the full literal source, UUID, capacity and detached zero-block backend, then confirm with default No that its machine remains stopped. Durable approval failure prevents execution; result audit failures preserve actual native success. Stop/close joins and reports unobserved outcomes, and attempted writable operations disable stale header/compaction authority until closing, which offers a full-root rescan. Existing Trash Undo expires on execution request; operations remain serialized. Recent actions records compaction with its original path/identity and observed allocation/error. Permission errors require closing the review, using the existing administrator restart, rescanning and approving again. Native CJK GUI proof used only a fresh known unassigned blank VHDX with unrelated host runtime isolated; zero-saving success and its audit/UUID/capacity were verified without attachment/elevation. Native privileged tests also preserved complete populated guest data in fresh owned VHD and VHDX; observed backing reductions were about 30 MiB and zero respectively.

**Options → Count observed hard links once** is off by default, persisted and captured for future scans. It adds separate counted logical/allocation totals while preserving named file lengths, allocation and counts. The summary shows counted totals, observed aliases and unknown records; the header menu offers initially hidden **Counted size / Counted disk size** columns. The lexical first observed name contributes bytes; aliases count zero only in the counted fields. Charts and their legends use counted totals; Largest/Search/type/age/owner lists and parent/drive shares keep named semantics. Unknown/inconsistent metadata retains named estimates; shared extents and directory metadata remain unknown. Moving to the Recycle Bin or deleting updates the counted totals in place, and a folder rescan reads only that folder and recounts the whole tree in memory; when the counted name leaves, a remaining name counts instead. Turning the option on or off takes effect at the next full scan; until then a folder rescan reads the whole root. Running workers retain their captured option. CSV appends `accounted_size_bytes`, `accounted_allocated_bytes` and `hard_link_accounting` (0/1); folder JSON adds counted values and a mode flag, preserving named `size` for saved comparison/history. HTML/XLSX reports retain named tables plus counted entry/summary columns. The CLI accepts `--count-hard-links` and emits counted byte totals and `hard_link_accounting` metadata. Disabled counted fields fall back to named estimates. The Python API uses `ScanOptions(count_hard_links=True)` and `Node.accounted_size/accounted_allocated`; reapply `account_hard_links` on a worker after mutating a captured tree, or plan the change with `plan_hard_links` (`without=` the entries about to be detached) and apply it. This reuses recorded stat without extra OS/payload calls. A native owned two-name fixture kept 2 MiB named totals, 1 MiB counted totals, two real file lengths and one alias.

Expand a recorded **ZIP / 7z / RAR** file after scanning to read its contents on demand. Rows marked **[virtual]** show declared uncompressed sizes; they stay outside disk totals, charts, exports and file actions. Members are never extracted and nested archives are not opened. ZIP uses the standard library, 7z uses installed `py7zr`, and RAR uses `rarfile` with `unrar` or `bsdtar` on PATH; without one, RAR remains a plain file with a reason in its tooltip. Changed, unreadable, malformed or password-protected headers also remain plain files. Known cloud placeholders and source links are refused. Member links, traversal/absolute names, duplicate conflicts and excessive names/depth are omitted with a visible count. The inventory is capped at 100,000 entries, 1,024-character names, 128 levels and 32 MiB of cumulative parser reads; decoded 7z header sizes are checked before decoding. At most two reads run together. Right-click the source file → **Stop reading this archive** to stop; stopping or closing waits through the current decoder call. Rescanning retries previews; a new scan or tree edit invalidates old replies. The expanded-folder text filter covers real filesystem entries and hides virtual rows while active. Preview reads headers, not member contents, so it does not verify their CRC or actual extracted sizes.

In **Clean up → Duplicates**, choose **Similar photos** and a minimum file size (default 1 MiB), then **Find similar photos**. This separate search decodes recorded image types with installed `Pillow`, normalizes EXIF orientation and the first animation frame, and compares a 64-bit difference hash from a grey 9×8 image. Set Hamming distance 0–16 (default 4). Each group stays within the threshold of its first observed image; members can be farther apart from each other. Colours, uniform images or unrelated scenes can collide, so compare thumbnails and originals. This is a visual candidate list: explicit keeper/extra-copy selection and recovery estimates remain available only for exact duplicates. Manual selected-file actions use the existing confirmation/protection flow. The worker refuses changed/link/known cloud files, skips unsupported/broken/oversize images with counts, deduplicates recorded hard-link identities, and caps successful signatures at 100,000, sources at 128 MiB, pixels at 40 million and displayed image rows/thumbnails at 1,000. Stop/new scan/mode change/tree edits invalidate replies; closing joins current decoding calls. Thumbnails stay in memory, source bytes are unchanged, and this search has no network calls or automatic file actions.

**Options → Measure Windows per-file allocation** is off by default and applies to future full/branch scans; enable it and rescan. It uses a no-follow metadata handle and `FILE_STANDARD_INFO`, validating full 64-bit volume/128-bit file identity (legacy stat identity on Python before 3.12), size and modification time. This measures ordinary and XPRESS/WOF allocation even when ordinary compression flags are absent. Known cloud/offline files retain zero without a query; unsupported, denied or changed metadata falls back to the documented size estimate. Per-file queries cost extra scan time. File payloads are not read; shared extents and directory metadata remain unknown, and hard links still count per name. Default scans retain cluster estimates for ordinary files. Native owned-fixture validation preserved contents through NTFS and XPRESS8K compress/uncompress; an exact rescan retained 73,728 allocated bytes for a 2 MiB XPRESS fixture whose ordinary compression flags were absent.

On Windows, a scanned folder's context menu offers **NTFS compression…**. A cancellable read-only preview shows the largest 1,000 recorded log/text/code/executable/possibly uncompressed-image candidates, complete counts and logical/named allocation. Potential saving is **0–candidate allocation**, with no guaranteed compression rate or freed space. Choose NTFS, XPRESS8K (rarely modified data), or uncompress; restoration lists safe recorded types regardless of compression flags. **Process listed files…** asks a default-No question naming the scope, mode, listed count and logical bytes. Only those listed files are processed, not all candidates; directory defaults and unlisted files stay unchanged. Native tools run only on current fixed local NTFS, recheck recorded identities and pin all ancestors/files against rename/delete. Links, known cloud/offline, sparse, hidden/system, hard-linked, protected and changed/unknown entries are refused. No shell, wildcard or `/s` recursion is used. Uncompress invokes both `/u` and `/u /exe`. Compression can slow writes and uncompression needs free space. Stop/close terminates and joins the command; earlier/current files may retain partial changes. Results show known matched before/after allocation, unknowns and the first 20 errors. Closing offers the attempted folder for a rescan; **Rescan changed folders** reads it with transient per-file allocation, while other manual scans follow the Options setting. The preview reads no payload; confirmed native operations can read it. Double-click selects the recorded file before processing, Ctrl+C copies rows. Native fresh owned-fixture validation preserved SHA-256, restored allocation, refused hard links and left junction peers untouched.

The **Users** tab groups recorded files by owner over the whole scan, showing the largest 1,000 owner groups with full group/file/byte counts, logical size, named allocation, file count and logical share. POSIX uid comes from the existing scan stat; Windows **Options → Capture Windows file owners** is off by default because per-file security queries are costly. Enable it and rescan; the setting applies to future full/branch scans. A shared immutable uid/SID key adds one owner slot (measured +8 bytes per node). Windows captures regular-file owner SIDs read-only, skips links and cloud/offline files, and rechecks recorded metadata after the query. Disabled, denied, missing or changed owners form an explicit **Unknown owner** group; incomplete scans also flag omitted data. Opening the tab starts cancellable analysis and account-name resolution off the GUI thread; unresolved names retain uid/SID. Stop, tab changes, new scans and closing discard canceled replies and close joins owned workers. Moves and branch rescans invalidate totals. **Refresh recorded totals** reaggregates the scan; rescan to obtain changed file ownership. Ctrl+C and Current list CSV export work here. Folder ownership never assigns its descendants; hard links still count per name and allocation remains estimated. File ownership does not prove actual use or removal permission, and this tab creates no cleanup actions. File-owner records are absent from folder-only JSON/history.

**Options → Capture file access/creation times** is off by default and applies to future full/branch scans; enable it and rescan. It adds 16 bytes per regular-file snapshot, using the stat already read, with no new Node fields or extra timestamp queries. The tree header offers optional **Recorded access** and **Created** columns, hidden by default. **Tools → File times…** filters files by recorded access/creation dates at least a chosen number of days old (0–36,500; default 730), shows the largest 1,000 matches with full match/byte/unknown counts, supports Ctrl+C and exact tree activation, and has Stop/close joining. Whole-tree filtering runs on a worker. Missing/future dates stay unknown; directories and links have no captured dates. Creation uses birthtime where available (legacy Windows ctime only on Python versions without birthtime), never POSIX ctime. NTFS `NtfsDisableLastAccessUpdate` is queried read-only, including initialized/system-managed bits: disabled or unknown configurations cannot produce access-age matches, while creation filtering remains available. Registry values can require restart and do not prove the effective policy on every volume. Other filesystems/providers can defer or suppress atime too, and background reads can change it; recorded dates never prove actual use. This view does not prepare cleanup actions. Largest-files CSV adds `accessed`/`created` ISO dates, empty when unavailable; folder-only JSON/history has no file dates.

Use **Pause / Resume** in the scan bar to suspend taking new folders. Current folder reads finish and the live tree keeps refreshing; **Stop** and closing still work while paused. Final analysis cannot be paused. The elapsed time includes pauses; resuming keeps the same scan and counts.

**Options → Low-memory mode** is off by default and applies to new scans, whole-tree searches and galleries at once. Scans read at most two folders at a time (fewer when the processor is busy) and leave out file access/creation times, Windows owners and the NTFS drive-table reader; what a scan includes does not change, and every entry keeps its identity snapshot, so checks before moving or deleting work as usual. Only one duplicate, media or document search runs at a time (others wait in Background tasks; running ones keep their place), and a gallery keeps at most 16 MiB of decoded thumbnails instead of 64 MiB. Presets, settings exports and administrator restarts keep your own scan choices. On a private 100,000-file tree the scan peak was 56.6 MiB versus 58.5 MiB with eight readers and file times (−3%), and equal to the default choices: most memory is the scanned tree itself. `tools/measure_scale.py --low-memory` repeats the measurement.

**Media details.** A media file that cannot be read keeps its reason (permission, cloud, changed, timeout, missing decoder…) and now also the error as reported by the system or decoder, at most 300 characters, in the **Error as reported** column and in CSV exports. The gallery keeps at most 64 MiB of decoded thumbnails (16 MiB in low-memory mode), dropping the least recently used first; **Clear thumbnails** frees them all and visible ones are read again. A repeat read checks a cached entry's recorded identity and metadata without opening the file.

**Comparing duplicates.** In the copy comparison, **Previous group** and **Next group** (Ctrl+PgUp/Ctrl+PgDown) close the current comparison and open the neighbouring group at its first file; they are disabled at the ends. Alt+K keeps the right copy (verified exact duplicates only) and Alt+Q adds it to the review queue once; queued copies go to the review queue when the comparison closes and are verified again there. Similar (not identical) files are for viewing only.

**Charts.** Clicking a day in the modification heat map lists that day's largest changed files on the Largest files page; a day with no changes is only described. **Colours → By size** colours the treemap and sunburst in size bands (darker is larger) with a legend.

**Space warnings after scheduled scans.** When background monitoring saves a scheduled scan to history, FileTree compares it with earlier scans and the clean-up journal. It notifies once per finding about a temporary folder that grew unusually large and about space taken again soon after a clean-up, naming the folder and the evidence. Nothing is removed.

**Options → Gentle scanning** is off by default and applies to new scans. Each disposable scan thread uses Windows background CPU/I/O mode or Linux nice 10 plus the lowest best-effort I/O priority. The UI thread is unaffected. Unsupported platforms, denied changes and partial priority application are reported; readable folders still scan. I/O effects depend on the device scheduler and a scan can take longer. The CLI and measurement tool accept `--gentle`; CLI JSON includes `warnings`.

Treemap and Sunburst share **Colours → By modified age**, using the same age ranges as the Age list and a legend from light (recent) to dark (older). Colours use the scan/analysis time, not the current clock while hovering. Folder colour represents its newest recorded modification; unusable/future dates and grouped small tiles are grey. This shows modification age, not last access or whether files are unused.

**File → Export** and the chart context menu can save the chart on screen as **PNG**. PNG includes the current viewport, colour mode and selection. **SVG** is available for Bars and Sunburst: full bounded bar rows or rings are drawn as vector shapes/text, without using the cached sunburst bitmap. PNG encoding and file writes run on an export worker; files are replaced atomically, and closing waits for the export.

**File → Print current view** (`Ctrl+P`) opens the system print dialog. **File → Export → Current view (PDF)** saves one A4 page, with landscape/portrait chosen from the captured view. Both fit the visible results, including the current tab and viewport, inside printable margins without distortion or cropping. They print captured pixels; scroll-hidden entries are outside this view. PDF writes run on an export worker using Qt's PDF engine and atomically replace the requested file; closing waits for completion.

The Chart tab has clickable folder breadcrumbs and **Back / Forward** (`Alt+Left` / `Alt+Right`). History keeps up to 100 visits in the current scan; navigating after Back replaces the forward branch. New scans reset history, and rescans discard detached entries. Long paths scroll, with earlier ancestors available from **…**.

Expand **Details** in the details pane on the right to see the selected entry’s logical size, size on disk, file/folder counts and recorded modification date, plus miniature type and age distributions. The panel remembers whether it is expanded. Distributions run on a cancellable background worker only when expanded after scanning, use recorded entries, and separate unknown/future dates. Selecting elsewhere replaces stale results; closing joins the workers.

**File → Export → Current list (CSV)** saves Search, Duplicates, Changes, File types, Age, Largest files, Clean-up suggestions or Problems, with displayed labels, units, filters and sorting. Grouped lists include headings and their entries, even if collapsed. **Ctrl+C** while a list or the folder tree has focus copies its selected rows with column headings as quoted tab-separated text; text fields keep normal copying. Formula-like text is escaped for spreadsheets. CSV capture yields between short GUI batches and streams through a bounded queue to an atomic export worker; changing the list cancels the export and preserves any existing target.

Double-click an extension in **File types** to see its largest files and up to 1,000 **Containing folders**, with matching bytes, file counts and shares of all matching bytes. Folder totals count only files directly inside each folder, so nested folders do not overlap. Both lists are computed together on a cancellable worker and respect **Selected folder only**. Changing the extension, scan or scope discards old replies; **Show all** restores the ordinary list. Age drill-down also runs off the UI thread.

On Windows, **Details** explains hibernation/page/swap files, Windows.old, the Recycle Bin, System Volume Information, WinSxS, Windows Update downloads and Delivery Optimization caches. Recognition uses drive-root or installed-Windows paths, including descendants, rather than matching names anywhere. Buttons open the relevant Windows settings or system tool; FileTree never runs cleanup commands or moves these system-managed entries. The operation worker also rejects a folder containing them and rechecks resolved paths. WinSxS totals can include shared hard links; unseen system data stays unknown.

The four charts expose accessible names, keyboard instructions and the current folder/selected entry with recorded size and counts. Focus a chart with Tab or a click: **arrow keys** select its rendered entries, **Enter** opens a selected folder, and **Backspace** goes up. Tree diagram retains Up/Down card selection and Right/Left expand/collapse. Bars and Tree diagram scroll selected rows into view. Navigation uses bounded chart geometry; grouped/hidden entries remain available in the folder tree. Modified shortcuts such as Alt+Left retain their existing behavior.

**View → Theme → System / Light / Dark** switches immediately and remembers the choice. Every theme uses the same Fluent (Windows 11) look: rounded controls, quiet surfaces and the platform's accent colour, adjusted to keep contrast high: text at least 7:1 on every surface and on the selection, text on the accent colour and unavailable text 4.5:1, the edges of buttons, fields, check boxes and scroll bars 3:1, and divider lines 1.8:1. Share bars keep the number on them at 7:1 (4.5:1 in the dark theme), and file-type and removal-advice colours 3:1 against the background. System follows the platform's light or dark setting and switches with it; under a high-contrast setting it keeps the native platform style and palette. Palette/style changes invalidate chart images. Treemap tiles are flat, separated by thin gaps, and folders are shaded from the theme's own surfaces; Treemap and Sunburst choose black/white labels by actual fill contrast. Bar names and values use the active palette, outside their coloured bars.

After scanning, use **Smart cleanup**, **Duplicates** or **Free up space** above the results. Smart cleanup opens suggestions for review. Opening it leaves your files untouched. Use the arrow at the right of the toolbar for tools that do not fit.

Choose **App storage** in Smart cleanup or its overflow menu. Filter by app, project, path, minimum MB or days since modification. Click a column to sort and select rows to total their sizes. Premiere media cache files, Apple device backups and Mail downloads are informational. Manage these in their original apps. Checking Docker is optional and reports the local engine’s total build cache separately from the scan. Set a limit in MB to see how far the filtered total exceeds it. The report does not move files.

When hard-link counting is on, the first scanned name in path order carries the size. The other names show zero in the counted column and retain their original file size. The minimum size filter, totals, selection and limit use counted bytes. Filtering does not reassign them. Excluding a backup or Mail subfolder leaves its unexcluded siblings visible.

Unity registry data requires manual review after 30 days by default. Keep it for offline work. If file access times were recorded, access in the last 24 hours protects the whole candidate. Otherwise modification rules still apply. To keep a path or browser profile, select a suggestion, preview the exclusion and save. Remove it in cleanup settings to undo it. Exclusions preserve scan totals.

Drag a dialog’s edge to resize it, or use its title bar to minimize, maximize or restore it. FileTree uses Qt file and color pickers so they have the same window controls. Expanding message details lets the text area grow with the window. Minimizing a confirmation leaves the decision pending. System print and permission prompts follow your operating system.

**View → Text size → Auto (window size)** adjusts all tabs together. It uses the width and height available after system display scaling. With no previous choice, an 800 × 600 window uses 90%, 1200 × 800 uses 100%, and 1600 × 900 uses 125%. A fixed choice is preserved across restarts. **Ctrl++** and **Ctrl+-** select a fixed step. **Ctrl+0** fixes the size at 100%. Choose Auto to resume resizing.

When space is tight, the toolbar uses icons and the results page folds the details pane, then the folder tree. Widen the window to restore them or use the pane buttons to override automatic folding. Cards, rows and controls adjust to the font. Wide content scrolls within its pane. Scan results, selection and the tree diagram’s own zoom stay in place.

**File → Scan a remote folder (SSH)…** measures a folder of another computer through the system’s OpenSSH client at its fixed place. Only keys or an agent are used (`BatchMode`), the host’s key must already be known (`StrictHostKeyChecking=yes`) and all forwarding is off, so FileTree never sees, asks for or keeps a credential; your own SSH configuration still applies. The SFTP subsystem is asked only to list folders and describe entries: no remote command runs, no file is opened and links are not followed. Folders that cannot be read are counted. The result shows the 200 largest files as text and saves as a folder tree (JSON) for **Compare computers…**; it never becomes entries in the window. Sizes are file sizes, as SFTP does not tell disk usage. Host, user, port and folder are remembered.

**Clean up → Duplicates → Similar audio and video** lists candidates that may be the same recording, from their headers alone: MP4/MOV/M4A, Matroska/WebM, AVI, WAV, FLAC, MP3 and Ogg/Opus. Lengths must agree within the chosen seconds, and either the title (or the file name without numbering, brackets, years and resolutions) is the same, or both are videos of a minute or more with the same shape and length. No frame is decoded, no extra package is needed, and results are candidates only: there is no keeper choice, estimate or automatic selection. Changed, linked and online-only files are skipped.

Right-click one scanned folder → **Archive to ZIP…** packs it into a new ZIP file. The folder must be exactly as scanned, before and after packing, without links, files kept only online, special files, named data streams or names a ZIP cannot keep; the target may not exist or lie inside the folder. Every member is read back and compared by SHA-256 with what was read from its file, and only then does the archive appear under its name; stopping or failing leaves none. A ZIP does not keep owners, permissions or extended attributes. **Move the original to the Recycle Bin…** becomes available afterwards, checks that the archive is still the verified file and then asks the ordinary Recycle Bin questions.

**File → Compare computers…** puts up to 16 folder trees (JSON) exported on other computers side by side: each folder’s size in every scan and the difference, matched by the path below the scanned folder, down to the levels you choose. Scans can be renamed and removed, the table sorts and copies, and the result saves as CSV (exact bytes) or HTML. Only recorded numbers are used; nothing can be opened, moved or removed from here, and unreadable files are named without affecting the others.

**Tools → Development tools…** lists what Docker, Podman, pip, uv, conda, npm, Yarn, pnpm, Cargo, rustup, Go, Gradle, Maven, NuGet, Homebrew, Xcode, Hugging Face and Ollama keep in the scan on screen, recognised by the ends of their folders’ paths, with each tool’s own command to look and to clean up. FileTree only copies a command; you run it in a terminal yourself. Tools that expire their caches by themselves show no clean-up command.

**Help → Find a command…** (`Ctrl+K`) lists every menu command; type words of its name, menu or explanation, move with the arrow keys and press Enter to run it exactly as its menu entry would. **Options → Keyboard shortcuts…** changes the keys of menu commands: one key with Ctrl, Alt or Meta, or a function key. Keys used twice or needed elsewhere are refused; removing entries, stopping and quitting keep theirs. Choices are remembered and apply in every tab; a broken saved choice is ignored.

**Details → Preview contents** (off by default) shows the selected file: a picture up to 32 MiB, the first 64 KiB of UTF-8 or marked UTF-16 text, or the first 200 members of a ZIP, 7z or RAR file from its directory, without extracting anything. It is read on a worker after a short pause, only while Details is open, and only when the file is still the scanned regular file; links, files kept only online and changed files are refused, and the file is checked again after reading.

**View → Theme → High contrast** uses white text and edges on black with a yellow accent. **Accent colour…** replaces the system’s accent in every theme, shifted until it keeps its contrast; **Use the system’s accent colour** returns to it. **Chart colours for colour-blind viewers** gives file types colours that stay apart with the common colour-vision deficiencies (after Okabe and Ito), also in legends, bars, reports and exported charts. All three are remembered, are in Settings and are part of exported settings.

**Search → Custom ranges** also takes conditions on names, owners and depth: read the box as a regular expression, leave out names (an excluded folder goes with everything in it), part of an owner’s name or identifier (files of scans that recorded owners) and a smallest and largest depth below the scanned folder. Each is listed above the results and can be removed on its own; saved searches keep them. Regular expressions ignore case and may match anywhere in a name; patterns that could take exponential time — repeats inside repeats, alternatives inside repeats, look-around, references, or too many open-ended parts — are refused with a message, so a search can never freeze the window.

**Tools → Check for problem files…** surveys the scan on screen for empty files, dead symbolic links, junctions and Windows shortcuts, paths of 260 characters or more (Windows) and names Windows does not allow. Links are read without being followed and shortcuts only when they are stored here and at most 1 MiB; a target on a network, a volume name or an absent drive stays unknown. Each kind lists its first 1,000 entries with complete counts; nothing is changed, and a double-click selects the entry in the tree.

**Options → Clean-up policy… → Your rules…** adds clean-up rules of your own: folders by the end of their path (`Cache`, `MyApp/logs`), files by name (`*.bak`), optionally only directly inside a named folder, and a minimum age. They are data: their finds are always for manual review, never selected in bulk and never proposed by background scans, and protected, program, profile and Windows-managed places, or folders holding one, are left out whatever the pattern says. A pattern needs at least three letters or digits. Saving still requires the policy preview; the policy file becomes version 2 only when it holds rules of yours.

**Colours → By change** (Treemap and Sunburst) colours each folder by how it changed since the saved scan on the **Changes** tab: new, grew, shrank (over 25% in a stronger colour) or unchanged. Files take the colour of the folder that holds them, because saved scans record folders. Orange and blue are used so colour-blind viewers can tell growth from shrinking; without a comparison everything is grey and the legend says so.

**Options → Settings…** (`Ctrl+,`) shows every setting in one window with a search box. Each box and list is the menu entry itself and applies at once; buttons open the existing windows for skipped folders, scan threads, presets, budgets, background monitoring, the clean-up policy and history. **Export settings…** writes appearance, scan choices and skipped folders to a JSON file; **Import settings…** checks every value, refuses the whole file if one is unknown or out of range, lists what would change and asks first. Recent folders, presets, templates, budgets, background scans and window positions are not included; the clean-up policy keeps its own previewed import.


The new `multi_scan.scan_roots(paths, ...)` core API scans up to 256 explicit roots under one virtual root. Duplicate/overlapping ordinary paths are collapsed; separately selected mount scopes stay independent. Each child keeps its actual absolute source path, while the virtual `Node.path` is `None` and grants no filesystem operation or OS-capacity authority. Failed/pending roots retain incomplete coverage; cancellation joins active crawlers and preserves partial data. Optional hard-link counting is applied once across all observed roots. JSON marks the virtual root explicitly, saved comparisons preserve it, and CSV/report root paths stay blank. History requires individual source roots. Use **File → Scan several folders…** to capture a folder list, or **Scan all drives** on the welcome page to capture currently ready drives. Combined results support charts, search, comparison and exports; source-changing actions are disabled. Rescan reuses the captured source list, and history stores each actual source separately. CLI `scan ROOT --also ROOT` accepts repeated `--also` arguments; its scan record has `root: null`, actual `roots`, and unknown combined OS capacity. Single-root scans keep their normal behavior.

Read-only virtual-disk discovery merges Windows `\\?\UNC\server\share` registrations with the corresponding ordinary `\\server\share` recorded path, and likewise handles extended drive paths. Original captured paths and source proofs are retained. Volume-GUID/device prefixes remain explicit; this matching grants no file-operation permission and does not establish real UNC connectivity or allocation behavior.

**Options → Check for updates daily** is on by default. Thirty seconds after a normal GUI launch, an owned background check asks only `https://pypi.org/pypi/je_file_tree/json` over verified HTTPS for release metadata; this is FileTree’s first automatic network call. No scanned paths or file contents are sent. A newer stable release adds a nonmodal PyPI link in the status bar; updates are never downloaded or installed automatically. Turn the option off to stop scheduling and discard pending replies. A persisted, cross-process claim limits attempts, including failures, to once per elapsed 24 hours. CLI, Python scanning and window construction do not start checks. Replies are capped at 2 MiB, redirects are refused, network reads have timeouts, and closing joins the current request. Offline failures retain diagnostic state without interrupting scans.

The application opens independent **scan tabs**. Use **New scan tab** or `Ctrl+T` for another drive/folder, and `Ctrl+W` to close the active tab (closing the last tab exits). Up to 16 tabs can scan concurrently; each owns its tree, result views, filters, workers and history capture. Closing one joins its own workers; Quit joins every tab. Language changes apply to all tabs. Source-operation reviews, Trash, Undo, copying, renaming, hard-link replacement, compression and disk compaction share one busy guard across tabs; snapshots and approvals are still rechecked separately for each source. Combined roots remain one read-only tab. Scan concurrency and gentle priority apply per tab, so reduce workers or enable gentle scanning when running several scans. The `create_window` Python integration still creates one window; the GUI entry point uses `create_workspace`.

In Folder budgets, arrow keys select a rule and Tab leaves the table for the editor. Opening or expanding search reveals the focused name field even after scrolling. Date calendars keep every week visible; Escape cancels the date draft. Closing search cancels pending text input before it can start another search.

- Live cleanup reuses unchanged folders. It rechecks affected folders for built-in rule changes and runs a full analysis when exclusions, custom rules or age thresholds require it.

- Open Options → Background tasks to see every running task in one list with progress, speed, time left (shown once the speed is steady), priority and why a task waits. Pause, stop, rerun or stop all from there, and choose live, balanced, power saving, manual or paused updates.

- Search cleanup rules, preview paths and size changes, and export your policy. New manual rules cover Teams, Battle.net, Unreal, Unity, Godot, Deno, Gradle and Android build caches. Manual rules also cover Telegram Desktop caches (only with the cache database present) and OBS logs; Resolve CacheClip and Dropbox .dropbox.cache folders are listed for information only, and so are LINE's chat pictures and files (`AppData\Local\LINE\Cache`, which may not download again) and the previous version its updater keeps (`LINE\bin\old`); LINE's WebView2 caches under `AppData\Roaming` are suggested like other WebView2 caches (checked on LINE 26.7, 2026-12-18). Suggestion filters skip chosen extensions (also inside suggested folders), entries below a size and each rule's newest entries.

- Media analysis reuses validated headers during this session. Compare files across folders or drives by content, names, size, suffix or sampled video frames. Frame sampling needs FFmpeg. Similarity is for review only.

- The scan overview shows disk use, free space, clean-up suggestions, extra copies and problems. Search and sort suggestions, then use Select for batch changes or Review all to inspect visible items. Adjust table spacing under View and right-click column headers to choose columns.

- Application usage shows storage by source and folder growth between comparable saved scans from the past 24 hours.

- Recent actions shows UTC monthly and batch totals, free space before and after a move, and CSV export. Eligible failed moves can be reviewed again.

- Opt in to daily, weekly or monthly background scans. Set idle and power conditions, alerts for folder budgets or cleanup amounts, and optional local CSV reports. Scans never delete files.

- Options → Local scan index lets you keep media headers and hash hints, set a storage limit, or rescan the last indexed folder at startup. The previous counts remain unverified until a fresh scan.

- In the media file list, switch to Thumbnails or select one or two files to inspect and compare their technical details. Extra video properties require FFprobe.

- Choose 1, 7, 30 or 90 days or custom dates in App storage to rank folder growth by app. Inspect runtime versions and unmatched profiles. Check local Docker image, container, volume and build cache totals on demand.

- View → Interface mode offers Simple, Standard and Advanced layouts with separate navigation preferences. Smart cleanup remembers unchanged checks across filters. Hidden and protected rows stay out of review. Pause active analyses from Background tasks or the media dialog. The scan dashboard shows eight cards (space used, can be cleaned, duplicate copies, pictures and videos, large files, changed this month, problems, waiting for review); each opens its page or tool in one click. Previous/next page buttons and Alt+Shift+Left/Right step through visited pages, and the navigation also lists duplicates, pictures and videos, the review queue, scan history and background tasks. Background tasks, scan history, pictures and videos and the review queue open as pages of the workspace. While the pictures and videos page is open it holds the scan, so new scans and file operations wait until you close it. The review queue page lists what is waiting, removes entries from the list or clears it, and **Review and move to the Recycle Bin…** opens the usual review and confirmation. The sidebar starts with the overview and groups pages under Browse, Analyse, Clean up and Tools. Standard shows the everyday pages and keeps the others in the page menu and Ctrl+K; a page opened from a menu shows in the sidebar while it is open. During a scan, a command that has to wait says so in the status bar; Drive overview, Physical disks and Help open meanwhile, and Help no longer blocks the window.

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

- Compare up to three copies. Lock the left copy as a reference and enable picture previews to zoom and scroll together.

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

- In Background monitoring, turn on mount notifications to hear about volumes that appear after the first check. This local preference stays out of schedule exports.

- Set a high, normal or low priority for each schedule. Ready schedules of equal priority take turns. Import previews show the priority before you replace the draft.

- Apply a general, gaming, development, media or advanced preset to edit frequency, priority and report columns. CSV and HTML export remains a separate choice.

- When you scroll the media gallery, offscreen thumbnails drop out of the queue. Reading resumes on visible items when scrolling stops.

- Smart Cleanup keeps groups collapsed across filtering and follow-changes updates, even while another tab is open. When a focused file stays inside a closed group, focus returns to its heading and unchanged checks are retained.

## Features

The welcome page groups folder/drive scanning, drive cards with a drive icon, drive tools, **Quick access** cards for your common folders (Home, Desktop, Documents, Downloads, Pictures, Music, Videos) and recent folders as icon cards in a scrollable layout; one click scans any of them. The path toolbar has an explicit **Scan path** button; Enter uses the same enabled action, and empty input cannot start a scan. Results show four counters for logical size, recorded allocation, files and folders, with an explicit live/finished/incomplete state and a shortcut to unreadable entries. Recorded allocation may be estimated or shared; it is not a savings estimate. Scan exclusions and mount boundaries still apply after completion. Choose an analysis in the list under the folder tree, or the dropdown in a narrow window; keyboard navigation and existing menu shortcuts select the same views. The selected-folder list scope remains available above the views. During scanning, elapsed feedback continues between worker replies; Pause stops the activity animation, while Stop explains that current filesystem calls may need to finish before partial results appear. Full current paths remain in tooltips. New labels follow all five languages, size units and System/Light/Dark palettes. The page has three panes like File Explorer: the folder tree and the views on the left, Folder contents or the chosen view in the middle, and the totals, highlights and Details on the right. The saved split is restored when reopening (a two-pane split saved by earlier versions is ignored); first-display defaults do not replace it, and no pane can be collapsed. Folder columns keep the nearest folders when a path is shortened, and empty lists say why (a complete scan with no unreadable entries, or nothing matching a filter). Drive rows show their root in native form and the used share in the bar’s tooltip, and the bar turns red below the configured free-space threshold (10% by default). See the [UI and UX design](ui-ux.md).

Closing a scan tab or quitting cancels pending work and keeps the Qt event loop running while current filesystem calls finish. The closing status stays visible; the tab and its workers are retained until fully joined. Paused scans are released for cancellation, exports finish, and late source-operation errors remain visible. Windows UAC identifies the executable being elevated: running Python source displays Python/pythonw, while a compiled FileTree executable identifies FileTree. The administrator actions explain this difference. A window title or shortcut cannot rename the Python UAC prompt; signing and publisher verification are separate.

**Options → Scan workers…** sets concurrency from 1 to 32 for new scans and branch rescans; the existing default remains up to 4 (bounded by CPU count), and invalid stored settings use that default. Running scans retain their workers. Slow shares may benefit from more concurrency, while disks/servers can slow down under excessive load; choose based on your environment. On Windows, paste an absolute UNC path such as `\\server\share` using your current account's permissions. Denied/disconnected branches remain incomplete. The welcome page includes this hint. Native disposable loopback SMB validation matched the local tree through UNC and a temporary mapped drive at 1/4 workers, with matching share-root allocation units. Denied branches and a mid-scan disconnect retained incomplete coverage without empty-folder cleanup proposals; exact owned ACL restoration and source identity/content preservation passed. This is not a slow remote-link throughput result; that measurement remains pending. Evidence: [native SMB proof](updates/share-20261009-native.json).

**Options → Adjust scan threads to storage and CPU load** is on by default for new folder scans. The ceiling is the selected worker count, capped at 2 for HDD, USB and removable drives and 4 for network drives and non-NVMe SSDs. NVMe and unknown storage retain the selected ceiling. CPU load can reduce concurrency to one. FileTree compares processor use twice a second and changes the count one thread at a time; its own work is not counted as another program's. The count is not raised past the chosen number because more threads did not make scans faster when measured: 696,000 files took 12.1 s with 4 threads and 12.7–13.5 s with 8. With five other processes each keeping a processor busy on an 8-processor computer, the same scan read with 3 threads and took 23.4 s instead of 20.5 s. Windows and Linux are supported; on other systems the count stays at the chosen number. The setting belongs to this computer: presets, workspace templates and the command line do not carry it.

**Options → Read NTFS drives from the file table** is on by default (Windows). When FileTree runs as administrator and the scan starts at a drive or folder on an NTFS drive, it reads the drive's master file table in one pass instead of opening every folder. Measured on a 237 GB system drive with 1.1 million files: the folders were read in 10.7 s instead of 41 s, and results were ready in the window after 16–20 s instead of 30 s. A folder with 687,000 files took 7.0–8.7 s instead of 12.7 s. Reading the whole table takes about 2 s on that drive whatever the folder, so a small folder is listed instead: FileTree first lists the folder quickly and uses the table only when it holds 20,000 entries or more, or when that first pass takes longer than half a second. A drive root always uses the table. Any other scan lists folders as before: a network share, a drive that is not NTFS, FileTree without administrator rights, or a scan with Windows owners or exact allocation turned on. **Rescan this folder** on one folder of a finished scan also lists it, so it shows what has just changed. The table on disk can be a few seconds behind, so a file that is being written may show an older size. The table also names what Windows will not list for your account, such as the contents of `System Volume Information`; those entries are shown with their sizes. Nothing changes for file operations: before every move, deletion or other operation FileTree asks Windows about the entry again and refuses it when it differs from what the scan recorded. Rescan that folder to record it afresh. Of 1.42 million entries compared on that drive, 323 differed from a scan that lists folders, in size or modification time. The setting belongs to this computer and is not carried by presets, workspace templates or the command line.

The hosted Windows SMB validator retains ordered disconnect-helper steps, exit/timeout status and bounded stdout/stderr in `windows-share.json`, including failed attempts and later verification refusals. It keeps the 30-second deadline and exact ownership checks. A healthy retry or modeled timeout does not identify the cause of a native wait; use a reproduced native step trace.

The separate mocked PowerShell helper tests save startup, module-import, source-parse, helper-extraction and case phases with runtime, actual exit/timeout and bounded outputs. Windows CI always preserves these JSON files for seven days as `windows-mocked-share-script-<python>`, including failed tests. The 20-second deadline, single attempt, module isolation and exact ownership assertions remain. A missing entry marker only means none was captured; a successful run does not explain an earlier timeout. These tests never create a real share.

**Recycle Bins…** on Welcome, Clean up or the View menu reviews drive totals. On Windows, select one local drive and choose **Empty selected drive's Recycle Bin…**. Two questions show the drive, reported bytes and item count and explain permanent deletion. The worker queries totals again and refuses changed totals or incomplete inventories, then calls `SHEmptyRecycleBinW` for that explicit drive. This is a permanent-delete exception limited to the current user's OS bin; no arbitrary path or all-drive scope is accepted. Native emptying cannot be canceled after it starts; Stop/close and activation are disabled until it returns. Items arriving during the OS operation may also be removed. Errors can leave partially emptied bins and are reported alongside refreshed totals. Capacity/bin metadata refreshes afterwards; rescan for an updated main tree. macOS uses the separately reviewed Finder-wide operation described below. Verification never empties a real user bin.

On Linux, the same button first inventories recognized current-user freedesktop Trash on one canonical mounted volume, on a cancellable worker. Two default-No questions list each exact `files` and `info` path, logical payload bytes, top-level items and irreversibility. Only complete private current-uid scopes with matching receipts are accepted; links in scope directories, foreign owners, special entries, missing/orphan receipts, mount boundaries and oversized inventories are refused. Immediately before removal the worker re-derives and compares the complete approval. Descriptor-relative removal never follows payload links or uses the receipt's original path; OS-bin directories remain. Changed entries are skipped; concurrent changes or permission errors may leave partial results, whose removed count and errors remain visible. Stop/close cannot interrupt active emptying. Capacity/bin rows refresh; the old main capacity ledger is discarded and a rescan updates the recorded tree. Native Linux validation runs only on a fresh ext4 image in a private mount namespace, keeping outside link targets unchanged; no real user bin is emptied. Native macOS validation remains outstanding.

On macOS, the unelevated process uid must match the primary logged-in console user; root, switched/unknown users and elevated identities are refused. The account home comes from pwd, independently of HOME. **Empty Finder Trash on all mounted volumes…** reviews the current user's whole Finder Trash, regardless of the selected row. An owned cancellable worker asks Qt for every mounted root, rejects unavailable/omitted/oversized inventories, and surveys the private current-uid home `.Trash` and mounted `.Trashes/<uid>` without following links. Physical scopes are deduplicated, total metadata is bounded to 100,000 entries/128 levels and failures disable approval. Two default-No plain-text questions list scopes, mounted roots, logical bytes/items and irreversibility. The worker compares a freshly derived full approval before running only `/usr/bin/osascript -e 'tell application "Finder" to empty the trash'`, without a shell or path interpolation, and awaits application responses. Finder affects all mounted bins and may remove new arrivals; active emptying cannot be canceled. Automation permission, OS errors or remaining/inaccessible contents stay visible with refreshed metadata; Finder may still be working after an error. The old main capacity ledger is discarded; rescan for current tree data. Tests use disposable POSIX fixtures and mocked Finder execution, and never empty real user Trash. Native macOS permission, APFS, multi-volume and Finder behavior remain unverified because no Mac is available.

Welcome shows a bin size/item label beneath each ready drive; Clean up shows the current scan's drive. Labels initially say **not queried**. **Refresh bin totals** queries a read-only snapshot on a cancellable worker (up to 256 ready roots, prioritizing the scan's drive); labels also refresh after a Trash operation or closing the bin manager. Missing scopes stay unqueried; partial failures show **total unknown**, known bytes/items and a plain-text error, never an empty total. POSIX sizes are logical payload bytes, with overlapping scopes possible; do not sum labels. Formatting follows the selected unit/language. New full scans discard pending replies and reset the Clean-up scope; closing joins outstanding queries. These labels do not create cleanup suggestions or change the recorded tree.

**View → Drive overview…** or **Drive overview…** on the welcome page lists up to 256 ready mounted volumes with complete counts, filesystem names, total/used capacity, an available-space bar, allocation unit, Recycle Bin bytes and item counts. Double-click scans the root; Ctrl+C copies rows. A cancellable worker refreshes the OS values and queries bins without opening payload contents or modifying entries. Available space can exclude reservations/quotas, and repeated mounts can share capacity; do not sum rows. Windows cluster queries retain unknown results instead of using the scanner's fallback estimate. POSIX units use filesystem fragments, not Qt's optimal transfer block size. Windows bin totals come from `SHQueryRecycleBinW`; Linux covers the home freedesktop Trash and mounted-root user bins, macOS the user's `.Trash`/`.Trashes`. POSIX amounts are logical payload bytes, excluding directory/receipt metadata and shared allocation; failures show an unknown total plus known bytes. macOS native validation remains pending. Stop/close joins the worker after current OS calls; it discards canceled replies. Emptying bins remains separate from this read-only overview.

Drive overview also has a **Free-space forecast** column: a small line of recent used space and a text such as *About 2.0 GB per day — full around 2027-02-22*, *not full within 5 years*, *Not growing* or *Not enough history yet (needs a few days)*. The tooltip gives the number of samples and days behind the estimate; it is an estimate, not a guarantee. FileTree records one used/total sample per drive when the overview opens, at most one every 3 hours, and needs at least 3 samples over 2 days. The rate is the median slope of the last 30 days, so one large download that is deleted the next day barely moves it; under 1 MiB per day counts as not growing. A drive whose total size changes by more than 1 % starts a new series. Untick **Record used space for the forecast** under the table to stop recording: nothing is then read or written and the column says recording is off. Samples are kept in `forecast/volumes.json` in FileTree's application data folder: at most 400 per drive (older history is thinned) and 256 drives. A damaged file is replaced by an empty one; a file from a newer FileTree version is left untouched and reported. There is no clear-history action. The Recycle Bins dialog does not record or show the forecast.

**View → Physical disks…** lists every physical drive: device name, model, SSD or hard disk, connection (NVMe, SATA, USB…), partition table, size and health. Serial numbers are never shown. Selecting a drive shows a plain-language health line, temperature, wear and power-on hours when the system reports them (or why they are missing), a to-scale bar with one block per partition and a partition table with type, label, drive letters or mount points, file system, start and size. The view is read-only: FileTree never formats, partitions or changes a disk. Refresh reads the drives again on a cancellable worker; the action is unavailable while a scan runs. On Windows the query uses the system PowerShell storage commands (about 6 s on the measured laptop) and four buttons open Disk Management, Optimize Drives, Disks and volumes settings and Storage settings; Windows shows its own consent prompt where those tools need one. Without administrator rights some counters are missing; FileTree explains this and never asks for elevation. Linux reads `lsblk` or `/sys/block` and reports health as unknown because SMART needs root tools that FileTree does not run; macOS reads `diskutil` and omits disk images. Partition type names come from the operating system and are not translated.

**File → Export → Scan report (HTML / Excel)** saves the whole recorded scan, regardless of current filters or chart navigation, through a cancellable modal worker. Both formats include summary/coverage, largest folders, largest files, extensions, categories and modification-age lists; headings show displayed/total counts. Largest folders overlap; sizes/counts are raw bytes/numbers, allocation remains estimated, and incomplete scopes are marked. Folder/file lists keep 1,000 rows each and extensions 10,000. HTML embeds whole-root Treemap, Bars and Sunburst PNG captures with bounded geometry; it has no scripts, external assets or network requests. Excel uses a worksheet per list with frozen headers and filters, escapes formula-like text and XML controls, caps cells at 32,767 characters and stores integers of 16 digits or more as exact text. Stop/close preserves an existing target until successful atomic replacement. `openpyxl` is an installed application dependency; report generation reads no original file contents.

**Tools → Projects and rebuildable data…** surveys the recorded scan on a cancellable worker, retaining the largest 1,000 recognized projects and managed stores with complete counts. It separates known logical bytes into **Source / other**, `.git` and **Rebuildable data**, alongside recorded allocation and coverage. Source / other includes unclassified data; nested projects overlap and their rows must not be summed. Git pointer files omit external metadata. Python/conda environment markers and project manifests share the conservative Clean-up recognizers for environments, `node_modules`, Rust output and project-local Gradle data. Double-click selects the project in the tree; Ctrl+C copies rows. **Review eligible rebuildable entries** sends up to 1,000 entries to the existing reviewed Recycle Bin workflow, honoring minimum age, coverage, rule settings and exclusions. Stopped scans cannot propose entries. Generated data can contain custom files and needs manual review. Standalone environments, Maven `.m2`, global Gradle caches and Docker data are identified separately and are not presumed disposable; no cache purge or Docker command runs.

**Tools → Git history…** inspects the selected working folder (or a selected file's folder) with `git rev-list --objects --all --no-object-names` and `git cat-file --batch-check`. Use it when `.git` dominates a project. The cancellable, 120-second worker keeps the largest 1,000 reachable object IDs, types and **uncompressed lengths**, plus complete counts; bounded pipes avoid buffering the whole history. Ctrl+C copies rows. `git count-objects -v` identifies loose objects that gc may consolidate, but all-ref reachable objects stay and actual savings remain unknown. Git ownership checks are retained; optional locks, automatic maintenance, filesystem-monitor hooks and lazy fetching are disabled. No repository data is modified, gc is never run, and missing objects are not downloaded. An installed Git supporting `--no-lazy-fetch` is required; older/missing Git reports an error. Object names are omitted because Git's name hints can be ambiguous and alter newlines.

The **Filter expanded folders…** box above the tree matches names without regard to case only below folders already expanded. A cancellable background query keeps matching rows and their ancestors; collapsed contents are not searched. Clear the box to restore the tree and expansion state. Selecting a hidden target in a chart/list clears the filter so the target can be shown. Source/proxy mapping preserves selection, sorting, persistent indexes and live updates; totals, charts and exports continue using the complete scan.

**File → Compare two folders…** independently scans two live folders on a gentle worker and shows exact relative paths, only-left/right entries, different types/sizes/times, and each side's metadata. Unicode and case are matched exactly; links are never followed and missing entries beneath unreadable folders remain unknown. Equal metadata is **contents not verified**. Select pairs and choose **Verify selected contents** for complete, snapshot-guarded hashes with Stop; changes, read errors and known cloud placeholders remain unavailable. A hash result describes the verification time. Ctrl+C and atomic CSV export cover the displayed rows (up to 10,000; the total count and incomplete coverage are shown). This comparison is read-only and provides no synchronization action.

**Tools → Cloud and special files…** inspects recorded metadata on a cancellable worker, showing the largest 1,000 matches with complete matching counts/totals. Recall/offline attributes can describe OneDrive, Dropbox or another provider; the provider and local-content proportion are unknown. **Full content size** is the logical length including online content, while allocation after downloading remains unknown. The list also identifies Windows compressed/sparse flags; allocation below logical size without those flags keeps its cause unknown (it can be sparse, compressed or resident). Recall/offline zero allocation is the scanner's estimate. Incomplete coverage and unavailable metadata are shown. This view opens/downloads no content, adds no per-entry scan fields, and supports sorting, Ctrl+C and double-click to select the entry in the tree.

NTFS named-stream research is available separately on Windows with `python tools/measure_streams.py <folder> --entries 10000 --repeats 5`. It times a normal scan of the entire folder, then a bounded additional metadata survey of files and directories, and prints JSON. It excludes reparse entries, reports failures as unknown and never opens stream contents; named stream lengths are logical bytes, not disk allocation. The 2026-10-07 source-checkout sample found none among 9,749 entries; the extra survey cost 1.694 s versus a 0.466 s scan (five-run medians, including two identity checks per entry). This sample is not drive-wide prevalence evidence; normal scans remain unchanged.

On Windows, **Options → Explorer integration…** adds or removes **Scan with FileTree** in your account's Explorer folder menu (Windows 11: **Show more options**). It is off until you save it, requires no administrator rights, and refuses to overwrite or remove an unowned registration. Register again after relocating the executable or source checkout. The entry uses an absolute, quoted launcher, so a source copy works from Explorer's working directory too. FileTree's entry context menu also offers the native **Properties** dialog on Windows.

Explorer integration settings read and save in the background. Save and the checkbox stay disabled while the current request runs. Opening the dialog or canceling before Save makes no changes. Once Save starts, closing waits for it to finish and does not undo it; the window keeps processing events. Read failures leave Save disabled. Save failures remain visible in the dialog and allow another explicit Save.

- **One click to start**: pick a folder, click a drive, drag a folder onto the window, or paste a path.
- **Parallel, and live**: several folders are read at once; a two-million-entry Windows system drive
  took about 208 seconds with file-identity snapshots and two workers. The tree fills in while the scan runs,
  biggest folders first, and Stop keeps
  what was read so far.
- **Folder tree** sorted largest first, with the space each entry takes on disk, a bar showing its share of
  its folder, file and folder counts, and the last change inside it.
- **Chart**, four ways to see a folder, switched in the corner of the tab (the treemap first): the **treemap** (every file
  a rectangle sized by the space it takes; a folder's files too small to see share one hatched tile), **bars** (one bar per entry of the folder, largest first, with
  its size and share: easiest to read exactly) and the **sunburst** (the folder in the centre, each deeper
  level a ring: the whole hierarchy at a glance), and the **tree diagram** (expandable folder branches,
  left-to-right or top-to-bottom, with size and parent share on each card). Click to find an entry in the
  folder tree, double-click to focus a folder; all four views follow.
- **Largest files**: the 1,000 biggest files anywhere in the scan, with a filter box.
- **Search** (Ctrl+F): find files and folders by name, or by a pattern such as `*.mp4`, anywhere in the scan.
- **Clean up**: suggestions of what can usually go — temporary files (including stale subfolders and files inside an
  active system Temp folder), stale Git worktrees (linked worktree checkouts untouched for days, excluding Git
  submodules and normal repositories), AI tool temporary files and caches (Claude, Codex, Gemini/Antigravity, Cursor,
  Windsurf, Copilot, Aider, LM Studio, Ollama logs/updates, ComfyUI temp, Torch/Triton/Playwright caches; model weights
  and settings stay out), old app logs and updater leftovers (SquirrelTemp, `*-updater`, store app `TempState`, IDE and
  Docker logs), browser caches, application caches (VS Code, Discord, Teams and other Chromium-based programs, Spotify,
  game launchers), graphics shader caches (NVIDIA, AMD, DirectX, Steam), development tool caches (JetBrains, Xcode, Go,
  Visual Studio C++, Bazel, sccache, Cypress, Puppeteer), crash dumps and error reports, package caches, build output
  that can be rebuilt (including `.next`, `.nuxt`, `.turbo`, `.nox`, `.dart_tool`, `cmake-build-*`), old installers in
  Downloads and empty folders — grouped, with what deleting each kind does. Flagged entries and the folders containing
  them are also marked directly in the folder tree's **Removal advice** column.
- **Duplicates** (in *Clean up*): files with the same content, grouped, with the space the extra copies take; select the
  extra copies after explicitly choosing the kept copy, and move them to the Recycle Bin.
- **Compare with an earlier scan**: save a scan as JSON, and later see which folders grew, shrank,
  appeared or disappeared since.
- **File types** and **Age**: space used per extension and kind (pictures, videos, archives…) and by when
  files last changed; double-click a row to list its largest files.
- **Free space safely**: *Move to Recycle Bin* always asks first and never deletes permanently; entries
  are revalidated on a worker before moving; changed folders are offered for a rescan, never scanned unasked.
- **Export** the folder list or the largest files to CSV (opens in Excel), or the folder tree to JSON.
- **English, 繁體中文, 简体中文, 日本語 and 한국어**, switchable at any time; a built-in *How to use* guide.
- Links and junctions are listed but never followed, so nothing is counted twice and a link loop cannot
  trap a scan. Folders that cannot be read are listed under *Problems* instead of stopping the scan.

Cleanup suggestions and duplicate groups retain all listed members in their original order. Cell text is supplied when the view requests it, rather than creating four Qt items and formatting every file in advance. Groups still open together, and selection, context menus and activation use the original recorded Nodes. Explicit keeper labels remain bold and similar-photo previews retain their thumbnails. Captured membership stays fixed until results are replaced; this display work performs no source filesystem operations.

New or replaced grouped results expand together while retaining all listed members and their original order. For lists with uniform row heights, no supplied thumbnails and 500 or more groups, the window combines expansion display updates; it does not trim rows or load only visible files. Initial column widths, keeper markers and photo thumbnails keep their existing settings. Very large lists still need a full layout, so this does not eliminate every pause. Analysis and file-operation reviews keep their existing behavior.

When a background duplicate-space estimate completes, only the displayed group titles and tooltips change. Selected files, the current cell, collapsed groups, scroll position and column widths stay in place. Every captured member, oldest-first ordering and explicit keeper marker remain available; the updated checks still control bulk extra-copy selection. This update does not re-sort files or rebuild the list. New search results and pruning still follow their existing refresh behavior. An in-progress list export is canceled if the labels change, so it cannot mix old and new estimates.

In Clean-up suggestions, Exact duplicates and Similar photos, changing size units or language updates the existing grouped file rows. It keeps selected files, the current cell, collapsed groups and column widths, with scroll position limited by any viewport resize. Sizes, column headings, keeper names, group titles and explanations use the new preferences; photo thumbnails retain their existing icons and the 1,000-member display bound. Formatting does not re-sort the files or restart the search or estimate worker. Results arriving from a running estimate use the latest units and language. An in-progress list or clipboard capture is canceled if its display text changes, so it cannot mix formats.

Clicking **Keep selected copy** updates the old and new keeper labels and bold markers in place. Selected files, the current cell, collapsed groups and column widths remain available without re-sorting members or reloading the list. Old estimates and checks are cleared, and the existing worker recomputes them for the new keeper before bulk extra-copy selection is enabled. The original search result and captured member order stay intact. Status changes can resize the viewport; scroll position is retained within the new scrollbar limits. File actions keep their normal review and revalidation.

Select extra copies applies one complete row selection across eligible displayed duplicate groups. It preserves the current row, excludes every occurrence of each explicit keeper and skips blocked or missing check results. A missing keeper, or one outside the captured displayed group, cannot select the entire group. Existing manual selections are replaced together; running or unfinished estimates leave selection untouched. This changes selection only; the normal review and pre-operation checks still apply.

After review, batch preparation builds one identity set from the final checked selection. Cleanup and duplicate audit reasons and verified-copy receipts retain only those selected identities. Operation order and the original frozen receipt order are preserved. Unchecked entries leave the audit reason map; review rejection or unrelated copy proofs cannot queue a batch. Review, protected-folder questions, the default-No verified-copy Trash confirmation and source rechecks still apply.

When more than eight entries are refused before a Trash confirmation, invalidated while confirming, or reported skipped by the worker (or a notice exceeds 1,024 characters or contains markup-like filename text), a read-only Skipped entries table replaces the long warning label. It retains every entry in original order, with the full path and translated reason in the details pane and tooltip. Select rows and use the normal copy shortcut (Ctrl+C, or Command+C on macOS) for quoted tab-separated text. Closing the table grants no approval; remaining eligible entries still require their usual review and confirmation. Closing the owning window cancels pending clipboard capture and stops this pre-confirmation flow. Small batches with short plain paths keep their existing notice.

Large Trash failures also use the complete read-only report. Every failed path remains available in result order, with all observed process names/PIDs, incomplete-query warnings and exact open-file query errors in details, tooltips and copy output. Query observations do not establish the failure cause, and missing/partial visibility stays explicit. A short simple failure retains its existing notice; more than eight failures, more than eight observed processes, a query error, long text or markup-like text uses the table. Closing a report never retries a move or changes a process.

Result tables (including Problems, Search, Largest files, Changes, file types and age groups) calculate each row's sort value once per sort instead of repeatedly reading cells for comparisons. Sorting retains visible selections, filters and column indicators; replacing results reapplies the chosen column and direction. Names keep Qt's UTF-16 ordering, numeric columns use raw values, and equal values retain their previous row order. This sorts captured records only and performs no source filesystem operations.

## Install

FileTree runs on Windows, macOS and Linux.

**Windows, without Python**: download `FileTree-<version>-windows-standalone.zip` from the [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) page. Extract the **whole folder** and run its `FileTree.exe`; no Python installation is required.

Keep all DLLs, plugins and translation files in that folder. Move or copy the **whole folder** when relocating FileTree; its executable uses those files directly.

The release workflow also builds `FileTree-<version>-windows-x64.msi` from the complete
standalone folder. It installs for all users under Program Files, requires administrator approval,
adds a Start-menu shortcut and supports upgrades/uninstall through Windows. Installer CI checks
fresh disposable fixtures. The separate Desktop builds CI compiles the actual standalone program,
retains its ZIP/MSI and verifies installation, a package-version upgrade and removal against every
payload hash on a disposable Windows runner. Native checks passed for all 104 upgraded files,
the shortcut, source preservation and complete removal. The package upgrade adds a validation marker
to the same compiled payload; it preserves compiler output and never launches the app.
`tools/prepare_packages.py` generates winget, Scoop and Chocolatey review drafts from the exact
MSI/ZIP hashes and read-only MSI metadata. CI retains them; releases attach a package-drafts ZIP.
Local native winget validation passed. Drafts are unpublished and their release URLs require matching
published artifacts. Signing and store submission still require the owner's certificate/accounts.

Desktop builds CI also prepares a complete x86_64 Linux AppImage on Ubuntu 22.04 and an arm64 macOS
`.app` ZIP on macOS 15. Native extraction compares the complete runtime/bundle and preserves source
hashes/identities; the app is not launched. CI retains development artifacts and proof for seven days.
GitHub Releases include both packages alongside the Windows downloads. All three desktop builds
must succeed before publication. Developer ID signing/notarization and Finder/OS consent remain unverified.
Compiler runtime wheel locks cover native Windows/Linux/macOS while retaining exact versions and
hash verification. The macOS build draws a native multi-size ICNS without external PNG conversion. Packaging copies the compiler's `start_file_tree.app` to a separate verified `FileTree.app` in the ZIP.
See the [Nuitka guide](../nuitka.md) for native packaging commands. AppImage login registration uses the
original executable outside its temporary mount; keep that file at its registered location.

**With Python 3.11 or newer**, from PyPI:

```bash
pip install je_file_tree
je-file-tree
```

Or run it from a copy of the source:

```bash
git clone https://github.com/Jeffrey-Tool-Projects/FileTree.git
cd FileTree
pip install -r requirements.txt
python start_file_tree.py
```

`python -m je_file_tree` does the same.

On Windows, a copy of the source can also build the optional native folder reader, which makes scans about three times faster: with a C++ compiler installed, run `pip install setuptools` and `python setup.py build_ext --inplace`. `python -m tools.require_native_reader` tells whether it is in use. Without it FileTree scans in Python, with the same results. Version 0.2.9 and later include it already: the Windows package on PyPI (Python 3.11 or newer, 64-bit) and the released Windows program need no compiler. Setting the environment variable `FILE_TREE_NATIVE_SCAN=0` switches it off.

### Build a stand-alone program

To give FileTree to someone without Python, compile it with Nuitka into a program folder or a single
`.exe`: see [nuitka.md](../nuitka.md) for the commands and what each option does.

## How to use

1. **Choose what to scan**: click *Choose a folder…* or one of the drives on the start page, drag a
   folder onto the window, or type a path in the box at the top and press Enter. You can also start a
   scan from the command line: `je-file-tree D:\Projects` (or `python start_file_tree.py D:\Projects`).
   Dropping a folder scans it in place and accepts only the Copy action, preserving the source even when Shift requests Move.
2. **Watch it fill in**: the tree appears right away and the biggest folders move to the top while
   FileTree works; the largest files and file types follow when the scan ends. *Stop* (or Esc) ends the
   scan at any time and keeps what was read so far, marked as incomplete. While it runs, actions that read
   or change the scanned files (Move to Recycle Bin, Rescan, exports and the like) wait for it: using one
   says so in the status bar and next to the pointer instead of doing nothing. With many folders open the
   tree refreshes less often, so the window stays responsive.
3. **Find what takes the space**: the biggest folders are at the top of the tree. Open a folder with the
   arrow next to it, or explore the chart on the right. A folder with more than 2,000 entries shows them
   2,000 at a time, so the window stays responsive: click its last row, or press Enter on it, for the next
   ones. Picking an entry in the chart or a list shows the page it is on.

### Reading the results

| Where | What it tells you |
|---|---|
| Folder contents | Shown first, like File Explorer: the open folder's entries as **Tiles** (a card per entry with a large icon in its file-type colour, size, folder counts or last change, a share bar and the removal-advice dot) or, with the button beside Tiles, as **Details** with the folder tree's columns (size, on disk, share bar, removal advice…); the choice is remembered. They sit under Back, Forward, Up and the clickable path. Double-click or Enter opens a folder, Backspace or Up goes to the folder above, Alt+Left / Alt+Right walk back and forward. Picking a row selects it in the tree and every view, and picking in the tree opens the entry's folder here, so right-click, Delete and Details act on the same entries. Links to folders are listed, never followed |
| Folder tree | Size, *On disk* (the space really taken: whole clusters, so usually a little more; less for compressed files, nothing for files kept only online), *% of parent* (the share of the folder above), number of files and folders inside, last change |
| Chart | *Treemap*: one rectangle per file, sized by space used; each folder has a strip with its name and size, and tiles show their size. The files of a folder too small to see or point at share one grey, hatched tile (*12 more*, with their size); double-click it to show that folder on its own. *Levels* sets how many levels are drawn (2 at first, up to all), *Colours* colours by file type (the legend is under it) or by top-level folder. *Bars*: one bar per entry of the folder shown, largest first, with its size and share of the folder. *Sunburst*: the folder in the centre and each deeper level as a ring, the angles by size, each top-level folder in its own colour; click the centre to go up. *Tree*: expandable folder cards with allocated size and parent share; click the plus sign to open a branch or an “other folders” card to reveal more, choose horizontal or vertical direction, Ctrl+wheel to zoom and use scroll bars to pan. Double-click a folder to focus it and *Up* to go back; all four views follow the same folder, and FileTree remembers the chosen view and tree direction |
| Largest files | The 1,000 biggest files; type in the filter box to narrow the list, double-click to find a file in the tree. The bar behind each size compares it with the biggest file listed. **Removal advice** answers whether a file can go: *Cleanable* (a lower-risk clean-up suggestion that programs can recreate), *Check first* (a suggestion that needs your review), *Your call* (no rule covers it), *Keep* (part of the system, installed programs or their settings) and *OS-managed* (Windows manages it; FileTree never moves it). The tooltip gives the reason, the column sorts and the filter box matches its text. Search, Details and the largest files under Scan highlights show the same answer. It is advice only: protected places win over clean-up rules, and every move still goes through the review and confirmations |
| Search | Files and folders whose name contains what you type; a pattern (`*.mp4`) must match the whole name, several are separated by `;` (`*.iso;*.zip`); conditions under the box narrow it down or search on their own: larger or smaller than a size, changed within a week / month / year or not for one, two or five years, a file type, files only or folders only; a search can be saved under a name and chosen again later; the 1,000 largest matches are listed with the count and total size of all |
| Clean up → Suggestions | Built-in rules require age and path/project evidence. Tooltips explain risk and rebuilding; uncertain groups require manual review and start unchecked. Lower-risk caches can be bulk-selected for review; package stores are excluded. Options → Clean-up policy controls rules, ages and independent exclusions |
| Clean up → Duplicates | Find same-size files by head/full hashes (hard links count once); default minimum 1 MB. Choose the kept copy explicitly in each group, review its path and estimates, then select checked extras for Delete or separately review **Link the extra copies…** (no Trash copy; shared future changes). Changed, protected, unverified and hard-linked groups remain untouched |
| File types | Space per extension; choose a kind above the table to see only that kind, double-click a row to list the largest files of that type |
| Age | Space by when files last changed (within a month … over two years ago); double-click a row to list its largest files |
| Problems | Folders FileTree was not allowed to read; their contents are not counted |

**Customize your workspace.** Reorder home sections, compare folder growth and open pending reviews. Collapse the sidebar, tree or details independently. Pin frequent commands in Ctrl+K and search settings by keyword.

Home reads saved totals without starting a scan. Choose 7 days, 30 days or a custom range of local dates. Notifications and capacity reports compares recent and scheduled folders over 7, 30 or 90 days. CSV rates use the first and last complete scans with matching options. Weekly and 30-day values extrapolate the daily average. Session notifications include scheduled growth alerts when the configured MiB threshold is reached. Zero turns that alert off.

In Clean up, switch between cards and details, expand a group and check individual rows. Defer hides suggestions until the next analysis. Use policy exclusions for lasting changes. Compare paths, timestamps and optional previews before choosing a copy to keep. The earliest modification is a suggestion only. The keeper cannot be checked. Review the queue before confirming a move to Trash. The report separates estimates from observed free space and can recheck failed paths after a complete rescan.

Open Picture and video sizes and start reading metadata to group files by resolution and size. **Media details** — Filter by category, reason or extension. SVG canvases appear separately. Each hard link shows the path counted toward the total. Retry unresolved files after fixing access or adding FFprobe. Cancelling keeps previous results. Verified files with unknown resolution still count toward size. Rescan changed files. The page in the sidebar first says what it does; **Read pictures and videos** opens it, and while it is open new scans and file operations wait. An overview card opens it in one click.

Images can exceed 32 MiB. The reader checks headers progressively up to 4 MiB, using Pillow as a fallback. Some HEIC, HEIF and SVG files lack usable pixel dimensions. Video analysis tries built-in readers first. To extend support to WMV, FLV, MPEG and TS, put FFprobe on PATH before launching FileTree. The optional tool receives only the first 4 MiB of each candidate, so it may miss late metadata.

With automatic units, the media window shows sizes in MB. A fixed unit still applies to file sizes and totals. Nonempty files smaller than 0.1 MB display as < 0.1 MB.

A text-based TypeScript or Qt translation file with the .ts extension is excluded from video totals. The MP4 size reader seeks to track headers, skipping large sample tables. If FFprobe is absent from PATH, a source checkout also checks its own .venv (Scripts on Windows, bin elsewhere). A compiled app also checks its executable directory.

The archive tooltip shows declared expanded size. Folder age uses recorded access times, which some systems update infrequently.

Double-click a group or choose **View files**. Sort by name, size, resolution, modification time or full path. Use Ctrl or Shift to select files, then press **Delete** or use the Trash button. The media window closes before confirmation. Cancel to leave the files in place.

Each list above shows its rows as **cards** at first: a large icon in the row's colour (file type, age group, change, problem…), the name, the figures that matter and a share bar. The two buttons at the list's top right switch it to the table with all columns and back; each list remembers its choice. Both show the same rows with the same selection, so double-click, the context menu, Delete and Ctrl+C work the same in either.

Focus a list and press Ctrl+C (Command+C on macOS) to copy complete selected rows with headers in list order. Large selections and their quoted TSV text are prepared in small batches, protecting spreadsheet formula text. A new copy in any list replaces the pending request. Changes to displayed data or selection, an observed clipboard change, closing the view or its owner, explicitly hiding its top-level window, or quitting cancel preparation. Only the current complete result replaces the clipboard; canceled or partial rows never publish. Preparation can take longer than one bulk pass. Individual model calls, final string extraction and native clipboard access can still pause; an OS call already in progress cannot be interrupted.

### Freeing space

**Edit → Free up space…** (also a button on the Clean up tab) answers *I need this much back — what are my options?* from the scan on screen. Choose 1, 5, 10 or 50 GB, a custom amount, or *until the drive has X % free* when the scan knows the drive's capacity. The plan lists ranked steps with a size bar and a running total against the target: lower-risk clean-up suggestions first, then duplicate extra copies and suggestions that need a review, ranked by size. Large files that no rule covers come last as a separate *only if you are sure* list. Protected and OS-managed entries, scan roots and links are never proposed; duplicates are proposed only for groups whose kept copy you chose, and that copy is never listed. An entry is counted once even when it appears in two sources or inside a listed folder. Nothing is ticked for you. *Show in tree* selects an entry in the main window; *Review and move to Recycle Bin…* hands exactly the ticked entries to the usual review and questions, so the plan adds no other way to remove anything. Each step shows at most 200 entries and the options list 100. Sizes are estimates: hard links, compressed and cloud files change what is really freed, and space returns only after the Recycle Bin is emptied. The plan is not offered for multi-folder scans, and it fills in when the clean-up search finishes if you open it earlier.

**Delete permanently…** (Shift+Del, the File menu or the right-click menu of the folder tree, Largest files and search results) removes the selected entries without the Recycle Bin. It cannot be undone and no Undo is offered. FileTree asks every time: the question names the entries, their count and total size, says they do not go to the Recycle Bin, and has *No* as its default; Escape, Enter and closing it all mean No. System and program folders get their own question first, and entries that Windows manages are refused before any question. No setting skips the question, and it is never offered from the Clean up or duplicate suggestions: FileTree does not choose what to delete. Only what you approved is removed. Right before each removal the entry is compared with its scan record (kind, identity, size, times, attributes); anything changed, missing or replaced is left and reported. A folder is removed with what the scan recorded inside it: files that arrived later stay, and so does the folder that holds them. Links are removed as links and their targets are never touched; mount points and entries on another volume are refused. Windows read-only entries are refused too, unless you tick **Also delete read-only entries** in the question (offered for folders and read-only files, never ticked beforehand): then they are deleted as they are, without clearing their read-only mark first, and Recent actions records that you allowed it. Esc stops between entries. While it runs, a progress bar at the right of the status bar counts the removed entries against what the scan recorded, with a Stop button that does the same as Esc; a Recycle Bin move shows the same bar, counting the selected entries handed to the system (one entry shows a moving bar, since the system reports nothing until it is done). The deletion runs on its own thread: on 20,000 made-up files the window never waited more than 49 ms (measured 2026-12-03). A report lists every refused or failed path with its reason, the batch is recorded under Recent actions, and folders with refused or failed entries are offered for a rescan. On Linux and macOS another program could still replace an entry in the instant between the last check and the removal; on Windows the checked entry itself is the one deleted.

Right-click any entry to open it, show it in your file manager, copy its path, show it in the chart,
rescan that folder after changes made outside FileTree (the rest of the results stay), scan that folder on
its own, or move it to the Recycle Bin (the Trash on macOS and Linux). To move several entries at once,
pick them with Ctrl+click or Shift+click in the folder tree, the Largest files list or the search results:
FileTree asks once, listing them with their total size. It always asks before moving anything, and a move never
deletes permanently. System and program folders (the Windows folder, Program Files, programs' settings in
AppData, a user's profile folder, and their counterparts on macOS and Linux) are asked about twice, with the
reason; temporary folders and caches are not, since they are what a clean-up is for.

Before each move, FileTree checks the scan's file identity, kind, size and timestamps, current parents,
resolved protection and a folder's contents. Changed, missing or incomplete entries are skipped with
reasons; moved, skipped and failed counts are separate. *Stop* cancels remaining entries; parents
with skipped or failed entries are offered for a rescan. The status reports bytes moved: free space increases only after emptying the
Recycle Bin. Recording file identities costs additional scan time and memory, especially on Windows.

When a move fails, background diagnostics name observed programs and process IDs holding the files
open (Windows Restart Manager or Linux `/proc`). No program is closed automatically. Folder diagnostics
cover at most 256 scanned files; inaccessible processes, directory handles and other failure causes
may remain unknown, and an observed holder is not proof of why the move failed.

Clean-up group selection and *Review all* open one review queue before the existing confirmations. Every
path has its rule, reason, date, logical/allocated size, protection and consequence; the selected row's
full explanation appears below the table. Uncheck entries to keep them or open their containing folder.
Parent/child selections collapse to the outermost entry. The background estimate counts shared hard-link
allocation once and gives no recovery credit for a file whose other names remain. Recoverable file data
is a conservative range after emptying Trash; shared extents and directory metadata remain unknown.
The full recovery summary wraps below the table and stays visible as estimates and window width change.

**Edit → Recent actions** shows the latest 500 approved operations, including moves, skips and failures.
The journal keeps only time, original path, device/file identity, reason, outcome and the Trash
destination when Qt provides one; it never stores file contents. Atomic append-only JSONL segments
live in the application's local data directory under `journal/`, retained for 90 days / 50 MB.
Approval is written before acting; if it cannot be recorded, the move is skipped. A result-write
failure stops remaining moves where possible and warns that history may be incomplete. An
approved-only entry after a crash has an unknown final outcome. The CSV export replaces home-directory
prefixes with `{HOME}`; a recorded Trash destination does not guarantee restoration. Retention removes
only FileTree's own journal segments, never scanned files.

Rules explain their category, evidence, minimum age, risk and rebuild instructions. Recent or unknown
dates disqualify candidates; a folder uses its newest descendant (7 days for caches/builds/temporary
files/empty folders, 30 for package downloads/development tool caches/crash dumps, 90 for installers). Browser profiles,
package stores (`.m2/repository`, `.nuget/packages`, `.gradle/caches`) and bare cache/build names are
excluded: an application cache is recognised by the cache folders Chromium itself names (`Cache_Data`, `Code Cache`, `GPUCache`) or by its program's own path, never by a folder merely called `Cache`. Windows Update and Delivery Optimization downloads stay with Windows' own clean-up, since Windows manages them. Project outputs require manifest evidence; Python caches require generated-file evidence.
Temporary files, crash evidence, downloads, build output and empty folders use *Needs a closer look*, start
unchecked even when included via *Select all*. Even a lower-risk cache requires review and confirmation. In the review window, use Select all or Deselect all to change every checkbox before continuing.

The review window keeps *Continue* available while it estimates disk space: the plain line on top gives the entries, their size and that space comes back only when the Recycle Bin is emptied; hover it for the allocated, recoverable and free-space figures. When the entries are extra duplicate copies, the question names the copy each one leaves behind. Results open in windows titled *Not moved*, *Skipped* or *Changed since the scan*, and the clean-up page shows its coverage line only when part of the scan was skipped, denied or still pending.

**Options → Clean-up policy** enables/disables each rule, sets its minimum age and excludes absolute
paths or name patterns (one per line). Excluded descendants also prevent suggesting their ancestors
as a whole. Settings are independent of **Skip while scanning**: excluded clean-up data still counts
towards disk usage. Defaults preserve the built-in rules until edited. Preview on the current scan
shows candidates and logical bytes added/removed before Save; an edit invalidates the preview. The
policy is stored in QSettings and accepts validated version-1 JSON imports only (supported rule keys,
boolean flags, days 0–36500, exclusions). Invalid saved settings disable suggestions until reviewed;
manual risk cannot be downgraded, and no custom executable rules are supported.

### Seeing what grew

In the loaded-folder picker, Enter opens a folder; Use this folder confirms the current folder.

Use **Choose loaded folder…** to browse the current scan one level at a time, or **Return to root**.
The full folder path is copyable. The chooser pages through recorded direct folders without reading
source directories; Cancel keeps the existing query. Choose the last 30 or 90 days, all retained
history, or custom dates with optional endpoints and a calendar. Recent periods include today and
the preceding 29 or 89 local dates. Both endpoint midnights are converted separately across daylight
saving changes. Invalid input stays visible and receives focus when Apply is pressed.

Selecting a chart point selects the corresponding table row and shows its date, size, signed change
and exact bytes. Arrow keys visit every observation, including identical timestamps. Unknown sizes
occupy a separate marker band and break the line. Size and change have separate unknown reasons.
Changes use the window's size unit with exact-byte tooltips and accessible text. Empty history,
one observation, capped periods and incompatible records have separate explanations. Tab leaves each
table; arrow keys move within it. The full-root comparison tab retains its independent selection.

For a completed single-root scan, select a folder and open **File → Scan history…**. The root-relative
folder field starts at that selection; change it or leave it blank for the root. Enter optional local
start and end dates (`YYYY-MM-DD`, both inclusive), then press **Apply trend**. The table and chart show
each retained logical size and its change from the immediately preceding scan. The period net change
uses the actual first and last observations. The direct-child table includes direct files, and shows
up to 1,000 contributors with its total count. A capped period has no full-period net claim. Older
records without scan rules, incomplete scans, missing folders, damaged records and incompatible scan
rules or root identities appear as unknown; chart lines break at those observations. Select a retained
scan in the comparison table to use the existing Changes view.

**File → Scan history…** shows this root's retained size-over-time line chart and up to 1,000 scans.
Select an earlier scan to open the existing Changes tab without choosing a file; Ctrl+C copies rows.
History is enabled by default with a **1 GiB total cap across all roots**. **Options → Scan history
settings…** disables future saves or changes the cap (1–16384 MiB); a lower cap applies on the next save.
Existing history remains readable when disabled. Full scans save folder paths/names, totals and coverage
as compatible saved-scan JSON under the application's local data directory, `history/<root-path-hash>/`;
no file contents are stored. Stopped scans and branch rescans are excluded. Finished scans with read
errors are marked incomplete: missing folders do not prove deletion. Named allocation includes separate
hard-link names; comparison describes metadata, not verified contents. Oldest recognized history
metadata is removed to meet the cap, across all roots; linked directories/files and foreign metadata
are refused. A single snapshot exceeding the cap is skipped with a visible error while the scan still
completes. Storage/read failures remain visible; Stop/close joins the owned reader. History is local,
does not schedule scans and never removes recorded source files.

Save a scan with **File → Export → Folder tree (JSON)**. Later, after a new scan, choose **File → Compare with a
saved scan…** and open that file: a **Changes** tab lists every folder that changed, with its size then and
now, the biggest growth first; new folders say *new* and removed ones *gone*. The comparison follows further
rescans until you press *Stop comparing*. Folders are matched by their path below the scanned folder, so a
scan can also be compared with a copy of the same tree elsewhere, such as a backup.

### Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Choose a folder |
| Shift+F3 | Open a CSV file list |
| F5 | Rescan |
| Ctrl+F5 | Rescan the selected folder |
| F2 | Rename the selected entries |
| Shift+F4 / F4 | Expand / collapse all folders in the folder tree |
| Esc | Stop the scan |
| Ctrl+F | Search by name |
| Backspace | Open the folder above (Folder contents) |
| Alt+Left / Alt+Right | Back / Forward in Folder contents |
| Delete | Move the selected entries to the Recycle Bin |
| Ctrl++ / Ctrl+- | Larger / smaller text |
| Ctrl+0 | Text at the system size |
| Ctrl+, | Settings |
| Ctrl+K | Find a command |
| F1 | How to use |
| Ctrl+Q | Quit |

**View → Expand all folders** (Shift+F4, or **Expand all below** in a folder's right-click menu) opens every folder below the selected folder, or the whole tree when no folder is selected, breadth first in the tree's order, so the largest open first. It stops after 2,000 folders and says so in the status bar; links, archives and "more rows" entries stay closed. **Collapse all folders** (F4) closes them again.

**Rescan selected folder** (Ctrl+F5) reads the selected folder, or the selected file's folder, again; **Rename…** (F2) opens the reviewed rename for the selection, as the right-click menu does. Press a selected row in the folder tree, folder contents, Largest files or Search and drag it to Explorer, Finder or a file manager to copy it; only Copy is offered, so the other program cannot move or remove anything, and archive members and file lists opened from CSV are not dragged. Ctrl + mouse wheel over any list or the tree changes the text size one step per notch. Name search ignores Latin accents ("melee" finds "mêlée"; Japanese voiced marks still count; 300,000 names in 0.22 s). On Windows, the taskbar button shows a scan's progress: a percentage of the drive's used space when a whole drive is scanned, a moving bar otherwise, yellow while paused (through the shell's `ITaskbarList3`; nothing is started).

On macOS use ⌘ instead of Ctrl (⌘R rescans).

### Good to know

- **The Recycle Bin, from FileTree**: **Recycle Bins…** → **Show contents…** lists what is in the selected drive's Recycle Bin (or Trash): name, the folder it was deleted from, size and when, read from the bin's own records without opening any item. **Open the Recycle Bin** opens the system's window, where items are restored. Records left behind without their item (something removed the file and not its record) are counted, not listed, as the system does not show them either. A move to the Recycle Bin keeps an entry that changed after the scan, so what moves is what you approved; FileTree then names those entries and offers **Rescan and try again**, which reads them again and asks once more before moving. Warnings about what you just did open as message boxes beside the window and never stop it.
- **Removing in the background**: while entries move to the Recycle Bin or are deleted, you can keep browsing the results. You can start another removal while one runs, in this tab or another, as long as it does not include entries already being removed; the progress bar then shows them together and Stop stops them all. Pressing Delete again on entries that are already being removed, or on a folder holding them, only shows a message box saying so. Anything that could not be removed is listed in a window beside FileTree, which stays open until you close it.
- **The last tab**: closing it (its × or Ctrl+W) leaves FileTree open on an empty start page; a tab that is already empty and idle stays as it is. **Options → Close FileTree with its last tab** (also under Settings → Window, off by default) makes closing the last tab quit FileTree, as earlier versions did.
- **Slow scans on Windows**: FileTree reads folders with its native reader (`je_file_tree/_native.pyd`), several times faster than Python; a whole system drive of 1.45 million files took about 20 s with it against 2–5 minutes without it (measured 2026-12-11). When a scan had to use the Python reader, a notice at the top of the details pane says why: the module is not installed, it was built for another Python version and could not be loaded (the notice names the Python and its message), its start-up check disagreed with Python on this computer, it is switched off with `FILE_TREE_NATIVE_SCAN=0`, the scan asked for Windows owners or exact allocation, the folder has mount points or allocation rules the reader does not cover, or the drive identifies files differently. Run FileTree with the Python the module was built for, or build it again (`python setup.py build_ext --inplace`).
- Windows open at a size taken from the screen: the main window and every dialog are cut back to fit a small screen (at most 92 % of the usable area, so the title bar and buttons stay reachable) and grow in proportion on a large one, up to one and a half times. The main window still reopens at the size and place you left it.
- Sizes are real file sizes in binary units (1 KB = 1,024 bytes), the same as Windows Explorer. Pick a
  fixed unit under *View → Size unit*; **1 KB = 1,000 bytes (decimal, as macOS)** in the same menu
  counts 1,000 bytes per KB everywhere, as WizTree's size unit option does. Sizes you type (search, budgets)
  stay binary, and exports carry exact bytes.
- On Windows, FileTree starts without asking for administrator rights. Folders it could not read are listed
  under *Problems*, with a *Restart as administrator* button (also in the *File* menu); administrator rights
  also let it read an NTFS drive's file table. To be asked at every start, as TreeSize does, turn on
  *Options → Ask for administrator rights at start*.
- *Largest files*, *File types* and *Age* cover the whole scan; *Selected folder only*, at the top right of
  those tabs, makes them follow the folder selected in the tree.
  Changing scope, starting a new scan or closing cancels pending list calculations and discards stale
  replies. Closing keeps any active native capacity query owned until it finishes.
- Hidden files are counted. Turn off *Options → Include hidden files* to leave them out of the next scan.
- Clean-up shows known bytes and counts of skipped, inaccessible and unread folders; omitted bytes are
  unknown. An incomplete branch is never suggested as a whole or as empty. On incomplete scans, review starts with every item unchecked. Rescan the relevant branch before cleaning it. Live updates keep the list visible but suspend file actions until new results arrive. After each live update, the previous summary stays visible and changes are grouped for at least five seconds before the next automatic refresh.
- To leave folders out of every scan, list them in *Options → Skip while scanning*: a name such as
  `node_modules` or `*.cache` skips every folder of that name, a path skips one folder. Skipped folders are
  listed greyed out, with size 0.
- Your language, size unit, window layout and recently scanned folders are remembered (on Windows in the
  registry under `HKEY_CURRENT_USER\Software\JE-Chen\FileTree`).

Duplicate totals label extra-copy sizes as **logical size**. Select a file row and press **Keep selected
copy** for each group; its full kept path is marked. Names, dates and parent folders remain visible.
Estimates use those choices, show unique allocation and conservative recoverable file data after
emptying Trash, and leave undecided groups unknown. **Select extra copies** includes only groups that
pass checks for membership, protection, changes and hard-link aliases (including names outside the
scan). After confirmation, every member is fully rehashed against the search digest and rechecked
before that group's moves; a failed check leaves the group untouched and requests a rescan. Stop
cancels remaining work. Platform move failures can still produce partial batches; Trash is not an
atomic group operation. Compressed/sparse files use allocation; known cloud placeholders are not
opened by hashing. Shared extents and directory metadata remain unknown, and moving to Trash does
not itself free space. Isolated-volume validation remains pending.

Matching folders appear above the file groups as **copy = original**, using the search's existing
hashes without reading contents again. Every nonempty file must have a verified hash; relative names,
sizes, hashes and empty-folder structure must match. Unhashed small/unique files, links and incomplete
branches prevent a folder match. Nested matches covered by an outer pair are collapsed, while an
additional outside copy is still listed. These lines compare the search snapshot and do not approve
folder removal.

### Capacity details

**File → Open CSV file list…** (Shift+F3) shows a file list exported as CSV instead of scanning, as WizTree's *Select CSV file* does: WizTree's export (`File Name, Size, Allocated, Modified, …`, folder names ending in `\`, free text lines before the header allowed, extra columns ignored) and FileTree's own folder and file exports. UTF-8 and UTF-16 with a byte-order mark are read, and a tab-separated header makes it a TSV. The first malformed row stops the import with its line number. The list is read and analysed on a background thread (1,000,000 rows, 56 MiB: 3.6 s). A folder's size is the larger of what the file says and what is listed inside it. The results are read-only: entries have no scan record, so the window offers no move or removal for them and every file operation refuses them; Rescan does nothing for a file list. A list of a Linux or macOS root `/` opens with `\` as its top folder, and dates before 1970 are read. Starting a scan stops a list still being read, and a list that finishes while a scan or file operation runs is not shown. Programs → Possible leftovers is not checked for an opened list, which may come from another computer.

The **Programs** tab (also **Tools → Installed programs**) lists up to 1,000 installed programs and games with their size: the Windows uninstall registrations (HKLM/HKCU, 32- and 64-bit views, read without changing the registry) and recognized Steam/Epic games, with complete discovered counts and visible metadata failures. It reads only when the tab is first shown. **Size** comes from the best source available, named in **Size from**: the scanned total when this scan holds the exact installation folder; otherwise FileTree measures the installation folder itself on a background thread, largest reported program first, each folder once; otherwise the installer's `EstimatedSize`; otherwise unknown. Measuring only reads: it never follows a link or junction, never crosses into another volume, skips drive roots and folders right below them (`C:\Program Files`), and calls a total incomplete when an entry cannot be read or after 2,000,000 entries. On this computer (2026-12-03), 34 registrations listed 12 measurable folders holding 50,231 files (18.6 GiB), measured in 2.2 s. Steam manifests are read from scanned `steamapps`; Epic's fixed `%PROGRAMDATA%/Epic/EpicGamesLauncher/Data/Manifests` location is also read, so names can match games scanned on another drive. Manifest reads are limited to 1 MiB, check recorded/open-file snapshots and skip known cloud/link states; malformed/changed records are reported. Shared/nested installation folders may overlap, so do not sum rows or infer uninstall savings. Microsoft Store and portable programs may be absent. Type in the filter box to narrow the list by name, or pick a drive from the **Drive** filter (each row also has a **Drive** column showing `C:`, `D:`, etc., and the chooser summarises counts and known sizes per drive); double-click selects a matched tree folder; Ctrl+C copies rows. **Read again** forgets earlier measurements. The button opens Windows' installed-app settings using a fixed URI; no registry uninstall command is executed. A new scan, a clean-up or a rescan matches the folders again the next time the tab is shown, keeping folders already measured; Stop and closing cancel and join the background workers.

The tab's **Possible leftovers** page (**Tools → Leftovers of removed programs**) applies leftover rules (`core/leftovers.py`) to the same reading. A folder is listed only when it sits directly in `AppData\Roaming`, `AppData\Local`, `AppData\LocalLow`, `AppData\Local\Programs`, or in `ProgramData`, `Program Files` or `Program Files (x86)` right below a drive root; its name is not a Windows, shared-runtime, hardware-vendor or developer-tool folder, a GUID or a dot folder; no installed program claims it; nothing inside changed for 30 days; and the scan read it completely (no links, unreadable entries, exclusions or stopped scan). "Installed" means the uninstall registrations, the Steam games of every library Steam lists (its `SteamPath` registry value and `libraryfolders.vdf`, manifests read like the scanned ones), Epic games and the Microsoft Store packages registered for the user (key names only). A folder is claimed when it is, holds or sits inside an installation folder, or when its name equals, starts or is started by a program, publisher or installation-folder name (4 characters or more), or shares one significant word with one. The rules lean towards keeping, so some leftovers stay unlisted; a listed folder is still a guess. Each row shows where it was found, the newest change inside and whether it holds **Saved games** (names with "save", `.sav`, `.sl2`…) or **Program files** (`.exe`, `.dll`…), which can mean a portable program. Without any registration (not Windows, or the list cannot be read) the page says it cannot look. Double-click shows the folder in the tree; **Move to Recycle Bin…** hands the selected folders to the usual confirmed Recycle Bin question with its protected-folder check. On this computer (2026-12-18) a scan of `AppData` (41 s) gave 139 installed programs and 63 suggestions in 2.3 s; the Store and Steam readers removed false matches such as the ChatGPT app's `OpenAI` folder.

The **AI tools** and **Git** tabs in the left sidebar inspect only the in-memory scan tree on a background thread when shown (zero extra disk I/O). **AI tools** lists AI temp/cache folders, local model stores (Ollama, Hugging Face, LM Studio, ComfyUI — marked to keep) and AI worktrees, with kind/text filtering and shortcuts to **Review stale temp…** and **Clean-up policy…**. **Git** lists Git repositories (with `.git` size), stale/active linked worktrees and submodules, with kind/text filtering, **Review stale worktrees…**, **Git history…** for the selected repository, and **Clean-up policy…**. If reading one of these tabs, or Users, fails, the tab says why and offers *Try again* instead of looking unread.

The line above the tree shows OS used/free space and an estimate of file allocation with hard links
counted once. **Capacity details** distinguishes named allocation, hard-link overcount, Recycle Bin data
seen (already included), omitted/unreadable branches and other mounted volumes. A complete whole-volume
scan can show the unexplained remainder as **unaccounted**. A folder scan, partial scan, missing identities
or an estimate larger than OS used space cannot reconcile the drive. Filesystem metadata/reserved space,
omitted bytes and other-volume totals remain **unknown**, never zero. OS capacity and file snapshots are
measured at different instants; shared extents, snapshots and Windows allocation estimates can affect
the remainder. Owned ext4 capacity/reservation and hard-link/sparse recovery cases have passed CI;
Owned NTFS/APFS cases also passed native CI; independent shared/reserved bytes remain unknown, so the ledger is an estimate. Linux logical Trash
payload bytes differ from the ledger's allocated payload-plus-receipt bytes; neither is an extra bucket.
The ledger recognizes an absolute custom `XDG_DATA_HOME/Trash`; relative values use the default data folder.
The CLI scan record includes the same figures under `capacity`. Other-device directory mounts are
listed without traversal. Linux reads `/proc/self/mountinfo` before traversal and before returning a result, and skips exact
directory mount points, including same-device bind mounts and roots reached through ancestor aliases.
Mount boundaries appear in Problems and make omitted bytes unknown; explicitly scanning a mounted
directory itself is allowed. Missing/malformed mount tables stop the scan before traversal. macOS also
queries a bounded complete native getfsstat table and pins each directory through fstatfs identity checks;
malformed/truncated tables or changed scope/root mounts refuse a completed scan. Remaining POSIX systems
retain device-boundary detection; native same-device macOS cases remain unverified. Linux keeps each directory descriptor open through its entry
metadata reads, checks its mount ID and recorded identity, and refuses a completed result if relevant
mount points or the root mount change. Rescan after the error; failed scans do not enter history.
Unrelated mount changes outside the selected scope are ignored. Linux requires readable proc mount
metadata with mount IDs (kernel 3.15 or later). On kernel 5.8+ with libc support, a checked statx
descriptor query avoids opening/parsing a proc file for each folder; unsupported/denied/missing results
fall back to fdinfo. The returned statx mask must confirm the mount ID. This is not a transactional
filesystem snapshot.
An owned static same-device bind mount in a private Linux namespace has passed CI; CI also probes
live binds before and after opening a folder, and records the cost of guarded folder reads.

Right-click the folder-tree header to choose visible columns; choices are remembered. The name stays visible and starts at a readable width, with horizontal scrolling for extra columns. **% of drive** is optional and divides logical bytes by OS-reported total capacity, alongside **% of parent**. It is unknown until capacity is available, after tree changes and for other-volume entries; hard-link names still count separately, so it does not measure allocated or recoverable space. The optional **Newest change inside** column shows, for a folder, the latest modification time of anything recorded below it (WizTree's max modified date); a file shows its own. It is filled in on a background thread only while the column is shown, and again after the tree changes (0.18 s for a million files).

FreeBSD 12+ on 64-bit systems also uses a bounded native getfsstat table and pinned fstatfs IDs.
Unknown ABI versions and changed boundaries refuse completion. A separate disposable FreeBSD 14.3
CI guest tests fresh read-only nullfs mounts with one/four workers and live mounts before
and after opening a directory; JSON includes source preservation and confirmed unmount/cleanup.
The [reviewed native evidence](updates/mounts-20261009-freebsd.json) confirms all these cases and source/underlying preservation with completed cleanup. FreeBSD gives nullfs a different device ID; this case does not establish
same-device behavior. The diagnostic refuses desktop hosts and accepts no existing mount selector.
Phase JSON uses explicit UTF-8 atomic writes; even an initial evidence-write error enters owned cleanup.

## Custom search ranges

Search shows each active name, size bound, date, type and entry kind above the results, with a separate Clear action and Clear all conditions. Clearing keeps saved searches and the selected folder. Search always covers the entire scan, including every source in a combined scan; the selected-folder switch applies only to Largest files, File types and Age. Custom dates may be empty or typed, or chosen from a calendar. Calendar Cancel and range Cancel keep the original query; accepted start and end dates include the entire local day. Invalid fields retain their input and receive focus. Long conditions and filter controls scroll while results remain visible. Choose Edit conditions to expand the search inputs; the applied conditions remain above the results.

In **Search**, choose **Custom ranges…** to set either or both size bounds and calendar dates. Sizes include both endpoints. Choose B, KiB, MiB, GiB or TiB; decimals such as 1.5 KiB are accepted only when they equal a whole number of bytes. The largest supported bound is 9223372036854775807 B. Leave a field blank for no limit.

Dates use `YYYY-MM-DD` and local time. Both dates are included, through the midnight starting the following day (exclusive). Each midnight is converted separately, so daylight-saving days need not be 24 hours. Unknown modification times do not match date filters. Week/month/year presets remain relative to each search; custom dates replace those relative conditions. Choosing custom dates without an endpoint shows an error until a date is entered through **Custom ranges…**.

**OK** applies all valid bounds together. Applying with both dates blank also clears a previous relative date preset. **Cancel** leaves the search unchanged. Invalid or reversed bounds keep the dialog open. Exact sizes and dates survive saved searches, restart and language changes. A malformed saved range clears old results, stops the previous search and prevents saving until corrected. A new valid search also clears old rows while it runs.


## Command line without a window

The console entry uses only the core and never imports Qt. It writes the same atomic CSV/JSON exports
as the window; comparison prints the largest absolute changes, up to `--limit` (1,000 by default).
Console output is newline-delimited JSON with fixed keys (`file-tree-cli/1`), including scan coverage;
comparison adds a `changes` record. Errors are JSON on stderr. Two scan workers are the default;
`--workers`, repeated `--exclude` patterns and `--no-hidden` control the scan.
Export filenames may contain `%d` (date, YYYYMMDD) and `%t` (time, HHMMSS), as in WizTree's `/export`;
`%%` is a literal `%`. A scheduled export can keep one file per run.

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --limit 20
python -m je_file_tree.cli scan D:\ --exclude node_modules --workers 2
python -m je_file_tree.cli scan D:\ --count-hard-links
je-file-tree-cli scan D:\ --folders folders_%d_%t.csv
je-file-tree-cli scan D:\ --treemap map.png --file-types types.csv --max-depth 2 --sort size
python -m je_file_tree.cli scan C:\ --also D:\ --json drives.json
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
```

`scan` also takes WizTree-style exports, all without Qt: `--treemap FILE.png` draws the treemap
(`--treemap-size 1920x1080` by default, up to 16384 a side) in the window's standard file-type colours;
`--file-types FILE.csv` writes `extension, category, size_bytes, files` (`--types-sort size|files|name`);
`--max-depth N` limits `--folders` and `--json` to N levels below the scanned folder (0: only it); and
`--sort size|allocated|modified|name` orders the `--folders` and `--largest` rows instead of tree order. `--split-names` adds `root, folder, name, extension` columns to both.

Choose a different file for each export. Use 1 to 32 threads with `--workers` and up to 256 scan roots. Sizes must resolve to whole bytes. The minimum size or depth cannot exceed its maximum.

`search`, `duplicates`, `cleanup` and `budget` scan with the same options and print one more JSON record of that kind; no option moves, deletes or changes anything. `search` takes the conditions of the Search tab (`--name`, `--regex`, `--exclude-names`, `--owner`, sizes such as `10M`, ages in days, `--type`, `--kind`, depths) and checks them before scanning. `duplicates` reads files of the same size, 1 MiB and more unless `--min-size` says otherwise. `cleanup` lists candidates with their rule and risk, with the built-in rules or a policy file. `budget` compares folders with limits: exit code **4** when one is over, **1** when a size is unknown. An interrupted scan prints no report.

Exit codes: **0** complete coverage, **1** incomplete coverage (including exclusions/unreadable entries),
**2** invalid arguments, **3** scan/compare/export I/O or invalid saved-scan error, **130** interrupted.
Ctrl+C stops scanning and exports the partial snapshot; a second Ctrl+C aborts immediately. Each export
is atomic independently: an export failure does not roll back earlier completed reports. No removal or
automatic clean-up is available from the console.

## Development

Automatic SonarCloud analysis uses [.sonarcloud.properties](../.sonarcloud.properties) to separate main sources from `test/`. Application code, tools, workflows and versioned metadata remain analyzed; no exclusions or gate changes are configured. The service documents activation from the default branch, so a dev-only file does not prove quota recovery. Fresh API results must confirm both analysis completion and the quality gate.

The SonarCloud project is public with the owner's approval ([setting verification](updates/sonar-20261009-public.json)). The owner-approved [local CLI path review](updates/sonar-20261009-cli-review.json) retains explicit operator-selected scan roots, comparison files and report destinations under current OS permissions. The six accepted path findings and their individual reasons remain visible in SonarCloud. Require completed current-head analysis and a passing quality gate before merge. CI and the Linux desktop container install wheel-only dependencies from committed version/hash locks in `.github/requirements/`; refresh the runtime and test locks together when dependencies change. The desktop image defaults to the mapped unprivileged user. File-manager dispatch rejects invalid Windows quote/control characters and gives macOS open a single absolute path operand. MSI versions are restricted to bounded numeric components. The Linux desktop probe fixes evidence at `/evidence`, obtains Xvfb readiness/display from a private pipe and always joins its owned child. The fallback helper accepts only its fixed private Linux fixture, with no CLI target/output selectors.

Ordinary Windows scanning obtains no-follow path metadata for native directory entries even when enumeration supplies a cached file ID. Full path attributes are captured for later revalidation; denied paths remain incomplete. Other platforms keep their cached-stat behavior.

For Python integrations, see the [core API guide](core-api.md): supported imports, scan/search/
duplicate/compare examples, cancellation, atomic exports and allocation limits. The core imports no Qt.

```bash
pip install -r dev_requirements.txt
python -m pytest
python -m ruff check .
python tools/make_screenshots.py
```

`tools/make_screenshots.py` redraws the README pictures from a made-up folder, in every language. The
code layout, the main flows and the design rules are described in [architecture.md](../architecture.md).

Measure a whole-drive scan with explicit resource budgets (two workers, 512 MB and 180 seconds by
default). The report marks a stopped scan as partial; duplicate hashing is limited separately. CSV and
JSON exports stream to a temporary sibling, keeping additional memory small even for large scans.

```bash
python tools/measure_scale.py C:\ --gui --memory-mb 768 --duplicates-seconds 10 --output scale.json
```

The Linux desktop CI probe uses a fresh container, Xvfb/X11 and a private session bus to check a strict `ShowItems(as, s)` service, the complete owned-fixture Trash workflow, the disconnected-bus folder fallback through a logging `xdg-open`, and native Traditional Chinese font rendering. It keeps logs, proof JSON and screenshots even on failure; incomplete artifacts fail the job. The repository is mounted read-only; runtime is capped at 1 GB and two CPUs. To reproduce from a Linux shell with Docker running:

```bash
docker build --build-arg DESKTOP_UID="$(id -u)" --build-arg DESKTOP_GID="$(id -g)" -t filetree-desktop-probe -f tools/linux_desktop/Dockerfile .
mkdir -p desktop-evidence
docker run --rm --user "$(id -u):$(id -g)" --memory=1g --cpus=2 -v "${PWD}:/workspace:ro" -v "${PWD}/desktop-evidence:/evidence" filetree-desktop-probe
```

The probe also drives a real Thunar-to-FileTree X11 drag, checks the scanned path and preserves the original file's identity and contents. Before/after desktop captures are retained. macOS Finder interaction requires separate native evidence.

A macOS 15 arm64 / Python 3.12 CI job runs the full suite and a separate native cocoa probe using newly owned disposable sources. `validate_macos_sources.py` verifies production same-volume fcopyfile copies, complete main/resource-fork/extended-attribute hashes, empty folders, ordinary duplicate hard-link execution and keeper identity, then renders Traditional Chinese and all four chart modes while checking source preservation. Phase JSON and a screenshot are retained for seven days, including failures. This probe never invokes Trash or Finder automation and does not prove cross-volume copies, Finder consent/selection/drag, APFS recovery or bin attribution; only complete native evidence confirms its scoped checks.

Linux CI also creates its own 64 MiB ext4 loop image in a private mount namespace. It checks reserved
capacity, hard-link allocation, the differing logical Trash and allocated ledger scopes, duplicate
recovery, sparse-file recovery, a real same-device bind mount, and live binds before/after opening a folder. Only newly created disposable fixtures
are removed; existing volumes and user bins are refused. JSON evidence is retained for seven days.
It also measures guarded versus path-based folder reads on 1,001 folders and 2,000 files.
Compression, actual cloud placeholders, NTFS/APFS and shared extents need separate
validation. With dependencies installed and noninteractive sudo available on Linux:

```bash
python tools/validate_linux_volume.py --evidence volume-evidence
```

`validate_macos_volume.py` runs only as an unelevated native macOS user and creates a fresh private 1 GiB UUID APFS sparse image, large enough for the primary volume and the fresh reserve/quota peer. Native CI confirmed OS capacity, native allocation, one/last/all hard-link estimates, sparse files, native compression/clones, current-uid bin logical versus allocated bytes and verified cleanup. Actual free-space changes include deferred reclamation and filesystem metadata; shared extents and independent reservation bytes remain unknown. macOS recovery estimates explicitly show uncertainty: the first native 8 MiB clone removal released zero bytes while its final peer released 8 MiB. Production cross-volume fcopyfile verified complete payload/resource-fork metadata between the owned scratch and image. No existing image/device/bin can be selected, no Finder automation is invoked and ambiguous ownership/detachment retains the fixture. Phase JSON is retained. The additional `macos_apfs_peer.py` case derives its container only from the owned image's checked physical store, validates installed reserve/quota options and creates one fresh peer with explicit byte limits; native run 37745569607 verified 16 MiB reserve and 64 MiB quota, the primary ledger and complete detach/cleanup. The peer stays unmounted: its capacity/ledger remain unknown while the primary's OS values are observed. No custom/default host mountpoint or privilege helper is used. Capacity rows sharing a container must not be summed. Real cloud placeholders and desktop consent require separate environments.

```sh
python tools/validate_macos_volume.py --evidence macos-volume-evidence
```

Hosted macOS CI collects three independent fresh-image samples. The first proof stays at `macos-evidence/apfs/proof.json`; the other proofs are under `apfs/sample-2` and `apfs/sample-3`. `apfs/samples.tsv` retains each sample number, exit code and evidence path. Any failed sample fails the step even when later samples succeed. Each process creates its own private image; later samples never reopen or clean up an earlier retained fixture.

APFS detach-attempt JSON retains checked image/scratch identities, image device entries and primary-volume metadata with explicit limits and truncation flags. After a busy detach and a later ownership refusal, it may read the previously validated primary device once if that device remains uniquely registered in the same wholly unmounted owned image. This read has a 60-second bound and records volume UUID match, mismatch or unknown plus device/container/physical-store metadata. Missing or changed mappings skip the read. The original refusal and retained fixture remain, including when the UUID matches or the query fails; the observation grants no further detach or cleanup. Native evidence is still required before changing recovery.

A separate Windows CI job runs `validate_windows_volume.py` as administrator. Its completed native proof creates a new 512 MiB VHDX with a fresh UUID, derives the physical-device number only from its live native handle, formats only an empty RAW nonboot/non-system virtual disk and lets Windows assign the drive letter. Every fixture mutation rechecks the device mapping and volume GUID. It compares capacity and exact allocation, hard links, compression and sparse-file savings, then tests only its private bin with default-No refusal, a new arrival, two-question native emptying and joined GUI lifetime/refresh. It never accepts an existing image, disk, drive or bin; detachment failure retains scratch, and cleanup checks captured scratch/image identities. Native capacity/allocation/savings bounds and private-bin proof passed, including confirmed owned detach/cleanup. An unreadable system folder retained incomplete coverage and a null remainder; zero OS bin items still left observed bin metadata bytes. Per-case hard-link/compressed/sparse free recovery now has a private-volume native CI probe; native one/last/all hard-link names, compressed and 8 MiB sparse recovery passed on both fresh formats with confirmed cleanup. Cloud providers, shared extents and independently reserved bytes remain unknown; APFS cases have separate native evidence. Partial phase JSON is preserved if a later native check fails; only complete evidence confirms detachment/cleanup. JSON is retained for seven days. Run only on an already elevated disposable Windows test machine; no UAC request is made:

The private Windows validator also compares newly created sparse logical lengths of 8/16/32/48/64/96 MiB on 512 MiB images; `python tools/validate_windows_sparse_trash.py --output sparse-trash.json` repeats the comparison on a fresh fixed 2 GiB VHDX with an existing administrator token. Only these two fresh private disk capacities are accepted and checked before formatting. It records full source hashes, Qt receipts, bounded private-bin inventory, native totals, read-only observed volume preferences and OS free changes. Missing native inventory remains unknown and never authorizes emptying. Preferences are neither changed nor treated as effective quota; native conclusions require CI evidence.

Before any approved Windows source move, FileTree now refuses unknown/disabled recycling preferences, incomplete named source sizes, unverified native bin metadata and selections plus current bin contents that exceed the observed per-volume limit with 1 MiB headroom. The scope must be current fixed local NTFS with a drive-letter root and volume GUID. Settings and volume are checked again; registry preferences are never changed. Refusals keep the source, record a skipped audit reason and refresh its parent. This also applies to duplicate cleanup and copy-then-Trash. Passing this conservative check is an observation, not authoritative effective quota or a guarantee of retention; concurrent OS setting/bin changes remain possible. Native private diagnostics exercise the actual worker on refused files and verify full hashes/identities and durable skipped status before their separate raw-Qt fixture probe.

Native Windows 11 / Qt 6.11.2 CI reproduced the large-sparse discrepancy on both 512 MiB VHD/VHDX fixtures: 8–48 MiB names had actual $R/$I payload/receipt inventory, while 64/96 MiB names reported Qt success but had no native bin items or payloads and immediately released 65,536 allocated bytes. The fresh 2 GiB fixture retained all six lengths. Observed MaxCapacity preferences were 49 and 203 respectively, consistent with a logical-size quota boundary; effective quota and the Shell fallback mechanism remain unproven. All three owned disks detached and cleaned up. The absent-bin outcomes remain unknown. Production Trash preflight now conservatively refuses unknown/disabled preferences, incomplete sizes and observed capacity overflow. Native CI verified that the actual worker retained the 64/96 MiB sources with unchanged full hashes/snapshots and durable skipped receipts, without Qt dispatch. Passing this guard still does not guarantee reversible retention.

```powershell
py -3 tools/validate_windows_volume.py --output windows-volume.json
py -3 tools/validate_windows_volume.py --kind vhd --output windows-volume-vhd.json
```

The CI tool also creates fresh VHD fixtures with `--kind vhd` (VHDX remains default). Native populated VHD and VHDX proof passed, including confirmed detach/cleanup; observed backing reductions were 31,518,720 bytes and zero respectively. The formats run in separate steps so one successful command cannot hide another failure. After owned setup and detachment, the pinned original image is queried read-only for its fresh review UUID; creation and review UUIDs are separately recorded. Production approval/execution UUID checks remain unchanged. It writes only new guest files, a hard link and named stream, hashes complete contents, detaches/closes the owned handle, verifies and pins the original image/scratch identities, then uses production runtime/preview/native execution and durable audit. It reattaches only that UUID read-only with no drive letter or formatting and compares exact guest namespace, file identities/link counts/lengths and full main/stream hashes. A failed hook or read-only detach retains the image; only complete evidence confirms cleanup. No existing image selector or real user guest is accepted.

## License

MIT — see [LICENSE](../LICENSE).

The recovery probe measures OS free space before Trash, after Trash and after reviewed native emptying for one, last and all hard-link names, compressed files and sparse files. It verifies the retained alias by full hash/identity/link count and saves each completed case even if a later case fails. Raw free deltas include independently unknown filesystem/bin metadata; they do not change the conservative zero lower bound or promise file-data recovery.

A 64 MiB sparse payload reported successful Qt Trash but the native bin query found no item on the small private volume; no native emptying was claimed. The allocation proof retains that 64 MiB fixture, while actual reviewed recovery uses a separate 8 MiB sparse file. Pending post-Trash JSON includes receipts, OS free and observed bin metadata before approving emptying.

- In **Picture and video sizes**, select a group and choose **View files** to review individual files or move selected items to the Trash. Sizes default to MB. The file list marks 4K/8K, portrait or landscape, videos over an hour, high bit rates and unusually large pictures, and can show only one of them. **Export list…** writes every surveyed file, failures and their reasons included, to CSV.

- **See what grew**: compare scans to find folders using more space than before. Scan history adds a growth heat map of the folder's subfolders; File types shows a ring chart whose slices filter the list, and File ages a heat map of bytes changed per day. Hover for value and share, use the arrow keys, and right-click to save PNG or SVG.

After scanning, use **Smart cleanup**, **Duplicates** or **Free up space** above the results. Smart cleanup also checks WebView2, Gradle and Homebrew caches and generated folders in Swift, Zig and web projects. Duplicates can also group documents with similar text or the same structure for review; the comparison window chains keep rules (for example resolution, then oldest) and overlays two pictures as a difference or with a slider.

- **Track a folder over time**: choose a loaded folder and a recent or custom period in Scan history. Select chart points or rows to read sizes, signed changes and unknown reasons. In the loaded-folder picker, Enter opens a folder; Use this folder confirms the current folder. It also names the largest daily increase and the fastest-growing subfolders with their likely cause and the name it rests on; Scan history settings can drop scans older than a chosen number of days, always keeping each folder's newest.
