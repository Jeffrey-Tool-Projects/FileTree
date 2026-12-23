"""History metrics and explicit re-review controls."""

_LABELS = {
    "audit_history_retained": (
        "All retained actions", "所有保留紀錄", "所有保留记录", "保存済みの全操作", "보관된 모든 작업"),
    "audit_history_period": (
        "Month (UTC)", "月份（UTC）", "月份（UTC）", "月（UTC）", "월(UTC)"),
    "audit_history_logical": (
        "Logical size", "邏輯大小", "逻辑大小", "論理サイズ", "논리 크기"),
    "audit_history_totals": (
        "Trash {moved} · known size {size} · unknown sizes {missing} · deleted {deleted} · restored {restored} · "
        "hard links {linked} · compacted disks {compacted} · "
        "failed or partial {failed} · skipped {skipped} · unknown outcomes {unknown}",
        "移至資源回收筒 {moved} 項 · 已知大小 {size} · 大小未知 {missing} 項 · 永久刪除 {deleted} 項 · "
        "硬連結 {linked} 項 · 壓縮磁碟 {compacted} 項 · "
        "已復原 {restored} 項 · 失敗或部分完成 {failed} 項 · 略過 {skipped} 項 · 結果未知 {unknown} 項",
        "移到回收站 {moved} 项 · 已知大小 {size} · 大小未知 {missing} 项 · 永久删除 {deleted} 项 · "
        "硬链接 {linked} 项 · 压缩磁盘 {compacted} 项 · "
        "已还原 {restored} 项 · 失败或部分完成 {failed} 项 · 跳过 {skipped} 项 · 结果未知 {unknown} 项",
        "ゴミ箱 {moved} 件 · 確認済みサイズ {size} · サイズ不明 {missing} 件 · 完全削除 {deleted} 件 · "
        "ハードリンク {linked} 件 · ディスク圧縮 {compacted} 件 · "
        "復元 {restored} 件 · 失敗または一部完了 {failed} 件 · スキップ {skipped} 件 · 結果不明 {unknown} 件",
        "휴지통 {moved}개 · 확인된 크기 {size} · 크기 미상 {missing}개 · 영구 삭제 {deleted}개 · "
        "하드 링크 {linked}개 · 디스크 압축 {compacted}개 · "
        "복원 {restored}개 · 실패 또는 부분 완료 {failed}개 · 건너뜀 {skipped}개 · 결과 미상 {unknown}개"),
    "audit_history_observed": (
        "Selected batch · reviewed upper estimate {estimate} · moved to Trash {moved} · free before {before} · "
        "free after {after} · observed change {delta} (includes other activity)",
        "所選批次 · 審查時預估可回收上限 {estimate} · 移至資源回收筒 {moved} · 操作前可用 {before} · "
        "操作後可用 {after} · 實測可用空間變化 {delta}（含其他活動）",
        "所选批次 · 审查时预计可回收上限 {estimate} · 移到回收站 {moved} · 操作前可用 {before} · "
        "操作后可用 {after} · 实测可用空间变化 {delta}（含其他活动）",
        "選択した一括操作 · 回収見積上限 {estimate} · ゴミ箱に移動 {moved} · 実行前の空き {before} · "
        "実行後の空き {after} · 実測変化 {delta}（他の操作を含む）",
        "선택한 일괄 작업 · 예상 회수 상한 {estimate} · 휴지통 이동 {moved} · 작업 전 여유 공간 {before} · "
        "작업 후 여유 공간 {after} · 측정된 변화 {delta}(다른 작업 포함)"),
    "audit_history_export": (
        "Export totals CSV…", "匯出統計 CSV…", "导出统计 CSV…", "集計 CSV を保存…", "통계 CSV 내보내기…"),
    "audit_history_retry": (
        "Review move again…", "重新審查移動…", "重新审查移动…", "移動を再確認…", "다시 이동 검토…"),
    "audit_history_retry_hint": (
        "Retry an unsuccessful move only if the current scan still identifies the same item. Confirmation is required.",
        "僅限目前掃描仍能辨識的相同項目。移動失敗或略過時可重新審查並確認。",
        "仅限当前扫描仍能识别的同一项目。移动失败或跳过时可重新审查并确认。",
        "現在のスキャンで同一と確認できる項目の移動を再試行します。再確認が必要です。",
        "현재 스캔에서 동일한 항목으로 확인되는 경우에만 이동을 재시도합니다. 다시 확인해야 합니다."),
    "audit_history_unavailable": (
        "The item or review is no longer current. Scan the folder again before retrying.",
        "項目或審查已失效，請重新掃描資料夾後再試。", "项目或审查已失效，请重新扫描文件夹后重试。",
        "項目または確認が無効です。フォルダーを再スキャンしてください。", "폴더를 다시 스캔한 다음 항목을 확인하세요."),
    "audit_history_restore": (
        "Undo the whole move ({count})", "復原同一批移動（{count} 項）", "还原同一批移动（{count} 项）",
        "同じ移動をすべて元に戻す（{count} 件）", "같은 이동 모두 실행 취소({count}개)"),
    "audit_history_restore_one": (
        "Undo this move", "復原這個項目", "还原这个项目", "この項目を元に戻す", "이 항목 실행 취소"),
    "audit_history_restore_hint": (
        "Puts items back where they were. Nothing is overwritten, and items that changed are left in the bin.",
        "放回原本的位置，不會覆寫任何檔案。已有變動的項目會留在資源回收筒。",
        "放回原来的位置，不会覆盖任何文件。已有变动的项目会留在回收站。",
        "元の場所に戻します。上書きはしません。変更された項目はごみ箱に残ります。",
        "원래 위치로 되돌립니다. 아무것도 덮어쓰지 않으며, 바뀐 항목은 휴지통에 남습니다."),
    "audit_history_restorable": (
        "This item can be put back until FileTree is closed.",
        "關閉 FileTree 之前，都可以把這個項目放回原位。",
        "关闭 FileTree 之前，都可以把这个项目放回原位。",
        "FileTree を終了するまで、この項目を元の場所に戻せます。",
        "FileTree를 닫기 전까지 이 항목을 원래 위치로 되돌릴 수 있습니다."),
    "audit_history_gone": (
        "FileTree cannot put this item back. If it is still in the Recycle Bin, restore it there.",
        "FileTree 無法復原這個項目。如果還在資源回收筒裡，請從那裡還原。",
        "FileTree 无法还原这个项目。如果还在回收站里，请从那里还原。",
        "FileTree ではこの項目を元に戻せません。ごみ箱に残っている場合は、ごみ箱から復元してください。",
        "FileTree에서 이 항목을 되돌릴 수 없습니다. 휴지통에 남아 있으면 휴지통에서 복원하세요."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
