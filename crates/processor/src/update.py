"""Maintain installed Krita 6 resources from verified releases. Never load a plugin."""
import configparser
import copy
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
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

bundles = runpy.run_path(str(Path(__file__).with_name("bundles.py")))
host = runpy.run_path(str(Path(__file__).with_name("host.py")))
manage = runpy.run_path(str(Path(__file__).with_name("management.py")))
plain = manage["plain"]
WIN = manage["WIN"]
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


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        require(url.scheme == "https" and url.hostname in {
            "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
        }, "Unexpected GitHub download destination")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def api(endpoint, accept="application/vnd.github+json", output=subprocess.PIPE):
    # Shelf only consumes public sources. Keep authenticated publishing tools separate.
    if os.environ.get("KRITA_SHELF_VIEW"):
        request = Request("https://api.github.com/" + endpoint,
                          headers={"Accept": accept, "User-Agent": "Krita-Shelf"})
        try:
            with build_opener(ReleaseRedirect()).open(request, timeout=60) as response:
                require(response.status == 200, "Incomplete GitHub response")
                if output == subprocess.PIPE:
                    return response.read()
                shutil.copyfileobj(response, output)
                return None
        except URLError:
            raise RuntimeError("Public GitHub download failed. Retry later or use local inventory.") from None
    if not shutil.which("gh"):
        raise RuntimeError("Online checks need GitHub CLI on PATH and gh auth login. Local inventory works offline.")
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
    require(folder.is_dir() and plain(folder), "Invalid plugin directory")
    files = {}
    for path in folder.rglob("*"):
        require(plain(path), "Plugin contains a link")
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
    manage["valid_plugin"](folder.parent, module)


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
    if WIN:
        exe = Path(os.environ["SystemRoot"])/"System32/tasklist.exe"
        result = subprocess.run([exe, "/FO", "CSV", "/NH"], capture_output=True,
                                check=True, timeout=15)
        rows = result.stdout.splitlines()
        require(rows and all(re.match(rb'^"[^"]+","[0-9]+",', line) for line in rows),
                "Cannot determine Krita status")
        return any(line.lower().startswith((b'"krita.exe",', b'"krita.com",')) for line in rows)
    status = subprocess.run(["/usr/bin/pgrep", "-xi", "krita"], stdout=subprocess.DEVNULL).returncode
    require(status in (0, 1), "Cannot determine Krita status")
    return status == 0


def replace(pairs, backup, verify, *, create=None):
    # Retain originals until every replacement, including the receipt, succeeds.
    backup.mkdir()
    moved = []
    try:
        for new, dest in pairs:
            old = backup / dest.name
            require(not dest.is_symlink(), "Unexpected destination symlink")
            if dest == create:
                # Publish atomically without overwriting a concurrent install.
                os.link(new, dest)
                moved.append((new, dest, old))
                continue
            if dest.exists():
                dest.rename(old)
            moved.append((new, dest, old))
            new.rename(dest)
        verify()
    except BaseException:
        for new, dest, old in reversed(moved):
            if dest == create:
                if plain(dest) and dest.exists() and new.samefile(dest):
                    dest.unlink()
                continue
            if dest.exists():
                dest.rename(new)
            if old.exists():
                old.rename(dest)
        backup.rmdir()
        raise
    shutil.rmtree(backup)


def version_parts(value):
    if isinstance(value, str):
        require(re.fullmatch(r"\d+\.\d+\.\d+", value), "Invalid Windows receipt version")
        return list(map(int, value.split(".")))
    return value or []


def latest_release(receipt):
    release = json.loads(api(REPO + "/releases/latest"))
    tag = release["tag_name"]
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Unexpected release tag")
    version = list(map(int, tag[1:].split(".")))
    require(version >= version_parts(receipt.get("version")), "Refusing an older release")
    assets = {a["name"]: a for a in release["assets"]}
    return tag, version, assets, (release.get("body") or "")[:2400]


