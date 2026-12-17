"""Smoke test the shipped CLI with synthetic, local-only resources."""
import hashlib
import json
import sqlite3
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile
import xml.etree.ElementTree as ET

M = "{urn:oasis:names:tc:opendocument:xmlns:manifest:1.0}"
MANIFEST = "META-INF/manifest.xml"
POOL = "Krita_Shared.bundle"
TIP = "brushes/笔尖.gbr"
PRESET = "paintoppresets/ink.kpp"
CLI = Path("target/debug/krita-plugins").resolve()


def pack(path, tip, preset):
    data = {"mimetype": b"application/x-krita-resourcebundle", TIP: tip,
            PRESET: preset, "patterns/p.png": b"paper"}
    doc = ET.Element(M + "manifest")
    ET.SubElement(doc, M + "file-entry", {M + "full-path": "/"})
    for name in (TIP, PRESET, "patterns/p.png", "patterns/p.png"):
        entry = ET.SubElement(doc, M + "file-entry", {
            M + "full-path": name, M + "md5sum": hashlib.md5(data[name]).hexdigest()})
        ET.SubElement(ET.SubElement(entry, M + "tags"), M + "tag").text = path.stem
    data[MANIFEST] = ET.tostring(doc, encoding="utf-8")
    write(path, data)


def write(path, files):
    with ZipFile(path, "w") as z:
        for name, value in files.items():
            z.writestr(name, value)


def read(path):
    with ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def run(*args, fail=False):
    p = subprocess.run([CLI, "brushes", *args], capture_output=True, text=True)
    assert (p.returncode != 0) == fail, (args, p.stdout, p.stderr)


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    a, b = root/"a.bundle", root/"b.bundle"
    pack(a, b"hard", b"first")
    pack(b, b"soft", b"second")
    out, joined, new = root/"split", root/"joined", root/"new"
    run("split", out, b, a)
    pool = read(out/POOL)
    assert TIP not in pool
    assert {e.text for e in ET.fromstring(pool[MANIFEST]).iter(M+"tag")} == {"a", "b"}
    for source in (a, b):
        files = read(out/source.name)
        assert files[TIP] == read(source)[TIP] and files[PRESET] == read(source)[PRESET]
        assert list(json.loads(files["META-INF/shared.json"])) == ["patterns/p.png"]
    run("join", joined, out/a.name, out/b.name)
    assert all(read(joined/p.name) == read(p) for p in (a, b))
    run("rebuild", new, out)
    assert all(read(new/p.name) == read(p) for p in out.iterdir())
    run("split", out, a, fail=True)
    pack(b, b"hard", b"new preset")
    run("rebuild", root/"changed", out, b)
    assert read(root/"changed"/POOL)[TIP] == b"hard"
    assert read(root/"changed"/b.name)[PRESET] == b"new preset"
    db = sqlite3.connect(out/"resourcecache.sqlite")
    db.executescript("""
        CREATE TABLE storages (id, location, active);
        INSERT INTO storages VALUES (1, '', 1), (2, 'Krita_Shared.bundle', 1), (3, 'a.bundle', 1);
        CREATE TABLE resource_types (id, name);
        INSERT INTO resource_types VALUES (1, 'brushes');
        CREATE TABLE resources (resource_type_id, storage_id, status, filename);
        INSERT INTO resources VALUES (1, 1, 1, 'loose.gbr');
    """)
    db.close()
    run("verify", out, fail=True)
    (out/"brushes").mkdir()
    (out/"brushes"/"loose.gbr").write_bytes(b"tip")
    run("verify", out)
    (out/a.name).rename(root/"missing")
    run("verify", out, fail=True)
    (root/"missing").rename(out/a.name)
    bad = root/"bad"
    write(out/POOL, {**pool, "patterns/p.png": b"changed"})
    run("verify", out, fail=True)
    run("rebuild", bad, out, fail=True)
    (out/POOL).unlink()
    run("join", bad, out/a.name, fail=True)
    write(a, {**read(a), "../escape": b""})
    run("split", bad, a, fail=True)
    assert not bad.exists() and not (root/"escape").exists()
print("Bundle tests passed")
