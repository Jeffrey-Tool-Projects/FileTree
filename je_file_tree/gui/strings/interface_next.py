"""Five-language analysis profiles and post-scan navigation."""

_LABELS = {
    "home_guide": ("Getting started", "快速入門", "快速入门", "はじめに", "시작하기"),
    "home_guide_text": (
        "Choose a drive or drag a folder here. Open a large folder from the dashboard to see its files. "
        "Use Free up space to estimate savings before reviewing files. Scanning alone never moves files.",
        "選一顆磁碟或拖曳資料夾到這裡。掃描完成後，點總覽中的大型資料夾查看內容。"
        "想知道能騰出多少空間，先用「釋放空間」試算，再逐項審查。單純掃描不會移動檔案。",
        "选择磁盘或将文件夹拖到这里。扫描完成后，点击概览中的大文件夹查看内容。"
        "可用「释放空间」估算容量，再逐项审核。扫描不会移动文件。",
        "ドライブを選ぶか、フォルダーをここにドラッグします。概要で大きなフォルダーを開き、"
        "空き容量を試算してからファイルを確認できます。スキャンだけではファイルは移動しません。",
        "드라이브를 선택하거나 폴더를 여기로 끌어오세요. 개요에서 큰 폴더의 내용을 확인하고 "
        "공간 확보로 용량을 계산한 다음 파일을 검토하세요. 검사만으로 파일이 이동하지 않습니다."),
    "home_activity": (
        "Scanning tabs {active}  ·  Tabs with cleanup suggestions {reviews}",
        "掃描中的分頁 {active} 個　·　有清理建議的分頁 {reviews} 個",
        "扫描中的标签页 {active} 个　·　有清理建议的标签页 {reviews} 个",
        "スキャン中のタブ {active} 件　·　整理候補のあるタブ {reviews} 件",
        "검사 중인 탭 {active}개  ·  정리 제안이 있는 탭 {reviews}개"),
    "toolbar_more": ("More tools", "更多工具", "更多工具", "その他のツール", "추가 도구"),
    "pane_auto": ("Fit pane automatically", "依視窗寬度自動顯示", "根据窗口宽度自动显示",
                  "ウィンドウ幅に合わせて自動表示", "창 너비에 맞춰 자동 표시"),
    "home_network": ("Network", "網路磁碟", "网络磁盘", "ネットワーク", "네트워크"),
    "home_removable": ("Removable", "可移除裝置", "可移动设备", "リムーバブル", "이동식 장치"),
    "home_shortcuts": ("Choose a folder to analyse", "選擇功能，再選要掃描的資料夾", "选择功能，再选择要扫描的文件夹",
                       "機能を選んでからフォルダーを選択", "기능을 선택한 후 검사할 폴더를 선택하세요"),
    "home_pin": ("Pin folder", "釘選資料夾", "固定文件夹", "フォルダーを固定", "폴더 고정"),
    "home_unpin": ("Unpin", "取消釘選", "取消固定", "固定を解除", "고정 해제"),
    "interface_copy_rows": (
        "Copy selected rows", "複製所選資料列", "复制所选行", "選択した行をコピー", "선택한 행 복사"),
    "interface_growth": (
        "Folder growth since the compared scan", "與所選掃描相比增加用量的資料夾", "与所选扫描相比用量增加的文件夹",
        "比較対象のスキャンから増加したフォルダー", "비교한 검사 이후 용량이 늘어난 폴더"),
    "interface_mode": ("Interface mode", "操作模式", "操作模式", "操作モード", "인터페이스 모드"),
    "interface_simple": ("Simple", "簡易", "简易", "シンプル", "간단"),
    "interface_standard": ("Standard", "標準", "标准", "標準", "표준"),
    "interface_advanced": ("Advanced", "進階", "高级", "詳細", "고급"),
    "interface_pages": ("Customize navigation", "自訂導覽", "自定义导航", "ナビゲーションを編集", "탐색 메뉴 편집"),
    "interface_pin": ("Pin to top", "釘選至頂端", "置顶", "上部に固定", "맨 위에 고정"),
    "interface_unpin": ("Unpin", "取消釘選", "取消置顶", "固定を解除", "고정 해제"),
    "interface_show": (
        "Show in navigation", "顯示於導覽列", "在导航栏显示", "ナビゲーションに表示", "탐색 메뉴에 표시"),
    "interface_reset": ("Reset this mode", "重設此模式", "重置此模式", "このモードをリセット", "이 모드 초기화"),
    "interface_overview": ("Scan dashboard", "掃描總覽", "扫描概览", "スキャン概要", "검사 개요"),
    "interface_jobs": (
        "Tasks {count}", "工作 {count}", "任务 {count}", "タスク {count}", "작업 {count}"),
    "interface_jobs_tip": (
        "Open background tasks · {tasks} active analyses · {pending} pending changes",
        "開啟背景工作 · {tasks} 項分析中 · {pending} 筆變更待更新",
        "打开后台任务 · {tasks} 项分析中 · {pending} 项待更新",
        "バックグラウンド処理を開く · 分析中 {tasks} 件 · 更新待ち {pending} 件",
        "백그라운드 작업 열기 · 분석 중 {tasks}개 · 대기 중인 변경 {pending}개"),
    "interface_capacity": (
        "Disk use · {used} / {total}", "磁碟已用 · {used} / {total}", "磁盘已用 · {used} / {total}",
        "ディスク使用量 · {used} / {total}", "디스크 사용량 · {used} / {total}"),
    "interface_unknown": (
        "Disk capacity is unavailable for this scan.", "這次掃描無法取得磁碟容量。", "本次扫描无法获取磁盘容量。",
        "このスキャンではディスク容量を取得できません。", "이 검사에서는 디스크 용량을 확인할 수 없습니다."),
    "interface_compare": (
        "Compare a saved scan to see which folders grew.", "比較已儲存的掃描以查看哪些資料夾變大。",
        "比较已保存的扫描，查看哪些文件夹变大。", "保存済みスキャンと比較して増加したフォルダーを確認できます。",
        "저장된 검사와 비교해 용량이 늘어난 폴더를 확인하세요."),
    "interface_no_growth": (
        "No folder grew in this comparison.", "本次比較沒有增加用量的資料夾。", "本次比较没有用量增加的文件夹。",
        "この比較で増加したフォルダーはありません。", "이번 비교에서 용량이 늘어난 폴더가 없습니다."),
    "interface_empty": (
        "No files were found. Check exclusions or scan a different folder.",
        "找不到檔案。請檢查排除設定或掃描其他資料夾。", "未找到文件。请检查排除设置或扫描其他文件夹。",
        "ファイルが見つかりません。除外設定を確認するか、別のフォルダーをスキャンしてください。",
        "파일이 없습니다. 제외 설정을 확인하거나 다른 폴더를 검사하세요."),
    "interface_retry": (
        "Review unreadable entries, check access, then rescan.", "請查看無法讀取的項目，確認權限後再重新掃描。",
        "请查看无法读取的项目，确认权限后再重新扫描。", "読み取れない項目と権限を確認してから再スキャンしてください。",
        "읽을 수 없는 항목과 권한을 확인한 후 다시 검사하세요."),
    "interface_order": (
        "Reset column order", "重設欄位順序", "重置列顺序", "列の順序をリセット", "열 순서 초기화"),
}

STRINGS = {lang: {key: texts[i] for key, texts in _LABELS.items()}
           for i, lang in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
