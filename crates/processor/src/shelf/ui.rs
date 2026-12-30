use super::library::{self, Item, Job, Library};
use base64::{Engine, engine::general_purpose::STANDARD};
use gpui::{prelude::*, *};
use std::sync::Arc;
mod gallery;

const INK: u32 = 0x252437;
const MUTED: u32 = 0x696879;
const LINE: u32 = 0xe5e4ec;
const VIOLET: u32 = 0x6246c5;
const TINT: u32 = 0xf0edff;

#[derive(Default)]
struct Shelf {
    gallery: gallery::Gallery,
    library: Library,
    tab: usize,
    selected: usize,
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
        .px_4()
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
    if !item.preview.is_empty()
        && let Ok(bytes) = STANDARD.decode(&item.preview)
    {
        return row()
            .size(px(side))
            .flex_shrink_0()
            .rounded_lg()
            .bg(rgb(0xf3f3f7))
            .child(
                img(Arc::new(Image::from_bytes(ImageFormat::Png, bytes)))
                    .size_full()
                    .object_fit(ObjectFit::Contain)
                    .rounded_lg(),
            );
    }
    let (name, _, color) = item.label();
    row()
        .size(px(side))
        .flex_shrink_0()
        .justify_center()
        .rounded_lg()
        .text_size(px(side * 0.39))
        .font_weight(FontWeight::BOLD)
        .text_color(rgb(color))
        .bg(Hsla::from(rgb(color)).opacity(0.11))
        .child(if item.plugin() {
            name.chars().take(2).collect::<String>()
        } else {
            "❖".into()
        })
}

