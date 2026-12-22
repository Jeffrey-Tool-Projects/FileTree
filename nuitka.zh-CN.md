# 使用 Nuitka 编译 FileTree

[English](nuitka.md) | [繁體中文](nuitka.zh-TW.md) | [简体中文](nuitka.zh-CN.md) | [日本語](nuitka.ja.md) | [한국어](nuitka.ko.md)

[Nuitka](https://nuitka.net/) 可以把 FileTree 变成原生程序，在没有安装 Python 的电脑上运行。它会把 Python 代码转成 C 再编译，所以程序启动很快，代价是编译时间较长。

> Nuitka 只能编译当前系统的程序：Windows 版要在 Windows 上编译，macOS 版要在 macOS 上编译，Linux 版要在 Linux 上编译。

如果只是想使用 FileTree，请直接到 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 页面下载编译好的版本。

## 1. 准备

### 1.1 Python 包（所有系统）

以下命令都在仓库的根目录运行。请使用虚拟环境，编译结果才会只包含 FileTree 需要的内容：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install nuitka ordered-set zstandard
```

在 macOS 和 Linux 上，请改用 `source .venv/bin/activate` 激活。`requirements.txt` 也会安装 Excel 报告、压缩包预览和照片比较需要的包，Nuitka 会自动包含它们。`unrar`、`bsdtar` 和 FFmpeg 不会包含在内。

### 1.2 C 编译器

| 系统 | 要安装的内容 |
|---|---|
| Windows | Visual Studio Build Tools，并选中“使用 C++ 的桌面开发”工作负载。如果没有安装，Nuitka 会在第一次编译时下载 MinGW64。 |
| Linux | `build-essential` 和 `patchelf`（Debian／Ubuntu：`sudo apt install build-essential patchelf`） |
| macOS | 命令行工具：`xcode-select --install` |

### 1.3 原生文件夹读取模块（Windows，可选）

这个小型 C++ 模块可以让 Windows 上的扫描快好几倍。如果模块存在，Nuitka 会把它复制到编译结果中，所以要先构建：

```bash
pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

如果模块不存在，或不适用于这个 Python，最后一条命令会以错误结束。没有模块仍然可以编译，结果也相同，只是扫描较慢。用户不需要安装 Visual C++ 可再发行程序包。

## 2. 编译

`tools/build_nuitka.py` 会找到 PySide6，用第 3 节的选项运行 Nuitka，并显示完整命令。其他选项会直接传给 Nuitka，例如用 `--jobs=2` 减少使用的处理器核心。

### 2.1 程序文件夹（推荐）

```bash
python tools/build_nuitka.py
```

结果是 `build/standalone/start_file_tree.dist/` 文件夹，里面有 `FileTree.exe`（Linux 和 macOS 是 `FileTree`）。请把**整个文件夹**复制到其他电脑，再从里面启动程序。这种形式启动最快。

要把文件夹打包成 Windows 用的 ZIP，请指定版本：

```bash
python tools/package_standalone.py --version 0.1.0
```

这会生成 `FileTree-0.1.0-windows-standalone.zip`。要从同一个文件夹制作 MSI 安装程序，需要 .NET 8 SDK：

```bash
dotnet tool install wix --global --version 6.0.2
python tools/build_msi.py --version 0.1.0
python tools/prepare_packages.py --version 0.1.0
```

这会生成 `FileTree-0.1.0-windows-x64.msi`，以及内含 winget、Scoop 和 Chocolatey 草稿的 `package-drafts` 文件夹。工具会确认安装程序的内容和文件夹完全一致，不会安装或提交任何东西。

### 2.2 单个文件

```bash
python tools/build_nuitka.py --onefile
```

结果是 `build/onefile/FileTree.exe`（其他系统是 `build/onefile/FileTree`）。它比较容易传给别人，但每次启动都要先解压，所以打开会慢一点。

### 2.3 macOS 应用程序

```bash
python tools/build_nuitka.py --app
python tools/package_posix.py --platform macos --source build/app/start_file_tree.app --version 0.1.0
```

第一条命令生成 `build/app/start_file_tree.app`。第二条命令把它以 `FileTree.app` 的名称放进 ZIP，存到新的 `desktop-package` 文件夹，并确认内容没有遗漏。这个应用程序没有 Developer ID 签名，也未经公证，所以打开时 macOS 会显示警告。

### 2.4 Linux AppImage

```bash
python tools/build_nuitka.py --jobs=2
python tools/package_posix.py --platform linux --source build/standalone/start_file_tree.dist --version 0.1.0
```

如果你的 `.dist` 文件夹名称不同，请换成实际名称。AppImage 会写入新的 `desktop-package` 文件夹。打包支持 x86_64，不需要 FUSE。

## 3. 脚本使用的选项

| 选项 | 用途 |
|---|---|
| `--mode=standalone` / `--mode=onefile` / `--mode=app` | 文件夹、单个文件，或应用程序包（macOS） |
| `--enable-plugin=pyside6` | 复制窗口需要的 Qt 库和插件 |
| `--include-data-files=…/qtbase_*.qm` | Qt 本身的翻译。没有它们，“是／否／关闭”按钮会是英文 |
| `--windows-console-mode=disable` | 在 Windows 上不显示黑色的控制台窗口 |
| `--output-dir=build/…` | 所有结果都放在 Git 会忽略的 `build/`，每种形式各有自己的文件夹 |
| `--output-filename=FileTree` | 程序名称是 FileTree，而不是 start_file_tree |
| `--assume-yes-for-downloads` | 让 Nuitka 直接下载需要的辅助工具，不再询问 |
| `--windows-icon-from-ico` / `--linux-icon` / `--macos-app-icon` | FileTree 的图标，由脚本绘制。自行指定这个选项可以换成其他图标 |
| `--product-name`, `--file-description`, `--product-version`, `--file-version` | Windows 显示的程序名称和版本（仅 Windows） |
| `--macos-app-name`, `--macos-signed-app-name`, `--macos-app-version` | 应用程序包的名称、标识符和版本（仅限 `--app`） |
| `--user-package-configuration-file` | 加入原生文件夹读取模块需要的 `python3.dll`（仅 Windows） |

编译的程序是 `start_file_tree.py`，和 `python -m je_file_tree` 相同。

## 4. 检查编译结果

1. 从编译出的文件夹启动程序，并扫描一个文件夹。
2. 在**视图 → 语言**选择其他语言，开始把一个文件移到回收站，然后取消。“是／否”按钮也必须是该语言。
3. 打开**帮助 → 使用说明**。
4. 在 Windows 上，如果构建了第 1.3 节的模块，请确认编译出的文件夹中有 `je_file_tree\_native.pyd`。

## 5. 常见问题

| 看到的情况 | 解决方法 |
|---|---|
| “是／否／关闭”仍是英文 | 手动运行 Nuitka 时没有加入翻译文件。请用 `python tools/build_nuitka.py` 编译。 |
| Nuitka 找不到 C 编译器 | 安装第 1.2 节的编译器。 |
| 编译时其他程序变慢 | Nuitka 会使用所有处理器核心。请加上 `--jobs=2`。 |
| 第一次编译很久 | 这是正常的，之后的编译会重复使用大部分结果。 |
| 杀毒软件隔离新的 `.exe` | 没有签名的新程序有时会被误报。请允许编译文件夹，或为程序签名。 |
| 找不到 `patchelf`（Linux） | 运行 `sudo apt install patchelf`，再重新编译。 |

## 6. 正式发布版

把 pull request 合并到 `main` 后，GitHub Actions 会编译 Windows、Linux 和 macOS 的安装包，确认所有文件无误后才会公开。程序默认没有签名；启用方式请看 [Windows 签名](docs/windows-signing.md)（英文）。安装包的检查方式请看[设计笔记](docs/design-notes.md#building-and-releasing)（英文）。
