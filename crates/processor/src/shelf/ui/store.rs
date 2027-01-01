use super::*;

const NAVY: u32 = 0x202032;
const SOFT: u32 = 0xc7c7d9;
const TABS: [&str; 6] = [
    "插件",
    "笔刷包",
    "可更新",
    "手动与本地",
    "资源目录",
    "发现素材",
];

fn section(title: &str) -> Div {
    muted(title.to_owned())
        .text_color(rgb(0x9f9fb8))
        .text_xs()
        .px_3()
        .mt_6()
        .mb_1()
}

fn chip(id: (&'static str, usize), title: &str, active: bool) -> Stateful<Div> {
    row()
        .id(id)
        .flex_shrink_0()
        .h_8()
        .px_3()
        .text_size(px(13.))
        .rounded_full()
        .cursor_pointer()
        .bg(rgb(if active { INK } else { 0xf3f3f7 }))
        .text_color(rgb(if active { 0xffffff } else { 0x515167 }))
        .hover(move |d| d.bg(rgb(if active { INK } else { 0xe9e8f2 })))
        .child(title.to_owned())
}

fn square(id: &'static str, shape: &str, active: bool) -> Stateful<Div> {
    row()
        .id(id)
        .size_8()
        .justify_center()
        .rounded_md()
        .cursor_pointer()
        .when(active, |d| d.bg(rgb(TINT)))
        .hover(|d| d.bg(rgb(0xecebf5)))
        .child(icon(shape, 17., if active { VIOLET } else { MUTED }))
}

impl Shelf {
    pub(super) fn visible(&self, item: &Item) -> bool {
        self.tab == ASSETS
            || (matches_tab(item, self.tab)
                && match self.scope {
                    1 => matches!(item.action(), Some(Job::Install(_) | Job::InstallBrush(_))),
                    2 => item.installed(),
                    3 if item.plugin() => item.enabled && item.installed(),
                    3 => {
                        (item.kind == "manual" || item.status == "source_only")
                            && !item.url.is_empty()
                    }
                    _ => true,
                }
                && item.matches(&self.gallery.query)
                && (!self.gallery.starred || self.gallery.favorites.contains(&item.key())))
    }

    fn sidebar(&self, cx: &Context<Self>) -> Div {
        let g = &self.gallery;
        let mut links = column().gap_1();
        for (i, (tab, path, title)) in [
            (ASSETS, COMPASS, "发现素材"),
            (ASSETS, HEART, "我的收藏"),
            (1, PACK, "笔刷包"),
            (0, PLUGIN, "插件"),
            (2, UPDATE, "可更新"),
            (3, TOOLS, "手动与本地"),
            (4, FOLDER, "资源目录"),
        ]
        .into_iter()
        .enumerate()
        {
            if i == 2 {
                links = links.child(section("素材与扩展"));
            }
            if i == 4 {
                links = links.child(section("管理"));
            }
            let favorite = i == 1;
            let active = if g.starred {
                favorite
            } else {
                self.tab == tab && !favorite
            };
            let count = if favorite {
                g.favorites.len()
            } else {
                self.library
                    .rows
                    .iter()
                    .filter(|item| matches_tab(item, tab))
                    .count()
            };
            links = links.child(
                row()
                    .id(("tab", i))
                    .gap_3()
                    .px_3()
                    .h(px(41.))
                    .flex_shrink_0()
                    .cursor_pointer()
                    .rounded_lg()
                    .text_color(rgb(if active { 0xffffff } else { SOFT }))
                    .when(active, |d| {
                        d.bg(rgb(0x5e4bd0)).font_weight(FontWeight::SEMIBOLD)
                    })
                    .when(!active, |d| d.hover(|d| d.bg(rgb(0x31314a))))
                    .child(icon(path, 18., if active { 0xffffff } else { SOFT }))
                    .child(title)
                    .when(count > 0 && (favorite || tab == 2), |d| {
                        d.child(div().flex_1())
                            .child(div().text_xs().child(count.to_string()))
                    })
                    .on_click(cx.listener(move |s, _, _, cx| s.switch(tab, favorite, cx))),
            );
        }
        let locked = self.library.running;
        column()
            .w(px(196.))
            .flex_shrink_0()
            .bg(rgb(NAVY))
            .text_color(white())
            .p_3()
            .gap_1()
            .child(
                row().pl_3().h(px(62.)).mb_3().gap_2().child(logo()).child(
                    div()
                        .text_size(px(19.))
                        .font_weight(FontWeight::BOLD)
                        .child("Krita Shelf"),
                ),
            )
            .child(links)
            .child(div().flex_1())
            .child(
                row()
                    .id("tools")
                    .cursor_pointer()
                    .px_3()
                    .h_10()
                    .rounded_lg()
                    .when(self.tools, |d| d.bg(rgb(0x3b3958)))
                    .hover(|d| d.bg(rgb(0x31314a)))
                    .child(icon(TOOLS, 17., SOFT))
                    .child("维护工具")
                    .child(div().flex_1())
                    .child(icon(if self.tools { CLOSE } else { RIGHT }, 14., SOFT))
                    .on_click(cx.listener(|s, _, _, cx| {
                        s.tools = !s.tools;
                        cx.notify()
                    })),
            )
            .child(
                row()
                    .mt_2()
                    .px_3()
                    .h_10()
                    .border_t_1()
                    .border_color(rgb(0x37374d))
                    .child(div().size_2().rounded_full().bg(rgb(
                        if locked || self.stale || self.library.repair {
                            0xf6b87e
                        } else {
                            0x70d3b3
                        },
                    )))
                    .child(
                        muted(if self.stale {
                            "清单待刷新"
                        } else if self.library.repair {
                            "插件修复中"
                        } else if locked {
                            "Krita 运行中 · 只读"
                        } else if self.library.rows.is_empty() {
                            "正在读取清单"
                        } else {
                            "本地清单已载入"
                        })
                        .text_xs()
                        .text_color(rgb(SOFT)),
                    ),
            )
    }

    fn banner(&self, cx: &Context<Self>) -> Div {
        column()
            .w_full()
            .relative()
            .overflow_hidden()
            .rounded_xl()
            .bg(rgb(0x34325a))
            .h(px(174.))
            .flex_shrink_0()
            .child(
                img(DUSK.clone())
                    .absolute()
                    .size_full()
                    .object_fit(ObjectFit::Fill)
                    .rounded_xl(),
            )
            .child(
                column()
                    .size_full()
                    .justify_center()
                    .px_8()
                    .gap_2()
                    .text_color(white())
                    .child(
                        row().child(icon(BRUSH, 15., 0xffcba5)).child(
                            div()
                                .text_xs()
                                .font_weight(FontWeight::SEMIBOLD)
                                .text_color(rgb(0xffd6b9))
                                .child("笔刷与素材"),
                        ),
                    )
                    .child(
                        div()
                            .text_size(px(28.))
                            .font_weight(FontWeight::BOLD)
                            .child("找到下一笔的灵感"),
                    )
                    .child(
                        row()
                            .child(
                                row()
                                    .id("explore")
                                    .mt_2()
                                    .px_4()
                                    .gap_2()
                                    .h_9()
                                    .cursor_pointer()
                                    .rounded_full()
                                    .bg(white())
                                    .text_color(rgb(INK))
                                    .text_size(px(13.))
                                    .font_weight(FontWeight::SEMIBOLD)
                                    .child("浏览笔刷预设")
                                    .child(icon(ARROW, 16., INK))
                                    .hover(|d| d.bg(rgb(TINT)))
                                    .on_click(cx.listener(|s, _, _, cx| s.choose_kind(1, cx))),
                            )
                            .child(
                                row()
                                    .id("explore-packs")
                                    .mt_2()
                                    .px_4()
                                    .h_9()
                                    .text_size(px(13.))
                                    .rounded_full()
                                    .border_1()
                                    .border_color(rgb(0xbcb5e2))
                                    .cursor_pointer()
                                    .child("逛笔刷包")
                                    .hover(|d| d.bg(rgb(0x534a86)))
                                    .on_click(cx.listener(|s, _, _, cx| s.switch(1, false, cx))),
                            ),
                    ),
            )
    }

    fn controls(&self, total: usize, cx: &Context<Self>) -> Div {
        let g = &self.gallery;
        let title = if g.starred {
            "我的收藏"
        } else if !g.query.is_empty() {
            "搜索结果"
        } else if self.tab == ASSETS && g.kind != 0 {
            TYPES[g.kind].1
        } else {
            TABS[self.tab]
        };
        let mut heading = row()
            .flex_shrink_0()
            .h_9()
            .gap_3()
            .child(
                div()
                    .text_size(px(22.))
                    .font_weight(FontWeight::BOLD)
                    .child(title),
            )
            .when(
                !self.searching() && !(self.tab == 2 && self.library.release.is_empty()),
                |d| d.child(muted(format!("{total} 项"))),
            )
            .child(div().flex_1());
        if self.tab == ASSETS {
            heading = heading.child(
                row()
                    .id("sort")
                    .h_8()
                    .px_2()
                    .rounded_md()
                    .cursor_pointer()
                    .hover(|d| d.bg(rgb(TINT)))
                    .child(icon(
                        "M4 5h12M4 11h8M4 17h4M18 10v11m-3-3 3 3 3-3",
                        16.,
                        MUTED,
                    ))
                    .child(muted(SORTS[g.sort].1))
                    .on_click(cx.listener(|s, _, _, cx| {
                        s.sorting = !s.sorting;
                        cx.notify()
                    })),
            );
        }
        heading = heading.child(
            row()
                .gap_0p5()
                .child(
                    square("grid", GRID, !g.compact).on_click(cx.listener(|s, _, _, cx| {
                        s.gallery.compact = false;
                        cx.notify()
                    })),
                )
                .child(
                    square("list", LIST, g.compact).on_click(cx.listener(|s, _, _, cx| {
                        s.gallery.compact = true;
                        cx.notify()
                    })),
                ),
        );
        let mut filters = column().gap_3().flex_shrink_0().child(heading);
        if let Some(reason) = &g.favorites_error {
            filters = filters.child(
                muted(format!("收藏读取失败，原文件已保留。{reason}")).text_color(rgb(0x953a32)),
            );
        }
        if self.tab == ASSETS && self.sorting {
            let mut modes = row().gap_1().flex_wrap().child(muted("排序"));
            for (i, (_, title)) in SORTS.iter().enumerate() {
                modes = modes.child(chip(("mode", i), title, g.sort == i).on_click(cx.listener(
                    move |s, _, _, cx| {
                        s.gallery.sort = i;
                        s.sorting = false;
                        s.filter(cx);
                    },
                )));
            }
            filters = filters.child(modes);
        }
        if !g.starred && self.tab <= 1 {
            let mut scopes = row().gap_1p5().flex_wrap();
            for (i, title) in [
                "全部",
                "可安装",
                "已安装",
                if self.tab == 1 {
                    "作者页"
                } else {
                    "已启用"
                },
            ]
            .iter()
            .enumerate()
            {
                scopes = scopes.child(chip(("status", i), title, self.scope == i).on_click(
                    cx.listener(move |s, _, _, cx| {
                        s.scope = i;
                        s.filter(cx)
                    }),
                ));
            }
            filters = filters.child(scopes);
        }
        if g.starred {
            let mut scopes = row().flex_wrap();
            for tab in [ASSETS, 1, 0, 4] {
                scopes = scopes.child(
                    chip(
                        ("scope", tab),
                        if tab == ASSETS { "素材" } else { TABS[tab] },
                        tab == self.tab,
                    )
                    .on_click(cx.listener(move |s, _, _, cx| s.switch(tab, true, cx))),
                );
            }
            filters = filters.child(scopes);
        }
        if self.tab == ASSETS {
            let mut types = row().gap_1p5().flex_wrap();
            for (n, (_, label)) in TYPES.iter().enumerate() {
                types = types.child(
                    chip(("kind", n), label, g.kind == n)
                        .on_click(cx.listener(move |s, _, _, cx| s.choose_kind(n, cx))),
                );
            }
            filters = filters.child(types);
            if !g.source.is_empty() || !g.tag.is_empty() {
                let source = if !g.source.is_empty() {
                    g.source.clone()
                } else {
                    String::new()
                };
                filters =
                    filters.child(
                        row()
                            .child(muted(format!("{}   {}", source, g.tag)).flex_1().truncate())
                            .child(button("remove-filter", "清除筛选", false).on_click(
                                cx.listener(|s, _, _, cx| {
                                    s.gallery.source.clear();
                                    s.gallery.tag.clear();
                                    s.filter(cx);
                                }),
                            )),
                    );
            }
        }
        filters
    }

    fn card(&self, n: usize, item: &Item, width: f32, cx: &Context<Self>) -> Stateful<Div> {
        let (_, desc, _) = item.label();
        let (badge, color) = item.badge();
        let active = self.selected == Some(n);
        let grid = !self.gallery.compact;
        let side = if grid {
            (width * 0.63).clamp(90., 146.)
        } else {
            52.
        };
        let asset = self.tab == ASSETS;
        let subtitle = if asset {
            format!(
                "{} · {}",
                item.category,
                item.origin().trim_end_matches(".bundle").replace('_', " ")
            )
        } else if item.plugin() || item.kind == "folder" {
            desc.to_owned()
        } else {
            item.origin().to_owned()
        };
        let info = column()
            .gap_1()
            .min_w_0()
            .when(!grid, |d| d.flex_1())
            .when(grid, |d| d.px_1())
            .child(
                div()
                    .truncate()
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(item.title()),
            )
            .child(muted(subtitle).truncate().text_xs());
        let (badge, color) = match (item.status.as_str(), item.action()) {
            ("absent", Some(_)) => ("可安装", VIOLET),
            ("absent", _) if item.kind == "manual" && !item.url.is_empty() => {
                ("从作者页获取", 0x9a4b22)
            }
            _ => (badge, color),
        };
        let badge = div()
            .px_2()
            .py_1()
            .rounded_md()
            .text_xs()
            .text_color(rgb(color))
            .bg(Hsla::from(rgb(color)).opacity(0.09))
            .child(badge);
        let mut inner = if grid {
            let preview = row()
                .relative()
                .h(px(side + 16.))
                .flex_shrink_0()
                .justify_center()
                .rounded_lg()
                .bg(rgb(0xf4f4f7))
                .child(tile(item, side))
                .child(
                    div()
                        .absolute()
                        .top_2()
                        .right_2()
                        .child(self.star(n, item, cx)),
                );
            column()
                .gap_2()
                .child(preview)
                .child(info)
                .when(!asset, |d| d.child(row().px_1().child(badge)))
        } else {
            row()
                .gap_3()
                .min_w_0()
                .child(tile(item, side))
                .child(info)
                .when(!asset, |d| d.child(badge))
                .child(self.star(n, item, cx))
        };
        if grid {
            inner = inner.w(px(width));
        }
        inner
            .id(("card", n))
            .flex_shrink_0()
            .rounded_xl()
            .p_2()
            .border_1()
            .cursor_pointer()
            .border_color(rgb(if active { VIOLET } else { LINE }))
            .bg(rgb(if active { TINT } else { 0xffffff }))
            .hover(|d| d.border_color(rgb(0xa497ef)).bg(rgb(0xfaf9ff)))
            .on_click(cx.listener(move |s, _, window, cx| {
                s.selected = Some(n);
                s.parameters = false;
                s.focus.as_ref().unwrap().focus(window, cx);
                cx.notify();
            }))
    }

    fn toolbox(&self, cx: &Context<Self>) -> Div {
        let mut tools = row()
            .flex_wrap()
            .px_4()
            .flex_shrink_0()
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

        if let Ok(dir) = library::resource_dir() {
            tools = tools.child(Self::link(
                "folder",
                "打开资源目录",
                dir.display().to_string(),
                cx,
            ));
        }
        tools
    }

    fn pager(&self, cx: &Context<Self>) -> Div {
        let lib = &self.gallery.assets;
        let (page, pages) = (lib.page, lib.pages);
        row()
            .flex_shrink_0()
            .h(px(48.))
            .justify_center()
            .gap_3()
            .border_t_1()
            .border_color(rgb(LINE))
            .child(
                square("prev", LEFT, false)
                    .when(page == 0, |d| d.cursor_default().opacity(0.3))
                    .on_click(cx.listener(move |s, _, _, cx| {
                        if page > 0 {
                            s.browse(page - 1, cx)
                        }
                    })),
            )
            .child(muted(format!("{}  /  {}", page + 1, pages)))
            .child(
                square("next", RIGHT, false)
                    .when(page + 1 >= pages, |d| d.cursor_default().opacity(0.3))
                    .on_click(cx.listener(move |s, _, _, cx| {
                        if page + 1 < pages {
                            s.browse(page + 1, cx)
                        }
                    })),
            )
    }

    fn empty(&self, cx: &Context<Self>) -> Div {
        let g = &self.gallery;
        let panel = column().items_center().gap_3().py_8();
        if self.tab == ASSETS
            && let Some(err) = &g.error
        {
            return panel
                .child("无法读取素材库")
                .child(muted(err.clone()))
                .child(
                    button("retry", "重新读取", true)
                        .on_click(cx.listener(|s, _, _, cx| s.filter(cx))),
                );
        }
        if self.searching() || self.busy.is_some() {
            return panel.child(muted("正在读取…"));
        }
        if self.stale && self.tab != ASSETS {
            return panel
                .child("清单待刷新，暂时无法确认状态")
                .child(self.action(
                    "retry-read",
                    if self.tab == 2 { Job::Check } else { Job::Read },
                    true,
                    cx,
                ));
        }
        if self.tab == 2 && self.library.release.is_empty() {
            return panel
                .child("尚未检查更新")
                .child(muted("联网对比已安装的维护版插件和笔刷包。"))
                .child(self.action("check-now", Job::Check, true, cx));
        }
        if self.scope == 1 && g.query.is_empty() {
            return panel
                .child("没有可直接安装的新项目")
                .child(muted("已安装的项目可在「可更新」中检查版本。"))
                .child(
                    button("entire", "浏览全部", false)
                        .on_click(cx.listener(|s, _, _, cx| s.switch(s.tab, false, cx))),
                );
        }
        if !g.query.is_empty()
            || !g.tag.is_empty()
            || !g.source.is_empty()
            || g.kind != 0
            || self.scope != 0
        {
            return panel.child("没有匹配的素材").child(
                button("reset", "清除筛选", false).on_click(cx.listener(|s, _, _, cx| {
                    s.reset_filters();
                    s.filter(cx)
                })),
            );
        }
        if g.starred {
            return panel
                .child("当前分类还没有收藏")
                .child(muted("点素材上的心形图标，方便下次找到。"))
                .child(
                    button("return", "浏览素材", true)
                        .on_click(cx.listener(|s, _, _, cx| s.switch(s.tab, false, cx))),
                );
        }
        panel.child(muted(if self.tab == 2 {
            "本次检查未发现可用更新。"
        } else {
            "当前分类没有项目。"
        }))
    }

    fn columns(&self, interior: f32) -> usize {
        if self.gallery.compact {
            1
        } else {
            ((interior + 12.) / 180.).floor().clamp(2., 7.) as usize
        }
    }

    fn select_preview(
        &mut self,
        index: usize,
        row: usize,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.selected = Some(index);
        self.parameters = false;
        self.scroll.scroll_to_item(row);
        self.focus.as_ref().unwrap().focus(window, cx);
        cx.notify();
    }

    fn browser(&self, width: f32, cx: &Context<Self>) -> Stateful<Div> {
        let g = &self.gallery;
        let assets = self.tab == ASSETS;
        let lib = if assets { &g.assets } else { &self.library };
        let items: Vec<_> = lib
            .rows
            .iter()
            .enumerate()
            .filter(|(_, i)| self.visible(i))
            .collect();
        let selected = self
            .selected
            .and_then(|n| items.iter().position(|(i, _)| *i == n));
        let home = assets
            && !self.sorting
            && !g.starred
            && g.query.is_empty()
            && g.source.is_empty()
            && g.tag.is_empty()
            && g.kind == 0
            && g.sort == 0
            && lib.page == 0
            && !g.compact
            && selected.is_none()
            && g.error.is_none();
        let interior = width - 196. - 48. - if selected.is_some() { 310. } else { 0. };
        let cols = self.columns(interior);
        let show_tags = assets && !home && g.tag.is_empty() && !lib.tags.is_empty();
        let mut list = column()
            .id("items")
            .flex_1()
            .track_scroll(&self.scroll)
            .overflow_y_scroll()
            .gap_3()
            .px_6()
            .pt_4()
            .pb_6()
            .when(home, |d| d.child(self.banner(cx)))
            .child(self.controls(if assets { lib.total } else { items.len() }, cx));
        if self.searching() || items.is_empty() {
            list = list.child(self.empty(cx));
        } else {
            if show_tags {
                let mut tags = row().flex_wrap().gap_2().flex_shrink_0();
                for (n, tag) in lib
                    .tags
                    .iter()
                    .take(if interior < 610. { 3 } else { 5 })
                    .enumerate()
                {
                    let tag = tag.clone();
                    tags = tags.child(
                        row()
                            .id(("tag", n))
                            .max_w(px(130.))
                            .cursor_pointer()
                            .text_color(rgb(VIOLET))
                            .text_xs()
                            .py_1()
                            .child(div().truncate().child(format!("# {tag}")))
                            .on_click(cx.listener(move |s, _, _, cx| {
                                s.gallery.tag = tag.clone();
                                s.filter(cx)
                            })),
                    );
                }
                list = list.child(tags);
            }
            let card_width = ((interior + 12.) / cols as f32 - 12.).floor();
            for chunk in items.chunks(cols) {
                let cards = chunk
                    .iter()
                    .map(|(n, item)| self.card(*n, item, card_width, cx));
                list = list.child(if g.compact {
                    column().flex_shrink_0().children(cards)
                } else {
                    row().flex_shrink_0().gap_3().children(cards)
                });
            }
        }
        let mut body = div()
            .id("browser")
            .track_focus(self.focus.as_ref().unwrap())
            .flex()
            .flex_1()
            .min_h_0()
            .child(
                column()
                    .flex_1()
                    .child(list)
                    .when(assets && lib.pages > 1 && !self.searching(), |d| {
                        d.child(self.pager(cx))
                    }),
            );
        if let Some(pos) = selected {
            let n = items[pos].0;
            let mut navigation = row().gap_1().child("详情").child(div().flex_1());
            for (key, icon, target) in [
                ("left", LEFT, pos.checked_sub(1)),
                ("right", RIGHT, Some(pos + 1)),
            ] {
                let arrow = square(key, icon, false);
                let Some(target) = target.filter(|&i| i < items.len()) else {
                    navigation = navigation.child(arrow.opacity(0.3).cursor_default());
                    continue;
                };
                let index = items[target].0;
                let row = 1 + usize::from(show_tags) + target / cols;
                navigation =
                    navigation.child(arrow.on_click(
                        cx.listener(move |s, _, w, cx| s.select_preview(index, row, w, cx)),
                    ));
                body = body.on_key_down(cx.listener(move |s, e: &KeyDownEvent, w, cx| {
                    if e.keystroke.key == key && e.keystroke.modifiers == Modifiers::default() {
                        s.select_preview(index, row, w, cx);
                    }
                }));
            }
            body = body.child(
                column()
                    .w(px(310.))
                    .flex_shrink_0()
                    .border_l_1()
                    .border_color(rgb(LINE))
                    .child(
                        navigation
                            .h_12()
                            .px_4()
                            .justify_between()
                            .flex_shrink_0()
                            .child(square("close", CLOSE, false).on_click(cx.listener(
                                |s, _, _, cx| {
                                    s.selected = None;
                                    cx.notify()
                                },
                            ))),
                    )
                    .child(
                        column()
                            .id(("info", n))
                            .flex_1()
                            .overflow_y_scroll()
                            .px_4()
                            .pb_4()
                            .child(self.details(&lib.rows[n], cx)),
                    ),
            );
        }
        body
    }
}

impl Render for Shelf {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let width = f32::from(window.viewport_size().width);
        let mut header = row()
            .px_6()
            .h(px(68.))
            .flex_shrink_0()
            .border_b_1()
            .border_color(rgb(LINE))
            .when(self.gallery.back.is_some(), |d| {
                d.child(
                    button("back", "返回", false).on_click(cx.listener(|s, _, _, cx| {
                        let page = s.restore_filters();
                        if s.tab == ASSETS {
                            s.browse(page, cx);
                        } else {
                            cx.notify();
                        }
                    })),
                )
            })
            .child(self.search_bar(window, cx))
            .child(
                square("refresh", REFRESH, false)
                    .when(self.busy.is_some(), |d| d.opacity(0.4).cursor_default())
                    .on_click(cx.listener(|s, _, _, cx| {
                        if s.busy.is_some() {
                            return;
                        }
                        s.start(Job::Read, cx);
                        if s.tab == ASSETS {
                            s.browse(s.gallery.assets.page, cx);
                        }
                    })),
            )
            .child(self.action(
                "check",
                Job::Check,
                self.tab == 2 && self.library.release.is_empty(),
                cx,
            ));
        if self.tab == 2 || self.library.rows.iter().any(|i| i.status == "update") {
            header = header.child(self.action("all", Job::All, true, cx));
        }
        let show_log = self.failed
            || self.busy.is_some()
            || self.expanded
            || !self.library.release.is_empty()
            || self.message.contains('\n');
        let status = row()
            .px_5()
            .h_12()
            .flex_shrink_0()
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

        div()
            .size_full()
            .flex()
            .bg(white())
            .text_size(px(14.))
            .text_color(rgb(INK))
            .id("shelf")
            .on_key_down(cx.listener(|s, e: &KeyDownEvent, w, cx| {
                let k = &e.keystroke;
                if k.key == "f" && (k.modifiers.platform || k.modifiers.control) {
                    s.gallery.select_all = true;
                    s.gallery.focus.as_ref().unwrap().focus(w, cx);
                    cx.notify();
                } else if k.key == "escape" && s.gallery.marked.is_none() {
                    s.selected = None;
                    s.sorting = false;
                    s.tools = false;
                    s.expanded = false;
                    cx.notify();
                }
            }))
            .child(self.sidebar(cx))
            .child(
                column()
                    .flex_1()
                    .child(header)
                    .when(self.library.repair, |d| {
                        d.child(
                            muted(self.library.hint.clone())
                                .px_6()
                                .py_2()
                                .bg(rgb(0xfff2da)),
                        )
                    })
                    .when(self.tools || self.library.repair, |d| {
                        d.child(self.toolbox(cx))
                    })
                    .child(self.browser(width, cx))
                    .when(show_log, |d| d.child(status))
                    .when(self.expanded, |d| {
                        d.child(
                            div()
                                .id("log-body")
                                .h(px(126.))
                                .flex_shrink_0()
                                .overflow_y_scroll()
                                .px_5()
                                .py_2()
                                .text_size(px(13.))
                                .bg(rgb(0xf7f7fb))
                                .child(self.message.clone()),
                        )
                    }),
            )
    }
}
