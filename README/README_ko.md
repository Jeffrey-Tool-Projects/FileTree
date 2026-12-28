# FileTree

**디스크 공간을 무엇이 차지하는지 빠르게 확인하세요.**

FileTree는 폴더나 드라이브 전체를 스캔해 모든 파일의 크기를 더하고, 큰 것부터 보여 줍니다.
결과를 파일 탐색기처럼 둘러보고 차트로도 확인하면서 무엇을 남길지 결정할 수 있습니다.
직접 요청하고 확인했을 때만 파일을 제거합니다.

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md) | [日本語](README_ja.md) | [한국어](README_ko.md)

[웹사이트](https://jeffrey-tool-projects.github.io/FileTree/ko/) | [사용 가이드](../docs/guide_ko.md) | [다운로드](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)

[![FileTree 동작 화면: 진행 중인 스캔, 스캔 개요, 트리맵, 정리 제안, 옮기기 전의 확인](../Description/Intro/preview_ko.webp)](../Description/Intro/FileTree_intro_ko.mp4)

[전체 소개 영상 보기](../Description/Intro/FileTree_intro_ko.mp4): 73초, 자막 있음, 소리 없음. GitHub에서는 내려받아 재생합니다(5 MB).

## 할 수 있는 일

- **공간을 어디에 쓰는지 확인**: 크기가 표시된 폴더 트리, 네 가지 차트, 가장 큰 파일 1,000개, 파일 형식과 경과 기간별 사용량.
- **이유를 알고 정리**: 제안마다 무엇인지, 얼마나 위험한지, 지우면 어떻게 되는지 알려 줍니다.
- **중복 파일 찾기**: 내용이 같은 파일은 물론, 비슷한 사진·동영상·오디오·문서를 나란히 비교합니다.
- **목표 용량 확보**: 필요한 공간을 입력하면 안전한 순서대로 단계를 보여 줍니다.
- **늘어난 폴더 확인**: 이전 스캔과 비교하거나, 폴더의 변화를 추적하거나, 폴더에 용량 한도를 정할 수 있습니다.
- **스캔 전체 검색**: 이름, 크기, 날짜, 형식으로 찾습니다. 예: `size:>1GB ext:mp4,mkv`. 찾은 파일 안의 텍스트도 검색할 수 있습니다.
- **드라이브와 앱 점검**: 디스크 상태, 드라이브가 가득 찰 시점, 설치된 앱, 삭제한 앱이 남긴 데이터.
- **파일 정리**: 이름 바꾸기, 이동, 복사, ZIP 보관. 실행하기 전에 모든 경로를 미리 볼 수 있습니다.
- **보고서 저장**: 창이나 명령줄에서 CSV, JSON, Excel, HTML, PDF, 그림으로 내보냅니다.

![트리맵: 파일마다 사각형 하나, 색은 파일 형식](../Description/Intro/images/ko/05-chart.png)

화면은 영어, 중국어 번체와 간체, 일본어, 한국어를 지원하며 밝은 테마, 어두운 테마, 고대비 테마가 있습니다.

## 설치

### Windows(Python 불필요)

1. [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)에서 `FileTree-<version>-windows-standalone.zip`을 다운로드합니다.
2. ZIP을 **전부 압축 해제**합니다.
3. 압축을 푼 폴더에서 `FileTree.exe`를 실행합니다. 나머지 파일도 같은 곳에 두세요.

MSI 설치 프로그램도 있으며, 모든 사용자의 시작 메뉴에 FileTree를 추가합니다.

### Linux와 macOS(Python 불필요)

- **Linux(x86_64)**: [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)에서 AppImage를 다운로드하고 실행 권한을 준 뒤 실행합니다.
- **macOS(Apple Silicon)**: ZIP을 다운로드해 `FileTree.app`의 압축을 풉니다. Developer ID 서명과 Apple 공증이 없어 macOS가 경고를 표시합니다.

### Python 사용

Windows, macOS, Linux에서 **Python 3.11 이상**이 필요합니다.

```bash
python -m pip install je_file_tree
je-file-tree
```

Windows에서는 `python` 대신 `py -3`를 쓸 수 있습니다. 소스에서 실행하는 방법은 [사용 가이드](../docs/guide_ko.md#설치와-업데이트)를, 독립 실행 프로그램을 만드는 방법은 [빌드 안내](../nuitka.ko.md)를 참고하세요.

## 시작하기

1. **스캔할 위치를 고릅니다.** 드라이브, "다운로드" 같은 빠른 액세스 카드, 또는 **폴더 선택**을 클릭합니다. 폴더를 창으로 끌어다 놓아도 됩니다.
2. **스캔 개요를 봅니다.** 막대 하나가 가장 큰 폴더들의 비율을 보여 줍니다. 아래 카드에서 정리할 수 있는 항목, 중복 파일, 큰 파일, 문제로 이동할 수 있습니다.
3. **자세히 살펴봅니다.** 왼쪽에 폴더 트리가 있고, 사이드바에 **폴더 내용**, **차트**, **검색**, **가장 큰 파일** 등의 페이지가 있습니다. 폴더를 두 번 클릭하면 열립니다.

스캔은 언제든 중지할 수 있습니다. FileTree는 읽은 결과를 유지하고 스캔을 불완전한 것으로 표시합니다. 읽을 수 없는 폴더가 있으면 **변경 사항**에서 해당 폴더와 상위 폴더의 불확실한 합계를 제외하고 다른 위치에서 확인할 수 있는 변경 사항을 보여 줍니다.

- **현재 스캔 비교.** **파일 → 저장된 스캔과 비교…** 를 선택하세요. **변경 사항**에서 **필터…**를 눌러 경로, 변경 유형 또는 최소 증감량으로 목록을 좁힐 수 있습니다. **비교 끝내기**를 누르면 비교를 시작한 페이지로 돌아갑니다. 보기 전환 버튼에서 **Tab**을 누르면 목록으로 이동합니다. **Ctrl+C**를 누르면 선택한 행과 폴더 이름 전체가 복사됩니다.
- **저장된 스캔 비교.** **Ctrl+K**를 눌러 ‘스캔 간 변경 사항’을 검색하고 **Enter**를 누르세요. **여러 컴퓨터 비교**에서 완전한 JSON 스캔 두 개를 추가한 후 **스캔 간 변경 사항…** 을 선택하세요. 개요에 스캔을 최대 16개까지 나란히 표시할 수 있습니다. 행 번호에 마우스 포인터를 올리면 전체 폴더 경로가 표시됩니다. 불러온 후에는 드라이브를 분리해도 깊이를 바꾸거나 정렬하고 **Ctrl+C**로 선택한 행을 복사할 수 있습니다. CSV와 HTML은 백그라운드에서 저장됩니다. 저장에 실패하면 오류 메시지를 복사하고 같은 표에서 다시 시도할 수 있습니다. CSV에는 정확한 바이트 수가 기록됩니다.
- **두 폴더 비교.** **파일 → 두 폴더 비교…** 에서 차이를 확인하세요. 파일 내용 확인을 중지해도 다시 확인하거나 목록을 내보낼 수 있습니다.

보고서, 검색 결과, 차트는 다른 이름으로 저장하세요. ‘창 → 알림 및 용량 보고서’에서 CSV를 내보낼 때도 같은 창의 모든 탭에서 비교 중인 원본을 보호합니다. 스캔 파일을 확인할 수 없으면 불러오기가 끝난 후 다시 시도하세요. 저장이 끝난 후 탭이나 대화 상자를 닫으세요. **F1**을 누르면 사용 방법을 볼 수 있습니다.

![스캔을 마친 FileTree: 사이드바의 페이지 목록, 그 옆의 폴더 트리, 가장 큰 폴더와 정리할 수 있는 항목을 보여 주는 스캔 개요](../docs/images/main_window_ko.png)

## 안전하게 공간 확보하기

1. **스마트 정리**에서 제안을 살펴보거나, **공간 확보**에서 필요한 용량을 입력합니다.
2. 지워도 되는 항목을 선택하고 검토 표를 확인합니다. 각 경로와 크기, 이유, 위험이 표시됩니다.
3. 확인하면 항목이 휴지통으로 이동합니다.

![검토 표: 경로마다 위험과 크기, 선택한 항목의 세부 정보](../Description/Intro/images/ko/10-review.png)

- **휴지통을 비운 뒤에야** 공간이 확보됩니다.
- **Delete**는 항상 먼저 묻습니다. 시스템 폴더와 프로그램 폴더는 두 번 묻고, Windows가 관리하는 파일은 거부합니다.
- Windows와 Linux에서는 복원할 수 있는 항목이면 이동한 뒤 30초 동안 **실행 취소**를 쓸 수 있습니다. 그 뒤에도 FileTree를 닫기 전까지 **편집 → 최근 작업…** 에서 되돌릴 수 있습니다.
- **Shift+Delete**는 휴지통을 거치지 않으며 되돌릴 수 없습니다. 매번 묻고, 승인한 항목만 제거하며, 스캔한 뒤 바뀐 항목은 남겨 둡니다.
- 정리 제안, 예약, 백그라운드 모니터링은 스스로 아무것도 제거하지 않습니다.

## 명령줄

`je-file-tree-cli`는 창 없이 스캔하며 읽기만 합니다. 내보내기, 비교, 보고는 할 수 있지만 이동하거나 삭제하지 않습니다.

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --kind growth --limit 20 --csv growth.csv
je-file-tree-cli compare old.json tree.json --min-change 10M --limit 20 --csv changes.csv
je-file-tree-cli scan D:\ --json top-level.json --max-depth 1
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
```

`compare`에 `--breakdown`을 추가하면 각 바이트를 한 번만 계산합니다. `--kind growth --path-contains Photos`는 경로에 Photos가 포함된 항목 중 용량이 늘어난 항목을 찾습니다. `--limit 20`은 증감 폭이 큰 순서대로 20개를 표시하고 `--csv changes.csv`는 조건에 맞는 항목을 모두 저장합니다.
`scan --compare`에서도 `compare`와 같은 조건으로 변경 사항을 필터링하고 `--csv`로 저장할 수 있습니다. `scan --compare old.json`으로 비교할 때는 `--json today.json`처럼 새 스캔을 다른 이름으로 저장하세요. 파일 이름이 겹치면 스캔 전 오류 메시지에 관련 옵션이 표시됩니다.
명령 뒤에 `--help`를 붙이면 옵션을 볼 수 있습니다. 출력 형식과 종료 코드는 [사용 가이드](../docs/guide_ko.md#명령줄)에서 설명합니다.
폴더를 지정해 창을 열려면 `je-file-tree D:\Projects`를 실행하세요.

## 키보드 단축키

| 키 | 동작 |
|---|---|
| Ctrl+O | 폴더 선택 |
| F5 | 다시 스캔 |
| Esc | 스캔 중지 |
| Ctrl+F | 검색 |
| Ctrl+K | 명령이나 페이지 찾기 |
| Ctrl+T / Ctrl+W | 스캔 탭 열기 / 닫기 |
| Backspace | 상위 폴더 열기 |
| Alt+Left / Alt+Right | 뒤로 / 앞으로 |
| Delete | 선택한 항목을 휴지통으로 이동 |
| Shift+Delete | 선택한 항목을 영구 삭제 |
| Ctrl+, | 설정 |
| F1 | 사용 방법 |
| Ctrl+Q | 종료 |

macOS에서는 Ctrl 대신 ⌘를 쓰고, 다시 스캔은 ⌘R입니다. 키는 **옵션 → 키보드 단축키…** 에서 바꿀 수 있습니다.

## 알아 두기

- **읽을 수 없는 폴더**는 별도 페이지에 표시되며 합계에 포함되지 않습니다. Windows에서 **관리자로 다시 시작**을 쓰면 더 많은 폴더를 읽을 수 있고 NTFS 드라이브도 더 빨리 스캔합니다.
- **링크**는 목록에 표시되지만 따라가지 않으므로 두 번 계산하지 않습니다.
- **크기**와 **디스크 사용량**은 다릅니다. 파일은 클러스터 단위로 공간을 쓰고, 압축된 파일은 더 적게 쓰며, 온라인 전용 파일은 공간을 쓰지 않습니다. FileTree는 온라인 파일을 다운로드하지 않습니다.
- **결과는 스캔한 시점의 상태입니다.** 요청하거나 **옵션 → 변경 사항 따라가기**를 켰을 때만 다시 스캔합니다. 폴더의 마지막 결과를 보관했다가 다시 열 때 바뀐 부분만 읽을 수도 있으며, 기본값은 꺼짐입니다.
- **데이터는 컴퓨터에만 남습니다.** 자동으로 연결하는 경우는 하루에 한 번 PyPI에서 새 버전을 확인할 때뿐이며 **옵션**에서 끌 수 있습니다.
- **문제가 생기면** **도움말 → 문제 보고서…**에서 FileTree가 남긴 기록을 볼 수 있습니다. 경로와 이름은 빠져 있고 자동으로 전송되지 않으며, 공유 여부는 직접 정합니다.

## FileTree와 다른 도구 비교

| 도구 | 주요 용도 |
|---|---|
| FileTree | 두 스캔 결과를 비교해 용량이 늘어난 폴더를 찾습니다. 확보할 공간(예 30 GB)을 지정하고 위험이 낮은 순서대로 정리 후보를 검토합니다. Windows에서는 Steam과 Epic 게임을 드라이브별로 볼 수 있습니다. |
| WizTree | NTFS 마스터 파일 테이블을 직접 읽어 큰 파일과 폴더를 찾습니다. |
| TreeSize Free | 폴더를 크기순으로 보고 PDF 보고서를 내보냅니다. 시점별 사용량을 비교하려면 Personal 이상이 필요합니다. |
| WinDirStat | 트리맵, 선버스트 차트, 플레임 그래프로 사용량을 살펴보고 파일 내용을 비교해 중복 파일을 찾습니다. |

## 더 알아보기

- [사용 가이드](../docs/guide_ko.md): 모든 페이지와 도구, 설정을 차례로 설명합니다.
- [빌드 안내](../nuitka.ko.md): 독립 실행 프로그램을 만듭니다.
- [코어 API](../docs/core-api.md)와 [아키텍처](../architecture.md)(영어): Python에서 FileTree를 쓰거나 개발에 참여할 때 참고하세요.
- [업데이트 기록](../docs/updates/README.md): 바뀐 내용과 검증 방법.

## 보안과 라이선스

취약점은 [SECURITY.md](../SECURITY.md)에 따라 비공개로 알려 주세요. FileTree는 [MIT 라이선스](../LICENSE)로 배포됩니다.
