use super::*;

#[test]
fn shelf_resolves_bundled_catalog_and_updater_together() -> Result<()> {
    let app = tempfile::tempdir()?;
    let exe = app.path().join("krita-plugins.exe");
    fs::write(app.path().join("krita-shelf.exe"), [])?;
    assert!(bundled_root(&exe)?.is_none());
    let exe = app.path().join("Krita Shelf/krita-plugins.exe");
    assert!(bundled_root(&exe).is_err());
    let resources = app.path().join("Krita Shelf/Resources");
    fs::create_dir_all(resources.join("crates/processor/src"))?;
    fs::write(resources.join("plugins.json"), "{}")?;
    assert!(bundled_root(&exe).is_err());
    fs::write(resources.join("crates/processor/src/update.py"), [])?;
    assert_eq!(bundled_root(&exe)?.as_deref(), Some(resources.as_path()));
    let plugin = Plugin {
        repo: "example/brush".into(),
        branch: "main".into(),
        upstream: "a".repeat(40),
        fork_base: None,
        patch: true,
    };
    assert!(plugin.validate("fixture", &resources).is_err());
    fs::create_dir(resources.join("patches"))?;
    fs::write(resources.join("patches/fixture.patch"), [])?;
    plugin.validate("fixture", &resources)?;
    Ok(())
}

#[test]
fn reject_untrusted_references() {
    for invalid in [
        "",
        "..",
        "../evil",
        "-x",
        "https://other",
        "foo\\bar",
        "a\nb",
    ] {
        assert!(!valid_name(invalid));
    }
    assert!(valid_name("Pigment.O"));
    assert!(commit("main").is_err());
    assert!(commit(&"a".repeat(40)).is_ok());
    assert!(commit(&"x".repeat(40)).is_err());
}

#[test]
fn isolated_patch_never_changes_the_upstream_or_applies_partially() -> Result<()> {
    let tmp = tempfile::Builder::new().prefix("Krita 路径 ").tempdir()?;
    let dir = tmp.path();
    git(dir, &["init", "--quiet"])?;
    fs::create_dir(dir.join("demo"))?;
    fs::write(dir.join("demo/__init__.py"), "old\n")?;
    fs::write(
        dir.join("demo.desktop"),
        "[Desktop Entry]\nX-KDE-Library=demo\n",
    )?;
    fs::write(dir.join("LICENSE"), "example\n")?;
    git(dir, &["add", "demo", "demo.desktop", "LICENSE"])?;
    let original = git(dir, &["write-tree"])?;
    validate_tree(dir, &original, "demo")?;
    assert!(validate_tree(dir, &original, "other").is_err());
    assert_eq!(fork_tree(dir, &original, None)?, original);
    let file = dir.join("change with spaces.patch");
    fs::write(
        &file,
        "--- a/demo/__init__.py\n+++ b/demo/__init__.py\n@@ -1 +1 @@\n-old\n+new\n",
    )?;
    let changed = fork_tree(dir, &original, Some(&file))?;
    assert_eq!(
        git(dir, &["show", &format!("{changed}:demo/__init__.py")])?,
        "new"
    );
    assert!(fork_tree(dir, &changed, Some(&file)).is_err());
    assert_eq!(git(dir, &["write-tree"])?, original);
    assert_eq!(fs::read_to_string(dir.join("demo/__init__.py"))?, "old\n");
    Ok(())
}
