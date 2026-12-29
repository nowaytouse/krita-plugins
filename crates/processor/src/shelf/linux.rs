// Linux deliberately exposes only the read-only, path-free diagnostic report.
use anyhow::{Context as _, Result, ensure};
use gpui::{prelude::*, *};
use serde::Deserialize;
use std::{env, process::Command};

#[derive(Deserialize)]
struct Report {
    platform: String,
    writable: bool,
    candidates: [Profile; 2],
}

#[derive(Deserialize)]
struct Profile {
    profile: String,
    resources: String,
    configuration: String,
    plugin_descriptors: Option<usize>,
    reason: Option<String>,
}

fn read() -> Result<Report> {
    let exe = env::current_exe()?.with_file_name("krita-plugins");
    let output = Command::new(&exe)
        .current_dir(exe.with_file_name("Resources"))
        .arg("diagnose")
        .output()?;
    ensure!(output.status.success(), "diagnosis failed");
    let report: Report = serde_json::from_slice(&output.stdout)?;
    ensure!(
        report.platform == "linux"
            && !report.writable
            && report.candidates[0].profile == "xdg"
            && report.candidates[1].profile == "flatpak",
        "unexpected report"
    );
    Ok(report)
}

#[derive(Default)]
struct Shelf {
    result: Option<Result<Report>>,
}

impl Shelf {
    fn refresh(&mut self, cx: &mut Context<Self>) {
        self.result = None;
        cx.notify();
        let task = cx.background_executor().spawn(async { read() });
        cx.spawn(async move |this, cx| {
            let result = task.await;
            let _ = this.update(cx, |this, cx| {
                this.result = Some(result);
                cx.notify();
            });
        })
        .detach();
    }
}

fn card(profile: &Profile, title: &'static str) -> Div {
    let count = profile
        .plugin_descriptors
        .map_or_else(|| "—".into(), |n| n.to_string());
    div()
        .flex()
        .flex_col()
        .flex_1()
        .gap_3()
        .p_5()
        .rounded_lg()
        .bg(rgb(0xffffff))
        .child(
            div()
                .text_size(px(18.))
                .font_weight(FontWeight::SEMIBOLD)
                .child(title),
        )
        .child(format!("Resources    {}", profile.resources))
        .child(format!("Settings        {}", profile.configuration))
        .child(format!("Plugin descriptors    {count}"))
        .when_some(profile.reason.clone(), |d, reason| {
            d.child(div().text_color(rgb(0xa34418)).child(reason))
        })
}

impl Render for Shelf {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let mut body = div()
            .size_full()
            .flex()
            .flex_col()
            .gap_4()
            .p_6()
            .bg(rgb(0xf5f5fa))
            .text_color(rgb(0x252437))
            .text_size(px(14.));
        let mut header = div()
            .flex()
            .items_center()
            .justify_between()
            .child(
                div()
                    .text_size(px(24.))
                    .font_weight(FontWeight::BOLD)
                    .child("Krita Shelf"),
            )
            .child(
                div()
                    .text_color(rgb(0x6246c5))
                    .child("Linux   /   Read only"),
            );
        if self.result.is_some() {
            header = header.child(
                div()
                    .id("refresh")
                    .rounded_lg()
                    .px_4()
                    .py_2()
                    .cursor_pointer()
                    .bg(rgb(0x6246c5))
                    .text_color(rgb(0xffffff))
                    .hover(|d| d.bg(rgb(0x5137b4)))
                    .child("Refresh")
                    .on_click(cx.listener(|this, _, _, cx| this.refresh(cx))),
            );
        }
        body = body
            .child(header)
            .child("Candidate profiles   ·   Check the active resource folder in Krita.");
        match &self.result {
            None => body.child("Checking local profiles…"),
            Some(Err(_)) => {
                window.set_window_title("Krita Shelf • Check installation");
                body.child("Cannot read profiles. Check Python 3.11+ and extract the complete Shelf package.")
                    .child("Run krita-plugins diagnose for details, then refresh.")
            }
            Some(Ok(report)) => {
                let [native, flatpak] = &report.candidates;
                window.set_window_title(&format!(
                    "Krita Shelf • {} descriptors",
                    native.plugin_descriptors.unwrap_or_default()
                        + flatpak.plugin_descriptors.unwrap_or_default()
                ));
                body.child(div().flex().gap_4().child(card(native,"Native / XDG")).child(card(flatpak,"Flatpak")))
                    .child("A descriptor does not confirm plugin loading. Portable AppImage paths may differ.")
                    .child("Maintained plugins require Krita 6 and PyQt6. Host version and Python support are unverified.")
            }
        }
    }
}

pub fn launch() -> Result<()> {
    ensure!(
        ["DISPLAY", "WAYLAND_DISPLAY"]
            .iter()
            .any(|key| env::var_os(key).is_some_and(|v| !v.is_empty())),
        "No graphical session. Run krita-plugins diagnose for a read-only report."
    );
    let exe = env::current_exe().context("Cannot locate Shelf")?;
    ensure!(
        exe.with_file_name("krita-plugins").is_file(),
        "Extract both Shelf executables together"
    );
    gpui_platform::application().run(|cx| {
        let bounds = Bounds::centered(None, size(px(850.), px(465.)), cx);
        let window = cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                window_min_size: Some(size(px(770.), px(440.))),
                titlebar: Some(TitlebarOptions {
                    title: Some("Krita Shelf".into()),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |_, cx| {
                cx.new(|cx| {
                    let mut shelf = Shelf::default();
                    shelf.refresh(cx);
                    shelf
                })
            },
        );
        cx.on_window_closed(|cx, _| cx.quit()).detach();
        cx.spawn(async move |cx| {
            if window.await.is_err() {
                eprintln!(
                    "Cannot open Shelf. Check graphics support or run krita-plugins diagnose."
                );
                cx.update(|cx| cx.quit());
            } else {
                cx.update(|cx| cx.activate(true));
            }
        })
        .detach();
    });
    Ok(())
}
