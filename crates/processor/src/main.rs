//! Track upstream commits separately from reviewed Krita 6 builds.
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, env, fs, io, path::Path, process::Command};

mod brushes;
mod profile;

type Catalog = BTreeMap<String, Plugin>;

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Plugin {
    repo: String,
    branch: String,
    upstream: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    fork_base: Option<String>,
    patch: bool,
}

fn valid_name(s: &str) -> bool {
    s.as_bytes().first().is_some_and(u8::is_ascii_alphanumeric)
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
        && !s.contains("..")
}

fn commit(s: &str) -> Result<()> {
    ensure!(
        s.len() == 40 && s.bytes().all(|c| c.is_ascii_hexdigit()),
        "invalid Git commit: {s}"
    );
    Ok(())
}

impl Plugin {
    fn validate(&self, name: &str, root: &Path) -> Result<()> {
        let parts: Vec<_> = self.repo.split('/').collect();
        ensure!(
            parts.len() == 2 && parts.iter().all(|p| valid_name(p)),
            "invalid GitHub project"
        );
        ensure!(
            valid_name(name) && self.branch.split('/').all(valid_name),
            "invalid module or branch"
        );
        commit(&self.upstream)?;
        if let Some(base) = &self.fork_base {
            commit(base)?;
        }
        ensure!(
            self.patch == root.join(format!("patches/{name}.patch")).is_file(),
            "patch declaration does not match the patches directory"
        );
        Ok(())
    }

    fn url(&self) -> String {
        format!("https://github.com/{}.git", self.repo)
    }

    fn latest(&self) -> Result<String> {
        let branch = format!("refs/heads/{}", self.branch);
        let reply = git(
            Path::new("."),
            &["ls-remote", "--exit-code", "--refs", &self.url(), &branch],
        )?;
        let (sha, reference) = reply.split_once('\t').context("missing remote ref")?;
        ensure!(reference == branch, "unexpected remote ref");
        commit(sha)?;
        Ok(sha.to_owned())
    }
}

fn git(dir: &Path, args: &[&str]) -> Result<String> {
    let out = Command::new("git")
        .current_dir(dir)
        .env("GIT_TERMINAL_PROMPT", "0")
        .env("TZ", "UTC")
        .args([
            "-c",
            "http.lowSpeedLimit=500",
            "-c",
            "http.lowSpeedTime=45",
            "-c",
            "core.autocrlf=false",
            "-c",
            "fetch.fsckObjects=true",
        ])
        .args(args)
        .output()
        .context("cannot run git")?;
    ensure!(
        out.status.success(),
        "git {}: {}",
        args[0],
        String::from_utf8_lossy(&out.stderr)
    );
    Ok(String::from_utf8(out.stdout)?.trim_end().to_owned())
}

fn fetch(dir: &Path, url: &str, sha: &str) -> Result<()> {
    let reference = format!("refs/cache/{sha}");
    if !git(dir, &["rev-parse", "--verify", &reference]).is_ok_and(|value| value == sha) {
        let spec = format!("{sha}:{reference}");
        let args = ["fetch", "--quiet", "--depth=1", "--no-tags", url, &spec];
        if let Err(first) = git(dir, &args) {
            eprintln!("Retrying {sha} after {first}");
            git(dir, &args)?;
        }
    }
    ensure!(
        git(
            dir,
            &["rev-parse", "--verify", &format!("{reference}^{{commit}}")]
        )? == sha,
        "commit mismatch"
    );
    Ok(())
}

// Apply only to a disposable index. No upstream checkout or plugin code runs here.
fn fork_tree(dir: &Path, base: &str, patch: Option<&Path>) -> Result<String> {
    let temp = tempfile::tempdir_in(dir)?;
    // Git for Windows cannot create index.lock with a verbatim Win32 path.
    // Keep canonical paths, omitting the prefix only when it is safe.
    let index = dunce::canonicalize(temp.path())?.join("index");
    let run = |args: &[&str], patch: Option<&Path>| -> Result<String> {
        let mut cmd = Command::new("git");
        cmd.current_dir(dir)
            .env("GIT_INDEX_FILE", &index)
            .args(args);
        if let Some(path) = patch {
            cmd.arg(dunce::canonicalize(path)?);
        }
        let out = cmd.output()?;
        ensure!(
            out.status.success(),
            "git {}: {}",
            args[0],
            String::from_utf8_lossy(&out.stderr)
        );
        Ok(String::from_utf8(out.stdout)?.trim_end().to_owned())
    };
    run(&["read-tree", base], None)?;
    if patch.is_some() {
        run(&["apply", "--cached", "--whitespace=nowarn"], patch)?;
    }
    run(&["write-tree"], None)
}

