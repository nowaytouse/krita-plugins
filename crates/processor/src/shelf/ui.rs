use super::library::{self, Item, Job, Library};
mod art;
use art::*;
use gallery::{SORTS, TYPES};
mod store;
const ASSETS: usize = 5;
use gpui::{prelude::*, *};
use std::sync::Arc;
mod gallery;

const INK: u32 = 0x202034;
const MUTED: u32 = 0x656579;
const LINE: u32 = 0xe5e4ec;
const VIOLET: u32 = 0x6047d8;
const TINT: u32 = 0xf0edff;

#[derive(Default)]
struct Shelf {
    gallery: gallery::Gallery,
    library: Library,
    tab: usize,
    selected: Option<usize>,
    tools: bool,
    stale: bool,
    parameters: bool,
    sorting: bool,
    scope: usize,
    scroll: ScrollHandle,
    focus: Option<FocusHandle>,
    busy: Option<Job>,
    message: String,
    failed: bool,
    expanded: bool,
}

fn row() -> Div {
    div().flex().items_center().gap_2()
}
fn column() -> Div {
    div().flex().flex_col().min_w_0().min_h_0()
}
fn muted(text: impl Into<SharedString>) -> Div {
    div()
        .text_color(rgb(MUTED))
        .text_size(px(13.))
        .child(text.into())
}
fn button(id: &'static str, text: &str, primary: bool) -> Stateful<Div> {
    row()
        .id(id)
        .flex_shrink_0()
        .h_9()
        .px_3()
        .text_size(px(13.))
        .rounded_lg()
        .justify_center()
        .font_weight(FontWeight::SEMIBOLD)
        .cursor_pointer()
        .bg(rgb(if primary { VIOLET } else { 0xf1f1f6 }))
        .text_color(rgb(if primary { 0xffffff } else { INK }))
        .hover(move |d| d.bg(rgb(if primary { 0x5137b4 } else { LINE })))
        .child(text.to_string())
}

fn tile(item: &Item, side: f32) -> Div {
    if let Some(pic) = &item.preview {
        return row().size(px(side)).flex_shrink_0().justify_center().child(
            img(pic.clone())
                .size_full()
                .object_fit(ObjectFit::Contain)
                .rounded_md(),
        );
    }
    let (_, _, color) = item.label();
    let glyph = if item.plugin() {
        plugin_icon(&item.name)
    } else if item.kind == "folder" {
        FOLDER
    } else if !item.category.is_empty() {
        BRUSH
    } else {
        PACK
    };
    row()
        .size(px(side))
        .flex_shrink_0()
        .justify_center()
        .rounded_lg()
        .bg(Hsla::from(rgb(color)).opacity(0.09))
        .child(icon(glyph, (side * 0.52).min(44.), color))
}

fn matches_tab(item: &Item, tab: usize) -> bool {
    match tab {
        0 => item.plugin(),
        1 => !item.plugin() && item.kind != "folder",
        2 => item.status == "update",
        4 => item.kind == "folder",
        ASSETS => false,
        _ => matches!(item.status.as_str(), "local" | "manual"),
    }
}

