#![cfg_attr(windows, windows_subsystem = "windows")]

#[cfg(any(target_os = "macos", windows))]
mod library;
#[cfg(any(target_os = "macos", windows))]
mod ui;

#[cfg(any(target_os = "macos", windows))]
fn main() {
    ui::launch();
}

#[cfg(target_os = "linux")]
mod linux;

#[cfg(target_os = "linux")]
fn main() -> anyhow::Result<()> {
    linux::launch()
}

#[cfg(not(any(target_os = "macos", windows, target_os = "linux")))]
fn main() {
    eprintln!("Krita Shelf requires Linux, macOS or Windows");
    std::process::exit(1);
}
