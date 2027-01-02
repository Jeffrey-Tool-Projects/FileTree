# FileTree

**工程师的磁盘空间分析工具**

在构建前后各扫描一次项目目录，对比 JSON 快照，找出占用空间变大的文件夹。
查看 Git 工作树、Docker 数据与软件包缓存的占用情况。在图形界面逐项审核，或用只读命令行导出报告。

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md) | [日本語](README_ja.md) | [한국어](README_ko.md)

[网站](https://jeffrey-tool-projects.github.io/FileTree/zh-CN/) | [使用指南](../docs/guide_zh-CN.md) | [下载](https://github.com/Jeffrey-Tool-Projects/FileTree/releases)

[![FileTree 操作动画：扫描逐步完成、扫描概览、方块图、清理建议，以及移动前的询问](../Description/Promo/Intro/preview_zh-CN.webp)](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_zh-CN.mp4)

[看完整的介绍视频](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/download/promo-videos/FileTree_intro_zh-CN.mp4)：73 秒，附字幕、没有声音。在 GitHub 上需要下载后播放。

[边看图解边播放 10 分钟完整教程](https://jeffrey-tool-projects.github.io/FileTree/guide/)（繁体中文） · [所有视频](https://github.com/Jeffrey-Tool-Projects/FileTree/releases/tag/promo-videos)

[100 段操作图解 PDF（繁体中文）](../Description/Promo/FileTree_100_Steps_zh-TW.pdf) 共 53 页，可点击目录跳转到各章，也能复制九条练习命令。

[九步图解 PDF（繁体中文）](../Description/Promo/Facebook/FileTree_9_Steps_zh-TW.pdf) 用一页说明如何检查一次构建。

## 可以做什么

- **看出空间用在哪里**：标明大小的文件夹树、四种图表、最大的 1,000 个文件，以及按文件类型和新旧统计的用量。
- **清理时知道理由**：每项建议都会说明它是什么、风险高低，以及删掉之后会怎样。
- **找出重复文件**：内容完全相同的文件，以及可以并排比较的相似照片、视频、音频和文档。
- **设定容量目标**，从低风险建议开始勾选，随时查看距离目标还差多少。
- **查看什么变大了**：和之前的扫描比较、跟踪文件夹的长期变化，或为文件夹设置容量上限。
- **搜索整个扫描结果**：按名称、大小、日期或类型搜索，例如 `size:>1GB ext:mp4,mkv`，再从找到的文件中搜索文字内容。
- **检查磁盘与应用程序**：磁盘健康状态、预计何时会满、已安装的应用程序，以及卸载程序后的残留数据。
- **整理文件**：重命名、移动、复制或归档成 ZIP，执行前都能预览每一个路径。
- **保存报告**：从窗口或命令行导出 CSV、JSON、Excel、HTML、PDF 和图片。在智能清理中按 **Ctrl+C** 可复制勾选的项目。

![方块图：每个文件是一个方块，颜色代表文件类型](../Description/Intro/images/zh-CN/05-chart.png)

界面支持英文、繁体中文、简体中文、日文和韩文，并提供浅色、深色和高对比度主题。

## 安装

### Windows：不需要 Python

1. 到 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 下载 `FileTree-<version>-windows-standalone.zip`。
2. 把 ZIP 文件**完整解压**。
3. 运行解压文件夹里的 `FileTree.exe`，其他文件要一起留在旁边。

也有 MSI 安装程序，会为所有用户把 FileTree 添加到“开始”菜单。

### Linux 与 macOS：不需要 Python

- **Linux（x86_64）**：从 [Releases](https://github.com/Jeffrey-Tool-Projects/FileTree/releases) 下载 AppImage，添加执行权限后运行。
- **macOS（Apple 芯片）**：下载 ZIP 并解压出 `FileTree.app`。这个程序没有 Developer ID 签名，也未经 Apple 公证，所以 macOS 会显示警告。

### 使用 Python

在 Windows、macOS 或 Linux 上需要 **Python 3.11 或更高版本**。

```bash
python -m pip install je_file_tree
je-file-tree
```

Windows 可以用 `py -3` 代替 `python`。从源代码运行请看[使用指南](../docs/guide_zh-CN.md#安装与更新)，自行编译独立程序请看[编译指南](../nuitka.zh-CN.md)。

## 开始使用

1. **选择要扫描的位置。** 点击磁盘、“下载”等快速访问卡片，或**选择文件夹…**，也可以把文件夹拖进窗口。
2. **看看扫描概览。** 一条长条显示最大的几个文件夹各占多少，下方的卡片会带你前往可清理的项目、重复文件、大文件和问题。点击“**大小**”即可在“**文件夹内容**”中查看扫描的根目录。
3. **往下查看。** 左侧是文件夹树，各页面列在侧边栏：**文件夹内容**、**图表**、**搜索**、**最大的文件**等。双击文件夹就能打开。在“**文件夹内容**”中按住 Ctrl 或 Shift 点击多个项目，再按 Delete，确认后即可移到回收站。

在 Windows 上可以直接粘贴很长的构建文件夹路径。用 `longpath:true` 查找其他程序可能无法打开的项目。

扫描可以随时停止。FileTree 会保留已读取的结果，并将扫描标记为不完整。遇到无法读取的文件夹时，“变化”会跳过该文件夹及其上级目录中无法确认的总量，仍会列出其他位置能确认的变化。

- **比较当前扫描。** 选择“文件 → 与之前保存的扫描比较…”。在“变化”页面点击“筛选…”，可按路径、变化类型或最小增减量缩小范围。点击“结束比较”可返回开始比较前的页面。在视图切换按钮上按 **Tab** 即可进入列表。 按 **Ctrl+C** 可复制选中的行，包括完整的文件夹名称。 点击“增量上限…”可设置整体或指定文件夹的增量上限。重新扫描同一位置时，FileTree 会再次检查。
- **比较两份扫描文件。** 按 **Ctrl+K**，搜索“查看两次扫描的变化”并按 **Enter**。将两份完整的 JSON 扫描文件拖入“比较多台电脑”，或点击“加入保存的扫描…”选择文件，再点击“查看两次扫描的变化…”。总览最多可并排显示 16 份扫描，加载后即可断开原磁盘。导入、重新计算或导出时点击“停止”，可保留上一次的表格。点击“增量上限…”可检查整体或单个文件夹是否超限，并将结果列入 HTML 报告。有多种检查结果时，可在报告中按状态筛选上限后再打印。
- **比较两个文件夹。** 选择**文件 → 比较两个文件夹…** 查看差异。停止验证文件内容后，仍可重新验证或导出列表。

报告、搜索结果和图表请另存为其他文件。从“窗口 → 通知与容量报表”导出 CSV 时，也会保护同一窗口各标签页正在比较的原文件。如果无法核对扫描文件，请等加载结束后重试。保存完成后再关闭标签页或对话框。按 **F1** 可查看步骤。

![扫描后的 FileTree：侧边栏列出各页面，旁边是文件夹树，右侧的扫描概览显示最大的文件夹与可清理的项目](../docs/images/main_window_zh-CN.png)

## 安全地释放空间

1. 在**智能清理**中按路径、风险或大小筛选建议。要设置容量目标，请打开**释放空间**。
2. 逐项或整组勾选，按列表顺序核对路径、大小、理由和风险。点击**还原勾选**回到审核开始时的勾选状态。
3. 确认后，项目会移到回收站（macOS 和 Linux 是废纸篓）。

![审核表：每个路径的风险和大小，以及所选项目的详细说明](../Description/Intro/images/zh-CN/10-review.png)

- 用**加入待审**汇总不同工具的建议。从待审清单移除项目，文件会留在原处。媒体列表和缩略图共用同一组选中项。
- **清空回收站之后**，空间才会真正释放。
- 按 **Delete** 一定会先询问。系统和程序文件夹会询问两次，由 Windows 管理的文件则会拒绝处理。
- 在 Windows 或 Linux 上移动后，只要项目能够还原，30 秒内都可以点击**恢复**；之后到**编辑 → 最近操作…**，关闭 FileTree 之前都能还原。
- **Shift+Delete** 不经过回收站，也无法恢复。它每次都会询问，只移除你同意的项目，扫描后有变动的项目会保留。
- 清理建议、计划和后台监视都不会自行移除任何东西。

## 命令行

`je-file-tree-cli` 不打开窗口就能扫描，而且只会读取：可以导出、比较和生成报告，但不会移动或删除文件。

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

按“可审查容量”排序，即可看出哪些项目积累了较多符合清理规则的构建数据。勾选“只列可审查项”，即可查看或导出这些路径。

用 `projects --locations 10` 找出各项目中占用空间最大的 Git 和可重建数据路径。用 `dev-tools` 查看各工具的存储位置。构建流程可用 `--max-growth` 限制整体增量，也可用 `--growth-budget dist=200MiB` 指定单个文件夹。退出码 `4` 表示超限。选择“增量上限… → 上限文件 → 将上限另存为…”，再用 `--growth-file growth-limits.txt` 在每次构建时沿用设置。

在“开发工具”中按路径和单个位置的最小容量筛选，仅导出匹配的缓存位置。

给 `projects` 或 `dev-tools` 加上 `--ci-summary`，终端只会输出一条不含路径的 JSON。CSV 仍保留路径。 用 `scan --ci-summary --inventories` 可在一次扫描中获得两组汇总。 将窗口中的清理设置导出为 JSON，命令行加上 `--policy cleanup-policy.json` 就能沿用相同的项目审查规则。

在“文件 → 导出”中选择“工程用量报表，隐藏路径”，即可分享可打印的 HTML。报表保留工具名称和容量，省略项目名称、路径及扫描时间。

在变化表中多选几个文件夹，点击“增量上限… → 批量设置上限…”即可设置相同的上限。按 **F4** 可定位问题。

用 `compare --html changes.html` 或 `scan --compare old.json --changes-html changes.html` 保存离线比较报告。要隐藏路径、保存时间和搜索文字，请用 `compare --shared-html changes-shared.html`，或在“变化”页展开“保存 HTML…”旁的菜单。从首次扫描开始，在 `scan` 或 `compare` 中加上 `--ci-summary`，终端只会输出一行不含路径的 JSON 摘要。快照和 CSV 仍会保留路径。

执行 `compare` 时可加上 `--breakdown`，让每个字节只计算一次。`--kind growth --path-contains Photos` 可找出路径包含 Photos 且容量增加的项目。`--limit 20` 显示增减幅度最大的 20 条，`--csv changes.csv` 保存所有符合条件的项目。
`scan --compare` 和 `compare` 都能使用相同条件筛选变化，并用 `--csv` 导出。用 `scan --compare old.json` 比较时，请用不同的文件名保存新扫描，例如 `--json today.json`。如果文件名冲突，扫描前的错误消息会列出相关参数。如果扫描文件在打开前被替换，请确认输入文件后重新比较。

如需限制命令行工具、`--open-scans` 和 `--open-changes` 可读取的扫描文件，请将 `FILETREE_SCAN_INPUT_ROOT` 设为文件夹的绝对路径。
在命令后面加上 `--help` 可以查看选项；输出格式和退出代码请看[使用指南](../docs/guide_zh-CN.md#命令行)。

使用 `search --ci-summary` 或 `duplicates --ci-summary` 可获取不含文件名和搜索文本的统计。漏读时保留已确认的结果，并将 `complete` 设为 `false`，返回退出码 `1`。

检查构建日志时，在 `search` 中加上 `--contains "BUILD FAILED" --max-matches 0`，就能在任一文件出现错误时报告。如果要求至少有一个文件匹配，可用 `--min-matches 1`。完整搜索的匹配数量不符合条件时返回 `4`。

搜索旧日志的内容时，可在文本框旁选择编码，或在 `search --contains` 后添加 `--encoding cp950`。带有 UTF-8 或 UTF-16 编码标记的文件按标记读取。选中一个文件后，列表上方会显示首次匹配的行号。点击行号或在该结果上按 Enter 打开“详细信息”，勾选“预览内容”即可查看文本。右键点击搜索结果，可以复制选中文件的路径和行号，或导出所有匹配文件及首次匹配的行号。命令行可加上 `--line-number --csv matches.csv`。如果首次匹配的内容在预览范围外，点击“查看匹配处”即可阅读该片段。

要直接打开窗口并扫描某个文件夹，请运行 `je-file-tree D:\Projects`。 执行 `je-file-tree --open-scans old.json today.json` 可以在独立窗口比较已保存的快照。
运行 `je-file-tree --open-changes old.json today.json --growth-file growth-limits.txt`，即可直接查看变化和增量上限的检查结果。
用 `je-file-tree --help` 查看启动示例，或用 `je-file-tree-cli search --help` 查看终端中的搜索选项。
运行 `je-file-tree --open-search Search --name "*.log" --contains "CACHE MISS"`，可打开已填好条件的“搜索”选项卡。在内容框中按 Enter 即可搜索列表中的文件。

## 键盘快捷键

| 按键 | 操作 |
|---|---|
| Ctrl+O | 选择文件夹 |
| F5 | 重新扫描 |
| Esc | 停止扫描 |
| Ctrl+F | 搜索 |
| Ctrl+K | 查找任何命令或页面 |
| Ctrl+T / Ctrl+W | 打开／关闭扫描标签页 |
| Backspace | 打开上一级文件夹 |
| Alt+Left / Alt+Right | 上一页／下一页 |
| Delete | 把选中的项目移到回收站 |
| Shift+Delete | 永久删除选中的项目 |
| Ctrl+, | 设置 |
| F1 | 使用说明 |
| Ctrl+Q | 退出 |

macOS 请用 ⌘ 代替 Ctrl，重新扫描是 ⌘R。按键可以在**选项 → 键盘快捷键…** 更改。

## 使用前先知道

- **无法读取的文件夹**会列在单独的页面，不会计入总量。在 Windows 上使用**以管理员身份重新启动**，可以读到更多文件夹，扫描 NTFS 磁盘也更快。
- **链接**会列出来，但不会跟随进去，所以不会重复计算。
- **大小**和**占用空间**并不相同：文件会占用完整的分配单元，压缩文件占得比较少，只存在云端的文件则不占空间。FileTree 不会下载云端文件。
- **结果是扫描当时的状态。** 只有在你要求时，或打开**选项 → 跟随变更**后，FileTree 才会重新扫描。也可以保留文件夹上次的结果，再次打开时只读取变动的部分；这项功能默认关闭。
- **数据都留在你的电脑。** 唯一会自动联网的是每天到 PyPI 检查新版本，可以在**选项**中关闭。
- **遇到问题时**，**帮助 → 问题报告…**会显示 FileTree 留下的记录，并隐藏路径与名称。数据不会自动发送，由你决定是否分享。

## FileTree 和同类工具怎么选？

| 工具 | 适用场景 |
|---|---|
| FileTree | 比较两次扫描，找出变大的文件夹。设置想释放的空间（例如 30 GB），按风险逐项查看清理建议。在 Windows 上还能按驱动器筛选 Steam 和 Epic 游戏。 |
| WizTree | 直接读取 NTFS 主文件表，找出大文件和文件夹。 |
| TreeSize Free | 按大小浏览文件夹，导出 PDF 报告。比较不同时间的用量需要 Personal 或更高版本。 |
| WinDirStat | 用矩形树图、旭日图或火焰图查看空间分布，也能比对文件内容找出重复文件。 |

## 进一步了解

- [使用指南](../docs/guide_zh-CN.md)：逐步说明每个页面、工具和设置。
- [编译指南](../nuitka.zh-CN.md)：制作独立运行的程序。
- [核心 API](../docs/core-api.md) 与[架构说明](../architecture.md)（英文）：在 Python 中使用 FileTree，或参与开发。
- [更新记录](../docs/updates/README.md)：改了什么，以及如何验证。

## 安全性与许可

发现安全漏洞时，请按照 [SECURITY.md](../SECURITY.md) 私下报告。FileTree 采用 [MIT 许可证](../LICENSE)。
