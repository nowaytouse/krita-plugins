use super::{commit, valid_name};
use anyhow::{Context, Result, bail, ensure};
use serde::Deserialize;

use std::{collections::BTreeMap, fs, path::Path, process::Command};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
enum Source {
    Web {
        url: String,
        download: String,
        member: String,
        content: String,
        sha256: String,
    },
    Shipped {
        sha256: String,
    },
    Head {
        repo: String,
        revision: String,
        sha256: String,
    },
    Release {
        repo: String,
        tag: String,
        asset: u64,
        sha256: String,
    },
    Manual {
        url: String,
        note: String,
        sha256: Option<String>,
    },
}
type Catalog = BTreeMap<String, Source>;

#[derive(Deserialize)]
struct Release {
    tag_name: String,
    assets: Vec<Asset>,
}
#[derive(Deserialize)]
struct Asset {
    id: u64,
    name: String,
}

impl Source {
    fn digest(&self) -> Option<&str> {
        match self {
            Self::Head { sha256, .. }
            | Self::Release { sha256, .. }
            | Self::Web { sha256, .. }
            | Self::Shipped { sha256 } => Some(sha256),
            Self::Manual { sha256, .. } => sha256.as_deref(),
        }
    }
    fn validate(&self) -> Result<()> {
        if let Some(h) = self.digest() {
            ensure!(
                h.len() == 64 && h.bytes().all(|b| b.is_ascii_hexdigit()),
                "invalid SHA-256"
            );
        }
        let repo = match self {
            Self::Web {
                url,
                download,
                member,
                content,
                ..
            } => {
                ensure!(
                    url.starts_with("https://")
                        && download.starts_with("https://")
                        && !member.starts_with('/')
                        && !member.contains(['\\', ':'])
                        && !member.split('/').any(|p| p == "..")
                        && content.len() == 64
                        && content.bytes().all(|b| b.is_ascii_hexdigit()),
                    "invalid web source"
                );
                return Ok(());
            }
            Self::Shipped { .. } => return Ok(()),
            Self::Head { repo, revision, .. } => {
                commit(revision)?;
                repo
            }
            Self::Release {
                repo, tag, asset, ..
            } => {
                ensure!(!tag.is_empty() && *asset > 0, "invalid release");
                repo
            }
            Self::Manual { url, note, .. } => {
                ensure!(
                    url.starts_with("https://") && !note.is_empty(),
                    "invalid review link"
                );
                return Ok(());
            }
        };
        ensure!(
            repo.split('/').count() == 2 && repo.split('/').all(valid_name),
            "invalid repository"
        );
        Ok(())
    }
    fn matches(&self, name: &str, body: &[u8]) -> Result<bool> {
        match self {
            Self::Head { revision, .. } => {
                #[derive(Deserialize)]
                struct Head {
                    sha: String,
                }
                let head: Head = serde_json::from_slice(body)?;
                commit(&head.sha)?;
                Ok(head.sha == *revision)
            }
            Self::Release { tag, asset, .. } => {
                let release: Release = serde_json::from_slice(body)?;
                Ok(release.tag_name == *tag
                    && release
                        .assets
                        .iter()
                        .any(|a| a.id == *asset && a.name == name))
            }
            _ => bail!("not a GitHub source"),
        }
    }
    fn check(&self, name: &str) -> Result<()> {
        let path = match self {
            Self::Web { .. } => return Ok(()), // Checked together to reuse multi-pack downloads.
            Self::Shipped { .. } => {
                println!("SHIPPED {name} (checked with the installed app during update)");
                return Ok(());
            }
            Self::Head { repo, .. } => format!("repos/{repo}/commits/HEAD"),
            Self::Release { repo, .. } => format!("repos/{repo}/releases/latest"),
            Self::Manual { url, note, .. } => {
                println!("MANUAL {name} {url} {note}");
                return Ok(());
            }
        };
        let out = Command::new("gh")
            .args(["api", "--hostname", "github.com", &path])
            .env("GH_PROMPT_DISABLED", "1")
            .output()
            .context("install GitHub CLI for upstream checks")?;
        ensure!(
            out.status.success(),
            "GitHub lookup failed for {path} ({})",
            out.status
        );
        if self.matches(name, &out.stdout)? {
            println!("UNCHANGED {name}");
        } else {
            bail!("upstream changed, review {path}")
        }
        Ok(())
    }
}

