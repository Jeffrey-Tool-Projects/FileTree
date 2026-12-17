"""Cleanup review boundaries and candidate inspection."""

_LABELS = {
    "clean_hidden": (
        "{count} hidden checks excluded from review", "{count} 個隱藏勾選項目不送審", "{count} 个隐藏勾选项不送审",
        "非表示の選択 {count} 件は確認対象外", "숨겨진 선택 항목 {count}개는 검토에서 제외"),
    "clean_clear_hidden": (
        "Clear hidden checks", "取消隱藏項目的勾選", "取消隐藏项目的勾选",
        "非表示の選択を解除", "숨겨진 항목 선택 해제"),
    "cleanup_risk_confirm": (
        "Check first · rebuild or download", "建議確認 · 需重建或下載", "建议确认 · 需重建或下载",
        "要確認 · 再生成または再取得", "확인 권장 · 재생성 또는 다운로드"),
    "cleanup_risk_protected": (
        "Protected · view only", "受保護 · 僅供查看", "受保护 · 仅供查看", "保護対象 · 閲覧のみ", "보호됨 · 보기 전용"),
    "cleanup_offline_cache": (
        "Offline web content", "離線網頁內容", "离线网页内容", "オフラインのウェブデータ", "오프라인 웹 콘텐츠"),
    "cleanup_offline_cache_tip": (
        "Service Worker storage in a browser or desktop app may include offline content.",
        "瀏覽器或桌面應用程式的 Service Worker 儲存區可能含有離線內容。",
        "浏览器或桌面应用的 Service Worker 存储区可能包含离线内容。",
        "ブラウザーやアプリの Service Worker 領域にはオフラインのデータが含まれることがあります。",
        "브라우저나 앱의 Service Worker 저장소에 오프라인 콘텐츠가 있을 수 있습니다."),
    "cleanup_rebuild_offline_cache": (
        "Check for local-only work. Removing this data may break offline access.",
        "請先檢查僅存於本機的資料。移除後可能無法離線使用。", "请检查仅在本机保存的数据。移除后可能无法离线使用。",
        "端末だけにあるデータを確認してください。削除するとオフラインで使えなくなる場合があります。",
        "기기에만 저장된 데이터를 확인하세요. 삭제하면 오프라인 사용이 불가능해질 수 있습니다."),
    "clean_protected_count": (
        "{count} protected entries are available for inspection only.", "{count} 個受保護項目僅供查看。",
        "{count} 个受保护项目仅供查看。", "保護対象 {count} 件は閲覧のみです。",
        "보호 항목 {count}개는 볼 수만 있습니다."),
    "clean_app": (
        "App or project (path hint)", "應用程式或專案（依路徑推測）", "应用或项目（据路径推测）",
        "アプリまたはプロジェクト（パスから推定）", "앱 또는 프로젝트(경로 기반 추정)"),
    "clean_estimate": (
        "Review the selection for a recovery estimate. Shared data may free no space.",
        "請送審所選項目以估算可釋放空間。共用資料可能無法釋放空間。",
        "请提交所选项目以估算可释放空间。共享数据可能不会释放空间。",
        "選択項目の確認画面で空き容量の見積もりを表示します。共有データでは空きが増えないことがあります。",
        "선택 항목 검토에서 예상 확보 공간을 확인하세요. 공유 데이터는 공간이 확보되지 않을 수 있습니다."),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
