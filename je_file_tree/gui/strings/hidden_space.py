"""Localized texts of the space of a drive that is in no file."""

_LABELS = {
    "hidden_open": (
        "Space outside the files…", "檔案以外的空間…", "文件以外的空间…",
        "ファイル以外の使用量…", "파일 외 사용 공간…"),
    "hidden_open_tip": (
        "Restore points, reserved space, the file table and other parts that no file list shows",
        "還原點、保留的空間、檔案表等檔案清單看不到的部分",
        "还原点、保留的空间、文件表等文件列表看不到的部分",
        "復元ポイント、予約領域、ファイル テーブルなど、ファイル一覧に出ない部分",
        "복원 지점, 예약된 공간, 파일 테이블 등 파일 목록에 나오지 않는 부분"),
    "hidden_title": (
        "Space outside the files on {drive}", "{drive} 檔案以外的空間", "{drive} 文件以外的空间",
        "{drive} のファイル以外の使用量", "{drive}의 파일 외 사용 공간"),
    "hidden_reading": (
        "Reading what Windows reports…", "正在讀取 Windows 提供的資料…", "正在读取 Windows 提供的数据…",
        "Windows の情報を読み取っています…", "Windows에서 제공하는 정보를 읽는 중…"),
    "hidden_read_only": (
        "FileTree only reads these figures. The buttons open the Windows tool for an item.",
        "FileTree 只讀取這些數字。按鈕會開啟該項目對應的 Windows 工具。",
        "FileTree 只读取这些数字。按钮会打开该项目对应的 Windows 工具。",
        "FileTree はこれらの値を読み取るだけです。ボタンは項目に対応する Windows のツールを開きます。",
        "FileTree는 이 수치를 읽기만 합니다. 단추는 항목에 맞는 Windows 도구를 엽니다."),
    "hidden_summary": (
        "Windows reports {used} used. The scanned files take {files}. The difference is {difference}.",
        "Windows 回報已使用 {used}，掃描到的檔案佔 {files}，相差 {difference}。",
        "Windows 报告已使用 {used}，扫描到的文件占 {files}，相差 {difference}。",
        "Windows の報告では {used} が使用中です。スキャンしたファイルは {files} で、差は {difference} です。",
        "Windows가 보고한 사용량은 {used}, 스캔한 파일은 {files}이며 차이는 {difference}입니다."),
    "hidden_outside": (
        "What the difference is made of", "差額的組成", "差额的组成", "差の内訳", "차이의 구성"),
    "hidden_inside": (
        "Large system items already counted as files", "已算在檔案裡的大型系統項目", "已算在文件里的大型系统项目",
        "ファイルとして計上済みの大きなシステム項目", "이미 파일로 계산된 큰 시스템 항목"),
    "hidden_needs_rights": (
        "Only an administrator can read this. Use File → {action}.",
        "只有系統管理員能讀取。請使用「檔案 → {action}」。",
        "只有管理员能读取。请使用“文件 → {action}”。",
        "管理者だけが読み取れます。［ファイル → {action}］を使ってください。",
        "관리자만 읽을 수 있습니다. ‘파일 → {action}’을(를) 사용하세요."),
    "hidden_unavailable": (
        "Windows did not report this.", "Windows 沒有提供這個數字。", "Windows 没有提供这个数字。",
        "Windows から値を取得できませんでした。", "Windows가 이 값을 제공하지 않았습니다."),
    "hidden_restore_points": (
        "Restore points", "還原點", "还原点", "復元ポイント", "복원 지점"),
    "hidden_restore_points_hint": (
        "Earlier versions of files that Windows and backup programs keep: {count}. "
        "System Protection sets the limit and can delete them.",
        "Windows 和備份程式保留的舊版檔案：{count} 份。可以在「系統保護」設定上限或刪除。",
        "Windows 和备份程序保留的旧版文件：{count} 份。可以在“系统保护”中设置上限或删除。",
        "Windows やバックアップ プログラムが保存している以前のバージョン: {count} 件。"
        "上限の設定と削除は［システムの保護］で行えます。",
        "Windows와 백업 프로그램이 보관하는 이전 버전: {count}개. "
        "‘시스템 보호’에서 한도를 정하거나 삭제할 수 있습니다."),

    "hidden_reserved": (
        "Reserved by Windows", "Windows 保留的空間", "Windows 保留的空间", "Windows の予約領域", "Windows 예약 공간"),
    "hidden_reserved_hint": (
        "Kept free for updates and temporary files. Windows manages the amount.",
        "留給更新和暫存檔使用，大小由 Windows 管理。",
        "留给更新和临时文件使用，大小由 Windows 管理。",
        "更新プログラムと一時ファイルのために確保されています。量は Windows が管理します。",
        "업데이트와 임시 파일을 위해 비워 둔 공간입니다. 크기는 Windows가 관리합니다."),
    "hidden_file_table": (
        "File table (MFT)", "檔案表（MFT）", "文件表（MFT）", "ファイル テーブル（MFT）", "파일 테이블(MFT)"),
    "hidden_file_table_hint": (
        "The drive's own list of all files. It grows with the number of files and does not shrink "
        "when they are deleted; the free entries are used again.",
        "磁碟記錄所有檔案的清單。檔案越多就越大，刪除檔案後不會縮小，空出的位置會重複使用。",
        "磁盘记录所有文件的列表。文件越多就越大，删除文件后不会缩小，空出的位置会重复使用。",
        "ドライブがすべてのファイルを記録する一覧です。ファイルが増えると大きくなり、削除しても縮みませんが、"
        "空いた場所は再利用されます。",
        "드라이브가 모든 파일을 기록하는 목록입니다. 파일이 많을수록 커지며 "
        "삭제해도 줄지 않지만 빈자리는 다시 사용됩니다."),
    "hidden_journal": (
        "Change journal", "變更日誌", "变更日志", "変更ジャーナル", "변경 저널"),
    "hidden_journal_hint": (
        "Windows' record of recent changes, with a fixed limit.",
        "Windows 記錄近期變動的檔案，有固定上限。",
        "Windows 记录近期变动的文件，有固定上限。",
        "最近の変更を Windows が記録したもので、上限は決まっています。",
        "Windows가 최근 변경 사항을 기록한 것으로 한도가 정해져 있습니다."),
    "hidden_folder_indexes": (
        "Folders", "資料夾本身", "文件夹本身", "フォルダー自体", "폴더 자체"),
    "hidden_folder_indexes_hint": (
        "The lists of names inside the folders themselves.",
        "資料夾用來記錄內容名稱的清單。",
        "文件夹用来记录内容名称的列表。",
        "フォルダーが中身の名前を記録する一覧です。",
        "폴더가 내용물의 이름을 기록하는 목록입니다."),
    "hidden_small_files": (
        "Small files counted too high", "小檔案多算的部分", "小文件多算的部分",
        "小さなファイルの数え過ぎ", "작은 파일의 과다 계산"),
    "hidden_small_files_hint": (
        "The drive stores many very small files inside the file table, where they take no space of their own. "
        "The scan counts each as one unit. Estimated by checking a sample of the {count} small files.",
        "很小的檔案常直接存在檔案表裡，不另外佔用空間，但掃描時每個都算一個配置單位。這是從 {count} "
        "個小檔案抽樣估計的結果。",
        "很小的文件常直接存在文件表里，不另外占用空间，但扫描时每个都算一个分配单元。这是从 {count} "
        "个小文件抽样估计的结果。",
        "とても小さなファイルの多くはファイル テーブルの中に保存され、別の領域を使いませんが、スキャンでは 1 つずつ"
        "割り当て単位として数えます。小さなファイル {count} 個の一部を調べた推定値です。",
        "아주 작은 파일은 대부분 파일 테이블 안에 저장되어 따로 공간을 쓰지 않지만, 스캔은 각각을 할당 단위 하나로 "
        "계산합니다. 작은 파일 {count}개 중 일부를 확인해 추정한 값입니다."),
    "hidden_component_store": (
        "Component store (WinSxS)", "元件存放區（WinSxS）", "组件存储（WinSxS）",
        "コンポーネント ストア（WinSxS）", "구성 요소 저장소(WinSxS)"),
    "hidden_component_store_hint": (
        "What only the store uses. Its folder shows {listed}, because many of its files are the same data as "
        "Windows' own files. Clean it with Disk Cleanup, never by hand.",
        "只有存放區使用的部分。資料夾顯示 {listed}，是因為許多檔案和 Windows 本身的檔案是同一份資料。"
        "請用「磁碟清理」處理，不要手動刪除。",
        "只有存储区使用的部分。文件夹显示 {listed}，是因为许多文件和 Windows 本身的文件是同一份数据。"
        "请用“磁盘清理”处理，不要手动删除。",
        "ストアだけが使っている量です。フォルダーの表示が {listed} なのは、多くのファイルが Windows 本体のファイルと"
        "同じデータだからです。手動では削除せず、［ディスク クリーンアップ］を使ってください。",
        "저장소만 사용하는 양입니다. 폴더에 {listed}(으)로 표시되는 것은 많은 파일이 Windows 파일과 같은 데이터이기 "
        "때문입니다. 직접 삭제하지 말고 ‘디스크 정리’를 사용하세요."),
    "hidden_hibernation": (
        "Hibernation file", "休眠檔", "休眠文件", "休止状態ファイル", "최대 절전 모드 파일"),
    "hidden_hibernation_hint": (
        "Holds the memory while the PC hibernates and is used by Fast Startup. It goes away when hibernation "
        "is turned off.",
        "電腦休眠時存放記憶體內容，快速啟動也會使用。關閉休眠功能後就會移除。",
        "电脑休眠时存放内存内容，快速启动也会使用。关闭休眠功能后就会移除。",
        "休止状態の間メモリの内容を保存し、高速スタートアップでも使われます。休止状態を無効にするとなくなります。",
        "최대 절전 모드에서 메모리 내용을 저장하며 빠른 시작에도 사용됩니다. 최대 절전 모드를 끄면 없어집니다."),
    "hidden_page_files": (
        "Page files", "分頁檔", "分页文件", "ページ ファイル", "페이지 파일"),
    "hidden_page_files_hint": (
        "Memory that Windows moves to the drive. The size can be changed under virtual memory.",
        "Windows 把部分記憶體內容移到磁碟時使用。可以在虛擬記憶體設定中調整大小。",
        "Windows 把部分内存内容移到磁盘时使用。可以在虚拟内存设置中调整大小。",
        "Windows がメモリの内容をドライブに移すときに使います。サイズは仮想メモリの設定で変更できます。",
        "Windows가 메모리 내용을 드라이브로 옮길 때 사용합니다. 크기는 가상 메모리 설정에서 바꿀 수 있습니다."),
    "hidden_rest": (
        "Not explained", "無法說明的部分", "无法说明的部分", "説明できない分", "설명되지 않은 부분"),
    "hidden_rest_hint": (
        "Small differences are normal: files change between the scan and these readings.",
        "有小幅差異是正常的，因為檔案在掃描和讀取這些數字之間仍會變動。",
        "有小幅差异是正常的，因为文件在扫描和读取这些数字之间仍会变动。",
        "小さな差は正常です。スキャンとこの読み取りの間にもファイルは変わります。",
        "작은 차이는 정상입니다. 스캔과 이 값을 읽는 사이에도 파일이 바뀝니다."),
    "hidden_rest_unknown": (
        "The unknown items above are part of this amount.",
        "上面標為未知的項目也包含在這個數字裡。",
        "上面标为未知的项目也包含在这个数字里。",
        "上の不明な項目もこの量に含まれます。",
        "위의 알 수 없는 항목도 이 양에 포함됩니다."),
    "hidden_rest_unread": (
        "So is what is inside {count} folders that could not be read or were left out.",
        "另外 {count} 個讀不到或略過的資料夾，內容也包含在內。",
        "另外 {count} 个读不到或跳过的文件夹，内容也包含在内。",
        "読み取れなかった、または除外したフォルダー {count} 個の中身も含まれます。",
        "읽을 수 없거나 제외된 폴더 {count}개의 내용도 포함됩니다."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
