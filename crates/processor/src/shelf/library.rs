use anyhow::{Context, Result, bail, ensure};
use serde::Deserialize;
use std::{env, path::PathBuf, process::Command};

#[derive(Default, Deserialize)]
pub struct Library {
    #[serde(default)]
    pub total: usize,
    #[serde(default)]
    pub page: usize,
    #[serde(default)]
    pub pages: usize,
    pub rows: Vec<Item>,
    pub release: String,
    #[serde(default)]
    pub notes: String,
    #[serde(default)]
    pub hint: String,
    #[serde(default)]
    pub write_blocker: String,
    pub running: bool,
    pub repair: bool,
}

#[derive(Clone, Default, Deserialize)]
pub struct Item {
    #[serde(default)]
    pub labels: String,
    #[serde(default)]
    pub filename: String,
    #[serde(default)]
    pub category: String,
    #[serde(default)]
    pub params: std::collections::BTreeMap<String, String>,
    pub name: String,
    pub kind: String,
    pub status: String,
    pub url: String,
    pub version: String,
    pub pin: String,
    #[serde(default)]
    pub enabled: bool,
    #[serde(default)]
    pub preview: String,
    source: String,
}

impl Item {
    pub fn key(&self) -> String {
        if self.category.is_empty() {
            format!(
                "{}/{}",
                if self.plugin() { "plugin" } else { "pack" },
                self.name
            )
        } else {
            format!("{}/{}", self.kind, self.pin)
        }
    }
    pub fn matches(&self, query: &str) -> bool {
        let (name, desc, _) = self.label();
        let fields = [
            name,
            desc,
            &self.name,
            self.origin(),
            &self.url,
            self.badge().0,
            &self.labels,
        ]
        .join(" ")
        .to_lowercase();
        query
            .to_lowercase()
            .split_whitespace()
            .all(|word| fields.contains(word))
    }
    pub fn plugin(&self) -> bool {
        self.kind == "plugin"
    }

    pub fn label(&self) -> (&str, &str, u32) {
        match self.name.as_str() {
            "paintoppresets" => ("笔刷预设", "笔刷引擎参数和预设", 0x674ab1),
            "brushes" => ("笔尖", "笔刷形状素材", 0x13745c),
            "patterns" => ("纹理", "画布和笔刷纹理", 0x915022),
            "workspaces" => ("工作区", "面板与工具布局", 0x315bb3),
            "windowlayouts" => ("窗口布局", "窗口配置", 0x13745c),
            "gradients" => ("渐变", "颜色过渡", 0xa03c69),
            "palettes" => ("调色板", "颜色集合", 0x315bb3),
            "ai_diffusion" => ("AI Diffusion", "生成、局部重绘与放大", 0x6b51c5),
            "blender_layer2" => ("Blender Layer", "把 Blender 视图带进画布", 0xc15a23),
            "brush_variants" => ("Brush Variants", "生成笔刷参数变体", 0x167865),
            "comics_preview_docker" => ("Comics Preview", "在侧栏预览漫画页面", 0x315bb3),
            "krita-redesign" => ("Krita UI Redesign", "重排画布与工具面板", 0xa03c69),
            "pigment_o" => ("Pigment.O", "选色、采样与混色", 0xa23748),
            "shortcut_composer" => ("Shortcut Composer", "自定义快捷键与工具切换", 0x37616c),
            "timer_watch" => ("Timer Watch", "记录绘画时间", 0x915022),
            _ => (
                self.name.trim_end_matches(".bundle"),
                match self.kind.as_str() {
                    "web" => "作者发布包",
                    "head" => "Git 滚动版本",
                    "release" => "GitHub 发布包",
                    "manual" => "手动导入",
                    "shipped" => "Krita 内置",
                    "pool" => "共享素材库",
                    _ => "本地资源",
                },
                0x237a73,
            ),
        }
    }

    pub fn origin(&self) -> &str {
        if !self.source.is_empty() {
            return &self.source;
        }
        if let Some(url) = self.url.strip_prefix("https://") {
            return url.split('/').next().unwrap_or_default();
        }
        match self.kind.as_str() {
            "shipped" => "Krita",
            "pool" => "本地预设包重建",
            _ => "未关联上游",
        }
    }

