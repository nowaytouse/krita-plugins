#![cfg_attr(windows, windows_subsystem = "windows")]

#[cfg(any(target_os = "macos", windows))]
mod library;
#[cfg(any(target_os = "macos", windows))]
mod ui;

#[cfg(any(target_os = "macos", windows))]
fn main() {
    ui::launch();
}

#[cfg(not(any(target_os = "macos", windows)))]
fn main() {
    eprintln!("Krita Shelf requires macOS or Windows");
    std::process::exit(1);
}