fn matches_tab(item: &Item, tab: usize) -> bool {
    match tab {
        0 => item.plugin(),
        1 => !item.plugin() && item.kind != "folder",
        2 => item.status == "update",
        4 => item.kind == "folder",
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
            let _ = this.update(cx, |this, cx| {
                let job = this.busy.take().unwrap();
                match result {
                    Ok((library, message)) => {
                        if matches!(job, Job::Browse(_)) {
                            this.gallery.assets = library.unwrap();
                            this.selected = 0;
                            this.tab = 5;
                        } else if let Some(lib) = library {
                            let old = this.library.rows.get(this.selected);
                            this.selected = lib
                                .rows
                                .iter()
                                .position(|item| {
                                    matches_tab(item, this.tab)
                                        && old.is_some_and(|prev| prev.name == item.name)
                                })
                                .or_else(|| {
                                    lib.rows.iter().position(|item| matches_tab(item, this.tab))
                                })
                                .unwrap_or(0);
                            this.library = lib;
                        }
                        this.message = if matches!(job, Job::Install(_) | Job::Update(_) | Job::All)
                        {
                            let updated = message
                                .lines()
                                .filter(|line| line.starts_with("UPDATED "))
                                .count();
                            let local = message
                                .lines()
                                .filter(|line| line.starts_with("LOCAL "))
                                .count();
                            format!("已写入 {updated} 项，保留本地 {local} 项。\n{message}")
                        } else if message.contains("SKIPPED ") {
                            format!("{}部分完成，请检查跳过的插件。\n{}", job.title(), message)
                        } else if job == Job::Export {
                            format!("已导出开关到维护目录的 plugin-profile.json。\n{message}")
                        } else if job.writes() {
                            format!("{}完成。下次启动 Krita 时生效。\n{}", job.title(), message)
                        } else {
                            message
                        };
                        this.expanded = job.writes() || matches!(job, Job::Verify | Job::Diagnose);
                    }
                    Err(err) => {
                        this.failed = true;
                        this.expanded = true;
                        this.message =
                            format!("{}失败，列表保留上次读取结果。\n{err:#}", job.title());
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
                && (self.library.rows.is_empty()
                    || (cfg!(windows)
                        && !matches!(
                            job,
                            Job::Install(_)
                                | Job::Update(_)
                                | Job::Toggle(_, _)
                                | Job::Uninstall(_)
                                | Job::Restore(_)
                        ))
                    || (!cfg!(windows) && self.library.running)
                    || !self.library.write_blocker.is_empty()))
            || (self.library.repair
                && job.writes()
                && !matches!(job, Job::Resume | Job::Passed | Job::Reproduced))
        {
            return btn.opacity(0.45).cursor_default();
        }
        btn.on_click(cx.listener(move |this,_,window,cx| {
            if !job.writes() { this.start(job.clone(),cx); return; }
            let detail = match &job {
                Job::Install(name) => format!("从维护版发布页下载并安装 {name}。安装后保持停用，请确认来源和 Krita 6 兼容性后再启用。"),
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
        let (title, description, _) = item.label();
        let (status, color) = item.badge();
        let mut panel = column()
            .flex_shrink_0()
            .w_full()
            .gap_4()
            .child(
                row().justify_between().child(tile(item, 62.)).child(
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
                            .child(title.to_string()),
                    )
                    .child(muted(description.to_owned())),
            )
            .child(
                column()
                    .gap_1()
                    .p_4()
                    .rounded_lg()
                    .bg(rgb(0xf7f7fa))
                    .child(muted("原始来源"))
                    .child(div().truncate().child(item.origin().to_string()))
                    .when(!item.pin.is_empty(), |d| {
                        d.child(muted(if item.category.is_empty() {
                            "清单锁定版本 / 摘要"
                        } else {
                            "资源摘要"
                        }))
                        .child(item.pin.chars().take(16).collect::<String>())
                    })
                    .when(!item.version.is_empty(), |d| {
                        d.child(muted("本机维护版记录"))
                            .child(format!("v{}", item.version))
                    }),
            );
        panel = panel.child(self.tools_for(item, cx));
        if !item.category.is_empty() {
            return panel.child(self.asset_details(item, cx));
        }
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
        if !item.preview.is_empty()
            && let Ok(bytes) = STANDARD.decode(&item.preview)
        {
            panel = panel.child(
                img(Arc::new(Image::from_bytes(ImageFormat::Png, bytes)))
                    .h(px(124.))
                    .w_full()
                    .object_fit(ObjectFit::Contain)
                    .rounded_lg(),
            );
        }
        let mut links = row().flex_wrap();
        if item.url.starts_with("https://") {
            links = links.child(Self::link("source", "访问上游 ↗", item.url.clone(), cx));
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
        if item.plugin()
            && !item.url.is_empty()
            && !matches!(item.status.as_str(), "removed" | "absent" | "unreleased")
        {
            let mut actions = row().child(muted(if item.enabled {
                "已启用"
            } else {
                "已停用"
            }));
            let managed = matches!(item.status.as_str(), "current" | "tracked" | "update");
            if managed
                || (!cfg!(target_os = "windows") && (item.enabled || item.status != "broken"))
            {
                actions = actions.child(self.action(
                    "toggle",
                    Job::Toggle(item.name.clone(), !item.enabled),
                    false,
                    cx,
                ));
            }
            if cfg!(target_os = "windows") && !managed {
                actions = actions.child(muted("请在 Krita 自带的 Python 插件管理器中切换。"));
            }
            if managed {
                actions = actions.child(self.action(
                    "remove",
                    Job::Uninstall(item.name.clone()),
                    false,
                    cx,
                ));
            }
            panel = panel.child(actions);
        }
        if let Some(job) = item.action() {
            panel = panel.child(self.action("single", job, true, cx));
        }
        if !item.plugin() {
            panel = panel.child(self.action("verify", Job::Verify, false, cx));
        }
        panel.child(muted(match item.status.as_str() {
            "local" => "本地修改或未关联的资源会保留。请先核实来源。",
            "manual" => "从作者页获取完整同名包，放入资源目录旁的 krita-plugin-maintenance/incoming 后更新托管项。",
            "pool" => "更新相关预设时会自动重建共享素材库。",
            "absent" if !item.plugin() => "此包未安装。可从作者页下载后在 Krita 中导入。",
            "broken" => "缺少文件、标识不一致或路径异常。可先停用，再检查资源目录。",
            "removed" => "已移出加载目录。恢复后需单独启用。",
            "absent" => "首次安装后可以在这里启用。",
            "update" if !item.plugin() => "点「更新托管项」同时检查笔尖、纹理与预设的依赖。",
            "unreleased" => "最新发布中未找到此插件。",
            _ if item.plugin() => "由 nowaytouse/krita-plugins 维护。开关状态来自本机配置。",
            _ => "仅在来源、校验和与已有资源通过检查后更新。",
        }))
    }
}

impl Render for Shelf {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let lib = &self.library;
        let mut header = row()
            .p_5()
            .gap_3()
            .bg(white())
            .border_b_1()
            .border_color(rgb(LINE))
            .child(
                row()
                    .size_10()
                    .rounded_xl()
                    .justify_center()
                    .bg(rgb(VIOLET))
                    .text_color(white())
                    .text_2xl()
                    .child("✦"),
            )
            .child(
                column()
                    .flex_1()
                    .child(
                        div()
                            .text_xl()
                            .font_weight(FontWeight::BOLD)
                            .child("Krita Shelf"),
                    )
                    .child(muted(if !lib.write_blocker.is_empty() {
                        "只读 · 宿主与资源目录未验证"
                    } else if cfg!(windows) {
                        "已确认运行中的 Krita 6 · 限一次插件操作"
                    } else if lib.repair {
                        "修复模式 · 退出 Krita 后恢复"
                    } else if lib.running {
                        "Krita 运行中，请退出后写入"
                    } else {
                        "插件与笔刷管理"
                    })),
            );
        if let Ok(dir) = library::resource_dir() {
            header = header.child(Self::link(
                "folder",
                "资源目录",
                dir.display().to_string(),
                cx,
            ));
        }
        header = header
            .child(self.action("refresh", Job::Read, false, cx))
            .child(self.action("check", Job::Check, false, cx))
            .child(self.action("all", Job::All, true, cx));
        let mut tabs = row().mb_2().gap_1().flex_wrap();
        for (tab, label) in ["插件", "笔刷包", "可更新", "手动与本地", "目录", "素材库"]
            .into_iter()
            .enumerate()
        {
            let count = lib.rows.iter().filter(|i| matches_tab(i, tab)).count();
            let count = if tab == 5 {
                String::new()
            } else if tab == 2 && lib.release.is_empty() {
                "·".into()
            } else {
                count.to_string()
            };
            tabs = tabs.child(
                row()
                    .id(("tab", tab))
                    .px_3()
                    .h_9()
                    .rounded_lg()
                    .cursor_pointer()
                    .hover(|d| d.bg(rgb(TINT)))
                    .when(self.tab == tab, |d| {
                        d.bg(rgb(TINT))
                            .text_color(rgb(VIOLET))
                            .font_weight(FontWeight::SEMIBOLD)
                    })
                    .child(format!("{label}  {count}"))
                    .on_click(cx.listener(move |this, _, _, cx| {
                        if this.busy.is_some() {
                            return;
                        }
                        if tab == 5 {
                            this.browse(0, cx);
                            return;
                        }
                        this.tab = tab;
                        this.selected = this
                            .library
                            .rows
                            .iter()
                            .position(|item| matches_tab(item, tab))
                            .unwrap_or(0);
                        cx.notify();
                    })),
            );
        }
        let bar = self.search_bar(cx);
        let tabs = column().flex_shrink_0().child(tabs).child(bar);
        let mut list = column().id(("list", self.tab)).flex_1().overflow_y_scroll();
        let lib = if self.tab == 5 {
            &self.gallery.assets
        } else {
            lib
        };
        let mut selected = None;
        let grid = self.tab == 5 && !self.gallery.compact;
        let mut cards = row().flex_shrink_0().gap_0();
        for (n, item) in lib.rows.iter().enumerate().filter(|(_, i)| {
            self.tab == 5
                || (matches_tab(i, self.tab)
                    && i.matches(&self.gallery.query)
                    && (!self.gallery.starred || self.gallery.favorites.contains(&i.key())))
        }) {
            let (title, info, _) = item.label();
            let (badge, color) = item.badge();
            let active = n == self.selected;
            if active || selected.is_none() {
                selected = Some(item);
            }
            if grid {
                let label = if self.gallery.favorites.contains(&item.key()) {
                    format!("★ {title}")
                } else {
                    title.to_string()
                };
                cards = cards.child(
                    column()
                        .id(("asset", n))
                        .w(relative(1.0 / 3.0))
                        .p_2()
                        .rounded_lg()
                        .cursor_pointer()
                        .gap_1()
                        .when(active, |d| d.bg(rgb(TINT)))
                        .when(!active, |d| d.hover(|d| d.bg(rgb(0xf6f6fa))))
                        .child(
                            row()
                                .bg(rgb(0xf3f3f7))
                                .rounded_lg()
                                .justify_center()
                                .child(tile(item, 104.)),
                        )
                        .child(
                            div()
                                .truncate()
                                .font_weight(FontWeight::SEMIBOLD)
                                .child(label),
                        )
                        .child(muted(format!("{} · {}", item.category, item.origin())).truncate())
                        .on_click(cx.listener(move |this, _, _, cx| {
                            this.selected = n;
                            cx.notify()
                        })),
                );
                if n % 3 == 2 || n + 1 == lib.rows.len() {
                    list = list.child(cards);
                    cards = row().flex_shrink_0().gap_0();
                }
                continue;
            }
            list = list.child(
                row()
                    .id(("item", n))
                    .flex_shrink_0()
                    .gap_3()
                    .px_3()
                    .h(px(68.))
                    .rounded_lg()
                    .cursor_pointer()
                    .when(active, |d| d.bg(rgb(TINT)))
                    .when(!active, |d| d.hover(|d| d.bg(rgb(0xf6f6fa))))
                    .child(tile(item, 50.))
                    .child(
                        column()
                            .flex_1()
                            .child(div().truncate().font_weight(FontWeight::SEMIBOLD).child(
                                if self.gallery.favorites.contains(&item.key()) {
                                    format!("★ {title}")
                                } else {
                                    title.to_string()
                                },
                            ))
                            .child(
                                muted(if item.plugin() {
                                    info.to_owned()
                                } else if self.tab == 5 {
                                    format!(
                                        "{} · {}  {}",
                                        item.category,
                                        item.origin(),
                                        item.labels
                                    )
                                } else {
                                    item.origin().to_owned()
                                })
                                .truncate(),
                            ),
                    )
                    .child(
                        div()
                            .flex_shrink_0()
                            .text_xs()
                            .text_color(rgb(color))
                            .rounded_md()
                            .px_2()
                            .py_1()
                            .bg(Hsla::from(rgb(color)).opacity(0.08))
                            .child(badge),
                    )
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.selected = n;
                        cx.notify();
                    })),
            );
        }
        if selected.is_none() {
            list = list.child(
                muted(if self.busy.is_some() {
                    "正在读取…"
                } else if self.tab == 2 && lib.release.is_empty() {
                    "请先点击「检查更新」。"
                } else {
                    "当前分类没有项目。"
                })
                .p_5(),
            );
        }
        let mut details = column()
            .id(("info", self.selected))
            .w(px(346.))
            .flex_shrink_0()
            .overflow_y_scroll()
            .bg(white())
            .border_l_1()
            .border_color(rgb(LINE))
            .p_6();
        if let Some(item) = selected {
            details = details.child(self.details(item, cx));
        }
        let mut tools = row()
            .px_4()
            .py_2()
            .bg(rgb(0xf7f7fa))
            .child(self.action("diagnose", Job::Diagnose, false, cx))
            .child(self.action(
                "repair",
                if self.library.repair {
                    Job::Resume
                } else {
                    Job::Repair
                },
                self.library.repair,
                cx,
            ))
            .child(div().flex_1())
            .child(self.action("export", Job::Export, false, cx))
            .child(self.action("import", Job::Import, false, cx));
        if self.library.repair {
            tools = tools
                .child(self.action("passed", Job::Passed, false, cx))
                .child(self.action("reproduced", Job::Reproduced, false, cx));
        } else {
            tools = tools.child(Self::link(
                "contribute",
                "投稿 ↗",
                format!(
                    "{}/issues/new?template=material.yml",
                    env!("CARGO_PKG_REPOSITORY")
                ),
                cx,
            ));
        }
        if let Ok(root) = library::resource_dir() {
            let state = root.with_file_name("krita-plugin-maintenance");
            if state.is_dir() {
                tools = tools.child(Self::link(
                    "state",
                    "维护目录",
                    state.display().to_string(),
                    cx,
                ));
            }
        }
        let body = div()
            .flex()
            .flex_1()
            .min_h_0()
            .child(
                column()
                    .flex_1()
                    .min_w_0()
                    .p_4()
                    .when(self.library.repair, |d| {
                        d.child(muted(self.library.hint.clone()))
                    })
                    .child(tabs)
                    .child(list),
            )
            .child(details);
        let status = row()
            .px_5()
            .h_12()
            .border_t_1()
            .border_color(rgb(LINE))
            .child(div().size_2().rounded_full().bg(rgb(if self.failed {
                0xc75835
            } else if self.busy.is_some() {
                VIOLET
            } else {
                0x298268
            })))
            .child(
                muted(self.message.lines().next().unwrap_or("完成").to_owned())
                    .flex_1()
                    .truncate(),
            )
            .child(
                button("log", if self.expanded { "收起" } else { "详情" }, false).on_click(
                    cx.listener(|this, _, _, cx| {
                        this.expanded = !this.expanded;
                        cx.notify();
                    }),
                ),
            );
        column()
            .size_full()
            .bg(white())
            .text_size(px(14.))
            .text_color(rgb(INK))
            .child(header)
            .child(body)
            .child(tools)
            .child(status)
            .when(self.expanded, |d| {
                d.child(
                    div()
                        .id("log-body")
                        .h(px(148.))
                        .overflow_y_scroll()
                        .px_5()
                        .py_2()
                        .text_size(px(13.))
                        .bg(rgb(0xf7f7fb))
                        .child(self.message.clone()),
                )
            })
    }
}

actions!(shelf, [Quit]);

pub fn launch() {
    gpui_platform::application().run(|cx| {
        let bounds = Bounds::centered(None, size(px(1060.), px(735.)), cx);
        let win = cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                window_min_size: Some(size(px(982.), px(620.))),
                titlebar: Some(TitlebarOptions {
                    title: Some("Krita Shelf".into()),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |window, cx| {
                let view = cx.new(|cx| {
                    let mut shelf = Shelf::default();
                    shelf.gallery.load(cx);
                    shelf.start(Job::Read, cx);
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
