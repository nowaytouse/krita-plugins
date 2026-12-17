"""Publish only the files verified in the read-only job."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(dist):
    modules = list(json.loads(Path("plugins.json").read_text())) + ["ai_diffusion", "brush_variants"]
    files = {f"{name}-{kind}.zip": digest(dist / f"{name}-{kind}.zip")
             for name in modules for kind in ("upstream", "fork")}
    sums = dist / "SHA256SUMS"
    if sorted(sums.read_text().splitlines()) != sorted(f"{v}  {k}" for k, v in files.items()):
        raise ValueError("Invalid release inventory or checksum")
    files[sums.name] = digest(sums)
    return files


def promote(tag, diff):
    sha = os.environ["GITHUB_SHA"]
    if run("git", "ls-remote", "origin", "refs/heads/main").split()[0] != sha:
        raise ValueError("Main advanced during verification")
    ref = "refs/tags/" + tag
    if diff.stat().st_size == 0:
        if run("git", "ls-remote", "origin", ref).split()[0] != sha:
            raise ValueError("Cannot resume a different release")
        return
    allowed = {"plugins.json", "extras.json", "brushes.json", "Cargo.toml", "Cargo.lock", "CHANGELOG.md"}
    allowed.update(run("git", "ls-files", "patches/*.patch").splitlines())
    run("git", "apply", "--index", "--whitespace=nowarn", str(diff))
    changed = run("git", "diff", "--cached", "--name-status", "--no-renames").splitlines()
    if not changed or any(line not in {"M\t" + f for f in allowed} for line in changed):
        raise ValueError("Unexpected promotion paths")
    version = tomllib.loads(Path("Cargo.toml").read_text())["workspace"]["package"]["version"]
    if "v" + version != tag:
        raise ValueError("Wrong promotion version")
    run("git", "-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-m", f"Roll Krita plugins {tag}")
    run("git", "tag", tag)
    run("git", "push", "--atomic", "origin", "HEAD:refs/heads/main", ref)


def publish(dist, tag, rolling):
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Invalid tag")
    files = verify(dist)
    if rolling:
        promote(tag, dist / "promotion.diff")
    title = f"Krita Plugins {tag}"
    releases = json.loads(run("gh", "release", "list", "--json", "tagName,isDraft,name"))
    existing = [r for r in releases if r["tagName"] == tag]
    if not existing:
        run("gh", "release", "create", tag, "--draft", "--verify-tag", "--title", title,
            "--notes", "Choose **-fork.zip** for Krita 6. **-upstream.zip** may require Qt 5. "
            "Install one variant per plugin. See the README for compatibility and Blender trust requirements.")
    elif len(existing) != 1 or not existing[0]["isDraft"] or existing[0]["name"] != title:
        raise ValueError("Refusing to replace an existing release")
    run("gh", "release", "upload", tag, "--clobber", *(str(dist / name) for name in files))
    assets = json.loads(run("gh", "release", "view", tag, "--json", "assets"))["assets"]
    if {a["name"]: a["digest"] for a in assets} != {k: "sha256:" + v for k, v in files.items()}:
        raise ValueError("Uploaded files differ from verified files")
    run("gh", "release", "edit", tag, "--draft=false", "--latest")
    print("Published", tag)


if __name__ == "__main__":
    publish(Path(sys.argv[1]), sys.argv[2], sys.argv[3] == "rolling")
