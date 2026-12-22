# Nuitka로 FileTree 빌드하기

[English](nuitka.md) | [繁體中文](nuitka.zh-TW.md) | [简体中文](nuitka.zh-CN.md) | [日本語](nuitka.ja.md) | [한국어](nuitka.ko.md)

[Nuitka](https://nuitka.net/)를 쓰면 Python이 없는 컴퓨터에서도 실행되는 네이티브 프로그램으로 FileTree를 빌드할 수 있습니다. Python 코드를 C로 바꾸어 컴파일하므로 프로그램은 빨리 시작되지만, 빌드에는 시간이 더 걸립니다.

> Nuitka는 실행 중인 시스템용 프로그램만 만듭니다. Windows용은 Windows에서, macOS용은 macOS에서, Linux용은 Linux에서 빌드하세요.

FileTree를 사용하기만 하려면 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 페이지에서 완성된 빌드를 받으세요.

## 1. 준비

### 1.1 Python 패키지(모든 시스템)

모든 명령은 저장소의 최상위 폴더에서 실행합니다. FileTree에 필요한 것만 빌드에 들어가도록 가상 환경을 사용하세요.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install nuitka ordered-set zstandard
```

macOS와 Linux에서는 대신 `source .venv/bin/activate`로 활성화합니다. `requirements.txt`는 Excel 보고서, 압축 파일 미리 보기, 사진 비교에 필요한 패키지도 설치하며, Nuitka가 자동으로 포함합니다. `unrar`, `bsdtar`, FFmpeg는 포함되지 않습니다.

### 1.2 C 컴파일러

| 시스템 | 설치할 항목 |
|---|---|
| Windows | Visual Studio Build Tools의 "C++를 사용한 데스크톱 개발" 워크로드. 없으면 Nuitka가 첫 빌드 때 MinGW64를 다운로드합니다. |
| Linux | `build-essential`과 `patchelf`(Debian / Ubuntu: `sudo apt install build-essential patchelf`) |
| macOS | 명령줄 도구: `xcode-select --install` |

### 1.3 네이티브 폴더 읽기 모듈(Windows, 선택 사항)

작은 C++ 모듈이 Windows에서 스캔을 몇 배 빠르게 해 줍니다. 모듈이 있으면 Nuitka가 빌드에 복사하므로 먼저 만들어 두세요.

```bash
pip install setuptools
python setup.py build_ext --inplace
python -m tools.require_native_reader
```

모듈이 없거나 이 Python과 맞지 않으면 마지막 명령이 오류로 끝납니다. 모듈이 없어도 빌드할 수 있고 결과도 같지만 스캔이 느립니다. 사용자가 Visual C++ 재배포 가능 패키지를 설치할 필요는 없습니다.

## 2. 빌드

`tools/build_nuitka.py`는 PySide6의 위치를 찾고, 3절의 옵션으로 Nuitka를 실행하며, 전체 명령을 표시합니다. 다른 옵션은 그대로 Nuitka에 전달됩니다. 예를 들어 `--jobs=2`는 프로세서 코어를 적게 씁니다.

### 2.1 프로그램 폴더(권장)

```bash
python tools/build_nuitka.py
```

결과는 `build/standalone/start_file_tree.dist/` 폴더이며 안에 `FileTree.exe`(Linux와 macOS에서는 `FileTree`)가 있습니다. **폴더 전체**를 다른 컴퓨터로 복사하고 그 안에서 프로그램을 시작하세요. 이 형식이 가장 빨리 시작됩니다.

폴더를 Windows용 ZIP으로 묶으려면 버전을 지정합니다.

```bash
python tools/package_standalone.py --version 0.1.0
```

`FileTree-0.1.0-windows-standalone.zip`이 만들어집니다. 같은 폴더로 MSI 설치 프로그램을 만들려면 .NET 8 SDK가 필요합니다.

```bash
dotnet tool install wix --global --version 6.0.2
python tools/build_msi.py --version 0.1.0
python tools/prepare_packages.py --version 0.1.0
```

`FileTree-0.1.0-windows-x64.msi`와, winget, Scoop, Chocolatey용 초안이 든 `package-drafts` 폴더가 만들어집니다. 도구는 설치 프로그램의 내용이 폴더와 정확히 같은지 확인합니다. 설치하거나 제출하지는 않습니다.

### 2.2 단일 파일

```bash
python tools/build_nuitka.py --onefile
```

결과는 `build/onefile/FileTree.exe`(다른 시스템에서는 `build/onefile/FileTree`)입니다. 전달하기는 쉽지만 시작할 때마다 압축을 풀기 때문에 조금 늦게 열립니다.

### 2.3 macOS 앱

```bash
python tools/build_nuitka.py --app
python tools/package_posix.py --platform macos --source build/app/start_file_tree.app --version 0.1.0
```

첫 번째 명령은 `build/app/start_file_tree.app`을 만듭니다. 두 번째 명령은 이를 `FileTree.app`으로 ZIP에 넣어 새 `desktop-package` 폴더에 저장하고, 빠진 것이 없는지 확인합니다. Developer ID 서명과 공증이 없어 열 때 macOS가 경고를 표시합니다.

### 2.4 Linux AppImage

```bash
python tools/build_nuitka.py --jobs=2
python tools/package_posix.py --platform linux --source build/standalone/start_file_tree.dist --version 0.1.0
```

`.dist` 폴더의 이름이 다르면 실제 이름으로 바꾸세요. AppImage는 새 `desktop-package` 폴더에 저장됩니다. x86_64에서 동작하며 FUSE는 필요 없습니다.

## 3. 스크립트가 쓰는 옵션

| 옵션 | 용도 |
|---|---|
| `--mode=standalone` / `--mode=onefile` / `--mode=app` | 폴더, 단일 파일 또는 앱 번들(macOS) |
| `--enable-plugin=pyside6` | 창에 필요한 Qt 라이브러리와 플러그인을 복사 |
| `--include-data-files=…/qtbase_*.qm` | Qt 자체의 번역. 없으면 예 / 아니요 / 닫기 버튼이 영어로 나옴 |
| `--windows-console-mode=disable` | Windows에서 검은 콘솔 창을 띄우지 않음 |
| `--output-dir=build/…` | 모든 결과를 `build/`에 저장. Git은 무시하며, 형식마다 폴더가 따로 있음 |
| `--output-filename=FileTree` | 프로그램 이름을 start_file_tree가 아닌 FileTree로 지정 |
| `--assume-yes-for-downloads` | Nuitka가 필요한 보조 도구를 묻지 않고 다운로드 |
| `--windows-icon-from-ico` / `--linux-icon` / `--macos-app-icon` | 스크립트가 그린 FileTree 아이콘. 직접 지정하면 다른 아이콘을 쓸 수 있음 |
| `--product-name`, `--file-description`, `--product-version`, `--file-version` | Windows가 표시하는 프로그램 이름과 버전(Windows만) |
| `--macos-app-name`, `--macos-signed-app-name`, `--macos-app-version` | 앱 번들의 이름, 식별자, 버전(`--app`만) |
| `--user-package-configuration-file` | 네이티브 읽기 모듈에 필요한 `python3.dll`을 추가(Windows만) |

컴파일하는 프로그램은 `start_file_tree.py`이며 `python -m je_file_tree`와 같습니다.

## 4. 빌드 확인

1. 빌드한 폴더에서 프로그램을 시작하고 폴더를 스캔합니다.
2. **보기 → 언어**에서 다른 언어를 고르고, 파일을 휴지통으로 옮기기 시작한 뒤 취소합니다. 예 / 아니요 버튼도 그 언어로 나와야 합니다.
3. **도움말 → 사용 방법**을 엽니다.
4. Windows에서 1.3절의 모듈을 만들었다면, 빌드한 폴더에 `je_file_tree\_native.pyd`가 있는지 확인합니다.

## 5. 문제 해결

| 증상 | 해결 방법 |
|---|---|
| 예 / 아니요 / 닫기가 영어로 나옴 | 번역 파일 없이 Nuitka를 직접 실행했습니다. `python tools/build_nuitka.py`로 빌드하세요. |
| C 컴파일러를 찾지 못함 | 1.2절의 컴파일러를 설치하세요. |
| 빌드하는 동안 다른 프로그램이 느려짐 | Nuitka는 모든 프로세서 코어를 씁니다. `--jobs=2`를 추가하세요. |
| 첫 빌드가 오래 걸림 | 정상입니다. 다음부터는 결과를 대부분 다시 씁니다. |
| 백신이 새 `.exe`를 격리함 | 서명이 없는 새 프로그램은 잘못 탐지되기도 합니다. 빌드 폴더를 허용하거나 프로그램에 서명하세요. |
| `patchelf`를 찾을 수 없음(Linux) | `sudo apt install patchelf`를 실행하고 다시 빌드하세요. |

## 6. 정식 릴리스

pull request를 `main`에 병합하면 GitHub Actions가 Windows, Linux, macOS 패키지를 빌드하고, 모든 파일을 확인한 뒤에 공개합니다. 기본적으로 프로그램에는 서명하지 않습니다. 켜는 방법은 [Windows 서명](docs/windows-signing.md)(영어)을 참고하세요. 패키지를 확인하는 방법은 [설계 노트](docs/design-notes.md#building-and-releasing)(영어)에 있습니다.