impl Shelf {
    fn start(&mut self, job: Job, cx: &mut Context<Self>) {
        if self.busy.is_some() {
            return;
        }

        self.busy = Some(job.clone());
        self.expanded = false;
        self.failed = false;
        self.message = if cfg!(windows) && job.writes() {
            "请保存作品并正常退出 Krita，随后自动执行本次操作。再次运行授权命令可撤销。".into()
        } else {
            format!("正在{}…", job.title())
        };
        cx.notify();
        let task = cx.background_executor().spawn(async move { job.run() });
        cx.spawn(async move |this, cx| {
            let result = task.await;
            let _ = this.update(cx, |s, cx| {
                let job = s.busy.take().unwrap();
                match result {
                    Ok((library, message)) => {
                        if let Some(lib) = library {
                            if s.tab != ASSETS {
                                let old = s
                                    .selected
                                    .and_then(|i| s.library.rows.get(i))
                                    .map(Item::key);
                                s.selected = old.and_then(|id| {
                                    lib.rows.iter().position(|i| i.key() == id && s.visible(i))
                                });
                            }
                            s.library = lib;
                            s.stale = false;
                        } else if job.writes() {
                            s.stale = true;
                        }
                        s.failed = s.stale && job.writes();
                        s.message = if s.failed {
                            message
                        } else if message.lines().any(|line| line.starts_with("SKIPPED ")) {
                            format!("{}部分完成，请检查跳过的项目。\n{}", job.title(), message)
                        } else if matches!(job, Job::Install(_) | Job::Update(_) | Job::All) {
                            let updated = message
                                .lines()
                                .filter(|line| line.starts_with("UPDATED "))
                                .count();
                            let local = message
                                .lines()
                                .filter(|line| line.starts_with("LOCAL "))
                                .count();
                            format!("已写入 {updated} 项，保留本地 {local} 项。\n{message}")
                        } else if job == Job::Export {
                            format!("已导出开关到维护目录的 plugin-profile.json。\n{message}")
                        } else if job.writes() {
                            format!("{}完成。下次启动 Krita 时生效。\n{}", job.title(), message)
                        } else {
                            message
                        };
                        s.expanded = job.writes() || matches!(job, Job::Verify | Job::Diagnose);
                        if s.tab == ASSETS && job.writes() {
                            s.browse(0, cx);
                        }
                    }
                    Err(err) => {
                        if job.writes() || matches!(job, Job::Read | Job::Check) {
                            s.stale = true;
                        }
                        s.failed = true;
                        s.expanded = true;
                        s.message = format!("{}失败，请刷新本地后核实。\n{err:#}", job.title());
                    }
                }
                cx.notify();
            });
        })
        .detach();
    }
    fn action(
        &self,
        id: &'static str,
        job: Job,
        primary: bool,
        cx: &Context<Self>,
    ) -> Stateful<Div> {
        let btn = button(id, job.title(), primary);
        if self.busy.is_some()
            || (job.writes()
                && (self.stale
                    || self.library.rows.is_empty()
                    || (!cfg!(windows) && self.library.running)
                    || !self.library.write_blocker.is_empty()
                    || (cfg!(windows)
                        && !matches!(
                            job,
                            Job::Install(_)
                                | Job::Update(_)
                                | Job::Toggle(_, _)
                                | Job::Uninstall(_)
                                | Job::Restore(_)
                        ))))
            || (self.library.repair
                && job.writes()
                && !matches!(job, Job::Resume | Job::Passed | Job::Reproduced))
        {
            return btn.opacity(0.45).cursor_default();
        }
        btn.on_click(cx.listener(move |this,_,window,cx| {
            if !job.writes() { this.start(job.clone(),cx); return; }
            let detail = match &job {
                Job::Install(name) => format!("从维护版发布页下载并安装 {name}。首次安装保持停用，请确认来源和 Krita 6 兼容性后再启用。"),
                Job::InstallBrush(name) => format!("从清单指定的来源下载 {name}，校验后安装。若与现有资源冲突，将停止安装。下次启动 Krita 后刷新素材库。"),
                Job::Toggle(name,_) => format!("{} {name}。设置在 Krita 下次启动时生效。",job.title()),
                Job::Uninstall(name) => format!("停用 {name}，移出加载目录。保留设置和恢复文件，稍后可恢复。"),
                Job::Restore(name) => format!("将 {name} 还原至插件目录，保持停用。"),
                Job::Repair => "暂时关闭资源目录中已启用的 Python 插件。请重新启动 Krita 测试，退出后再恢复。".into(),
                Job::Resume => "还原修复前启用的插件。".into(),
                Job::Passed | Job::Reproduced => format!("本轮测试{}。将按单个故障插件假设分组启用，请重启 Krita 重试相同步骤。",job.title()),
                Job::Export => "仅导出清单中已安装插件的开关，替换维护目录下的 plugin-profile.json。".into(),
                Job::Import => "从维护目录的 plugin-profile.json 应用开关，可能启用已安装的 Python 代码。请先确认文件来源。".into(),
                Job::Update(name) => format!("只更新 {name}。若检测到本地改动，将保留现有文件。"),
                _ => "更新已安装的维护版插件和笔刷，处理收件箱，并按需重建共享库。不会安装缺少的插件。".into(),
            };
            let detail = if cfg!(windows) {
                format!("{detail}\n继续后请保存作品并正常退出 Krita。仅本次操作有效。")
            } else { detail };
            let answer = window.prompt(PromptLevel::Info, job.title(), Some(&detail),
                &[PromptButton::ok("继续"),PromptButton::cancel("取消")],cx);
            let job = job.clone();
            cx.spawn(async move |this,cx| {
                if let Ok(0) = answer.await {
                    let _ = this.update(cx, |this,cx| this.start(job,cx));
                }
            }).detach();
        }))
    }

