# Phase 9–11 掃描索引、智慧清理與操作介面審查

本次審查比較 `ff37916..7f4d3fd`，排除先前由同一位實作者負責的即時更新和工作中心。重現環境為 Windows 與 Qt 離屏模式，使用記憶體內的掃描樹及測試專用暫存檔。以下列出修正前的行為和驗收條件。

## P1　排程與前景智慧清理對受保護項目的判斷不同

`gui/scan_worker.py` 的 `CleanupWorker` 會透過 `partition_matches` 區分可審核與受保護項目。`core/recurring.py:219` 及 `gui/recurring_review.py:78` 直接取用 `find_cleanup` 的原始結果。規則預覽、專案與命令列報表也使用原始清單。

| 模擬掃描內容 | 前景可審核 | 前景受保護 | 排程候選 |
|---|---:|---:|---:|
| `C:\demo\.ssh\profiles` 下的舊空資料夾 `keep` | 0 | 1 | 1 |
| `%ProgramFiles%\test` 下的舊檔案 `x.dmp`，123 位元組 | 0 | 1 | 1 |

以 `Node` 建立上表的樹，將修改時間設為 Unix 時間 1，分別呼叫 `partition_matches(find_cleanup(root), cancel)` 和 `recurring._candidates`。排程還將第二項的 123 位元組列入可清理總量。這項重現只證實候選名單及估算有誤。後續仍有確認步驟，本次未執行任何來源刪除。

另在 `core/cleanup.py:447,660` 發現空目錄檢查把根節點的完整路徑視為單一目錄名稱，無法辨識上層的 `.ssh`、`.gnupg`、`IndexedDB` 或 `LocalHistory`。單一來源及多來源的第一層都會保留完整路徑。

建議將報表、規則預覽、專案與排程共用的可審核篩選集中在 `core/cleanup_risk.py`，保留前景的唯讀檢視。空資料夾分析要檢查來源根的完整路徑。若建立提案後保護清單改變，重新驗證時應拒絕舊提案。專案仍可統計產物佔用量，審核清單應排除受保護項目。

## P1　索引可修改共用的 SQLite 檔案

`core/scan_index.py:30–47` 和 `gui/index_options.py:64–70` 只檢查符號連結。測試以暫存目錄建立僅含 `unrelated` 資料表的 SQLite 檔案，為它建立名為 `index.sqlite` 的硬連結。檔案連結數為 2。舊版 `open_index` 成功開啟後，從原檔讀到 `entries`、`hints`、`latest` 與 `unrelated` 四個資料表。這表示光是開啟快取就改變了其他檔案的內容。

Windows 目錄接合點也可能把寫入和清除操作導向其他位置。此項以模擬的重新分析點屬性測試，未建立實機接合點。建議開啟和清除共用同一套 `lstat` 檢查，拒絕被重新導向的索引目錄及非一般檔案、連結數不為 1 的資料庫與 SQLite 輔助檔。驗收時應確認掃描可退回不使用索引的模式，清除時顯示警告並保留原檔。

## P2　未載入比較資料時，移動導覽項目可能看不到變化

`gui/navigation_profile.py:82–90` 的 `move` 只排除使用者隱藏的頁面，沒有排除目前無法顯示的分頁。Qt 離屏測試建立 `folder, changes, problems`，再呼叫 `setTabVisible(1, False)`。將 `problems` 往上移一格時，儲存順序變為 `folder, problems, changes`，但下拉選單在操作前後都顯示 `folder, problems`。

建議產生移動命令時傳入目前不可用的分頁，讓相鄰位置只計算可見且釘選狀態相同的項目。驗收時在尚未開啟比較檔的預設介面按一次上移，問題頁應立即跨過檔案年齡頁，且不會顯示比較頁。
