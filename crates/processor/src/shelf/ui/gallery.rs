use super::*;
use anyhow::{Result, ensure};
use std::{collections::BTreeSet, fs, ops::Range};

pub(super) struct ReturnTo {
    tab: usize,
    scope: usize,
    query: String,
    kind: usize,
    sort: usize,
    tag: String,
    starred: bool,
    page: usize,
}

#[derive(Default)]
pub(super) struct Gallery {
    pub back: Option<ReturnTo>,
    pub assets: Library,
    pub favorites: BTreeSet<String>,
    pub starred: bool,
    pub compact: bool,
    pub query: String,
    pub select_all: bool,
    pub focus: Option<FocusHandle>,
    pub tag: String,
    pub source: String,
    pub sort: usize,
    pub loading: bool,
    pub error: Option<String>,
    pub favorites_error: Option<String>,
    pub pending: Option<String>,
    debounce: Option<Task<()>>,
    pub marked: Option<Range<usize>>,
    compare: Option<Item>,
    pub kind: usize,
}
pub(super) const SORTS: [(&str, &str); 4] = [
    ("discover", "发现"),
    ("recent", "最近收录"),
    ("name", "名称"),
    ("source", "来源"),
];
pub(super) const TYPES: [(&str, &str); 11] = [
    ("", "全部"),
    ("paintoppresets", "笔刷预设"),
    ("brushes", "笔尖"),
    ("patterns", "纹理"),
    ("palettes", "调色板"),
    ("gradients", "渐变"),
    ("workspaces", "工作区"),
    ("windowlayouts", "布局"),
    ("symbols", "符号"),
    ("gamutmasks", "色域蒙版"),
    ("seexpr_scripts", "生成器"),
];

fn prefs() -> Result<std::path::PathBuf> {
    let dir = library::resource_dir()?.with_file_name("krita-plugin-maintenance");
    ensure!(!dir.is_symlink(), "维护目录是链接");
    Ok(dir)
}
fn save(name: &str, value: &impl serde::Serialize) -> Result<()> {
    ensure!(!cfg!(windows), "只读：未确认 Windows 宿主及资源目录归属");
    let dir = prefs()?;
    fs::create_dir_all(&dir)?;
    let mut tmp = tempfile::NamedTempFile::new_in(&dir)?;
    serde_json::to_writer(&mut tmp, value)?;
    tmp.as_file().sync_all()?;
    tmp.persist(dir.join(name))?;
    Ok(())
}
fn load_favorites() -> Result<BTreeSet<String>> {
    let path = prefs()?.join("shelf-stars.json");
    ensure!(!path.is_symlink(), "收藏文件不能是链接");
    if !path.try_exists()? {
        return Ok(Default::default());
    }
    Ok(serde_json::from_slice(&fs::read(path)?)?)
}
impl Gallery {
    fn selection(&self) -> Range<usize> {
        let end = self.query.encode_utf16().count();
        if self.select_all { 0..end } else { end..end }
    }
    fn insert(&mut self, range: Option<Range<usize>>, text: &str) -> Range<usize> {
        let range = range
            .or(self.marked.take())
            .unwrap_or_else(|| self.selection());
        self.select_all = false;
        replace(&mut self.query, Some(range), text)
    }
    pub(super) fn load(&mut self, cx: &Context<Shelf>) -> Result<()> {
        self.focus = Some(cx.focus_handle());
        self.reload_stars()
    }
    fn reload_stars(&mut self) -> Result<()> {
        self.favorites = load_favorites()?;
        Ok(())
    }
    fn change_star(&mut self, key: &str) -> Result<()> {
        let mut next = load_favorites()?;
        if !next.remove(key) {
            next.insert(key.to_owned());
        }
        save("shelf-stars.json", &next)?;
        self.favorites_error = None;
        self.favorites = next;
        Ok(())
    }
}

impl Shelf {
    pub(super) fn browse(&mut self, page: usize, cx: &mut Context<Self>) {
        let g = &mut self.gallery;
        g.debounce = None;
        let request = serde_json::json!({
            "query":g.query,"page":page,"kind":TYPES[g.kind].0,"sort":SORTS[g.sort].0,
            "source":g.source,"tag":g.tag,"starred":g.starred,"favorites":g.favorites
        })
        .to_string();
        self.selected = None;
        g.error = None;
        g.pending = Some(request);
        self.fetch_page(cx);
        cx.notify();
    }

