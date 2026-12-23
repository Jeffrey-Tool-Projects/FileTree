"""Five-language analysis profiles and post-scan navigation."""

_LABELS = {
    "queue_undo_check": (
        "If FileTree can verify the item in Trash after the move, Undo is offered for {seconds} seconds, then "
        "under Recent actions until FileTree closes.",
        "移動後會核對資源回收筒中的項目，核對成功才能復原：先顯示 {seconds} 秒，"
        "之後到「最近操作」，直到關閉 FileTree。",
        "移到回收站后会核对该项目，核对成功才能恢复：先显示 {seconds} 秒，之后到“最近操作”，直到关闭 FileTree。",
        "移動後、ごみ箱の項目を確認できた場合のみ元に戻せます。{seconds} 秒間表示され、その後は FileTree を"
        "終了するまで［最近の操作］から戻せます。",
        "이동 후 휴지통에서 항목을 확인할 수 있을 때만 실행 취소할 수 있습니다. {seconds}초 동안 표시되고, 그 뒤에는 "
        "FileTree를 닫을 때까지 ‘최근 작업’에서 할 수 있습니다."),
    "queue_undo_limit": (
        "FileTree cannot undo this folder move. The folder and its contents exceed the {count}-entry limit.",
        "此資料夾連同內容超過 {count} 項，FileTree 無法復原這次移動。",
        "此文件夹及其内容超过 {count} 项，FileTree 无法恢复这次移动。",
        "フォルダー自体と中身が合計 {count} 件を超えるため、FileTree では元に戻せません。",
        "폴더 자체와 내용이 {count}개를 초과하여 FileTree에서 이 이동을 취소할 수 없습니다."),
    "queue_undo_platform": (
        "FileTree cannot undo Trash moves on this system.",
        "此系統不支援在 FileTree 中復原移至資源回收筒的項目。",
        "此系统不支持在 FileTree 中恢复移到回收站的项目。",
        "このシステムでは FileTree からごみ箱への移動を元に戻せません。",
        "이 시스템에서는 FileTree에서 휴지통으로 이동한 항목을 복원할 수 없습니다."),
    "queue_add": ("Add to review", "加入待審", "加入待审", "確認待ちに追加", "검토 대기에 추가"),
    "queue_open": ("Review queue ({count})", "待審清單（{count}）", "待审清单（{count}）",
                   "確認待ちリスト ({count})", "검토 대기 목록 ({count})"),
    "queue_clear": ("Clear review queue", "清空待審清單", "清空待审清单",
                    "確認待ちリストをクリア", "검토 대기 목록 비우기"),
    "queue_remove": ("Remove selected rows from list", "從清單移除選取的列", "从列表移除选中的行",
                     "選択した行を一覧から外す", "선택한 행을 목록에서 제외"),
    "queue_sources": ("Added from {labels}", "加入來源為 {labels}", "添加来源为 {labels}",
                      "追加元 {labels}", "추가한 위치 {labels}"),
    "queue_status": (
        "{count} queued · {skipped} skipped. Open the review queue above the results.",
        "待審 {count} 筆，略過 {skipped} 筆。可從結果上方開啟待審清單。",
        "待审 {count} 项，跳过 {skipped} 项。可从结果上方打开待审清单。",
        "確認待ち {count} 件、スキップ {skipped} 件。結果の上から確認待ちリストを開けます。",
        "검토 대기 {count}개 · 건너뜀 {skipped}개. 결과 위에서 검토 대기 목록을 열 수 있습니다."),
    "queue_wait": (
        "Wait for the current analysis or file operation to finish.", "請等目前的分析或檔案操作結束後再審查。",
        "请等待当前分析或文件操作结束后再审核。", "現在の分析またはファイル操作の終了後に確認してください。",
        "현재 분석 또는 파일 작업이 끝난 후 검토하세요."),
    "queue_hint": (
        "Entries you added are checked; uncheck any to keep. Folders include all contents. "
        "Select rows and remove them to edit this list; that never deletes files.",
        "加入的項目已勾選，不想移動的請取消勾選。勾選資料夾會包含所有內容。選取列後可從清單移除，不會刪除檔案。",
        "添加的项目已勾选，不想移动的请取消勾选。勾选文件夹会包含所有内容。选中行后可从列表移除，不会删除文件。",
        "追加した項目はチェック済みです。残すものはチェックを外してください。フォルダーは中身も対象です。"
        "行を選んで一覧から外せますが、ファイルは削除されません。",
        "추가한 항목은 선택되어 있습니다. 남길 항목은 선택을 해제하세요. 폴더는 내용도 포함됩니다. "
        "행을 선택해 목록에서 뺄 수 있으며 파일은 삭제되지 않습니다."),
    "trash_skip_queue_stale": (
        "The scan or duplicate selection changed. Review the current results.",
        "掃描內容或保留副本已變更，請重新檢查目前結果。", "扫描内容或保留副本已更改，请重新检查当前结果。",
        "スキャン内容または残すコピーが変わりました。現在の結果を確認してください。",
        "스캔 내용 또는 보관할 복사본이 변경되었습니다. 현재 결과를 다시 확인하세요."),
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
        "공간 확보로 용량을 계산한 다음 파일을 검토하세요. 스캔만으로 파일이 이동하지 않습니다."),
    "home_activity": (
        "Scanning tabs {active}  ·  Tabs with cleanup suggestions {reviews}",
        "掃描中的分頁 {active} 個　·　有清理建議的分頁 {reviews} 個",
        "扫描中的标签页 {active} 个　·　有清理建议的标签页 {reviews} 个",
        "スキャン中のタブ {active} 件　·　整理候補のあるタブ {reviews} 件",
        "스캔 중인 탭 {active}개  ·  정리 제안이 있는 탭 {reviews}개"),
    "toolbar_more": ("More tools", "更多工具", "更多工具", "その他のツール", "추가 도구"),
    "pane_auto": ("Fit pane automatically", "依視窗寬度自動顯示", "根据窗口宽度自动显示",
                  "ウィンドウ幅に合わせて自動表示", "창 너비에 맞춰 자동 표시"),
    "home_network": ("Network", "網路磁碟", "网络磁盘", "ネットワーク", "네트워크"),
    "home_removable": ("Removable", "可移除裝置", "可移动设备", "リムーバブル", "이동식 장치"),
    "home_shortcuts": ("Pick a task, then the folder to scan", "選擇功能，再選要掃描的資料夾",
                       "选择功能，再选择要扫描的文件夹",
                       "機能を選んでからフォルダーを選択", "기능을 선택한 후 스캔할 폴더를 선택하세요"),
    "home_pin": ("Pin folder", "釘選資料夾", "固定文件夹", "フォルダーを固定", "폴더 고정"),
    "home_unpin": ("Unpin", "取消釘選", "取消固定", "固定を解除", "고정 해제"),
    "interface_copy_rows": (
        "Copy selected rows", "複製所選資料列", "复制所选行", "選択した行をコピー", "선택한 행 복사"),
    "interface_growth": (
        "Folder growth since the compared scan", "與所選掃描相比增加用量的資料夾", "与所选扫描相比用量增加的文件夹",
        "比較対象のスキャンから増加したフォルダー", "비교한 스캔 이후 용량이 늘어난 폴더"),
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
    "interface_overview": ("Scan dashboard", "掃描總覽", "扫描概览", "スキャン概要", "스캔 개요"),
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
        "このスキャンではディスク容量を取得できません。", "이 스캔에서는 디스크 용량을 확인할 수 없습니다."),
    "interface_compare": (
        "Compare a saved scan to see which folders grew.", "比較已儲存的掃描以查看哪些資料夾變大。",
        "比较已保存的扫描，查看哪些文件夹变大。", "保存済みスキャンと比較して増加したフォルダーを確認できます。",
        "저장된 스캔과 비교해 용량이 늘어난 폴더를 확인하세요."),
    "interface_no_growth": (
        "No folder grew in this comparison.", "本次比較沒有增加用量的資料夾。", "本次比较没有用量增加的文件夹。",
        "この比較で増加したフォルダーはありません。", "이번 비교에서 용량이 늘어난 폴더가 없습니다."),
    "interface_empty": (
        "No files were found. Check exclusions or scan a different folder.",
        "找不到檔案。請檢查排除設定或掃描其他資料夾。", "未找到文件。请检查排除设置或扫描其他文件夹。",
        "ファイルが見つかりません。除外設定を確認するか、別のフォルダーをスキャンしてください。",
        "파일이 없습니다. 제외 설정을 확인하거나 다른 폴더를 스캔하세요."),
    "interface_retry": (
        "Review unreadable entries, check access, then rescan.", "請查看無法讀取的項目，確認權限後再重新掃描。",
        "请查看无法读取的项目，确认权限后再重新扫描。", "読み取れない項目と権限を確認してから再スキャンしてください。",
        "읽을 수 없는 항목과 권한을 확인한 후 다시 스캔하세요."),
    "interface_order": (
        "Reset column order", "重設欄位順序", "重置列顺序", "列の順序をリセット", "열 순서 초기화"),
}

STRINGS = {lang: {key: texts[i] for key, texts in _LABELS.items()}
           for i, lang in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
