# Building FileTree with Nuitka

[English](nuitka.md) | [繁體中文](nuitka.zh-TW.md) | [简体中文](nuitka.zh-CN.md) | [日本語](nuitka.ja.md) | [한국어](nuitka.ko.md)

[Nuitka](https://nuitka.net/) turns FileTree into a native program that runs on computers without Python. It translates the Python code to C and compiles it. The program starts quickly; the price is a longer build.

> Nuitka builds for the system it runs on. Build on Windows for Windows, on macOS for macOS and on Linux for Linux.

If you only want to use FileTree, download a finished build from the [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) page instead.

## 1. Prepare

### 1.1 Python packages (every system)

Run everything from the repository root. Use a virtual environment, so the build contains only what FileTree needs:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install nuitka ordered-set zstandard
```

On macOS and Linux activate it with `source .venv/bin/activate` instead. `requirements.txt` also brings the packages for Excel reports, archive previews and photo comparison; Nuitka includes them by itself. `unrar`, `bsdtar` and FFmpeg are not included.

### 1.2 A C compiler

| System | What to install |
|---|---|
| Windows | Visual Studio Build Tools with the "Desktop development with C++" workload. Without it, Nuitka downloads MinGW64 on the first build. |
| Linux | `build-essential` and `patchelf` (Debian / Ubuntu: `sudo apt install build-essential patchelf`) |
| macOS | The Command Line Tools: `xcode-select --install` |

### 1.3 The native folder reader (Windows, optional)

A small C++ module makes scans on Windows several times faster. Nuitka copies it into the build if it exists, so build it first:

```bash
pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

The last command stops with an error if the module is missing or does not fit this Python. Without the module the build still works and gives the same results, only more slowly. Users do not need the Visual C++ redistributable.

## 2. Build

`tools/build_nuitka.py` finds PySide6, runs Nuitka with the options in section 3 and prints the full command. Other options are passed on to Nuitka, for example `--jobs=2` to use fewer processor cores.

### 2.1 A program folder (recommended)

```bash
python tools/build_nuitka.py
```

The result is `build/standalone/start_file_tree.dist/`, with `FileTree.exe` inside (`FileTree` on Linux and macOS). Copy the **whole folder** to another computer and start the program from it. This form starts the fastest.

To pack the folder into a ZIP for Windows, give the version:

```bash
python tools/package_standalone.py --version 0.1.0
```

This writes `FileTree-0.1.0-windows-standalone.zip`. For an MSI installer from the same folder, you need the .NET 8 SDK:

```bash
dotnet tool install wix --global --version 6.0.2
python tools/build_msi.py --version 0.1.0
python tools/prepare_packages.py --version 0.1.0
```

This writes `FileTree-0.1.0-windows-x64.msi` and a `package-drafts` folder with drafts for winget, Scoop and Chocolatey. The tools check that the installer holds exactly the files of the folder. Nothing is installed or submitted.

### 2.2 A single file

```bash
python tools/build_nuitka.py --onefile
```

The result is `build/onefile/FileTree.exe` (`build/onefile/FileTree` elsewhere). It is easier to pass on, but it unpacks itself at every start and so opens a little more slowly.

### 2.3 A macOS app bundle

```bash
python tools/build_nuitka.py --app
python tools/package_posix.py --platform macos --source build/app/start_file_tree.app --version 0.1.0
```

The first command writes `build/app/start_file_tree.app`. The second puts it into a ZIP as `FileTree.app`, in a new `desktop-package` folder, and checks that nothing was lost. The bundle has no Developer ID signature and is not notarized, so macOS warns when it is opened.

### 2.4 A Linux AppImage

```bash
python tools/build_nuitka.py --jobs=2
python tools/package_posix.py --platform linux --source build/standalone/start_file_tree.dist --version 0.1.0
```

If your `.dist` folder has another name, use that name. The AppImage is written to a new `desktop-package` folder. Packaging works on x86_64 and does not need FUSE.

## 3. What the script runs

| Option | Why |
|---|---|
| `--mode=standalone` / `--mode=onefile` / `--mode=app` | A folder, one file, or an app bundle (macOS) |
| `--enable-plugin=pyside6` | Copies the Qt libraries and plugins the window needs |
| `--include-data-files=…/qtbase_*.qm` | Qt's own translations. Without them the Yes / No / Close buttons stay in English |
| `--windows-console-mode=disable` | No black console window next to FileTree on Windows |
| `--output-dir=build/…` | Everything goes into `build/`, which Git ignores. Each form has its own folder |
| `--output-filename=FileTree` | The program is called FileTree instead of start_file_tree |
| `--assume-yes-for-downloads` | Lets Nuitka fetch the helper tools it needs without asking |
| `--windows-icon-from-ico` / `--linux-icon` / `--macos-app-icon` | FileTree's icon, drawn by the script. Pass the option yourself to use another icon |
| `--product-name`, `--file-description`, `--product-version`, `--file-version` | The name and version Windows shows for the program (Windows only) |
| `--macos-app-name`, `--macos-signed-app-name`, `--macos-app-version` | The name, identity and version of the app bundle (with `--app` only) |
| `--user-package-configuration-file` | Adds `python3.dll`, which the native folder reader needs (Windows only) |

The program that gets compiled is `start_file_tree.py`, the same as `python -m je_file_tree`.

## 4. Check the build

1. Start the program from the build folder and scan a folder.
2. Choose another language in **View → Language**, start moving a file to the Recycle Bin, and cancel. The Yes / No buttons must be in that language too.
3. Open **Help → How to use**.
4. On Windows, if you built the module in section 1.3, check that `je_file_tree\_native.pyd` is in the build folder.

## 5. Problems

| What you see | What to do |
|---|---|
| Yes / No / Close stay in English | Nuitka was run by hand without the translation files. Build with `python tools/build_nuitka.py`. |
| Nuitka finds no C compiler | Install the compiler from section 1.2. |
| Other programs become slow while it builds | Nuitka uses every processor core. Add `--jobs=2`. |
| The first build takes a long time | This is normal. Later builds reuse much of the work. |
| An antivirus program quarantines the new `.exe` | New programs without a signature are sometimes flagged. Allow the build folder, or sign the program. |
| `patchelf` not found (Linux) | Run `sudo apt install patchelf` and build again. |

## 6. Official releases

Merging a pull request into `main` builds the Windows, Linux and macOS packages on GitHub Actions and publishes them only after every file has been checked. The programs are not signed by default; see [Windows signing](docs/windows-signing.md) for how to turn that on. How the packages are checked is described in the [design notes](docs/design-notes.md#building-and-releasing).
