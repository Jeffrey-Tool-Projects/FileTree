# FileTree

**工程師的磁碟空間分析工具**

在建置前後各掃描一次專案目錄，比對 JSON 快照，找出用量增加的資料夾。
查看 Git 工作樹、Docker 資料與套件快取的用量。在圖形介面逐項審查，或用唯讀命令列匯出報表。

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md) | [日本語](README_ja.md) | [한국어](README_ko.md)

[網站](https://jeffrey-tool-projects.github.io/FileTree/zh-TW/) | [使用指南](../docs/guide_zh-TW.md) | [下載](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)

[![FileTree 操作動畫：掃描逐步完成、掃描總覽、方塊圖、清理建議，以及移動前的詢問](../Description/Promo/Intro/preview_zh-TW.webp)](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_zh-TW.mp4)

[看 73 秒入門影片](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_zh-TW.mp4)，附字幕、沒有聲音。在 GitHub 上需要下載後播放。

[邊看圖解邊播放 10 分鐘完整教學](https://jeffrey-tool-projects.github.io/FileTree/guide/) · [所有影片](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/tag/promo-videos)

[100 段操作圖解 PDF](../Description/Promo/FileTree_100_Steps_zh-TW.pdf) 共 53 頁，可點選目錄跳到各章，也能複製九條練習指令。

[九幕圖解 PDF](../Description/Promo/Facebook/FileTree_9_Steps_zh-TW.pdf) 用一頁說明如何檢查一次建置。

## 可以做什麼

- **看出空間用在哪裡**：標示大小的資料夾樹、四種圖表、最大的 1,000 個檔案，以及依檔案類型和新舊統計的用量。
- **清理時知道理由**：每項建議都會說明它是什麼、風險高低，以及刪掉之後會怎樣。
- **找出重複檔案**：內容完全相同的檔案，以及可以並排比較的相似照片、影片、音訊和文件。
- **設定容量目標**，從低風險建議開始勾選，隨時查看離目標還差多少。
- **查看什麼變大了**：和先前的掃描比較、追蹤資料夾的長期變化，或替資料夾設定容量上限。
- **搜尋整份掃描結果**：依名稱、大小、日期或類型搜尋，例如 `size:>1GB ext:mp4,mkv`，再從找到的檔案中搜尋文字內容。
- **檢查磁碟與應用程式**：磁碟健康狀態、預估何時會滿、已安裝的應用程式，以及移除程式後的殘留資料。
- **整理檔案**：重新命名、移動、複製或封存成 ZIP，執行前都能預覽每一個路徑。
- **儲存報告**：從視窗或命令列匯出 CSV、JSON、Excel、HTML、PDF 和圖片。在智慧清理按 **Ctrl+C** 可複製勾選的項目。

![方塊圖：每個檔案是一個方塊，顏色代表檔案類型](../Description/Intro/images/zh-TW/05-chart.png)

介面支援英文、繁體中文、簡體中文、日文和韓文，並提供淺色、深色和高對比主題。

## 安裝

### Windows：不需要 Python

1. 到 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 下載 `FileTree-<version>-windows-standalone.zip`。
2. 把 ZIP 檔**完整解壓縮**。
3. 執行解壓縮資料夾裡的 `FileTree.exe`，其他檔案要一起留在旁邊。

也有 MSI 安裝程式，會為所有使用者把 FileTree 加入開始功能表。

### Linux 與 macOS：不需要 Python

- **Linux（x86_64）**：從 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 下載 AppImage，賦予執行權限後執行。
- **macOS（Apple 晶片）**：下載 ZIP 並解壓縮出 `FileTree.app`。這個程式沒有 Developer ID 簽章，也未經 Apple 公證，所以 macOS 會顯示警告。

### 使用 Python

在 Windows、macOS 或 Linux 上需要 **Python 3.11 以上**。

```bash
python -m pip install je_file_tree
je-file-tree
```

Windows 可以用 `py -3` 代替 `python`。從原始碼執行請看[使用指南](../docs/guide_zh-TW.md#安裝與更新)，自行編譯獨立程式請看[編譯指南](../nuitka.zh-TW.md)。

## 開始使用

1. **選擇要掃描的位置。** 點選磁碟、「下載」等快速存取卡片，或**選擇資料夾…**，也可以把資料夾拖進視窗。
2. **看看掃描總覽。** 一條長條顯示最大的幾個資料夾各占多少，下方的卡片會帶你前往可清理的項目、重複檔案、大型檔案和問題。按一下「**大小**」就能在「**資料夾內容**」查看掃描的根目錄。
3. **往下查看。** 左側是資料夾樹，各頁面列在側邊欄：**資料夾內容**、**圖表**、**搜尋**、**最大的檔案**等。按兩下資料夾就能開啟。在「**資料夾內容**」按住 Ctrl 或 Shift 點選多個項目，再按 Delete，確認後就會移到資源回收筒。

在 Windows 上可以直接貼上很長的建置資料夾路徑。用 `longpath:true` 找出其他程式可能無法開啟的項目。

掃描可以隨時停止。FileTree 會保留已讀取的結果，將掃描標示為不完整。遇到無法讀取的資料夾時，「變化」會略過該資料夾及其上層無法確認的總量，仍會列出其他位置能確認的變化。

- **比較目前的掃描。** 選擇「檔案 → 與先前儲存的掃描比較…」。在「變化」頁按「篩選…」，可依路徑、變化類型或最小增減量縮小範圍。按「結束比較」可回到開始比較前的頁面。在檢視切換按鈕上按 **Tab**，即可進入清單。 按 **Ctrl+C** 可複製選取的列，包含完整的資料夾名稱。 按「增量上限…」可為整體或指定資料夾設定增量上限。重新掃描同一位置時，FileTree 會再次檢查。
- **比較兩份掃描檔。** 按 **Ctrl+K**，搜尋「查看兩次掃描的變化」並按 **Enter**。將兩份完整的 JSON 掃描檔拖入「比較多台電腦」，或按「加入儲存的掃描…」選檔，再按「查看兩次掃描的變化…」。總覽最多可並排顯示 16 份掃描，載入後即可拔除原磁碟。匯入、重算或匯出時按「停止」，可保留上一次的表格。按「增量上限…」可檢查整體或個別資料夾是否超標，並將結果列入 HTML 報表。結果有多種狀態時，可在報表中依狀態篩選上限再列印。
- **比較兩個資料夾。** 選擇**檔案 → 比較兩個資料夾…** 查看差異。停止驗證檔案內容後，仍可重新驗證或匯出清單。

報表、搜尋結果和圖表請另存新檔。從「視窗 → 通知與容量報表」匯出 CSV 時，也會保護同一視窗各分頁比較中的原檔。若無法核對掃描檔，請等載入結束後重試。儲存完成後再關閉分頁或對話框。按 **F1** 可查看步驟。

![掃描後的 FileTree：側邊欄列出各頁面，旁邊是資料夾樹，右側的掃描總覽顯示最大的資料夾與可清理的項目](../docs/images/main_window_zh-TW.png)

## 安全地釋放空間

1. 在**智慧清理**依路徑、風險或大小篩選建議。想設定容量目標，請開啟**釋放空間**。
2. 逐項或整組勾選，依清單順序核對路徑、大小、理由和風險。按**還原勾選**回到審查開始時的勾選狀態。
3. 確認後，項目會移到資源回收筒（macOS 和 Linux 是垃圾桶）。

![審查表：每個路徑的風險和大小，以及所選項目的詳細說明](../Description/Intro/images/zh-TW/10-review.png)

- 用**加入待審**彙整不同工具的建議。從待審清單移除項目，檔案會留在原處。媒體清單和縮圖共用同一份選取。
- **清空資源回收筒之後**，空間才會真正釋放。
- 按 **Delete** 一定會先詢問。系統和程式資料夾會詢問兩次，由 Windows 管理的檔案則會拒絕處理。
- 在 Windows 或 Linux 上移動後，只要項目能夠還原，30 秒內都可以按**復原**；之後到**編輯 → 最近操作…**，關閉 FileTree 之前都能復原。
- **Shift+Delete** 不經過資源回收筒，也無法復原。它每次都會詢問，只移除你同意的項目，掃描後有變動的項目會保留。
- 清理建議、排程和背景監視都不會自行移除任何東西。

## 命令列

`je-file-tree-cli` 不開啟視窗就能掃描，而且只會讀取：可以匯出、比較和產生報告，但不會移動或刪除檔案。

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --kind growth --limit 20 --csv growth.csv
je-file-tree-cli compare old.json tree.json --min-change 10M --limit 20 --csv changes.csv
je-file-tree-cli scan D:\ --json top-level.json --max-depth 1
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
je-file-tree-cli projects D:\Dev --sort generated --limit 20 --locations 10 --csv projects.csv --locations-csv paths.csv
je-file-tree-cli projects D:\Dev --sort reviewable --reviewable-only --locations 10 --locations-csv review.csv
je-file-tree-cli dev-tools C:\Users\demo --sort size --csv stores.csv
je-file-tree-cli compare before.json after.json --max-growth 1GiB --growth-budget dist=200MiB --html changes.html
```

依「可審查容量」排序，就能看出哪些專案累積了較多符合清理規則的建置資料。勾選「只列可審查項目」，即可查看或匯出這些路徑。

用 `projects --locations 10` 找出各專案中占用空間最大的 Git 和可重建資料路徑。用 `dev-tools` 查看各工具的儲存位置。建置流程可用 `--max-growth` 限制整體增量，也可用 `--growth-budget dist=200MiB` 指定單一資料夾。結束碼 `4` 表示超標。選「增量上限… → 上限檔案 → 另存上限檔…」，再用 `--growth-file growth-limits.txt` 讓每次建置沿用設定。

在「開發工具」依路徑與單一位置的最小容量篩選，只匯出符合的快取位置。

在 `projects` 或 `dev-tools` 加上 `--ci-summary`，終端機只會輸出一筆不含路徑的 JSON。CSV 仍保留路徑。 用 `scan --ci-summary --inventories` 可在一次掃描中取得兩組總計。 將視窗的清理設定匯出成 JSON，命令列加上 `--policy cleanup-policy.json` 就能沿用相同的專案審查規則。

在「檔案 → 匯出」選「工程用量報表，隱藏路徑」，即可分享可列印的 HTML。報表保留工具名稱和容量，省略專案名稱、路徑及掃描時間。

在變化表多選幾個資料夾，按「增量上限… → 批次設定上限…」即可設定相同的上限。按 **F4** 可跳到問題所在。

用 `compare --html changes.html` 或 `scan --compare old.json --changes-html changes.html` 儲存離線比較報表。要隱藏路徑、儲存時間與搜尋文字，請用 `compare --shared-html changes-shared.html`，或在「變化」頁展開「儲存 HTML…」旁的選單。從第一次掃描起，在 `scan` 或 `compare` 加上 `--ci-summary`，終端機只會輸出一行不含路徑的 JSON 摘要。快照與 CSV 仍會保留路徑。

執行 `compare` 時可加上 `--breakdown`，讓每個位元組只計一次。`--kind growth --path-contains Photos` 可找出路徑含 Photos 且容量增加的項目。`--limit 20` 顯示增減幅度最大的 20 筆，`--csv changes.csv` 儲存所有符合條件的項目。
`scan --compare` 和 `compare` 都能用相同條件篩選變化，並用 `--csv` 匯出。用 `scan --compare old.json` 比較時，請用不同的檔名儲存新掃描，例如 `--json today.json`。若檔名衝突，掃描前的錯誤訊息會列出相關參數。若開啟前有掃描檔被替換，請確認輸入檔後重新比對。

若要限制命令列工具、`--open-scans` 和 `--open-changes` 可讀取的掃描檔，請將 `FILETREE_SCAN_INPUT_ROOT` 設為資料夾的絕對路徑。
在指令後面加上 `--help` 可以查看選項；輸出格式和結束代碼請看[使用指南](../docs/guide_zh-TW.md#命令列)。

使用 `search --ci-summary` 或 `duplicates --ci-summary` 可取得不含檔名與搜尋文字的統計。漏讀時保留已確認的結果，並將 `complete` 設為 `false`，傳回結束碼 `1`。

檢查建置日誌時，在 `search` 加上 `--contains "BUILD FAILED" --max-matches 0`，就能在任一檔案出現錯誤時回報。若至少要有一份檔案符合，可用 `--min-matches 1`。完整搜尋的數量不符條件時傳回 `4`。

搜尋舊記錄檔的內容時，可在文字欄旁選擇編碼，或在 `search --contains` 加上 `--encoding cp950`。已有 UTF-8 或 UTF-16 編碼標記的檔案會依標記讀取。選取一份檔案後，清單上方會顯示第一筆符合的行號。按行號或在該筆結果按 Enter 開啟「詳細資訊」，勾選「預覽內容」即可查看文字。在搜尋結果上按右鍵，可複製所選檔案的路徑與行號，或匯出全部符合檔案與首筆行號。命令列可加上 `--line-number --csv matches.csv`。第一筆結果在預覽範圍外時，按「查看符合處」就能讀取那段文字。

要直接開啟視窗並掃描某個資料夾，請執行 `je-file-tree D:\Projects`。 執行 `je-file-tree --open-scans old.json today.json`，可以在獨立視窗比較已存的快照。
執行 `je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt`，即可直接查看變化及增量上限的結果。
用 `je-file-tree --help` 查看啟動範例，或用 `je-file-tree-cli search --help` 查看終端機的搜尋選項。
執行 `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"`，即可開啟已填好條件的「搜尋」分頁。在內容欄按 Enter，就會搜尋清單中的檔案。

## 鍵盤快速鍵

| 按鍵 | 動作 |
|---|---|
| Ctrl+O | 選擇資料夾 |
| F5 | 重新掃描 |
| Esc | 停止掃描 |
| Ctrl+F | 搜尋 |
| Ctrl+K | 尋找任何指令或頁面 |
| Ctrl+T / Ctrl+W | 開啟／關閉掃描分頁 |
| Backspace | 開啟上一層資料夾 |
| Alt+Left / Alt+Right | 上一頁／下一頁 |
| Delete | 把選取的項目移到資源回收筒 |
| Shift+Delete | 永久刪除選取的項目 |
| Ctrl+, | 設定 |
| F1 | 使用說明 |
| Ctrl+Q | 結束 |

macOS 請用 ⌘ 代替 Ctrl，重新掃描是 ⌘R。按鍵可以在**選項 → 鍵盤快速鍵…** 更改。

## 使用前先知道

- **無法讀取的資料夾**會列在獨立的頁面，不會計入總量。在 Windows 上使用**以系統管理員身分重新啟動**，可以讀到更多資料夾，掃描 NTFS 磁碟也更快。
- **連結**會列出來，但不會跟隨進去，所以不會重複計算。
- **大小**和**磁碟大小**並不相同：檔案會占用完整的配置單位，壓縮檔案占得比較少，只存在雲端的檔案則不占空間。FileTree 不會下載雲端檔案。
- **結果是掃描當下的狀態。** 只有在你要求時，或開啟**選項 → 跟隨變更**後，FileTree 才會重新掃描。也可以保留資料夾上次的結果，再次開啟時只讀取變動的部分；這項功能預設關閉。
- **資料都留在你的電腦。** 唯一會自動連線的是每天到 PyPI 檢查新版本，可以在**選項**中關閉。
- **遇到問題時**，**說明 → 問題報告…**會顯示 FileTree 留下的紀錄，並隱藏路徑與名稱。資料不會自動傳送，由你決定是否分享。

## FileTree 和同類工具怎麼選？

| 工具 | 適合的用途 |
|---|---|
| FileTree | 比較兩次掃描，找出變大的資料夾。設定想釋放的容量（例如 30 GB），按風險逐項檢查清理建議。在 Windows 上還能依磁碟機篩選 Steam 和 Epic 遊戲。 |
| WizTree | 直接讀取 NTFS 主檔案表，找出大型檔案和資料夾。 |
| TreeSize Free | 依容量瀏覽資料夾，匯出 PDF 報告。比較不同時間的用量需使用 Personal 或更高版本。 |
| WinDirStat | 用方塊圖、旭日圖或火焰圖查看空間分布，也能比對檔案內容找出重複檔。 |

## 進一步了解

- [使用指南](../docs/guide_zh-TW.md)：逐步說明每個頁面、工具和設定。
- [編譯指南](../nuitka.zh-TW.md)：製作獨立執行的程式。
- [核心 API](../docs/core-api.md) 與[架構說明](../architecture.md)（英文）：在 Python 中使用 FileTree，或參與開發。
- [更新紀錄](../docs/updates/README.md)：改了什麼，以及如何驗證。

## 安全性與授權

發現安全漏洞時，請依照 [SECURITY.md](../SECURITY.md) 私下回報。FileTree 採用 [MIT 授權](../LICENSE)。
