# FileTree 工程師練習｜哪次建置讓磁碟多用了 27 GB？

解壓後開啟 `FileTree-Build-Check` 資料夾。`old.json` 和 `today.json` 是兩份模擬的資料夾快照。裡面只有名稱、容量和統計資料，沒有實際的建置檔。電腦不需要有 D 槽。另附的 `Search` 資料夾有四份小型練習檔，可直接搜尋建置記錄。

## 在視窗比對

要直接查看結果，請在解壓後的資料夾開啟終端機，使用支援 `--open-changes` 的版本執行下面這一行。程式會開啟比較視窗並檢查兩項上限。按「增量上限…」，接著看第 5 步。

```text
je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt
```

要自己加入快照和上限，請從第 1 步開始。

1. 在 FileTree 選「檔案」→「比較多台電腦…」，依序加入 `old.json` 和 `today.json`。
2. 選「查看兩次掃描的變化」，確認先前的掃描是 `old.json`。整體用量從 115 GB 增至 142 GB，`Artifacts` 從 4 GB 增至 31 GB。
3. 勾選「每個位元組只計一次」再套用。根目錄已包含子目錄的容量，這次增加的 27 GB 都來自 `Artifacts`。
4. 按「增量上限…」，再選左下「上限檔案 → 開啟上限檔…」，選取 `growth-limits.txt`。也可以直接輸入以下兩行。第一行檢查整體，第二行只檢查 `Artifacts`。

```text
1GiB
Artifacts=200MiB
```

5. 確認兩項都超標。按兩次 **F4**，會依序選取 `1GiB` 和 `200MiB`。先保留原值，按「套用」。交換前後順序時，兩項都會變成「未超過上限」。請換回原順序後再儲存報表。想帶回自己的專案使用，可調整目錄與上限，再用「上限檔案 → 另存上限檔…」另存一份。
6. 展開「儲存 HTML…」旁的選單，選「儲存隱藏路徑的 HTML…」。報表會用「資料夾 1」代替 `Artifacts`，保留精確容量及上限結果。

已安裝支援 `--open-scans` 的版本時，可以直接執行 `je-file-tree --open-scans old.json today.json`，省下選取檔案的步驟。

## 練習只列印超標項目

在「增量上限…」保留原本的兩行，第三行輸入 `BuildLab=0`，第四行輸入 `scratch=0`。按「套用」後另存一份 HTML。`BuildLab` 的用量沒變，未超過上限。兩次掃描都找不到 `scratch`，結果為「未知」。

在瀏覽器開啟報表，選「超過上限」，再按 **Ctrl+P**。四項上限中只會印出兩項。下方的資料夾變化會保留，按「跳到資料夾變化」可直接查看。HTML 檔仍保留所有上限。若要隱藏路徑，請另外儲存分享版。

## 用命令列檢查建置

在解壓後的 `FileTree-Build-Check` 資料夾開啟終端機。以下指令需要支援 `--growth-file` 的 `je-file-tree-cli`。它會讀取剛剛使用的規則檔，並在這個資料夾建立報表。請先確認檔名可用。

```text
je-file-tree-cli compare old.json today.json --breakdown --growth-file growth-limits.txt --csv changes.csv --html changes.html --shared-html changes-shared.html --language zh-TW
```

這次預期結束碼為 `4`。整體和 `Artifacts` 都超過上限。兩份 HTML 的數字相同，分享版用「資料夾 1」代替 `Artifacts`。如要分享，請先檢查容量、上限和筆數。一般版、JSON、CSV 和終端機輸出都保留路徑。

在 CI 執行時，可以在指令尾端加上 `--ci-summary`。終端機只會顯示一行 JSON 摘要，省略路徑和快照時間。這個範例的 `net_change` 為 `28991029248` 位元組，`growth_budget.exceeded` 為 `2`。結束碼與檔案內容不變。CI 平台本身仍可能記錄完整指令，請先檢查作業設定。

再改用命令列參數，把上限設為本次的增量。這次省略 `--growth-file`，避免為同一目錄設定兩次上限。

```text
je-file-tree-cli compare old.json today.json --breakdown --max-growth 27GiB --growth-budget Artifacts=27GiB
```

第二次預期結束碼為 `0`。兩個範例都只讀快照。PowerShell 可在每次執行後輸入 `$LASTEXITCODE` 查看結束碼。

## 找出提到建置警告的檔案

安裝支援 `--open-search` 的版本後，在 `FileTree-Build-Check` 資料夾開啟終端機。以下兩條指令擇一執行，第一條追查建置快取，第二條找出繁體中文警告。掃描完成後先核對候選檔案，在內容欄按 **Enter** 才會搜尋文字。

