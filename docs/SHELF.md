# Krita Shelf

Independent desktop client for Linux, Windows and macOS. The Rust + GPUI client calls the same local processor as the CLI. The Windows Topgrade step is a separate native implementation that shares receipt data. Run one maintenance tool at a time.

Maintained plugins require Krita 6 with PyQt6. Check the version in Krita and confirm that Python Plugin Manager is available. Verify the active resource folder in Krita before making changes, especially when multiple builds share settings. System Python runs Shelf helpers and cannot confirm Krita plugin support.

## Allow one plugin change on Windows or Linux

Start read-only. Use a trusted build of Shelf and its matching **Shelf-Trial.zip**. The bridge is optional for browsing. If embedded Python lacks SQLite (including the official 6.0.5 Linux AppImage), brush trials stay disabled. Plugin confirmation works independently. This preview targets the standard Windows installation under Program Files, native Linux at `/usr/bin/krita` or `/usr/local/bin/krita`, and regular Linux AppImages with default XDG locations. Flatpak, Store, portable builds, custom paths and shared profiles are outside this workflow.

1. Check **Help → About Krita** and **Open Resource Folder**. Stop if another Krita installation uses the same profile or you are unsure. Import the ZIP via **Tools → Scripts → Import Python Plugin from File**, enable **Shelf Trial** in Python Plugin Manager and restart Krita.
2. Run **Tools → Scripts → Shelf · Allow / revoke one change**. Compare the displayed executable, resources and settings with your installation. Confirm only for an exclusive Krita 6 profile. Run the action again to revoke or clear an old request.
3. Keep Krita open. Refresh Shelf, select a plugin and confirm one operation within three minutes. Save your work and exit Krita normally when prompted. Shelf never closes Krita. If the request expires, refresh and start again.
4. Install and restore leave plugins disabled. Check the source before granting a separate enable operation. Update preserves activation. Uninstall moves the managed copy to quarantine for offline restore. Local edits, conflicting descriptors, a restarted host or changed profile stop the operation.

Windows requires the machine-wide Krita 6 x64 installer registration and uninstaller at the standard Program Files location. A portable copy alone does not qualify. Use Krita’s own Python Plugin Manager for local or modified plugins. If the three-minute window expires before a change, reopen Krita and grant a new permission.

The bridge reports the running host and PyQt6 binding. Shelf checks the live process, executable and profile again under its maintenance lock. Your confirmation covers other installations that are offline and cannot be detected reliably. This local consent assumes trusted software running as your user. It cannot protect against another program with the same permissions.

Linux compares XDG and Flatpak candidates. Descriptor counts do not establish loading. Run `./krita-plugins diagnose` from the extracted package to check readiness without a display. For single-plugin CLI operations keep Krita open until the terminal asks you to close it. Bulk maintenance and repair below remain macOS-only in Shelf.

## Build and launch

Use Rust nightly and Python 3.11 or newer. Shelf uses public GitHub downloads without a login. Direct CLI updates and plugin packaging still use authenticated GitHub CLI. Install Xcode on macOS or the MSVC build tools and Windows SDK on Windows. Build in the checkout root.

| Platform | Build | Launch |
| --- | --- | --- |
| Linux | `python3 -I -B scripts/stage-linux.py` | Extract `target/Krita-Shelf-Linux.tar.gz` and run `./krita-shelf` inside `Krita Shelf` |
| macOS | `sh scripts/build-shelf.sh` | `target/Krita Shelf.app` |
| Windows, PowerShell 7 | `./scripts/build-shelf.ps1` | `target/Krita Shelf/krita-shelf.exe` |

For Linux, the [hosted build](../.github/workflows/build.yml) lists Ubuntu build dependencies. Both X11 and Wayland are compiled. Keep both executables and Resources together, with Python 3.11+ on PATH. The desktop needs a graphical session and compatible graphics drivers.