fn validate_tree(dir: &Path, tree: &str, name: &str) -> Result<()> {
    let entries = git(dir, &["ls-tree", "-rz", tree])?;
    let mut paths = std::collections::HashSet::new();
    for line in entries.split_terminator('\0') {
        let (info, path) = line.split_once('\t').context("bad tree entry")?;
        ensure!(
            info.starts_with("100644 blob ") || info.starts_with("100755 blob "),
            "unexpected file type: {path}"
        );
        ensure!(
            !path.contains(['\\', ':'])
                && !path.chars().any(char::is_control)
                && !path.split('/').any(|x| matches!(x, "" | "." | "..")
                    || x.eq_ignore_ascii_case(".git")
                    || x.ends_with([' ', '.']))
                && paths.insert(path.to_lowercase()),
            "unsafe or duplicate path: {path}"
        );
        ensure!(
            !path.ends_with(".desktop") || path == format!("{name}.desktop"),
            "unexpected plugin: {path}"
        );
    }
    if name == "comics_preview_docker" && !paths.contains("license") {
        let readme = git(dir, &["show", &format!("{tree}:README.md")])?;
        ensure!(
            readme.lines().any(|line| line.trim() == "GPL-3.0-or-later"),
            "Review changed comic plugin license"
        );
        paths.insert("license".to_owned());
    }
    for required in [
        "license".to_string(),
        format!("{name}.desktop"),
        format!("{name}/__init__.py"),
    ] {
        ensure!(paths.contains(&required), "missing {required}");
    }
    let desktop = git(dir, &["show", &format!("{tree}:{name}.desktop")])?;
    ensure!(
        desktop
            .lines()
            .any(|line| line.trim() == format!("X-KDE-Library={name}")),
        "desktop module mismatch"
    );
    Ok(())
}

fn cache(name: &str) -> Result<std::path::PathBuf> {
    let dir = Path::new("target/upstreams").join(name);
    fs::create_dir_all(&dir)?;
    if !dir.join("HEAD").is_file() {
        git(&dir, &["init", "--bare", "--quiet"])?;
    }
    Ok(dir)
}

fn package(name: &str, spec: &Plugin, output: &Path) -> Result<()> {
    let dir = cache(name)?;
    let base = spec.fork_base.as_deref().unwrap_or(&spec.upstream);
    fetch(&dir, &spec.url(), &spec.upstream)?;
    fetch(&dir, &spec.url(), base)?;
    let patch = Path::new("patches").join(format!("{name}.patch"));
    let fork = fork_tree(&dir, base, spec.patch.then_some(patch.as_path()))?;
    for (channel, sha, tree) in [
        ("upstream", spec.upstream.as_str(), spec.upstream.as_str()),
        ("fork", base, &fork),
    ] {
        validate_tree(&dir, tree, name)?;
        let stamp = git(&dir, &["show", "-s", "--format=%ct", sha])?;
        let filename = format!("{name}-{channel}.zip");
        let path = output.join(&filename);
        let notice = format!(
            "Source: {}\nBranch: {}\nCommit: {sha}\nChannel: {channel}\nTree: {tree}\n",
            spec.url(),
            spec.branch
        );
        let notice = if channel == "fork" {
            format!(
                "{notice}Krita 6 selection and local modifications by nowaytouse, 2026-12-16.\nSee https://github.com/nowaytouse/krita-plugins for patches and notices.\n"
            )
        } else {
            notice
        };
        let stamp = format!("--mtime=@{stamp}");
        let origin = format!("--add-virtual-file=ORIGIN.txt:{notice}");
        let output = format!("--output={}", path.display());
        let mut args = vec!["archive", "--format=zip", &stamp, &origin, &output];
        let license;
        if name == "comics_preview_docker" && git(&dir, &["ls-tree", tree, "LICENSE"])?.is_empty() {
            license = format!("--add-file={}", dunce::canonicalize("LICENSE")?.display());
            args.push(&license);
        }
        args.push(tree);
        git(&dir, &args)?;
        println!("{filename} {sha}");
    }
    Ok(())
}

fn file_digest(path: &Path) -> Result<String> {
    let mut digest = Sha256::new();
    use io::Read;
    use std::fmt::Write;
    let mut sums = String::with_capacity(64);
    let mut input = fs::File::open(path)?;
    let mut buf = vec![0; 128 * 1024];
    loop {
        let count = input.read(&mut buf)?;
        if count == 0 {
            break;
        }
        digest.update(&buf[..count]);
    }
    for b in digest.finalize() {
        write!(sums, "{b:02x}")?;
    }
    Ok(sums)
}