fn load() -> Result<Catalog> {
    let catalog: Catalog = serde_json::from_slice(&fs::read("brushes.json")?)?;
    ensure!(!catalog.is_empty(), "empty brush catalog");
    for (name, src) in &catalog {
        ensure!(
            name.ends_with(".bundle")
                && !name.contains(['/', '\\', ':'])
                && !name.contains("..")
                && !name.chars().any(char::is_control),
            "invalid bundle name"
        );
        src.validate().with_context(|| name.clone())?;
    }
    Ok(catalog)
}

fn inspect(path: &Path, catalog: &Catalog) -> Result<()> {
    let mut files = 0;
    let mut unknown = 0;
    for item in fs::read_dir(path)? {
        let entry = item?;
        let name = entry.file_name();
        let n = name.to_string_lossy();
        if !entry.file_type()?.is_file() || !n.ends_with(".bundle") {
            continue;
        }
        files += 1;
        if n == "Krita_Shared.bundle" {
            println!("LOCAL {n} (not verified)");
            continue;
        }
        let Some(source) = catalog.get(n.as_ref()) else {
            unknown += 1;
            continue;
        };
        if let Some(expected) = source.digest() {
            let verdict = if super::file_digest(&entry.path())?.eq_ignore_ascii_case(expected) {
                "MATCH"
            } else {
                "DIFFERENT"
            };
            println!("{verdict} {n}");
        } else if let Source::Manual { url, note, .. } = source {
            println!("MANUAL {n} {url} {note}");
        }
    }
    ensure!(files > 0, "no bundle files found");
    println!("{files} bundles, {unknown} untracked");
    Ok(())
}

pub(super) fn run(args: &[String]) -> Result<()> {
    if matches!(args, [mode, _] if mode == "verify")
        || matches!(args, [mode, _, _, ..] if matches!(mode.as_str(), "split" | "join" | "rebuild"))
    {
        let status = Command::new(if cfg!(windows) { "python" } else { "python3" })
            .args(["-I", "-B", "-c", include_str!("bundles.py")])
            .args(args)
            .status()
            .context("running the local Python 3.11+ bundle processor")?;
        ensure!(status.success(), "bundle {} failed", args[0]);
        return Ok(());
    }
    let catalog = load()?;
    match args {
        [] => println!("{} brush entries validated", catalog.len()),
        [flag] if flag == "--check" => {
            let mut errors = 0;
            if catalog.values().any(|s| matches!(s, Source::Web { .. }))
                && !Command::new(if cfg!(windows) { "python" } else { "python3" })
                    .args([
                        "-I",
                        "-B",
                        "-c",
                        include_str!("bundles.py"),
                        "check-web",
                        "brushes.json",
                    ])
                    .status()?
                    .success()
            {
                errors += 1;
            }
            for (n, s) in &catalog {
                if let Err(e) = s.check(n) {
                    eprintln!("{n}: {e:#}");
                    errors += 1;
                }
            }
            ensure!(errors == 0, "{errors} brush checks need attention");
        }
        [dir] if !dir.starts_with('-') => inspect(Path::new(dir), &catalog)?,
        _ => bail!(
            "usage: cargo plugins brushes [--check | directory | split OUT PACK... | join OUT PACK... | rebuild OUT DIR [PACK...] | verify DIR]"
        ),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn replaced_asset_and_failed_lookup_are_not_current() {
        let src = Source::Release {
            repo: "sample/pack".into(),
            tag: "v1".into(),
            asset: 42,
            sha256: "0".repeat(64),
        };
        let release = br#"{"tag_name":"v1","assets":[{"name":"ink.bundle","id":42}]}"#;
        assert!(src.matches("ink.bundle", release).unwrap());
        assert!(!src.matches("other.bundle", release).unwrap());
        assert!(
            !src.matches(
                "ink.bundle",
                br#"{"tag_name":"v1","assets":[{"name":"ink.bundle","id":43}]}"#
            )
            .unwrap()
        );
        assert!(src.matches("ink.bundle", b"{}").is_err());
    }

    #[test]
    fn validate_published_catalog_and_stream_hash() {
        let catalog: Catalog = serde_json::from_str(include_str!("../../../brushes.json")).unwrap();
        assert!(!catalog.is_empty());
        for entry in catalog.values() {
            entry.validate().unwrap();
        }
        let tmp = tempfile::tempdir().unwrap();
        assert!(inspect(tmp.path(), &catalog).is_err());
        let p = tmp.path().join("fixture.bundle");
        fs::write(&p, b"abc").unwrap();
        assert_eq!(
            super::super::file_digest(&p).unwrap(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }
}