On Windows the build also produces `target/Krita-Shelf-Windows.zip` and prints its SHA-256. Extract the entire folder before launching `krita-shelf.exe`. The archive contains the two executables, their resources and the optional trial plugin. It does not include Python or GitHub CLI. This is a local build, not a v0.2.0 release asset.

Keep the Windows executables and Resources together. Close both Shelf programs before rebuilding. If a file replacement fails, staging tries to restore the previous set. If another process changes or locks a published file during recovery, check the reported `target/.shelf-rollback-*` directory for retained copies before retrying. The macOS build has a local ad hoc signature. Rebuild after changing the packaged catalog or processor. The app reads the default Krita resource directory and refuses a conflicting custom resource path. On Windows, the standard distribution source for built-in bundles is under `%ProgramFiles%\Krita (x64)\share\krita\bundles`. Missing distribution sources stay local.

## 日常使用

启动时只读取本机。点「检查更新」比较 GitHub 维护版及审核过的笔刷清单。作者网页、维护版、手动维护、本地保留与未安装分别展示。笔刷缩略图来自本地包内的 preview.png。素材页提供笔刷预设、笔尖、纹理、调色板、渐变、工作区和窗口布局的目录入口。文件计数不代表 Krita 已启用的资源数量。

「发现素材」按页只读打开 Krita 的 `resourcecache.sqlite`。默认交错展示不同类型和来源，也可以按名称、来源或最近收录排序。最近收录按本机索引编号排列，重建索引后顺序可能变化。相同类型和内容摘要的素材合并展示，保留原文件及引用。

- 按 ⌘F 或 Ctrl+F 搜索名称、文件名、标签和来源。空格分开的词需要全部匹配，输入后自动筛选。点击标签可精确筛选。
- 点卡片打开详情，用左右方向键切换当前页的预览。点「浏览同包素材」或笔刷包的「浏览内容」后，可用「返回」回到原来的分类和搜索页。
- 点心形收藏，在「我的收藏」切换素材、笔刷包、插件和资源目录。收藏只写入本机维护目录的 `shelf-stars.json`。
- 首次获取笔刷时，先退出 Krita，在「笔刷包」选「可安装」，查看作者和来源后点「获取并安装笔刷包」。程序取用随 Shelf 打包的清单版本，核对摘要、内部引用和本地文件冲突。启动 Krita 完成索引后，在 Shelf 刷新本地。批量更新不会主动下载所有未安装的包。
- 「仅查看来源」表示当前清单版本有缺件或资源摘要不一致，不能单独安装。该限制按文件摘要匹配，不修改已安装的笔刷包。清单换成新版本后仍需通过安装校验。

检查更新后点「详情」可看待更新项和维护版发布说明。入口与安装指纹的检查结果不能保证插件能在当前 Python 或 Qt 中加载。

在笔刷预设上点「设为对比基准」，再选另一支，看能核验的标量参数差异。曲线、纹理和嵌入资源仍可能改变笔触。试画需要 Krita 6 和可选的 Shelf Trial。通过「工具 → 脚本 → 从文件导入 Python 插件」导入构建产生的 `Shelf-Trial.zip`（macOS 在 target 下，Windows 与 exe 同目录），启用并重启。Shelf 点「试画」后在 Krita 执行「工具 → 脚本 → Shelf 试画」。插件只在手动执行时读取本机选择，按名称和文件名匹配并新建 1280 × 800 画布。重名且文件名也相同时仍取决于 Krita 的资源选择。

先保存作品、退出 Krita、刷新本地状态，再进行安装或修改插件。不要同时运行 Topgrade。常用操作也能通过 `cargo plugins` 执行。

