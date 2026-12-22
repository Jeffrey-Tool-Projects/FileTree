# Nuitka で FileTree をビルドする

[English](nuitka.md) | [繁體中文](nuitka.zh-TW.md) | [简体中文](nuitka.zh-CN.md) | [日本語](nuitka.ja.md) | [한국어](nuitka.ko.md)

[Nuitka](https://nuitka.net/) を使うと、Python が入っていないコンピューターでも動くネイティブプログラムとして FileTree をビルドできます。Python のコードを C に変換してコンパイルするため、起動は速くなりますが、ビルドには時間がかかります。

> Nuitka は、実行しているシステム用のプログラムだけを作ります。Windows 版は Windows、macOS 版は macOS、Linux 版は Linux でビルドしてください。

FileTree を使うだけなら、[Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) ページからビルド済みのものをダウンロードしてください。

## 1. 準備

### 1.1 Python パッケージ（すべてのシステム）

コマンドはすべてリポジトリのルートで実行します。FileTree に必要なものだけがビルドに含まれるよう、仮想環境を使ってください。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install nuitka ordered-set zstandard
```

macOS と Linux では、代わりに `source .venv/bin/activate` で有効にします。`requirements.txt` は、Excel レポート、アーカイブのプレビュー、写真の比較に使うパッケージも入れます。Nuitka はこれらを自動で含めます。`unrar`、`bsdtar`、FFmpeg は含まれません。

### 1.2 C コンパイラー

| システム | インストールするもの |
|---|---|
| Windows | Visual Studio Build Tools の「C++ によるデスクトップ開発」ワークロード。ない場合は、Nuitka が最初のビルドで MinGW64 をダウンロードします。 |
| Linux | `build-essential` と `patchelf`（Debian / Ubuntu：`sudo apt install build-essential patchelf`） |
| macOS | コマンドラインツール：`xcode-select --install` |

### 1.3 ネイティブのフォルダー読み取りモジュール（Windows、任意）

小さな C++ モジュールで、Windows でのスキャンが数倍速くなります。モジュールがあれば Nuitka がビルドにコピーするので、先に作っておきます。

```bash
pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

モジュールがない場合や、この Python に合わない場合、最後のコマンドはエラーで終わります。モジュールがなくてもビルドでき、結果は同じですが、スキャンは遅くなります。利用者が Visual C++ 再頒布可能パッケージを入れる必要はありません。

## 2. ビルド

`tools/build_nuitka.py` は PySide6 の場所を調べ、3 節のオプションで Nuitka を実行し、コマンド全体を表示します。ほかのオプションはそのまま Nuitka に渡します。たとえば `--jobs=2` で、使う CPU コアを減らせます。

### 2.1 プログラムフォルダー（推奨）

```bash
python tools/build_nuitka.py
```

`build/standalone/start_file_tree.dist/` フォルダーができ、中に `FileTree.exe`（Linux と macOS では `FileTree`）があります。**フォルダー全体**を別のコンピューターにコピーし、その中から起動してください。この形式が最も速く起動します。

フォルダーを Windows 用の ZIP にまとめるには、バージョンを指定します。

```bash
python tools/package_standalone.py --version 0.1.0
```

`FileTree-0.1.0-windows-standalone.zip` ができます。同じフォルダーから MSI インストーラーを作るには、.NET 8 SDK が必要です。

```bash
dotnet tool install wix --global --version 6.0.2
python tools/build_msi.py --version 0.1.0
python tools/prepare_packages.py --version 0.1.0
```

`FileTree-0.1.0-windows-x64.msi` と、winget、Scoop、Chocolatey 用の下書きが入った `package-drafts` フォルダーができます。ツールは、インストーラーの中身がフォルダーと完全に一致することを確認します。インストールや申請は行いません。

### 2.2 単一ファイル

```bash
python tools/build_nuitka.py --onefile
```

`build/onefile/FileTree.exe`（ほかのシステムでは `build/onefile/FileTree`）ができます。渡しやすい形式ですが、起動のたびに展開するため、開くのが少し遅くなります。

### 2.3 macOS アプリ

```bash
python tools/build_nuitka.py --app
python tools/package_posix.py --platform macos --source build/app/start_file_tree.app --version 0.1.0
```

最初のコマンドで `build/app/start_file_tree.app` ができます。2 番目のコマンドは、それを `FileTree.app` として ZIP に入れ、新しい `desktop-package` フォルダーに保存し、欠けたものがないことを確認します。Developer ID の署名と公証がないため、開くときに macOS が警告を表示します。

### 2.4 Linux AppImage

```bash
python tools/build_nuitka.py --jobs=2
python tools/package_posix.py --platform linux --source build/standalone/start_file_tree.dist --version 0.1.0
```

`.dist` フォルダーの名前が違う場合は、実際の名前に置き換えてください。AppImage は新しい `desktop-package` フォルダーに保存されます。x86_64 で動作し、FUSE は不要です。

## 3. スクリプトが使うオプション

| オプション | 目的 |
|---|---|
| `--mode=standalone` / `--mode=onefile` / `--mode=app` | フォルダー、単一ファイル、またはアプリバンドル（macOS） |
| `--enable-plugin=pyside6` | ウィンドウに必要な Qt のライブラリとプラグインをコピーする |
| `--include-data-files=…/qtbase_*.qm` | Qt 自体の翻訳。ないと「はい／いいえ／閉じる」ボタンが英語のままになる |
| `--windows-console-mode=disable` | Windows で黒いコンソールウィンドウを出さない |
| `--output-dir=build/…` | すべて `build/` に出力する。Git は無視し、形式ごとに別のフォルダーになる |
| `--output-filename=FileTree` | プログラム名を start_file_tree ではなく FileTree にする |
| `--assume-yes-for-downloads` | Nuitka が必要な補助ツールを確認なしでダウンロードする |
| `--windows-icon-from-ico` / `--linux-icon` / `--macos-app-icon` | スクリプトが描く FileTree のアイコン。自分で指定すれば別のアイコンにできる |
| `--product-name`, `--file-description`, `--product-version`, `--file-version` | Windows が表示するプログラム名とバージョン（Windows のみ） |
| `--macos-app-name`, `--macos-signed-app-name`, `--macos-app-version` | アプリバンドルの名前、識別子、バージョン（`--app` のみ） |
| `--user-package-configuration-file` | ネイティブ読み取りモジュールに必要な `python3.dll` を加える（Windows のみ） |

コンパイルするのは `start_file_tree.py` で、`python -m je_file_tree` と同じプログラムです。

## 4. ビルドを確認する

1. ビルドしたフォルダーからプログラムを起動し、フォルダーをスキャンします。
2. **表示 → 言語**で別の言語を選び、ファイルをごみ箱に移動する操作を始めてから取り消します。「はい／いいえ」ボタンもその言語になっている必要があります。
3. **ヘルプ → 使い方**を開きます。
4. Windows で 1.3 節のモジュールを作った場合は、ビルドしたフォルダーに `je_file_tree\_native.pyd` があることを確認します。

## 5. 困ったときは

| 症状 | 対処 |
|---|---|
| 「はい／いいえ／閉じる」が英語のまま | 翻訳ファイルなしで Nuitka を直接実行しています。`python tools/build_nuitka.py` でビルドしてください。 |
| C コンパイラーが見つからない | 1.2 節のコンパイラーをインストールします。 |
| ビルド中にほかのプログラムが遅くなる | Nuitka はすべての CPU コアを使います。`--jobs=2` を付けてください。 |
| 最初のビルドに時間がかかる | 正常です。次からは結果の多くを再利用します。 |
| ウイルス対策ソフトが新しい `.exe` を隔離する | 署名のない新しいプログラムは、誤って検出されることがあります。ビルドフォルダーを許可するか、プログラムに署名します。 |
| `patchelf` が見つからない（Linux） | `sudo apt install patchelf` を実行し、もう一度ビルドします。 |

## 6. 正式リリース

プルリクエストを `main` にマージすると、GitHub Actions が Windows、Linux、macOS のパッケージをビルドし、すべてのファイルを確認してから公開します。既定ではプログラムに署名しません。有効にする方法は [Windows の署名](docs/windows-signing.md)（英語）を参照してください。パッケージの確認方法は[設計ノート](docs/design-notes.md#building-and-releasing)（英語）にあります。