    pub fn badge(&self) -> (&'static str, u32) {
        match self.status.as_str() {
            "current" => ("已是最新", 0x13745c),
            "indexed" => ("已索引", 0x13745c),
            "folder" => ("素材目录", 0x276382),
            "removed" => ("已移出", 0x696879),
            "broken" => ("文件异常", 0x953a32),
            "update" => ("可更新", 0x5a41bf),
            "local" => ("本地保留", 0xa45127),
            "pool" => ("共享库", 0x276382),
            "manual" => ("手动维护", 0x85502c),
            "tracked" => ("已托管", 0x33617d),
            "unreleased" => ("未发布", 0x865a25),
            "absent" => ("未安装", 0x666577),
            _ => ("待核实", 0x953a32),
        }
    }

    pub fn action(&self) -> Option<Job> {
        match (self.plugin(), self.status.as_str()) {
            (true, "absent") => Some(Job::Install(self.name.clone())),
            (true, "update") => Some(Job::Update(self.name.clone())),
            (true, "removed") => Some(Job::Restore(self.name.clone())),
            _ => None,
        }
    }
}

#[derive(Clone, PartialEq)]
pub enum Job {
    Browse(String),
    Read,
    Check,
    Verify,
    All,
    Install(String),
    Update(String),
    Toggle(String, bool),
    Uninstall(String),
    Restore(String),
    Repair,
    Passed,
    Reproduced,
    Resume,
    Export,
    Import,
    Diagnose,
}

impl Job {
    pub fn writes(&self) -> bool {
        !matches!(
            self,
            Self::Read | Self::Check | Self::Verify | Self::Diagnose | Self::Browse(_)
        )
    }
    pub fn title(&self) -> &'static str {
        match self {
            Self::Browse(_) => "浏览素材",
            Self::Read => "刷新本地",
            Self::Check => "检查更新",
            Self::Verify => "验证笔刷库",
            Self::All => "更新托管项",
            Self::Install(_) => "安装维护版",
            Self::Update(_) => "更新此插件",
            Self::Toggle(_, true) => "启用",
            Self::Toggle(_, false) => "停用",
            Self::Uninstall(_) => "卸载",
            Self::Restore(_) => "恢复插件",
            Self::Repair => "进入修复模式",
            Self::Passed => "未复现",
            Self::Reproduced => "仍复现",
            Self::Resume => "恢复启用状态",
            Self::Export => "导出配置",
            Self::Import => "导入配置",
            Self::Diagnose => "健康检查",
        }
    }

    pub fn run(&self) -> Result<(Option<Library>, String)> {
        let bin =
            env::current_exe()?.with_file_name(format!("krita-plugins{}", env::consts::EXE_SUFFIX));
        let dir = bin.parent().context("找不到应用目录")?;
        let root = if cfg!(windows) && dir.join("Resources").is_dir() {
            dir.join("Resources")
        } else if dir.ends_with("MacOS") {
            dir.parent().unwrap().join("Resources")
        } else {
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
        };
        let mut cmd = Command::new(bin);
        cmd.current_dir(root).env("KRITA_SHELF_VIEW", "1");
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        #[cfg(target_os = "macos")]
        cmd.env(
            "PATH",
            "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        );
        if let Self::Browse(request) = self {
            use std::io::Write;
            use std::process::Stdio;
            let mut python = Command::new(if cfg!(windows) {
                "python.exe"
            } else {
                "python3"
            });
            python.current_dir(cmd.get_current_dir().unwrap()).args([
                "-X",
                "utf8",
                "-I",
                "-B",
                "crates/processor/src/assets.py",
            ]);
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                python.creation_flags(0x08000000);
            }
            #[cfg(target_os = "macos")]
            python.env(
                "PATH",
                "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            );
            let mut child = python
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()?;
            let sent = child.stdin.take().unwrap().write_all(request.as_bytes());
            let out = child.wait_with_output()?;
            ensure!(
                out.status.success(),
                "{}",
                String::from_utf8_lossy(&out.stderr)
            );
            sent?;
            let page: Library = serde_json::from_slice(&out.stdout)?;
            let msg = format!(
                "{} 项素材 · 按类型和内容合并展示 · 原文件保持不变",
                page.total
            );
            return Ok((Some(page), msg));
        }
        match self {
            Self::Browse(_) => unreachable!(),
            Self::Read => cmd.arg("inventory"),
            Self::Check => cmd.args(["inventory", "--online"]),
            Self::Verify => cmd.args(["brushes", "verify"]).arg(resource_dir()?),
            Self::All => cmd.arg("update"),
            Self::Install(name) => cmd.arg("install").arg(name),
            Self::Update(name) => cmd.arg("update").arg(name),
            Self::Toggle(name, enable) => cmd
                .arg(if *enable { "enable" } else { "disable" })
                .arg(name),
            Self::Uninstall(name) => cmd.arg("uninstall").arg(name),
            Self::Restore(name) => cmd.arg("restore").arg(name),
            Self::Repair => cmd.arg("repair"),
            Self::Passed => cmd.arg("passed"),
            Self::Reproduced => cmd.arg("reproduced"),
            Self::Resume => cmd.arg("resume"),
            Self::Import => cmd.arg("import"),
            Self::Export => cmd.arg("export"),
            Self::Diagnose => cmd.arg("diagnose"),
        };
        let out = cmd
            .output()
            .context("找不到维护程序，请重新构建 Krita Shelf")?;
        if !out.status.success() {
            if String::from_utf8_lossy(&out.stderr).contains("API rate limit exceeded") {
                bail!("GitHub 请求次数已达上限，请检查 gh 登录状态或稍后重试。");
            }
            bail!(
                "{}\n{}",
                String::from_utf8_lossy(&out.stdout),
                String::from_utf8_lossy(&out.stderr)
            );
        }
        if matches!(self, Self::Read | Self::Check) {
            let lib: Library = serde_json::from_slice(&out.stdout)?;
            let log = if *self == Self::Read && !lib.write_blocker.is_empty() {
                "只读。请在 Krita 6 的工具 → 脚本中运行 Shelf · Allow / revoke one change，保持 Krita 打开并刷新。".into()
            } else if *self == Self::Read {
                "已读取本地资源。点击「检查更新」对比维护版和笔刷清单。".into()
            } else {
                let updates: Vec<_> = lib
                    .rows
                    .iter()
                    .filter(|i| i.status == "update")
                    .map(|i| i.name.as_str())
                    .collect();
                format!(
                    "维护版 {}   ·   可更新 {} 项   ·   手动维护和本地保留项不计入\n{}\n{}",
                    lib.release,
                    updates.len(),
                    updates.join("、"),
                    lib.notes
                )
            };
            return Ok((Some(lib), log));
        }
        let log = String::from_utf8_lossy(&out.stdout).into_owned();
        if self.writes() {
            let (lib, _) = Self::Read.run().context("写入完成，但重新读取资源失败")?;
            Ok((lib, log))
        } else {
            Ok((None, log))
        }
    }
}