const EXTRAS: [&str; 2] = ["ai_diffusion", "brush_variants"];

fn build(specs: &Catalog, out: &Path, extras: &[&str]) -> Result<()> {
    fs::create_dir_all(out)?;
    let stage = tempfile::tempdir_in(out)?;
    let path = dunce::canonicalize(stage.path())?;
    let dir = &path;
    let mut sums = String::new();
    for (name, p) in specs {
        package(name, p, dir).with_context(|| format!("packaging {name}"))?;
    }
    if !extras.is_empty() {
        let status = Command::new("python3")
            .args([
                "-I",
                "-B",
                "crates/processor/src/update.py",
                "--package-extras",
            ])
            .arg(dir)
            .args(extras)
            .status()?;
        ensure!(status.success(), "Packaging supplemental plugins failed");
    }
    for name in specs
        .keys()
        .map(String::as_str)
        .chain(extras.iter().copied())
    {
        for suffix in ["upstream", "fork"] {
            let file = format!("{name}-{suffix}.zip");
            use std::fmt::Write;
            sums.push_str(&file_digest(&dir.join(&file))?);
            writeln!(sums, "  {file}")?;
        }
    }
    fs::write(dir.join("SHA256SUMS"), sums)?;
    for item in fs::read_dir(dir)? {
        let item = item?;
        fs::rename(item.path(), out.join(item.file_name()))?;
    }
    Ok(())
}

