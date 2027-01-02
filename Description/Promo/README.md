# FileTree｜工程師的磁碟空間分析工具

用 FileTree 比對建置前後的用量，檢查 Git 工作樹、Docker 資料和套件快取。以下整理了示範影片、圖解與 Facebook 貼文。

影片和離線播放器沒有收進 Git。剛複製的儲存庫要先依 `docs/testing.md` 的指令，把影片從 [GitHub Release](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/tag/promo-videos) 下載到原位並產生播放器，下方的影片連結才能開啟。

[開啟九支影片與文案](index.html)　用檔案總管開啟 `Promo` 資料夾，雙擊 `index.html`。選片後可直接播放、複製對應介紹或開啟原檔。要帶到另一台電腦，請複製整個 `Promo` 資料夾，保留子資料夾。只需要 Facebook 短片時，可單獨帶走下方的[離線播放器](Facebook/播放影片.html)。

[100 段操作圖解 PDF](FileTree_100_Steps_zh-TW.pdf)　影片無法播放時，可單獨開啟這份 53 頁的圖解。點選目錄跳到各章，或按 **Ctrl+F** 搜尋功能、時間或指令。第 14 頁示範如何從日誌找出第一筆符合的行號。第 27、35、46 頁也有練習，合計九條指令可複製到終端機執行。

看完整教學或 96 秒總覽時，按播放器下方的 PDF 頁碼連結，就能暫停影片並開啟對應頁面。如果閱讀器從首頁開啟，請依連結上的頁碼翻頁。

在「全功能教學」的搜尋框輸入 `node_modules`、`--max-growth` 或 `03:55`，按 **Enter** 可播放第一個結果，按 **Esc** 可回到章節。展開「瀏覽全部 100 段示範」也能逐段選看。完整片和總覽在播放器下方都有同步說明與「上一段」、「重播這段」、「下一段」按鈕。

按「指令練習」可篩選七個唯讀範例，輸入 `BUILD FAILED`、`--line-number`、`longpath:true` 或 `--min-size` 可縮小範圍。點選段落就會播放影片，展開下方的「指令練習」可暫停並複製指令。請先安裝支援相關選項的 Python 套件。「找出建置失敗的記錄」和「查看警告首次出現的行號」使用播放器上方的「練習檔 ZIP」。其他指令請換成自己的目錄。行號報表會列出完整路徑，分享前請先檢查。終端機或 CI 平台仍可能記錄指令。

想下次接著看，播放一秒後按「標記播放位置」，再把這個網頁加入瀏覽器書籤。重新開啟書籤，影片會停在標記處，按播放即可繼續。按「清除標記」會移除目前分頁網址中的秒數，已存的書籤仍由瀏覽器保留。本機網址包含電腦上的路徑，分享時請改傳影片檔。