pub fn resource_dir() -> Result<PathBuf> {
    #[cfg(windows)]
    return Ok(PathBuf::from(env::var_os("APPDATA").context("缺少 APPDATA")?).join("krita"));
    #[cfg(target_os = "macos")]
    Ok(PathBuf::from(env::var_os("HOME").context("缺少 HOME")?)
        .join("Library/Application Support/krita"))
}

pub fn validate_link(target: &str) -> Result<()> {
    let root = resource_dir()?;
    let path = std::path::Path::new(target);
    ensure!(
        target.starts_with("https://")
            || path == root
            || (path.parent() == Some(root.as_path())
                && path.is_dir()
                && path.canonicalize()?.starts_with(root.canonicalize()?))
            || (path == root.with_file_name("krita-plugin-maintenance") && path.is_dir()),
        "不支持此来源"
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_catalog_plugins_can_offer_single_writes() {
        let mut item = Item {
            enabled: false,
            preview: String::new(),
            name: "ink".into(),
            kind: "plugin".into(),
            status: "local".into(),
            url: String::new(),
            version: String::new(),
            pin: String::new(),
            source: String::new(),
            ..Default::default()
        };
        assert!(item.action().is_none());
        item.status = "absent".into();
        assert!(matches!(item.action(), Some(Job::Install(_))));
        item.status = "update".into();
        assert!(matches!(item.action(), Some(Job::Update(_))));
        item.kind = "web".into();
        assert!(item.action().is_none());
        assert!(validate_link("file:///tmp/test").is_err());
    }
}
