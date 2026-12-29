# Krita 插件维护仓库

**[Krita Shelf](docs/SHELF.md)** 是独立的 Rust + GPUI 桌面工具，支持 macOS 与 Windows。可以浏览笔刷预览、查看来源、安装与更新维护版、启停和恢复插件、检查资源库。修复模式可在 Krita 无法正常启动时使用。

[下载最新版本](https://github.com/nowaytouse/krita-plugins/releases/latest) · [可选的 Krita 配置](docs/PROFILE.md) · [上游版本清单](plugins.json) · [维护记录](CHANGELOG.md)

Krita 6 请选择 **fork**。上游原版保留作者发布的插件代码，部分仍依赖 PyQt5。两个版本使用同一插件标识，每个插件只需选一个。

**安装后用 30 秒试画** · [下载 Krita 6 笔刷变体维护版](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-fork.zip)，按下表后的步骤导入，无需安装 Shelf。

新建空白画布，从「设置 → 停靠面板」打开「笔刷变体」。选扁头笔刷画一笔，点两次「生成变体」，每次各画一笔。点「恢复原参数」后再画一笔，对比首尾两笔。中间的试画会保留在画布上。

| 插件 | Krita 6 维护版 | 上游原版 |
| --- | --- | --- |
| Pigment.O 选色与采样 | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-upstream.zip) |
| Timer Watch 时光沙漏 | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-upstream.zip) |
| Blender Layer Dev | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-upstream.zip) |
| Krita UI Redesign | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-upstream.zip) |
| [Shortcut Composer](https://github.com/wojtryb/Shortcut-Composer) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/shortcut_composer-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/shortcut_composer-upstream.zip) |
| [Comics Preview Docker](https://github.com/IchigoMilk/comics_preview_docker) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/comics_preview_docker-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/comics_preview_docker-upstream.zip) |
| [Brush Variants](https://github.com/KDE/krita/tree/master/plugins/python/mutator) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-upstream.zip) |
| [AI Diffusion](https://github.com/Acly/krita-ai-diffusion) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/ai_diffusion-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/ai_diffusion-upstream.zip) |

先核对 [SHA256SUMS](https://github.com/nowaytouse/krita-plugins/releases/latest/download/SHA256SUMS)。导入会替换原插件文件夹，请先保存个人修改。在 Krita 打开「工具 → 脚本 → 导入 Python 插件」，选择 ZIP。重启后在「配置 Krita → Python 插件管理」启用，再次重启。从「设置 → 停靠面板」打开相应面板。

插件具有当前账户的权限。Blender Layer 使用 Python pickle 传输数据，请仅在可信设备上连接可信进程，保持本机回环地址，避免对外开放端口。

## 新增插件用法

如需从源码构建，运行 `cargo plugins package` 后，在 `target/dist` 选择以下模块的 `-fork.zip`。完整构建需要 Python 3.11 以上和已登录的 GitHub CLI。

* `shortcut_composer` 在键盘快捷键中搜索 `Temporary eraser`，绑定空闲按键。长按擦除，松开恢复。环形菜单在「工具 → 脚本」中的 Shortcut Composer 配置。
* `brush_variants` 主线构建可先后为 A、B 生成变体，再分别切回各自预设点「恢复原参数」。每支保留首次变化前的参数，满 16 支时先恢复一支再新增。切换画布会清空记录。使用 v0.2.0 时请先恢复 A 再为 B 生成变体。关闭内置 Mutator 可避免重复面板。
* `comics_preview_docker` 打开漫画项目的 `comicConfig.json`，按项目阅读方向预览双页。仅加载项目内的 KRA 页面。
* `ai_diffusion` 提供 AI Image Diffusion 面板。维护版启动时不自动连接，默认关闭自动升级和 Civitai 查询。生成前需要自行选择服务。连接远端前先确认服务的数据处理方式。

## Windows 本机更新

Topgrade 默认冻结 Krita 更新，显式选择步骤也不会解冻。先预览，需要更新时再在 `[misc]` 下设置 `krita_updates = true`。Shelf 与 Topgrade 的锁不同，请勿同时运行。

使用 [Topgrade 的 Windows 原生步骤](https://github.com/nowaytouse/topgrade/blob/main/components/topgrade/profiles/windows/README.md#krita-plugins-and-brushes)。先运行 `topgrade --only windows_krita_resources --windows-profile-check-only` 检查，退出 Krita 后运行 `topgrade --only windows_krita_resources -y` 登记或更新已安装的维护版插件和笔刷。把 `"windows_krita_resources"` 加入现有 `[windows]` 下的 `profile_steps`，以后运行 `topgrade -y` 即可。Krita Next 应用本身由 `windows_krita_next` 单独维护。

该步骤使用默认资源目录 `%APPDATA%\krita`，保留本地修改。首次核对会下载对应的发布包。运行时无需克隆本仓库、安装 Python 或登录 GitHub CLI。

## macOS 本机更新

在可信的仓库根目录运行 `cargo plugins update`。需要 Python 3.11 以上和已登录的 GitHub CLI。把 [98-krita.toml](topgrade.d/98-krita.toml) 放到 `~/.config/topgrade.d/`，按需调整仓库路径后，`topgrade -y` 会自动执行该步骤。可单独运行 `topgrade -y --only custom_commands --custom-commands "Krita Plugins and Brushes"`。

首次运行识别与最新发布的 Fork 一致的本机插件。之后核对已安装文件、发布附件摘要和 SHA256SUMS，只用更新的 Fork 发布版替换已识别的插件。保留本地改动和无法识别的版本，不额外安装插件。

笔刷更新只处理已安装的同名包。公开下载地址由本地清单确定，主分支提供校验值。随应用分发的 4 个包以本机 `/Applications/krita.app` 为源，复制更新前验证签名。已有预设、笔尖或纹理的内容发生改变时停止替换，新增素材不能与已有资源同名冲突。Krita 运行时如有待应用更新会返回非零状态，退出后再运行。替换失败会回滚。若意外中断留下 `krita-plugin-maintenance/pending-update`，需先核对其中的原件。

本机登记的未发布维护版显示 `LOCAL FORK`。首次发布后按文件指纹接管。已发布的插件如果在后续发布中缺失，更新会报错。KDE Mutator 和 AI Diffusion 分别按源文件和正式发布包校验，同一发布标签下的附件被替换时会停止更新。

## 更新机制

Rust 工具使用滚动 nightly。运行环境需要 Git 2.46 以上和 rustup，测试归档需要 Python 3.11 以上。在仓库根目录运行以下命令。

| 命令 | 用途 |
| --- | --- |
| `cargo plugins check` | 核对上游提交，有变化或查询失败时返回非零状态 |
| `cargo plugins sync` | 获取变更，尝试套用补丁，在 `target/candidates/` 生成待审核的版本与清单 |
| `cargo plugins package` | 按审核通过的清单生成两种 ZIP 和校验值，输出到 `target/dist/` |
| `python3 tests/packages.py` | 检查压缩包、插件标识、源码语法和校验值 |

前三条命令都可以追加插件标识，例如 `cargo plugins sync pigment_o`。定时任务通过 `cargo plugins discover` 获取各 Git 分支的最新提交和补丁重放所需的前后两个版本。

### 自动发布

[自动更新任务](../../actions/workflows/upstream.yml) 每天北京时间 10:27 检查 6 个 Git 分支、KDE Mutator、AI Diffusion 正式包、5 个 GitHub 笔刷来源和 18 份作者公开下载，也可从 main 手动触发。使用三方合并重放补丁。Blender Layer 继续跟踪 dev，UI Redesign 的维护版保留 Qt 6 基线。手动来源和改名的笔刷包需另行确认。

有变化时先运行处理器与更新事务测试，检查许可证、Python 语法和维护版关键行为，用固定版本的 Krita 6 导入器逐包验证，再隔离测试画布回调。自动检查不能覆盖所有交互和上游代码风险，请只启用可信来源的插件。

验证通过后，独立任务将主分支和补丁版本标签一起推送，核对草稿附件的摘要后再正式发布。上传中断且主分支仍指向这次自动提交时，下次沿用原标签重试。没有变化不发版。失败时只维护一条含日志链接的议题，解决冲突或修复验证问题后可重新触发，成功后自动关闭议题。本机 Topgrade 继续只安装已发布的维护版插件。

## 笔刷来源与版本检查

[笔刷来源清单](brushes.json) 只收录公开来源与校验信息。笔刷文件、私有修改和使用记录留在本机。

- `cargo plugins brushes` 离线验证清单。
- `cargo plugins brushes "/path/to/krita"` 离线检查目录第一层的普通 `.bundle` 文件。按文件名匹配，逐个计算 SHA-256。只汇总未收录的文件数量。匹配到的文件可能尚未在 Krita 中启用。
- `cargo plugins brushes --check` 使用已登录的 GitHub CLI 核对最新发布的标签和附件标识，或默认分支的提交。同时核对作者直链或 ZIP 内指定文件。每日工作流中，无法验证的作者下载会显示警告并保留原校验值，其他来源继续更新。来源发生变化或查询失败会返回非零状态。分支变化可能只涉及文档。

`MATCH` 表示文件和清单中的原版一致。`DIFFERENT` 可能来自本地修复或不同版本。两者都属于离线检查结果，检查成功时返回零。`MANUAL` 只提供作者或项目线索，需要人工核对。检查不会安装、覆盖笔刷或上传本机清单。

新增来源前请从作者处核实授权，在独立资源库中比较预设、依赖和笔触，再更新发布标识或提交号及原版文件摘要。保留倾斜、左右手等不同变体。

需要登录、付费或无法可靠确认版本的资源不会从第三方镜像下载。可将合法取得的完整同名 `.bundle` 放入 `~/Library/Application Support/krita-plugin-maintenance/incoming/`，下次更新会检查并应用通过验证的增量。保留输入文件，已处理的相同内容不会重复安装。没有当前同名包的文件不会自动安装。

作者下载固定到清单内的具体文件。下载链接或版本文件名变化需重新确认。拆分包按还原后的文件内容识别。部分作者原包存在失效的清单引用，保留本机已经修复的版本，新下载缺件时不会自动删掉引用。

### 本机共享笔尖和纹理

已拆分的包获得兼容更新时，更新器在临时目录重建整套预设和共享库，逐项还原比对后只替换变化的文件。现有共享素材必须保留。安装后重新检查资源库，失败时连同更新记录一起回滚。仅在首次拆分或独立导出时需要手动运行下列命令。

需要 Python 3.11 或更高版本。输出到 Krita 资源目录以外的新目录。

```sh
cargo plugins brushes split stage A.bundle B.bundle
cargo plugins brushes rebuild next stage updates/A.bundle
cargo plugins brushes join standalone next/A.bundle next/B.bundle
```

已建立索引后，退出 Krita，运行 `cargo plugins brushes verify DIR`。它会检查索引中散装笔尖、纹理和预设的文件是否存在，核验共享引用的文件摘要和共享库启用状态。笔触效果需要单独验证。

`split` 保留预设原始字节，将笔尖和纹理集中到 `Krita_Shared.bundle`。同路径且内容完全一致的素材只存一份，同名冲突的版本各自留在原包。使用时同时启用共享库和所需的预设包。要单独使用某个包，可用 `join` 恢复原始成员，ZIP 容器字节可能变化。

`rebuild` 自动查找已拆分的预设包，检查共享素材的 SHA-256，可按准确文件名替换已审核的新版。重新生成整套文件并验证能还原后才输出。目录检查的 `LOCAL` 只标记共享库保留文件名。

先在含散装笔尖的完整副本上验证。仅复制索引可能引发备用笔尖错误。旧包已建索引时，先退出 Krita，在测试目录移出旧包，启动并退出一次，再放入新包，避免索引残留。切换前核对标签、变体和笔触，验证完成前保留原始素材。生成物只留本机。
