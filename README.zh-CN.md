# Krita 插件维护仓库

[下载最新版本](https://github.com/nowaytouse/krita-plugins/releases/latest) · [可选的 Krita 配置](docs/PROFILE.md) · [上游版本清单](plugins.json) · [维护记录](CHANGELOG.md)

Krita 6 请选择 **fork**。上游原版保留作者发布的插件代码，部分仍依赖 PyQt5。两个版本使用同一插件标识，每个插件只需选一个。

| 插件 | Krita 6 维护版 | 上游原版 |
| --- | --- | --- |
| Pigment.O 选色与采样 | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-upstream.zip) |
| Timer Watch 时光沙漏 | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-upstream.zip) |
| Blender Layer Dev | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-upstream.zip) |
| Krita UI Redesign | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-fork.zip) | [下载](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-upstream.zip) |

先核对 [SHA256SUMS](https://github.com/nowaytouse/krita-plugins/releases/latest/download/SHA256SUMS)。导入会替换原插件文件夹，请先保存个人修改。在 Krita 打开「工具 → 脚本 → 导入 Python 插件」，选择 ZIP。重启后在「配置 Krita → Python 插件管理」启用，再次重启。从「设置 → 停靠面板」打开相应面板。

插件具有当前账户的权限。Blender Layer 使用 Python pickle 传输数据，请仅在可信设备上连接可信进程，保持本机回环地址，避免对外开放端口。

## 更新机制

Rust 工具使用滚动 nightly。运行环境需要 Git 2.46 以上和 rustup，测试归档需要 Python 3.11 以上。在仓库根目录运行以下命令。

| 命令 | 用途 |
| --- | --- |
| `cargo plugins check` | 核对上游提交，有变化或查询失败时返回非零状态 |
| `cargo plugins sync` | 获取变更，尝试套用补丁，在 `target/candidates/` 生成待审核的版本与清单 |
| `cargo plugins package` | 按审核通过的清单生成两种 ZIP 和校验值，输出到 `target/dist/` |
| `python3 tests/packages.py` | 检查压缩包、插件标识、源码语法和校验值 |

前三条命令都可以追加插件标识，例如 `cargo plugins sync pigment_o`。GitHub 每天检查一次上游，发现变化后自动构建候选并通过仓库议题提醒。审核代码和许可、在隔离的 Krita 中试用后再更新清单并发布。保持 Blender Layer 的 dev 分支。UI Redesign 的主分支已退回 PyQt5，所以维护版单独锁定 Qt 6 代码。自动检查不会改写本机的插件和配置。
