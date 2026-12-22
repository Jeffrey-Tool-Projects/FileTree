"""Rule catalogue and policy comparison controls."""

_LABELS = {
    "policy_last_hit": ("Last match", "上次命中", "上次匹配", "最終検出", "최근 일치"),
    "policy_hit_scope": (
        "Local time of the last complete Smart Cleanup analysis with reviewable matches across all locations.",
        "所有掃描位置中，智慧清理上次完整分析並找到可審查項目的本機時間。",
        "所有扫描位置中，智能清理上次完整分析并找到可审核项目的本地时间。",
        "全スキャン場所を対象に、完全な分析で確認可能な候補を最後に検出した現地時刻です。",
        "모든 스캔 위치에서 전체 분석으로 검토할 항목을 마지막으로 찾은 현지 시각입니다."),
    "policy_cache_product": ("App or browser cache", "應用程式或瀏覽器快取", "应用或浏览器缓存",
                             "アプリ・ブラウザーのキャッシュ", "앱 또는 브라우저 캐시"),
    "policy_inherit": ("Use rule", "沿用規則", "沿用规则", "ルールに従う", "규칙 따르기"),
    "activity_check": ("Check running apps", "檢查執行狀態", "检查运行状态", "実行状況を確認", "실행 상태 확인"),
    "activity_refresh": ("Check again", "重新檢查", "重新检查", "再確認", "다시 확인"),
    "activity_wait": ("Checking local process names…", "正在比對本機執行中的程式名稱…", "正在比对本机进程名称…",
                      "ローカルのプロセス名を確認中…", "로컬 프로세스 이름을 확인하는 중…"),
    "activity_failed": (
        "Could not check running apps. Verify manually before moving.",
        "無法確認執行狀態。移動前請手動確認。", "无法确认运行状态。移动前请手动确认。",
        "実行状況を確認できません。移動前に手動で確認してください。",
        "실행 상태를 확인할 수 없습니다. 이동 전에 직접 확인하세요."),
    "activity_prompt": (
        "Check local process names for {app} before moving.",
        "移動檔案前，可先檢查 {app} 是否正在執行。",
        "移动前可比对本机进程名称，检查 {app} 是否正在运行。",
        "移動前にローカルのプロセス名で {app} の実行状況を確認できます。",
        "이동하기 전에 로컬 프로세스 이름으로 {app} 실행 여부를 확인할 수 있습니다."),
    "activity_found": (
        "{time} · Found a process matching {app}. Save your work and close the app before moving.",
        "{time} · 找到與 {app} 名稱相符的程式。請先儲存工作並關閉程式，再移動檔案。",
        "{time} · 检测到符合 {app} 的进程。请先保存工作并关闭应用，再移动文件。",
        "{time} · {app} に一致するプロセスがあります。保存してアプリを終了してから移動してください。",
        "{time} · {app}에 해당하는 프로세스가 있습니다. 저장하고 앱을 종료한 후 이동하세요."),
    "activity_absent": (
        "{time} · No matching {app} process found. Files may still be in use.",
        "{time} · 未偵測到 {app} 正在執行。檔案仍可能在使用中。",
        "{time} · 未找到符合 {app} 的进程。文件仍可能正在使用。",
        "{time} · {app} に一致するプロセスはありません。ファイルは使用中の可能性があります。",
        "{time} · {app}에 해당하는 프로세스를 찾지 못했습니다. 파일이 사용 중일 수 있습니다."),
    "activity_unknown": (
        "Process names cannot identify {app} jobs. Check GPU activity manually.",
        "無法從執行中的程式名稱判定 {app} 工作狀態，請手動確認 GPU 工作已停止。",
        "无法从进程名称判断 {app} 任务状态，请手动确认 GPU 任务已停止。",
        "プロセス名では {app} の処理を識別できません。GPU 処理の停止を確認してください。",
        "프로세스 이름으로 {app} 작업을 식별할 수 없습니다. GPU 작업이 중지됐는지 확인하세요."),
    "policy_grade": ("{grade} · {label}",) * 5,
    "policy_download": ("May redownload", "可能重新下載", "可能重新下载", "再ダウンロードあり", "재다운로드 가능"),
    "cleanup_cuda_jit": ("NVIDIA CUDA compilation cache", "NVIDIA CUDA 編譯快取", "NVIDIA CUDA 编译缓存",
                         "NVIDIA CUDA コンパイルキャッシュ", "NVIDIA CUDA 컴파일 캐시"),
    "cleanup_cuda_jit_tip": (
        "Default NVIDIA ComputeCache with an index. Check that no GPU jobs are running.",
        "只列出含索引的 NVIDIA 預設 ComputeCache。請確認 GPU 工作已停止。",
        "仅列出包含索引的 NVIDIA 默认 ComputeCache。请确认 GPU 任务已停止。",
        "インデックスがある NVIDIA の既定の ComputeCache が対象です。GPU 処理を停止してください。",
        "인덱스가 있는 NVIDIA 기본 ComputeCache만 표시합니다. GPU 작업을 중지하세요."),
    "cleanup_rebuild_cuda_jit": (
        "CUDA may recompile kernels on the next run, slowing startup.",
        "下次執行時 CUDA 可能需要重新編譯核心，啟動會比較慢。",
        "下次运行时 CUDA 可能需要重新编译内核，启动会较慢。",
        "次回の実行時に CUDA がカーネルを再コンパイルし、起動が遅くなることがあります。",
        "다음 실행 시 CUDA가 커널을 다시 컴파일하여 시작이 느려질 수 있습니다."),
    "cleanup_cupy_kernel": ("CuPy kernel cache", "CuPy 核心快取", "CuPy 内核缓存",
                            "CuPy カーネルキャッシュ", "CuPy 커널 캐시"),
    "cleanup_cupy_kernel_tip": (
        "Only compiled binaries in .cupy/kernel_cache. Close notebooks and GPU jobs before moving.",
        "僅列出只含編譯檔的 .cupy/kernel_cache。請先關閉筆記本並停止 GPU 工作。",
        "仅列出只含编译文件的 .cupy/kernel_cache。请先关闭笔记本并停止 GPU 任务。",
        "コンパイル済みファイルのみの .cupy/kernel_cache が対象です。ノートブックと GPU 処理を終了してください。",
        "컴파일된 파일만 있는 .cupy/kernel_cache가 대상입니다. 노트북과 GPU 작업을 종료하세요."),
    "cleanup_rebuild_cupy_kernel": (
        "The first use of each kernel may take longer while CuPy recompiles it.",
        "CuPy 需要重新編譯時，每個核心首次執行會比較慢。",
        "CuPy 需要重新编译时，每个内核首次运行会较慢。",
        "CuPy が再コンパイルする場合、各カーネルの初回実行に時間がかかります。",
        "CuPy가 다시 컴파일하면 각 커널의 첫 실행에 시간이 더 걸릴 수 있습니다."),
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
        "2026-12-16 · Epic Games Launcher now matches only documented web cache folders on Windows and macOS.\n"
        "2026-12-16 · Review CUDA and CuPy compilation caches separately.\n"
        "2026-12-15 · Teams, game engines, Battle.net and build caches now have separate manual reviews.\n"
        "2026-12-14 · Added Unity UPM and protected recently accessed files when access times are available.",
        "2026-12-16 · Epic Games Launcher 僅比對官方列出的 Windows 與 macOS 網頁快取資料夾。\n"
        "2026-12-16 · CUDA 與 CuPy 編譯快取可分別設定保留天數及手動審查。\n"
        "2026-12-15 · Teams、遊戲引擎、Battle.net 和編譯快取新增手動審查分類。\n"
        "2026-12-14 · 新增 Unity UPM，並在有存取紀錄時保護近期存取的檔案。",
        "2026-12-16 · Epic Games Launcher 仅匹配官方列出的 Windows 和 macOS 网页缓存文件夹。\n"
        "2026-12-16 · CUDA 与 CuPy 编译缓存可分别设置保留天数及手动审核。\n"
        "2026-12-15 · Teams、游戏引擎、Battle.net 和编译缓存新增手动审核分类。\n"
        "2026-12-14 · 新增 Unity UPM，并在有访问记录时保护近期访问的文件。",
        "2026-12-16 · Epic Games Launcher は Windows と macOS の公式案内にあるウェブキャッシュのみを対象とします。\n"
        "2026-12-16 · CUDA と CuPy のキャッシュを個別に確認し、保持日数を設定できます。\n"
        "2026-12-15 · Teams、ゲームエンジン、Battle.net、ビルドキャッシュに手動確認を追加。\n"
        "2026-12-14 · Unity UPM と、アクセス時刻が記録されている最近のファイルの保護を追加。",
        "2026-12-16 · Epic Games Launcher는 Windows 및 macOS 공식 안내에 나오는 웹 캐시 폴더만 찾습니다.\n"
        "2026-12-16 · CUDA 및 CuPy 캐시를 별도로 검토하고 보관 기간을 설정할 수 있습니다.\n"
        "2026-12-15 · Teams, 게임 엔진, Battle.net 및 빌드 캐시에 수동 검토를 추가했습니다.\n"
        "2026-12-14 · Unity UPM과 접근 기록이 있는 최근 파일 보호를 추가했습니다."),
}

STRINGS = {code: {key: values[index] for key, values in _LABELS.items()}
           for index, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}
