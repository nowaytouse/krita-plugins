pub(super) fn plugin_icon(module: &str) -> &'static str {
    match module {
        "ai_diffusion" => {
            "M10 3Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 3ZM18 2v6m-3-3h6M19 17v4m-2-2h4"
        }
        "blender_layer2" => "m2 8 10-5 10 5-10 5Zm0 4 10 5 10-5M2 16l10 5 10-5",
        "brush_variants" => BRUSH,
        "comics_preview_docker" => "M3 3h18v18H3ZM3 11h18M10 11l-2 10M14 3v8",
        "krita-redesign" => "M2 4h20v16H2ZM2 9h20M8 9v11M5 6.5h.5m2 0H8",
        "pigment_o" => {
            "M12 2a10 10 0 1 0 0 20c4 0-2-6 4-6 10 0 6-14-4-14ZM6 12h.5m1-4H8m4-2h.5m4 2h.5"
        }
        "shortcut_composer" => {
            "M3 5h18v14H3Zm3 4h.2M10 9h.2M14 9h.2M18 9h.2M6 12h.2M10 12h.2M14 12h.2M18 12h.2M8 15h8"
        }
        "timer_watch" => "M12 5a8.5 8.5 0 1 1-.1 0ZM10 2h4m-2 0v3m0 4v5l3 2m3-9 2-2",
        _ => PLUGIN,
    }
}

use super::*;
use std::sync::LazyLock;

pub(super) static DUSK: LazyLock<Arc<Image>> = LazyLock::new(|| {
    Arc::new(Image::from_bytes(
        ImageFormat::Svg,
        include_bytes!("dusk.svg").to_vec(),
    ))
});

pub(super) fn logo() -> Div {
    row()
        .size(px(34.))
        .relative()
        .children(
            [(0x9278ff, 0.), (0xe996ce, 9.), (0xffb770, 18.)].map(|(color, x)| {
                div()
                    .absolute()
                    .left(px(x))
                    .top(px(x * 0.43))
                    .w(px(12.))
                    .h(px(26. - x * 0.44))
                    .rounded_full()
                    .bg(rgb(color))
            }),
        )
}

pub(super) const HEART: &str = "M12 21 3.7 12.7C-2 6.5 6 0 12 6.9 18 0 26 6.5 20.3 12.7Z";
pub(super) const GRID: &str = "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z";
pub(super) const LIST: &str = "M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11";
pub(super) const CLOSE: &str = "M6 6l12 12M6 18 18 6";
pub(super) const SEARCH: &str = "M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM16 16l5 5";
pub(super) const BRUSH: &str = "M9 13 18 3q4-2 3 2l-10 11M3 21c4-2 0-5 4-7q4-1 4 3c-1 4-5 4-8 4Z";
pub(super) const PACK: &str = "m3 7 9-5 9 5v10l-9 5-9-5Zm0 0 9 5 9-5m-9 5v10M7.5 4.5l9 5";
pub(super) const PLUGIN: &str = "M4 4h6V3a2 2 0 1 1 4 0v1h6v6h-1a2 2 0 1 0 0 4h1v6h-6v-1a2 2 0 1 0-4 0v1H4v-6H3a2 2 0 1 1 0-4h1z";
pub(super) const COMPASS: &str = "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Zm-6-4-6 2-2 6 6-2Z";
pub(super) const UPDATE: &str = "M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4";
pub(super) const REFRESH: &str =
    "M20 4v6h-6M4 20v-6h6M4 9a8.5 8.5 0 0 1 16 1M4 14a8.5 8.5 0 0 0 16 1";
pub(super) const FOLDER: &str = "M2 7q0-2 2-2h5l2 2h9q2 0 2 2v9q0 2-2 2H4q-2 0-2-2ZM2 10H22";
pub(super) const TOOLS: &str = "M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z";
pub(super) const RIGHT: &str = "M9 5l7 7-7 7";
pub(super) const LEFT: &str = "M15 5l-7 7 7 7";
pub(super) const ARROW: &str = "M3 12h17m-7-7 7 7-7 7";

pub(super) fn icon(path: &str, side: f32, color: u32) -> Svg {
    glyph(path, side, color, false)
}
pub(super) fn glyph(path: &str, side: f32, color: u32, filled: bool) -> Svg {
    let fill = if filled { "black" } else { "none" };
    let xml = format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><path d="{path}" fill="{fill}" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>"#
    );
    svg()
        .data(xml.as_bytes())
        .size(px(side))
        .flex_shrink_0()
        .text_color(rgb(color))
}