    fn link(id: &'static str, title: &str, url: String, cx: &Context<Self>) -> Stateful<Div> {
        button(id, title, false).on_click(cx.listener(move |this, _, _, cx| {
            if let Err(err) = library::validate_link(&url) {
                this.message = err.to_string();
                this.failed = true;
                cx.notify();
            } else if url.starts_with("https://") {
                cx.open_url(&url);
            } else {
                cx.open_with_system(std::path::Path::new(&url));
            }
        }))
    }

    fn details(&self, item: &Item, cx: &Context<Self>) -> Div {
        let (_, description, _) = item.label();
        let (status, color) = item.badge();
        if !item.category.is_empty() {
            return column()
                .flex_shrink_0()
                .w_full()
                .gap_3()
                .child(
                    row()
                        .rounded_xl()
                        .bg(rgb(0xf5f5f9))
                        .h(px(182.))
                        .justify_center()
                        .child(tile(item, 158.)),
                )
                .child(
                    row()
                        .justify_between()
                        .child(muted(item.category.clone()))
                        .child(self.tools_for(item, cx)),
                )
                .child(
                    div()
                        .text_lg()
                        .font_weight(FontWeight::BOLD)
                        .child(item.title()),
                )
                .child(self.asset_details(item, cx));
        }
        let mut panel = column()
            .flex_shrink_0()
            .w_full()
            .gap_4()
            .child(
                row()
                    .justify_between()
                    .child(tile(item, if item.preview.is_some() { 110. } else { 62. }))
                    .child(
                        div()
                            .font_weight(FontWeight::SEMIBOLD)
                            .text_color(rgb(color))
                            .child(status),
                    ),
            )
            .child(
                column()
                    .gap_1()
                    .child(
                        div()
                            .text_xl()
                            .font_weight(FontWeight::BOLD)
                            .child(item.title()),
                    )
                    .child(muted(description.to_owned())),
            )
            .when_some(item.action(), |panel, job| {
                panel.child(self.action("single", job, true, cx))
            })
            .child(self.tools_for(item, cx))
            .child(
                column()
                    .gap_1()
                    .p_4()
                    .rounded_lg()
                    .bg(rgb(0xf7f7fa))
                    .child(muted("原始来源"))
                    .child(div().truncate().child(item.origin().to_string()))
                    .when(item.name.ends_with(".bundle"), |d| {
                        d.child(muted(item.name.clone()))
                    })
                    .when(!item.pin.is_empty(), |d| {
                        d.child(muted("清单锁定版本 / 摘要"))
                            .child(item.pin.chars().take(16).collect::<String>())
                    })
                    .when(!item.version.is_empty(), |d| {
                        d.child(muted("本机维护版记录"))
                            .child(format!("v{}", item.version))
                    }),
            );
        if item.kind == "folder" {
            if let Ok(root) = library::resource_dir() {
                panel = panel.child(Self::link(
                    "browse",
                    "在文件管理器中查看",
                    root.join(&item.name).display().to_string(),
                    cx,
                ));
            }
            return panel;
        }
        let mut links = row().flex_wrap();
        if item.url.starts_with("https://") {
            links = links.child(Self::link(
                "source",
                if item.plugin() {
                    "访问上游 ↗"
                } else {
                    "作者页 ↗"
                },
                item.url.clone(),
                cx,
            ));
        }
        if item.plugin() && !item.url.is_empty() {
            links = links.child(Self::link(
                "fork",
                "维护版 ↗",
                format!("{}/releases/latest", env!("CARGO_PKG_REPOSITORY")),
                cx,
            ));
        }
        panel = panel.child(links);
        if item.plugin() {
            panel = panel.child(muted(match item.status.as_str() {
                "tracked" | "update" | "current" => {
                    "本机检查 2/2 · 入口和安装指纹一致，仍需在 Krita 验证加载。"
                }
                "broken" => "本机检查 0/2 · 入口或文件检查失败，建议先停用。",
                "local" => "本地文件缺少一致的维护记录，更新时会保留。",
                _ => "尚未验证本地兼容性。",
            }));
        }
        if item.plugin() && !item.url.is_empty() && item.installed() {
            let mut actions = row().flex_wrap().child(muted(if item.enabled {
                "已启用"
            } else {
                "已停用"
            }));
            if item.enabled || item.status != "broken" {
                actions = actions.child(self.action(
                    "toggle",
                    Job::Toggle(item.name.clone(), !item.enabled),
                    false,
                    cx,
                ));
            }
            if matches!(item.status.as_str(), "current" | "tracked" | "update") {
                actions = actions.child(self.action(
                    "remove",
                    Job::Uninstall(item.name.clone()),
                    false,
                    cx,
                ));
            }
            panel = panel.child(actions);
        }
        if !item.plugin() && item.installed() {
            panel = panel.child(self.action("verify", Job::Verify, false, cx));
        }
        panel.child(muted(match item.status.as_str() {
            "local" => "本地修改或未关联的资源会保留。请先核实来源。",
            "manual" => "从作者页获取完整同名包，放入资源目录旁的 krita-plugin-maintenance/incoming 后更新托管项。",
            "pool" => "更新相关预设时会自动重建共享素材库。",
            "absent" if matches!(item.action(),Some(Job::InstallBrush(_))) => "将核对清单、文件摘要和素材冲突。安装后请启动 Krita 建立索引。",
            "absent" if item.kind=="shipped" => "随 Krita 分发，请检查应用内的资源库设置。",
            "absent" if !item.plugin() => "此包需从作者页获取，再在 Krita 中导入。",
            "broken" => "缺少文件、标识不一致或路径异常。可先停用，再检查资源目录。",
            "removed" => "已移出加载目录。恢复后需单独启用。",
            "absent" => "首次安装后可以在这里启用。",
            "update" if !item.plugin() => "点「更新托管项」同时检查笔尖、纹理与预设的依赖。",
            "unreleased" => "最新发布中未找到此插件。",
            "source_only" => "此版本缺少引用的素材或文件校验不符。请到作者页查看其他版本。",
            _ if item.plugin() => "由 nowaytouse/krita-plugins 维护。开关状态来自本机配置。",
            _ => "仅在来源、校验和与已有资源通过检查后更新。",
        }))
    }
}