| 操作 | 参数 | 行为 |
| --- | --- | --- |
| 清单与更新 | `inventory [--online]`、`update [MODULE]` | 单插件更新不处理笔刷。批量更新复用收件箱和共享素材重建 |
| 安装 | `install MODULE` | 限清单内维护版。首次安装停用，已有受管插件更新保留开关。描述文件和入口检查不能证明插件可加载 |
| 获取笔刷包 | `install-brush 'NAME.bundle'` | 校验清单来源，只安装指定的新包，不覆盖已有文件。当前仅支持 macOS |
| 启停 | `enable MODULE`、`disable MODULE` | 只改 kritarc 的 [python] 开关，下次启动生效 |
| 卸载与还原 | `uninstall MODULE`、`restore MODULE` | 核对安装指纹后移入维护目录 removed，保留设置。还原后保持停用 |
| 修复模式 | `repair`、`resume` | 记录已启用的用户目录插件并停用，测试后恢复。按 X-KDE-Library 识别目录或单文件入口。描述不完整、入口不明确或标识重复时停止写入。修复期间暂停 Shelf 更新 |
| 分组排查 | `passed`、`reproduced` | 重启复测同一步骤，退出后刷新，反馈「未复现」或「仍复现」。每轮只启用初始集合的一部分，随时可恢复 |
| 健康检查 | `diagnose` | 比较散装资源内容，检查已有共享库。macOS 额外在本地分析最多五份 Krita 崩溃报告 |
| 跨设备配置 | `export`、`import` | 只交换清单中插件的开关。导出替换维护目录的 plugin-profile.json，复制到另一台机器后导入。仅导入可信文件 |

MODULE 为清单中的模块名，例如 `timer_watch`。维护目录在默认资源目录旁，名为 `krita-plugin-maintenance`。macOS 使用 `~/Library/Application Support`，Windows 使用 `%APPDATA%`。配置开关读取 macOS 的 `~/Library/Preferences/kritarc` 或 Windows 的 `%LOCALAPPDATA%\kritarc`。个人路径、作品和插件密钥不会随开关导出。完整的可选模板仍通过[手动解锁](PROFILE.md)提供。

修复模式适合排除 Python 插件影响。用空白画布重复同样的操作，再退出 Krita 并恢复启用状态。如果停用后仍能复现，请检查 Krita、Qt 和系统调用栈。遇到中断遗留的 pending-update 时先核对其中的原件，程序会拒绝继续写入。

分组排查假设问题由单个插件稳定触发。间歇故障、多插件交互和本体崩溃需要单独验证。健康检查里的同名符号仅供定位。不要把候选当成已确认的原因。

## Public catalog

Browse [plugin origins and licenses](../THIRD_PARTY_NOTICES.md) and [brush sources](../brushes.json) or [submit a resource](https://github.com/nowaytouse/krita-plugins/issues/new?template=material.yml). The form opens a public issue. Only share public links. Before adding a source, verify the author's origin, license, attribution, redistribution and modification rights, exact revision or checksum, and supported Krita versions. Keep uncertain assets link-only. Submission never triggers an install or a build.

## Native crash investigation

The [native patch](../upstream/krita-mime-null-guards.patch) guards the [clipboard](https://github.com/KDE/krita/blob/6f07a90/libs/ui/kis_clipboard.cc) and [layer MIME export](https://github.com/KDE/krita/blob/6f07a90/libs/ui/kis_mimedata.cpp) paths. It does not address window destruction. The [native regression workflow](../.github/workflows/native.yml) first checks both patches against a single upstream revision. Weekly builds use that revision. Manual builds reproduce the affected 6f07a90 checkout. A conflict requires review, including checking for an upstream fix.

Install CMake, Ninja and shared-mime-info with Homebrew. Use a disposable macOS build directory with the source checkout in `krita/`. Apply both `upstream/krita-*.patch` files inside that checkout with Git and run `bash /path/to/scripts/native-check.sh` in its parent. The build fetches KDE's Qt 6 dependencies, compiles Krita and runs the clipboard suite offscreen in an isolated home. Test actual Cocoa pasteboard behavior, layer dragging and application exit separately before deployment. Shelf and Topgrade leave the installed application and its publisher checks intact. A signed upstream download will only contain these changes once upstream includes them.