    // Allow one reader at a time. Rapid edits replace only the queued request.
    fn fetch_page(&mut self, cx: &mut Context<Self>) {
        if self.gallery.loading {
            return;
        }
        let Some(request) = self.gallery.pending.take() else {
            return;
        };
        self.gallery.loading = true;
        let read = cx
            .background_executor()
            .spawn(async move { Job::browse(&request) });
        cx.spawn(async move |this, cx| {
            let result = read.await;
            let _ = this.update(cx, |s, cx| {
                s.gallery.loading = false;
                if s.tab != ASSETS || s.gallery.debounce.is_some() {
                    return;
                }
                if s.gallery.pending.is_some() {
                    s.fetch_page(cx);
                    return;
                }
                for item in &s.gallery.assets.rows {
                    if let Some(image) = &item.preview {
                        image.clone().remove_asset(cx);
                    }
                }
                s.gallery.assets = match result {
                    Ok(lib) => lib,
                    Err(err) => {
                        s.gallery.error = Some(format!("{err:#}"));
                        Library::default()
                    }
                };
                s.selected = None;
                s.scroll.set_offset(point(px(0.), px(0.)));
                cx.notify();
            });
        })
        .detach();
    }

    pub(super) fn reset_filters(&mut self) {
        self.sorting = false;
        self.scope = 0;
        let g = &mut self.gallery;
        g.back = None;
        g.query.clear();
        g.select_all = false;
        g.marked = None;
        g.kind = 0;
        g.tag.clear();
        g.source.clear();
        g.sort = 0;
        g.debounce = None;
        g.pending = None;
        self.selected = None;
        self.scroll.set_offset(point(px(0.), px(0.)));
    }

    fn open_contents(&mut self, name: &str) {
        let g = &self.gallery;
        let back = ReturnTo {
            tab: self.tab,
            scope: self.scope,
            query: g.query.clone(),
            kind: g.kind,
            sort: g.sort,
            tag: g.tag.clone(),
            starred: g.starred,
            page: g.assets.page,
        };
        self.reset_filters();
        self.tab = ASSETS;
        self.gallery.starred = false;
        self.gallery.back = Some(back);
        if let Some(kind) = TYPES.iter().position(|(k, _)| *k == name) {
            self.gallery.kind = kind;
        } else {
            self.gallery.source = name.to_owned();
        }
    }

    pub(super) fn restore_filters(&mut self) -> usize {
        let Some(back) = self.gallery.back.take() else {
            return 0;
        };
        self.reset_filters();
        self.tab = back.tab;
        self.scope = back.scope;
        let g = &mut self.gallery;
        g.query = back.query;
        g.kind = back.kind;
        g.sort = back.sort;
        g.tag = back.tag;
        g.starred = back.starred;
        back.page
    }

    pub(super) fn switch(&mut self, tab: usize, starred: bool, cx: &mut Context<Self>) {
        self.reset_filters();
        self.tab = tab;
        if starred {
            self.gallery.favorites_error =
                self.gallery.reload_stars().err().map(|err| err.to_string());
        }
        self.gallery.starred = starred;
        self.tools = false;
        self.filter(cx);
    }

    pub(super) fn filter(&mut self, cx: &mut Context<Self>) {
        self.selected = None;
        self.scroll.set_offset(point(px(0.), px(0.)));
        if self.tab == ASSETS {
            self.browse(0, cx);
        }
        cx.notify();
    }

    pub(super) fn choose_kind(&mut self, kind: usize, cx: &mut Context<Self>) {
        self.gallery.kind = kind;
        self.gallery.tag.clear();
        self.filter(cx);
    }

    fn edited(&mut self, cx: &mut Context<Self>) {
        if self.tab != ASSETS {
            self.filter(cx);
            return;
        }
        self.selected = None;
        self.gallery.pending = None;
        let timer = cx
            .background_executor()
            .timer(std::time::Duration::from_millis(200));
        self.gallery.debounce = Some(cx.spawn(async move |this, cx| {
            timer.await;
            let _ = this.update(cx, |s, cx| s.filter(cx));
        }));
        cx.notify()
    }

    pub(super) fn searching(&self) -> bool {
        self.tab == ASSETS && (self.gallery.loading || self.gallery.debounce.is_some())
    }