actions!(shelf, [Quit]);

pub fn launch() {
    gpui_platform::application().run(|cx| {
        let bounds = Bounds::centered(None, size(px(1210.), px(802.)), cx);
        let win = cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                window_min_size: Some(size(px(910.), px(600.))),
                titlebar: Some(TitlebarOptions {
                    title: Some("Krita Shelf".into()),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |window, cx| {
                let view = cx.new(|cx| {
                    let mut shelf = Shelf::default();
                    let focus = cx.focus_handle();
                    focus.focus(window, cx);
                    shelf.focus = Some(focus);
                    if let Err(err) = shelf.gallery.load(cx) {
                        shelf.gallery.favorites_error = Some(err.to_string());
                    }
                    shelf.start(Job::Read, cx);
                    shelf.switch(ASSETS, false, cx);
                    shelf
                });
                let handle = view.downgrade();
                window.on_window_should_close(cx, move |_, cx| {
                    handle
                        .upgrade()
                        .is_none_or(|v| !v.read(cx).busy.as_ref().is_some_and(Job::writes))
                });
                let shelf = view.clone();
                cx.on_action(move |_: &Quit, cx| {
                    if !shelf.read(cx).busy.as_ref().is_some_and(Job::writes) {
                        cx.quit();
                    }
                });
                view
            },
        );
        cx.bind_keys([
            KeyBinding::new("cmd-q", Quit, None),
            KeyBinding::new("cmd-w", Quit, None),
        ]);
        #[cfg(target_os = "macos")]
        cx.set_menus(vec![Menu {
            name: "Krita Shelf".into(),
            items: vec![MenuItem::action("退出 Krita Shelf", Quit)],
            disabled: false,
        }]);
        cx.on_window_closed(|cx, _| cx.quit()).detach();
        cx.spawn(async move |cx| {
            win.await.expect("open Krita Shelf");
            cx.update(|cx| cx.activate(true));
        })
        .detach();
    });
}
