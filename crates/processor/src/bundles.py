"""Local Krita bundles. Read inputs only. Publish a new directory after verification."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

POOL = "Krita_Shared.bundle"
MANIFEST = "META-INF/manifest.xml"
ORIGINAL = "META-INF/source-manifest.xml"
LINKS = "META-INF/shared.json"
NS = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
ET.register_namespace("manifest", NS)
M = "{" + NS + "}"
PATH = M + "full-path"
MEDIA = b"application/x-krita-resourcebundle"
PREVIEW = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAMAAACdt4HsAAAADFBMVEUcJDVp3NyyiP/3+f8ZE4Cv"
    "AAAAM0lEQVR42u3MMQ4AEBAAMM7//2wikZyBwaJ9QEsB2Kg5geAyaIsYBALBq2CKnEBwFgC/6Qu3BjSYaxyMAAAAAElFTkSuQmCC"
)
META = b"""<meta:meta xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/"><meta:bundle-version>1</meta:bundle-version>
 <dc:title>Shared brush tips and patterns</dc:title>
 <dc:description>Local dependencies. Keep enabled with the preset bundles.</dc:description>
 </meta:meta>"""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def content_id(files):
    # Independent of the ZIP compressor and of split vs. standalone storage.
    return digest(json.dumps({k: digest(v) for k, v in files.items()}, sort_keys=True).encode())


def fetch_web(source, dest, cache):
    import html
    import re
    import subprocess
    from urllib.parse import urlsplit

    def fetch(url, target, limit):
        result = subprocess.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "1",
                                 "--max-redirs", "6", "--max-time", "90", "--max-filesize", str(limit),
                                 "-o", str(target), url], timeout=190)
        require(result.returncode == 0, f"Author download failed ({result.returncode})")

    url = source["download"]
    require(urlsplit(url).netloc in {"www.peppercarrot.com", "file.garden", "www.dropbox.com",
                                    "gitlab.com", "drive.usercontent.google.com", "files.kde.org"}, "Unknown host")
    cached = cache / digest(url.encode())
    if not cached.exists():
        if url.startswith("https://www.dropbox.com/scl/"):
            # Resolve the public link at the author's post. Never store share keys.
            require(source["url"].startswith("https://krita-artists.org/t/"), "Unexpected post")
            page = cache / "topic.html"
            fetch(source["url"], page, 5_000_000)
            links = re.findall(r'href="([^"]+)"', html.unescape(page.read_text()))
            url = next(x for x in links if x.startswith(url + "?")).replace("dl=0", "dl=1")
        tmp = cached.with_suffix(".part")
        fetch(url, tmp, 256 * 1024**2)
        tmp.rename(cached)
    member = source["member"]
    if member:
        with ZipFile(cached) as z:
            require(z.namelist().count(member) == 1 and member.endswith(".bundle")
                    and z.getinfo(member).file_size <= 128 * 1024**2, "Unexpected bundle member")
            data = z.read(member)
    else:
        data = cached.read_bytes()
    with dest.open("xb") as out:
        out.write(data)
    return digest(data)


def check_web(catalog, changed=None):
    from concurrent.futures import ThreadPoolExecutor

    groups = {}
    for name, source in catalog.items():
        if source["kind"] == "web":
            groups.setdefault(source["download"], []).append((name, source))

    def inspect(group):
        # Download a multi-variant ZIP just once. Promote its variants together.
        proposals = {}
        with tempfile.TemporaryDirectory() as td:
            for name, source in group:
                path = Path(td) / digest(name.encode())
                checksum = fetch_web(source, path, Path(td))
                if checksum == source["sha256"]:
                    continue
                files = archive(path)
                validate_resources(files)
                proposals[name] = dict(source, sha256=checksum, content=content_id(files))
        return proposals

    problems = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(group, pool.submit(inspect, group)) for group in groups.values()]
        for group, job in jobs:
            try:
                proposals = job.result()
            except Exception as exc:
                names = [n for n, _ in group]
                problems.extend(names)
                print(f"::warning::Unverified author bundles {names} ({type(exc).__name__}). Keeping pins.")
                continue
            for name, _ in group:
                if name not in proposals:
                    print("UNCHANGED", name)
                elif changed is None:
                    problems.append(name)
                else:
                    catalog[name] = proposals[name]
                    changed.append(name)
                    print("UPDATED source", name)
    if changed is None:
        require(not problems, f"Check author sources: {problems}")
    return problems


def validate_resources(files, old=None):
    require(not any(k.lower().endswith((".py", ".pyc", ".desktop", ".so", ".dll", ".dylib",
                                        ".exe", ".sh", ".pyd")) for k in files), "Code in brush bundle")
    require(not {LINKS, ORIGINAL} & files.keys(), "Expected a complete standalone bundle")
    _, index = entries(files)
    previous = entries(old)[1] if old else {}
    for key in files:
        if key.startswith(("paintoppresets/", "patterns/", "brushes/")) and not key.endswith("/"):
            require(key in index or (old and old.get(key) == files[key]), "Unindexed brush resource")
    if not old or any(k.startswith("paintoppresets/") for k in previous):
        require(any(k.startswith("paintoppresets/") for k in index), "No presets in update")
    md5 = M + "md5sum"
    for key, entry in index.items():
        if key == "/":
            continue
        # Some EO entries have stale MD5s. Only grandfather unchanged pairs.
        if key in previous and old[key] == files[key] and previous[key].get(md5) == entry.get(md5):
            continue
        require(hashlib.md5(files[key], usedforsecurity=False).hexdigest() == entry.get(md5),
                "Bad resource digest")
    for key, data in (old or {}).items():
        if "/" in key and not key.startswith("META-INF/") and not key.endswith("/"):
            require(files.get(key) == data and (key not in previous or key in index),
                    f"Existing brush resource changed or removed: {key}")
    if old:
        def tags(data):
            return {(entry.get(PATH), tag.text) for entry in entries(data)[0]
                    for tag in entry.findall(M+"tags/"+M+"tag")}
        require(tags(old) <= tags(files), "Existing resource tag removed")


def archive(path):
    require(path.is_file() and not path.is_symlink(), f"Invalid source {path.name}")
    with ZipFile(path, metadata_encoding="utf-8") as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "Duplicate ZIP member")
        require(all(n and not n.startswith("/") and ".." not in n.split("/")
                    and "\\" not in n and ":" not in n for n in names), "Unsafe member")
        require(sum(i.file_size for i in z.infolist()) <= 512 * 1024**2, "Oversize bundle")
        require(z.read("mimetype") == MEDIA, "Invalid bundle type")
        return {name: z.read(name) for name in names}


def write(path, data):
    with ZipFile(path, "x") as z:
        for name in sorted(data, key=lambda n: (n != "mimetype", n)):
            z.writestr(ZipInfo(name), data[name],
                       compress_type=ZIP_STORED if name == "mimetype" else ZIP_DEFLATED)
    require(archive(path) == data, "Bundle verification failed")


def entries(files):
    xml = files[MANIFEST]
    require(len(xml) <= 4 * 1024**2 and b"<!DOCTYPE" not in xml.upper(), "Invalid manifest")
    doc = ET.fromstring(xml)
    require(doc.tag == M + "manifest", "Unknown manifest format")
    index = {item.attrib[PATH]: item for item in doc}
    require("/" in index, "No bundle root")
    require(set(index) - {"/"} <= files.keys(), "Missing dependency")
    return doc, index


def read_source(path, joining):
    files = archive(path)
    if LINKS in files:
        pool = archive(path.with_name(POOL))
        _, assets = entries(pool)
        entries(files)
        links = json.loads(files.pop(LINKS))
        files[MANIFEST] = files.pop(ORIGINAL)
        for key, sha in links.items():
            require(key in assets and key not in files and key.startswith(("brushes/", "patterns/"))
                    and digest(pool[key]) == sha, f"Shared asset missing or changed: {key}")
            files[key] = pool[key]
    else:
        require(not joining and ORIGINAL not in files, "Expected a managed preset bundle")
    entries(files)
    return files


def xml(doc):
    return ET.tostring(doc, encoding="utf-8", xml_declaration=True)


def build(dest, paths, joining):
    require(paths and not os.path.lexists(dest), "Choose a new output directory")
    names = {p.name.casefold() for p in paths}
    require(len(names) == len(paths) and POOL.casefold() not in names
            and all(p.suffix == ".bundle" for p in paths), "Duplicate or invalid input name")
    paths = sorted(paths, key=lambda p: p.name)
    # Keep conflicting basenames in their original packs, including case variants.
    variants = {}
    if not joining:
        for path in paths:
            files = read_source(path, False)
            _, index = entries(files)
            require(any(k.startswith("paintoppresets/") for k in index), "No presets")
            for key in index:
                if key.startswith(("brushes/", "patterns/")):
                    variants.setdefault(key.casefold(), set()).add((key, digest(files[key])))
    pool = {"mimetype": MEDIA, "meta.xml": META, "preview.png": PREVIEW}
    doc = ET.Element(M + "manifest", {M + "version": "1.2"})
    ET.SubElement(doc, M + "file-entry", {PATH: "/", M + "media-type": MEDIA.decode()})
    shared = {}
    count = 0
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        stage = Path(td)
        for path in paths:
            files = read_source(path, joining)
            manifest, index = entries(files)
            links = {}
            # Krita 4 can list one tip once per preset, with different tags.
            for entry in list(manifest):
                key = entry.attrib[PATH]
                if joining or not key.startswith(("brushes/", "patterns/")):
                    continue
                options = variants[key.casefold()]
                data = files[key] if key in files else pool[key]
                sha = digest(data)
                require((key, sha) in options, "Source changed during split")
                if len(options) != 1:
                    continue
                require(hashlib.md5(data, usedforsecurity=False).hexdigest()
                        == entry.get(M+"md5sum"), f"Bad original digest: {key}")
                if key not in shared:
                    shared[key] = entry
                    pool[key] = data
                    doc.append(entry)
                else:
                    require(pool[key] == data, "Asset collision")
                    for tag in entry.findall(M+"tags/"+M+"tag"):
                        tags = shared[key].find(M+"tags")
                        if tags is None:
                            tags = ET.SubElement(shared[key], M+"tags")
                        if tag.text not in {t.text for t in tags}:
                            tags.append(tag)
                manifest.remove(entry)
                files.pop(key, None)
                count += key not in links
                links[key] = sha
            if not joining:
                files[LINKS] = json.dumps(links, sort_keys=True).encode()
                files[ORIGINAL] = files[MANIFEST]
                files[MANIFEST] = xml(manifest)
            write(stage/path.name, files)
        if not joining:
            require(shared, "No shareable resources")
            pool[MANIFEST] = xml(doc)
            write(stage/POOL, pool)
            for path in paths:
                require(read_source(stage/path.name, True) == read_source(path, False),
                        f"Round trip failed: {path.name}")
        require(not os.path.lexists(dest), "Output exists")
        stage.rename(dest)
    print(f"{len(paths)} preset packs, {count} links, {len(shared)} shared assets")


def verify_library(folder):
    import sqlite3

    db = folder / "resourcecache.sqlite"
    require(db.is_file() and not db.is_symlink(), "Missing Krita resource index")
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = conn.execute("""
            SELECT t.name, r.filename FROM resources r
            JOIN resource_types t ON t.id = r.resource_type_id
            JOIN storages s ON s.id = r.storage_id
            WHERE s.location = '' AND r.status AND s.active
              AND t.name IN ('brushes', 'patterns', 'paintoppresets')
        """).fetchall()
        require(rows, "No active loose brush resources to verify")
        missing = sum(not (folder / kind / name).resolve().is_relative_to(folder.resolve())
                      or not (folder / kind / name).is_file() for kind, name in rows)
        require(not missing, f"Missing or external loose resources: {missing}")
        managed = rebuild_sources(folder, [])
        active = {name for name, in conn.execute("SELECT location FROM storages WHERE active")}
        require(POOL in active, "Shared library is missing from the active index")
        expected = {n for n in active if n.endswith(".bundle") and Path(n).name == n}
        require(expected <= {p.name for p in folder.glob("*.bundle") if p.is_file()},
                "An active bundle is missing from the resource folder")
        print(f"{len(rows)} loose files present, {len(managed)} managed packs verified")
    finally:
        conn.close()


def rebuild_sources(folder, replacements):
    require(folder.is_dir() and (folder / POOL).is_file(), "Missing shared library")
    managed = {}
    for path in folder.glob("*.bundle"):
        if path.name == POOL:
            continue
        require(not path.is_symlink(), "Unexpected symlink")
        with ZipFile(path, metadata_encoding="utf-8") as z:
            if LINKS in z.namelist() or ORIGINAL in z.namelist():
                read_source(path, True)
                managed[path.name] = path
    require(managed, "No managed packs")
    require(len({p.name for p in replacements}) == len(replacements), "Duplicate replacements")
    for path in replacements:
        require(path.name in managed, "Expected an exact managed filename")
        managed[path.name] = path
    return list(managed.values())


if __name__ == "__main__":
    mode, out, *inputs = sys.argv[1:]
    if mode == "check-web":
        check_web(json.loads(Path(out).read_text()))
        sys.exit(0)
    if mode == "verify" and not inputs:
        verify_library(Path(out))
        sys.exit(0)
    require(mode in ("split", "join", "rebuild"), "Expected split, join or rebuild")
    paths = list(map(Path, inputs))
    if mode == "rebuild":
        paths = rebuild_sources(paths[0], paths[1:])
    build(Path(out), paths, mode == "join")
