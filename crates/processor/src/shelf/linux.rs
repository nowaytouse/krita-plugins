// Start with path-free diagnostics. Each mutation requires a live host grant.
use anyhow::{Context as _, Result, ensure};
use gpui::{prelude::*, *};
use serde::Deserialize;
use std::{env, process::Command};

#[derive(Deserialize)]
struct Report {
    platform: String,
    writable: bool,
    candidates: [Profile; 2],
    ready: bool,
    #[serde(default)]
    plugins: std::collections::BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct Profile {
    profile: String,
    resources: String,
    configuration: String,
    plugin_descriptors: Option<usize>,
    reason: Option<String>,
}

fn helper() -> Result<Command> {
    let exe = env::current_exe()?.with_file_name("krita-plugins");
    let mut cmd = Command::new(&exe);
    cmd.current_dir(exe.with_file_name("Resources"))
        .env("KRITA_SHELF_CATALOG", "1")
        .env("KRITA_SHELF_VIEW", "1");
    Ok(cmd)
}

fn read() -> Result<Report> {
    let output = helper()?.arg("diagnose").output()?;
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
    selected: String,
    message: String,
    busy: bool,
    bridge_seen: bool,
}

impl Shelf {
    fn change(&mut self, op: &'static str, name: String, cx: &mut Context<Self>) {
        if self.busy {
            return;
        }
        self.busy = true;
        self.message =
            "Save your work and exit Krita normally. Run the bridge again to cancel.".into();
        cx.notify();
        let plugin = name.clone();
        let task = cx.background_executor().spawn(async move {
            let result = helper()?.args([op, &plugin]).output()?;
            ensure!(result.status.success(), "operation stopped");
            let updated = format!("UPDATED {plugin}");
            anyhow::Ok(
                String::from_utf8_lossy(&result.stdout)
                    .lines()
                    .any(|line| line == updated),
            )
        });
        cx.spawn(async move |this, cx| {
            let outcome = task.await;
            let _ = this.update(cx, |this, cx| {
                this.busy = false;
                let status = match (op, outcome) {
                    (_, Err(_)) => "Stopped. Check consent, local edits and network access.",
                    ("install", _) => {
                        "Installed, disabled. Enable separately after reviewing the source."
                    }
                    ("enable", _) => "Enabled. Start Krita to load the plugin.",
                    ("disable", _) => "Disabled for the next start.",
                    ("update", Ok(true)) => "Updated. Activation setting preserved.",
                    ("update", Ok(false)) => "No plugin files changed.",
                    ("uninstall", _) => "Removed. Choose restore to bring it back disabled.",
                    ("restore", _) => "Restored, disabled. Enable separately to load it.",
                    _ => "Check the status below.",
                };
                this.message = format!("{name} · {status}");
                this.refresh(cx);
            });
        })
        .detach();
    }

