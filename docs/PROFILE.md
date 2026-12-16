# Krita 6 配置模板 · Optional profile

在仓库根目录打开交互式终端，运行以下命令。首次构建需要 Rust 和 Cargo。

Run this command in an interactive terminal at the repository root with Rust and Cargo installed.

```sh
cargo plugins profile
```

看到提示后，手动输入以下公开口令。输入时终端不会显示字符。

Enter this public password when prompted. Typing is hidden.

```text
Krita-Palette-6
```

## 导出和使用

- 程序在本地解锁内置模板，导出到 `target/profile/kritarc`。已有同名文件时请先移走。插件安装和更新不会自动解锁或应用模板。
- 模板包含 94 项偏好，涵盖画笔预设、笔画平滑、工具面板、填充、选区、保存和部分插件。已排除画笔文件、窗口布局、历史记录、路径、设备信息和连接参数。口令公开，只用于手动确认，不能保护隐私。
- 如果原来使用浮动工具，重启后可在「设置 → 停靠面板」中打开工具箱和工具选项，拖到画笔预设旁边。模板不覆盖已有工作区。
- 退出 Krita 后再合并。macOS 上已有的配置位于 `~/Library/Preferences/kritarc`。先保留原件，再把所需设置合入同名分组。无分组的设置要放在第一个组标题之前。不要用模板覆盖整份现有配置。插件需要单独安装和启用。
- 导出文件是明文。使用后可以删除，清理 Cargo 构建目录也会移除它。

## Export and use

- The command unlocks the embedded template locally and writes `target/profile/kritarc`. Move an earlier export first. Plugin installs and updates never unlock or apply the template.
- The 94 preferences cover brush presets, smoothing, tool panels, fill, selection, saving and plugins. Brush files, window layouts, history, paths, device and connection details are excluded. The password is public.
- If you previously used floating tools, reopen Toolbox and Tool Options under Settings → Dockers after restarting. Dock them beside Brush Presets. The template leaves saved workspaces intact.
- Quit Krita before merging. On macOS, keep a copy of `~/Library/Preferences/kritarc` and merge selected entries into matching sections. Keep ungrouped settings above the first section header. Avoid replacing the entire file. Plugins must be installed and enabled separately.
- The export is plaintext. Delete it when finished. Cleaning the Cargo build directory also removes it.