    pub(super) fn search_bar(&self, window: &Window, cx: &Context<Self>) -> Div {
        let g = &self.gallery;
        let focus = g.focus.clone().unwrap();
        let focused = focus.is_focused(window);
        let target = focus.clone();
        let view = cx.entity();
        let field = row()
            .id("search")
            .relative()
            .flex_1()
            .min_w_0()
            .max_w(px(540.))
            .h(px(40.))
            .px_3()
            .rounded_lg()
            .bg(rgb(0xf4f4f8))
            .border_1()
            .border_color(rgb(0xeeeef4))
            .track_focus(&focus)
            .focus(|d| d.border_color(rgb(VIOLET)).bg(white()))
            .cursor_text()
            .on_click(cx.listener(move |s, _, window, cx| {
                s.gallery.select_all = false;
                target.focus(window, cx);
                cx.notify()
            }))
            .on_key_down(cx.listener(|this, event: &KeyDownEvent, window, cx| {
                let k = &event.keystroke;
                if this.gallery.marked.is_some() {
                    return;
                }
                match k.key.as_str() {
                    "a" if k.modifiers.platform || k.modifiers.control => {
                        this.gallery.select_all = true;
                        cx.notify();
                    }
                    "backspace" | "delete" => {
                        if this.gallery.select_all {
                            this.gallery.query.clear();
                            this.gallery.select_all = false;
                        } else if k.key == "backspace" {
                            this.gallery.query.pop();
                        }
                        this.edited(cx);
                    }
                    "escape" => {
                        this.gallery.query.clear();
                        this.filter(cx);
                        this.focus.as_ref().unwrap().focus(window, cx);
                    }
                    "enter" | "return" => this.filter(cx),
                    "v" if k.modifiers.platform || k.modifiers.control => {
                        if let Some(text) = cx.read_from_clipboard().and_then(|i| i.text()) {
                            this.replace_text_in_range(None, &text, window, cx)
                        }
                    }
                    _ => {}
                }
            }))
            .child(icon(SEARCH, 18., if focused { VIOLET } else { MUTED }))
            .child(
                row()
                    .flex_1()
                    .min_w_0()
                    .gap_0()
                    .overflow_hidden()
                    .when(focused && g.query.is_empty(), |d| {
                        d.child(div().w_px().h_4().bg(rgb(VIOLET)).mr_1())
                    })
                    .child(if g.query.is_empty() {
                        muted(if self.tab == ASSETS {
                            "搜索素材名称、标签或来源"
                        } else {
                            "搜索当前分类"
                        })
                        .truncate()
                    } else {
                        div()
                            .truncate()
                            .when(g.select_all && focused, |d| d.bg(rgb(0xdad5ff)))
                            .child(g.query.clone())
                    })
                    .when(focused && !g.select_all && !g.query.is_empty(), |d| {
                        d.child(div().w_px().h_4().bg(rgb(VIOLET)))
                    }),
            )
            .child(
                canvas(
                    |_, _, _| (),
                    move |bounds, _, window, cx| {
                        window.handle_input(&focus, ElementInputHandler::new(bounds, view), cx)
                    },
                )
                .absolute()
                .size_full(),
            )
            .when(!focused && g.query.is_empty(), |d| {
                d.child(
                    muted(if cfg!(windows) { "Ctrl F" } else { "⌘ F" })
                        .text_xs()
                        .px_1p5()
                        .rounded_md()
                        .border_1()
                        .border_color(rgb(LINE)),
                )
            })
            .when(!g.query.is_empty(), |d| {
                d.child(
                    row()
                        .id("clear")
                        .size_6()
                        .justify_center()
                        .rounded_full()
                        .cursor_pointer()
                        .hover(|d| d.bg(rgb(LINE)))
                        .child(icon(CLOSE, 15., MUTED))
                        .on_click(cx.listener(|s, _, _, cx| {
                            s.gallery.query.clear();
                            s.gallery.marked = None;
                            s.filter(cx)
                        })),
                )
            });
        row().flex_1().min_w_0().child(field)
    }

    pub(super) fn star(&self, n: usize, item: &Item, cx: &Context<Self>) -> Stateful<Div> {
        let key = item.key();
        let active = self.gallery.favorites.contains(&key);
        row()
            .id(("heart", n))
            .flex_shrink_0()
            .size(px(29.))
            .rounded_full()
            .justify_center()
            .bg(white())
            .cursor_pointer()
            .hover(|d| d.bg(rgb(0xffe8ee)))
            .child(glyph(
                HEART,
                16.,
                if active { 0xe34b71 } else { 0x636478 },
                active,
            ))
            .on_click(cx.listener(move |s, _, _, cx| {
                cx.stop_propagation();
                if let Err(e) = s.gallery.change_star(&key) {
                    s.message = format!("收藏未保存 · {e}");
                    s.failed = true;
                    s.expanded = true;
                } else if s.gallery.starred {
                    s.filter(cx);
                }
                cx.notify()
            }))
    }

