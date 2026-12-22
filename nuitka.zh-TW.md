# 使用 Nuitka 編譯 FileTree

[English](nuitka.md) | [繁體中文](nuitka.zh-TW.md) | [简体中文](nuitka.zh-CN.md) | [日本語](nuitka.ja.md) | [한국어](nuitka.ko.md)

[Nuitka](https://nuitka.net/) 可以把 FileTree 變成原生程式，在沒有安裝 Python 的電腦上執行。它會把 Python 程式碼轉成 C 再編譯，所以程式啟動很快，代價是編譯時間較長。

> Nuitka 只能編譯目前系統的程式：Windows 版要在 Windows 上編譯，macOS 版要在 macOS 上編譯，Linux 版要在 Linux 上編譯。

如果只是想使用 FileTree，請直接到 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 頁面下載編譯好的版本。

## 1. 準備

### 1.1 Python 套件（所有系統）

以下指令都在儲存庫的根目錄執行。請使用虛擬環境，編譯結果才會只包含 FileTree 需要的內容：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install nuitka ordered-set zstandard
```

在 macOS 和 Linux 上，請改用 `source .venv/bin/activate` 啟用。`requirements.txt` 也會安裝 Excel 報告、壓縮檔預覽和照片比對需要的套件，Nuitka 會自動包含它們。`unrar`、`bsdtar` 和 FFmpeg 不會包含在內。

### 1.2 C 編譯器

| 系統 | 要安裝的項目 |
|---|---|
| Windows | Visual Studio Build Tools，並選取「使用 C++ 的桌面開發」工作負載。如果沒有安裝，Nuitka 會在第一次編譯時下載 MinGW64。 |
| Linux | `build-essential` 和 `patchelf`（Debian／Ubuntu：`sudo apt install build-essential patchelf`） |
| macOS | 命令列工具：`xcode-select --install` |

### 1.3 原生資料夾讀取模組（Windows，選用）

這個小型 C++ 模組可以讓 Windows 上的掃描快好幾倍。如果模組存在，Nuitka 會把它複製到編譯結果中，所以要先建置：

```bash
pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

如果模組不存在，或不適用於這個 Python，最後一個指令會以錯誤結束。沒有模組仍然可以編譯，結果也相同，只是掃描較慢。使用者不需要安裝 Visual C++ 可轉散發套件。

## 2. 編譯

`tools/build_nuitka.py` 會找到 PySide6，用第 3 節的選項執行 Nuitka，並顯示完整指令。其他選項會直接傳給 Nuitka，例如用 `--jobs=2` 減少使用的處理器核心。

### 2.1 程式資料夾（建議）

```bash
python tools/build_nuitka.py
```

結果是 `build/standalone/start_file_tree.dist/` 資料夾，裡面有 `FileTree.exe`（Linux 和 macOS 是 `FileTree`）。請把**整個資料夾**複製到其他電腦，再從裡面啟動程式。這種形式啟動最快。

要把資料夾打包成 Windows 用的 ZIP，請指定版本：

```bash
python tools/package_standalone.py --version 0.1.0
```

這會產生 `FileTree-0.1.0-windows-standalone.zip`。要從同一個資料夾製作 MSI 安裝程式，需要 .NET 8 SDK：

```bash
dotnet tool install wix --global --version 6.0.2
python tools/build_msi.py --version 0.1.0
python tools/prepare_packages.py --version 0.1.0
```

這會產生 `FileTree-0.1.0-windows-x64.msi`，以及內含 winget、Scoop 和 Chocolatey 草稿的 `package-drafts` 資料夾。工具會確認安裝程式的內容和資料夾完全一致，不會安裝或提交任何東西。

### 2.2 單一檔案

```bash
python tools/build_nuitka.py --onefile
```

結果是 `build/onefile/FileTree.exe`（其他系統是 `build/onefile/FileTree`）。它比較容易傳給別人，但每次啟動都要先解壓縮，所以開啟會慢一點。

### 2.3 macOS 應用程式

```bash
python tools/build_nuitka.py --app
python tools/package_posix.py --platform macos --source build/app/start_file_tree.app --version 0.1.0
```

第一個指令產生 `build/app/start_file_tree.app`。第二個指令把它以 `FileTree.app` 的名稱放進 ZIP，存到新的 `desktop-package` 資料夾，並確認內容沒有遺漏。這個應用程式沒有 Developer ID 簽章，也未經公證，所以開啟時 macOS 會顯示警告。

### 2.4 Linux AppImage

```bash
python tools/build_nuitka.py --jobs=2
python tools/package_posix.py --platform linux --source build/standalone/start_file_tree.dist --version 0.1.0
```

如果你的 `.dist` 資料夾名稱不同，請換成實際名稱。AppImage 會寫入新的 `desktop-package` 資料夾。打包支援 x86_64，不需要 FUSE。

## 3. 指令稿使用的選項

| 選項 | 用途 |
|---|---|
| `--mode=standalone` / `--mode=onefile` / `--mode=app` | 資料夾、單一檔案，或應用程式套件（macOS） |
| `--enable-plugin=pyside6` | 複製視窗需要的 Qt 程式庫和外掛 |
| `--include-data-files=…/qtbase_*.qm` | Qt 本身的翻譯。沒有它們，「是／否／關閉」按鈕會是英文 |
| `--windows-console-mode=disable` | 在 Windows 上不顯示黑色的主控台視窗 |
| `--output-dir=build/…` | 所有結果都放在 Git 會忽略的 `build/`，每種形式各有自己的資料夾 |
| `--output-filename=FileTree` | 程式名稱是 FileTree，而不是 start_file_tree |
| `--assume-yes-for-downloads` | 讓 Nuitka 直接下載需要的輔助工具，不再詢問 |
| `--windows-icon-from-ico` / `--linux-icon` / `--macos-app-icon` | FileTree 的圖示，由指令稿繪製。自行指定這個選項可以換成其他圖示 |
| `--product-name`, `--file-description`, `--product-version`, `--file-version` | Windows 顯示的程式名稱和版本（僅 Windows） |
| `--macos-app-name`, `--macos-signed-app-name`, `--macos-app-version` | 應用程式套件的名稱、識別碼和版本（僅限 `--app`） |
| `--user-package-configuration-file` | 加入原生資料夾讀取模組需要的 `python3.dll`（僅 Windows） |

編譯的程式是 `start_file_tree.py`，和 `python -m je_file_tree` 相同。

## 4. 檢查編譯結果

1. 從編譯出的資料夾啟動程式，並掃描一個資料夾。
2. 在**檢視 → 語言**選擇其他語言，開始把一個檔案移到資源回收筒，然後取消。「是／否」按鈕也必須是該語言。
3. 開啟**說明 → 使用說明**。
4. 在 Windows 上，如果建置了第 1.3 節的模組，請確認編譯出的資料夾中有 `je_file_tree\_native.pyd`。

## 5. 常見問題

| 看到的情況 | 解決方法 |
|---|---|
| 「是／否／關閉」仍是英文 | 手動執行 Nuitka 時沒有加入翻譯檔。請用 `python tools/build_nuitka.py` 編譯。 |
| Nuitka 找不到 C 編譯器 | 安裝第 1.2 節的編譯器。 |
| 編譯時其他程式變慢 | Nuitka 會使用所有處理器核心。請加上 `--jobs=2`。 |
| 第一次編譯很久 | 這是正常的，之後的編譯會重複使用大部分結果。 |
| 防毒軟體隔離新的 `.exe` | 沒有簽章的新程式有時會被誤判。請允許編譯資料夾，或替程式簽章。 |
| 找不到 `patchelf`（Linux） | 執行 `sudo apt install patchelf`，再重新編譯。 |

## 6. 正式發行版

把 pull request 合併到 `main` 後，GitHub Actions 會編譯 Windows、Linux 和 macOS 的套件，確認所有檔案無誤後才會公開。程式預設沒有簽章；啟用方式請看 [Windows 簽章](docs/windows-signing.md)（英文）。套件的檢查方式請看[設計筆記](docs/design-notes.md#building-and-releasing)（英文）。
