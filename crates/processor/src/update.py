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
    old = bundles["read_source"](dest, False)
    files = bundles["archive"](new)
    bundles["validate_resources"](files, old)
    return files.keys() - old.keys()


SHIPPED = Path("/Applications/krita.app/Contents/Resources/krita/bundles")


def prepare_brushes(root, receipt, work):
    local = json.loads(Path("brushes.json").read_text())
    catalog = json.loads(api(REPO + "/contents/brushes.json?ref=main", "application/vnd.github.raw+json"))
    known = receipt.setdefault("brushes", {})
    incoming = work.parent / "incoming"
    require(not incoming.is_symlink(), "Invalid brush inbox")
    offered = {p.name: p for p in incoming.glob("*.bundle") if (root / p.name).is_file()}
    pool = root / bundles["POOL"]
    require(pool.name not in offered, "Supply complete preset bundles, never a replacement pool")
    before, replacements, additions = {}, {}, set()
    manual = 0
    for name in sorted(local.keys() | offered.keys()):
        require(Path(name).name == name and name.endswith(".bundle"), "Invalid brush name")
        dest = root / name
        if not dest.exists():
            continue
        source = local.get(name, {"kind": "manual"})
        kind = source["kind"]
        new = work / name
        if kind == "manual" and name not in offered:
            manual += 1
            continue
        current = sha(dest)
        if name in offered:
            supplied = offered[name]
            expected = sha(supplied)
            consumed = receipt.setdefault("incoming", {})
            if consumed.get(name) == expected:
                if kind == "manual":
                    continue
            else:
                require(not running(), "Close Krita to import brush updates")
                shutil.copyfile(supplied, new)
                consumed[name] = expected
        if not new.exists():
            if kind == "shipped":
                shipped = SHIPPED / name
                expected = sha(shipped)
            else:
                item = catalog.get(name)
                fields = ("kind", "repo", "url", "download", "member")
                require(item and all(item.get(k) == source.get(k) for k in fields),
                        f"Unexpected brush source: {name}")
                expected = item["sha256"]
                require(re.fullmatch("[0-9a-f]{64}", expected), "Bad brush digest")
            if kind == "web":
                content = bundles["content_id"](bundles["read_source"](dest, False))
                if content == item["content"]:
                    known[name] = current
                    print("CURRENT", name, "(verified contents)")
                    continue
                if content == source["content"]:
                    known[name] = current
            elif current == expected:
                known[name] = current
                print("CURRENT", name)
                continue
            if current != known.get(name, source["sha256"]):
                print("LOCAL", name, "modified bundle preserved")
                continue
            require(not running(), f"Close Krita and rerun Topgrade to apply {name}")
            if kind == "shipped":
                subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict",
                                SHIPPED.parents[3]], check=True)
                shutil.copyfile(shipped, new)
            elif kind == "web":
                bundles["fetch_web"](source, new, work)
                require(bundles["content_id"](bundles["archive"](new)) == item["content"],
                        f"Unexpected bundle contents: {name}")
            else:
                download(brush_url(name, item), new, expected)
        require(sha(new) == expected, f"Changed download: {name}")
        if current == expected:
            continue
        for key in verify_brush(dest, new):
            if "/" not in key or key.endswith("/") or key.startswith("META-INF/"):
                continue
            alias = (key.split("/")[0].casefold(), Path(key).name.casefold())
            require(alias not in additions and not (root / key).exists(),
                    f"New resource shadows another brush: {key}")
            additions.add(alias)
        before[name] = current
        replacements[name] = new
    print(f"Manual sources without a local update: {manual}")
    if additions:
        for kind in {kind for kind, _ in additions}:
            require(not any((kind, p.name.casefold()) in additions for p in (root / kind).rglob("*")),
                    f"New resource collides with loose {kind}")
        for pack in root.glob("*.bundle"):
            with ZipFile(pack, metadata_encoding="utf-8") as archive:
                require(not additions.intersection((k.split("/")[0].casefold(), Path(k).name.casefold())
                                                   for k in archive.namelist()),
                        f"New resource collides with {pack.name}")
    if replacements and pool.exists():
        members = bundles["rebuild_sources"](root, [])
        updates = [replacements[p.name] for p in members if p.name in replacements]
        if updates:
            # Capture every input before rebuilding. Never discard an unreferenced local asset.
            for path in [pool, *members]:
                before.setdefault(path.name, sha(path))
            staged = work / "rebuilt"
            bundles["build"](staged, bundles["rebuild_sources"](root, updates), False)
            for path in [pool, *members]:
                result = staged / path.name
                if path == pool:
                    original, rebuilt = bundles["archive"](path), bundles["archive"](result)
                    require(all(rebuilt.get(k) == v for k, v in original.items()
                                if k != bundles["MANIFEST"]), "Existing shared asset changed")
                else:
                    expected = bundles["read_source"](replacements.get(path.name, path), False)
                    require(bundles["read_source"](result, True) == expected, "Preset rebuild mismatch")
                if sha(result) != before[path.name]:
                    replacements[path.name] = result
                else:
                    replacements.pop(path.name, None)
    for name, path in replacements.items():
        known[name] = sha(path)
    return [(p, root / name) for name, p in replacements.items()], before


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
        brushes, before = prepare_brushes(root, receipt, work)
        pending += brushes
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
                if expected is original:
                    for name, checksum in before.items():
                        require(sha(root / name) == checksum, f"Brush changed during update: {name}")
                elif brushes and (root / bundles["POOL"]).exists():
                    bundles["verify_library"](root)
                for _, dest in pending:
                    name = dest.name
                    if dest.parent == root:
                        if expected is receipt:
                            require(sha(dest) == receipt["brushes"][name], f"Brush readback failed: {name}")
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