    pub(super) fn tools_for(&self, item: &Item, cx: &Context<Self>) -> Div {
        let mut bar = row().child(self.star(usize::MAX, item, cx)).child(muted(
            if self.gallery.favorites.contains(&item.key()) {
                "已收藏"
            } else {
                "收藏"
            },
        ));
        if item.category.is_empty()
            && (item.kind == "folder"
                || (item.name.ends_with(".bundle") && item.installed() && !item.plugin()))
        {
            let name = item.name.clone();
            bar = bar.child(button("see", "浏览内容", false).on_click(cx.listener(
                move |s, _, _, cx| {
                    s.open_contents(&name);
                    s.browse(0, cx);
                },
            )));
        }
        bar
    }

    pub(super) fn asset_details(&self, item: &Item, cx: &Context<Self>) -> Div {
        let mut body = column().gap_3();
        if item.origin().to_ascii_lowercase().ends_with(".bundle")
            && item.origin() != self.gallery.source
        {
            let source = item.origin().to_owned();
            body = body.child(
                button("related", "浏览同包素材", false).on_click(cx.listener(
                    move |s, _, _, cx| {
                        s.open_contents(&source);
                        s.filter(cx)
                    },
                )),
            );
        }
        if item.kind == "paintoppresets" {
            let pin = item.clone();
            let trial =
                serde_json::json!({"name":item.name,"filename":item.filename,"md5sum":item.pin});
            body=body.child(row().flex_wrap()
                .child(button("try","试画",true).on_click(cx.listener(move|s,_,_,cx|{
                    match save("shelf-trial.json",&trial){
                        Ok(())=>{s.message="预设已选好，请在 Krita 打开「工具 → 脚本 → Shelf 试画」。\n首次使用请先导入 Shelf-Trial.zip，启用插件后重启 Krita。".into();s.failed=false},
                        Err(e)=>{s.message=format!("未能保存试画预设 · {e}");s.failed=true}
                    }
                    s.expanded=true;cx.notify();
                })))
                .child(button("compare",if self.gallery.compare.is_some(){"结束对比"}else{"设为对比基准"},false)
                .on_click(cx.listener(move|s,_,_,cx|{
                    s.gallery.compare=if s.gallery.compare.is_some(){None}else{Some(pin.clone())};cx.notify()
                }))));
        }
        body = body
            .child(
                column()
                    .gap_1()
                    .child(muted("来源"))
                    .child(div().child(item.origin().to_owned()))
                    .child(muted(item.filename.clone())),
            )
            .when(!item.labels.is_empty(), |d| {
                d.child(muted(item.labels.clone()))
            })
            .child(muted(format!(
                "资源摘要  {}",
                item.pin.chars().take(16).collect::<String>()
            )));
        if item.kind != "paintoppresets" {
            return body;
        }
        if item.params.is_empty() {
            return body.child(muted("当前来源无法核验预设参数。"));
        }
        if let Some(other) = &self.gallery.compare {
            body = body.child(
                row().child(tile(other, 44.)).child(
                    column()
                        .flex_1()
                        .child(muted("对比基准"))
                        .child(div().child(other.name.clone())),
                ),
            );
            if other.key() == item.key() {
                return body.child(muted("再选一支笔刷，即可查看参数差异。"));
            }
            if other.params.is_empty() {
                return body.child(muted("基准没有可核验的参数。"));
            }
            let keys: BTreeSet<_> = other.params.keys().chain(item.params.keys()).collect();
            let mut diffs = 0;
            for key in keys {
                let prev = other.params.get(key);
                let now = item.params.get(key);
                if prev != now {
                    body = body.child(muted(format!(
                        "{key}   {} → {}",
                        prev.map_or("·", String::as_str),
                        now.map_or("·", String::as_str)
                    )));
                    diffs += 1;
                }
            }
            if diffs == 0 {
                body = body.child(muted("已读取的标量参数一致。"))
            }
        } else {
            body = body.child(
                button(
                    "params",
                    &format!(
                        "{} {} 项参数",
                        if self.parameters { "收起" } else { "查看" },
                        item.params.len()
                    ),
                    false,
                )
                .on_click(cx.listener(|s, _, _, cx| {
                    s.parameters = !s.parameters;
                    cx.notify()
                })),
            );
            if !self.parameters {
                return body;
            }
            for (key, value) in &item.params {
                body = body.child(muted(format!("{key}   {value}")))
            }
        }
        body
    }
}