// The desktop package can be invoked directly, without Shelf setting its cwd.
// A broken installation must not pick up a different updater from the caller.
#[cfg(any(windows, target_os = "linux", test))]
fn bundled_root(exe: &Path) -> Result<Option<std::path::PathBuf>> {
    let resources = exe.with_file_name("Resources");
    let packaged = exe
        .parent()
        .and_then(Path::file_name)
        .is_some_and(|name| name.eq_ignore_ascii_case("Krita Shelf"));
    if !packaged && !resources.try_exists()? {
        return Ok(None);
    }
    for file in ["plugins.json", "crates/processor/src/update.py"] {
        ensure!(
            resources.join(file).is_file(),
            "Missing Shelf resource: {file}"
        );
    }
    Ok(Some(resources))
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.is_empty() || args == ["--help"] {
        println!(
            "cargo plugins inventory [--online] | install MODULE | update [MODULE] | install-brush NAME.bundle"
        );
        println!(
            "cargo plugins enable|disable|uninstall|restore MODULE | repair | passed | reproduced | resume | diagnose | export | import"
        );
        println!(
            "cargo plugins <check|sync|package> [module]\ncargo plugins update: maintain installed forks and reviewed brushes\ncheck: compare upstream tips\nsync: fetch and package changes in target/candidates\npackage: build reviewed pairs in target/dist\ncargo plugins brushes [--check | directory]: validate sources, check GitHub or inspect local files\ncargo plugins brushes split OUT PACK... | join OUT PACK... | rebuild OUT DIR [PACK...] | verify DIR\ncargo plugins profile: unlock the optional profile locally (see docs/PROFILE.md)"
        );
        return Ok(());
    }
    if args[0] == "brushes" {
        return brushes::run(&args[1..]);
    }
    if args[0] == "profile" {
        ensure!(args.len() == 1, "usage: cargo plugins profile");
        return profile::export();
    }
    ensure!(args.len() <= 2, "too many arguments");
    let mode = args[0].as_str();
    let single = matches!(
        mode,
        "install" | "enable" | "disable" | "uninstall" | "restore"
    ) || (mode == "update" && args.len() == 2);
    let maintenance = single
        || matches!(
            mode,
            "update"
                | "install-brush"
                | "inventory"
                | "repair"
                | "passed"
                | "reproduced"
                | "resume"
                | "diagnose"
                | "export"
                | "import"
        );
    #[cfg(any(windows, target_os = "linux"))]
    let bundle = if maintenance {
        bundled_root(&env::current_exe()?)?
    } else {
        None
    };
    #[cfg(not(any(windows, target_os = "linux")))]
    let bundle: Option<std::path::PathBuf> = None;
    let root = bundle.as_deref().unwrap_or(Path::new("."));
    let mut catalog: Catalog =
        serde_json::from_str(&fs::read_to_string(root.join("plugins.json"))?)?;
    ensure!(!catalog.is_empty(), "empty catalog");
    for (name, p) in &catalog {
        p.validate(name, root).with_context(|| name.clone())?;
    }
    if maintenance {
        ensure!(
            cfg!(any(target_os = "macos", windows))
                || (cfg!(target_os = "linux") && (mode == "diagnose" || single)),
            "Linux supports diagnose and confirmed single-plugin actions only (otherwise read-only)"
        );
        let mut cmd = Command::new(if cfg!(windows) {
            "python.exe"
        } else {
            "python3"
        });
        cmd.current_dir(root)
            .args(["-X", "utf8", "-I", "-B", "crates/processor/src/update.py"]);
        if mode == "install-brush" {
            let name = args.get(1).context("expected brush bundle name")?;
            cmd.arg("--install-brush").arg(name);
        } else if single {
            let name = args.get(1).context("expected plugin name")?;
            ensure!(
                catalog.contains_key(name) || EXTRAS.contains(&name.as_str()),
                "unknown plugin"
            );
            cmd.arg(format!("--{}", args[0])).arg(name);
        } else {
            if args[0] == "inventory" {
                ensure!(
                    args.len() == 1 || args[1] == "--online",
                    "expected inventory [--online]"
                );
                cmd.arg(if args.len() == 1 {
                    "--inventory"
                } else {
                    "--online"
                });
            } else if mode != "update" {
                ensure!(args.len() == 1, "unexpected arguments");
                cmd.arg(format!("--{mode}"));
            }
            cmd.args(EXTRAS).args(catalog.keys());
        }
        let status = cmd.status().context(
            "Shelf requires Python 3.11+ on PATH (python.exe on Windows, python3 elsewhere)",
        )?;
        ensure!(status.success(), "Krita resources update incomplete");
        return Ok(());
    }
    let mut selected = catalog.clone();
    let extras: Vec<_> = EXTRAS
        .into_iter()
        .filter(|name| args.get(1).is_none_or(|wanted| wanted == name))
        .collect();
    if let Some(name) = args.get(1) {
        ensure!(
            catalog.contains_key(name) || !extras.is_empty(),
            "unknown module: {name}"
        );
        selected.retain(|k, _| k == name);
    }
    let mode = args[0].as_str();
    if mode == "package" {
        let mut out = Path::new("target/dist").to_owned();
        if let Some(name) = args.get(1) {
            out.push(name);
        }
        return build(&selected, &out, &extras);
    }
    ensure!(
        matches!(mode, "check" | "sync" | "discover"),
        "unknown command"
    );
    let mut changed = Catalog::new();
    let mut failures = Vec::new();
    if mode != "discover"
        && !extras.is_empty()
        && !Command::new("python3")
            .args([
                "-I",
                "-B",
                "crates/processor/src/update.py",
                "--check-extras",
            ])
            .args(&extras)
            .status()?
            .success()
    {
        failures.push("Review supplemental plugin checks above".to_owned());
    }
    for (name, p) in &mut selected {
        if let Some(base) = &p.fork_base {
            println!("{name} maintained base held at {base}");
        }
        match p.latest() {
            Ok(tip) if tip == p.upstream => println!("{name} current {tip}"),
            Ok(tip) => {
                println!(
                    "{name} https://github.com/{}/compare/{}...{tip}",
                    p.repo, p.upstream
                );
                if mode == "discover" {
                    let dir = cache(name)?;
                    for revision in [&p.upstream, &tip] {
                        fetch(&dir, &p.url(), revision)?;
                        validate_tree(&dir, revision, name)?;
                    }
                }
                p.upstream = tip;
                changed.insert(name.clone(), p.clone());
                catalog.insert(name.clone(), p.clone());
            }
            Err(err) => failures.push(format!("{name}: {err:#}")),
        }
    }
    if mode == "discover" {
        ensure!(failures.is_empty(), "{}", failures.join("\n"));
        fs::create_dir_all("target/candidates")?;
        fs::write(
            "target/candidates/discovered.json",
            serde_json::to_string_pretty(&catalog)? + "\n",
        )?;
    } else if mode == "sync" {
        let out = Path::new("target/candidates");
        fs::create_dir_all(out)?;
        let lock = out.join("plugins.json");
        if lock.exists() {
            fs::remove_file(&lock)?;
        }
        let has_updates = !changed.is_empty();
        for (name, p) in changed {
            let dest = out.join(&name).join(&p.upstream);
            if let Err(err) = build(&Catalog::from([(name.clone(), p)]), &dest, &[]) {
                failures.push(format!("{name}: {err:#}"));
            }
        }
        if has_updates && failures.is_empty() {
            fs::write(&lock, serde_json::to_string_pretty(&catalog)? + "\n")?;
            println!("Review {}", lock.display());
        }
    } else if !changed.is_empty() {
        failures.push("upstream changed; run cargo plugins sync".into());
    }
    if !failures.is_empty() {
        bail!("{}", failures.join("\n"))
    }
    Ok(())
}

#[cfg(test)]
mod tests;