def prepare_plugins(root, modules, receipt, work, dist, *, install=False):
    tag, version, assets, _ = latest_release(receipt)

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
        if install:
            require(not os.path.lexists(dest) and not os.path.lexists(dest.parent / (module + ".desktop")),
                    "Plugin or desktop entry already exists")
        elif not os.path.lexists(dest):
            continue
        name = module + "-fork.zip"
        if name not in assets:
            require(not install, f"No published fork for {module}")
            previous = plugins.get(module)
            require(not previous or version_parts(previous.get("version")) == [0, 0, 0],
                    f"Missing previously released fork: {module}")
            if previous and previous["files"] == fingerprint(dest):
                print("LOCAL FORK", module, "awaiting first release")
            else:
                print("LOCAL", module, "unreleased or modified files preserved")
            continue
        digest = assets[name]["digest"].removeprefix("sha256:")
        require(f"{digest}  {name}" in sums, "Release checksum disagreement")
        current = None if install else fingerprint(dest)
        previous = None if install else plugins.get(module)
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
            require(version > version_parts(previous["version"]), "Unexpected same-tag replacement")
        new = work / module
        unpack(asset(name), new)
        expected = fingerprint(new)
        if expected == current:
            print("CURRENT", module, tag)
        elif previous or install:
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
if WIN:
    SHIPPED = Path(os.environ["ProgramFiles"])/"Krita (x64)/share/krita/bundles"


def brush_target(name, source, catalog):
    if source["kind"] == "shipped":
        digest = sha(SHIPPED / name)
        require(not WIN or digest == source["sha256"], "Unreviewed Windows bundle")
        return {"sha256": digest}
    item = catalog.get(name)
    fields = ("kind", "repo", "url", "download", "member")
    require(item and all(item.get(k) == source.get(k) for k in fields),
            f"Unexpected brush source: {name}")
    require(re.fullmatch("[0-9a-f]{64}", item["sha256"]), "Bad brush digest")
    return item


def remote_brushes():
    return json.loads(api(REPO + "/contents/brushes.json?ref=main", "application/vnd.github.raw+json"))


def prepare_brushes(root, receipt, work):
    local = json.loads(Path("brushes.json").read_text())
    catalog = remote_brushes()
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
        if kind == "shipped" and WIN and not (SHIPPED / name).is_file():
            print("LOCAL", name, "missing Windows distribution source")
            continue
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
            item = brush_target(name, source, catalog)
            expected = item["sha256"]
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
            if kind == "shipped" and not WIN:
                subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict",
                                SHIPPED.parents[3]], check=True)
            if kind == "shipped":
                shutil.copyfile(SHIPPED / name, new)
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


BRUSH_CATALOG = Path(__file__).resolve().parents[3] / "brushes.json"
# These exact editions have stale resource digests or missing dependencies.
SOURCE_ONLY = frozenset({
    "52c07466977ae3bf43c485971667bbb2ed19c750ee5f976ad0f481db7e9fb6ba",  # Eo_Bundle_v3.bundle
    "c85ad9265b4a8aa3e116c262a5f7ee5adc8f7cfd8123e4f80fb999b024bf8691",  # Ink_Pro_Artist.bundle
    "566c6d9e863d6f33808cab758c385093f448552d15aff666a70e56729b8b1f4f",  # RazcoreRad.bundle
    "5fa869fec5b73e31868ae71271ff3d9ac9c1f8c43692d09e247119ea3bd390cd",  # Charcoal_KA.bundle
    "80fa982f633bccc6cc4088c17b1df11ec5b7c6a9485beb7d24c29296f539d816",  # Chalks_for_Children.bundle
    "3a5ecd03f59a005e118de4ffa28499907a4c4f3c32e5d7841bcf848760b21640",  # Muses.bundle
    "245368a74ec39b4da66f75cc0b375e2d396fc329231311cbb7dd74745ccb3046",  # SK_V1.bundle
    "85a32a0e848da4f29ca64a2d5767656d6675309feb9b0b6ac07e42cb20ec926f",  # SK_V1_.bundle
})


