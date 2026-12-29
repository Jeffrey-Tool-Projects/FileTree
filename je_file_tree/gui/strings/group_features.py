"""Actions and explanations for the grouped clean-up and duplicates views."""

_LABELS = {
    "review_deselect_all": ("Deselect all", "取消全選", "取消全选", "すべて解除", "모두 해제"),
    "review_reset_checks": ("Reset checks", "還原勾選", "还原勾选", "チェックを戻す", "선택 복원"),
    "cleanup_select_all_tip": (
        "Review all listed suggestions. Only low-risk items from complete scans start checked.",
        "審查清單中的所有建議。只有掃描完整時，才會預先勾選低風險項目。",
        "审核列表中的所有建议。只有扫描完整时，才会预先勾选低风险项。",
        "一覧の候補をすべて確認します。スキャン完了時のみ、低リスクの項目にチェックが入ります。",
        "목록의 모든 제안을 검토합니다. 전체 스캔이 완료된 경우에만 위험도가 낮은 항목이 미리 선택됩니다."),
    "cleanup_review_incomplete": (
        "Scan coverage is incomplete. Review each path and check the items you want to move.",
        "掃描範圍不完整。請逐一確認路徑，再勾選要移動的項目。",
        "扫描范围不完整。请逐一确认路径，再勾选要移动的项目。",
        "スキャン範囲が不完全です。各パスを確認し、移動する項目にチェックを入れてください。",
        "스캔 범위가 불완전합니다. 각 경로를 확인하고 이동할 항목을 선택하세요."),
    "group_review_selection": (
        "Review selection…", "審查所選項目…", "审查所选项目…", "選択項目を確認…", "선택 항목 검토…"),
    "group_later": (
        "Defer selection", "所選項目稍後處理", "所选项目稍后处理", "選択項目を保留", "선택 항목 보류"),
    "group_exclude": (
        "Always exclude selected paths…", "永久排除所選路徑…", "永久排除所选路径…",
        "選択したパスを常に除外…", "선택한 경로 항상 제외…"),
    "group_exclude_profile": (
        "Exclude browser profile…", "排除此瀏覽器設定檔…", "排除此浏览器配置文件…",
        "ブラウザープロファイルを除外…", "브라우저 프로필 제외…"),
    "group_exclude_profile_tip": (
        "Select one browser cache to exclude its entire profile from clean-up suggestions.",
        "選取一個瀏覽器快取，即可從清理建議排除該設定檔的整個資料夾。",
        "选择一个浏览器缓存，即可从清理建议排除该配置文件的整个文件夹。",
        "ブラウザーのキャッシュを 1 つ選ぶと、そのプロファイル全体をクリーンアップ候補から除外できます。",
        "브라우저 캐시 하나를 선택하면 해당 프로필 폴더 전체를 정리 제안에서 제외할 수 있습니다."),
    "group_restore": (
        "Show deferred ({count})", "顯示稍後處理項目（{count}）", "显示稍后处理项目（{count}）",
        "保留中の項目を表示（{count}）", "보류 항목 표시({count})"),
    "group_later_tip": (
        "Hide these suggestions until the next analysis. Use the clean-up policy for lasting exclusions.",
        "隱藏這些建議直到下次分析。若要長期排除，請使用清理政策。",
        "隐藏这些建议直到下次分析。若要长期排除，请使用清理策略。",
        "次の分析まで非表示にします。継続して除外するにはクリーンアップポリシーを使います。",
        "다음 분석까지 숨깁니다. 계속 제외하려면 정리 정책을 사용하세요."),
    "group_more": ("More actions", "更多操作", "更多操作", "その他の操作", "추가 작업"),
    "group_select_hint": (
        "Check a row to select it. Selection alone never moves a file.",
        "勾選資料列即可選取。只勾選不會移動檔案。", "勾选行即可选中。只勾选不会移动文件。",
        "チェックすると行を選択します。選択だけではファイルは移動しません。",
        "행을 체크해 선택하세요. 선택만으로 파일이 이동하지 않습니다."),
    "group_kept_hint": (
        "To select this file, choose a different copy to keep first.",
        "要勾選此檔案，請先改為保留其他副本。", "要勾选此文件，请先改为保留其他副本。",
        "このファイルを選択するには、先に別のコピーを保持してください。",
        "이 파일을 선택하려면 먼저 보관할 다른 복사본을 지정하세요."),
    "group_compare": ("Compare copies…", "比較副本…", "比较副本…", "コピーを比較…", "복사본 비교…"),
    "group_suggestion": (
        "Suggested copy · earliest recorded modification. Verify the path before choosing.",
        "建議保留此副本，因其修改時間最早。選擇前請確認路徑。",
        "建议保留此副本，因其修改时间最早。选择前请确认路径。",
        "更新日時が最も古いため、保持候補です。選択前にパスを確認してください。",
        "수정 시각이 가장 이른 보관 후보입니다. 선택 전에 경로를 확인하세요."),
    "group_middle": ("Middle copy", "中間副本", "中间副本", "中央のコピー", "가운데 복사본"),
    "group_three": ("Show third copy", "顯示第三份副本", "显示第三份副本", "3 件目を表示", "세 번째 복사본 표시"),
    "group_pin": ("Lock left copy", "固定左側副本", "固定左侧副本", "左のコピーを固定", "왼쪽 복사본 고정"),
    "group_left": ("Left copy", "左側副本", "左侧副本", "左のコピー", "왼쪽 복사본"),
    "group_right": ("Right copy", "右側副本", "右侧副本", "右のコピー", "오른쪽 복사본"),
    "group_estimate": (
        "Reviewed estimate after emptying Trash · {range}",
        "審查時預估清空資源回收筒後可釋放 {range}", "审查时预计清空回收站后可释放 {range}",
        "確認時の見積もり（ごみ箱を空にした後） · {range}",
        "검토 당시 휴지통을 비운 후 예상 확보 공간 · {range}"),
    "group_before_after": (
        "Free space · {before} → {after}", "可用空間 · {before} → {after}", "可用空间 · {before} → {after}",
        "空き容量 · {before} → {after}", "여유 공간 · {before} → {after}"),
    "group_report": (
        "View report", "檢視報告", "查看报告", "レポートを表示", "보고서 보기"),
    "group_check_failures": (
        "Rescan to recheck failures", "重新掃描以檢查失敗項目", "重新扫描以检查失败项目",
        "再スキャンして失敗項目を確認", "다시 스캔하여 실패 항목 확인"),
    "group_failed_paths": (
        "Failed paths from the last move ({count})", "上次移動失敗的路徑（{count}）",
        "上次移动失败的路径（{count}）", "前回移動に失敗したパス（{count}）", "지난 이동에 실패한 경로({count})"),
    "group_observed": ("In latest scan", "最近掃描有列出", "最近扫描中列出",
                       "直近のスキャンにあり", "최근 스캔에 표시됨"),
    "group_unobserved": ("Absent from latest scan", "最近掃描未列出", "最近扫描未列出",
                         "直近のスキャンになし", "최근 스캔에 표시되지 않음"),
    "group_difference": (
        "Observed change minus the reviewed upper estimate · {difference} (includes unrelated activity)",
        "觀測變化減去審查時預估上限 · {difference}（包含其他活動）",
        "观测变化减去审查时预计上限 · {difference}（含其他活动）",
        "観測した変化と確認時の見積上限との差 · {difference}（他の操作も含む）",
        "관측 변화에서 검토 당시 예상 상한을 뺀 값 · {difference} (다른 활동 포함)"),
}

STRINGS = {code: {key: values[index] for key, values in _LABELS.items()}
           for index, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
