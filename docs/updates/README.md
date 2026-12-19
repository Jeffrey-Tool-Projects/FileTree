# docs/updates: update log index

`progress.md` holds only work that is **not done yet**. Everything that *was* done (what changed, measured numbers, decisions, snapshots) is recorded here: **one batch file per month**, one entry per piece of work, each entry with a fixed-format ID and tags, and one row per entry in the index below.

> No TODOs here. If an entry mentions something still open, it only points to it (e.g. "open item: `progress.md` #3"); the item itself lives in `progress.md`.

## How to query

Run from the repository root:

| To find | Command |
|---|---|
| every entry, one line each | `rg -n "^## U-2" docs/updates` |
| entries of one type | `rg -n "^## U-2.*#done" docs/updates` |
| entries with a topic tag | `rg -n "^## U-2.*#<tag>" docs/updates` |
| one day or one month | `rg -n "^## U-202609" docs/updates` |
| the full text of one entry | `rg -n -A 60 "^## U-20260926-01" docs/updates` |
| any keyword | `rg -n "keyword" docs/updates` |

Without `rg`: `git grep -n "^## U-2" -- docs/updates`, or in PowerShell `Select-String -Path docs/updates/*.md -Pattern '^## U-2'`.

## Entry format

```markdown
## U-YYYYMMDD-NN · YYYY-MM-DD · one-line title · #type #topic

- **What**: ...
- **Result / numbers**: ...
- **Files**: `path` ...
- **Evidence**: commit, file:line, link ...
- **Open items**: none / see `progress.md` ...
```

- **ID**: `U-` + date + two-digit sequence for that day. IDs are never renumbered or reused, so code comments and other documents can cite them.
- **Type tag** (exactly one): `#done` finished `progress.md` item, `#snapshot` measurement or inventory, `#decision`, `#incident`, `#migration`, `#docs`, `#release`.
- Topic tags are free-form (`#scanner`, `#treemap`, ...).
- Keep conclusions, numbers, files and evidence; drop the reasoning trail and dead ends.

## Batch rules

1. One file per month: `docs/updates/YYYY-MM.md`. Append new entries at the end.
2. Over about 800 lines, continue in `YYYY-MM-b.md` (then `-c`) and list it in the batch table below.
3. **Claim the ID under a lock.** Several sessions may write this log at the same time, and without a lock two of them pick the same number:
   1. `mkdir docs/updates/.id-lock`. Creating a directory is atomic, so only one writer succeeds. If it already exists, someone else is claiming: wait a few seconds and retry. A lock older than 10 minutes is stale and may be removed.
   2. Find the day's last number with `rg -n "^## U-YYYYMMDD" docs/updates` and write the heading line and the index row.
   3. `rmdir docs/updates/.id-lock`, then fill in the body. Git never tracks the empty lock directory.
   4. Before committing, `rg -c "^## U-<your ID>" docs/updates` must report one match in total.
4. **One line per index row**: title only (about 60 characters), no summary.
5. Never rewrite a recorded entry. Correct it with a new `#decision` or `#incident` entry and add "→ corrected in U-..." to the old one.

## When a `progress.md` item is done

In the same commit: delete the item from `progress.md`, add a `#done` entry here that names it, and add its index row.

---

## Batches

| Batch | Covers |
|---|---|
| [2026-12-b](2026-12-b.md) | 2026-12（第 29～38 階段） |
| [2026-12](2026-12.md) | 2026-12 |
| [2026-11-b](2026-11-b.md) | 2026-11 |
| [2026-11](2026-11.md) | 2026-11 |
| [2026-10-e](2026-10-e.md) | 2026-10 |
| [2026-10-d](2026-10-d.md) | 2026-10 |
| [2026-10-c](2026-10-c.md) | 2026-10 |
| [2026-10-b](2026-10-b.md) | 2026-10 |
| [2026-10](2026-10.md) | 2026-10 |
| [2026-09](2026-09.md) | 2026-09 |

## Index (newest first)

