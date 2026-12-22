# FileTree interface design

How FileTree's window should look and behave, for anyone changing it. What each page does for the user is in the [guide](guide.md); how the code is organised is in the [architecture overview](../architecture.md). The improvement plan behind these rules, with its evidence, is [ui-ux-plan-zh-TW.md](ui-ux-plan-zh-TW.md) (Traditional Chinese, completed).

**Contents**

- [Goals](#goals)
- [Window frame and navigation](#window-frame-and-navigation)
- [Sizes and narrow windows](#sizes-and-narrow-windows)
- [Home, overview and scanning](#home-overview-and-scanning)
- [Lists, cards and charts](#lists-cards-and-charts)
- [Reviewing and removing](#reviewing-and-removing)
- [History, budgets and templates](#history-budgets-and-templates)
- [Colour, controls and accessibility](#colour-controls-and-accessibility)
- [Implementation and verification](#implementation-and-verification)

## Goals

The primary flow is choose a source, understand its space usage, then explicitly review any source
operation. The interface should expose that order, keep analysis views discoverable, and explain
waiting without inventing a completion percentage or implying that an incomplete tree is empty.

## Window frame and navigation

- **File-manager layout:** the results page has three panes. Left: the folder tree (files included)
  beside the navigation column. Middle: *Folder contents* first, the open folder's entries with the tree's
  columns, sizes, share bars and removal advice, under Back/Forward/Up and the clickable path; or the
  chosen analysis view. Right: a scrolling details pane with the selection's
  details, then the highlights, the capacity line and the summary. The tree's name column fills its pane up to
  the size, until the user drags it; the other columns follow after the size.
- **Analysis workspace:** the three panes share a splitter with explicit visibility controls, initially about 24% / 54% /
  22% of its actual width unless a valid saved split is restored, the tree pane at least wide enough
  for its name and size columns; extra width goes to the middle.
  Later user resizing is retained within the tab and the saved split survives reopening. A saved
  two-pane split from earlier versions is ignored. Inactive pages' minimum widths do not squeeze the
  tree pane; the active page retains its control minimum. Selected-folder list scope stays above the
  views. A short hint in the details pane explains how to browse and when whole-scan analysis lists
  will become available.
- **One line above the pages:** the results header (`result_header.py`) names the scanned folder and shows its
  size, state, allocation and counts, the quick actions and the switches of the two side panes. It replaces
  the band of buttons and the totals the details pane used to repeat. Counts leave from the end when the
  line is short; the size and the state always stay, and the actions take a second line before anything is
  cut. On the overview the header keeps only the name and the state, because the page opens with the figures.
- **Space strip:** `space_strip.py` draws a folder's five largest entries (1 % or more) and everything else as
  one bar. Tall on the overview, its parts carry their names and the largest folders below are its key; thin
  under the header, it marks the part the selection lies in. Parts take tints of the accent in size order,
  at least 2:1 against the surface, with a two-pixel gap, a tooltip and a neutral rest. Arrow keys, Home and
  End walk the parts and Enter opens one. It reads the folder's direct entries only.
- **Path toolbar:** an explicit Scan path action next to the input, alongside existing chooser, rescan,
  stop and help actions. Enter activates that button. Blank input and the shared source-operation
  guard disable it; typing does no filesystem validation. Replacing a running scan retains the
  existing queued worker cancellation and ownership rules.
- **Workspace controls:** templates, budgets and *New scan tab* stand at the end of the active tab's menu bar, and
  the tab strip appears with the second tab. Where the system draws the menu bar (macOS) both stay beside
  the tabs. Stop takes Rescan's place on the tool bar while a scan runs, and keeps the keyboard focus.
- **Analysis navigation:** a separate collapsible column lets users toggle the tree and details independently.
  Settings can disable the fold animation. Below 1,000 logical pixels at 100% text size, a dropdown replaces the list. Hidden
  comparison pages stay absent from both until available. *More pages* below the list opens the pages the
  profile keeps out of it, so none is reachable by name only. Keyboard selection, menu shortcuts,
  comparison reveals and cross-view selections synchronize with the original page indexes.
- **Clean-up and duplicates** are two entries of the sidebar on one page. The sidebar marks the part that is open,
  however it was opened, and choosing either entry shows its part.
- **Window titles** taken from a menu entry lose its trailing dots (`dialog_windows.py`, for every dialog).
- **Frames:** a result page has no frame of its own; its lists and cards do. Section headers that open and
  close (Details, Scan highlights) show their arrow, not a pressed button.
- **Last tab:** closing the last tab (its ×, Ctrl+W) leaves FileTree open on an empty start page;
  an empty, idle tab simply stays. *Options → Close FileTree with its last tab* (also under Settings →
  Window, off by default) brings back quitting with the last tab.
- **Closing:** display a translated closing status, cancel pending readers and release paused scans,
  and keep ordinary Qt events running until native calls and exports finish. Retain each tab and all
  its workers until joined; peer scans remain independent. Report late source-operation failures
  before releasing the owner. Close-to-tray keeps its explicitly enabled behavior.

## Sizes and narrow windows

- **Window sizes:** no window opens at a fixed pixel size. Each names the size it was laid out for on
  a full-HD desktop and `window_fit.fit_window` adapts it to the screen of its parent: at most 92 % of
  the available area on a small screen, proportional growth up to 1.5x on a large one (the smaller of
  the width and height ratios, so an ultrawide screen does not stretch dialogs). A geometry the user
  left behind is restored afterwards and wins.
- **Text and space.** An unset preference follows the outer workspace. Below 960 logical pixels
  wide or 560 high it uses 90%. Otherwise it starts at 100% and chooses the largest supported
  increment that still fits a scaled 1200 × 720 reference area, up to 200%. The first show
  schedules adjustment immediately. Resizes settle for 120 ms before changing the application font.
  A selected percentage always wins, including during a pending resize. Menu shortcuts select
  fixed steps and Ctrl+0 restores the system size. New and existing tabs share the same choice.
- **Narrow layouts.** Controls reflow using font measurements. Details yield space first and the
  tree follows if needed. User pane choices take precedence. The active analysis scrolls within
  its own area. Scan controls, the current path and group actions stay reachable.
- **Small windows:** the overview's figures and cards go from four columns to two and one; highlight
  buttons end long texts with an ellipsis and keep the whole text in their tooltip. The welcome scroll
  area retains access to tools and recent sources. Existing list horizontal scrolling continues to
  expose extra columns; it does not hide or discard data.

## Home, overview and scanning

- **Welcome:** a primary folder chooser beside all-drive scanning, both as wide as their text; the page's own
  settings step back at the top right, and the three steps show with *Getting started*. Then
  cached drive cards with a drive icon, grouped drive tools, *Quick access* cards for the user's common
  folders (Home, Desktop, Documents, Downloads, Pictures, Music, Videos, each with its own icon and
  colour; the system names them, nothing is read on disk) and recent folders as icon cards. The content scrolls when many drives or
  recent entries exceed the window height. Recent-path buttons preserve literal ampersands and expose
  their entire path through tooltips and accessible names. Drive rows show the root in native form
  (`C:\`), free and total space on one line in the selected size unit, and the used share in the bar's
  tooltip and accessible name; the bar turns red below the configured free-space threshold (default 10%). Each drive's Recycle Bin caption sits
  muted under its bar. Choose a folder and Scan all drives share one height.
- **Named presets:** the welcome page and Options offer the same editor for one-path presets.
  Add/Update capture current scan options; Rename preserves saved choices. Load fills inputs and
  reports that Scan path is still required. Existing results/selection remain. Invalid settings
  produce a translated error without overwriting data. No administrator or source-operation
  approvals are saved. Current-tab scans/source reviews disable the editor; opening it does not
  suspend peer readers. The settings-dialog shutdown contract closes it safely with the application.
- **Results overview:** four figures distinguish logical size, recorded allocation, file count and
  folder count. Large values support copying; captions and values have accessible names/descriptions.
  Live, finished and incomplete states remain explicit. Unreadable-entry counts link to Problems.
  Exclusions/mount boundaries remain applicable; allocation may be estimated/shared and is never
  presented as recoverable space. The existing detailed summary and capacity ledger remain visible.
- **Result highlights:** a keyboard-collapsible section in the details pane, below the selection's details, links the
  three largest
  direct folders and the three largest files (each with its advice dot) to the tree, candidate cleanup
  data to Clean up, and skipped/unreadable/pending
  coverage to Problems. Row captions replace the general sentence once results are complete. Pending analysis differs from a completed empty result; partial sizes remain
  explicit. Candidate bytes never imply free-space recovery. The section keeps its expansion and the
  tree's selection across language/unit changes, using worker-captured data without source queries.
- **Scanning feedback:** the indeterminate bar avoids a fabricated percentage. A one-second
  presentation timer updates elapsed time between worker replies, including a slow native read.
  Pause freezes its activity animation, explains cooperative pausing, and leaves Stop available.
  Analysis disables Pause. Stopping disables repeat requests and explains waiting for current native
  work; available partial results keep their incomplete state. The current path uses a plain-text
  middle-elided label with the full path in its tooltip and re-elides on resize.
- **Slow-reader notice:** when a Windows scan read its folders in Python although the native reader is
  faster, a caution box at the top of the details pane says so and why (`ScanResult.slow_reason`:
  missing, incompatible with the interpreter named in the detail, refused by its self-check, switched
  off, scan options, mount/allocation layout, or a volume that identifies files differently). The text
  is selectable; nothing is shown for fast scans or on other systems.

## Lists, cards and charts

- **Folder contents:** *Tiles* (the default) draws each entry as a card like a file manager's tiles
  view: a large kind icon on a tinted badge (folder yellow; files in their file-type colour; problems
  red), the name, size with folder counts or the file's last change, a share bar of its folder and the
  removal-advice dot. *Details* (the button beside Tiles, remembered) lists the tree's columns. Both
  views paint only what the tree's model already answers. Double-click or Enter opens a folder, Backspace or Up goes to the folder above,
  Alt+Left/Alt+Right walk the visits. A link to a folder is listed, never followed. Picking a row
  selects it in the tree and every view (context menu, details, confirmations are the tree's); picking
  in the tree opens the entry's folder in the list. Double-clicking a file selects it in the tree.
  Multi-selection in the list is what list actions act on while the list has the keyboard.
- **Cards everywhere:** Largest files, Search, File types, Age, Changes, Problems, Users, Programs, AI and
  Git open as cards (`cards.CardSwitch`): a large icon on a badge in the row's colour (file type, age
  group, change kind, problem red, review amber), title, caption with the figures that matter, share bar
  and advice dot. Two buttons at the list's top right switch to the full table and back; each list keeps
  its choice in the window's settings. Tiles share the table's model and selection model, forward clicks,
  double-clicks and Enter to the table and act as its focus proxy, so menus, Delete, Ctrl+C, exports and
  confirmations are the table's own. Empty-list hints appear on both. Clean up and Duplicates use a shared
  grouped view that switches rendering while retaining row identity and expansion.
- **Cards keep their height:** the style sheet's least height for push buttons is lower than a card and
  Qt lets it win over the size policy, so `IconTile` sets its own after every polish.
- **Result lists:** folder columns in Largest files, Search, type locations, Clean up and Duplicates
  elide from the left so the nearest folders stay visible; names keep middle elision to retain their
  extension, and full paths remain in tooltips. Share bars use a more opaque highlight on dark surfaces.
  Empty lists explain themselves: Problems says a complete scan read every entry (nothing while
  scanning or after a stop, which did not read everything), and Largest files says nothing matches a
  filter or type/age focus. Chart breadcrumbs draw on the pane's own background.
- **Removal advice:** Largest files and Search answer *can it go?* in one sortable column beside the
  size: a coloured dot, a short label (cleanable, check first, your call, keep, OS-managed) and the
  reason in the tooltip. A legend above Largest files names the colours; the label never relies on
  colour alone. The size cell draws a bar relative to the biggest listed row. Details repeats the
  answer for the tree's selection. The answer is pending until the clean-up analysis of the scan on
  screen is complete, protected and system-managed places win over clean-up rules, and lower risk
  never means safe: the column selects nothing and every move keeps its review and confirmations.
- **Explanations and empty lists:** long definitions wait behind *How these figures come about*
  (`fold_note.FoldNote`) below the list they explain; a notice stays only when there is something to do
  (turn on owner capture). An empty list says why in its middle (`empty_hint.EmptyHint`), once: the status
  line above it hides, and so does the tile order, which has nothing to sort. Rows of buttons keep the
  width of their text (`DialogRow`), and the share column takes a summary table's spare width.
- **Chart legends:** keep each color marker and translated category/age label in one nonwrapping
  label and flow complete entries onto new rows as the pane narrows. Inherit fonts and theme ink;
  expose literal accessible names. Do not add invisible word joiners to labels: they trigger slow
  first-use native Windows font fallback. Empty legends reserve no row height.

## Reviewing and removing

- **Home and review:** reorder sections without initiating scans. Show observed dates for growth
  and keep missing comparisons unknown. Defer hides suggestions until the next analysis. In
  both card and table modes a keeper is excluded from removal selection. Toolbar focus cannot
  redirect Delete to the folder tree. Compare copies stops pending previews on close.
- **Cleanup review:** four primary columns show selection, path, logical size and risk, with protected
  reasons beside risk. A copyable scan scope and bounded, scrollable details preserve complete paths,
  timestamps, allocation estimates, rule evidence and consequences. Lower risk never means safe;
  unmatched protected paths retain an explicit no-match label. Rule-based manual proposals start
  unchecked; explicit selections and lower-risk proposals keep their existing initial checks. Arrows
  navigate rows, Space toggles the checkbox column, and Tab reaches details and fixed action buttons.
  Read-only details support keyboard selection and copying. Continue returns only checked outermost
  nodes to the existing confirmations. Cancel returns no approval. Unknown recovery stays unknown,
  known estimates retain a zero lower bound, and moving to Trash does not free space immediately.
  `tools/verify_cleanup_ux.py` covers private fixtures in hidden native windows without source moves.
- **Cleanup completion:** a compact header retains moved/skipped/failed counts and logical moved
  bytes across rescans. Its transient scrollable details preserve the analysis pane's geometry,
  show refusal reasons and point to complete existing reports/records. Records, existing expiring
  Undo and original-folder rescan reuse their guards; details close before dispatch. Free-space
  changes are separately dated same-root scan observations including other activity; missing
  observations remain unknown. No bin emptying or new operation approval is implied.
- **Changed entries:** a Recycle Bin move keeps entries that changed after the scan. They are named in
  a message box beside the window with *Rescan and try again* (`gui/trash_retry.py`), which rescans
  their folders (or the whole scan) and starts the ordinary move again with its questions.
- **Read-only entries:** the permanent-delete question offers *Also delete read-only entries* (Windows,
  for folders and read-only files), never ticked beforehand. Ticked with Yes, exactly the approved
  read-only entries go with `FILE_DISPOSITION_FLAG_IGNORE_READONLY_ATTRIBUTE`, attributes untouched; the
  journal reason is `permanent_delete_read_only`. Unticked, they are refused and the report says how.
- **Several removals at once:** a Recycle Bin move or permanent delete may start while others run, in
  this tab or another, unless its entries are, hold or lie inside entries already being removed (a
  message box says so). Only a scan here, an Undo or an open review makes it wait; with hard-link
  counting on, removals run one at a time. The progress bar sums them and Stop stops them all.
- **Removing without stopping the window:** while a Recycle Bin move or a deletion runs, the results stay
  usable; only actions that would change the scanned entries wait, and say so. Asking again to remove
  entries the running batch is already removing only shows a notice (status bar and pointer tooltip):
  nothing is asked or queued twice. What a batch could not do (skipped, already gone, changed since the
  scan, failed, unrecorded) opens beside the window (`gui/notices.py`) and stays until closed; an open
  report holds no action up. Every approving question is still asked, modally, before anything starts.
- **Operation warnings:** an action that has to wait, a removal already running and a retry that cannot
  start are told in a `QMessageBox` beside the window (one per window, reworded while open) and the
  status bar; it never blocks the window.
- **Recycle Bin contents:** *Recycle Bins → Show contents* lists the selected drive's bin (name, original
  folder, size, deletion time) as cards or a table, read on a worker from the bin's own records
  (`core/trash_items.py`); records without their item are counted, not listed. *Open the Recycle Bin*
  opens the system window for restoring; nothing is restored or emptied from the list.
- **Elevation identity:** administrator-action tips explain that Python source elevates Python/pythonw,
  so UAC identifies the interpreter. Compiled Windows FileTree embeds its own product/file descriptions;
  changing Qt titles cannot change source-mode UAC identity or establish publisher verification.

## History, budgets and templates

- **History trends:** a copyable full path, loaded-folder chooser and root action make scope explicit.
  The chooser pages through captured direct folders on its own cancellable workers and retains the
  query on Cancel. Recent 30/90-day and all-history choices share custom local date boundaries and
  optional calendars. Invalid text remains and receives focus. Chart and table share point indices,
  including same-time observations and unknown markers in a separate band. Arrows navigate points;
  Tab leaves tables. Selected details distinguish unknown size from unknown change and expose exact
  bytes beside global-unit signed changes. Empty, single, capped and incompatible results have
  separate explanations. Full-root comparison remains an independent tab. Compact bottom actions
  keep the table usable on a 1024×768 logical desktop. `tools/verify_trend_ux.py` uses hidden native
  windows, private history and actual keyboard focus; local contrast simulation does not verify
  operating-system contrast or screen readers.
- **Folder budgets:** the table follows the active tab's display unit and provides exact-byte
  tooltips and accessible descriptions. Observation time stays separate from usage. Never-scanned
  rules and limits awaiting a new full scan have distinct text; a changed limit retains dated old
  usage but cannot produce current excess. The editor converts byte integers into exact finite
  binary-unit input without display rounding. Row refresh, language and unit changes preserve the
  unsubmitted form and its identity selection. An external path request does not overwrite a dirty
  form. Choose folder only fills the path. Labels have buddies, validation focuses its input, the
  form scrolls, and the action row stays outside the scroll area.
- **Workspace templates:** a labelled save section captures the workspace when the manager opens.
  Add and Update name that source; edits in the separate load preview apply only to this load and
  require another path check. Active tabs have a text label. Beside Replace tabs, live counts explain
  which tabs, scans and results will close and how many checked preview paths are unavailable.
  Complete existing scopes remain copyable in scrollable details. Tab reaches the name, save actions,
  preview, check, replacement and cancel; arrows navigate preview cells. Cancel preserves tabs and
  results, and replacement retires workers asynchronously before installing idle inputs.

## Colour, controls and accessibility

- **Sort arrow:** it stands above the column title, in the middle. Beside the title it covered right-aligned ones,
  because the style sheet leaves no room for it there.

Use Qt palette roles for card borders, surfaces, secondary text and selection, retaining the user's
System/Light/Dark choice and native platform controls. Use restrained spacing, rounded card/selection
surfaces, a stronger welcome primary button and readable numeric hierarchy. All new sentences go
through the existing five-language catalogues. Counters follow the selected size unit. Standard Qt
list/combo/button controls retain native accessibility and keyboard focus; the primary welcome
button has a visible focus border. Preserve tab ownership, selection synchronization and review
confirmations rather than creating a parallel action path.

## Implementation and verification

**Window check.** Run `python -m tools.verify_navigation --scale 1.25` with the matching
`QT_SCALE_FACTOR` in a fresh process at each scale. It checks actual Qt device scale, five
locales, four themes, navigation state, pane controls and their accessible labels in hidden
windows. The test uses synthetic scan results and temporary settings.

`ResultOverview` renders only root scalar counters and captured coverage/error counts, without
traversal or disk queries. `ResultNavigation` copies at most thirteen page labels/visibility states.
`FolderContents` shows the tree's existing model under another root index: it adds no tree walk, no
copy and no filesystem query.
`AnalysisTabs` derives its minimum geometry from the active page. Qt widgets/models and the elapsed
timer remain on the GUI thread; scanning, discovery, validation and analysis retain their workers.
No nested event loop, blocking join, new storage query or native filesystem call is added by these
presentation components. Existing worker cancellation and source-operation exclusion remain intact.
`EmptyHint` reads only its view's row count when the model announces a change, and its label is
transparent to the mouse, so the view keeps every click, selection and context menu.

`test/test_ui_ux.py` covers five-language counters, unit changes, stopped/unreadable coverage,
keyboard/sidebar/dropdown synchronization, comparison visibility, selected-folder scope, slow-read
elapsed feedback, literal long paths, a scrollable many-drive home, blank/guarded Enter activation,
and theme changes without data/selection loss. The full regression suite and Ruff remain required.
`tools/make_screenshots.py` renders all five README pictures at 1,200 × 800 from the same in-memory
fixture. Native Windows review also checks welcome/results/live compact views across all three
themes without displaying windows. Offscreen widget tests do not establish real-world hanging paths
or native macOS/Linux interaction; those existing verification items remain in `progress.md`.

Search derives its removable condition summary from SearchFilters.state(), with explicit entire-scan scope. Name, each size bound, dates, type and kind have keyboard-accessible removal actions. The name box stays at the top in both states; Edit conditions opens the other filters under it. Filter controls and long summaries scroll independently above the retained result table, and the list of conditions takes no room while there are none. Export appears once there is something to export. Optional dates use a localized calendar with explicit acceptance; errors remain beside the input and move focus to that field. Typing immediately invalidates old results before the debounce delay. Native evidence is reproducible with tools/verify_search_ux.py; contrast is a local simulated palette.

Budget tables use arrow keys for row selection and Tab to leave for the editor. Opening or expanding search focuses its name field, which never scrolls away. Calendar minimum geometry includes every week under the applied stylesheet. The budget/search probes send keys only to actual focus and exercise each language/theme/desktop combination at a checked native pixel ratio; hidden-window action setup does not establish operating-system shortcut delivery or screen-reader speech.

Details contains a copyable target folder, growth-trend and budget buttons, and explicit unavailable
reasons for unscanned, busy, closing, linked or combined-root selections. Actions recheck the owning
window's current context; a file uses its containing folder. Opening and closing preserves the tab,
tree selection and scroll. The hidden analysis tab bar has no Tab stop; its active page controls and
visible navigation remain reachable. Focused details controls remain in view after resizing or translation.
Workspace budget counts are keyboard buttons for over-limit and unknown rules, with waiting included
in unknown. The temporary filter precedes the table in Tab order. Hidden edited rules show their
name and status; filtering and refresh keep the draft. No matching rules and no saved rules have
different messages. Existing folder budgets open by normalized path without creating a duplicate.
`test/test_context_ux.py` checks these guards, identity, focus and one-query history routing.
`tools/verify_context_ux.py` repeats the real modal history route, folder budget and count-button paths
in native hidden windows for five languages, two sizes and light/dark/simulated contrast, checking
the actual pixel ratio and saving screenshots. It sends Qt events only to the actual focus widget.
