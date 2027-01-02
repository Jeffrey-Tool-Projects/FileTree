# FileTree

**エンジニアのためのディスク使用量分析ツール**

ビルドの前後でプロジェクトをスキャンし、JSON のスナップショットを比較して、容量の増えたフォルダーを特定します。
Git の作業ツリー、Docker のデータ、パッケージキャッシュの使用量を確認できます。整理の候補は画面で確認でき、読み取り専用の CLI からはレポートを出力できます。

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md) | [日本語](README_ja.md) | [한국어](README_ko.md)

[ウェブサイト](https://jeffrey-tool-projects.github.io/FileTree/ja/) | [使い方ガイド](../docs/guide_ja.md) | [ダウンロード](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)

[![FileTree の動作：進むスキャン、スキャン概要、ツリーマップ、整理の提案、移動前の確認](../Description/Promo/Intro/preview_ja.webp)](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_ja.mp4)

[紹介動画をすべて見る](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_ja.mp4)：73 秒、字幕付き、音声なし。GitHub ではダウンロードして再生します。

[図解を見ながら 10 分の完全ガイドを再生](https://jeffrey-tool-projects.github.io/FileTree/guide/)（繁体字中国語） · [すべての動画](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/tag/promo-videos)

[全 100 場面の図解 PDF（繁体字中国語）](../Description/Promo/FileTree_100_Steps_zh-TW.pdf) は全 53 ページです。目次から各章に移動でき、練習用のコマンドを 9 つコピーできます。

[全 9 場面の図解 PDF（繁体字中国語）](../Description/Promo/Facebook/FileTree_9_Steps_zh-TW.pdf) は、ビルドを 1 回確認する流れを 1 ページにまとめています。

## できること

- **容量の使い道がわかる**：サイズ付きのフォルダーツリー、4 種類のグラフ、最大のファイル 1,000 件、ファイルの種類と更新時期ごとの使用量。
- **理由を確認して整理する**：提案ごとに、それが何か、リスクの程度、削除するとどうなるかを示します。
- **重複を見つける**：内容が同じファイルのほか、似た写真・動画・音声・文書を並べて比較できます。
- **目標の容量を設定**し、リスクの低い順に項目を選びながら、不足分を確認できます。
- **増えたものを確認する**：以前のスキャンとの比較、フォルダーの推移の確認、フォルダーごとの容量上限の設定ができます。
- **スキャン全体を検索する**：名前、サイズ、日付、種類で検索できます。例：`size:>1GB ext:mp4,mkv`。見つかったファイルの中の文字列も検索できます。
- **ドライブとアプリを調べる**：ディスクの状態、満杯になる時期の予測、インストール済みのアプリ、削除したアプリの残留データ。
- **ファイルを整理する**：名前の変更、移動、コピー、ZIP へのアーカイブ。どれも事前にすべてのパスを確認できます。
- **レポートを保存する**：CSV、JSON、Excel、HTML、PDF、画像を、ウィンドウまたはコマンドラインから出力できます。スマートクリーンアップでは **Ctrl+C** でチェックした項目をコピーできます。

![ツリーマップ：ファイルごとの四角を種類別の色で表示](../Description/Intro/images/ja/05-chart.png)

表示言語は英語、繁体字中国語、簡体字中国語、日本語、韓国語。ライト、ダーク、ハイコントラストのテーマがあります。

## インストール

### Windows（Python 不要）

1. [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) から `FileTree-<version>-windows-standalone.zip` をダウンロードします。
2. ZIP を**すべて展開**します。
3. 展開したフォルダーの `FileTree.exe` を実行します。ほかのファイルも同じ場所に残してください。

MSI インストーラーもあります。すべてのユーザーのスタートメニューに FileTree が追加されます。

### Linux と macOS（Python 不要）

- **Linux（x86_64）**：[Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) から AppImage をダウンロードし、実行権限を付けて実行します。
- **macOS（Apple シリコン）**：ZIP をダウンロードし、`FileTree.app` を展開します。Developer ID による署名と Apple の公証がないため、macOS が警告を表示します。

### Python を使う

Windows、macOS、Linux で **Python 3.11 以降**が必要です。

```bash
python -m pip install je_file_tree
je-file-tree
```

Windows では `python` の代わりに `py -3` を使えます。ソースから実行する方法は[使い方ガイド](../docs/guide_ja.md#インストールと更新)、単独で動くプログラムの作り方は[ビルドガイド](../nuitka.ja.md)を参照してください。

## 使い始める

1. **スキャンする場所を選ぶ。** ドライブ、「ダウンロード」などのクイック アクセスのカード、または**フォルダーを選択**をクリックします。フォルダーをウィンドウにドラッグしても始められます。
2. **スキャン概要を見る。** 1 本のバーが、大きいフォルダーの占める割合を示します。その下のカードから、整理できる項目、重複、大きいファイル、問題へ進めます。「**サイズ**」をクリックすると、「**フォルダーの内容**」でスキャンの起点を確認できます。
3. **詳しく調べる。** 左にフォルダーツリー、サイドバーに**フォルダーの内容**、**チャート**、**検索**、**最大のファイル**などのページがあります。フォルダーはダブルクリックで開きます。「**フォルダーの内容**」で Ctrl または Shift を押しながら複数の項目をクリックします。Delete を押して選択内容を確認すると、ごみ箱に移動できます。

Windows ではビルド先の長いパスも直接貼り付けられます。ほかのアプリで開けない可能性がある項目は `longpath:true` で探せます。

スキャンはいつでも停止できます。読み取った結果は画面に残り、スキャンには不完全と表示されます。読み取れないフォルダーがある場合、**変更点** では、そのフォルダーと上位フォルダーの不確かな合計を除き、ほかの場所で確認できた変更を表示します。

- **現在のスキャンを比較する。** **ファイル → 保存したスキャンと比較…** を選びます。**変更点** の **絞り込み…** でパス、変更の種類、増減量の下限を指定できます。**比較を終了** を選ぶと、比較を始めたページに戻ります。表示切り替えボタンで **Tab** を押すと一覧に移れます。 **Ctrl+C** で、選んだ行を省略されていないフォルダー名とともにコピーできます。 **増加量の上限…** で全体やフォルダーごとに上限を設定すると、同じ場所の再スキャン時にもう一度確認できます。
- **保存したスキャンを比較する。** **Ctrl+K** で「スキャン間の変化」を検索し、**Enter** を押します。**複数のコンピューターを比較** に完全な JSON スキャンを 2 件ドロップするか、**保存したスキャンを追加…** で選び、**スキャン間の変化…** を押します。一覧には最大 16 件を並べられます。読み込み後はドライブを取り外せます。読み込み、再計算、書き出しの途中で **停止** を押すと、直前の表が残ります。**増加量の上限…** では全体や各フォルダーの上限超過を確認し、結果を HTML に含められます。判定結果が複数の種類に分かれる場合は、印刷前に状態で絞り込めます。
- **2 つのフォルダーを比較する。** **ファイル → 2 つのフォルダーを比較…** で差分を表示します。ファイルの照合を停止した後も、再試行や一覧の出力ができます。

レポート、検索結果、グラフは別名で保存します。「ウィンドウ → 通知と容量レポート」から CSV を出力するときも、同じウィンドウの全タブで比較中の元ファイルを保護します。スキャンを確認できない場合は、読み込みが終わってから再試行してください。保存が終わってから画面を閉じます。**F1** で手順を確認できます。

![スキャン後の FileTree：サイドバーにページ、その隣にフォルダーツリー、右のスキャン概要に最大のフォルダーと整理できる項目](../docs/images/main_window_ja.png)

## 安全に空き容量を増やす

1. **スマートクリーンアップ**では、パス、リスク、サイズで絞り込めます。必要な容量は**空き容量を増やす**で設定します。
2. 項目ごと、またはグループ単位で選び、一覧の順にパス、サイズ、理由、リスクを確認します。**チェックを戻す**で最初の選択に戻せます。
3. 確認すると、項目はごみ箱（macOS と Linux ではゴミ箱）に移動します。

![確認表：各パスのリスクとサイズ、選択した項目の詳細](../Description/Intro/images/ja/10-review.png)

- **確認待ちに追加**で複数のツールから項目を集めます。リストから外してもファイルは残ります。メディアの一覧とサムネイルでは選択状態を引き継ぎます。
- 空き容量が増えるのは、**ごみ箱を空にした後**です。
- **Delete** は必ず先に確認します。システムとプログラムのフォルダーは 2 回確認し、Windows が管理するファイルは受け付けません。
- Windows と Linux では、復元できる項目なら移動後 30 秒間**元に戻す**を使えます。その後も FileTree を終了するまで、**編集 → 最近の操作…** から戻せます。
- **Shift+Delete** はごみ箱を使わず、元に戻せません。毎回確認し、承認した項目だけを削除します。スキャン後に変わった項目は残します。
- 提案、スケジュール、バックグラウンド監視が自動で何かを削除することはありません。

## コマンドライン

`je-file-tree-cli` はウィンドウなしでスキャンし、読み取りだけを行います。出力、比較、レポートはできますが、移動や削除はしません。

```bash
je-file-tree-cli scan D:\ --folders folders.csv --largest largest.csv --json tree.json
je-file-tree-cli scan D:\ --compare old.json --kind growth --limit 20 --csv growth.csv
je-file-tree-cli compare old.json tree.json --min-change 10M --limit 20 --csv changes.csv
je-file-tree-cli scan D:\ --json top-level.json --max-depth 1
je-file-tree-cli search D:\ --name "*.iso;*.zip" --min-size 1G --limit 20
je-file-tree-cli duplicates D:\Photos --min-size 10M
je-file-tree-cli cleanup C:\Users --policy policy.json
je-file-tree-cli budget D:\ --budget D:\Downloads=50G --budget D:\Videos=200G
je-file-tree-cli projects D:\Dev --sort generated --limit 20 --locations 10 --csv projects.csv --locations-csv paths.csv
je-file-tree-cli projects D:\Dev --sort reviewable --reviewable-only --locations 10 --locations-csv review.csv
je-file-tree-cli dev-tools C:\Users\demo --sort size --csv stores.csv
je-file-tree-cli compare before.json after.json --max-growth 1GiB --growth-budget dist=200MiB --html changes.html
```

「確認対象の容量」で並べ替えると、整理ルールに合うビルドデータが多いプロジェクトを探せます。「確認対象のみ」で対象パスを表示、出力できます。

`projects --locations 10` で、プロジェクトごとに容量の大きい Git と再生成可能なデータのパスを確認できます。`dev-tools` は各ツールの保存先を表示します。ビルド時は `--max-growth` で全体の増加量を制限できます。`--growth-budget dist=200MiB` は個別のフォルダー用です。上限を超えると終了コード `4` を返します。 **増加量の上限… → 上限ファイル → 名前を付けて保存…** で保存し、`--growth-file growth-limits.txt` で各ビルドに適用できます。

開発ツールの保存先をパスと保存先ごとの最小容量で絞り込み、一致した場所だけを出力できます。

`projects` または `dev-tools` に `--ci-summary` を付けると、パスを省いた JSON が 1 件だけ出力されます。CSV にはパスが残ります。 `scan --ci-summary --inventories` なら、1 回のスキャンで両方の合計を取得できます。 画面の整理設定を JSON に書き出し、`--policy cleanup-policy.json` を付けると、同じ確認ルールを適用できます。

「ファイル → エクスポート → プロジェクトとツールの使用量、パスなし」で、印刷用 HTML を共有できます。ツール名と容量を残し、プロジェクト名、パス、スキャン日時を省きます。

変化の一覧で複数のフォルダーを選び、**増加量の上限… → 上限を一括設定…** で同じ上限を指定できます。**F4** で問題のある行に移動します。

`compare --html changes.html` または `scan --compare old.json --changes-html changes.html` で比較レポートを保存できます。パス、保存日時、検索文字列を隠すには `compare --shared-html changes-shared.html` を使うか、**変更点** の **HTML を保存…** の横にあるメニューを開きます。初回のスキャンから `scan` や `compare` に `--ci-summary` を追加すると、端末にはパスを含まない 1 行の JSON サマリーが出力されます。スナップショットと CSV にはパスが残ります。

`compare` に `--breakdown` を付けると、各バイトを一度だけ集計します。`--kind growth --path-contains Photos` は、パスに Photos を含み、容量が増えた項目を探します。`--limit 20` で増減の大きい順に 20 件を表示し、`--csv changes.csv` で一致した全件を保存できます。
`scan --compare` でも `compare` と同じ条件で変更を絞り込み、`--csv` で保存できます。`scan --compare old.json` で比較する場合は、`--json today.json` のように別のファイル名で新しいスキャンを保存します。ファイル名が重複すると、スキャン前のエラーに該当するオプションが表示されます。開く前にスキャンファイルが置き換わった場合は、入力ファイルを確認してからもう一度比較してください。

CLI、`--open-scans`、`--open-changes` が読み込めるスキャンファイルを制限するには、`FILETREE_SCAN_INPUT_ROOT` にフォルダーの絶対パスを設定します。
コマンドの後に `--help` を付けるとオプションを確認できます。出力形式と終了コードは[使い方ガイド](../docs/guide_ja.md#コマンドライン)で説明しています。

`search --ci-summary` または `duplicates --ci-summary` でファイル名や検索語を含まない集計を出力できます。候補を読み取れなかった場合、確認済みの結果を残し、`complete` を `false` にして終了コード `1` を返します。

ビルドログを確認するには、`search` に `--contains "BUILD FAILED" --max-matches 0` を付けます。1 件以上の一致を必須にするには `--min-matches 1` を指定します。検索が完了し、件数が指定範囲外の場合は `4` を返します。

古いログの内容を検索するときは入力欄の横で文字コードを選ぶか、`search --contains` に `--encoding cp950` を追加します。UTF-8 または UTF-16 の BOM があれば優先します。ファイルを 1 件選ぶと、一覧の上に最初に一致した行番号が表示されます。行番号をクリックするか、選択した結果で Enter を押すと詳細が開きます。「内容をプレビュー」をオンにするとテキストを確認できます。検索結果を右クリックすると、選択したファイルのパスと行番号をコピーしたり、一致した全ファイルと最初の行番号を CSV に出力したりできます。コマンドラインでは `--line-number --csv matches.csv` を追加します。最初の一致箇所がプレビューの範囲外なら「最初の一致箇所へ」を押します。

フォルダーを指定してウィンドウを開くには、`je-file-tree D:\Projects` を実行します。 `je-file-tree --open-scans old.json today.json` で保存したスキャンを専用ウィンドウで比較できます。
`je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt` で、差分と増加量の上限の判定結果をまとめて開けます。
起動例は `je-file-tree --help`、端末での検索オプションは `je-file-tree-cli search --help` で確認できます。
`je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"` で、条件を入力した状態で検索タブを開けます。内容の入力欄で Enter を押すと、一覧のファイル内を検索します。

## キーボード ショートカット

| キー | 操作 |
|---|---|
| Ctrl+O | フォルダーを選択 |
| F5 | 再スキャン |
| Esc | スキャンを停止 |
| Ctrl+F | 検索 |
| Ctrl+K | コマンドやページを探す |
| Ctrl+T / Ctrl+W | スキャンタブを開く／閉じる |
| Backspace | 上のフォルダーを開く |
| Alt+Left / Alt+Right | 戻る／進む |
| Delete | 選択した項目をごみ箱に移動 |
| Shift+Delete | 選択した項目を完全に削除 |
| Ctrl+, | 設定 |
| F1 | 使い方 |
| Ctrl+Q | 終了 |

macOS では Ctrl の代わりに ⌘ を使い、再スキャンは ⌘R です。キーは**オプション → キーボード ショートカット…** で変更できます。

## 知っておきたいこと

- **読み取れないフォルダー**は専用のページに表示され、合計には含まれません。Windows では**管理者として再起動**すると、より多くのフォルダーを読み取れ、NTFS ドライブのスキャンも速くなります。
- **リンク**は一覧に出ますが、たどらないので二重に数えません。
- **サイズ**と**ディスク使用量**は異なります。ファイルはクラスター単位で領域を使い、圧縮ファイルは少なく、オンラインのみのファイルは領域を使いません。FileTree がオンラインのファイルをダウンロードすることはありません。
- **結果はスキャンした時点のものです。** 再スキャンするのは、指示したときか、**オプション → 変更を追跡**をオンにしたときだけです。フォルダーの前回の結果を保存し、次に開くときに変更された部分だけを読み取ることもできます（初期設定はオフ）。
- **データはコンピューターの外に出ません。** 自動で行う通信は、PyPI で新しいバージョンを 1 日 1 回確認することだけで、**オプション**でオフにできます。
- **うまく動かないときは**、**ヘルプ → 問題レポート…**で FileTree の記録を確認できます。パスと名前は省かれ、自動では送信されません。共有するかどうかは自分で決められます。

## FileTree と他のツールの比較

| ツール | 主な用途 |
|---|---|
| FileTree | 2 回のスキャンを比較して容量が増えたフォルダーを特定できます。空けたい容量（例 30 GB）を指定し、リスクの低い順に削除候補を確認できます。Windows では Steam や Epic のゲームをドライブ別に絞り込めます。 |
| WizTree | NTFS のマスターファイルテーブルを直接読み取り、大きなファイルやフォルダーを探せます。 |
| TreeSize Free | フォルダーをサイズ順に確認し、PDF レポートを出力できます。使用量の推移を比較するには Personal 以上が必要です。 |
| WinDirStat | ツリーマップ、サンバースト図、フレームグラフで使用量を確認し、ファイルの内容を比較して重複を探せます。 |

## さらに詳しく

- [使い方ガイド](../docs/guide_ja.md)：すべてのページ、ツール、設定を順に説明します。
- [ビルドガイド](../nuitka.ja.md)：単独で動くプログラムを作ります。
- [コア API](../docs/core-api.md) と[アーキテクチャ](../architecture.md)（英語）：Python から FileTree を使う、または開発に参加する方向けです。
- [更新記録](../docs/updates/README.md)：変更点と確認方法。

## セキュリティとライセンス

脆弱性は [SECURITY.md](../SECURITY.md) の手順に従って非公開で報告してください。FileTree は [MIT ライセンス](../LICENSE)で公開しています。