def prepare_brush_install(root, name, receipt, work):
    require(name.endswith(".bundle") and name != bundles["POOL"] and Path(name).name == name
            and not re.search(r"[\\:\x00-\x1f]", name), "Invalid brush name")
    require(plain(BRUSH_CATALOG), "Invalid brush catalog")
    item = json.loads(BRUSH_CATALOG.read_bytes()).get(name)
    require(item and item["kind"] in ("web", "head", "release"), "Unknown or manual brush")
    require(not os.path.lexists(root / name), "Brush already exists")
    require(not running(), "Close Krita before installing brushes")
    expected = item["sha256"]
    require(re.fullmatch("[0-9a-f]{64}", expected), "Bad brush digest")
    require(expected not in SOURCE_ONLY, "Incomplete standalone bundle. See the author's page.")
    new = work / name
    if item["kind"] == "web":
        require(item["download"].startswith("https://") and re.fullmatch("[0-9a-f]{64}", item["content"]),
                "Invalid web source")
        bundles["fetch_web"](item, new, work)
    else:
        require(re.fullmatch(r"[\w-]+/[\w.-]+", item["repo"]) and ".." not in item["repo"],
                "Invalid repository")
        download(brush_url(name, item), new, expected)
    require(sha(new) == expected, "Brush checksum mismatch")
    files = bundles["archive"](new)
    bundles["validate_resources"](files)
    if item["kind"] == "web":
        require(bundles["content_id"](files) == item["content"], "Unexpected brush contents")

    def alias(key):
        return key.split("/")[0].casefold(), Path(key).name.casefold()

    additions = set()
    for key in files:
        if "/" in key and not key.endswith("/") and not key.startswith("META-INF/"):
            require(alias(key) not in additions, f"Duplicate brush resource: {key}")
            additions.add(alias(key))

    def fail(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=fail):
        path = Path(folder)
        require(all(plain(path / d) for d in dirs), "Unexpected resource directory link")
        for filename in names:
            other = path / filename
            require(alias(other.relative_to(root).as_posix()) not in additions,
                    f"Brush collides with loose resource: {filename}")
            if filename.casefold().endswith(".bundle"):
                require(filename.casefold() != name.casefold(), "Brush already exists")
                require(plain(other) and other.is_file(), "Invalid local bundle")
                with ZipFile(other, metadata_encoding="utf-8") as archive:
                    require(additions.isdisjoint(alias(k) for k in archive.namelist()),
                            f"Brush collides with {filename}")
    receipt.setdefault("brushes", {})[name] = expected
    return [(new, root / name)]


def plugin_choices(root):
    """Only report catalog names, never arbitrary filenames or source content."""
    known = set(json.loads(Path("plugins.json").read_text())) | {"ai_diffusion", "brush_variants"}
    choices = {name: "unknown" for name in sorted(known)}
    try:
        folder = root/"pykrita"
        state = root.parent/"krita-plugin-maintenance"
        record = state/"installed.json"
        require(root.is_dir() and all(plain(path) for path in (state, record, state/"removed", root, folder)),
                "Unsupported profile")
        index = manage["plugin_index"](folder)
        entries = json.loads(record.read_bytes())["plugins"] if record.is_file() else {}
        flags = manage["flags"](manage["settings"](root, manage["paths"]()[1]))[0]
        for name in choices:
            if name in index:
                choices[name] = "local"
                if index[name][:2] == (name+".desktop", "__init__.py") and name in entries:
                    if fingerprint(folder/name) == entries[name]["files"]:
                        choices[name] = "enabled" if flags.get(name) else "disabled"
            elif os.path.lexists(folder/name) or os.path.lexists(folder/(name+".py")):
                choices[name] = "local"
            elif (state/"removed"/name).exists():
                choices[name] = "removed"
            else:
                choices[name] = "available"
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        return dict.fromkeys(choices, "unknown")
    return choices


def authorization(root, rc):
    if sys.platform == "darwin" and not WIN:
        return None
    try:
        return host["observe"](root, rc, manage)
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        platform = "Windows" if WIN else "Linux"
        raise ValueError(f"{platform} read-only: confirm one change in Shelf Trial on an exclusive Krita 6 profile") from error


def write_blocker():
    try:
        authorization(*manage["paths"]())
        return ""
    except ValueError as error:
        return str(error)


