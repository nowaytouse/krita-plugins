"""Shelf transactions use synthetic resources and an isolated configuration."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

update = runpy.run_path("crates/processor/src/update.py")["update"]
scope = update.__globals__
manage = scope["manage"]
name = "timer_watch"


class Shelf(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(scope, running=lambda: False))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, HOME=str(self.home), APPDATA=str(self.home),
                        LOCALAPPDATA=str(self.home), KRITA_SHELF_VIEW="1")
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
        (self.folder/(name + ".desktop")).write_text("[Desktop Entry]\nX-KDE-Library=timer_watch\n")
        self.receipt = {"plugins": {name: {"version": "0.2.0", "files": scope["fingerprint"](self.plugin)}}}
        (self.state/"installed.json").write_text(json.dumps(self.receipt))

    def act(self, mode):
        update(self.root, [name], action=mode, rc=self.rc)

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
        def invoke(*args):
            return subprocess.check_output([exe.resolve(), *args], env=self.env, cwd=resources)
        def enabled():
            return next(item["enabled"] for item in json.loads(invoke("inventory"))["rows"] if item["name"] == name)
        self.assertTrue(enabled())
        if not json.loads(invoke("inventory"))["running"]:
            invoke("disable",name)
            self.assertFalse(enabled())
            invoke("enable",name)
            self.assertEqual(self.rc.read_bytes(), self.body)


if __name__ == "__main__":
    unittest.main()
