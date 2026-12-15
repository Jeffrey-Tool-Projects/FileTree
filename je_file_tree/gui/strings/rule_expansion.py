"""Rule catalogue and policy comparison controls."""

_LABELS = {
    "policy_grade": ("{grade} · {label}",) * 5,
    "policy_download": ("May redownload", "可能重新下載", "可能重新下载", "再ダウンロードあり", "재다운로드 가능"),
    "cleanup_teams_web": ("Teams web cache", "Teams 網頁快取", "Teams 网页缓存",
                          "Teams の Web キャッシュ", "Teams 웹 캐시"),
    "cleanup_teams_web_tip": (
        "Only Teams WebView graphics, code and disk cache folders. Chat databases and web storage are excluded.",
        "只列出 Teams WebView 的圖形、程式碼和磁碟快取，排除聊天資料庫和網站儲存空間。",
        "仅列出 Teams WebView 的图形、代码和磁盘缓存，排除聊天数据库和网站存储空间。",
        "Teams WebView のグラフィック、コード、ディスクのキャッシュのみ。チャット DB とウェブストレージは除外します。",
        "Teams WebView의 그래픽, 코드, 디스크 캐시만 표시합니다. 채팅 데이터베이스와 웹 저장소는 제외합니다."),
    "cleanup_rebuild_teams_web": (
        "Quit Teams first. Images and scripts may need to download again.",
        "先結束 Teams。圖片和指令碼可能需要重新下載。", "先退出 Teams。图片和脚本可能需要重新下载。",
        "Teams を終了してください。画像とスクリプトの再ダウンロードが必要になる場合があります。",
        "먼저 Teams를 종료하세요. 이미지와 스크립트를 다시 다운로드해야 할 수 있습니다."),
    "cleanup_game_cache": ("Game and engine caches", "遊戲與引擎快取", "游戏和引擎缓存",
                           "ゲームとエンジンのキャッシュ", "게임 및 엔진 캐시"),
    "cleanup_game_cache_tip": (
        "Battle.net cache, Unreal Engine derived data, Unity project shaders or Godot project imports.",
        "Battle.net 快取、Unreal Engine 衍生資料、Unity 專案著色器或 Godot 專案匯入快取。",
        "Battle.net 缓存、Unreal Engine 派生数据、Unity 项目着色器或 Godot 项目导入缓存。",
        "Battle.net キャッシュ、Unreal Engine 派生データ、Unity のシェーダー、Godot のインポートキャッシュ。",
        "Battle.net 캐시, Unreal Engine 파생 데이터, Unity 프로젝트 셰이더 또는 Godot 가져오기 캐시입니다."),
    "cleanup_rebuild_game_cache": (
        "Close the editor or launcher and verify original assets. Reimport or shader compilation can take time.",
        "先關閉編輯器或啟動器並確認原始素材仍在。重新匯入或編譯著色器可能耗時。",
        "先关闭编辑器或启动器并确认原始素材仍在。重新导入或编译着色器可能耗时。",
        "エディターやランチャーを終了し、元の素材を確認してください。再インポートやシェーダーのコンパイルには時間がかかります。",
        "편집기나 런처를 종료하고 원본을 확인하세요. 다시 가져오거나 셰이더를 컴파일하는 데 시간이 걸릴 수 있습니다."),
    "cleanup_compiler_cache": ("Compiler and transform caches", "編譯與轉換快取", "编译和转换缓存",
                               "コンパイルと変換のキャッシュ", "컴파일 및 변환 캐시"),
    "cleanup_compiler_cache_tip": (
        "Deno compiler output, Gradle artifact transforms and Android native builds beside a Gradle build file.",
        "Deno 編譯產物、Gradle 轉換快取，以及與 Gradle 建置檔同層的 Android 原生建置目錄。",
        "Deno 编译产物、Gradle 转换缓存，以及与 Gradle 构建文件同级的 Android 原生构建目录。",
        "Deno コンパイル出力、Gradle 変換キャッシュ、Gradle ファイルと同じ階層の Android ネイティブビルド。",
        "Deno 컴파일 결과, Gradle 변환 캐시, Gradle 빌드 파일 옆의 Android 네이티브 빌드입니다."),
    "cleanup_rebuild_compiler_cache": (
        "Stop builds first. Check for local edits and keep caches required for offline builds.",
        "先停止建置。確認是否有本機修改，並保留離線建置需要的快取。",
        "先停止构建。确认是否有本地修改，并保留离线构建需要的缓存。",
        "ビルドを停止してください。ローカルの変更を確認し、オフラインビルドに必要なキャッシュは残してください。",
        "먼저 빌드를 중지하세요. 로컬 변경 내용을 확인하고 오프라인 빌드에 필요한 캐시는 보관하세요."),
    "policy_find": ("Search rules, patterns or risks", "搜尋規則、樣式或風險", "搜索规则、模式或风险",
                    "ルール、パターン、リスクを検索", "규칙, 패턴 또는 위험도 검색"),
    "policy_export": ("Export policy JSON…", "匯出政策 JSON…", "导出策略 JSON…",
                      "ポリシー JSON をエクスポート…", "정책 JSON 내보내기…"),
    "policy_export_failed": ("Could not save the policy file.", "無法儲存政策檔。", "无法保存策略文件。",
                             "ポリシーファイルを保存できませんでした。", "정책 파일을 저장할 수 없습니다."),
    "policy_restore_builtins": ("Reset built-in rules", "還原內建規則", "还原内置规则",
                                "組み込みルールをリセット", "기본 규칙 초기화"),
    "policy_catalogue": ("Rule catalogue", "規則目錄", "规则目录", "ルール一覧", "규칙 목록"),
    "policy_before": ("Before", "變更前", "更改前", "変更前", "변경 전"),
    "policy_after": ("After", "變更後", "更改后", "変更後", "변경 후"),
    "policy_impact": ("Matched paths", "符合的路徑", "匹配路径", "該当するパス", "일치하는 경로"),
    "policy_change": ("Change", "變更", "更改", "変更", "변경"),
    "policy_change_plus": ("Added", "新增", "新增", "追加", "추가"),
    "policy_change_minus": ("Removed", "移出", "移出", "除外", "제외"),
    "policy_change_same": ("Unchanged", "未變更", "未更改", "変更なし", "변경 없음"),
    "policy_total": ("{count} items · {size}", "{count} 項 · {size}", "{count} 项 · {size}",
                     "{count} 件 · {size}", "{count}개 · {size}"),
    "policy_version": ("Rule updates", "規則更新紀錄", "规则更新记录", "ルールの更新履歴", "규칙 업데이트 내역"),
    "policy_notes": (
        "2026-12-15 · Teams, game engines, Battle.net and build caches now have separate manual reviews.\n"
        "2026-12-14 · Added Unity UPM and protected recently accessed files when access times are available.",
        "2026-12-15 · Teams、遊戲引擎、Battle.net 和編譯快取新增手動審查分類。\n"
        "2026-12-14 · 新增 Unity UPM，並在有存取紀錄時保護近期存取的檔案。",
        "2026-12-15 · Teams、游戏引擎、Battle.net 和编译缓存新增手动审核分类。\n"
        "2026-12-14 · 新增 Unity UPM，并在有访问记录时保护近期访问的文件。",
        "2026-12-15 · Teams、ゲームエンジン、Battle.net、ビルドキャッシュに手動確認を追加。\n"
        "2026-12-14 · Unity UPM と、アクセス時刻が記録されている最近のファイルの保護を追加。",
        "2026-12-15 · Teams, 게임 엔진, Battle.net 및 빌드 캐시에 수동 검토를 추가했습니다.\n"
        "2026-12-14 · Unity UPM과 접근 기록이 있는 최근 파일 보호를 추가했습니다."),
}

STRINGS = {code: {key: values[index] for key, values in _LABELS.items()}
           for index, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