def update(root, modules, *, single=False, install=False, action=None, rc=None, brush=None):
    observed = authorization(root, rc)
    require(brush is None or not observed, "Brush installation requires macOS")
    if observed:
        require(len(modules) == 1 and (action in ("enable", "disable", "uninstall", "restore")
                or (not action and (single or install))), "Only one plugin change is supported")
    require(root.is_dir() and plain(root) and plain(root/"pykrita"),
            "Expected a local Krita resource directory")
    state = root.parent / "krita-plugin-maintenance"
    require(plain(state) and plain(state/"update.lock"), "Invalid state directory")
    state.mkdir(mode=0o700, exist_ok=True)
    with (state / "update.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=state) as td:
        if WIN:
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        work = Path(td)
        backup = state / "pending-update"
        require(not os.path.lexists(backup), "Interrupted update: inspect pending-update before continuing")
        check_closed = running

        if observed:
            def check_managed():
                if install:
                    return
                source = state/"removed" if action == "restore" else root/"pykrita"
                manage["valid_plugin"](source, modules[0])
                record = state/"installed.json"
                require(plain(record) and record.is_file(), "Missing or invalid receipt")
                receipt = json.loads(record.read_bytes())
                plugins = receipt.get("plugins") if isinstance(receipt, dict) else None
                entry = plugins.get(modules[0]) if isinstance(plugins, dict) else None
                require(isinstance(entry, dict) and entry.get("files"), "Unmanaged plugin")
                require(fingerprint(source/modules[0]) == entry["files"],
                        "Only unchanged managed plugins can be modified")

            # Reject local copies before asking the user to exit. Repeat under
            # the lock after exit and at the last transaction boundary.
            check_managed()
            recheck = host["wait_for_exit"](root, rc, manage, observed)

            def check_closed():
                check_managed()
                recheck()
                return False

            if not action:
                check_managed()
        if action:
            return manage["change"](root, rc, state, work, action, modules, replace, check_closed, fingerprint)
        require(not os.path.lexists(state/"repair.json"), "Finish Shelf repair mode first")
        if single or install:
            require(len(modules) == 1, "Expected exactly one plugin")
        if install:
            require(plain(state/"removed") and not os.path.lexists(state/"removed"/modules[0]),
                    "Restore quarantined plugin first")
        folder = root/"pykrita"
        if install:
            require(rc is not None, "Settings required for installation")
            require(not os.path.lexists(folder/(modules[0]+".desktop")), "Plugin already exists")
        dirs = manage["directory_ids"](root, folder, state)
        settings = manage["settings"](root, rc) if rc else None
        index = manage["plugin_index"](folder)

        record = state / "installed.json"
        require(plain(record), "Invalid receipt")
        old_record = record.read_bytes() if record.exists() else None

        def check_target():
            require(manage["directory_ids"](root, folder, state) == dirs
                    and plain(record) and (record.read_bytes() if record.exists() else None) == old_record
                    and (not rc or manage["settings"](root, rc) == settings)
                    and manage["plugin_index"](folder) == index, "Krita resources or settings changed")
            if install:
                require(modules[0].casefold() not in {key.casefold() for key in index}
                        and not os.path.lexists(folder/(modules[0]+".py")), "Plugin already exists")

            if observed:
                check_closed()

        original = json.loads(old_record) if old_record is not None else {}
        receipt = copy.deepcopy(original)
        if single and not install:
            require(os.path.lexists(folder/modules[0]), "Plugin absent")
        if install:
            require(not running(), "Close Krita before installing plugins")
            check_target()
        pending = [] if brush is not None else prepare_plugins(root, modules, receipt, work, Path("target/dist"), install=install)
        settings_pairs = []
        if install:
            after = manage["flags"](settings, {modules[0]: False})[1]
            if settings != after:
                staged = work/"kritarc"
                staged.write_bytes(after)
                staged.chmod(0o600)
                settings_pairs.append((staged, rc))
        if brush is not None:
            brushes, before = prepare_brush_install(root, brush, receipt, work), {}
        else:
            brushes, before = ([], {}) if single or install else prepare_brushes(root, receipt, work)
        pending += brushes
        if running():
            if pending:
                raise RuntimeError("Krita is open. Close it and rerun Topgrade to apply pending updates.")
            print("Krita open. No pending replacements. Skipped live index verification.")
        elif (root / bundles["POOL"]).exists():
            bundles["verify_library"](root)
        new = work / record.name
        if WIN:
            # Topgrade's native Windows updater reads semver strings and required maps.
            for key in ("plugins", "brushes", "incoming"):
                receipt.setdefault(key, {})
            for entry in [receipt, *receipt["plugins"].values()]:
                entry["version"] = ".".join(map(str, version_parts(entry["version"])))
        new.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
        if pending:
            def verify(expected):
                if expected is receipt:
                    if install:
                        require(manage["settings"](root, rc) == after, "Activation readback failed")
                    require(json.loads(record.read_bytes()) == receipt, "Receipt readback failed")
                    manage["plugin_index"](folder)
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
                    elif install and expected is original:
                        require(not os.path.lexists(dest), f"Installation target appeared: {name}")
                    elif dest.suffix != ".desktop":
                        require(fingerprint(dest) == expected["plugins"][name]["files"],
                                f"Plugin changed during update: {name}")

            verify(original)
            require(not running(), "Krita started during verification")
            check_target()
            if install:
                folder.mkdir(exist_ok=True)
            replace(settings_pairs + pending + [(new, record)], backup, lambda: verify(receipt),
                    create=root / brush if brush is not None else None)
            for _, dest in pending:
                if dest.suffix != ".desktop":
                    print("UPDATED", dest.name)
        elif not record.exists() or record.read_bytes() != new.read_bytes():
            check_target()
            new.replace(record)


def inventory(root, modules, online, rc=None):
    """Read-only. Compare release digests without downloading or importing plugins."""
    state = root.parent / "krita-plugin-maintenance"
    record = state / "installed.json"
    require(root.is_dir() and all(plain(p) for p in (root, root/"pykrita", state, record, state/"removed")),
            "Invalid Krita installation or maintenance path")
    require(not os.path.lexists(state/"pending-update"), "Interrupted update: inspect pending-update")
    receipt = json.loads(record.read_text()) if record.exists() else {}
    tag, _, assets, notes = latest_release(receipt) if online else ("", [], {}, "")
    remote = remote_brushes() if online else {}
    rows = []
    index = manage["plugin_index"](root/"pykrita")
    flags = manage["flags"](manage["settings"](root, rc))[0] if rc else {}
    plugins = json.loads(Path("plugins.json").read_text())
    plugins["ai_diffusion"] = {"repo": AI_REPO.removeprefix("repos/"), "upstream": AI_VERSION}
    plugins["brush_variants"] = {"repo": "KDE/krita", "upstream": MUTATOR_BLOB}
    for name in modules:
        dest = root/"pykrita"/name
        prev = receipt.get("plugins", {}).get(name, {})
        asset = assets.get(name + "-fork.zip")
        status = "absent"
        if os.path.lexists(dest):
            status = "local"
            try:
                require(index.get(name, ())[:2] == (name+".desktop", "__init__.py"), "Invalid plugin")
                matches = prev and fingerprint(dest) == prev["files"]
            except (OSError, ValueError, configparser.Error):
                matches = False
                status = "broken"
            if matches:
                status = "tracked"
                if online and asset:
                    digest = asset["digest"]
                    require(re.fullmatch("sha256:[0-9a-f]{64}", digest), "Invalid release digest")
                    status = "current" if digest == "sha256:" + prev["zip"] else "update"
        elif name in index or os.path.lexists(dest.with_suffix(".py")) or os.path.lexists(dest.with_suffix(".desktop")):
            status = "local"
        elif os.path.lexists(state/"removed"/name):
            status = "removed"
        if online and not asset and status in ("absent", "tracked"):
            status = "unreleased"
        entry = plugins[name]
        rows.append(dict(name=name, kind="plugin", status=status, source=entry["repo"],
                         url="https://github.com/" + entry["repo"] + ("/tree/master/plugins/python/mutator" if name == "brush_variants" else ""),
                         enabled=flags.get(name, False), pin=entry["upstream"],
                         version=".".join(map(str, version_parts(prev.get("version"))))
                         if dest.is_dir() else ""))
    for name in sorted(index.keys() - set(modules)):
        rows.append(dict(name=name, kind="plugin", status="local", enabled=flags.get(name, False),
                         source="", url="", pin="", version=""))
    local = json.loads(Path("brushes.json").read_text())
    for name in sorted(set(local) | {p.name for p in root.glob("*.bundle")}, key=str.casefold):
        require(Path(name).name == name and name.endswith(".bundle"), "Invalid brush name")
        entry = local.get(name, {})
        kind = entry.get("kind", "pool" if name == bundles["POOL"] else "local")
        url = entry.get("url", "https://github.com/" + entry["repo"] if "repo" in entry else "")
        status = "absent"
        dest = root / name
        if os.path.lexists(dest):
            status = kind if kind in ("manual", "pool", "local") else "tracked"
            if kind == "shipped" and WIN and not (SHIPPED / name).is_file():
                status = "local"
            if status == "tracked":
                current = sha(dest)
                known = receipt.get("brushes", {}).get(name, entry["sha256"])
                item = brush_target(name, entry, remote) if online else entry
                matches = current == item["sha256"]
                if kind == "web" and not matches:
                    content = bundles["content_id"](bundles["read_source"](dest, False))
                    matches = content == item["content"]
                    if content == entry["content"]:
                        known = current
                if matches and online:
                    status = "current"
                elif not matches and current != known:
                    status = "local"
                elif not matches and online:
                    status = "update"
        elif os.getenv("KRITA_SHELF_VIEW") and entry.get("sha256") in SOURCE_ONLY:
            status = "source_only"
        rows.append(dict(name=name, kind=kind, status=status, source=entry.get("repo", ""),
                         preview=manage["preview"](dest) if os.getenv("KRITA_SHELF_VIEW") else "",
                         url=url, pin=entry.get("revision") or entry.get("tag") or entry.get("sha256", ""),
                         version=""))
    if os.getenv("KRITA_SHELF_VIEW"):
        for directory in ("paintoppresets", "brushes", "patterns", "palettes", "gradients", "workspaces", "windowlayouts"):
            path = root/directory
            if plain(path) and path.is_dir():
                count = sum(f.is_file() and not f.name.startswith(".") and f.suffix != ".tag" for f in path.iterdir())
                rows.append(dict(name=directory, kind="folder", status="folder",
                                 source=f"{count} 个文件", url="", pin="", version=""))
    repair = state/"repair.json"
    hint = ""
    if os.path.lexists(repair):
        group = manage["repair_state"](repair)
        if len(group["suspects"]) == 1:
            hint = "待单独验证（可能存在插件冲突） " + group["suspects"][0]
        elif group["testing"]:
            hint = "本组启用 " + ", ".join(group["testing"])
        else:
            require(not any(flags.get(k) for k in index), "Plugin enabled during repair")
            hint = "用户目录中的 Python 插件已关闭，请先验证基线"
    return dict(rows=rows, release=tag, notes=notes, running=running(), repair=bool(hint), hint=hint,
                write_blocker=write_blocker())


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("Shelf requires Python 3.11+ on PATH, separate from Krita's embedded Python.")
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
    if sys.platform == "linux" and sys.argv[1:2] == ["--diagnose"]:
        report = manage["linux_diagnostics"]()
        try:
            _, _, proof = authorization(*manage["paths"]())
            report.update(ready=True, krita_version=proof["version"], embedded_python="PyQt6",
                          reason="One plugin operation authorized. Waiting for manual exit before writing.")
        except ValueError:
            report["ready"] = False
        if os.environ.get("KRITA_SHELF_CATALOG") and not report["candidates"][0].get("reason"):
            report["plugins"] = plugin_choices(manage["paths"]()[0])
        print(json.dumps(report))
        sys.exit(0)
    if sys.platform == "linux" and sys.argv[1:2] not in (
            ["--install"], ["--update"], ["--enable"], ["--disable"], ["--restore"], ["--uninstall"]):
        sys.exit("Linux maintenance is read-only without a confirmed single-plugin target.")
    require((WIN or sys.platform in ("darwin", "linux")) and sys.argv[1:], "Unsupported platform")
    root, rc = manage["paths"]()
    manage["settings"](root, rc)
    mode, *args = sys.argv[1:]
    if sys.platform == "linux":
        require(len(args) == 1, "Expected exactly one plugin")
    if mode == "--install-brush":
        require(sys.platform == "darwin" and len(args) == 1, "Brush installation requires macOS and one bundle")
        update(root, [], rc=rc, brush=args[0])
        sys.exit(0)
    known = set(json.loads(Path("plugins.json").read_text())) | {"ai_diffusion", "brush_variants"}
    require(set(args if mode.startswith("--") else sys.argv[1:]) <= known, "Unknown plugin name")
    if mode in ("--inventory", "--online"):
        print(json.dumps(inventory(root, args, mode == "--online", rc)))
    elif mode == "--diagnose":
        if write_blocker():
            print(write_blocker())
        manage["diagnostics"](root)
        if (root/bundles["POOL"]).exists():
            bundles["verify_library"](root)
    elif mode in ("--enable", "--disable", "--uninstall", "--restore", "--repair", "--resume",
                  "--passed", "--reproduced", "--export", "--import"):
        update(root, args, action=mode[2:], rc=rc)
    elif mode in ("--install", "--update"):
        require(len(args) == 1 and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args[0]),
                "Invalid module")
        update(root, args, single=True, install=mode == "--install", rc=rc)
    else:
        update(root, sys.argv[1:], rc=rc)
