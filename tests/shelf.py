"""Shelf transactions use synthetic resources and an isolated configuration."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

update = runpy.run_path("crates/processor/src/update.py")["update"]
scope = update.__globals__
manage = scope["manage"]
running = scope["running"]
authorization = scope["authorization"]
name = "timer_watch"


class Shelf(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(scope, running=lambda: False, authorization=lambda *_: None))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)
        self.env = dict(os.environ, HOME=str(self.home), APPDATA=str(self.home),
                        LOCALAPPDATA=str(self.home), XDG_DATA_HOME=str(self.home/"data"),
                        XDG_CONFIG_HOME=str(self.home/"config"), KRITA_SHELF_VIEW="1")
        with patch.dict(os.environ, self.env):
            self.root, self.rc = manage["paths"]()
        self.folder = self.root/"pykrita"
        self.state = self.root.parent/"krita-plugin-maintenance"
        self.state.mkdir(parents=True)
        self.rc.parent.mkdir(parents=True, exist_ok=True)
        self.body = b"[Other]\r\nenable_timer_watch=false\r\n[python]\r\nenable_timer_watch=true\r\n[Keep]\r\nx=1"
        self.rc.write_bytes(self.body)
        self.plugin = self.folder/name
        self.plugin.mkdir(parents=True)
        (self.plugin/"__init__.py").write_text("raise AssertionError('Do not execute')")
        (self.folder/(name + ".desktop")).write_text("[Desktop Entry]\nName=Fixture\nServiceTypes=Krita/PythonPlugin\nX-KDE-Library=timer_watch\n")
        self.receipt = {"plugins": {name: {"version": "0.2.0", "files": scope["fingerprint"](self.plugin)}}}
        (self.state/"installed.json").write_text(json.dumps(self.receipt))

    def act(self, mode):
        update(self.root, [name], action=mode, rc=self.rc)

    def test_unmanaged_never_requests_exit(self):
        wait = Mock(side_effect=AssertionError("would consume approval"))
        record = self.state/"installed.json"
        with patch.dict(scope, authorization=lambda *_: True), patch.dict(scope["host"], wait_for_exit=wait):
            for raw in (None, b"{}", b'{"plugins":{}}', json.dumps(self.receipt).encode()):
                record.unlink(missing_ok=True)
                if raw:
                    record.write_bytes(raw)
                if raw and b"files" in raw:
                    (self.plugin/"__init__.py").write_text("modified")
                for op in ("enable", "disable", "uninstall"):
                    with self.subTest(op=op, receipt=bool(raw)), self.assertRaises(ValueError):
                        self.act(op)
                    self.assertEqual(self.rc.read_bytes(), self.body)
            wait.assert_not_called()

    def test_changed_during_exit(self):
        def wait(*_):
            (self.plugin/"__init__.py").write_text("modified")
            return lambda: None
        with patch.dict(scope, authorization=lambda *_: True), patch.dict(scope["host"], wait_for_exit=wait):
            with self.assertRaisesRegex(ValueError, "unchanged managed"):
                self.act("disable")
        self.assertEqual(self.rc.read_bytes(), self.body)

    def test_consent_at_consumption(self):
        host = scope["host"]["wait_for_exit"].__globals__
        ticket = self.state/"shelf-once.json"
        observed = ticket, b"approval", {"created": 1000}
        clock = Mock()
        clock.time.return_value = 1179.8
        clock.monotonic.return_value = 20
        with patch.dict(host, time=clock, observe=lambda *_: observed,
                        stable=lambda *_: None, processes=set):
            def wait():
                return host["wait_for_exit"](self.root, self.rc, manage, observed)

            ticket.write_bytes(observed[1])
            clock.monotonic.side_effect = [20, 20, 20, 20.4]
            with self.assertRaisesRegex(ValueError, "expired"):
                wait()
            self.assertTrue(ticket.exists())
            clock.monotonic.side_effect = None
            clock.time.side_effect = [1179.8, 1179.8, 1179.8, 1180]
            with self.assertRaisesRegex(ValueError, "expired"):
                wait()
            self.assertTrue(ticket.exists())
            clock.time.side_effect = None
            ticket.unlink()
            with self.assertRaisesRegex(ValueError, "revoked"):
                wait()
            ticket.write_bytes(observed[1])
            with patch.object(Path, "unlink", side_effect=FileNotFoundError):
                with self.assertRaisesRegex(ValueError, "revoked"):
                    wait()
            recheck = wait()
            self.assertFalse(ticket.exists())
            clock.time.return_value = 1180
            with self.assertRaisesRegex(ValueError, "expired"):
                recheck()

    def test_windows_registration(self):
        host = scope["host"]["observe"].__globals__
        # Model the canonical path returned by the live process, even under 8.3 TEMP.
        base = self.home/"Program Files"
        install = base/"Krita (x64)"
        exe = install/"bin/krita.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        (install/"uninstall.exe").touch()
        record = dict(InstallLocation=str(install), DisplayVersion="6.0.5.0")
        data = dict(kind="native", root=str(self.root), rc=str(self.rc), binary=str(exe),
                    image=host["identity"](exe), directory=host["identity"](self.root)[:2])
        profile = dict(manage, paths=lambda:(self.root,self.rc))
        def verify():
            host["stable"](self.root,self.rc,data,profile)
        with patch.dict(os.environ, {"ProgramFiles":str(base)}, clear=True), patch.dict(
                host, WINDOWS=True, windows_installation=lambda:(base, record)):
            verify()
            for invalid in (dict(InstallLocation=str(self.home)), dict(DisplayVersion="5.3.5")):
                with patch.dict(record, invalid), self.assertRaisesRegex(ValueError, "installation"):
                    verify()
            with patch.dict(host, windows_installation=lambda:(self.home, record)), self.assertRaisesRegex(
                    ValueError, "installation"):
                verify()
            (install/"uninstall.exe").unlink()
            with self.assertRaisesRegex(ValueError, "installation"):
                verify()

    def test_settings(self):
        self.act("export")
        profile = self.state/"plugin-profile.json"
        self.assertEqual(json.loads(profile.read_bytes()), {name: True})
        self.act("disable")
        self.assertEqual(self.rc.read_bytes(), self.body.replace(b"=true", b"=false"))
        self.act("import")
        self.assertEqual(self.rc.read_bytes(), self.body)
        profile.write_text('{"../untrusted":true}')
        with self.assertRaises(ValueError):
            self.act("import")
        self.rc.write_bytes(b"[Other]\nx=1")
        self.act("enable")
        self.assertTrue(self.rc.read_bytes().endswith(b"[python]\nenable_timer_watch=true\n"))

    def test_repair(self):
        self.act("repair")
        self.assertNotIn(b"=true", self.rc.read_bytes())
        with self.assertRaises(ValueError):
            self.act("enable")
        self.rc.write_bytes(self.rc.read_bytes().replace(b"x=1", b"x=2"))
        self.act("resume")
        self.assertEqual(self.rc.read_bytes(), self.body.replace(b"x=1", b"x=2"))
        self.assertFalse((self.state/"repair.json").exists())

    def test_isolate(self):
        original = self.body.replace(b"[Keep]", b"enable_beta=true\r\nenable_zulu=true\r\n[Keep]")
        self.rc.write_bytes(original)
        for key in ("beta", "zulu"):
            (self.folder/key).mkdir()
            (self.folder/key/"__init__.py").touch()
            (self.folder/(key+".desktop")).write_text("[Desktop Entry]\nName=Fixture\nServiceTypes=Krita/PythonPlugin\nX-KDE-Library="+key+"\n")
        self.act("repair")
        with self.assertRaises(ValueError):
            self.act("reproduced")
        self.act("passed")
        self.assertIn(b"enable_beta=true", self.rc.read_bytes())
        self.act("passed")
        self.assertIn(b"enable_timer_watch=true", self.rc.read_bytes())
        self.act("reproduced")
        self.assertIn(name, scope["inventory"](self.root, [name], False, self.rc)["hint"])
        self.act("resume")
        self.assertEqual(self.rc.read_bytes(), original)

    def test_module_identity(self):
        for module, stem in (("alias", "other"), ("single", "single"), ("fourth", "fourth")):
            (self.folder/(stem+".desktop")).write_text(
                f"[Desktop Entry]\nName=Test\nServiceTypes=Krita/PythonPlugin\nX-KDE-Library={module}\n")
            if module == "alias":
                (self.folder/module).mkdir()
                (self.folder/module/"__init__.py").touch()
            else:
                (self.folder/(module+".py")).write_text("raise AssertionError")
        original = self.body.replace(b"[Keep]", b"enable_alias=true\nenable_single=true\nenable_fourth=true\n[Keep]")
        self.rc.write_bytes(original)
        rows = scope["inventory"](self.root, [name], False, self.rc)["rows"]
        self.assertEqual({r["name"] for r in rows if r["kind"] == "plugin" and r.get("enabled")},
                         {name, "alias", "single", "fourth"})
        self.act("repair")
        self.assertNotIn(b"=true", self.rc.read_bytes())
        self.act("passed")
        self.act("resume")
        self.assertEqual(self.rc.read_bytes(), original)

    def test_incomplete_scan_is_read_only(self):
        duplicate = self.folder/"another.desktop"
        duplicate.write_bytes(self.plugin.with_suffix(".desktop").read_bytes())
        for data in (duplicate.read_bytes(), b"[Desktop Entry]\nName=unknown"):
            duplicate.write_bytes(data)
            with self.assertRaises(ValueError):
                self.act("repair")
            self.assertEqual(self.rc.read_bytes(), self.body)
            self.assertFalse((self.state/"repair.json").exists())

    def test_windows_unknown_or_shared_target_is_read_only(self):
        with patch.dict(scope, WIN=True, authorization=authorization):
            for marker in (None, "6.0", "5.3"):
                if marker:
                    (self.root/("krita-"+marker)).touch()
                self.rc.write_bytes(b"[python]\nenable_timer_watch=false\n")
                report = scope["inventory"](self.root, [name], False, self.rc)
                self.assertIn("Windows read-only", report["write_blocker"])
                for action in ("enable", "disable", "repair", "restore", "import", None):
                    with self.assertRaisesRegex(ValueError, "Windows read-only"):
                        update(self.root, [name], rc=self.rc, action=action, install=action is None)
                self.assertFalse((self.state/"update.lock").exists())
                self.assertEqual(self.rc.read_bytes(), b"[python]\nenable_timer_watch=false\n")

    def test_windows_console_process(self):
        with patch.dict(scope, WIN=True), patch.dict(os.environ, SystemRoot=str(self.home)), \
                patch.object(subprocess, "run") as run:
            for image in (b"krita.com", b"KRITA.EXE", b"other.exe"):
                run.return_value.stdout = b'"' + image + b'","123","Console","1","1 K"'
                self.assertEqual(running(), image != b"other.exe")
            run.return_value.stdout = b""
            with self.assertRaises(ValueError):
                running()

    def test_public_shelf_downloads(self):
        from io import BytesIO
        from unittest.mock import MagicMock
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 200
        response.read.side_effect = [b"{}", b"asset", b""]
        with patch.dict(scope, build_opener=lambda handler: opener), patch.dict(os.environ, KRITA_SHELF_VIEW="1"):
            self.assertEqual(scope["api"]("repos/example/project/releases/latest"), b"{}")
            output = BytesIO()
            scope["api"]("repos/example/project/releases/assets/1", "application/octet-stream", output)
            self.assertEqual(output.getvalue(), b"asset")
            request = opener.open.call_args.args[0]
            self.assertEqual(request.get_header("Accept"), "application/octet-stream")
            self.assertIsNone(request.get_header("Authorization"))
            response.status = 206
            with self.assertRaises(ValueError):
                scope["api"]("repos/example/project/releases/latest")
            for dest in ("https://example.org/asset", "http://api.github.com/asset"):
                with self.assertRaises(ValueError):
                    scope["ReleaseRedirect"]().redirect_request(request, None, 302, "", {}, dest)

    @unittest.skipUnless(sys.platform == "linux", "native Linux diagnostic")
    def test_linux_candidates(self):
        def invoke(*args):
            return subprocess.run([sys.executable, "-I", "-B", "crates/processor/src/update.py", *args],
                                  env=self.env, capture_output=True)
        flatpak = self.home/".var/app/org.kde.krita"
        (flatpak/"data/krita").mkdir(parents=True)
        (flatpak/"config").mkdir()
        (flatpak/"config/kritarc").write_text("ResourceDirectory=elsewhere")
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        result = invoke("--diagnose")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["writable"])
        self.assertEqual(report["embedded_python"], "unknown")
        native, sandbox = report["candidates"]
        self.assertEqual(native["plugin_descriptors"], 1)
        self.assertIn("reason", sandbox)
        self.assertNotIn(str(self.home), result.stdout.decode())
        self.assertNotIn(name, result.stdout.decode())
        for mode in ("--install", "--enable", "--repair", "--online"):
            self.assertNotEqual(invoke(mode, name).returncode, 0)
        self.env.update(XDG_CONFIG_HOME="relative", XDG_DATA_HOME="")
        missing = json.loads(invoke("--diagnose").stdout)["candidates"][0]
        self.assertEqual(missing["resources"], "not found")
        self.assertFalse((self.home/".local").exists())
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()})

    def test_assets(self):
        import hashlib
        import sqlite3
        import zlib
        from zipfile import ZipFile
        assets = runpy.run_path("crates/processor/src/assets.py")
        text = b'preset\0\0' + zlib.compress(b'<Preset paintopid="ink"><param name="size">12</param>'
                                          b'<param name="hash"><![CDATA[a\x1cb]]></param></Preset>')
        data = b"\x89PNG\r\n\x1a\n" + len(text).to_bytes(4, "big") + b"zTXt" + text + bytes(4)
        truncated = data[:8] + (len(text)-1).to_bytes(4, "big") + b"zTXt" + text[:-1] + bytes(4)
        self.assertEqual(assets["parameters"](truncated), {})
        digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
        with ZipFile(self.root/"demo.bundle", "w") as bundle:
            bundle.writestr("paintoppresets/demo.kpp", data)
        db = sqlite3.connect(self.root/"resourcecache.sqlite")
        db.executescript("""
            CREATE TABLE tags AS SELECT 1 id, 'Inking' name, 1 active;
            CREATE TABLE resource_tags AS SELECT 1 resource_id, 1 tag_id, 1 active;
            CREATE TABLE storages AS SELECT 1 id,'demo.bundle' location,1 active;
            CREATE TABLE resource_types AS SELECT 1 id,'paintoppresets' name;
            CREATE TABLE resources(id, name, filename, md5sum, resource_type_id, storage_id, status, temporary, thumbnail);
        """)
        for i in (1,2,3):
            db.execute("INSERT INTO resources VALUES (?, 'Pen','demo.kpp',?,1,1,?,0,NULL)",
                       (i, digest if i < 3 else "old", int(i < 3)))
        db.commit()
        db.close()
        def browse(**kw):
            return assets["page"](self.root, dict(page=3, **kw), manage["plain"])
        self.assertEqual(browse()["total"], 1)
        self.assertEqual(browse(query="inkING pen")["rows"][0]["params"], {"引擎":"ink","size":"12"})
        self.assertEqual(browse(starred=True)["total"], 0)
        self.assertEqual(browse(starred=True, favorites=["paintoppresets/"+digest])["total"], 1)
        for pack, expected in [("../demo.bundle", digest), ("demo.bundle", "old")]:
            self.assertFalse(assets["preset_info"](self.root, pack, "demo.kpp", expected, manage["plain"]))

    def test_asset_discovery(self):
        import base64
        from contextlib import closing
        import sqlite3
        backend = "crates/processor/src/assets.py"
        page = runpy.run_path(backend)["page"]
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
                               "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        index = self.root/"resourcecache.sqlite"
        with closing(sqlite3.connect(index, isolation_level=None)) as db:
            db.executescript("""
                CREATE TABLE tags(id, name, active);
                INSERT INTO tags VALUES (1,'Ink',1),(2,'Inking',1),(3,'ink',1),(4,'Straße',1),
                    (5,'Hidden',0),(6,'  ',1),(7,NULL,1),(8,CAST(x'FF' AS TEXT),1),(9,'Twin',1);
                CREATE TABLE resource_tags(resource_id, tag_id, active);
                INSERT INTO resource_tags VALUES (1,1,1),(2,1,1),(2,3,1),(3,2,1),(2,4,1),
                    (1,5,1),(1,6,1),(1,7,1),(1,8,1),(1,4,0),(25,9,1);
                CREATE TABLE storages(id, location, active);
                INSERT INTO storages VALUES (1,'Packs/A.bundle',1),(2,'Z.bundle',1);
                CREATE TABLE resource_types(id,name);
                INSERT INTO resource_types VALUES (1,'paintoppresets'),(2,'brushes'),(3,'patterns');
                CREATE TABLE resources(id INTEGER PRIMARY KEY, name, filename, md5sum,
                    resource_type_id, storage_id, status, temporary, thumbnail);
                INSERT INTO resources VALUES (25,'Twin','copy.kpp','d1',1,2,1,0,NULL),
                    (26,'Bad',x'FF','bad',1,2,1,0,NULL),(27,'Bad','bad',x'FF',1,2,1,0,NULL);
            """)
            invalid = {1: "not a blob", 7: png[:24], 11: png + bytes(1 << 20), 24: png[:44] + b"?" + png[45:]}
            for i in range(1, 25):
                kind = 1 if i <= 6 else 2 if i <= 10 else 3
                db.execute("INSERT INTO resources VALUES (?,?,?,?,?,?,1,0,?)",
                           (i, f"Item {i:02}", f"{i}.kpp", f"d{i}", kind, 1 + i % 2, invalid.get(i, png)))
            for i in range(10, 20):
                db.execute("INSERT INTO tags VALUES (?,?,1)", (i, f"Paper {i}"))
                db.execute("INSERT INTO resource_tags VALUES (?,?,1)", (i, i))

        def browse(**kw):
            return page(self.root, {"page": 0, **kw}, manage["plain"])

        original = index.read_bytes()
        default = browse()
        self.assertEqual((default["total"], default["pages"], len(default["rows"])), (24, 2, 18))
        self.assertEqual(default, browse(sort="unknown"))
        self.assertEqual(default["tags"][0], "Ink")
        self.assertEqual(len(default["tags"]), 8)
        self.assertEqual([i for i, row in enumerate(default["rows"], 1) if not row["preview"]], [1, 7, 11])
        self.assertFalse(browse(query="24.kpp")["rows"][0]["preview"])
        self.assertEqual([r["pin"] for r in browse(sort="recent")["rows"][:3]], ["d1", "d24", "d23"])
        self.assertEqual([r["pin"] for r in browse(sort="source")["rows"][:3]], ["d2", "d4", "d6"])
        self.assertEqual(browse(tag="iNk")["total"], 2)
        self.assertCountEqual(browse(tag="iNk")["tags"], ["Ink", "Straße"])
        self.assertEqual(browse(tag="Twin")["rows"][0]["pin"], "d1")
        self.assertEqual(browse(source="a")["total"], 0)
        request = dict(sort="discover", tag="STRASSE", source="a.BUNDLE", page=88,
                       query="Item ink", kind="paintoppresets", starred=True, favorites=["paintoppresets/d2"])
        response = json.loads(subprocess.check_output([sys.executable, "-X", "utf8", "-I", "-B", backend],
                                                     input=json.dumps(request).encode(), env=self.env))
        self.assertEqual((response["page"], response["total"]), (0, 1))
        self.assertEqual(response["rows"][0]["pin"], "d2")
        self.assertCountEqual(response["tags"], ["Ink", "Straße"])
        self.assertEqual(browse(**dict(request, source="z.bundle"))["tags"], [])
        first = browse(sort="discover")
        self.assertEqual(first, browse(sort="discover"))
        lead = first["rows"][:5]
        self.assertEqual([r["kind"] for r in lead[::2]], ["paintoppresets"] * 3)
        self.assertEqual(len({r["kind"] for r in lead}), 3)
        self.assertEqual(len({r["source"] for r in lead[::2]}), 2)
        single_pack = browse(sort="discover", source="A.bundle")["rows"]
        self.assertEqual([row["kind"] for row in single_pack[:5]], [row["kind"] for row in lead])
        self.assertTrue(all(r["preview"] for r in first["rows"]))
        tail = browse(sort="discover", page=1)
        self.assertEqual(first["tags"], tail["tags"])
        self.assertCountEqual([r["pin"] for r in first["rows"] + tail["rows"]], [f"d{i}" for i in range(1, 25)])
        self.assertEqual(index.read_bytes(), original)

    def test_nested_bundle_parameters(self):
        from contextlib import closing
        import hashlib
        import sqlite3
        import struct
        import zlib
        from zipfile import ZipFile
        assets = runpy.run_path("crates/processor/src/assets.py")

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        def bundle(pack, preset):
            # A valid 1×1 RGBA PNG with the same compressed metadata format as a .kpp.
            data = (b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
                    + chunk(b"zTXt", b"preset\0\0" + zlib.compress(preset))
                    + chunk(b"IDAT", zlib.compress(bytes(5))) + chunk(b"IEND", b""))
            pack.parent.mkdir(parents=True, exist_ok=True)
            with ZipFile(pack, "w") as z:
                z.writestr("paintoppresets/demo.kpp", data)
            return hashlib.md5(data, usedforsecurity=False).hexdigest()

        first = "Art Packs/お気に入り/demo.bundle"
        second = "別の素材/demo.bundle"
        root_pack = "top.bundle"
        malformed = "Art Packs/broken.bundle"
        packs = [first, second, root_pack, malformed, "Art Packs/missing.bundle"]
        digests = [bundle(self.root/pack, f'<Preset paintopid="ink"><param name="size">{size}</param></Preset>'.encode())
                   for pack, size in zip(packs[:3], (37, 42, 5))]
        digests += [bundle(self.root/malformed, b"<Preset"), "missing"]
        db_path = self.root/"resourcecache.sqlite"
        with closing(sqlite3.connect(db_path)) as db:
            db.executescript("""
                CREATE TABLE tags AS SELECT 1 id, 'Inking' name, 1 active;
                CREATE TABLE resource_tags AS SELECT 1 resource_id, 1 tag_id, 1 active;
                CREATE TABLE storages(id, location, active);
                CREATE TABLE resource_types AS SELECT 1 id, 'paintoppresets' name;
                CREATE TABLE resources(id, name, filename, md5sum, resource_type_id, storage_id, status, temporary, thumbnail);
            """)
            for i, (pack, digest) in enumerate(zip(packs, digests), 1):
                db.execute("INSERT INTO storages VALUES (?, ?, 1)", (i, pack))
                db.execute("INSERT INTO resources VALUES (?, ?, 'demo.kpp', ?, 1, ?, 1, 0, NULL)",
                           (i, f"Pen {i}", digest, i))
            db.commit()

        original = {p: p.read_bytes() for p in [db_path] + [self.root/p for p in packs[:-1]]}
        browse = assets["page"](self.root, {"page": 0}, manage["plain"])
        self.assertEqual(browse["total"], 5)
        self.assertEqual([r["params"] for r in browse["rows"]],
                         [{"引擎": "ink", "size": str(n)} for n in (37, 42, 5)] + [{}, {}])
        self.assertEqual([r["pin"] for r in browse["rows"]], digests)
        for path, data in original.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertFalse((self.root/packs[-1]).exists())
        bad = "bad-encoding.bundle"
        bad_digest = bundle(self.root/bad, b'<?xml version="1.0" encoding="bogus"?><Preset/>')
        self.assertFalse(assets["preset_info"](self.root, bad, "demo.kpp", bad_digest, manage["plain"]))

        # Give traversal/absolute/symlink cases real matching bytes, so skipping
        # the path guard would make the test fail rather than return a missing file.
        other = self.root.parent/"outside"/"demo.bundle"
        other.parent.mkdir()
        for path in (self.root/"demo.bundle", self.root/".bundle", other):
            path.write_bytes((self.root/first).read_bytes())
        digest = digests[0]
        for pack in (".bundle", b"demo.bundle", "../outside/demo.bundle", "Art Packs/../demo.bundle",
                     str(self.root/"demo.bundle"),
                     "Art Packs//お気に入り/demo.bundle", "./demo.bundle", "Art Packs/.. /demo.bundle", "Art Packs/./お気に入り/demo.bundle",
                     "Art Packs\\お気に入り\\demo.bundle"):
            with self.subTest(pack=pack):
                self.assertEqual(assets["preset_info"](self.root, pack, "demo.kpp", digest, manage["plain"]), {})
        self.assertEqual(assets["preset_info"](self.root, first, "demo.kpp", "wrong", manage["plain"]), {})
        if sys.platform != "win32":
            (self.root/"linked").symlink_to(other.parent, target_is_directory=True)
            (self.root/"linked.bundle").symlink_to(other)
            for pack in ("linked/demo.bundle", "linked.bundle"):
                with self.subTest(pack=pack):
                    self.assertEqual(assets["preset_info"](self.root, pack, "demo.kpp", digest,
                                                          manage["plain"]), {})

    def test_trial_bridge(self):
        from unittest.mock import MagicMock
        fake = MagicMock()
        class Extension:
            def __init__(self, parent):
                self.parent = parent
        fake.Extension = Extension
        with patch.dict(sys.modules, {"krita": fake, "PyQt6.QtWidgets": MagicMock()}):
            with patch.dict(sys.modules, {"sqlite3": None}):
                bridge = runpy.run_path("trial/shelf_trial/__init__.py")
                self.assertTrue(callable(bridge["confirm_host"]))
                trial = bridge["trial"]
                with self.assertRaisesRegex(ValueError, "SQLite"):
                    trial(None, {})
        app, preset = MagicMock(), MagicMock()
        app.resources.return_value = {"Pen": preset}
        preset.filename.return_value = "pen.kpp"
        import sqlite3
        from contextlib import closing
        app.getAppDataLocation.return_value = str(self.root)
        request = dict(name="Pen", filename="pen.kpp", md5sum="brush12")
        with closing(sqlite3.connect(self.root/"resourcecache.sqlite", isolation_level=None)) as db:
            db.executescript("""
                CREATE TABLE resource_types AS SELECT 1 id,'paintoppresets' name;
                CREATE TABLE storages AS SELECT 1 id,1 active;
                CREATE TABLE resources(name,filename,md5sum,resource_type_id,storage_id,status,temporary);
                INSERT INTO resources VALUES ('Pen','pen.kpp','brush12',1,1,1,0),
                                             ('Pen','pen.kpp','brush42',1,1,1,0);
            """)
            with self.assertRaisesRegex(ValueError, "冲突"):
                trial(app, request)
            db.execute("DELETE FROM resources WHERE md5sum='brush12'")
            with self.assertRaisesRegex(ValueError, "变化"):
                trial(app, request)
            db.execute("UPDATE resources SET md5sum='brush12'")
            db.execute("INSERT INTO resources SELECT * FROM resources")
            with self.assertRaisesRegex(ValueError, "重新选择"):
                trial(app, dict(name="Pen", filename="pen.kpp"))
        with self.assertRaises(ValueError):
            trial(app, dict(request, filename="different.kpp"))
        app.createDocument.assert_not_called()
        view = app.activeWindow().addView.return_value
        view.currentBrushPreset.return_value = preset
        trial(app, request)
        app.activeWindow().addView.assert_called_once_with(app.createDocument.return_value)
        view.setCurrentBrushPreset.assert_called_once_with(preset)
        app.activeDocument.assert_not_called()

    def test_uninstall(self):
        original = scope["fingerprint"](self.plugin)
        self.act("uninstall")
        self.assertFalse(self.plugin.exists())
        self.assertFalse(self.plugin.with_suffix(".desktop").exists())
        self.assertEqual(scope["inventory"](self.root,[name],False,self.rc)["rows"][0]["status"], "removed")
        self.act("restore")
        self.assertEqual(scope["fingerprint"](self.plugin), original)
        self.assertNotIn(b"=true", self.rc.read_bytes())
        (self.plugin/"local").write_text("mine")
        with self.assertRaises(ValueError):
            self.act("uninstall")
        self.assertTrue((self.plugin/"local").is_file())

    def test_rollback(self):
        fingerprint = scope["fingerprint"]
        def fail(path):
            if path.parent == self.state/"removed":
                raise ValueError("injected")
            return fingerprint(path)
        with patch.dict(scope, fingerprint=fail), self.assertRaisesRegex(ValueError, "injected"):
            self.act("uninstall")
        self.assertEqual(self.rc.read_bytes(), self.body)
        self.assertEqual(fingerprint(self.plugin), self.receipt["plugins"][name]["files"])

    def test_protections(self):
        with patch.dict(scope, running=lambda: True), self.assertRaises(ValueError):
            self.act("uninstall")
        self.assertEqual(self.rc.read_bytes(), self.body)
        self.rc.write_bytes(b"ResourceDirectory=elsewhere\n")
        with self.assertRaises(ValueError):
            self.act("enable")
        self.assertEqual(scope["version_parts"]("0.2.0"), [0,2,0])
        with self.assertRaises(ValueError):
            scope["version_parts"]("0.2.0-beta")

    @unittest.skipUnless(sys.platform in ("darwin","win32"), "packaged desktop backend")
    def test_packaged_backend(self):
        if sys.platform == "darwin":
            resources = Path("target/Krita Shelf.app/Contents/Resources")
            exe = resources.parent/"MacOS/krita-plugins"
        else:
            resources = Path("target/Krita Shelf/Resources")
            exe = resources.parent/"krita-plugins.exe"
        self.assertTrue((resources/"crates/processor/src/assets.py").is_file())
        from zipfile import ZipFile
        with ZipFile(exe.parent.parent.parent.parent/"Shelf-Trial.zip" if sys.platform == "darwin"
                     else exe.parent/"Shelf-Trial.zip") as bundle:
            self.assertEqual(sorted(bundle.namelist()),
                             ["shelf_trial.desktop", "shelf_trial/", "shelf_trial/__init__.py"])
        def invoke(*args):
            return subprocess.check_output([exe.resolve(), *args], env=self.env, cwd=resources)
        def enabled():
            return next(item["enabled"] for item in json.loads(invoke("inventory"))["rows"] if item["name"] == name)
        self.assertTrue(enabled())
        if sys.platform == "win32":
            self.rc.write_bytes(b"[python]\nenable_timer_watch=false\n")
            for marker in (None, "6.0", "5.3"):
                if marker:
                    (self.root/("krita-"+marker)).touch()
                self.assertFalse(enabled())
                result = subprocess.run([exe.resolve(), "enable", name], env=self.env,
                                        cwd=self.home, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"Windows read-only", result.stderr)
                self.assertFalse(enabled())
            self.assertFalse((self.state/"update.lock").exists())
        elif not json.loads(invoke("inventory"))["running"]:
            invoke("disable",name)
            self.assertFalse(enabled())
            invoke("enable",name)
            self.assertEqual(self.rc.read_bytes(), self.body)

    def test_install_brush(self):
        import hashlib
        from zipfile import ZipFile
        bundle = scope["bundles"]
        pack = "Ink demo.bundle"
        dest, source = self.root/pack, self.home/pack
        record, catalog = self.state/"installed.json", self.home/"brushes.json"
        original = record.read_bytes()
        key = "paintoppresets/ink.kpp"
        md5 = hashlib.md5(b"ink", usedforsecurity=False).hexdigest()
        manifest = (f'<m:manifest xmlns:m="{bundle["NS"]}"><m:file-entry m:full-path="/"/>'
                    f'<m:file-entry m:full-path="{key}" m:md5sum="{md5}"/></m:manifest>')
        files = {"mimetype": bundle["MEDIA"], key: b"ink", bundle["MANIFEST"]: manifest.encode()}
        bundle["write"](source, files)
        item = dict(kind="web", sha256=scope["sha"](source), content=bundle["content_id"](files),
                    download="https://file.garden/demo", member="")
        self.enterContext(patch.dict(scope, BRUSH_CATALOG=catalog, api=self.fail,
                                     prepare_plugins=self.fail, remote_brushes=self.fail))
        self.enterContext(patch.dict(bundle, fetch_web=lambda _, path, cache: path.write_bytes(source.read_bytes())))

        def install(target=pack, **changes):
            catalog.write_text(json.dumps({pack: {**item, **changes}}))
            update(self.root, [], brush=target)

        with patch.dict(scope, SOURCE_ONLY={item["sha256"]}), self.assertRaisesRegex(ValueError, "Incomplete standalone"):
            install()
        self.assertFalse(dest.exists())
        with patch.dict(os.environ, self.env):
            rows = scope["inventory"](self.root, [], False)["rows"]
            pins = json.loads(Path("brushes.json").read_bytes())
            for row in rows:
                if row["name"] in pins:
                    blocked = pins[row["name"]].get("sha256") in scope["SOURCE_ONLY"]
                    self.assertEqual(row["status"], "source_only" if blocked else "absent")
        for target in ("../"+pack, "unknown.bundle", "https://example.test/ink.bundle"):
            with self.assertRaises(ValueError):
                install(target)
        for changes in [dict(kind="manual"), dict(kind="shipped"), dict(sha256="0"*64), dict(content="0"*64)]:
            with self.assertRaises(ValueError):
                install(**changes)
        with patch.dict(scope, running=lambda: True), self.assertRaises(ValueError):
            install()
        repair = self.state/"repair.json"
        repair.touch()
        with self.assertRaisesRegex(ValueError, "repair"):
            install()
        repair.unlink()
        nested = self.root/"packs"/"other.BUNDLE"
        nested.parent.mkdir()
        with ZipFile(nested, "w") as z:
            z.writestr("paintoppresets/old/INK.kpp", b"local")
        with self.assertRaisesRegex(ValueError, "collides"):
            install()
        nested.unlink()
        loose = self.root/"paintoppresets"/"old"/"INK.kpp"
        loose.parent.mkdir(parents=True)
        loose.write_bytes(b"local")
        with self.assertRaisesRegex(ValueError, "loose"):
            install()
        self.assertEqual(loose.read_bytes(), b"local")
        loose.unlink()
        sha = scope["sha"]
        with patch.dict(scope, sha=lambda p: "bad" if p == dest else sha(p)), self.assertRaisesRegex(ValueError, "readback"):
            install()
        self.assertFalse(dest.exists())
        self.assertEqual(record.read_bytes(), original)
        link = os.link
        def race(src, target):
            target.write_bytes(b"concurrent")
            link(src, target)
        with patch("os.link", side_effect=race), self.assertRaises(FileExistsError):
            install()
        self.assertEqual(dest.read_bytes(), b"concurrent")
        self.assertEqual(record.read_bytes(), original)
        dest.unlink()
        if sys.platform != "win32":
            dest.symlink_to(self.home/"missing")
            with self.assertRaisesRegex(ValueError, "already exists"):
                install()
            dest.unlink()
        install()
        self.assertEqual(dest.read_bytes(), source.read_bytes())
        receipt = json.loads(record.read_bytes())
        self.assertEqual(receipt["brushes"], {pack: item["sha256"]})
        self.assertEqual(receipt["plugins"], self.receipt["plugins"])
        with self.assertRaisesRegex(ValueError, "already exists"):
            install()
        self.assertEqual(self.rc.read_bytes(), self.body)
        dest.unlink()
        record.unlink()
        endpoints = []
        def fetch(endpoint, path):
            endpoints.append(endpoint)
            path.write_bytes(source.read_bytes())
        with patch.dict(scope, fetch_file=fetch):
            install(kind="head", repo="artist/ink", revision="a"*40)
            dest.unlink()
            install(kind="release", repo="artist/ink", asset=12)
        self.assertEqual(endpoints, ["https://raw.githubusercontent.com/artist/ink/"+"a"*40+"/Ink%20demo.bundle",
                                     "repos/artist/ink/releases/assets/12"])
        if scope["WIN"]:
            self.assertEqual(json.loads(record.read_bytes()), dict(version="0.0.0", plugins={}, incoming={},
                                                                   brushes={pack: item["sha256"]}))

    def test_asset_discovery(self):
        import base64
        from contextlib import closing
        import sqlite3
        backend = "crates/processor/src/assets.py"
        page = runpy.run_path(backend)["page"]
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
                               "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        index = self.root/"resourcecache.sqlite"
        with closing(sqlite3.connect(index, isolation_level=None)) as db:
            db.executescript("""
                CREATE TABLE tags(id, name, active);
                INSERT INTO tags VALUES (1,'Ink',1),(2,'Inking',1),(3,'ink',1),(4,'Straße',1),
                    (5,'Hidden',0),(6,'  ',1),(7,NULL,1),(8,CAST(x'FF' AS TEXT),1),(9,'Twin',1);
                CREATE TABLE resource_tags(resource_id, tag_id, active);
                INSERT INTO resource_tags VALUES (1,1,1),(2,1,1),(2,3,1),(3,2,1),(2,4,1),
                    (1,5,1),(1,6,1),(1,7,1),(1,8,1),(1,4,0),(25,9,1);
                CREATE TABLE storages(id, location, active);
                INSERT INTO storages VALUES (1,'Packs/A.bundle',1),(2,'Z.bundle',1);
                CREATE TABLE resource_types(id,name);
                INSERT INTO resource_types VALUES (1,'paintoppresets'),(2,'brushes'),(3,'patterns');
                CREATE TABLE resources(id INTEGER PRIMARY KEY, name, filename, md5sum,
                    resource_type_id, storage_id, status, temporary, thumbnail);
                INSERT INTO resources VALUES (25,'Twin','copy.kpp','d1',1,2,1,0,NULL),
                    (26,'Bad',x'FF','bad',1,2,1,0,NULL),(27,'Bad','bad',x'FF',1,2,1,0,NULL);
            """)
            invalid = {1: "not a blob", 7: png[:24], 11: png + bytes(1 << 20), 24: png[:44] + b"?" + png[45:]}
            for i in range(1, 25):
                kind = 1 if i <= 6 else 2 if i <= 10 else 3
                db.execute("INSERT INTO resources VALUES (?,?,?,?,?,?,1,0,?)",
                           (i, f"Item {i:02}", f"{i}.kpp", f"d{i}", kind, 1 + i % 2, invalid.get(i, png)))
            for i in range(10, 20):
                db.execute("INSERT INTO tags VALUES (?,?,1)", (i, f"Paper {i}"))
                db.execute("INSERT INTO resource_tags VALUES (?,?,1)", (i, i))

        def browse(**kw):
            return page(self.root, {"page": 0, **kw}, manage["plain"])

        original = index.read_bytes()
        default = browse()
        self.assertEqual((default["total"], default["pages"], len(default["rows"])), (24, 2, 18))
        self.assertEqual(default, browse(sort="unknown"))
        self.assertEqual(default["tags"][0], "Ink")
        self.assertEqual(len(default["tags"]), 8)
        self.assertEqual([i for i, row in enumerate(default["rows"], 1) if not row["preview"]], [1, 7, 11])
        self.assertFalse(browse(query="24.kpp")["rows"][0]["preview"])
        self.assertEqual([r["pin"] for r in browse(sort="recent")["rows"][:3]], ["d1", "d24", "d23"])
        self.assertEqual([r["pin"] for r in browse(sort="source")["rows"][:3]], ["d2", "d4", "d6"])
        self.assertEqual(browse(tag="iNk")["total"], 2)
        self.assertCountEqual(browse(tag="iNk")["tags"], ["Ink", "Straße"])
        self.assertEqual(browse(tag="Twin")["rows"][0]["pin"], "d1")
        self.assertEqual(browse(source="a")["total"], 0)
        request = dict(sort="discover", tag="STRASSE", source="a.BUNDLE", page=88,
                       query="Item ink", kind="paintoppresets", starred=True, favorites=["paintoppresets/d2"])
        response = json.loads(subprocess.check_output([sys.executable, "-X", "utf8", "-I", "-B", backend],
                                                     input=json.dumps(request).encode(), env=self.env))
        self.assertEqual((response["page"], response["total"]), (0, 1))
        self.assertEqual(response["rows"][0]["pin"], "d2")
        self.assertCountEqual(response["tags"], ["Ink", "Straße"])
        self.assertEqual(browse(**dict(request, source="z.bundle"))["tags"], [])
        first = browse(sort="discover")
        self.assertEqual(first, browse(sort="discover"))
        lead = first["rows"][:5]
        self.assertEqual([r["kind"] for r in lead[::2]], ["paintoppresets"] * 3)
        self.assertEqual(len({r["kind"] for r in lead}), 3)
        self.assertEqual(len({r["source"] for r in lead[::2]}), 2)
        single_pack = browse(sort="discover", source="A.bundle")["rows"]
        self.assertEqual([row["kind"] for row in single_pack[:5]], [row["kind"] for row in lead])
        self.assertTrue(all(r["preview"] for r in first["rows"]))
        tail = browse(sort="discover", page=1)
        self.assertEqual(first["tags"], tail["tags"])
        self.assertCountEqual([r["pin"] for r in first["rows"] + tail["rows"]], [f"d{i}" for i in range(1, 25)])
        self.assertEqual(index.read_bytes(), original)



if __name__ == "__main__":
    unittest.main()