fn replace(query: &mut String, range: Option<Range<usize>>, s: &str) -> Range<usize> {
    let mut u: Vec<_> = query.encode_utf16().collect();
    let r = range
        .filter(|r| r.start <= r.end && r.end <= u.len())
        .unwrap_or(u.len()..u.len());
    let t: Vec<_> = s
        .chars()
        .filter(|c| !c.is_control())
        .take(256)
        .collect::<String>()
        .encode_utf16()
        .collect();
    if u.len() - r.len() + t.len() > 512 {
        return u.len()..u.len();
    }
    let new = r.start..r.start + t.len();
    u.splice(r, t);
    if let Ok(text) = String::from_utf16(&u) {
        *query = text
    }
    new
}
impl EntityInputHandler for Shelf {
    fn text_for_range(
        &mut self,
        r: Range<usize>,
        _: &mut Option<Range<usize>>,
        _: &mut Window,
        _: &mut Context<Self>,
    ) -> Option<String> {
        String::from_utf16(
            self.gallery
                .query
                .encode_utf16()
                .collect::<Vec<_>>()
                .get(r)?,
        )
        .ok()
    }
    fn selected_text_range(
        &mut self,
        _: bool,
        _: &mut Window,
        _: &mut Context<Self>,
    ) -> Option<UTF16Selection> {
        Some(UTF16Selection {
            range: self.gallery.selection(),
            reversed: false,
        })
    }
    fn marked_text_range(&self, _: &mut Window, _: &mut Context<Self>) -> Option<Range<usize>> {
        self.gallery.marked.clone()
    }
    fn unmark_text(&mut self, _: &mut Window, _: &mut Context<Self>) {
        self.gallery.marked = None
    }
    fn replace_text_in_range(
        &mut self,
        r: Option<Range<usize>>,
        text: &str,
        _: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if matches!(text, "\n" | "\r") {
            self.filter(cx);
            return;
        }
        self.gallery.insert(r, text);
        self.edited(cx);
    }
    fn replace_and_mark_text_in_range(
        &mut self,
        r: Option<Range<usize>>,
        text: &str,
        _: Option<Range<usize>>,
        _: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.gallery.marked = Some(self.gallery.insert(r, text));
        cx.notify();
    }
    fn bounds_for_range(
        &mut self,
        _: Range<usize>,
        b: Bounds<Pixels>,
        _: &mut Window,
        _: &mut Context<Self>,
    ) -> Option<Bounds<Pixels>> {
        Some(b)
    }
    fn character_index_for_point(
        &mut self,
        _: Point<Pixels>,
        _: &mut Window,
        _: &mut Context<Self>,
    ) -> Option<usize> {
        None
    }
}
#[::core::prelude::v1::test]
fn return_from_bundle_restores_filtered_page_without_reusing_old_selection() {
    let mut s = Shelf {
        tab: ASSETS,
        selected: Some(1),
        ..Default::default()
    };
    s.gallery.starred = true;
    s.gallery.query = "ink".into();
    s.gallery.tag = "Sketch".into();
    s.gallery.sort = 1;
    s.gallery.kind = 1;
    s.gallery.assets.page = 2;
    s.open_contents("Sketch_Set.bundle");
    assert!(s.gallery.query.is_empty() && !s.gallery.starred);
    assert_eq!(s.gallery.source, "Sketch_Set.bundle");
    assert_eq!(s.restore_filters(), 2);
    assert_eq!((s.gallery.kind, s.gallery.sort), (1, 1));
    assert_eq!(s.gallery.query, "ink");
    assert_eq!(s.gallery.tag, "Sketch");
    assert!(s.gallery.starred && s.selected.is_none() && s.gallery.back.is_none());
    s.tab = 1;
    s.scope = 2;
    s.open_contents("Ink.bundle");
    s.restore_filters();
    assert_eq!((s.tab, s.scope), (1, 2));
}

#[::core::prelude::v1::test]
fn ime_offsets_use_utf16() {
    let mut text = "🖌".to_owned();
    let r = replace(&mut text, None, "hua");
    replace(&mut text, Some(r), "画");
    assert_eq!(text, "🖌画");
    let mut g = Gallery {
        query: text,
        select_all: true,
        ..Default::default()
    };
    g.marked = Some(g.insert(None, "bi"));
    g.insert(None, "笔");
    assert_eq!(g.query, "笔");
    assert_eq!(g.selection(), 1..1);
}