| ID | Date | Title | Tags | Batch |
|---|---|---|---|---|
| U-20261219-10 | 2026-12-19 | 介面改進第 2 期：資訊架構收斂 | #done #gui #navigation #ux | [2026-12-b](2026-12-b.md) |
| U-20261219-11 | 2026-12-19 | 介面改進第 3 期：審查與操作流程 | #done #gui #cleanup #ux | [2026-12-b](2026-12-b.md) |
| U-20261220-01 | 2026-12-20 | 介面改進第 4 期：資料檢視一致性（大部分） | #gui #ux #lists | [2026-12-b](2026-12-b.md) |
| U-20261220-02 | 2026-12-20 | 介面改進第 5 期：視覺系統 | #done #gui #visual #ux | [2026-12-b](2026-12-b.md) |
| U-20261219-09 | 2026-12-19 | 介面改進第 1 期：安全與狀態正確 | #done #gui #review #ux | [2026-12-b](2026-12-b.md) |
| U-20261219-08 | 2026-12-19 | 介面與使用體驗改進規劃：現況、四份審查與七期計畫 | #docs #decision #gui | [2026-12-b](2026-12-b.md) |
| U-20261219-07 | 2026-12-19 | README、架構、測試與階段規劃文件跟上第 19～28 階段的結案 | #docs | [2026-12-b](2026-12-b.md) |
| U-20261219-06 | 2026-12-19 | PR #69 程式碼審查的 10 項發現全部修正 | #fix #review #release | [2026-12-b](2026-12-b.md) |
| U-20261219-05 | 2026-12-19 | 媒體快速與完整讀取依格式列出耗時與成功率 | #done #media #performance | [2026-12-b](2026-12-b.md) |
| U-20261219-04 | 2026-12-19 | 每條清理規則都有命中、排除與模擬執行案例 | #done #cleanup #test | [2026-12-b](2026-12-b.md) |
| U-20261219-03 | 2026-12-19 | 跟隨變更說明整個重讀的原因，補 SMB 逾時與拔除模擬 | #done #scan #follow #verification | [2026-12-b](2026-12-b.md) |
| U-20261219-02 | 2026-12-19 | 首頁與結果頁文字裁切、視窗還原檢查，修正換行勾選框被切掉 | #done #gui #layout #verification | [2026-12-b](2026-12-b.md) |
| U-20261219-01 | 2026-12-19 | 混合來源批次在真實資源回收筒移入與復原，復原不再每筆等 15 秒 | #done #trash #undo #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-19 | 2026-12-18 | 提權測試不再讓 pace_workers 留在整個測試程序中 | #incident #ci #test | [2026-12-b](2026-12-b.md) |
| U-20261218-18 | 2026-12-18 | 修正 PR #69 的測試逾時、文字大小外洩與 SonarCloud 安全性評等 | #incident #ci #sonar | [2026-12-b](2026-12-b.md) |
| U-20261218-17 | 2026-12-18 | 使用者實機驗證 UAC 同意與取消，並修正提權未生效時的無限重啟 | #snapshot #elevation #fix #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-16 | 2026-12-18 | 在拋棄式 Windows 執行機驗證編譯版 MSI 安裝、升級、啟動、關閉與移除 | #done #release #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-15 | 2026-12-18 | Ctrl+滾輪改用單一應用程式事件篩選器，修正 macOS CI 計時器停滯 | #incident #ci #gui | [2026-12-b](2026-12-b.md) |
| U-20261218-14 | 2026-12-18 | 確認 CI 的 Windows 工作實際讀取檔案表，未略過實機測試 | #snapshot #ci #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-13 | 2026-12-18 | 確認已發行的 0.2.22 wheel 與 Windows 獨立版含檔案表讀取模組 | #snapshot #release #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-12 | 2026-12-18 | 資料磁碟 D 上比對檔案表掃描，找出並修正資料夾被誤判為已變更的原因 | #snapshot #scanner #verification #fix | [2026-12-b](2026-12-b.md) |
| U-20261218-11 | 2026-12-18 | 在本機核對 LINE、WSL 與 Podman 路徑，LINE 媒體與舊版只列入盤點 | #snapshot #cleanup #verification | [2026-12-b](2026-12-b.md) |
| U-20261218-10 | 2026-12-18 | 補上 WizTree 的拖出複製、Ctrl+滾輪、重音搜尋、工作列進度與快速鍵 | #snapshot #gui #search #cli | [2026-12-b](2026-12-b.md) |
| U-20261218-09 | 2026-12-18 | 開啟 WizTree／FileTree 的 CSV 檔案清單為唯讀結果（對照 WizTree Shift+F3） | #done #import #gui | [2026-12-b](2026-12-b.md) |
| U-20261218-08 | 2026-12-18 | 命令列輸出矩形圖 PNG、檔案類型 CSV、深度上限與排序（對照 WizTree） | #done #cli | [2026-12-b](2026-12-b.md) |
| U-20261218-07 | 2026-12-18 | 資料夾樹新增「內容最後變更」欄（對照 WizTree 最大修改日期） | #done #gui #tree | [2026-12-b](2026-12-b.md) |
| U-20261218-06 | 2026-12-18 | 大小可改以 1,000 為進位顯示（對照 WizTree 4.34） | #done #gui #units | [2026-12-b](2026-12-b.md) |
| U-20261218-05 | 2026-12-18 | 資料夾樹全部展開與全部收合（對照 WizTree Shift+F4／F4） | #done #gui #tree | [2026-12-b](2026-12-b.md) |
| U-20261218-04 | 2026-12-18 | 命令列匯出檔名支援 %d 日期與 %t 時間（對照 WizTree） | #snapshot #cli | [2026-12-b](2026-12-b.md) |
| U-20261218-03 | 2026-12-18 | 搜尋新增 alloc、namelen、pathlen 條件（對照 WizTree） | #snapshot #search | [2026-12-b](2026-12-b.md) |
| U-20261218-02 | 2026-12-18 | 應用程式分頁新增殘留資料規則，找出已移除程式留下的資料夾 | #snapshot #programs #cleanup | [2026-12-b](2026-12-b.md) |
| U-20261218-01 | 2026-12-18 | 修正單獨重新啟動變更來源測試的時序競爭 | #incident #ci #test | [2026-12-b](2026-12-b.md) |
| U-20261217-101 | 2026-12-17 | 修正 PR #63 在 Windows CI 失敗的六項測試 | #incident #ci #test | [2026-12-b](2026-12-b.md) |
| U-20261217-100 | 2026-12-17 | 修正 PR #63 的 Ruff 0.17 PLR0917 與 SonarCloud 可靠性、安全性評等 | #incident #ci #sonar | [2026-12-b](2026-12-b.md) |
| U-20261217-99 | 2026-12-17 | 第 30 階段百萬檔峰值記憶體達標：原生 286.785 MiB，相較 fb6774c 降 23.77% | #done #performance #memory | [2026-12-b](2026-12-b.md) |
| U-20261217-98 | 2026-12-17 | Node 的 owner、accounting、is_link 共用一個欄位，每個節點由 144 B 降為 128 B | #snapshot #performance #memory | [2026-12-b](2026-12-b.md) |
| U-20261217-97 | 2026-12-17 | 掃描時共用相等的檔名、時間與大小物件，並逐筆釋放原生讀取列 | #snapshot #performance #scan | [2026-12-b](2026-12-b.md) |
| U-20261217-96 | 2026-12-17 | 記錄 162d0a5 的獨立驗收證據：測試、版面、1,000 輪工作區循環與 Windows 封裝 | #verification #docs | [2026-12-b](2026-12-b.md) |
| U-20261217-95 | 2026-12-17 | 合併 01b78f2，工作區循環量測改用嵌入的圖片影片頁面，記錄有 FFprobe 環境的媒體暖讀量測 | #merge #workspace #media #done | [2026-12-b](2026-12-b.md) |
| U-20261217-94 | 2026-12-17 | 媒體快取命中更快（快速模式暖讀降 75～78%），任務保留修正後不再留住舊樹 | #performance #media #memory | [2026-12-b](2026-12-b.md) |
| U-20261217-93 | 2026-12-17 | 預先同步 89c3d0c 的歷史粗時鐘排序，準備與另一分支整合 | #history #merge | [2026-12-b](2026-12-b.md) |
| U-20261217-92 | 2026-12-17 | 結束的任務立即釋放工作與掃描樹，任務結果依實際成敗分類 | #fix #tasks #memory | [2026-12-b](2026-12-b.md) |
| U-20261217-91 | 2026-12-17 | 待審清單成為工作區頁面，可檢視、移除、清空後再進入原有審查 | #gui #workspace #review | [2026-12-b](2026-12-b.md) |
| U-20261217-90 | 2026-12-17 | 文字判斷改用 C 層計數控制字元，媒體快速模式暖讀重新量測 | #performance #media | [2026-12-b](2026-12-b.md) |
| U-20261217-89 | 2026-12-17 | 100 萬個實體檔案掃描壓測，一般與低記憶體模式 | #stress #performance #scan | [2026-12-b](2026-12-b.md) |
| U-20261217-88 | 2026-12-17 | 圖片影片改為工作區內的頁面，開啟期間保留掃描鎖定 | #gui #workspace #media | [2026-12-b](2026-12-b.md) |
| U-20261217-87 | 2026-12-17 | 說明文件補上媒體原始錯誤、縮圖清除、比較群組鍵盤、熱度圖選日與排程掃描警示 | #docs | [2026-12-b](2026-12-b.md) |
| U-20261217-86 | 2026-12-17 | 任務清單不再讀取已刪除的工作；圖片 10 萬、影片 1 萬與 50 萬筆日常操作壓測 | #fix #tasks #stress | [2026-12-b](2026-12-b.md) |
| U-20261217-85 | 2026-12-17 | 送審容量試算改為批次累加，10 萬／50 萬筆送審達 150／800 ms 目標 | #snapshot #performance #cleanup | [2026-12-b](2026-12-b.md) |
| U-20261217-84 | 2026-12-17 | 可切換的低記憶體模式，限制掃描、整棵樹搜尋與縮圖快取 | #snapshot #performance #scan | [2026-12-b](2026-12-b.md) |
| U-20261217-83 | 2026-12-17 | 比較視窗切換上一組下一組，鍵盤保留與加入待審 | #done #duplicates | [2026-12-b](2026-12-b.md) |
| U-20261217-82 | 2026-12-17 | 熱度圖選日列出該日檔案，矩形圖與放射圖可依大小著色 | #done #charts | [2026-12-b](2026-12-b.md) |
| U-20261217-81 | 2026-12-17 | 媒體快取命中不再開檔，純圖片暖讀降幅 87～91% | #snapshot #media #performance | [2026-12-b](2026-12-b.md) |
| U-20261217-80 | 2026-12-17 | 媒體失敗保存原始錯誤，縮圖記憶體設上限並可清除 | #snapshot #media | [2026-12-b](2026-12-b.md) |
| U-20261217-79 | 2026-12-17 | 背景工作與掃描歷史嵌入工作區，版面矩陣 80 組通過 | #snapshot #gui #navigation | [2026-12-b](2026-12-b.md) |
| U-20261217-78 | 2026-12-17 | 背景工作的優先順序、對話框工作的進度與停止 | #done #tasks | [2026-12-b](2026-12-b.md) |
| U-20261217-77 | 2026-12-17 | 暫存異常與清理後回升接到背景通知與總覽 | #done #history | [2026-12-b](2026-12-b.md) |
| U-20261217-76 | 2026-12-17 | 整理規則編輯器、範本保存與專輯欄位 | #done #organize | [2026-12-b](2026-12-b.md) |
| U-20261217-75 | 2026-12-17 | 相似文件改用分段雜湊分組，修正相同文件漏列與記憶體失控 | #incident #duplicates #performance | [2026-12-b](2026-12-b.md) |
| U-20261217-74 | 2026-12-17 | 任務結果改由工作本身回報，不再把消失的工作記為完成 | #incident #tasks | [2026-12-b](2026-12-b.md) |
| U-20261217-73 | 2026-12-17 | 修正 {name} 被當成流水號、根目錄 {parent} 與跨規則同名目的地 | #incident #organize | [2026-12-b](2026-12-b.md) |
| U-20261217-72 | 2026-12-17 | CacheClip 與 .dropbox.cache 改為只盤點，略過副檔名保護任何深度 | #incident #cleanup | [2026-12-b](2026-12-b.md) |
| U-20261217-71 | 2026-12-17 | 任務中心關閉時也記錄背景工作 | #snapshot #tasks | [2026-12-b](2026-12-b.md) |
| U-20261217-70 | 2026-12-17 | 第 29～38 階段整合審查與本機壓測 | #snapshot #review #performance | [2026-12-b](2026-12-b.md) |
| U-20261217-69 | 2026-12-17 | 容量增長原因推斷、單日增量與歷史保留期 | #snapshot #history | [2026-12-b](2026-12-b.md) |
| U-20261217-68 | 2026-12-17 | 改名樣式擴充、依類型分組與整理範本規則 | #snapshot #organize | [2026-12-b](2026-12-b.md) |
| U-20261217-67 | 2026-12-17 | 相似文件比對、串接保留條件與疊圖比較 | #snapshot #duplicates | [2026-12-b](2026-12-b.md) |
| U-20261217-66 | 2026-12-17 | 檔案類型環形圖、修改時間與增長熱度圖 | #snapshot #charts | [2026-12-b](2026-12-b.md) |
| U-20261217-65 | 2026-12-17 | 媒體清單標記解析度方向位元率並可匯出 | #snapshot #media | [2026-12-b](2026-12-b.md) |
| U-20261217-64 | 2026-12-17 | 智慧清理新增三類快取規則與建議篩選 | #snapshot #cleanup | [2026-12-b](2026-12-b.md) |
| U-20261217-63 | 2026-12-17 | 總覽八張卡片、頁面上一頁下一頁與導覽工具入口 | #snapshot #gui #navigation | [2026-12-b](2026-12-b.md) |
| U-20261217-62 | 2026-12-17 | 任務中心以單一清單列出所有背景工作 | #snapshot #tasks #gui | [2026-12-b](2026-12-b.md) |
| U-20261217-61 | 2026-12-17 | 智慧清理長群組分批載入，全選仍涵蓋未載入項目 | #snapshot #performance #cleanup | [2026-12-b](2026-12-b.md) |
| U-20261217-60 | 2026-12-17 | 縮短大量候選項目的送審與摘要時間 | #snapshot #performance | [2026-12-b](2026-12-b.md) |
| U-20261217-20 | 2026-12-17 | 關閉測試的 faulthandler 替身改為接受關鍵字參數 | #incident #ci | [2026-12](2026-12.md) |
| U-20261217-19 | 2026-12-17 | 修正 Linux 結束時當機，並讓歷程時間在粗略時鐘下仍有先後順序 | #done #ci #history | [2026-12](2026-12.md) |
| U-20261217-18 | 2026-12-17 | Qt 測試收尾時檢查工作等待結果並保留診斷 | #done #test | [2026-12](2026-12.md) |
| U-20261217-17 | 2026-12-17 | MSI 驗證測試資料補上原生模組與 Python 執行環境 | #done #ci #distribution | [2026-12](2026-12.md) |
| U-20261217-16 | 2026-12-17 | 限制重複檔案比對佇列並在派工期間回應取消 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-15 | 2026-12-17 | 大型目錄搜尋與排名時立即回應取消 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-14 | 2026-12-17 | 驗證取消掃描後立即重啟與關閉讀取中的媒體明細 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-13 | 2026-12-17 | 限制掃描時重複檔名的記憶體用量 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-12 | 2026-12-17 | macOS 開啟 .Trashes 內的垃圾桶時不再同時使用兩種不跟隨連結旗標 | #incident #trash #macos | [2026-12](2026-12.md) |
| U-20261217-11 | 2026-12-17 | 智慧清理更新時保留已收合的群組 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261217-10 | 2026-12-17 | 修正 Windows 封裝漏帶原生掃描器的 Python 穩定 ABI 程式庫 | #done #build | [2026-12](2026-12.md) |
| U-20261217-09 | 2026-12-17 | 量測大型目錄掃描的程序記憶體峰值 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-08 | 2026-12-17 | 欄位寬度記錄在標題列銷毀時不再拋出例外 | #incident #gui | [2026-12](2026-12.md) |
| U-20261217-07 | 2026-12-17 | 媒體縮圖優先讀取捲動後可見的檔案 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-06 | 2026-12-17 | 減少檔案快照驗證的重複解碼 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-05 | 2026-12-17 | 修正媒體檔案刷新時沿用舊尺寸的問題 | #done #performance | [2026-12](2026-12.md) |
| U-20261217-04 | 2026-12-17 | Windows MSI 封裝後核對安裝路徑與檔案內容 | #done #release | [2026-12](2026-12.md) |
| U-20261217-03 | 2026-12-17 | 讀取資料夾的測試替身與驗證工具轉傳關鍵字參數 | #incident #ci | [2026-12](2026-12.md) |
| U-20261217-02 | 2026-12-17 | 發布草稿檢查原生模組及 ZIP 內容完整性 | #done #release | [2026-12](2026-12.md) |
| U-20261217-01 | 2026-12-17 | 降低 Windows 跟隨變更的閒置查詢次數 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-67 | 2026-12-16 | 新增完整主視窗長時間測量工具 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-66 | 2026-12-16 | 新增五種排程情境及三種匯出報表範本 | #done #automation | [2026-12](2026-12.md) |
| U-20261216-65 | 2026-12-16 | 背景排程支援三種優先順序 | #done #automation | [2026-12](2026-12.md) |
| U-20261216-64 | 2026-12-16 | 背景監視可選擇掛載磁碟時通知 | #done #automation | [2026-12](2026-12.md) |
| U-20261216-63 | 2026-12-16 | 背景排程可匯出 JSON 並在匯入前核對路徑與條件 | #done #automation | [2026-12](2026-12.md) |
| U-20261216-62 | 2026-12-16 | 多磁碟可用空間門檻與不足量預覽 | #done #storage | [2026-12](2026-12.md) |
| U-20261216-61 | 2026-12-16 | 過大的 MKV 尺寸欄位改為回報格式錯誤 | #incident #media | [2026-12](2026-12.md) |
| U-20261216-60 | 2026-12-16 | 實體磁碟顯示 SSD 額定耐寫餘量與相鄰讀數的寫入增量 | #done #storage | [2026-12](2026-12.md) |
| U-20261216-59 | 2026-12-16 | 資料夾變化可依應用程式淨增減排行查看明細 | #done #storage | [2026-12](2026-12.md) |
| U-20261216-58 | 2026-12-16 | 修正 CI 的 Linux TIFF 當機、ruff 0.17.6 規則與歷程測試 | #incident #ci | [2026-12](2026-12.md) |
| U-20261216-57 | 2026-12-16 | 磁碟總覽顯示近 1、7、30 天實測用量變化 | #done #storage | [2026-12](2026-12.md) |
| U-20261216-56 | 2026-12-16 | macOS 對話框保留視窗按鈕，版面依比例還原 | #incident #gui #macos | [2026-12](2026-12.md) |
| U-20261216-55 | 2026-12-16 | 批次佇列支援暫停、繼續與排隊時停止 | #done #search | [2026-12](2026-12.md) |
| U-20261216-54 | 2026-12-16 | 批次改名、移動與複製可左右核對路徑及結果 | #done #search | [2026-12](2026-12.md) |
| U-20261216-53 | 2026-12-16 | 搜尋可組合條件與排除項目 | #done #search | [2026-12](2026-12.md) |
| U-20261216-50 | 2026-12-16 | 匯出完整搜尋結果並核對摘要容量 | #done #search | [2026-12](2026-12.md) |
| U-20261216-52 | 2026-12-16 | 修正審查剩下的日誌保留、行程名稱、媒體與跟隨變更問題 | #incident #review | [2026-12](2026-12.md) |
| U-20261216-51 | 2026-12-16 | 修正 macOS 垃圾桶的權限、計數與磁碟區範圍 | #done #trash #macos | [2026-12](2026-12.md) |
| U-20261216-49 | 2026-12-16 | 釋放排除與說明對話框，並回報無法停止的 compact.exe | #incident #gui | [2026-12](2026-12.md) |
| U-20261216-48 | 2026-12-16 | 影片時間軸可讀取前 8 MiB 以外的影格 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-47 | 2026-12-16 | 視窗重試、歷程、狀態列、分析工作與跟隨變更的修正 | #incident #gui | [2026-12](2026-12.md) |
| U-20261216-46 | 2026-12-16 | 依 EXIF 拍攝時間與畫面相似度尋找疑似連拍照片 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-45 | 2026-12-16 | 相似資料夾可直接檢視差異並驗證選取的檔案 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-44 | 2026-12-16 | 以資料夾身分判斷目的地是否位於來源資料夾內 | #incident #safety | [2026-12](2026-12.md) |
| U-20261216-43 | 2026-12-16 | 大型動態 GIF、相機原始檔尺寸與損毀預測檔的修正 | #incident #media | [2026-12](2026-12.md) |
| U-20261216-42 | 2026-12-16 | 比對重新壓縮的 ZIP 內容 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-41 | 2026-12-16 | 移除或重新掃描排除資料夾時保持資料夾數正確 | #incident #scanner | [2026-12](2026-12.md) |
| U-20261216-40 | 2026-12-16 | 影片比較支援同步時間軸與前三個關鍵影格 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-39 | 2026-12-16 | 依照片實際格式與解析度顯示保留建議 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-38 | 2026-12-16 | 副本比較可固定左欄並同步捲動三張照片 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261216-37 | 2026-12-16 | 媒體清單可重新讀取已變更檔案 | #done #media | [2026-12](2026-12.md) |
| U-20261216-36 | 2026-12-16 | 媒體分析可選快速讀取或完整讀取 | #done #media | [2026-12](2026-12.md) |
| U-20261216-35 | 2026-12-16 | 圖片與影片新增六種分類瀏覽與明細操作 | #done #media | [2026-12](2026-12.md) |
| U-20261216-34 | 2026-12-16 | 圖片與影片新增格式統計及逐檔診斷 | #done #media | [2026-12](2026-12.md) |
| U-20261216-33 | 2026-12-16 | 限縮 Epic Games Launcher 快取名稱並補齊 macOS 路徑 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-32 | 2026-12-16 | 清理規則顯示版本與上次命中時間 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-31 | 2026-12-16 | 變更應用程式快取保留天數後讓舊排程提案失效 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-30 | 2026-12-16 | 18 種應用程式與瀏覽器可分別設定快取保留天數 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-29 | 2026-12-16 | 智慧清理與審查可手動檢查應用程式執行狀態 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-28 | 2026-12-16 | 以本機程序名稱比對已知應用程式 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-27 | 2026-12-16 | 智慧清理分別辨識 NVIDIA CUDA 與 CuPy 編譯快取 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-26 | 2026-12-16 | 同層送審項目共用祖先檢查並保留原序 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-25 | 2026-12-16 | 大型審查卡片直接定位首尾項目 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-24 | 2026-12-16 | 減少大量同層檔案送審時的重複路徑檢查 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-23 | 2026-12-16 | 待審明細提前提示逐項復原限制 | #done #gui | [2026-12](2026-12.md) |
| U-20261216-22 | 2026-12-16 | 清理完成摘要分列批次與掃描間的可用空間變化 | #done #gui | [2026-12](2026-12.md) |
| U-20261216-21 | 2026-12-16 | 操作歷史與逐項 CSV 保留待審來源 | #done #gui | [2026-12](2026-12.md) |
| U-20261216-20 | 2026-12-16 | 四種分析結果共用同分頁的待審清單 | #done #gui | [2026-12](2026-12.md) |
| U-20261216-19 | 2026-12-16 | 補驗複製後批次移除的核准範圍 | #done #test | [2026-12](2026-12.md) |
| U-20261216-18 | 2026-12-16 | 補充第 19～28 階段的操作情境與驗收順序 | #done #docs | [2026-12](2026-12.md) |
| U-20261216-17 | 2026-12-16 | 建立同次掃描的集中審查清單 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261216-16 | 2026-12-16 | 依可用記憶體調節自動讀取及跨分頁分析 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-15 | 2026-12-16 | 優先讀取掃描樹上選取的等待中資料夾 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-14 | 2026-12-16 | 整批重複檔案共用一次空間查詢 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-13 | 2026-12-16 | 限制清理審查的並行試算工作 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-12 | 2026-12-16 | 減少大型群組首次展開的重複排版 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-11 | 2026-12-16 | 減少大量清理送審的系統路徑檢查耗時 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-10 | 2026-12-16 | 大型資料夾分批檢查取消訊號 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-09 | 2026-12-16 | 逐筆讀取大型資料夾的檔案資訊 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-08 | 2026-12-16 | 自動掃描依磁碟類型限制並行讀取 | #done #performance | [2026-12](2026-12.md) |
| U-20261216-07 | 2026-12-16 | 首頁快速入門、分頁摘要與導覽動畫 | #done #ui | [2026-12](2026-12.md) |
| U-20261216-06 | 2026-12-16 | 第 19～28 階段擴充規劃與驗收條件 | #docs #plan | [2026-12](2026-12.md) |
| U-20261216-05 | 2026-12-16 | 滑鼠側鍵導覽與窗格偏好 | #done #ui | [2026-12](2026-12.md) |
| U-20261216-04 | 2026-12-16 | 首頁顯示磁碟類型 | #done #ui | [2026-12](2026-12.md) |
| U-20261216-03 | 2026-12-16 | 掃描總覽的數值導覽與資料夾占比 | #done #ui | [2026-12](2026-12.md) |
| U-20261216-02 | 2026-12-16 | 首頁快速掃描與釘選資料夾 | #done #ui | [2026-12](2026-12.md) |
| U-20261216-01 | 2026-12-16 | 智慧清理 24 小時驗收與資源追蹤 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261215-22 | 2026-12-15 | 掃描完成預設開啟總覽 | #done #ui | [2026-12](2026-12.md) |
| U-20261215-21 | 2026-12-15 | 快速切換篩選後重新載入縮圖 | #done #media | [2026-12](2026-12.md) |
| U-20261215-20 | 2026-12-15 | 智慧清理連續刷新後的工作釋放 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261215-19 | 2026-12-15 | 介面配置名稱提示與鍵盤操作 | #done #ui | [2026-12](2026-12.md) |
| U-20261215-18 | 2026-12-15 | 媒體索引批次讀取與快取重新驗證 | #done #media | [2026-12](2026-12.md) |
| U-20261215-17 | 2026-12-15 | 修正受保護路徑、縮圖重讀及排程阻塞 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261215-16 | 2026-12-15 | 多組背景排程與可攜介面配置 | #done #automation | [2026-12](2026-12.md) |
| U-20261215-15 | 2026-12-15 | 組合搜尋與批次分類 | #done #search | [2026-12](2026-12.md) |
| U-20261215-14 | 2026-12-15 | 跨格式重複與相似檔案審核 | #done #duplicates | [2026-12](2026-12.md) |
| U-20261215-13 | 2026-12-15 | 磁碟健康歷史與容量異常提醒 | #done #storage | [2026-12](2026-12.md) |
| U-20261215-12 | 2026-12-15 | 即時清理細分更新、四級風險與掃描總覽 | #done #ui | [2026-12](2026-12.md) |
| U-20261215-11 | 2026-12-15 | 應用程式來源、執行環境與歷史增減 | #done #storage | [2026-12](2026-12.md) |
| U-20261215-10 | 2026-12-15 | 媒體縮圖與拍攝及串流資訊 | #done #media | [2026-12](2026-12.md) |
| U-20261215-09 | 2026-12-15 | 本機掃描索引與自適應媒體讀取 | #done #scan | [2026-12](2026-12.md) |
| U-20261215-08 | 2026-12-15 | 背景排程、條件與通知 | #done #automation | [2026-12](2026-12.md) |
| U-20261215-07 | 2026-12-15 | 清理歷史統計與重新審核 | #done #history | [2026-12](2026-12.md) |
| U-20261215-06 | 2026-12-15 | 應用程式用量明細與成長比較 | #done #storage | [2026-12](2026-12.md) |
| U-20261215-05 | 2026-12-15 | 掃描總覽、智慧清理篩選與介面偏好 | #done #ui | [2026-12](2026-12.md) |
| U-20261215-04 | 2026-12-15 | 媒體檔頭快取、預覽與跨資料夾比對 | #done #media | [2026-12](2026-12.md) |
| U-20261215-03 | 2026-12-15 | 清理規則管理與專案快取辨識 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261215-02 | 2026-12-15 | 背景工作與跟隨變更控制 | #done #ui | [2026-12](2026-12.md) |
| U-20261215-01 | 2026-12-15 | 智慧清理增量分析 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261214-17 | 2026-12-14 | 手動審查可全部選取與取消全選 | #done #cleanup #ui | [2026-12](2026-12.md) |
| U-20261214-16 | 2026-12-14 | 智慧清理保留摘要並合併連續變更 | #done #cleanup #ui | [2026-12](2026-12.md) |
| U-20261214-15 | 2026-12-14 | 智慧清理全選審查與跟隨變更清單更新 | #done #cleanup #ui | [2026-12](2026-12.md) |
| U-20261214-14 | 2026-12-14 | 修正清理排除、個人資料夾保護、用量統計與媒體重試 | #done #cleanup #media | [2026-12](2026-12.md) |
| U-20261214-13 | 2026-12-14 | 智慧清理擴充、持續排除與應用程式用量 | #done #cleanup #ui | [2026-12](2026-12.md) |
| U-20261214-12 | 2026-12-14 | 擴充智慧清理快取與專案建置目錄 | #done #cleanup | [2026-12](2026-12.md) |
| U-20261214-11 | 2026-12-14 | 媒體分類明細、SVG 畫布與硬連結路徑 | #done #ui #media | [2026-12](2026-12.md) |
| U-20261214-10 | 2026-12-14 | 圖片與影片大小預設使用 MB | #done #ui #media | [2026-12](2026-12.md) |
| U-20261214-09 | 2026-12-14 | 修正媒體誤判與 FFprobe 探測，依原因和副檔名篩選 | #done #ui #media | [2026-12](2026-12.md) |
| U-20261214-08 | 2026-12-14 | 媒體讀取診斷、重試與未知解析度分組 | #done #ui #media | [2026-12](2026-12.md) |
| U-20261214-07 | 2026-12-14 | 子視窗支援最大化、最小化、還原與拖曳縮放 | #done #ui | [2026-12](2026-12.md) |
| U-20261214-06 | 2026-12-14 | 媒體分組可查看明細並移到資源回收筒 | #done #ui #media | [2026-12](2026-12.md) |
| U-20261214-05 | 2026-12-14 | 加速圖片與影片標頭統計 | #done #performance #media | [2026-12](2026-12.md) |
| U-20261214-04 | 2026-12-14 | 掃描結果新增智慧清理與分析工具列 | #done #ui #cleanup | [2026-12](2026-12.md) |
| U-20261214-03 | 2026-12-14 | 視窗、控制項與文字依可用空間自動調整 | #done #ui #accessibility | [2026-12](2026-12.md) |
| U-20261214-02 | 2026-12-14 | 完成清理與重複檔卡片、首頁、導覽及容量報表 | #done #ui #cleanup #history | [2026-12](2026-12.md) |
| U-20261214-01 | 2026-12-14 | 修正多根掃描、報表、設定、歷史紀錄及建置輸出 | #incident #scanner #cli #gui #build | [2026-12](2026-12.md) |
| U-20261213-04 | 2026-12-13 | 分頁複製測試等待清理建議完成，避免重繪中斷複製 | #fix #test #ci | [2026-12](2026-12.md) |
| U-20261213-03 | 2026-12-13 | 永久刪除確認框測試涵蓋長路徑與非同步關閉 | #fix #test #ci | [2026-12](2026-12.md) |
| U-20261213-02 | 2026-12-13 | 新增巴哈姆特介紹文與五種語言的磁碟分析工具比較表 | #docs #readme | [2026-12](2026-12.md) |
| U-20261213-01 | 2026-12-13 | Nuitka 4.4.1 | #migration #tooling #ci | [2026-12](2026-12.md) |
| U-20261212-11 | 2026-12-12 | 永久刪除可在詢問中勾選後一併刪除唯讀項目 | #feature #gui #safety | [2026-12](2026-12.md) |
| U-20261212-10 | 2026-12-12 | 多項移除可同時進行；永久刪除加快（日誌批次寫入、路徑解析與 kernel32 載入各只做一次） | #feature #performance #gui | [2026-12](2026-12.md) |
| U-20261212-09 | 2026-12-12 | 查看資源回收筒內容；掃描後變動而未移動的項目可重新掃描再試；操作警告改用 QMessageBox | #feature #fix #gui | [2026-12](2026-12.md) |
| U-20261212-08 | 2026-12-12 | 刪除時不再卡住視窗；重複刪除與失敗項目只提醒、不阻擋 | #feature #gui | [2026-12](2026-12.md) |
| U-20261212-07 | 2026-12-12 | 主題測試前刪除先前測試已關閉但仍留存的視窗，macOS CI 不再逾時 | #fix #test #ci | [2026-12](2026-12.md) |
| U-20261212-06 | 2026-12-12 | 整合 Ruff 0.17.6、pycryptodomex、pycparser 與 Nuitka 更新 | #migration #tooling #ci | [2026-12](2026-12.md) |
| U-20261212-05 | 2026-12-12 | 新增 GitHub Pages 專案網站：五種語言的介紹與使用說明 | #feature #docs | [2026-12](2026-12.md) |
| U-20261212-04 | 2026-12-12 | 首頁的快速存取與最近資料夾卡片重複使用，不再每次換語言都重建 | #fix #performance #gui | [2026-12](2026-12.md) |
| U-20261212-03 | 2026-12-12 | 修正 dev CI：歷史對話框測試讀取不存在的欄位 | #fix #test | [2026-12](2026-12.md) |
| U-20261212-02 | 2026-12-12 | 視窗建立改為先掛上容器、卡片延後建立，CI 不再逾時 | #fix #performance #gui | [2026-12](2026-12.md) |
| U-20261212-01 | 2026-12-12 | 卡片清單與資料夾內容不再在關閉後留下文字大小訊號連線 | #fix #gui #performance | [2026-12](2026-12.md) |
| U-20261211-06 | 2026-12-11 | 修正 CI 找到的問題：卡片切換在表格尚無模型時當機、樹狀選取跳到資料夾 | #fix #gui | [2026-12](2026-12.md) |
| U-20261211-05 | 2026-12-11 | 關閉最後一個分頁時保留空白首頁，不再預設結束程式 | #feature #gui | [2026-12](2026-12.md) |
| U-20261211-04 | 2026-12-11 | 掃描改用較慢的 Python 讀取時說明原因 | #feature #scanner #gui | [2026-12](2026-12.md) |
| U-20261211-03 | 2026-12-11 | 結果頁所有清單改為卡片與大圖示，可切換表格 | #feature #gui | [2026-12](2026-12.md) |
| U-20261211-02 | 2026-12-11 | 資料夾內容預設為附大圖示的並排卡片，首頁加入快速存取與圖示卡片 | #feature #gui | [2026-12](2026-12.md) |
| U-20261211-01 | 2026-12-11 | 結果頁改為檔案總管式三窗格：資料夾內容清單與掃描卡片整合 | #feature #gui | [2026-12](2026-12.md) |
| U-20261207-02 | 2026-12-07 | 「應用程式」分頁依磁碟機區分與篩選，左側導覽列新增「AI 工具」與「Git」分頁 | #done #gui #cleanup | [2026-12](2026-12.md) |
| U-20261207-01 | 2026-12-07 | 掃描久未更新的 Git worktree、各類 AI 工具暫存與背景占用項目並在樹狀清單標示 | #done #cleanup #gui | [2026-12](2026-12.md) |
| U-20261203-03 | 2026-12-03 | 「應用程式」分頁顯示已安裝的應用程式與大小 | #feature #gui #windows | [2026-12](2026-12.md) |
| U-20261203-02 | 2026-12-03 | 擴大清理建議到程式可重新產生的資料 | #feature #cleanup | [2026-12](2026-12.md) |
| U-20261203-01 | 2026-12-03 | 刪除與移至資源回收筒時顯示進度列與停止按鈕 | #feature #gui #performance | [2026-12](2026-12.md) |
| U-20261126-30 | 2026-11-26 | 命令列只讀取一般的 .json 清理規則檔 | #done #fix #security | [2026-11-b](2026-11-b.md) |
| U-20261126-29 | 2026-11-26 | 完成全專案審查 | #done #review #fix | [2026-11-b](2026-11-b.md) |
| U-20261126-28 | 2026-11-26 | 全專案審查第七輪：日文與韓文 | #done #fix #review #i18n #docs | [2026-11-b](2026-11-b.md) |
| U-20261126-27 | 2026-11-26 | 全專案審查第六輪：結果畫面 | #done #fix #review #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-26 | 2026-11-26 | 全專案審查第五輪：對話框與服務 | #done #fix #review #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-25 | 2026-11-26 | 全專案審查第四輪：原生讀取與變更追蹤 | #done #fix #review #native | [2026-11-b](2026-11-b.md) |
| U-20261126-24 | 2026-11-26 | 全專案審查第三輪：核心模組 | #done #fix #review | [2026-11-b](2026-11-b.md) |
| U-20261126-23 | 2026-11-26 | 全專案審查第二輪：測試防護、工具與發行流程 | #done #fix #review #test #ci #security | [2026-11-b](2026-11-b.md) |
| U-20261126-22 | 2026-11-26 | 全專案審查第一輪：未發行的程式 | #done #fix #review | [2026-11-b](2026-11-b.md) |
| U-20261126-21 | 2026-11-26 | 修正 Windows CI 的時鐘誤差與測試殘留視窗 | #done #fix #test #ci | [2026-11-b](2026-11-b.md) |
| U-20261126-20 | 2026-11-26 | 依功能拆分 main_window.py | #done #refactor #gui | [2026-11-b](2026-11-b.md) |
| U-20261126-19 | 2026-11-26 | 新增以 SSH 唯讀掃描遠端資料夾 | #done #decision #feature #gui #security #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-18 | 2026-11-26 | 新增相似影片與音訊的候選搜尋 | #done #decision #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-17 | 2026-11-26 | 新增封存成 ZIP，驗證後才詢問原始資料 | #done #feature #safety #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-16 | 2026-11-26 | 新增比較多台電腦的掃描 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-15 | 2026-11-26 | 新增開發工具佔用與官方清理指令 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-14 | 2026-11-26 | 新增指令搜尋與自訂快速鍵 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-13 | 2026-11-26 | 詳細資訊可預覽圖片、文字與壓縮檔清單 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-12 | 2026-11-26 | 新增高對比主題、自訂強調色與色盲友善圖表配色 | #done #feature #gui #theme #accessibility #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-11 | 2026-11-26 | 命令列新增 search、duplicates、cleanup 與 budget | #done #feature #cli | [2026-11-b](2026-11-b.md) |
| U-20261126-10 | 2026-11-26 | 搜尋新增正規表示式、排除、擁有者與深度條件 | #done #feature #search #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-09 | 2026-11-26 | 新增問題檔案檢查 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-08 | 2026-11-26 | 新增自訂清理規則 | #done #feature #cleanup #safety #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-07 | 2026-11-26 | 圖表可依與儲存掃描相比的變化上色 | #done #feature #gui #charts #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-06 | 2026-11-26 | 新增可搜尋的設定視窗，並可匯出與匯入設定 | #done #feature #gui #i18n | [2026-11-b](2026-11-b.md) |
| U-20261126-05 | 2026-11-26 | 高度不足的視窗先收合結果頁的附加資訊再捲動 | #done #gui #ux | [2026-11-b](2026-11-b.md) |
| U-20261126-04 | 2026-11-26 | 啟動時不再載入 Excel 匯出套件 | #done #perf #gui | [2026-11-b](2026-11-b.md) |
| U-20261126-03 | 2026-11-26 | 使用說明五種語言重寫，介面名稱由字串表帶入 | #done #gui #i18n #docs | [2026-11-b](2026-11-b.md) |
| U-20261126-02 | 2026-11-26 | 字串表依語言拆成五個模組 | #migration #i18n #code-quality | [2026-11-b](2026-11-b.md) |
| U-20261126-01 | 2026-11-26 | 整合 Ruff 0.17.3、pytest 9.2.0 與鎖定檔相依套件更新 | #done #migration #tooling #ci | [2026-11-b](2026-11-b.md) |
| U-20261125-02 | 2026-11-25 | 提高淺色與深色主題的對比，重畫核取方塊與箭頭 | #feature #gui #theme #accessibility | [2026-11-b](2026-11-b.md) |
| U-20261125-01 | 2026-11-25 | 新增「文字大小」設定，使用說明改用較大的文字 | #feature #gui #i18n #accessibility | [2026-11-b](2026-11-b.md) |
| U-20261120-04 | 2026-11-20 | 修正兩個偶爾失敗的測試，以及只在 Windows 能通過的名稱查詢測試 | #test #ci | [2026-11](2026-11.md) |
| U-20261120-03 | 2026-11-20 | 「跟隨變更」在操作期間不中斷、硬連結只讀相關資料夾，並支援 macOS | #feature #perf #gui #macos | [2026-11](2026-11.md) |
| U-20261120-02 | 2026-11-20 | 在本機原生驗證「跟隨變更」只讀變動資料夾，並修正兩處多餘工作 | #validation #perf #gui | [2026-11](2026-11.md) |
| U-20261120-01 | 2026-11-20 | 「跟隨變更」只重新讀取變動的資料夾，不再重掃整個掃描 | #perf #gui #scan | [2026-11](2026-11.md) |
| U-20261119-07 | 2026-11-19 | 大型資料夾的加總、排序與清理比對也分頁讓路給視窗 | #perf #fix | [2026-11](2026-11.md) |
| U-20261119-06 | 2026-11-19 | 只拖動捲軸也會卡頓：清理建議背景工作沒有讓路給視窗 | #perf #gui #fix | [2026-11](2026-11.md) |
| U-20261119-05 | 2026-11-19 | 掃描結束後清理建議出現時，圖表卡住約 0.7 秒 | #perf #gui #fix | [2026-11](2026-11.md) |
| U-20261119-04 | 2026-11-19 | 長條圖在滑鼠移動與捲動時卡頓 | #perf #gui #fix | [2026-11](2026-11.md) |
| U-20261119-03 | 2026-11-19 | macOS 上在「還有更多項目」列按 Enter 沒有反應 | #incident #fix #gui #macos | [2026-11](2026-11.md) |
| U-20261119-02 | 2026-11-19 | 大型資料夾在檔案樹中分頁顯示，展開與更新不再卡頓 | #perf #gui #ux #i18n | [2026-11](2026-11.md) |
| U-20261119-01 | 2026-11-19 | 圖表上切換上下層時按 Enter 會重新掃描整個根目錄 | #done #fix #gui #scan | [2026-11](2026-11.md) |
| U-20261118-02 | 2026-11-18 | 掃描或操作進行中按下須等待的操作時說明原因 | #decision #gui #ux #i18n | [2026-11](2026-11.md) |
| U-20261118-01 | 2026-11-18 | 掃描中的即時更新依耗時拉開間隔，不再逐列通知資料夾 | #snapshot #perf #gui #scan | [2026-11](2026-11.md) |
| U-20261115-14 | 2026-11-15 | CI 發現一個測試以檔案表索引旗標當範例屬性 | #incident #ci #scanner #windows | [2026-11](2026-11.md) |
| U-20261115-13 | 2026-11-15 | 計入硬連結與其他分頁的刪除不再重掃整個根目錄 | #decision #gui #scan #perf | [2026-11](2026-11.md) |
| U-20261115-12 | 2026-11-15 | 新建立的空資料夾掃描後被判定已變更 | #incident #fix #scanner #native #windows | [2026-11](2026-11.md) |
| U-20261115-11 | 2026-11-15 | 「跟隨變更」開啟時，刪除後不再重掃整個根目錄 | #decision #gui #scan | [2026-11](2026-11.md) |
| U-20261115-10 | 2026-11-15 | 掃描完成後的三段整棵樹運算改由原生模組執行 | #snapshot #perf #core #native | [2026-11](2026-11.md) |
| U-20261115-09 | 2026-11-15 | 檔案表掃描改用專用的建樹路徑 | #snapshot #perf #scanner | [2026-11](2026-11.md) |
| U-20261115-08 | 2026-11-15 | 小資料夾不由檔案表讀取 | #decision #perf #scanner | [2026-11](2026-11.md) |
| U-20261115-07 | 2026-11-15 | 只要能用就由檔案表讀取，不再限於磁碟根目錄 | #decision #perf #scanner #gui #i18n | [2026-11](2026-11.md) |
| U-20261115-06 | 2026-11-15 | CI 發現檔案表的索引旗標與 Linux 專屬測試未更新 | #incident #ci #scanner #native | [2026-11](2026-11.md) |
| U-20261115-05 | 2026-11-15 | 整個 NTFS 磁碟的掃描改由主檔案表讀取 | #done #perf #scanner #native #windows #gui #i18n | [2026-11](2026-11.md) |
| U-20261115-04 | 2026-11-15 | 原生模組直接建立節點：量測無效益，不採用；保留資料夾檢查的修正 | #done #perf #scanner #native | [2026-11](2026-11.md) |
| U-20261115-03 | 2026-11-15 | 縮短讀完資料夾之後的容量帳本與歷史儲存 | #snapshot #perf #core | [2026-11](2026-11.md) |
| U-20261115-02 | 2026-11-15 | 量測「掃描時不逐檔查詢」的原型，決定不採用 | #snapshot #perf #scanner #native #windows | [2026-11](2026-11.md) |
| U-20261115-01 | 2026-11-15 | 掃描依 CPU 使用量自動調整讀取執行緒數 | #decision #perf #scanner #gui #i18n | [2026-11](2026-11.md) |
| U-20261114-18 | 2026-11-14 | 檔案操作後不再自動重新掃描，改為提示後由使用者要求 | #decision #gui #scan #i18n | [2026-11](2026-11.md) |
| U-20261114-17 | 2026-11-14 | 0.2.10 發行驗證：佔用空間少算的修正已在正式套件中生效 | #verification #release #windows | [2026-11](2026-11.md) |
| U-20261114-16 | 2026-11-14 | 操作前的檢查不再採信路徑查詢的 recall-on-open 位元 | #done #fix #windows | [2026-11](2026-11.md) |
| U-20261114-15 | 2026-11-14 | 移除實驗性的 MFT 稽核掃描 | #done #removal #scanner #windows | [2026-11](2026-11.md) |
| U-20261114-14 | 2026-11-14 | 修正尚未被開啟過的檔案被算成不佔空間，並放寬 MFT 稽核的連結數規則 | #fix #scanner #native #windows | [2026-11](2026-11.md) |
| U-20261114-13 | 2026-11-14 | 真實系統磁碟上的 MFT 稽核量測與 OneDrive 預留位置量測 | #verification #fix #scanner #windows | [2026-11](2026-11.md) |
| U-20261114-12 | 2026-11-14 | 檔案總管實際選取驗證，並修正磁碟根目錄開到桌面的問題 | #done #fix #verification #windows | [2026-11](2026-11.md) |
| U-20261114-11 | 2026-11-14 | 原生讀取在 FAT32 磁碟區會退回 Python 讀取，結果相同 | #verification #scanner #windows | [2026-11](2026-11.md) |
| U-20261114-10 | 2026-11-14 | 0.2.9 發行驗證：Windows wheel 與獨立版內含原生讀取模組 | #done #release #verification #windows | [2026-11](2026-11.md) |
| U-20261114-09 | 2026-11-14 | 發行工作流程建置含原生讀取模組的 Windows wheel 與獨立版 | #done #release #ci #build #windows | [2026-11](2026-11.md) |
| U-20261114-08 | 2026-11-14 | Windows 測試工作建置並要求原生讀取模組；修正 Python 3.11 與編譯版無法採用的問題 | #done #ci #build #core #windows | [2026-11](2026-11.md) |
| U-20261114-07 | 2026-11-14 | Windows 掃描新增選用的 C++ 資料夾讀取模組 | #done #perf #core #windows | [2026-11](2026-11.md) |
| U-20261114-06 | 2026-11-14 | 量測整棵樹的運算並修正 Python 熱點 | #done #perf #core | [2026-11](2026-11.md) |
| U-20261114-05 | 2026-11-14 | 新增需逐次確認的「永久刪除」 | #done #gui #safety #i18n | [2026-11](2026-11.md) |
| U-20261114-04 | 2026-11-14 | 視窗開啟大小依螢幕自動調整 | #done #gui #ux | [2026-11](2026-11.md) |
| U-20261114-03 | 2026-11-14 | 磁碟總覽新增剩餘空間預測 | #done #gui #volumes #i18n | [2026-11](2026-11.md) |
| U-20261114-02 | 2026-11-14 | 新增「釋放空間」計畫 | #done #gui #cleanup #i18n | [2026-11](2026-11.md) |
| U-20261114-01 | 2026-11-14 | 新增唯讀的「實體磁碟」檢視 | #done #gui #disks #i18n | [2026-11](2026-11.md) |
| U-20261113-01 | 2026-11-13 | 最大的檔案顯示大小長條與「可否刪除」建議 | #done #gui #cleanup #i18n | [2026-11](2026-11.md) |
| U-20261102-01 | 2026-11-02 | 要求 Python 3.11，不再支援 3.10 | #migration #deps #ci | [2026-11](2026-11.md) |
| U-20261030-01 | 2026-10-30 | 整合 Ruff 0.17.1 與測試鎖定檔相依套件更新 | #migration #tooling #ci | [2026-10-e](2026-10-e.md) |
| U-20261029-07 | 2026-10-29 | 確認清理鍵盤測試修正通過全部跨平台檢查 | #done #tests #gui | [2026-10-e](2026-10-e.md) |
| U-20261029-06 | 2026-10-29 | 明確建立清理詳情鍵盤測試的捲動條件 | #incident #tests #gui | [2026-10-e](2026-10-e.md) |
| U-20261029-05 | 2026-10-29 | 完成七項體驗改善的版面與鍵盤驗收 | #done #gui #ux #accessibility | [2026-10-e](2026-10-e.md) |
| U-20261029-04 | 2026-10-29 | 精簡清理審閱並保留完整操作資訊 | #done #gui #ux #cleanup | [2026-10-e](2026-10-e.md) |
| U-20261029-03 | 2026-10-29 | 銜接資料夾詳細資訊與趨勢及容量預算 | #done #gui #ux #workspace | [2026-10-e](2026-10-e.md) |
| U-20261029-02 | 2026-10-29 | 確認資料夾 Enter 修正通過跨平台檢查 | #done #gui #tests | [2026-10-e](2026-10-e.md) |
| U-20261029-01 | 2026-10-29 | 明確處理資料夾選擇器的 Enter 導航 | #incident #gui #tests | [2026-10-e](2026-10-e.md) |
| U-20261028-12 | 2026-10-28 | 整合歷史趨勢導航與共用鍵盤修正 | #done #gui #ux #history | [2026-10-e](2026-10-e.md) |
| U-20261028-11 | 2026-10-28 | 確認搜尋測試清理修正通過跨平台檢查 | #done #tests #gui | [2026-10-e](2026-10-e.md) |
| U-20261028-10 | 2026-10-28 | 明確清理獨立搜尋測試面板 | #incident #tests #gui | [2026-10-e](2026-10-e.md) |
| U-20261028-09 | 2026-10-28 | 分開範本儲存來源與載入預覽 | #done #gui #ux #workspace | [2026-10-e](2026-10-e.md) |
| U-20261028-08 | 2026-10-28 | 顯示與逐項解除搜尋條件 | #done #gui #ux #search | [2026-10-e](2026-10-e.md) |
| U-20261028-07 | 2026-10-28 | 改善容量預算的精確編輯與觀察狀態 | #done #gui #ux #capacity | [2026-10-e](2026-10-e.md) |
| U-20261028-06 | 2026-10-28 | Persist independent folder budgets and reminder episodes | #done #capacity #gui | [2026-10-e](2026-10-e.md) |
| U-20261028-05 | 2026-10-28 | Track selected-folder growth across compatible saved scans | #done #history #gui | [2026-10-e](2026-10-e.md) |
| U-20261028-04 | 2026-10-28 | Save and explicitly restore named workspace templates | #done #gui #settings | [2026-10-e](2026-10-e.md) |
| U-20261028-03 | 2026-10-28 | Confirm volume-row readiness across hosted checks | #done #tests | [2026-10-e](2026-10-e.md) |
| U-20261028-02 | 2026-10-28 | Wait for published volume rows before selecting them | #incident #tests | [2026-10-e](2026-10-e.md) |
| U-20261028-01 | 2026-10-28 | Support exact sizes and local calendar dates in saved searches | #done #search #gui | [2026-10-e](2026-10-e.md) |
| U-20261023-05 | 2026-10-23 | Finish worker lifetimes and reject unknown comparison identities | #done #scanner #lifecycle #capacity | [2026-10-e](2026-10-e.md) |
| U-20261023-04 | 2026-10-23 | Retain scalar cleanup outcomes and separately observed free space | #done #cleanup #gui | [2026-10-e](2026-10-e.md) |
| U-20261023-03 | 2026-10-23 | Save and explicitly load named single-path scan presets | #done #gui #settings | [2026-10-e](2026-10-e.md) |
| U-20261023-02 | 2026-10-23 | Guide scan results with captured folder and cleanup highlights | #done #gui #analysis | [2026-10-e](2026-10-e.md) |
| U-20261023-01 | 2026-10-23 | Close scan-worker and Windows path review findings | #done #scanner #windows | [2026-10-e](2026-10-e.md) |
| U-20261018-90 | 2026-10-18 | Re-apply emphasised fonts on every language change | #fix #gui #i18n | [2026-10-d](2026-10-d.md) |
| U-20261018-89 | 2026-10-18 | Emphasised labels follow the language font on macOS | #fix #gui #i18n | [2026-10-d](2026-10-d.md) |
| U-20261018-88 | 2026-10-18 | Welcome page drives as cards | #gui #ux | [2026-10-d](2026-10-d.md) |
| U-20261018-87 | 2026-10-18 | Flat, theme-aware treemap tiles | #gui #ux #charts | [2026-10-d](2026-10-d.md) |
| U-20261018-86 | 2026-10-18 | Calmer results header: state chip and caption capacity line | #gui #ux | [2026-10-d](2026-10-d.md) |
| U-20261018-85 | 2026-10-18 | Sidebar and tool bar icons; language font reaches every widget again | #gui #ux #i18n #fix | [2026-10-d](2026-10-d.md) |
| U-20261018-84 | 2026-10-18 | Fluent theme system for every theme | #gui #ux #theme | [2026-10-d](2026-10-d.md) |
| U-20261018-83 | 2026-10-18 | Close #96 (APFS refusal no longer reproduces) and #113 (PowerShell warm-up) | #ci #diagnostics #done | [2026-10-d](2026-10-d.md) |
| U-20261018-82 | 2026-10-18 | Hosted tallies: PowerShell warm-up and APFS image detach | #snapshot #ci #diagnostics | [2026-10-d](2026-10-d.md) |
| U-20261018-81 | 2026-10-18 | Properties and settings native calls audited; #95 closed | #snapshot #performance #gui #done | [2026-10-d](2026-10-d.md) |
| U-20261018-80 | 2026-10-18 | Bulk question and report details are built when opened | #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261018-79 | 2026-10-18 | Remaining clipboard pause is Qt rendering text for the pasting program | #snapshot #performance #diagnostics | [2026-10-d](2026-10-d.md) |
| U-20261018-78 | 2026-10-18 | Clipboard probe places GUI pauses against the native reader's call | #snapshot #diagnostics #performance | [2026-10-d](2026-10-d.md) |
| U-20261017-77 | 2026-10-17 | Duplicate membership rebuilds build paths only for ties | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-76 | 2026-10-17 | Live scan ticks repaint instead of relaying out; grouped fill audited | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-75 | 2026-10-17 | Folder-tree sorting audit: cheaper per-row relayout callbacks | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-74 | 2026-10-17 | Result-table filtering matches cached row text | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-73 | 2026-10-17 | Grouped headers read titles from their own model | #decision #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-72 | 2026-10-17 | Native grouped-list header layout still costs about 0.6 s per 100,000 rows | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-71 | 2026-10-17 | Hosted confirmation: UTF-8 clipboard publication and PowerShell warm-up | #snapshot #performance #diagnostics | [2026-10-d](2026-10-d.md) |
| U-20261017-70 | 2026-10-17 | Publish copied rows as UTF-8 bytes instead of a converted string | #snapshot #performance #gui #clipboard | [2026-10-d](2026-10-d.md) |
| U-20261017-69 | 2026-10-17 | Warm-up without SYSTEMROOT off Windows | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-68 | 2026-10-17 | macOS unit tests never read the host's unified log | #incident #tests #ci #macos | [2026-10-d](2026-10-d.md) |
| U-20261017-67 | 2026-10-17 | #104's Qt6Core termination: a window's drive worker destroyed while running | #done #fix #gui #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-66 | 2026-10-17 | Wait for drive discovery before reading Recycle Bin captions | #incident #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-65 | 2026-10-17 | Split the hosted clipboard publication time | #snapshot #diagnostics #clipboard | [2026-10-d](2026-10-d.md) |
| U-20261017-64 | 2026-10-17 | Windows PowerShell's cold start causes #99 and #100; warm it outside the deadlines | #done #diagnostics #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-63 | 2026-10-17 | Sample Windows PowerShell start-up from a cold hosted runner | #snapshot #diagnostics #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-62 | 2026-10-17 | #99's disconnect time is Windows PowerShell start-up, not SMB work | #snapshot #diagnostics #smb | [2026-10-d](2026-10-d.md) |
| U-20261017-61 | 2026-10-17 | Fix the thread-state record layout on 64-bit POSIX test hosts | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-60 | 2026-10-17 | APFS cleanup survey and DiskArbitration refusal logs | #snapshot #diagnostics #macos | [2026-10-d](2026-10-d.md) |
| U-20261017-59 | 2026-10-17 | Add kernel thread states and I/O counters to slow-child samples | #snapshot #diagnostics #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-58 | 2026-10-17 | Stop the welcome drive test from scanning a real drive | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-57 | 2026-10-17 | Remove the remaining real-time chunk assumptions from capture tests | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-56 | 2026-10-17 | Fix a time-dependent copy cancellation test | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-55 | 2026-10-17 | Bound the pytest wrapper's evidence path and forwarded arguments | #snapshot #security #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-54 | 2026-10-17 | Name the loaded modules in each slow-child sample | #snapshot #diagnostics #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-53 | 2026-10-17 | Native private-station clipboard tail verified on hosted Windows | #done #clipboard #diagnostics | [2026-10-d](2026-10-d.md) |
| U-20261017-52 | 2026-10-17 | Make the WINFUNCTYPE import test portable | #incident #tests #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-51 | 2026-10-17 | #100 reproduced: idle native wait at start-up and in receipt-parse | #snapshot #diagnostics #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-50 | 2026-10-17 | Keep the clipboard helper importable off Windows; skip late reader starts | #incident #clipboard #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-49 | 2026-10-17 | Repository hash of the LF-normalized clipboard evidence | #docs #clipboard | [2026-10-d](2026-10-d.md) |
| U-20261017-48 | 2026-10-17 | Retire Qt's leftover windows before leaving the private clipboard desktop | #snapshot #diagnostics #clipboard | [2026-10-d](2026-10-d.md) |
| U-20261017-47 | 2026-10-17 | Welcome drive rows with native roots and a nearly-full warning | #snapshot #gui #ux | [2026-10-d](2026-10-d.md) |
| U-20261017-46 | 2026-10-17 | Clearer result lists: path tails, visible bars and empty-state hints | #snapshot #gui #ux | [2026-10-d](2026-10-d.md) |
| U-20261017-45 | 2026-10-17 | Decode the MSI inventory test's PowerShell output as UTF-8 | #snapshot #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-44 | 2026-10-17 | Quote workflow commands containing YAML mapping separators | #done #fix #ci | [2026-10-d](2026-10-d.md) |
| U-20261017-43 | 2026-10-17 | Gate native clipboard measurements in a fresh private station | #snapshot #diagnostics #clipboard | [2026-10-d](2026-10-d.md) |
| U-20261017-42 | 2026-10-17 | Observe later slow-child phases within the original deadline | #done #diagnostics #tests | [2026-10-d](2026-10-d.md) |
| U-20261017-41 | 2026-10-17 | Encode clipboard rows during yielding capture | #done #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-40 | 2026-10-17 | Yield while preparing large selected-list copies | #done #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-39 | 2026-10-17 | Retain APFS busy associations and enable native diagnostics | #incident #diagnostics #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-38 | 2026-10-17 | Drain bounded observer streams before anonymous pipes can block | #done #diagnostics #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-37 | 2026-10-17 | Align the reproduced PowerShell timeout and observer output limit | #incident #diagnostics #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-36 | 2026-10-17 | Verify the corrected hosted macOS layout diagnostic | #done #ci #qt | [2026-10-d](2026-10-d.md) |
| U-20261017-35 | 2026-10-17 | Keep owned Windows wait observers attached through virtual environments | #done #diagnostics #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-34 | 2026-10-17 | Synchronize emitted-output timeout fixtures without extending deadlines | #incident #testing #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-33 | 2026-10-17 | Retain native header geometry changes in the layout diagnostic | #incident #ci #qt | [2026-10-d](2026-10-d.md) |
| U-20261017-32 | 2026-10-17 | Coalesce native layout while opening grouped results | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-31 | 2026-10-17 | Isolate grouped header layout work across native Qt runtimes | #snapshot #performance #qt | [2026-10-d](2026-10-d.md) |
| U-20261017-30 | 2026-10-17 | Verify native literal-file reporting and retain an empty helper timeout | #snapshot #ci #apfs #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-29 | 2026-10-17 | Align PowerShell phase origins with owned-child timing | #snapshot #diagnostics #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-28 | 2026-10-17 | Retain repeated APFS busy and late mocked receipt timeout evidence | #incident #ci #apfs #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-27 | 2026-10-17 | Observe literal image/device handles after final APFS busy refusal | #snapshot #diagnostics #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-26 | 2026-10-17 | Retain native Qt test messages and active phase context | #snapshot #diagnostics #ci #qt | [2026-10-d](2026-10-d.md) |
| U-20261017-25 | 2026-10-17 | Record repeated APFS busy refusals after identity recovery | #incident #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-24 | 2026-10-17 | Continuously verify the Qt 6.8 grouped-view path | #snapshot #ci #qt | [2026-10-d](2026-10-d.md) |
| U-20261017-23 | 2026-10-17 | Preserve grouped results when changing size units or language | #snapshot #fix #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-22 | 2026-10-17 | Update duplicate keeper choices without rebuilding every group | #snapshot #fix #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-21 | 2026-10-17 | Preserve duplicate selections when background estimates finish | #snapshot #fix #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-20 | 2026-10-17 | Map tree selections without retaining selected file rows | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-19 | 2026-10-17 | Recheck complete APFS identity before an unmounted detach retry | #snapshot #fix #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-18 | 2026-10-17 | Capture native CI refusals and observe owned helper waits | #snapshot #diagnostics #windows #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-17 | 2026-10-17 | Retain per-tab scan choices through administrator restart | #snapshot #fix #gui #settings | [2026-10-d](2026-10-d.md) |
| U-20261017-16 | 2026-10-17 | Preserve workspace scan scopes across administrator restart | #snapshot #fix #gui #startup | [2026-10-d](2026-10-d.md) |
| U-20261017-15 | 2026-10-17 | Keep administrator relaunch responsive through native approval | #snapshot #fix #gui #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-14 | 2026-10-17 | Restore selected row groups using only range endpoint indexes | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-13 | 2026-10-17 | Capture complete selected rows from recorded node ranges | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-12 | 2026-10-17 | Compact adjacent selected rows when switching tree filters | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-11 | 2026-10-17 | Map filtered sibling groups directly while preserving source semantics | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-10 | 2026-10-17 | Reuse sorted sibling rows before repeated model bookkeeping | #snapshot #performance #gui | [2026-10-d](2026-10-d.md) |
| U-20261017-09 | 2026-10-17 | Keep Explorer registration settings responsive during native calls | #snapshot #fix #gui #windows | [2026-10-d](2026-10-d.md) |
| U-20261017-08 | 2026-10-17 | Collect independent APFS samples without masking failures | #snapshot #ci #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-07 | 2026-10-17 | Verify private desktop approvals on native X11 | #done #ci #desktop | [2026-10-d](2026-10-d.md) |
| U-20261017-06 | 2026-10-17 | Capture post-busy owned APFS image and volume identity observations | #snapshot #ci #apfs | [2026-10-d](2026-10-d.md) |
| U-20261017-05 | 2026-10-17 | Bind the owned desktop probe to the literal approval presenter | #snapshot #fix #ci | [2026-10-c](2026-10-c.md) |
| U-20261017-04 | 2026-10-17 | Display literal source names in cleanup approvals | #done #fix #gui | [2026-10-c](2026-10-c.md) |
| U-20261017-03 | 2026-10-17 | Verify corrected macOS GUI tests and retain native APFS busy-refusal evidence | #done #ci #test #apfs | [2026-10-c](2026-10-c.md) |
| U-20261017-02 | 2026-10-17 | Record literal-name rendering in cleanup approval prompts | #snapshot #gui #test | [2026-10-c](2026-10-c.md) |
| U-20261017-01 | 2026-10-17 | Synchronize held Undo completion with explicit fixture ownership | #snapshot #ci #test | [2026-10-c](2026-10-c.md) |
| U-20261016-27 | 2026-10-16 | Inspect failed replacement moves while expiring Undo offers | #snapshot #ci #test | [2026-10-c](2026-10-c.md) |
| U-20261016-26 | 2026-10-16 | Preserve mocked-helper wait phases and bound unattended failure-report tests | #snapshot #ci #test | [2026-10-c](2026-10-c.md) |
| U-20261016-25 | 2026-10-16 | Retain complete failed-entry diagnostics in a lazy report | #snapshot #fix #gui #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-24 | 2026-10-16 | Share the complete read-only entry report viewport | #snapshot #refactor #gui | [2026-10-c](2026-10-c.md) |
| U-20261016-23 | 2026-10-16 | Show complete large refusal batches in a lazy copyable table | #snapshot #fix #gui #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-22 | 2026-10-16 | Prepare reviewed batches with selected identity membership | #snapshot #fix #gui #performance #audit | [2026-10-c](2026-10-c.md) |
| U-20261016-21 | 2026-10-16 | Batch eligible duplicate-copy selections around explicit keepers | #snapshot #fix #gui #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-20 | 2026-10-16 | Format grouped cleanup cells only when requested | #snapshot #fix #gui #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-19 | 2026-10-16 | Sort captured result rows with one key evaluation each | #snapshot #fix #gui #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-18 | 2026-10-16 | Preserve ordered native SMB disconnect diagnostics | #snapshot #diagnostics #network #tests | [2026-10-c](2026-10-c.md) |
| U-20261016-17 | 2026-10-16 | Skip hidden member mappings for expanded archive previews | #snapshot #fix #gui #archives #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-16 | 2026-10-16 | Keep expander checks lazy and freeze empty live groups | #done #fix #gui #performance #live | [2026-10-c](2026-10-c.md) |
| U-20261016-15 | 2026-10-16 | Read tree filter row identities without temporary Qt indexes | #snapshot #fix #gui #filter #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-14 | 2026-10-16 | Reuse unchanged tree filter mappings | #snapshot #fix #gui #filter #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-13 | 2026-10-16 | Keep tree order while rebinding filter views | #snapshot #fix #gui #filter #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-12 | 2026-10-16 | Restore size ordering of ancestors after tree mutations | #done #fix #gui #sorting | [2026-10-c](2026-10-c.md) |
| U-20261016-11 | 2026-10-16 | Restore filtered row selections in one scoped batch | #snapshot #fix #gui #filter #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-10 | 2026-10-16 | Retire generated selection models when tree filters switch | #snapshot #fix #gui #resources #filter | [2026-10-c](2026-10-c.md) |
| U-20261016-09 | 2026-10-16 | Repaint tree units and capacity without structural relayouts | #snapshot #fix #gui #performance #settings | [2026-10-c](2026-10-c.md) |
| U-20261016-08 | 2026-10-16 | Preserve each owned APFS detach attempt before later refusal | #incident #ci #validation #macos | [2026-10-c](2026-10-c.md) |
| U-20261016-07 | 2026-10-16 | Batch completed move updates without repeated tree layouts | #snapshot #fix #gui #cleanup #performance | [2026-10-c](2026-10-c.md) |
| U-20261016-06 | 2026-10-16 | Batch tree selection remapping and reject obsolete row scopes | #fix #gui #performance #indexes | [2026-10-c](2026-10-c.md) |
| U-20261016-05 | 2026-10-16 | Verify all fourteen jobs and native APFS cleanup on d0c2455 | #snapshot #ci #validation #macos | [2026-10-c](2026-10-c.md) |
| U-20261016-04 | 2026-10-16 | Prepare removed-file statistics on the owned Trash worker | #fix #gui #threads #cleanup | [2026-10-c](2026-10-c.md) |
| U-20261016-03 | 2026-10-16 | Stabilize invalid-Gitfile tests and retain APFS refusal details | #incident #ci #validation #macos | [2026-10-c](2026-10-c.md) |
| U-20261016-02 | 2026-10-16 | Remove slow font fallback from wrapping chart legends | #fix #gui #performance #accessibility | [2026-10-c](2026-10-c.md) |
| U-20261016-01 | 2026-10-16 | Cancel obsolete folder summaries and reject stale replies | #fix #gui #threads #analysis | [2026-10-c](2026-10-c.md) |
| U-20261010-01 | 2026-10-10 | Simplify project introductions across all five languages | #docs #readme | [2026-10-c](2026-10-c.md) |
| U-20261009-32 | 2026-10-09 | Publish Windows releases as complete program folders | #release #windows #distribution | [2026-10-c](2026-10-c.md) |
| U-20261009-31 | 2026-10-09 | Validate recurring-review closure against asynchronous shutdown | #incident #tests #gui | [2026-10-c](2026-10-c.md) |
| U-20261009-30 | 2026-10-09 | 整合開發工具依賴 PR 並同步 Ruff CI 版本 | #migration #dependencies #ci #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-29 | 2026-10-09 | 修正自動發版 PR 的參數驗證與品質檢查 | #fix #release #quality #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-28 | 2026-10-09 | 自動 Windows 發版獨立於 PyPI 並驗證草稿產物 | #fix #release #ci #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-27 | 2026-10-09 | Keep scan shutdown responsive and clarify elevation identity | #fix #gui #threads #windows #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-26 | 2026-10-09 | Preserve saved analysis layout and synchronize drive fixtures | #fix #ui #ux #validation #ci | [2026-10-c](2026-10-c.md) |
| U-20261009-25 | 2026-10-09 | Implement adaptive scan overview and analysis navigation | #ui #ux #gui #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-24 | 2026-10-09 | Review explicit local CLI path capabilities and restore Sonar gate | #done #security #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-23 | 2026-10-09 | Confine desktop fallback helper to its owned Linux fixture | #security #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-22 | 2026-10-09 | Validate native operands and private desktop readiness | #security #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-21 | 2026-10-09 | Lock CI wheels and default desktop container to unprivileged user | #security #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-20 | 2026-10-09 | Publish approved Sonar project and verify visibility | #docs #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-19 | 2026-10-09 | Validate dropped and selected folders on owned workers | #fix #gui #threads | [2026-10-c](2026-10-c.md) |
| U-20261009-18 | 2026-10-09 | Retire change readers and completion callbacks asynchronously | #fix #gui #threads | [2026-10-c](2026-10-c.md) |
| U-20261009-17 | 2026-10-09 | Keep source-operation handoff asynchronous across tabs | #fix #gui #threads | [2026-10-c](2026-10-c.md) |
| U-20261009-16 | 2026-10-09 | Join owned dialog workers without freezing the GUI | #fix #gui #threads #done | [2026-10-c](2026-10-c.md) |
| U-20261009-15 | 2026-10-09 | Keep scan replacement and drive discovery responsive | #fix #gui #threads #done | [2026-10-c](2026-10-c.md) |
| U-20261009-14 | 2026-10-09 | Record repeated native Qt confirmation and APFS cleanup proof | #snapshot #background #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-13 | 2026-10-09 | Keep owned native review confirmation controls in Qt | #incident #background #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-12 | 2026-10-09 | Bound owned APFS busy-detach retries | #done #validation #macos | [2026-10-c](2026-10-c.md) |
| U-20261009-11 | 2026-10-09 | Record scoped native SMB parity and failure evidence | #snapshot #scanner #network | [2026-10-c](2026-10-c.md) |
| U-20261009-10 | 2026-10-09 | Repeat native Cocoa probe with per-process logs | #snapshot #background #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-09 | 2026-10-09 | Reserve history date space in recurring metadata | #done #background #history | [2026-10-c](2026-10-c.md) |
| U-20261009-08 | 2026-10-09 | Capture stable owned SMB permission baseline | #incident #scanner #network | [2026-10-c](2026-10-c.md) |
| U-20261009-07 | 2026-10-09 | Add owned native SMB scanner validation | #snapshot #scanner #network | [2026-10-c](2026-10-c.md) |
| U-20261009-06 | 2026-10-09 | Retain native background phases and diagnose blocked Qt calls | #incident #validation #background | [2026-10-c](2026-10-c.md) |
| U-20261009-05 | 2026-10-09 | Record lower SonarCloud analysis size and remaining organization quota | #snapshot #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-04 | 2026-10-09 | Classify SonarCloud test sources without excluding analyzed code | #docs #validation #sonar | [2026-10-c](2026-10-c.md) |
| U-20261009-03 | 2026-10-09 | Review completed native NTFS, APFS and FreeBSD evidence | #snapshot #ntfs #mounts #validation | [2026-10-c](2026-10-c.md) |
| U-20261009-02 | 2026-10-09 | Freeze exact native fixture symlink target and identity | #ntfs #validation #links | [2026-10-c](2026-10-c.md) |
| U-20261009-01 | 2026-10-09 | Validate strict whole-drive fallback and retain completed native phases | #ntfs #validation #fallback | [2026-10-c](2026-10-c.md) |
| U-20261008-93 | 2026-10-08 | Preserve native fixture DACL inheritance during exact restoration | #ntfs #validation #permissions | [2026-10-c](2026-10-c.md) |
| U-20261008-92 | 2026-10-08 | Retain exact owned ACL restoration evidence on failures | #ntfs #validation #permissions | [2026-10-c](2026-10-c.md) |
| U-20261008-91 | 2026-10-08 | Isolate native ACL modules and measure precise probe timings | #ntfs #validation #windows | [2026-10-c](2026-10-c.md) |
| U-20261008-90 | 2026-10-08 | Allow explicit full-suite native validation dispatch | #ci #validation #ntfs | [2026-10-c](2026-10-c.md) |
| U-20261008-89 | 2026-10-08 | Clarify signing gates and prior PyPI publication | #docs #signing #distribution | [2026-10-c](2026-10-c.md) |
| U-20261008-88 | 2026-10-08 | Compare proven NTFS directory snapshot representations | #snapshot #ntfs #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-87 | 2026-10-08 | Report exact differing snapshot fields in native tree validation | #snapshot #ntfs #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-86 | 2026-10-08 | Retain ordinary Windows no-follow path authority with cached identities | #snapshot #scanner #ntfs #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-85 | 2026-10-08 | Clarify Japanese and Korean recovery and approval wording | #snapshot #localization #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-84 | 2026-10-08 | Verify native five-language desktop bundles and retain exact tree mismatch diagnostics | #done #distribution #ntfs #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-83 | 2026-10-08 | Prepare opt-in OIDC release signing with native verification gates | #snapshot #signing #distribution #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-82 | 2026-10-08 | Normalize the proven native NTFS directory attribute representation | #snapshot #ntfs #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-81 | 2026-10-08 | Japanese and Korean interface and distribution catalogues | #done #localization #distribution #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-80 | 2026-10-08 | Retain bounded NTFS candidate refusal diagnostics for native parity review | #snapshot #mft #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-79 | 2026-10-08 | Package the actual compiler bundle into a verified canonical macOS app | #incident #packaging #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-78 | 2026-10-08 | Honor the native directory iterator keyword-only cancellation contract | #incident #mft #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-77 | 2026-10-08 | Compare native NTFS audit options ACL refusal cancellation and private-drive timings | #snapshot #mft #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-76 | 2026-10-08 | Generate native macOS ICNS and inspect complete Linux packaging proof | #snapshot #packaging #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-75 | 2026-10-08 | Stage an explicitly selected ACL-aware NTFS metadata audit with ordinary fallback | #snapshot #mft #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-74 | 2026-10-08 | Verify cross-platform compiler wheel hashes and correct native package publication | #snapshot #distribution #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-73 | 2026-10-08 | Package complete native Linux and macOS builds with gated release reuse | #snapshot #distribution #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-72 | 2026-10-08 | Prepare store review drafts from exact compiled artifacts and inspect native MSI evidence | #snapshot #distribution #validation | [2026-10-c](2026-10-c.md) |
| U-20261008-71 | 2026-10-08 | Isolate native GUI branch notification validation from volume-wide reconciliation | #incident #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-70 | 2026-10-08 | Check native Windows directory identity metadata before MFT tree construction | #snapshot #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-69 | 2026-10-08 | Preserve live zero-link and formatted unused MFT segments | #snapshot #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-68 | 2026-10-08 | Build actual compiled Windows installers with owned native validation | #snapshot #distribution #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-67 | 2026-10-08 | Accept known NTFS system and view-index FILE flags | #snapshot #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-66 | 2026-10-08 | Identify refused raw MFT headers without exposing record payloads | #snapshot #mft #msi #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-65 | 2026-10-08 | Preserve named-stream paths throughout owned truncation fixture setup | #incident #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-64 | 2026-10-08 | Verify owned MSI major upgrades before removing the upgraded product | #snapshot #msi #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-63 | 2026-10-08 | Retain padded resident value capacity without retaining DATA payloads | #snapshot #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-62 | 2026-10-08 | Separate resident MFT clusters from native allocation and inspect native MSI evidence | #snapshot #mft #msi #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-61 | 2026-10-08 | Build a complete Windows MSI and validate owned installer fixtures in CI | #snapshot #distribution #msi #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-60 | 2026-10-08 | Retain owned fixture allocation values when native MFT parity refuses | #incident #mft #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-59 | 2026-10-08 | Add bounded read-only native NTFS metadata access and private-image evidence | #snapshot #mft #mounts #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-58 | 2026-10-08 | Preserve UTF-8 native phase evidence and bounded gentle-scan waits | #incident #validation #background | [2026-10-b](2026-10-b.md) |
| U-20261008-57 | 2026-10-08 | Parse bounded raw NTFS FILE and attribute metadata | #snapshot #scanner #ntfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-56 | 2026-10-08 | Guard FreeBSD native mounts and confirm APFS reservation evidence | #snapshot #scanner #capacity #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-55 | 2026-10-08 | Allow a second APFS fixture volume with a 1 GiB sparse image | #incident #capacity #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-54 | 2026-10-08 | Keep owned APFS reservation peers unmounted | #incident #apfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-53 | 2026-10-08 | Keep Linux descriptor fixtures on their intended backend | #incident #scanner #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-52 | 2026-10-08 | Guard Darwin scans with native mount metadata | #snapshot #scanner #mounts #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-51 | 2026-10-08 | Verify native APFS recovery and cocoa review summary | #done #apfs #review #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-50 | 2026-10-08 | Correct owned APFS hard-link recovery verification | #incident #apfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-49 | 2026-10-08 | Preserve wrapped recovery summary during review | #snapshot #review #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-48 | 2026-10-08 | Owned APFS capacity and recovery evidence tooling | #snapshot #apfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-47 | 2026-10-08 | Fresh recurring proposal validation and ordinary cleanup review | #done #recurring #safety #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-46 | 2026-10-08 | Scheduled recurring reports and read-only review viewer | #snapshot #background #recurring #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-45 | 2026-10-08 | Bounded recurring observations and history binding | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-44 | 2026-10-08 | Native background desktop validation fixtures | #validation #implementation | [2026-10-b](2026-10-b.md) |
| U-20261008-43 | 2026-10-08 | Owned removable per-user login startup | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-42 | 2026-10-08 | Background tray and scheduled history service | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-41 | 2026-10-08 | Add opt-in schedule metadata and verify native follow lifecycle | #done #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-40 | 2026-10-08 | Follow native changes independently in result tabs | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-39 | 2026-10-08 | Add bounded read-only native filesystem change feeds | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-38 | 2026-10-08 | Exercise the intended Linux alias refusal on every POSIX runner | #fix #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-37 | 2026-10-08 | Add native macOS source metadata and cocoa validation | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-36 | 2026-10-08 | Own concurrent result tabs and serialize source operations | #done #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-35 | 2026-10-08 | Refuse unsafe Windows Qt recycling before source dispatch | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-34 | 2026-10-08 | Preserve extended UNC discovery paths and record sparse Trash boundaries | #fix #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-33 | 2026-10-08 | Add isolated sparse Trash size-boundary diagnostics | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-32 | 2026-10-08 | Add opt-out daily PyPI update notices | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-31 | 2026-10-08 | Complete multi-root GUI and CLI scanning | #implementation #validation #done | [2026-10-b](2026-10-b.md) |
| U-20261008-30 | 2026-10-08 | Add pathless multi-root core scans and verify native NTFS recovery | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-29 | 2026-10-08 | Preserve incomplete Trash evidence and isolate sparse recovery fixture | #validation #implementation | [2026-10-b](2026-10-b.md) |
| U-20261008-28 | 2026-10-08 | Verify populated VHD compaction and add per-case NTFS recovery evidence | #implementation #validation #done | [2026-10-b](2026-10-b.md) |
| U-20261008-27 | 2026-10-08 | Review detached owned disk after setup and expose each CI failure | #implementation #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-26 | 2026-10-08 | Populated owned VHD compaction validation tooling | #implementation #validation #virtual-disks | [2026-10-b](2026-10-b.md) |
| U-20261008-25 | 2026-10-08 | Reviewed virtual disk compaction with durable outcomes | #implementation #virtual-disks #gui #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-24 | 2026-10-08 | Captured native virtual-disk compaction and private NTFS evidence | #implementation #virtual-disks #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-23 | 2026-10-08 | Read-only virtual disk review and explicit native information | #implementation #virtual-disks #gui #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-22 | 2026-10-08 | Preserve partial NTFS evidence and compatible Qt receipts | #incident #ntfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-21 | 2026-10-08 | Private Windows NTFS validation tooling | #implementation #ntfs #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-20 | 2026-10-08 | Read-only native VHD and VHDX information | #implementation #virtual-disks #native | [2026-10-b](2026-10-b.md) |
| U-20261008-19 | 2026-10-08 | Bounded read-only virtual-disk and WSL/Docker discovery | #implementation #virtual-disks #core | [2026-10-b](2026-10-b.md) |
| U-20261008-18 | 2026-10-08 | Duplicate hard-link workflow validated on Windows and Linux | #done #duplicates #verification | [2026-10-b](2026-10-b.md) |
| U-20261008-17 | 2026-10-08 | Reviewed duplicate-link GUI, durable audits and full-root refresh | #implementation #duplicates #gui | [2026-10-b](2026-10-b.md) |
| U-20261008-16 | 2026-10-08 | Exclusive duplicate-link executor and scoped native retirement | #implementation #duplicates #hard-links | [2026-10-b](2026-10-b.md) |
| U-20261008-15 | 2026-10-08 | Frozen duplicate-link previews and complete payload checks | #core #duplicates #hardlinks #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-14 | 2026-10-08 | Complete native audited Trash undo verification | #done #undo #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-13 | 2026-10-08 | Expiring audited Trash undo and joined GUI lifetime | #gui #undo #audit #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-12 | 2026-10-08 | Exact Windows Shell undo with observed native outcomes | #core #windows #undo #validation | [2026-10-b](2026-10-b.md) |
| U-20261008-11 | 2026-10-08 | 取消復原明確回報與 Linux 原生證據 | #52 #CI #Safety #Fix | [2026-10-b](2026-10-b.md) |
| U-20261008-10 | 2026-10-08 | freedesktop 復原核心、收據邊界與原生 Linux 驗證工作 | #52 #Safety #Core #CI | [2026-10-b](2026-10-b.md) |
| U-20261008-09 | 2026-10-08 | 跨磁碟複製介面、回收前驗證與選用原位置連結 | #22 #done #GUI #Safety #Copy | [2026-10-b](2026-10-b.md) |
| U-20261008-08 | 2026-10-08 | Verified exclusive folder-copy core | #22 #copy #files #safety | [2026-10-b](2026-10-b.md) |
| U-20261008-07 | 2026-10-08 | Reviewed same-volume move and rename GUI | #83 #done #gui #files #safety | [2026-10-b](2026-10-b.md) |
| U-20261008-06 | 2026-10-08 | Exclusive same-volume namespace core | #83 #files #safety | [2026-10-b](2026-10-b.md) |
| U-20261008-05 | 2026-10-08 | Finder-wide Trash approval and fixed OS emptying | #21 #macos #trash #safety | [2026-10-b](2026-10-b.md) |
| U-20261008-04 | 2026-10-08 | Scoped Linux Trash approval and emptying | #21 #linux #trash #safety | [2026-10-b](2026-10-b.md) |
| U-20261008-03 | 2026-10-08 | Add reviewable similar-photo groups and thumbnails | #done #photos #duplicates #performance #distribution | [2026-10](2026-10.md) |
| U-20261008-02 | 2026-10-08 | Fix archive symlink refusal fixture lookup | #fix #tests #ci | [2026-10](2026-10.md) |
| U-20261008-01 | 2026-10-08 | Add lazy virtual ZIP 7z and RAR inventories | #done #archives #gui #distribution | [2026-10](2026-10.md) |
| U-20261007-75 | 2026-10-07 | Complete optional hard-link accounting across results and exports | #done #hard-links #gui #cli #exports | [2026-10](2026-10.md) |
| U-20261007-74 | 2026-10-07 | Compression CI and native owned-file evidence across five Windows runtimes | #88 #done #windows #ci | [2026-10](2026-10.md) |
| U-20261007-73 | 2026-10-07 | Optional recorded hard-link accounting without changing named file sizes | #32 #snapshot #api #measurement | [2026-10](2026-10.md) |
| U-20261007-72 | 2026-10-07 | Canonical owned scratch paths for Windows short-name compression probes | #88 #incident #windows | [2026-10](2026-10.md) |
| U-20261007-71 | 2026-10-07 | Remote push rejection retained with explicit CI follow-up | #88 #incident #distribution | [2026-10](2026-10.md) |
| U-20261007-70 | 2026-10-07 | Confirmed exact-file NTFS and XPRESS compression with scoped native validation | #23 #done #windows #gui | [2026-10](2026-10.md) |
| U-20261007-69 | 2026-10-07 | Optional guarded Windows per-file allocation including unflagged XPRESS | #23 #measurement #windows | [2026-10](2026-10.md) |
| U-20261007-68 | 2026-10-07 | Read-only NTFS compression candidate estimates | #23 #gui #estimate | [2026-10](2026-10.md) |
| U-20261007-67 | 2026-10-07 | Recorded owner space with lazy Users tab and optional Windows capture | #28 #done #gui #measurement | [2026-10](2026-10.md) |
| U-20261007-66 | 2026-10-07 | Read-only per-drive bin labels on Welcome and Clean up | #21 #gui #snapshot | [2026-10](2026-10.md) |
| U-20261007-65 | 2026-10-07 | Native same-process mount-query timing evidence | #75 #measurement #validation | [2026-10](2026-10.md) |
| U-20261007-64 | 2026-10-07 | Compare mount ID backends within one native probe | #validation #75 #perf | [2026-10](2026-10.md) |
| U-20261007-63 | 2026-10-07 | Query Linux mount IDs through checked statx | #perf #75 #core #validation | [2026-10](2026-10.md) |
| U-20261007-62 | 2026-10-07 | Capture optional file dates and query recorded age | #done #27 #core #gui #perf | [2026-10](2026-10.md) |
| U-20261007-61 | 2026-10-07 | Verify native Linux live mount protections | #snapshot #75 #validation #perf | [2026-10](2026-10.md) |
| U-20261007-60 | 2026-10-07 | Exercise denied folders through both scan strategies | #fix #75 #tests | [2026-10](2026-10.md) |
| U-20261007-59 | 2026-10-07 | Guard Linux scans against live mount changes | #snapshot #75 #safety #core | [2026-10](2026-10.md) |
| U-20261007-58 | 2026-10-07 | Isolate installation-inventory platform tests | #fix #60 #tests | [2026-10](2026-10.md) |
| U-20261007-57 | 2026-10-07 | Installed programs and Steam/Epic library names | #done #60 #windows #gui | [2026-10](2026-10.md) |
| U-20261007-56 | 2026-10-07 | Retained scan history and size-over-time comparison | #done #37 #history #gui | [2026-10](2026-10.md) |
| U-20261007-55 | 2026-10-07 | Native ext4 capacity and recovery evidence | #snapshot #75 #76 #tests | [2026-10](2026-10.md) |
| U-20261007-54 | 2026-10-07 | Isolated ext4 capacity and recovery probe | #snapshot #75 #76 #ci | [2026-10](2026-10.md) |
| U-20261007-53 | 2026-10-07 | Configurable scan concurrency and UNC guidance | #snapshot #scanner #network #35 | [2026-10](2026-10.md) |
| U-20261007-52 | 2026-10-07 | Reviewed single-drive Windows bin emptying | #snapshot #trash #safety #21 | [2026-10](2026-10.md) |
| U-20261007-51 | 2026-10-07 | Mounted-drive overview and read-only bin totals | #done #volumes #trash #42 | [2026-10](2026-10.md) |
| U-20261007-50 | 2026-10-07 | Readable report summary labels | #incident #reports | [2026-10](2026-10.md) |
| U-20261007-49 | 2026-10-07 | Whole-scan HTML and Excel reports | #done #reports #exports #40 | [2026-10](2026-10.md) |
| U-20261007-48 | 2026-10-07 | Projects and conservative rebuildable-data review | #done #projects #cleanup #61 | [2026-10](2026-10.md) |
| U-20261007-47 | 2026-10-07 | Inspect largest all-ref Git objects without writes or lazy fetching | #done #git #performance | [2026-10](2026-10.md) |
| U-20261007-46 | 2026-10-07 | Filter expanded tree folders while preserving live model identities | #done #tree #navigation | [2026-10](2026-10.md) |
| U-20261007-45 | 2026-10-07 | Compare two live folders with explicit stable content verification | #done #comparison #exports | [2026-10](2026-10.md) |
| U-20261007-44 | 2026-10-07 | Verify native Linux desktop behavior with retained wire and drag evidence | #snapshot #linux #desktop | [2026-10](2026-10.md) |
| U-20261007-43 | 2026-10-07 | Target the owned Thunar row in client coordinates | #incident #linux #desktop | [2026-10](2026-10.md) |
| U-20261007-42 | 2026-10-07 | Verify native bus, Trash and fallback and correct Thunar startup | #incident #linux #desktop | [2026-10](2026-10.md) |
| U-20261007-41 | 2026-10-07 | Supply native desktop account identity and inspect retained artifacts | #incident #linux #desktop | [2026-10](2026-10.md) |
| U-20261007-40 | 2026-10-07 | Exercise external Thunar drag on the isolated X11 desktop | #snapshot #linux #desktop | [2026-10](2026-10.md) |
| U-20261007-39 | 2026-10-07 | Preserve dragged folders and probe the native folder fallback | #snapshot #desktop #safety | [2026-10](2026-10.md) |
| U-20261007-38 | 2026-10-07 | Reject masked native desktop failures and missing evidence | #incident #linux #ci | [2026-10](2026-10.md) |
| U-20261007-37 | 2026-10-07 | Restore isolated native Linux desktop checks and retained evidence | #snapshot #linux #desktop #ci | [2026-10](2026-10.md) |
| U-20261007-36 | 2026-10-07 | Observe native idle transitions in the Qt gate regression | #incident #tests #pacing | [2026-10](2026-10.md) |
| U-20261007-35 | 2026-10-07 | Detect Linux directory bind mounts from the process namespace | #snapshot #capacity #linux #scanning | [2026-10](2026-10.md) |
| U-20261007-34 | 2026-10-07 | Select explicit proposed files in review safety regressions | #incident #tests #safety | [2026-10](2026-10.md) |
| U-20261007-33 | 2026-10-07 | Explain cloud and special files using recorded scan metadata | #done #cloud #allocation | [2026-10](2026-10.md) |
| U-20261007-32 | 2026-10-07 | Measure named stream prevalence and per-entry cost | #done #performance #ntfs | [2026-10](2026-10.md) |
| U-20261007-31 | 2026-10-07 | Opt-in Explorer folder scanning and native Properties | #done #windows #shell | [2026-10](2026-10.md) |
| U-20261007-30 | 2026-10-07 | Use solid glyphs for exact theme foreground pixel checks | #incident #tests #themes | [2026-10](2026-10.md) |
| U-20261007-29 | 2026-10-07 | System, light and dark themes with readable chart labels | #done #themes #charts | [2026-10](2026-10.md) |
| U-20261007-28 | 2026-10-07 | Accessible chart descriptions and keyboard navigation | #done #accessibility #exports | [2026-10](2026-10.md) |
| U-20261007-27 | 2026-10-07 | Explain Windows-managed space and reject direct moves | #done #windows #safety | [2026-10](2026-10.md) |
| U-20261007-26 | 2026-10-07 | Locate extension bytes by containing folder off the UI thread | #done #file-types | [2026-10](2026-10.md) |
| U-20261007-25 | 2026-10-07 | Export every result list and copy selected rows | #done #exports | [2026-10](2026-10.md) |
| U-20261007-24 | 2026-10-07 | Collapsible selection details and background distributions | #done #details | [2026-10](2026-10.md) |
| U-20261007-23 | 2026-10-07 | Clickable chart breadcrumbs and navigation history | #done #navigation | [2026-10](2026-10.md) |
| U-20261007-22 | 2026-10-07 | Print and export the current view to PDF | #done #export #printing | [2026-10](2026-10.md) |
| U-20261007-21 | 2026-10-07 | Save chart pictures and vector graphics | #done #export #charts | [2026-10](2026-10.md) |
| U-20261007-20 | 2026-10-07 | Modified-age colours for treemap and sunburst | #done #charts #age | [2026-10](2026-10.md) |
| U-20261007-19 | 2026-10-07 | Gentle scan priorities and measured cost | #done #scanner #performance | [2026-10](2026-10.md) |
| U-20261007-18 | 2026-10-07 | Pause and resume folder scans | #done #scanner #gui | [2026-10](2026-10.md) |
| U-20261007-17 | 2026-10-07 | Remember tree columns and show share of drive | #done #gui #columns | [2026-10](2026-10.md) |
| U-20261007-16 | 2026-10-07 | Fix initial journal lock race and timestamp ties | #done #fix #journal | [2026-10](2026-10.md) |
| U-20261007-15 | 2026-10-07 | Durable operation journal and recent actions | #done #safety #journal | [2026-10](2026-10.md) |
| U-20261007-14 | 2026-10-07 | Find matching folder trees from existing duplicate hashes | #done #duplicates | [2026-10](2026-10.md) |
| U-20261007-13 | 2026-10-07 | Require explicit duplicate keepers and whole-group revalidation | #done #duplicates #safety | [2026-10](2026-10.md) |
| U-20261007-12 | 2026-10-07 | Preview and persist validated clean-up policy | #done #cleanup #settings | [2026-10](2026-10.md) |
| U-20261007-11 | 2026-10-07 | Require age and evidence for conservative clean-up rules | #done #cleanup #safety | [2026-10](2026-10.md) |
| U-20261007-10 | 2026-10-07 | Explain failed Trash moves with observed lock holders | #done #safety | [2026-10](2026-10.md) |
| U-20261007-09 | 2026-10-07 | Package the standalone Windows folder for releases | #done #build #release #windows | [2026-10](2026-10.md) |
| U-20261007-08 | 2026-10-07 | Document the supported headless core library API | #done #api #docs | [2026-10](2026-10.md) |
| U-20261007-07 | 2026-10-07 | Duplicate logical, allocated and recoverable estimates | #snapshot #duplicates #allocation #gui | [2026-10](2026-10.md) |
| U-20261007-06 | 2026-10-07 | Estimated capacity ledger and mount boundaries | #snapshot #capacity #scanning #gui #cli | [2026-10](2026-10.md) |
| U-20261007-05 | 2026-10-07 | Headless console scan exports and comparisons | #done #cli #core #export | [2026-10](2026-10.md) |
| U-20261007-04 | 2026-10-07 | Review every cleanup proposal before Trash confirmation | #done #safety #gui #allocation | [2026-10](2026-10.md) |
| U-20261007-03 | 2026-10-07 | Revalidate approved entries before background Trash moves | #done #safety #scanner #gui | [2026-10](2026-10.md) |
| U-20261007-02 | 2026-10-07 | Incomplete scans cannot propose whole branches for cleanup | #done #safety #scanner #gui | [2026-10](2026-10.md) |
| U-20261007-01 | 2026-10-07 | System-drive scale budgets and streaming exports | #done #scanner #performance #export | [2026-10](2026-10.md) |
| U-20261001-03 | 2026-10-01 | The release job builds with the locked setuptools | #done #ci #security #X-13 | [2026-10](2026-10.md) |
| U-20261001-02 | 2026-10-01 | The release job installs hash-locked build tooling | #done #ci #security #X-13 | [2026-10](2026-10.md) |
| U-20261001-01 | 2026-10-01 | The source distribution carries no tests | #done #packaging #X-13 | [2026-10](2026-10.md) |
| U-20260927-01 | 2026-09-27 | Expandable folder hierarchy in the Chart tab | #done #gui #core | [2026-09](2026-09.md) |
| U-20260926-35 | 2026-09-26 | The window stays responsive while background work runs | #fix #gui #core #performance | [2026-09](2026-09.md) |
| U-20260926-34 | 2026-09-26 | The treemap comes first again; a folder's specks share one group tile | #change #gui #core | [2026-09](2026-09.md) |
| U-20260926-33 | 2026-09-26 | Refactor: SonarCloud findings of pull request #8 | #refactor #core | [2026-09](2026-09.md) |
| U-20260926-32 | 2026-09-26 | Long paths no longer widen the window; the summary escapes the path | #fix #gui | [2026-09](2026-09.md) |
| U-20260926-31 | 2026-09-26 | Clean up tab: suggestions (temporary files, caches, build output, old installers, empty folders) | #done #core #gui | [2026-09](2026-09.md) |
| U-20260926-30 | 2026-09-26 | The Chart tab opens on the bar chart | #change #gui | [2026-09](2026-09.md) |
| U-20260926-29 | 2026-09-26 | Search conditions (size, age, type, kind) and saved searches | #done #gui #core | [2026-09](2026-09.md) |
| U-20260926-28 | 2026-09-26 | Taskbar: FileTree's own button and icon when run from Python | #fix #windows #gui | [2026-09](2026-09.md) |
| U-20260926-27 | 2026-09-26 | Largest files, types and ages for the selected folder | #done #gui | [2026-09](2026-09.md) |
| U-20260926-26 | 2026-09-26 | Skip folders while scanning (names or paths) | #done #scanner #gui | [2026-09](2026-09.md) |
| U-20260926-25 | 2026-09-26 | System and program folders are asked about twice before the Recycle Bin | #done #safety #gui | [2026-09](2026-09.md) |
| U-20260926-24 | 2026-09-26 | First release 0.1.1: je_file_tree on PyPI, FileTree.exe on GitHub | #done #release | [2026-09](2026-09.md) |
| U-20260926-23 | 2026-09-26 | Linux: ask the file manager to select the entry (D-Bus), else open its folder | #progress #linux #gui | [2026-09](2026-09.md) |
| U-20260926-22 | 2026-09-26 | Sunburst: the third view of the Chart tab | #done #core #gui | [2026-09](2026-09.md) |
| U-20260926-21 | 2026-09-26 | Treemap: folder name strips, sizes, levels and colours by folder | #done #gui #treemap | [2026-09](2026-09.md) |
| U-20260926-20 | 2026-09-26 | Chart tab: bars as a second view next to the treemap | #done #gui | [2026-09](2026-09.md) |
| U-20260926-19 | 2026-09-26 | Export on a worker thread | #done #gui #perf | [2026-09](2026-09.md) |
| U-20260926-18 | 2026-09-26 | Compare with a scan saved as JSON: a Changes tab | #done #core #gui | [2026-09](2026-09.md) |
| U-20260926-17 | 2026-09-26 | Find duplicate files and move the extra copies to the Recycle Bin | #done #core #gui #perf | [2026-09](2026-09.md) |
| U-20260926-16 | 2026-09-26 | Release workflow: PyPI and FileTree.exe on every merge into main | #progress #release #ci | [2026-09](2026-09.md) |
| U-20260926-15 | 2026-09-26 | Package renamed je_file_tree (PyPI name file_tree is taken) | #done #refactor #release | [2026-09](2026-09.md) |
| U-20260926-14 | 2026-09-26 | Size on disk for every entry | #done #core #gui #perf | [2026-09](2026-09.md) |
| U-20260926-13 | 2026-09-26 | Search the whole scan by name or pattern | #done #gui #core | [2026-09](2026-09.md) |
| U-20260926-12 | 2026-09-26 | Tests no longer bring up the real administrator prompt | #fix #test | [2026-09](2026-09.md) |
| U-20260926-11 | 2026-09-26 | Move several entries to the Recycle Bin with one question | #done #gui | [2026-09](2026-09.md) |
| U-20260926-10 | 2026-09-26 | Rescan one folder and swap it into the results | #done #scanner #gui | [2026-09](2026-09.md) |
| U-20260926-09 | 2026-09-26 | An application icon, drawn in code, also in the Nuitka build | #done #gui #build | [2026-09](2026-09.md) |
| U-20260926-08 | 2026-09-26 | Stop takes effect at once; live-scan tests no longer depend on timing | #incident #scanner #tests | [2026-09](2026-09.md) |
| U-20260926-07 | 2026-09-26 | Age tab; double-click a type or an age to list its largest files | #done #analysis #gui | [2026-09](2026-09.md) |
| U-20260926-06 | 2026-09-26 | Unreadable-folder reasons in the window's language | #done #scanner #i18n | [2026-09](2026-09.md) |
| U-20260926-05 | 2026-09-26 | Ask for administrator rights at start, like TreeSize (Windows) | #done #gui #windows | [2026-09](2026-09.md) |
| U-20260926-04 | 2026-09-26 | The tree fills in while the scan runs; Stop keeps what was read | #done #scanner #gui | [2026-09](2026-09.md) |
| U-20260926-03 | 2026-09-26 | The Nuitka script asks Qt where its translations are (Linux CI) | #incident #build #nuitka #ci | [2026-09](2026-09.md) |
| U-20260926-02 | 2026-09-26 | start_file_tree.py and a Nuitka build with Qt's translations | #release #build #nuitka #docs | [2026-09](2026-09.md) |
| U-20260926-01 | 2026-09-26 | FileTree 0.1.0: scanner, treemap and PySide6 window | #release #scanner #treemap #gui #i18n | [2026-09](2026-09.md) |
