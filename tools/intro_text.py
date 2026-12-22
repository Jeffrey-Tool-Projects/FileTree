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
        "title": ("FileTree", "Find out what's filling up your disk"),
        "home": ("Pick a folder or a whole drive", "Scanning only reads. It changes nothing."),
        "scan": ("Watch every file add up", "The biggest folders rise to the top while it reads."),
        "overview": ("See where the space went", "The wider the block, the more space that folder takes."),
        "contents": ("Open a folder to look inside", "Browse with sizes, the way you would in File Explorer."),
        "chart": ("Every rectangle is a file", "Bigger means more space. Colours show the kind of file."),
        "largest": ("The largest files in one list", "A note beside each one says whether it can go."),
        "search": ("Find files by name", "Add a size, a date or a type to narrow it down."),
        "duplicates": ("Find copies of the same file", "Contents are compared, not just the names."),
        "cleanup": ("See what can go, and why", "Temporary files, caches and old installers, each with its reason."),
        "question": ("You always decide",
                     "Nothing moves until you say yes, and you can still get it back from the Recycle Bin."),
        "looks": ("Light, dark, and in your language", LANGUAGE_NAMES),
        "end": ("FileTree", "Free and open source, for Windows, macOS and Linux"),
    },
    "zh-TW": {
        "title": ("FileTree", "看看磁碟空間都用到哪裡去了"),
        "home": ("選一個資料夾，或整顆磁碟", "掃描只會讀取，不會更動任何檔案。"),
        "scan": ("邊掃描，邊看大小累加", "讀取時，最大的資料夾會自動排到最上面。"),
        "overview": ("一眼看出空間去了哪裡", "色塊越寬，代表那個資料夾占用越多。"),
        "contents": ("打開資料夾，看看裡面有什麼", "像檔案總管一樣瀏覽，每一項都標出大小。"),
        "chart": ("每個方塊都是一個檔案", "方塊越大越占空間，顏色代表檔案類型。"),
        "largest": ("最大的檔案，一張清單看完", "每個檔案旁邊都註明能不能刪。"),
        "search": ("用名稱找檔案", "還能加上大小、日期或類型，縮小範圍。"),
        "duplicates": ("找出重複的檔案", "比對的是檔案內容，不只看名稱。"),
        "cleanup": ("哪些可以清理，理由也告訴您", "暫存檔、快取、舊的安裝程式，每一項都附上原因。"),
        "question": ("要不要移走，由您決定", "您同意之前什麼都不會動，移走後也能從資源回收筒還原。"),
        "looks": ("淺色、深色，用您熟悉的語言", LANGUAGE_NAMES),
        "end": ("FileTree", "免費、開放原始碼，支援 Windows、macOS 和 Linux"),
    },
    "zh-CN": {
        "title": ("FileTree", "看看磁盘空间都用到哪里去了"),
        "home": ("选一个文件夹，或整个磁盘", "扫描只会读取，不会改动任何文件。"),
        "scan": ("边扫描，边看大小累加", "读取时，最大的文件夹会自动排到最上面。"),
        "overview": ("一眼看出空间去了哪里", "色块越宽，代表那个文件夹占用越多。"),
        "contents": ("打开文件夹，看看里面有什么", "像文件资源管理器一样浏览，每一项都标出大小。"),
        "chart": ("每个方块都是一个文件", "方块越大越占空间，颜色代表文件类型。"),
        "largest": ("最大的文件，一张列表看完", "每个文件旁边都注明能不能删。"),
        "search": ("用名称找文件", "还能加上大小、日期或类型，缩小范围。"),
        "duplicates": ("找出重复的文件", "比对的是文件内容，不只看名称。"),
        "cleanup": ("哪些可以清理，理由也告诉您", "临时文件、缓存、旧的安装程序，每一项都附上原因。"),
        "question": ("要不要移走，由您决定", "您同意之前什么都不会动，移走后也能从回收站还原。"),
        "looks": ("浅色、深色，用您熟悉的语言", LANGUAGE_NAMES),
        "end": ("FileTree", "免费、开源，支持 Windows、macOS 和 Linux"),
    },
    "ja": {
        "title": ("FileTree", "ディスクの空き容量がどこへ消えたのか、見つけよう"),
        "home": ("フォルダーかドライブを選ぶ", "スキャンは読み取るだけ。ファイルは変更しません。"),
        "scan": ("サイズが積み上がる様子が見える", "読み取り中も、大きいフォルダーから順に並びます。"),
        "overview": ("容量の行き先がひと目でわかる", "ブロックの幅が広いほど、多くの容量を使っています。"),
        "contents": ("フォルダーを開いて中を見る", "エクスプローラーのように、サイズ付きでたどれます。"),
        "chart": ("四角の一つ一つがファイル", "大きいほど容量を使い、色は種類を表します。"),
        "largest": ("大きいファイルを一覧で", "削除してよいかどうかの目安も並びます。"),
        "search": ("名前でファイルを探す", "サイズ、日付、種類を加えて絞り込めます。"),
        "duplicates": ("同じファイルのコピーを見つける", "名前だけでなく、中身を比べます。"),
        "cleanup": ("消せるものと、その理由がわかる",
                    "一時ファイル、キャッシュ、古いインストーラーに、それぞれ理由が付きます。"),
        "question": ("決めるのは、いつもあなた", "同意するまで何も移動しません。移動後も、ごみ箱から元に戻せます。"),
        "looks": ("ライトもダークも、使い慣れた言語で", LANGUAGE_NAMES),
        "end": ("FileTree", "無料のオープンソース。Windows、macOS、Linux に対応"),
    },
    "ko": {
        "title": ("FileTree", "디스크 공간이 어디에 쓰였는지 찾아보세요"),
        "home": ("폴더나 드라이브를 고르세요", "스캔은 읽기만 합니다. 파일은 바뀌지 않습니다."),
        "scan": ("파일 크기가 쌓이는 모습을 바로 확인", "읽는 동안에도 큰 폴더가 맨 위로 올라옵니다."),
        "overview": ("공간이 어디로 갔는지 한눈에", "블록이 넓을수록 그 폴더가 공간을 많이 차지합니다."),
        "contents": ("폴더를 열어 안을 살펴보세요", "파일 탐색기처럼 둘러보며 크기를 함께 봅니다."),
        "chart": ("사각형 하나가 파일 하나", "클수록 공간을 많이 쓰고, 색은 파일 종류입니다."),
        "largest": ("가장 큰 파일을 한 목록에서", "지워도 되는지 파일마다 알려 줍니다."),
        "search": ("이름으로 파일 찾기", "크기, 날짜, 종류를 더해 범위를 좁힐 수 있습니다."),
        "duplicates": ("똑같은 파일을 찾아냅니다", "이름만이 아니라 내용을 비교합니다."),
        "cleanup": ("무엇을 왜 지울 수 있는지", "임시 파일, 캐시, 오래된 설치 파일마다 이유를 알려 줍니다."),
        "question": ("결정은 언제나 여러분이",
                     "동의하기 전에는 아무것도 옮기지 않으며, 휴지통에서 되돌릴 수 있습니다."),
        "looks": ("밝은 화면도 어두운 화면도, 익숙한 언어로", LANGUAGE_NAMES),
        "end": ("FileTree", "무료 오픈 소스. Windows, macOS, Linux 지원"),
    },
}
