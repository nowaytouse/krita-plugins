"""Prepare a candidate in a clean CI checkout. No installation or push credentials."""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import tomllib
from zipfile import ZipFile

u = runpy.run_path("crates/processor/src/update.py")
api, require = u["api"], u["require"]
raw = "application/vnd.github.raw+json"


def get(endpoint):
    return json.loads(api(endpoint))


def git(*args, **opts):
    return subprocess.run(["git", *args], stdout=subprocess.PIPE, check=True, **opts).stdout


def rebase(repo, old, new, patch):
    # Generate full blob IDs even for the original hand-written unified diffs.
    with tempfile.TemporaryDirectory() as tmp:
        def index(*args, data=None):
            return git(*args, cwd=repo, input=data,
                       env=dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index")))

        def delta(base):
            return index("diff", "--cached", "--full-index", "-M", base)

        index("read-tree", old)
        index("apply", "--cached", "--whitespace=nowarn", "-", data=patch)
        changes = delta(old)
        index("read-tree", new)
        index("apply", "--cached", "--3way", "--whitespace=nowarn", "-", data=changes)
        result = delta(new)
        require(result, "Fork patch is empty, check whether upstream adopted it")
        return result


def advance(repo, old, new):
    require(re.fullmatch("[0-9a-f]{40}", new), "Invalid commit")
    require(get(f"repos/{repo}/compare/{old}...{new}")["status"] == "ahead",
            f"{repo} history diverged")


def check_added(lines):
    # Flag new process launches or dynamic code for review, not a Python sandbox.
    for line in lines:
        require(not re.search(rb"\b(exec|eval|__import__|system|popen|Popen|startDetached)\s*\("
                              rb"|\b(subprocess|ctypes|QProcess)\b", line),
                "Check added dynamic code or process access")


def plugins(changed):
    subprocess.run(["cargo", "plugins", "discover"], check=True)
    catalog = json.loads(Path("plugins.json").read_text())
    candidate = json.loads(Path("target/candidates/discovered.json").read_text())
    for name, spec in catalog.items():
        old, new = spec["upstream"], candidate[name]["upstream"]
        if old == new:
            continue
        advance(spec["repo"], old, new)
        cache = Path("target/upstreams") / name
        require(not git("diff", "--name-only", old, new, "--", ":(icase)license*", cwd=cache),
                f"{name} license changed")
        print("Checking", name, flush=True)
        diff = git("diff", "-U0", old, new, "--", "*.py", cwd=cache)
        check_added(line for line in diff.splitlines() if line.startswith(b"+"))
        if spec["patch"] and not spec.get("fork_base"):
            patch = Path(f"patches/{name}.patch")
            patch.write_bytes(rebase(cache, old, new, patch.read_bytes()))
        changed.append(name)
    if catalog != candidate:
        save("plugins.json", candidate)


def supplemental_patch(name, before, after):
    patch = Path(f"patches/{name}.patch")
    with tempfile.TemporaryDirectory() as tmp:
        git("init", "--quiet", "--bare", cwd=tmp)

        def tree(read):
            git("read-tree", "--empty", cwd=tmp)
            for path in re.findall(r"^--- a/(\S+)$", patch.read_text(), re.M):
                blob = git("hash-object", "-w", "--stdin", cwd=tmp, input=read(path)).decode().strip()
                git("update-index", "--add", "--cacheinfo", "100644", blob, path, cwd=tmp)
            return git("write-tree", cwd=tmp).decode().strip()

        patch.write_bytes(rebase(tmp, tree(before), tree(after), patch.read_bytes()))


def version(tag):
    require(re.fullmatch(r"[vV]?\d+(\.\d+)*", tag), f"Unexpected release tag {tag!r}")
    return tuple(map(int, tag.lstrip("vV").split(".")))


def asset(release, name):
    matches = [a for a in release["assets"] if a["name"] == name]
    require(len(matches) == 1, f"Expected one release asset {name}")
    return matches[0]


def extras(changed):
    pins = u["pins"].copy()
    blob = get("repos/KDE/krita/contents/plugins/python/mutator/mutator.py?ref=master")["sha"]
    if blob != pins["MUTATOR_BLOB"]:
        require(re.fullmatch("[0-9a-f]{40}", blob), "Invalid Mutator blob")
        old, new = [api(f"repos/KDE/krita/git/blobs/{b}", raw) for b in (pins["MUTATOR_BLOB"], blob)]
        require(hashlib.sha256(old).hexdigest() == pins["MUTATOR_SHA"] and
                old.split(b"'''")[1] == new.split(b"'''")[1], "Check Mutator license or base")
        check_added(set(new.splitlines()) - set(old.splitlines()))
        supplemental_patch("brush_variants", lambda _: old, lambda _: new)
        pins.update(MUTATOR_BLOB=blob, MUTATOR_SHA=hashlib.sha256(new).hexdigest())
        changed.append("brush_variants")

    release = get(u["AI_REPO"] + "/releases/latest")
    tag = release["tag_name"]
    item = asset(release, f"krita_ai_diffusion-{tag.removeprefix('v')}.zip")
    digest = item["digest"].removeprefix("sha256:")
    if tag == pins["AI_VERSION"]:
        require((item["id"], digest) == (pins["AI_ASSET"], pins["AI_SHA"]), "AI asset replaced")
    else:
        require(version(tag) > version(pins["AI_VERSION"]) and re.fullmatch("[0-9a-f]{64}", digest),
                "AI release regressed or lacks digest")
        with tempfile.TemporaryDirectory() as tmp:
            def client(key, checksum):
                path = Path(tmp) / checksum
                if not path.exists():
                    u["download"](f"{u['AI_REPO']}/releases/assets/{int(key)}", path, checksum)
                return ZipFile(path)

            with client(pins["AI_ASSET"], pins["AI_SHA"]) as old, client(item["id"], digest) as new:
                require(sum(i.file_size for i in new.infolist()) <= 1024**3, "Oversized AI client")
                for path in ["ai_diffusion/LICENSE", "ai_diffusion/websockets/LICENSE"]:
                    require(old.read(path) == new.read(path), f"Changed {path}")
                for path in new.namelist():
                    if path.startswith("ai_diffusion/") and path.endswith(".py"):
                        before = old.read(path) if path in old.NameToInfo else b""
                        check_added(set(new.read(path).splitlines()) - set(before.splitlines()))
                supplemental_patch("ai_diffusion", old.read, new.read)
        pins.update(AI_VERSION=tag, AI_ASSET=item["id"], AI_SHA=digest)
        changed.append("ai_diffusion")
    if pins != u["pins"]:
        save("extras.json", pins)


def brushes(changed):
    catalog = json.loads(Path("brushes.json").read_text())
    deferred = u["bundles"]["check_web"](catalog, changed)
    for name, source in catalog.items():
        if source["kind"] not in ("head", "release"):
            continue
        repo = source["repo"]
        if source["kind"] == "head":
            tip = get(f"repos/{repo}/commits/HEAD")["sha"]
            if tip == source["revision"]:
                continue
            advance(repo, source["revision"], tip)
            candidate = dict(source, revision=tip)
        else:
            release = get(f"repos/{repo}/releases/latest")
            tag = release["tag_name"]
            item = asset(release, name)
            if tag == source["tag"]:
                require(source["asset"] == item["id"] and (not item.get("digest") or
                        item["digest"] == "sha256:" + source["sha256"]), f"Replaced asset {name}")
                continue
            previous = source["tag"]
            require((version(tag), True) > (version(previous.removesuffix("-beta")),
                                            not previous.endswith("-beta")), f"Check version for {name}")
            candidate = dict(source, tag=tag, asset=item["id"])
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old.bundle", Path(tmp) / "new.bundle"
            u["download"](u["brush_url"](name, source), old, source["sha256"])
            u["fetch_file"](u["brush_url"](name, candidate), new)
            candidate["sha256"] = u["sha"](new)
            if source["kind"] == "release":
                require(item.get("digest") == "sha256:" + candidate["sha256"], f"Bad digest {name}")
            u["verify_brush"](old, new)
        catalog[name] = candidate
        changed.append(name)
        print("Verified", name)
    if catalog != json.loads(Path("brushes.json").read_text()):
        save("brushes.json", catalog)
    return deferred


def save(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def bump(current, changed):
    major, minor, patch = version(current)
    next_version = f"{major}.{minor}.{patch + 1}"
    for path, prefix in (("Cargo.toml", "[workspace.package]"), ("Cargo.lock", 'name = "krita-plugins"')):
        file = Path(path)
        text = file.read_text()
        key = f'{prefix}\nversion = "{current}"'
        require(text.count(key) == 1, f"Version mismatch in {path}")
        file.write_text(text.replace(key, f'{prefix}\nversion = "{next_version}"'))
    log = Path("CHANGELOG.md")
    log.write_text(log.read_text().replace("# Changelog\n",
        f"# Changelog\n\n## {next_version} ({date.today()})\n\n- Refresh {', '.join(changed)}.\n", 1))
    return next_version


def main():
    require(not git("status", "--porcelain"), "Use a clean checkout for rolling updates")
    current = tomllib.loads(Path("Cargo.toml").read_text())["workspace"]["package"]["version"]
    latest = get(u["REPO"] + "/releases/latest")["tag_name"]
    tag = f"v{current}"
    if tag != latest:
        require(version(tag) > version(latest) and
                git("log", "-1", "--format=%s").decode().strip() == f"Roll Krita plugins {tag}" and
                get(u["REPO"] + "/git/ref/tags/" + tag)["object"]["sha"] == os.environ["GITHUB_SHA"],
                "Unexpected release baseline")
        print("Retry publication of", tag)
    else:
        changed = []
        deferred = []
        for step in (plugins, extras, brushes):
            print("Checking", step.__name__, flush=True)
            deferred.extend(step(changed) or [])
        if deferred:
            print("Deferred author downloads:", *deferred)
            if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(summary, "a") as report:
                    print("Unverified brush sources kept at their previous pins:", *deferred, file=report)
        if not changed:
            print("No updates to publish" if deferred else "All tracked sources current")
            return
        tag = "v" + bump(current, changed)
        print("Verified source changes for", tag, *changed)
    Path("target").mkdir(exist_ok=True)
    Path("target/promotion.diff").write_bytes(git("diff", "--binary", "HEAD"))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"tag={tag}", file=out)


if __name__ == "__main__":
    main()
