# FileTree 智慧清理規則參考

比對基準為本機提交 `296489f`。以下保留研究時的候選清單與測試條件。後續已納入表中十項規則，另新增 Unity 獨立手動審查。Premiere、個人資料及 Docker 由「應用程式用量」提供唯讀資訊。路徑以使用者家目錄為起點，專案目錄另以相鄰檔案辨識。天數沿用 FileTree 現有分類的預設值。

| 來源 | 建議辨識的目錄 | 條件與審查重點 |
|---|---|---|
| [BleachBit 編輯器規則](https://github.com/bleachbit/bleachbit/blob/master/cleaners/vscode.xml) | `AppData/Roaming/Code/CachedConfigurations` | 7 天，保留 User、設定與工作區資料 |
| [BleachBit 編輯器規則](https://github.com/bleachbit/bleachbit/blob/master/cleaners/vscode.xml) | `AppData/Roaming/VSCodium/CachedExtensionVSIXs` | 7 天，只列擴充套件安裝快取，保留已安裝套件 |
| [BleachBit Zoom 規則](https://github.com/bleachbit/bleachbit/blob/master/cleaners/zoom.xml) | `Library/Caches/us.zoom.xos` | 7 天，排除錄影與應用程式支援資料 |
| [Winapp2 Chrome 規則](https://github.com/MoscaDotTo/Winapp2/blob/master/Winapp2.ini#L36-L56) | `AppData/Local/Google/Chrome/User Data/Default/Shared Dictionary/cache` | 7 天，只列字典快取，保留網站資料 |
| [Winapp2 Edge 規則](https://github.com/MoscaDotTo/Winapp2/blob/master/Winapp2.ini#L240-L260) | `AppData/Local/Microsoft/Edge/User Data/Profile */Shared Dictionary/cache` | 7 天，限制在具名瀏覽器設定檔下 |
| [Mole 開發工具快取](https://github.com/tw93/Mole/blob/main/lib/clean/app_caches.sh#L440-L470) | `Library/Caches/com.apple.dt.Xcode` | 30 天，建議確認 Xcode 已關閉，排除 Archives |
| [Kondo 專案規則](https://github.com/tbillington/kondo/blob/master/kondo-lib/src/lib.rs#L10-L90) | `.stack-work` | 7 天，須有 stack.yaml，手動審查 |
| Kondo | `dist-newstyle` | 7 天，須有 cabal.project，手動審查 |
| Kondo | `.xwin-cache` | 7 天，須有 Cargo.toml，手動審查 |
| Kondo | `.elixir_ls` | 7 天，須有 mix.exs，手動審查 |

## 驗證結果

以 Windows 暫存目錄模擬 24 種案例，使用 FileTree 掃描器與清理比對器。原規則找到 VS Code CachedData、Edge Cache、Xcode DerivedData 和 CoreSimulator Caches。記憶體內加上候選規則後多找到表列 10 項。另有 10 項未被選取，包含 4 個缺少專案檔的同名目錄、5 個個人或設定資料目錄與 1 個近期快取。

這次只測試目錄匹配，沒有對真實應用程式執行清理。正式採用前應確認各平台實際路徑、使用中狀態及清除後能否重建。優先驗證 Windows 的四項候選，再補測其他瀏覽器設定檔和 macOS。

## 建議排除

避免套用廣泛的 `*Cache*`、`bin`、`obj` 或整個瀏覽器設定檔。Jupyter 的檢查點可能保留可復原的內容，建議獨立審查。可參考 [Mole 的專案清理設計](https://github.com/tw93/Mole/blob/main/lib/clean/project.sh) 將候選按專案分組，並避免重複列出已選父目錄中的子項目。


## 閉源清理工具與系統功能

以下依各家公開說明整理。第二欄是可查證的產品行為，第三欄是 FileTree 的設計建議。未取得各家內部規則庫，也未假設同類產品使用相同的路徑與天數。

| 產品與官方資料 | 公開的清理或審查方式 | FileTree 可借鏡的做法 |
|---|---|---|
| [CCleaner](https://support.ccleaner.com/s/article/custom-clean-s-analysis-and-results-function?language=en_US) | 自訂清理可先分析結果，再執行清理 | 預覽依應用程式分組，顯示命中原因及選取容量 |
| [Wise Disk Cleaner](https://www.wisecleaner.com/help/wisediskcleaner/how-to-use/advanced-cleaner.html) | 自選掃描位置和檔案類型，結果可依路徑、大小及存取時間排序 | 新增副檔名時先顯示樣本與掃描範圍，避免全磁碟套用 |
| [Glary Disk Cleaner](https://www.glarysoft.com/support/clean-up-disk-space.php) | 從結果排除檔案，加入忽略清單 | 區別本次略過與永久排除，提供取消排除入口 |
| [Revo Uninstaller Pro](https://www.revouninstaller.com/wp-content/themes/revo/files/RevoUninstallerProUserManual.pdf#page=62) | 手冊列出預設忽略最近 24 小時存取的檔案 | 存取時間可信時加一層保護，缺少資訊時不能據此推定閒置 |
| [AVG TuneUp](https://support.avg.com/SupportArticleView?urlname=Use-AVG-TuneUp) | 將系統與瀏覽器清理分開，可保留特定網站的 Cookie | 保留登入狀態，避免整個設定檔列入清理 |
| [Avast Cleanup](https://support.avast.com/en-uk/article/use-cleanup-premium/) | 可忽略指定瀏覽器，分別選擇歷史、快取與 Cookie | 依瀏覽器和設定檔停用建議，僅快取列入一般候選 |
| [CleanMyMac](https://cms-static.macpaw.com/support/cleanmymac/knowledgebase/system-junk-cleanup-list) | 分列 Xcode 產物、使用者快取、裝置備份與通用執行檔 | 開發快取可分析，備份僅提示，不修改應用程式二進位檔 |
| [MacCleaner Pro](https://nektony.com/wp-content/uploads/2025/10/MacCleaner-Pro-user-guide-pdf.pdf#page=5) | 分列安裝檔、郵件附件與 Chrome 快取 | 郵件附件列為個人檔案，僅顯示容量及位置 |
| [Windows 儲存空間感知](https://support.microsoft.com/en-us/windows/experience/storage-filemanagement/manage-drive-space-with-storage-sense) | 資源回收筒、下載和雲端內容分別設定 | 區分移到回收筒、清空回收筒與釋放本機副本，分開估算容量 |
| [macOS 儲存空間管理](https://support.apple.com/en-us/102624) | 可依類別檢視下載項目和舊裝置備份 | 開啟系統管理入口讓使用者確認要保留的備份 |

## 由應用程式原廠文件核對的規則

下列規則來自應用程式本身，不能據此推論上述工具實際使用相同路徑。

### 1. Unity 6 套件登錄快取

[Unity 6.0 快取結構](https://docs.unity3d.com/6000.0/Documentation/Manual/upm-cache.html) 區分登錄資料、Git LFS 和其他套件內容。優先評估以下三個使用者帳戶預設位置，僅列出 db 子目錄。自訂位置需另行核實。清理後可能要重新下載，離線專案應保留。

- Windows `%LOCALAPPDATA%/Unity/cache/upm/db`
- macOS `~/Library/Caches/Unity/upm/db`
- Linux `~/.cache/Unity/upm/db`

### 2. Adobe Premiere 媒體快取

依 [Adobe 預設位置](https://helpx.adobe.com/premiere/desktop/troubleshooting/media-issues/delete-media-cache-files-manually.html) 及 [自動清理條件](https://helpx.adobe.com/premiere/desktop/troubleshooting/media-issues/automatically-manage-your-media-cache-files.html)，Windows 從 `%APPDATA%/Adobe/Common`、macOS 從 `~/Library/Application Support/Adobe/Common` 下的指定快取子目錄辨識。僅考慮 Peak 或 Media Cache Files 下的 `.pek`、`.cfa`、`.ims`。自動清理預設關閉，啟用後可按天數或容量觸發，原廠提供 90 天和所在磁碟區 10% 的預設參數。

建議先顯示容量並導向 Premiere。若 FileTree 日後支援直接選取，需同時限定完整上層路徑、子目錄、檔案類型、時間及程式使用狀態。不能清掉整個 Common。

### 3. 已涵蓋或交由原廠管理

- [Discord](https://support.discord.com/hc/en-us/articles/31623498041623-Discord-Troubleshooting-Guide) 提及 Windows 的 `%APPDATA%/discord/Cache`。FileTree 已能找到其中的 Cache_Data，建議保留現有範圍。
- [Docker Builder](https://docs.docker.com/reference/cli/docker/builder/prune/) 支援依時間篩選及保留指定快取容量。適合提供管理入口，避免直接刪除儲存層或磁碟映像。
- [npm](https://docs.npmjs.com/cli/commands/npm-cache/) 有快取驗證機制，適合標示可回收容量與重新下載成本，不因檔案多就判定損壞。

## 第二輪比對結果

在 Windows 暫存目錄模擬各平台路徑，使用本機提交 `296489f` 的掃描器與記憶體內測試規則，未異動正式規則。

| 測試 | 結果 |
|---|---|
| 既有規則 | 找到 Discord 的 Cache_Data，未選取 Local Storage |
| 增加三個 Unity 目錄樣式 | 多找到 3 個 db 目錄，未命中 Git LFS 和私人同名目錄 |
| 只比對 Adobe 快取完整目錄 | 兩個測試目錄都被整體選入，連同每個目錄裡的 save.txt |
| 只比對資料夾名稱與三種副檔名 | 命中 6 個目標檔，另誤選 Notes/Media Cache Files 下的 3 個同名類型檔案 |

因此優先評估 Unity，Adobe 暫列容量提示。結果只驗證匹配行為，未安裝閉源軟體、清理真實使用者資料或測量可釋放容量。