    fn catalog(&self, report: &Report, cx: &Context<Self>) -> Div {
        let mut list = div().flex().flex_wrap().gap_2();
        for (name, status) in &report.plugins {
            let key = name.clone();
            let selected = self.selected == key;
            list = list.child(
                div()
                    .id(SharedString::from(key.clone()))
                    .px_2()
                    .py_1()
                    .rounded_md()
                    .cursor_pointer()
                    .bg(rgb(if selected { 0x6246c5 } else { 0xffffff }))
                    .text_color(rgb(if selected { 0xffffff } else { 0x252437 }))
                    .child(format!("{name} · {status}"))
                    .on_click(cx.listener(move |this, _, _, cx| {
                        if this.busy {
                            return;
                        }
                        this.selected = key.clone();
                        cx.notify();
                    })),
            );
        }
        let mut controls = div().flex().gap_3();
        if report.ready && !self.busy {
            let ops: &[&'static str] = match report.plugins.get(&self.selected).map(String::as_str)
            {
                Some("available") => &["install"],
                Some("disabled") => &["enable", "update", "uninstall"],
                Some("enabled") => &["disable", "update", "uninstall"],
                Some("removed") => &["restore"],
                _ => &[],
            };
            for &op in ops {
                let name = self.selected.clone();
                let button = div()
                    .id(op)
                    .px_3()
                    .py_2()
                    .rounded_md()
                    .cursor_pointer()
                    .bg(rgb(0x6246c5))
                    .text_color(rgb(0xffffff))
                    .child(op);
                controls = controls.child(button.on_click(cx.listener(move |_, _, window, cx| {
                    // GPUI's Linux fallback prompt clips long lines instead of wrapping.
                    let effect = match op {
                        "install" => "Install this plugin?\nIt will start disabled.",
                        "enable" => {
                            "Enable this plugin?\nIts code will run next time\nyou start Krita."
                        }
                        "disable" => "Disable this plugin?\nIts files will stay in place.",
                        "update" => {
                            "Update this plugin?\nIf enabled, the new code\nwill run on next start."
                        }
                        "uninstall" => "Remove this plugin?\nYou can restore it later.",
                        "restore" => "Restore this plugin?\nIt will start disabled.",
                        _ => return,
                    };
                    let text =
                        format!("{effect}\nAfter confirming, save your\nwork and close Krita.");
                    let answer = window.prompt(
                        PromptLevel::Info,
                        &name,
                        Some(&text),
                        &[PromptButton::ok("Continue"), PromptButton::cancel("Cancel")],
                        cx,
                    );
                    let plugin = name.clone();
                    cx.spawn(async move |this, cx| {
                        if let Ok(0) = answer.await {
                            let _ = this.update(cx, |this, cx| this.change(op, plugin, cx));
                        }
                    })
                    .detach();
                })));
            }
        }
        let hint = if self.busy {
            "Waiting for Krita to close or for the change to finish."
        } else if report.ready {
            "Krita 6 connected. Select one managed plugin or install an available one."
        } else if self.bridge_seen {
            "Next change: in Krita, run Tools → Scripts → Shelf · Allow / revoke one change, then Refresh."
        } else {
            "Import Shelf-Trial.zip in Krita 6. Run Tools → Scripts → Shelf · Allow / revoke one change, then Refresh."
        };
        div()
            .flex()
            .flex_col()
            .gap_3()
            .flex_1()
            .min_h_0()
            .child("Maintained plugins")
            .child(hint)
            .child(controls)
            .child(self.message.clone())
            .child(
                div()
                    .id("catalog")
                    .flex_1()
                    .min_h_0()
                    .overflow_y_scroll()
                    .child(list),
            )
    }

    fn refresh(&mut self, cx: &mut Context<Self>) {
        self.result = None;
        cx.notify();
        let task = cx.background_executor().spawn(async { read() });
        cx.spawn(async move |this, cx| {
            let result = task.await;
            let _ = this.update(cx, |this, cx| {
                this.bridge_seen |= result.as_ref().is_ok_and(|report| report.ready);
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
            .child(div().text_color(rgb(0x6246c5)).child("Linux   /   Krita 6"));
        if self.result.is_some() && !self.busy {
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
                    .on_click(cx.listener(|this, _, _, cx| {
                        this.message.clear();
                        this.refresh(cx);
                    })),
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
                    .child(self.catalog(report,cx))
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
    // GPUI panics on initial connection failure. Match its Wayland-first selection.
    if env::var_os("WAYLAND_DISPLAY").is_none_or(|name| name.is_empty()) {
        x11rb::xcb_ffi::XCBConnection::connect(None).context(
            "Cannot connect to X11. Check DISPLAY and Xauthority or run krita-plugins diagnose.",
        )?;
    }
    let exe = env::current_exe().context("Cannot locate Shelf")?;
    ensure!(
        exe.with_file_name("krita-plugins").is_file(),
        "Extract both Shelf executables together"
    );
    gpui_platform::application().run(|cx| {
        let bounds = Bounds::centered(None, size(px(850.), px(675.)), cx);
        let window = cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                window_min_size: Some(size(px(770.), px(630.))),
                titlebar: Some(TitlebarOptions {
                    title: Some("Krita Shelf".into()),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |window, cx| {
                let view = cx.new(|cx| {
                    let mut shelf = Shelf::default();
                    shelf.refresh(cx);
                    shelf
                });
                let handle = view.downgrade();
                window.on_window_should_close(cx, move |_, cx| {
                    handle.upgrade().is_none_or(|v| !v.read(cx).busy)
                });
                view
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
