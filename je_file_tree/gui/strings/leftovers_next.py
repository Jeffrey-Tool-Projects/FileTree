"""Possible leftovers of uninstalled programs, on the Programs tab."""

_LABELS = {
    "action_leftovers": ("Leftovers of removed programs", "已移除程式的殘留資料", "已卸载程序的残留数据",
                         "削除したプログラムの残留データ", "삭제한 프로그램의 남은 데이터"),
    "action_leftovers_tip": (
        "Folders in AppData, ProgramData and Program Files that no installed program seems to use",
        "列出 AppData、ProgramData 與 Program Files 中似乎沒有已安裝程式使用的資料夾",
        "列出 AppData、ProgramData 和 Program Files 中似乎没有已安装程序使用的文件夹",
        "AppData、ProgramData、Program Files で、インストール済みのどのプログラムも使っていないと思われるフォルダー",
        "AppData, ProgramData, Program Files에서 설치된 프로그램이 사용하지 않는 것으로 보이는 폴더",
    ),
    "programs_page_installed": ("Installed", "已安裝", "已安装", "インストール済み", "설치됨"),
    "programs_page_leftovers": ("Possible leftovers", "可能的殘留資料", "可能的残留数据", "残留データの候補",
                                "남은 데이터 후보"),
    "leftover_folder": ("Folder", "資料夾", "文件夹", "フォルダー", "폴더"),
    "leftover_place": ("Found in", "所在位置", "所在位置", "場所", "위치"),
    "leftover_newest": ("Last change inside", "內容最後變更", "内容最后更改", "中身の最終変更", "내부 마지막 변경"),
    "leftover_contents": ("Holds", "包含", "包含", "内容", "포함 항목"),
    "leftover_path": ("Path", "路徑", "路径", "パス", "경로"),
    "leftover_saves": ("Saved games", "遊戲存檔", "游戏存档", "セーブデータ", "게임 저장 파일"),
    "leftover_programs": ("Program files", "程式檔案", "程序文件", "プログラムファイル", "프로그램 파일"),
    "leftover_data": ("Settings and data", "設定與資料", "设置与数据", "設定とデータ", "설정 및 데이터"),
    "leftover_trash": ("Move to Recycle Bin…", "移至資源回收筒…", "移到回收站…", "ごみ箱に移動…",
                       "휴지통으로 이동…"),
    "leftover_summary": (
        "{count} folders that no installed program seems to use, {size} in all (showing {shown}).",
        "共 {count} 個資料夾似乎沒有已安裝的程式在使用，合計 {size}（顯示 {shown} 個）。",
        "共 {count} 个文件夹似乎没有已安装的程序在使用，合计 {size}（显示 {shown} 个）。",
        "インストール済みのどのプログラムも使っていないと思われるフォルダーが {count} 個、"
        "合計 {size} あります（{shown} 個を表示）。",
        "설치된 프로그램이 사용하지 않는 것으로 보이는 폴더 {count}개, 총 {size}({shown}개 표시).",
    ),
    "leftover_none": (
        "No possible leftovers in this scan.",
        "這次掃描沒有找到可能的殘留資料。",
        "本次扫描没有找到可能的残留数据。",
        "このスキャンでは残留データの候補は見つかりませんでした。",
        "이번 검사에서 남은 데이터 후보를 찾지 못했습니다.",
    ),
    "leftover_unavailable": (
        "Leftovers can be looked for only on Windows, with its list of installed programs, after a scan that finished.",
        "只有在 Windows 上、能讀取已安裝程式清單，且掃描完整結束時，才能尋找殘留資料。",
        "只有在 Windows 上、能读取已安装程序列表，且扫描完整结束时，才能查找残留数据。",
        "残留データは、Windows でインストール済みプログラムの一覧を読み取れ、"
        "スキャンが最後まで完了したときにだけ探せます。",
        "남은 데이터는 Windows에서 설치된 프로그램 목록을 읽을 수 있고 검사가 끝까지 완료된 경우에만 찾을 수 있습니다.",
    ),
    "leftover_hint": (
        "Folders in AppData, ProgramData and Program Files whose names match no installed program, Steam or Epic "
        "game or Microsoft Store app, and where nothing changed for 30 days. A name is only a guess: open each "
        "folder before removing it. Saved games and settings are personal, and a program you reinstall later may "
        "want them. Double-click shows a folder in the tree; removal always asks first and goes to the Recycle Bin.",
        "列出 AppData、ProgramData 與 Program Files 中，名稱對不上任何已安裝程式、Steam 或 Epic 遊戲、Microsoft "
        "Store 應用程式，且 30 天內沒有變更的資料夾。名稱比對只是推測，移除前請先開啟資料夾確認。遊戲存檔與設定屬於"
        "個人資料，日後重新安裝的程式可能還會用到。按兩下可在資料夾樹中顯示；移除前一律會先詢問，並移至資源回收筒。",
        "列出 AppData、ProgramData 和 Program Files 中，名称对不上任何已安装程序、Steam 或 Epic 游戏、Microsoft "
        "Store 应用，且 30 天内没有更改的文件夹。名称匹配只是推测，删除前请先打开文件夹确认。游戏存档和设置属于"
        "个人数据，以后重新安装的程序可能还会用到。双击可在文件夹树中显示；删除前总会先询问，并移到回收站。",
        "AppData、ProgramData、Program Files にあり、名前がインストール済みのプログラム、Steam・Epic のゲーム、"
        "Microsoft Store アプリのどれとも一致せず、30 日間変更のないフォルダーです。名前の一致は推測にすぎないため、"
        "削除する前にフォルダーを開いて確認してください。セーブデータや設定は個人のデータで、後で再インストールした"
        "プログラムが使うことがあります。ダブルクリックでツリーに表示します。削除は必ず確認のうえごみ箱に移動します。",
        "AppData, ProgramData, Program Files에 있으면서 이름이 설치된 프로그램, Steam·Epic 게임, Microsoft Store "
        "앱과 일치하지 않고 30일 동안 변경이 없는 폴더입니다. 이름 비교는 추정일 뿐이므로 삭제하기 전에 폴더를 열어 "
        "확인하세요. 게임 저장 파일과 설정은 개인 데이터이며 나중에 다시 설치한 프로그램이 사용할 수 있습니다. "
        "두 번 클릭하면 트리에 표시되며, 삭제는 항상 먼저 확인한 뒤 휴지통으로 이동합니다.",
    ),
}

STRINGS = {
    code: {key: values[i] for key, values in _LABELS.items()}
    for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))
}