[跟著影片搜尋建置警告 02:12](index.html#full=132)　[下載練習檔](FileTree_Build_Check_zh-TW.zip)，解壓後掃描 `FileTree-Build-Check/Search`。按 **Ctrl+F** 輸入 `ext:txt`，在內容欄旁選 `CP950`，輸入「警告」再按 **Enter**。兩份文字檔只有 `notes.txt` 符合。[在預覽裡查看第 4 行 02:24](index.html#full=144) 示範如何按「第 4 行 · 詳細資訊」，勾選「預覽內容」並查看反白的搜尋詞。若有多份檔案，選取一筆後再按 Enter 開啟。在搜尋結果按右鍵選「複製路徑與首筆符合的行號」，就能取得以 `notes.txt:4` 結尾的位置。同一個選單的「匯出全部符合檔案與行號（CSV）…」會把所有符合的檔案和行號存成表格。[圖解與命令列練習](introduction_zh_TW.html#log-search) 還示範如何統計出現 `BUILD FAILED` 的記錄。

在同一份練習檔內搜尋 `*.log`，將編碼切回自動，搜尋 `CACHE MISS`。按「第 2,049 行 · 詳細資訊」，勾選「預覽內容」並按「查看符合處」，即可查看 `build-142.log` 的節錄。第 2,049 行說明這次需要重新建置 `renderer.lib` 的原因。

[直接開啟搜尋頁](introduction_zh_TW.html#open-search)　在解壓後的 `FileTree-Build-Check` 資料夾執行 `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"`。等候選檔案出現後，在內容欄按 **Enter**。這個選項需要支援 `--open-search` 的版本。

[讓 CI 檢查建置日誌](introduction_zh_TW.html#log-check)　用同一份練習檔，設定 `--max-matches 0`，驗證第 141 版出現 `BUILD FAILED` 時結束碼為 `4`。再把上下限都設為 `1`，確認只有第 142 版出現 `BUILD SUCCESSFUL`，這次結束碼為 `0`。

直接看如何篩選 500 MiB 以上的 pip 快取，請開啟[全功能教學 04:06](index.html#full=246) 或[功能總覽 00:48](index.html#overview=48)。

若對話視窗裡的網頁能開啟，影片卻無法播放，請在電腦上用 Edge 或 Chrome 開啟本機的 `index.html`。選取「Facebook 動態消息」或「Facebook Reels」後按「Facebook 備援播放」，可改用 WebM 從目前進度繼續觀看。發文請選原始 MP4。

[在瀏覽器播放 Facebook 動態消息與 Reels](Facebook/播放影片.html)　在檔案總管雙擊 `Facebook\播放影片.html`，即可用 Chrome 或 Edge 離線觀看。影片和發文素材都已內嵌，可單獨複製這份網頁。若畫面停住，按「改播 MP4」或「改播 WebM」從目前進度接著看。也可以下載 MP4，用媒體播放器開啟。

**兩種影片都無法播放時**，可以直接開啟[單頁圖解 PDF](Facebook/FileTree_9_Steps_zh-TW.pdf)。手機或電腦也能在[離線播放器](Facebook/播放影片.html#story)展開「影片播不了？看 9 幕圖解與字幕」。動態消息和 Reels 共用九幕，每幕四秒。從中斷處按「從這裡看圖解」即可接續。按左右方向鍵逐幕翻閱，或選「自動播放圖解」。第 4 幕可複製 `size:>5GB ext:zip,7z`。選「看全部」就能一頁讀完。停用 JavaScript 時，仍可展開圖解並手動複製文字。

按「複製貼文」或「複製短文」可取得對應的 Facebook 文案。教學頁的搜尋條件與命令列範例也能逐條複製。如果瀏覽器限制剪貼簿，頁面會選取文字，按 `Ctrl+C` 或使用裝置的複製功能即可。

[分章觀看 10 分鐘完整教學](introduction_zh_TW.html)　點選章節或拖曳播放進度條，索引會標出目前段落。按「另開完整 MP4」可保留圖解頁，或直接在檔案總管雙擊 `FileTree_Full_zh-TW.mp4`。網站版可按「下載完整 MP4」儲存影片。

圖解頁可從[搜尋建置記錄](introduction_zh_TW.html#log-search)、[查看符合的行](introduction_zh_TW.html#preview-warning)、[重複檔比對](introduction_zh_TW.html#duplicate-output)、[長路徑](introduction_zh_TW.html#long-paths)、專案明細、pip 快取和工程用量報表這七處直接播放示範。按「暫停並回到圖解」即可回到原段落繼續閱讀。

[複製產品介紹與八章影片說明](FileTree_Intro_zh-TW.txt)　可放在完整影片下方，章節時間已和影片對齊。

[開啟工程用量報表範例](FileTree_Inventory_zh-TW.html)　用影片裡的模擬開發機看 8 種工具的 9 個儲存位置。專案和工具可能共用資料，兩項用量請勿相加。報表可離線列印，保留工具名稱和精確容量，省略專案名稱、路徑及掃描時間。

[觀看匯出步驟 07:06](index.html#full=426)　掃描後按 `Ctrl+K`，搜尋「工程用量」，或在「檔案 → 匯出」選擇「工程用量報表，隱藏路徑（HTML）」。命令列可用 `scan D:\Dev --inventory-html inventory.html --language zh-TW`。

[開啟建置差異報表範例](FileTree_Changes_zh-TW.html)　用兩份示範快照，查看 Artifacts 新增的 27 GB 如何影響整體與目錄增量上限。可離線開啟或列印。

[練習只列印超標項目](FileTree_Changes_Filter_zh-TW.html)　選「超過上限」，四項上限中只會印出兩項，資料夾變化仍會列出。HTML 檔保留全部結果。想自己重現時，在下方兩行規則後再加兩行 `BuildLab=0` 和 `scratch=0`。前者的用量沒變，後者在兩次掃描都找不到。

[查看隱藏路徑的分享版](FileTree_Changes_Shared_zh-TW.html)　同一批建置資料，將 Artifacts 標成「資料夾 1」，隱藏路徑、儲存時間和搜尋文字。用 `compare --shared-html changes-shared.html` 可產生這種報表。JSON 與 CSV 仍會保留原始路徑。

[下載建置前後兩份示範快照](FileTree_Build_Check_zh-TW.zip)　解壓後依 `README_zh-TW.md` 的步驟操作，在視窗或命令列重現 27 GB 的增量。範例使用模擬資料，無須掃描電腦。

專案內已備妥 [old.json](FileTree-Build-Check/old.json)、[today.json](FileTree-Build-Check/today.json) 和 [growth-limits.txt](FileTree-Build-Check/growth-limits.txt)。Windows 上已安裝專案相依套件時，在 FileTree 專案根目錄執行這一行，即可直接開啟比較結果。整體從 115 GB 增至 142 GB，兩項增量上限都超標。按「增量上限…」即可查看明細。

```powershell
py -3 -m je_file_tree --open-changes Description\Promo\FileTree-Build-Check\old.json Description\Promo\FileTree-Build-Check\today.json --growth-file Description\Promo\FileTree-Build-Check\growth-limits.txt
```

要練習手動開啟上限檔，或在終端機產生分享報表，可選用以下兩條指令。

```powershell
py -3 -m je_file_tree --open-scans Description\Promo\FileTree-Build-Check\old.json Description\Promo\FileTree-Build-Check\today.json
py -3 -m je_file_tree.cli compare Description\Promo\FileTree-Build-Check\old.json Description\Promo\FileTree-Build-Check\today.json --breakdown --growth-file Description\Promo\FileTree-Build-Check\growth-limits.txt --shared-html changes-shared.html --ci-summary --language zh-TW
```

第一條指令會開啟快照總覽。選「查看兩次掃描的變化」→「增量上限…」，再用左下角「上限檔案 → 開啟上限檔…」選取隨附的 `growth-limits.txt`，或貼上以下兩行。兩項都會超標。按 **F4** 可逐項選取超標的容量，按 **Shift+F4** 可往回查看。按「套用」後再儲存 HTML，報表也會列出結果。

```text
1GiB
Artifacts=200MiB
```

第二條指令會在目前目錄寫入 `changes-shared.html`。`--ci-summary` 讓終端機只顯示一行不含路徑的 JSON 摘要。此範例刻意超過兩項上限，預期回傳 `4`。

## 繁體中文

| 用途 | 影片 | 長度 | 搭配素材 |
|---|---|---|---|
| 全功能介紹 | [完整教學](FileTree_Full_zh-TW.mp4) | 10:00 | [字幕](FileTree_Full_zh-TW.srt) · [分章播放與圖解](introduction_zh_TW.html) |
| 快速認識 | [功能總覽](FileTree_zh-TW.mp4) | 1:36 | [介紹](FileTree_Overview_zh-TW.txt) · [字幕](FileTree_zh-TW.srt) |
| Facebook 動態消息 | [直式 4:5](Facebook/FileTree_Feed_zh-TW.mp4) | 0:36 | [貼文](Facebook/Facebook_Feed_zh-TW.txt) · [封面](Facebook/FileTree_Feed_zh-TW.jpg) · [字幕](Facebook/FileTree_Feed_zh-TW.srt) |
| Facebook Reels | [全螢幕 9:16](Facebook/FileTree_Reels_zh-TW.mp4) | 0:36 | [短文](Facebook/Facebook_Reels_zh-TW.txt) · [封面](Facebook/FileTree_Reels_zh-TW.jpg) · [字幕](Facebook/FileTree_Reels_zh-TW.srt) |

以上四支影片有原創配樂，繁體中文字幕已放進畫面。發文時可直接複製同一列的文字，選用對應的 MP4 與 JPG。SRT 可供剪輯與文字校對使用。

完整教學與入門片以 `C:\Users\demo` 為例，示範如何檢查測試錄影、開發工具和專案資料。Facebook 短片與圖解則用另一組 `D:\Dev` 示範資料，從兩次掃描找出 Artifacts 多出的兩份舊版建置產物。這次建置還差 24 GB，片中的 27 GB 是試算值。

## 完整版章節

在電腦上開啟[分章播放器](introduction_zh_TW.html)，點選章名即可跳到對應片段。

| 起點 | 主題 | 內容 |
|---|---|---|
| 00:00 | 安裝與掃描 | 各平台版本、即時進度、多個位置、壓縮檔、無法讀取的項目、NTFS |
| 01:12 | 找出大檔案 | 四種圖表、類型、新舊、擁有者、組合搜尋、內容搜尋與預覽 |
| 02:30 | 比對重複檔案與分析媒體 | 選擇副本、硬連結、相似檔案、照片與影音規格 |
| 03:30 | 開發工具與批次整理 | Git 工作樹與歷史、專案可審查容量與位置明細、Docker、[篩選 pip 快取](FileTree_Full_zh-TW.mp4#t=246)、虛擬磁碟、AI 模型、搬移與封存 |
| 05:00 | 規劃與確認清理 | 風險與政策、容量目標、待審清單、資源回收筒、還原與永久刪除 |
| 06:30 | 比較用量與匯出報表 | 掃描歷史、差異篩選、資料夾比較、CSV、JSON、Excel、HTML、PDF 與圖表 |
| 07:30 | 監控磁碟與設定排程 | 健康狀態、容量預算、排程、通知、背景工作、SSH 與多機比較 |
| 08:36 | 工作區與命令列 | 範本、配置、記憶體、索引、快捷鍵、命令列盤點與建置增量上限、隱私與說明 |

## 五語入門影片

每支約 73 秒，無聲，使用各語言介面與字幕。

| 語言 | 影片 | 介紹 | 預覽 |
|---|---|---|---|
| 繁體中文 | [影片](Intro/FileTree_intro_zh-TW.mp4) | [文案](Intro/FileTree_intro_zh-TW.txt) | [動圖](Intro/preview_zh-TW.webp) |
| 简体中文 | [视频](Intro/FileTree_intro_zh-CN.mp4) | [文案](Intro/FileTree_intro_zh-CN.txt) | [动图](Intro/preview_zh-CN.webp) |
| English | [Video](Intro/FileTree_intro_en.mp4) | [Description](Intro/FileTree_intro_en.txt) | [Preview](Intro/preview_en.webp) |
| 日本語 | [動画](Intro/FileTree_intro_ja.mp4) | [紹介文](Intro/FileTree_intro_ja.txt) | [プレビュー](Intro/preview_ja.webp) |
| 한국어 | [영상](Intro/FileTree_intro_ko.mp4) | [소개 글](Intro/FileTree_intro_ko.txt) | [미리 보기](Intro/preview_ko.webp) |
