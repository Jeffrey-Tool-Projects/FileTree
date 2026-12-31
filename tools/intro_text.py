"""The words of the introduction video, in the five languages of the window.

Each chapter has one headline and one line that adds a single fact. Both are drawn into the picture, so
the video needs no sound. ``test/test_intro_media.py`` keeps the languages complete.
"""

from __future__ import annotations

ADDRESS = "github.com/Jeffrey-Tool-Projects/FileTree"
# Written the way each language writes itself; the same in every video.
LANGUAGE_NAMES = "English   繁體中文   简体中文   日本語   한국어"

CHAPTERS = ("home", "scan", "overview", "contents", "chart", "largest", "search", "duplicates", "cleanup",
            "question", "looks")

TEXTS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "title": ("FileTree", "Disk space analysis for engineers"),
        "home": ("Scan your development machine",
                  "Choose a project folder or a drive. Scans leave your files intact."),
        "scan": ("Watch every file add up", "The biggest folders rise to the top while it reads."),
        "overview": ("Check the biggest folders first",
                      "Compare test recordings, tools and project files by size."),
        "contents": ("Inspect your test recordings",
                      "Open Videos, then CI runs to see each recording and its size."),
        "chart": ("Every rectangle is a file", "Bigger means more space. Colours show the kind of file."),
        "largest": ("The largest files in one list", "A note beside each one says whether it can go."),
        "search": ("Find files by name", "Search for build, then narrow the results by size, date or type."),
        "duplicates": ("Are the recordings identical?", "Compare contents before deciding which copy to keep."),
        "cleanup": ("Review the cleanup suggestions",
                     "Check the reasons for removing caches, temporary files and crash dumps."),
        "question": ("Check the paths before confirming", "You choose which files move to the Recycle Bin."),
        "looks": ("Light, dark, and in your language", LANGUAGE_NAMES),
        "end": ("FileTree", "Free and open source, for Windows, macOS and Linux"),
    },
    "zh-TW": {
        "title": ("FileTree", "工程師的磁碟空間分析工具"),
        "home": ("掃描開發機的磁碟或專案目錄", "掃描只會讀取，不會更動程式碼或建置檔。"),
        "scan": ("邊掃描，邊看大小累加", "讀取時，最大的資料夾會自動排到最上面。"),
        "overview": ("先看哪些目錄占用最多空間", "比較測試錄影、開發工具和專案檔案的用量。"),
        "contents": ("檢查每次測試留下的錄影", "在 Videos 裡打開 CI runs，逐一查看錄影大小。"),
        "chart": ("每個方塊都是一個檔案", "方塊越大越占空間，顏色代表檔案類型。"),
        "largest": ("最大的檔案，一張清單看完", "先看路徑與刪除建議，再決定要保留哪一份。"),
        "search": ("用檔名追查建置相關檔案", "輸入 build，再依大小、日期或類型縮小範圍。"),
        "duplicates": ("兩段測試錄影一樣嗎？", "比對檔案內容，再決定要保留哪些副本。"),
        "cleanup": ("檢查開發機的清理建議", "逐項查看快取、暫存檔和當機傾印的建議理由。"),
        "question": ("核對路徑，再確認移動", "只有你確認的項目才會移到資源回收筒。"),
        "looks": ("淺色、深色，用您熟悉的語言", LANGUAGE_NAMES),
        "end": ("FileTree", "免費、開放原始碼，支援 Windows、macOS 和 Linux"),
    },
    "zh-CN": {
        "title": ("FileTree", "工程师的磁盘空间分析工具"),
        "home": ("扫描开发机的磁盘或项目目录", "扫描只会读取，不会更改代码或构建文件。"),
        "scan": ("边扫描，边看大小累加", "读取时，最大的文件夹会自动排到最上面。"),
        "overview": ("先看哪些目录占用空间最多", "比较测试录像、开发工具和项目文件的空间占用。"),
        "contents": ("检查每次测试留下的录像", "在 Videos 下打开 CI runs，逐一查看录像大小。"),
        "chart": ("每个方块都是一个文件", "方块越大越占空间，颜色代表文件类型。"),
        "largest": ("最大的文件，一张列表看完", "每个文件旁边都注明能不能删。"),
        "search": ("按文件名查找构建相关文件", "输入 build，再按大小、日期或类型缩小范围。"),
        "duplicates": ("两段测试录像相同吗？", "比较文件内容，再决定保留哪些副本。"),
        "cleanup": ("检查开发机的清理建议", "逐项查看缓存、临时文件和崩溃转储的清理理由。"),
        "question": ("核对路径，再确认移动", "只有你确认的项目才会移到回收站。"),
        "looks": ("浅色、深色，用您熟悉的语言", LANGUAGE_NAMES),
        "end": ("FileTree", "免费、开源，支持 Windows、macOS 和 Linux"),
    },
    "ja": {
        "title": ("FileTree", "エンジニアのためのディスク使用量分析ツール"),
        "home": ("開発用 PC をスキャン", "プロジェクトやドライブを選びます。ファイルは変更されません。"),
        "scan": ("サイズが積み上がる様子が見える", "読み取り中も、大きいフォルダーから順に並びます。"),
        "overview": ("使用量の多いフォルダーを確認", "テスト動画や開発ツール、プロジェクトの容量を比べます。"),
        "contents": ("テストの録画を確認", "Videos の CI runs を開くと、録画ごとのサイズがわかります。"),
        "chart": ("四角の一つ一つがファイル", "大きいほど容量を使い、色は種類を表します。"),
        "largest": ("大きいファイルを一覧で", "削除してよいかどうかの目安も並びます。"),
        "search": ("名前でビルド関連のファイルを検索", "build と入力し、サイズや日付、種類で絞り込みます。"),
        "duplicates": ("同じテストの録画が複数ある？", "内容を比較し、どのコピーを残すか決めます。"),
        "cleanup": ("開発用 PC の整理候補を確認",
                    "キャッシュや一時ファイル、クラッシュダンプが候補になった理由を確認します。"),
        "question": ("移動の前にパスを確認", "承認したファイルだけがごみ箱に移動します。"),
        "looks": ("ライトもダークも、使い慣れた言語で", LANGUAGE_NAMES),
        "end": ("FileTree", "無料のオープンソース。Windows、macOS、Linux に対応"),
    },
    "ko": {
        "title": ("FileTree", "엔지니어를 위한 디스크 사용량 분석 도구"),
        "home": ("개발용 PC 스캔", "프로젝트 폴더나 드라이브를 선택하세요. 파일은 변경되지 않습니다."),
        "scan": ("파일 크기가 쌓이는 모습을 바로 확인", "읽는 동안에도 큰 폴더가 맨 위로 올라옵니다."),
        "overview": ("용량이 큰 폴더부터 확인", "테스트 녹화본과 개발 도구, 프로젝트 파일의 용량을 비교하세요."),
        "contents": ("테스트 녹화본 살펴보기", "Videos에서 CI runs를 열어 녹화본별 크기를 확인하세요."),
        "chart": ("사각형 하나가 파일 하나", "클수록 공간을 많이 쓰고, 색은 파일 종류입니다."),
        "largest": ("가장 큰 파일을 한 목록에서", "지워도 되는지 파일마다 알려 줍니다."),
        "search": ("파일 이름으로 빌드 관련 파일 찾기", "build를 입력하고 크기, 날짜, 유형으로 결과를 좁히세요."),
        "duplicates": ("두 테스트 녹화본이 같을까요?", "내용을 비교한 뒤 어떤 사본을 남길지 결정하세요."),
        "cleanup": ("개발용 PC의 정리 제안 검토", "캐시, 임시 파일, 크래시 덤프가 제안된 이유를 확인하세요."),
        "question": ("이동 전에 경로 확인", "승인한 항목만 휴지통으로 이동합니다."),
        "looks": ("밝은 화면도 어두운 화면도, 익숙한 언어로", LANGUAGE_NAMES),
        "end": ("FileTree", "무료 오픈 소스. Windows, macOS, Linux 지원"),
    },
}
