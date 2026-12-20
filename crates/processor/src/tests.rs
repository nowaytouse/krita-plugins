use super::*;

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
