"""Maintain installed Krita 6 resources from verified releases. Never load a plugin."""
import configparser
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

bundles = runpy.run_path(str(Path(__file__).with_name("bundles.py")))
require = bundles["require"]
REPO = "repos/nowaytouse/krita-plugins"
AI_REPO = "repos/Acly/krita-ai-diffusion"
pins = json.loads((Path(__file__).resolve().parents[3] / "extras.json").read_text())
AI_VERSION, AI_ASSET, AI_SHA = pins["AI_VERSION"], pins["AI_ASSET"], pins["AI_SHA"]
MUTATOR_BLOB, MUTATOR_SHA = pins["MUTATOR_BLOB"], pins["MUTATOR_SHA"]


def sha(path):
    require(path.is_file() and not path.is_symlink(), "Expected a regular file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def api(endpoint, accept="application/vnd.github+json", output=subprocess.PIPE):
    return subprocess.run(["gh", "api", "--hostname", "github.com", "-H",
                           "Accept: " + accept, endpoint], stdout=output, check=True,
                          env=dict(os.environ, GH_PROMPT_DISABLED="1"), timeout=180).stdout


def fetch_file(endpoint, path):
    with path.open("xb") as out:
        if endpoint.startswith("https://raw.githubusercontent.com/"):
            # gh can treat binary Contents API responses as text.
            subprocess.run(["curl", "-q", "--fail", "--silent", "--show-error",
                            "--retry", "2", "--max-time", "120", endpoint],
                           stdout=out, check=True, timeout=180)
        else:
            api(endpoint, "application/octet-stream", out)


def download(endpoint, path, checksum):
    fetch_file(endpoint, path)
    require(sha(path) == checksum, f"Checksum mismatch for {path.name}")


def fingerprint(folder):
    require(folder.is_dir() and not folder.is_symlink(), "Invalid plugin directory")
    files = {}
    for path in folder.rglob("*"):
        require(not path.is_symlink(), "Plugin contains a symlink")
        if path.is_dir() or (path.parent.name == "__pycache__" and path.suffix == ".pyc"):
            continue
        name = path.relative_to(folder).as_posix()
        # Both spellings ship the same action. Never install both.
        if folder.name == "blender_layer2" and name == "blender_layer2.action":
            name = "blender_layer_shortcuts.action"
        require(name not in files, "Duplicate plugin action")
        files[name] = sha(path)
    files["/desktop"] = sha(folder.with_name(folder.name + ".desktop"))
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def unpack(path, folder, *, official_client=False):
    module = folder.name
    folder.mkdir()
    with ZipFile(path) as z:
        require(sum(i.file_size for i in z.infolist()) <= 1024**3, "Oversized plugin")
        require(len(set(z.namelist())) == len(z.namelist()), "Duplicate plugin file")
        if official_client:
            require(module == "ai_diffusion" and sha(path) == AI_SHA, "Unreviewed client")
        else:
            require(b"Channel: fork" in z.read("ORIGIN.txt").splitlines(), "Not a fork")
        for item in z.infolist():
            name = item.filename
            # The release ships tutorial symlinks flattened into invalid Python files.
            if official_client and name.startswith("ai_diffusion/websockets/") and not (
                    name.startswith("ai_diffusion/websockets/src/") or name == "ai_diffusion/websockets/LICENSE"):
                continue
            if item.is_dir() or not (name.startswith(module + "/") or name == module + ".desktop"):
                continue
            require(not set(name.split("/")) & {"", ".", ".."} and ":" not in name
                    and "\\" not in name and item.external_attr >> 28 != 10, "Unsafe ZIP member")
            dest = folder.parent / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, dest.open("xb") as target:
                shutil.copyfileobj(src, target)
            if name.endswith(".py"):
                compile(dest.read_bytes(), name, "exec")
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(folder.with_name(module + ".desktop"), encoding="utf-8")
    require(cfg["Desktop Entry"]["X-KDE-Library"] == module and
            (folder / "__init__.py").is_file(), "Wrong plugin identity")


def package_extra(out, name):
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        module = work / name
        if name == "ai_diffusion":
            prepare_client(module)
            origin = f"https://github.com/Acly/krita-ai-diffusion/releases/tag/{AI_VERSION}\nSHA256: {AI_SHA}"
            license_text = (module / "LICENSE").read_bytes()
        else:
            require(name == "brush_variants", "Unknown module")
            code = api(f"repos/KDE/krita/git/blobs/{MUTATOR_BLOB}", "application/vnd.github.raw+json")
            require(hashlib.sha256(code).hexdigest() == MUTATOR_SHA, "Mutator checksum mismatch")
            module.mkdir()
            (module / "__init__.py").write_bytes(code)
            (work / "brush_variants.desktop").write_text(
                "[Desktop Entry]\nType=Service\nServiceTypes=Krita/PythonPlugin\n"
                "X-KDE-Library=brush_variants\nX-Python-2-Compatible=false\n"
                "Name=Brush Variants\nName[zh_CN]=笔刷变体\nComment=Vary brush settings and foreground color\n")
            origin = f"https://github.com/KDE/krita/git/blobs/{MUTATOR_BLOB}\nSHA256: {MUTATOR_SHA}"
            license_text = code.split(b"'''")[1]
        for channel in ("upstream", "fork"):
            if channel == "fork":
                subprocess.run(["git", "apply", str(Path(f"patches/{name}.patch").resolve())],
                               cwd=work, check=True)
                if name == "ai_diffusion":
                    (module / "ai_diffusion.action").rename(module / "diffusion_shortcuts.action")
                else:
                    (module / "variants.action").write_text(
                        '<ActionCollection version="2" name="Scripts"><Actions category="Scripts">'
                        '<text>Brush Variants</text><Action name="brush_variants_mutate">'
                        '<text>Vary brush</text><activationFlags>1</activationFlags>'
                        '</Action></Actions></ActionCollection>')
            with ZipFile(out / f"{name}-{channel}.zip", "x") as z:
                z.writestr(ZipInfo("ORIGIN.txt"), f"Source: {origin}\nChannel: {channel}\n")
                z.writestr(ZipInfo("LICENSE"), license_text)
                z.writestr(ZipInfo(name + "/"), b"")
                for path in sorted(work.rglob("*")):
                    if path.is_file():
                        z.writestr(ZipInfo(path.relative_to(work).as_posix()), path.read_bytes(), ZIP_DEFLATED)


def prepare_client(module):
    # The official release includes websockets, which is absent from the source ZIP.
    source = Path("target/upstreams") / f"ai-{AI_SHA}.zip"
    source.parent.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        with tempfile.TemporaryDirectory(dir=source.parent) as cache:
            tmp = Path(cache) / source.name
            download(f"{AI_REPO}/releases/assets/{AI_ASSET}", tmp, AI_SHA)
            tmp.replace(source)
    unpack(source, module, official_client=True)
    require((module / "websockets/src/websockets/__init__.py").is_file() and
            (module / "websockets/LICENSE").is_file(), "Missing websockets or license")


def running():
    status = subprocess.run(["/usr/bin/pgrep", "-xi", "krita"], stdout=subprocess.DEVNULL).returncode
    require(status in (0, 1), "Cannot determine Krita status")
    return status == 0


def replace(pairs, backup, verify):
    # Retain originals until every replacement, including the receipt, succeeds.
    backup.mkdir()
    moved = []
    try:
        for new, dest in pairs:
            old = backup / dest.name
            require(not dest.is_symlink(), "Unexpected destination symlink")
            if dest.exists():
                dest.rename(old)
            moved.append((new, dest, old))
            new.rename(dest)
        verify()
    except BaseException:
        for new, dest, old in reversed(moved):
            if dest.exists():
                dest.rename(new)
            if old.exists():
                old.rename(dest)
        backup.rmdir()
        raise
    shutil.rmtree(backup)


def prepare_plugins(root, modules, receipt, work, dist):
    release = json.loads(api(REPO + "/releases/latest"))
    tag = release["tag_name"]
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Unexpected release tag")
    version = list(map(int, tag[1:].split(".")))
    require(version >= receipt.get("version", []), "Refusing an older release")
    assets = {a["name"]: a for a in release["assets"]}

    def asset(name):
        item = assets[name]
        expected = item["digest"].removeprefix("sha256:")
        require(re.fullmatch("[0-9a-f]{64}", expected), "Invalid release digest")
        cached = dist / name
        if cached.is_file() and sha(cached) == expected:
            return cached
        target = work / name
        download(f"{REPO}/releases/assets/{int(item['id'])}", target, expected)
        return target

    sums = asset("SHA256SUMS").read_text().splitlines()
    plugins = receipt.setdefault("plugins", {})
    pending = []
    for module in modules:
        dest = root / "pykrita" / module
        if not os.path.lexists(dest):
            continue
        name = module + "-fork.zip"
        if name not in assets:
            previous = plugins.get(module)
            require(not previous or previous.get("version") == [0, 0, 0],
                    f"Missing previously released fork: {module}")
            if previous and previous["files"] == fingerprint(dest):
                print("LOCAL FORK", module, "awaiting first release")
            else:
                print("LOCAL", module, "unreleased or modified files preserved")
            continue
        digest = assets[name]["digest"].removeprefix("sha256:")
        require(f"{digest}  {name}" in sums, "Release checksum disagreement")
        current = fingerprint(dest)
        previous = plugins.get(module)
        if previous and previous["zip"] == digest:
            if previous["files"] == current:
                previous["version"] = version
                print("CURRENT", module, tag)
            else:
                print("LOCAL", module, "modified files preserved")
            continue
        if previous and previous["files"] != current:
            print("LOCAL", module, "modified files preserved")
            continue
        if previous:
            require(version > previous["version"], "Unexpected same-tag replacement")
        new = work / module
        unpack(asset(name), new)
        expected = fingerprint(new)
        if expected == current:
            print("CURRENT", module, tag)
        elif previous:
            require(not running(), f"Close Krita and rerun Topgrade to apply {module} {tag}")
            pending.extend([(new, dest), (new.with_name(module + ".desktop"), dest.with_name(module + ".desktop"))])
        else:
            print("LOCAL", module, "unrecognized or modified files preserved")
            continue
        plugins[module] = {"zip": digest, "files": expected, "version": version}
    receipt["version"] = version
    return pending


def brush_url(name, item):
    repo = item["repo"]
    if item["kind"] == "head":
        revision = item["revision"]
        require(re.fullmatch("[0-9a-f]{40}", revision), "Invalid revision")
        return f"https://raw.githubusercontent.com/{repo}/{revision}/{quote(name)}"
    return f"repos/{repo}/releases/assets/{int(item['asset'])}"


def verify_brush(dest, new):
    files = bundles["archive"](new)
    require(not any(k.lower().endswith((".py", ".pyc", ".desktop", ".so", ".dll", ".dylib",
                                        ".exe", ".sh", ".pyd")) for k in files), "Code in brush bundle")
    _, index = bundles["entries"](files)
    require(not {bundles["LINKS"], bundles["ORIGINAL"]} & files.keys(),
            "Cannot replace shared dependencies")
    old = bundles["archive"](dest)
    _, previous = bundles["entries"](old)
    require(bundles["LINKS"] not in old and
            all(k in index for k in old if k.startswith(("paintoppresets/", "brushes/", "patterns/"))
                and not k.endswith("/")), "Resource removal needs review")
    md5 = bundles["M"] + "md5sum"
    for key, entry in index.items():
        if key == "/":
            continue
        # Some reviewed EO entries have stale MD5s. Only grandfather unchanged pairs.
        if key in previous and old[key] == files[key] and previous[key].get(md5) == entry.get(md5):
            continue
        require(hashlib.md5(files[key], usedforsecurity=False).hexdigest()
                == entry.get(md5), "Bad resource digest")


def prepare_brushes(root, receipt, work):
    local = json.loads(Path("brushes.json").read_text())
    catalog = json.loads(api(REPO + "/contents/brushes.json?ref=main", "application/vnd.github.raw+json"))
    known = receipt.setdefault("brushes", {})
    pending = []
    manual = 0
    for name, source in local.items():
        if source["kind"] == "manual":
            manual += (root / name).is_file()
            continue
        require(Path(name).name == name and name.endswith(".bundle"), "Invalid brush name")
        dest = root / name
        if not dest.exists():
            continue
        current = sha(dest)
        item = catalog.get(name)
        if not item or (item["kind"], item.get("repo")) != (source["kind"], source["repo"]):
            print("REVIEW", name, "source or filename changed")
            continue
        expected = item["sha256"]
        require(re.fullmatch("[0-9a-f]{64}", expected), "Bad brush digest")
        if current == expected:
            print("CURRENT", name)
        elif current == known.get(name, source["sha256"]):
            require(not running(), f"Close Krita and rerun Topgrade to apply {name}")
            new = work / name
            download(brush_url(name, item), new, expected)
            verify_brush(dest, new)
            pending.append((new, dest))
        else:
            print("LOCAL", name, "modified or shared bundle preserved")
            continue
        known[name] = expected
    print(f"Manual sources excluded: {manual}")
    return pending


def update(root, modules):
    require(root.is_dir() and not root.is_symlink() and not (root/"pykrita").is_symlink(),
            "Expected a local Krita resource directory")
    state = root.parent / "krita-plugin-maintenance"
    require(not state.is_symlink(), "Invalid state directory")
    state.mkdir(mode=0o700, exist_ok=True)
    with (state / "update.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=state) as td:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        work = Path(td)
        backup = state / "pending-update"
        require(not os.path.lexists(backup), "Interrupted update: inspect pending-update before continuing")
        record = state / "installed.json"
        require(not record.is_symlink(), "Invalid receipt")
        original = json.loads(record.read_text()) if record.exists() else {}
        receipt = copy.deepcopy(original)
        pending = prepare_plugins(root, modules, receipt, work, Path("target/dist"))
        pending += prepare_brushes(root, receipt, work)
        if running():
            if pending:
                raise RuntimeError("Krita is open. Close it and rerun Topgrade to apply pending updates.")
            print("Krita open. No pending replacements. Skipped live index verification.")
        elif (root / bundles["POOL"]).exists():
            bundles["verify_library"](root)
        new = work / record.name
        new.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
        if pending:
            def verify(expected):
                for _, dest in pending:
                    name = dest.name
                    if dest.parent == root:
                        baseline = expected.get("brushes", {}).get(name)
                        if not baseline:
                            baseline = json.loads(Path("brushes.json").read_text())[name]["sha256"]
                        require(sha(dest) == baseline, f"Brush changed during update: {name}")
                    elif dest.suffix != ".desktop":
                        require(fingerprint(dest) == expected["plugins"][name]["files"],
                                f"Plugin changed during update: {name}")

            verify(original)
            require(not running(), "Krita started during verification")
            replace(pending + [(new, record)], backup, lambda: verify(receipt))
            for _, dest in pending:
                if dest.suffix != ".desktop":
                    print("UPDATED", dest.name)
        elif not record.exists() or record.read_bytes() != new.read_bytes():
            new.replace(record)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--check-extras":
        if "brush_variants" in sys.argv[2:]:
            mutator = json.loads(api("repos/KDE/krita/contents/plugins/python/mutator/mutator.py?ref=master"))
            require(mutator["sha"] == MUTATOR_BLOB, "Review changed Krita Mutator")
            print("brush_variants current", MUTATOR_BLOB)
        if "ai_diffusion" in sys.argv[2:]:
            release = json.loads(api(AI_REPO + "/releases/latest"))
            require(release["tag_name"] == AI_VERSION and any(
                asset["id"] == AI_ASSET and asset["digest"] == "sha256:" + AI_SHA
                for asset in release["assets"]), "Review changed AI Diffusion release")
            print("ai_diffusion current", AI_VERSION)
        sys.exit(0)
    if len(sys.argv) > 3 and sys.argv[1] == "--package-extras":
        for name in sys.argv[3:]:
            package_extra(Path(sys.argv[2]), name)
        sys.exit(0)
    require(sys.platform == "darwin" and sys.argv[1:], "Only macOS is supported")
    update(Path.home() / "Library/Application Support/krita", sys.argv[1:])