```text
je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"
je-file-tree --open-search Search --name ext:txt --contains "警告" --encoding cp950
```

第一條會找到 `build-142.log` 第 2,049 行，第二條會找到 `notes.txt` 第 4 行。使用其他版本時，也可以照下面的步驟手動輸入。

影片 02:12 示範這個操作。在 FileTree 掃描解壓後的 `Search` 資料夾，按 **Ctrl+F** 輸入 `ext:txt`，會看到兩份文字檔。在內容欄旁選 `CP950`，回到內容欄輸入「警告」並按 **Enter**。只有 `notes.txt` 符合。練習檔省去了影片裡的填充空白，容量較小。

跟著影片 02:24，按「第 4 行 · 詳細資訊」開啟 `notes.txt` 的詳細資訊。若有多份檔案，請先點選一張卡片或表格中的一列，再按行號或 **Enter**。勾選「預覽內容」後，預覽會沿用 CP950，第 4 行的「警告」會反白。把檔名條件換成 `*.log`，選「自動偵測編碼」，搜尋 `BUILD FAILED`。選取 `build-141.log`，按上下箭頭在第 1 行和第 3 行之間切換。

想找出第 142 版為什麼要重新連結，保留 `*.log`，把內容換成 `CACHE MISS`，按 **Enter**。這次只有 `build-142.log` 符合，按「第 2,049 行 · 詳細資訊」，勾選「預覽內容」。檔案開頭只看得到編譯進度。按「查看符合處」就能看到第 2,049 行的 `renderer.lib` 快取未命中、下一行的重新建置記錄，以及最後的 `BUILD SUCCESSFUL`。按「回到開頭」即可重新查看編譯進度。

要把位置貼到錯誤報告，在搜尋結果按右鍵，選「複製路徑與首筆符合的行號」。結果會以 `notes.txt:4` 或 `build-141.log:1` 結尾。也可以多選，每個檔案一行。分享前請先檢查完整路徑。

要把所有符合的檔案整理成表格，在搜尋結果按右鍵，選「匯出全部符合檔案與行號（CSV）…」。打開表格，在 `notes.txt` 這列確認 `first_match_line` 是 4。若操作的是建置失敗範例，`build-141.log` 這列則是 1。

在 `FileTree-Build-Check` 資料夾開啟終端機。安裝支援 `--encoding` 與 `--line-number` 的 FileTree Python 套件後，可執行以下兩行。

```text
je-file-tree-cli search Search --name ext:txt --contains "警告" --encoding cp950 --ci-summary
je-file-tree-cli search Search --name "*.log" --contains "BUILD FAILED" --ci-summary
```

兩次都會讀取兩份檔案，只有一份符合。確認 `contents.read` 為 `2`、`count` 為 `1`、`complete` 為 `true`。第二次在 `build-141.log` 找到兩次 `BUILD FAILED`，相同檔案只計一次。拿掉 `--ci-summary` 可以查看檔名和完整路徑。

想直接取得行號，執行以下指令。

```text
je-file-tree-cli search Search --name ext:txt --contains "警告" --encoding cp950 --line-number
```

第一筆 JSON 是掃描摘要。第二筆報表會列出 `notes.txt` 的完整路徑，`matches[0].line` 為 `4`。每份檔案只列第一次出現的行號，報表不含該行的文字。分享前請先檢查路徑。

## 在 CI 檢查建置結果

請使用支援 `--min-matches` 與 `--max-matches` 的版本。仍在 `FileTree-Build-Check` 資料夾執行，兩條指令請分開測試。PowerShell 可在每次執行後輸入 `$LASTEXITCODE` 查看結束碼。

第一條要求所有日誌都沒有 `BUILD FAILED`。`build-141.log` 出現兩次，符合的檔案數 `count` 為 `1`，超過上限 `0`，預期 `match_check.passed` 為 `false`，結束碼為 `4`。

```text
je-file-tree-cli search Search --name "*.log" --contains "BUILD FAILED" --max-matches 0 --ci-summary
```

第二條要求正好一份日誌含有 `BUILD SUCCESSFUL`。只有 `build-142.log` 符合，預期 `match_check.passed` 為 `true`，結束碼為 `0`。

```text
je-file-tree-cli search Search --name "*.log" --contains "BUILD SUCCESSFUL" --min-matches 1 --max-matches 1 --ci-summary
```

兩次的 `complete` 都應為 `true`。若有檔案漏讀，結束碼為 `1`，`match_check.passed` 為 `null`。請查看 `partial` 與 `contents`，確認掃描範圍和文字編碼。
