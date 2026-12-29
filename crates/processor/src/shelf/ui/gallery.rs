use super::*;
use anyhow::{Result, ensure};
use std::{collections::BTreeSet, fs, ops::Range};

#[derive(Default)]
pub(super) struct Gallery {
    pub assets: Library,
    pub favorites: BTreeSet<String>,
    pub starred: bool,
    pub compact: bool,
    pub query: String,
    focus: Option<FocusHandle>,
    marked: Option<Range<usize>>,
    compare: Option<Item>,
    kind: usize,
}
const TYPES: [(&str, &str); 11] = [
    ("", "全部"),
    ("paintoppresets", "预设"),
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
    pub(super) fn load(&mut self, cx: &Context<Shelf>) {
        self.focus = Some(cx.focus_handle());
        self.favorites = load_favorites().unwrap_or_default();
    }
    fn change_star(&mut self, key: &str) -> Result<()> {
        let mut next = load_favorites()?;
        if !next.remove(key) {
            next.insert(key.to_owned());
        }
        save("shelf-stars.json", &next)?;
        self.favorites = next;
        Ok(())
    }
}
impl Shelf {
    pub(super) fn browse(&mut self, page: usize, cx: &mut Context<Self>) {
        let g = &self.gallery;
        self.start(
            Job::Browse(
                serde_json::json!({"query":g.query,"page":page,"kind":TYPES[g.kind].0,
          "starred":g.starred,"favorites":g.favorites})
                .to_string(),
            ),
            cx,
        )
    }
    fn filter(&mut self, cx: &mut Context<Self>) {
        self.selected = 0;
        if self.tab == 5 {
            self.browse(0, cx)
        }
        cx.notify();
    }
    pub(super) fn search_bar(&self, cx: &Context<Self>) -> Div {
        let g = &self.gallery;
        let focus = g.focus.clone().unwrap();
        let target = focus.clone();
        let view = cx.entity();
        let field = row()
            .id("search")
            .relative()
            .flex_1()
            .min_w_0()
            .h_9()
            .px_3()
            .rounded_lg()
            .bg(rgb(0xf7f7fa))
            .border_1()
            .border_color(rgb(LINE))
            .track_focus(&focus)
            .focus(|d| d.border_color(rgb(VIOLET)))
            .cursor_text()
            .on_click(move |_, window, cx| target.focus(window, cx))
            .on_key_down(cx.listener(|this, event: &KeyDownEvent, window, cx| {
                let k = &event.keystroke;
                if this.gallery.marked.is_some() {
                    return;
                }
                match k.key.as_str() {
                    "backspace" => {
                        this.gallery.query.pop();
                    }
                    "escape" => this.gallery.query.clear(),
                    "enter" | "return" => {
                        this.filter(cx);
                        return;
                    }
                    "v" if k.modifiers.platform || k.modifiers.control => {
                        if let Some(text) = cx.read_from_clipboard().and_then(|i| i.text()) {
                            this.replace_text_in_range(None, &text, window, cx)
                        }
                        return;
                    }
                    _ => return,
                }
                this.selected = 0;
                cx.notify()
            }))
            .child(if g.query.is_empty() {
                muted("搜索名称、来源或标签   ↵")
            } else {
                div().truncate().child(g.query.clone())
            })
            .child(
                canvas(
                    |_, _, _| (),
                    move |bounds, _, window, cx| {
                        window.handle_input(&focus, ElementInputHandler::new(bounds, view), cx)
                    },
                )
                .absolute()
                .size_full(),
            );
        let mut bar = row()
            .child(field)
            .child(
                button("submit", "搜索", false)
                    .on_click(cx.listener(|this, _, _, cx| this.filter(cx))),
            )
            .child(
                button("clear", "清空", false).on_click(cx.listener(|this, _, _, cx| {
                    this.gallery.query.clear();
                    this.gallery.marked = None;
                    this.filter(cx);
                })),
            )
            .child(
                button("stars", "★ 收藏", g.starred).on_click(cx.listener(|this, _, _, cx| {
                    this.gallery.starred = !this.gallery.starred;
                    this.filter(cx);
                })),
            );
        if self.tab == 5 {
            let page = g.assets.page;
            let pages = g.assets.pages;
            bar = bar
                .child(
                    button("layout", if g.compact { "网格" } else { "列表" }, false).on_click(
                        cx.listener(|this, _, _, cx| {
                            this.gallery.compact = !this.gallery.compact;
                            cx.notify()
                        }),
                    ),
                )
                .child(
                    button("prev", "‹", false).on_click(cx.listener(move |this, _, _, cx| {
                        if page > 0 {
                            this.browse(page - 1, cx)
                        }
                    })),
                )
                .child(muted(format!("{} / {}", (page + 1).min(pages), pages)))
                .child(
                    button("next", "›", false).on_click(cx.listener(move |this, _, _, cx| {
                        if page + 1 < pages {
                            this.browse(page + 1, cx)
                        }
                    })),
                );
        }
        let mut out = column().gap_2().mb_2().child(bar);
        if self.tab == 5 {
            let mut types = row().gap_1().flex_wrap();
            for (n, (_, title)) in TYPES.iter().enumerate() {
                types = types.child(
                    row()
                        .id(("kind", n))
                        .px_2()
                        .h_7()
                        .rounded_md()
                        .cursor_pointer()
                        .when(g.kind == n, |d| d.bg(rgb(TINT)).text_color(rgb(VIOLET)))
                        .child(*title)
                        .on_click(cx.listener(move |this, _, _, cx| {
                            this.gallery.kind = n;
                            this.filter(cx)
                        })),
                );
            }
            out = out.child(types)
        }
        out
    }
    pub(super) fn tools_for(&self, item: &Item, cx: &Context<Self>) -> Div {
        let key = item.key();
        let starred = self.gallery.favorites.contains(&key);
        let mut bar = row().child(
            button(
                "star",
                if starred {
                    "★ 已收藏"
                } else {
                    "☆ 收藏"
                },
                starred,
            )
            .on_click(cx.listener(move |this, _, _, cx| {
                if let Err(e) = this.gallery.change_star(&key) {
                    this.message = e.to_string();
                    this.failed = true
                } else if this.gallery.starred {
                    this.filter(cx)
                }
                cx.notify()
            })),
        );
        if item.kind == "folder" || item.name.ends_with(".bundle") {
            let name = item.name.clone();
            bar = bar.child(button("see", "浏览内容", false).on_click(cx.listener(
                move |this, _, _, cx| {
                    this.gallery.kind = TYPES.iter().position(|(k, _)| *k == name).unwrap_or(0);
                    this.gallery.query = if this.gallery.kind == 0 {
                        name.clone()
                    } else {
                        String::new()
                    };
                    this.gallery.starred = false;
                    this.browse(0, cx)
                },
            )));
        }
        bar
    }
    pub(super) fn asset_details(&self, item: &Item, cx: &Context<Self>) -> Div {
        let mut body = column()
            .gap_2()
            .child(tile(item, 170.))
            .child(muted(item.filename.clone()))
            .child(muted(item.labels.clone()));
        if item.kind != "paintoppresets" {
            return body;
        }
        let pin = item.clone();
        let name = item.name.clone();
        let filename = item.filename.clone();
        let digest = item.pin.clone();
        body=body.child(row().child(button("try","试画",true).on_click(cx.listener(move|this,_,_,cx|{
            match save("shelf-trial.json",&serde_json::json!({"name":name,"filename":filename,"md5sum":digest})){
                Ok(())=>{this.message="已选中预设。请在 Krita 的「工具 → 脚本 → Shelf 试画」中打开新画布。首次使用请先导入 Shelf Trial 插件。".into();this.failed=false},
                Err(e)=>{this.message=e.to_string();this.failed=true}
            }
            this.expanded=true;cx.notify();
        }))).child(button("compare",if self.gallery.compare.is_some(){"取消对比"}else{"设为对比基准"},false)
            .on_click(cx.listener(move|this,_,_,cx|{
                this.gallery.compare=if this.gallery.compare.is_some(){None}else{Some(pin.clone())};cx.notify()
            }))));
        if item.params.is_empty() {
            return body.child(muted("当前来源无法核验预设参数。"));
        }
        if let Some(other) = &self.gallery.compare {
            body = body.child(muted(format!("基准 · {}", other.name)));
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
        let n = self.gallery.query.encode_utf16().count();
        Some(UTF16Selection {
            range: n..n,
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
        replace(
            &mut self.gallery.query,
            r.or(self.gallery.marked.take()),
            text,
        );
        self.selected = 0;
        cx.notify();
    }
    fn replace_and_mark_text_in_range(
        &mut self,
        r: Option<Range<usize>>,
        text: &str,
        _: Option<Range<usize>>,
        _: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.gallery.marked = Some(replace(
            &mut self.gallery.query,
            r.or(self.gallery.marked.take()),
            text,
        ));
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
fn ime_offsets_use_utf16() {
    let mut text = "🖌".to_owned();
    let r = replace(&mut text, None, "hua");
    replace(&mut text, Some(r), "画");
    assert_eq!(text, "🖌画");
}
