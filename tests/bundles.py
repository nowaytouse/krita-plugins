"""Smoke test the shipped CLI with synthetic, local-only resources."""
import hashlib
import json
import os
import runpy
from unittest.mock import patch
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
    update = runpy.run_path("crates/processor/src/update.py")["update"]
    scope = update.__globals__
    bundle = scope["bundles"]
    pins = {a.name: {"kind": "web", "url": "https://example.test", "member": "",
                    "download": "https://file.garden/sample", "sha256": scope["sha"](a),
                    "content": bundle["content_id"](read(a))}}
    (root/"brushes.json").write_text(json.dumps(pins))
    original = {path.name: path.read_bytes() for path in out.glob("*.bundle")}
    replacement = read(a)
    added = "brushes/extra.png"
    replacement[added] = b"another tip"
    doc = ET.fromstring(replacement[MANIFEST])
    ET.SubElement(doc, M+"file-entry", {M+"full-path": added,
                  M+"md5sum": hashlib.md5(replacement[added]).hexdigest()})
    replacement[MANIFEST] = ET.tostring(doc)
    source = root/"source.bundle"
    write(source, replacement)
    # A failed variant cannot move its siblings. The ZIP is fetched once.
    two = {p.name: dict(pins[a.name], member=p.name) for p in (a, b)}
    def fetch(args, **_):
        write(Path(args[args.index("-o") + 1]), {a.name: source.read_bytes()})
        return subprocess.CompletedProcess(args, 0)
    with patch("subprocess.run", side_effect=fetch) as curl:
        changed = []
        with patch("builtins.print") as warning:
            assert set(bundle["check_web"](two, changed)) == {a.name, b.name}
            assert "Keeping pins" in warning.call_args.args[0]
        assert not changed and curl.call_count == 1
        assert two[a.name]["sha256"] == pins[a.name]["sha256"]
        assert not bundle["check_web"]({a.name: two[a.name]}, changed)
        assert changed == [a.name]
    remote = {a.name: dict(pins[a.name], sha256=scope["sha"](source),
                           content=bundle["content_id"](replacement))}
    cwd = Path.cwd()
    try:
        os.chdir(root)
        with patch.dict(scope, authorization=lambda *_: None, prepare_plugins=lambda *_, install=False: [], running=lambda: False,
                        api=lambda *_: json.dumps(remote)), patch.dict(
                bundle, fetch_web=lambda _, dest, cache: dest.write_bytes(source.read_bytes())):
            record = root/"krita-plugin-maintenance"/"installed.json"
            with patch.dict(scope, running=lambda: True):
                try:
                    update(out, [])
                    raise AssertionError("Updated while open")
                except ValueError:
                    pass
            check = bundle["verify_library"]
            def fail_after_swap(folder):
                check(folder)
                if added in read(folder/POOL):
                    raise ValueError("synthetic post-install failure")
            with patch.dict(bundle, verify_library=fail_after_swap):
                try:
                    update(out, [])
                    raise AssertionError("Failed readback accepted")
                except ValueError as error:
                    assert "synthetic" in str(error), error
            assert not record.exists()
            assert original == {p.name: p.read_bytes() for p in out.glob("*.bundle")}
            update(out, [])
            assert read(out/POOL)[added] == replacement[added]
            assert bundle["read_source"](out/a.name, True) == replacement
            assert bundle["read_source"](out/b.name, True) == read(joined/b.name)
            before_inbox = (out/b.name).read_bytes()
            unchanged = (out/POOL).stat().st_ino
            update(out, [])
            assert unchanged == (out/POOL).stat().st_ino
            incoming = record.parent/"incoming"
            incoming.mkdir()
            write(incoming/b.name, {**read(joined/b.name), PRESET: b"wrong"})
            try:
                update(out, [])
                raise AssertionError("Changed existing preset accepted")
            except ValueError:
                pass
            assert bundle["read_source"](out/b.name, True) == read(joined/b.name)
            assert (out/b.name).read_bytes() == before_inbox
            more = {**read(joined/b.name), "meta.xml": b"<meta/>"}
            write(incoming/b.name, more)
            update(out, [])
            assert bundle["read_source"](out/b.name, True) == more
            assert bundle["read_source"](out/a.name, True) == replacement
            assert (incoming/b.name).exists()
    finally:
        os.chdir(cwd)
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
