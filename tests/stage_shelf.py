"""Exercise packaging with synthetic Cargo messages, without compiling or running binaries."""
import json
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

stage = runpy.run_path("scripts/stage-shelf.py")["stage"]
HOST = "aarch64-apple-darwin"


class Stage(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.files = ["plugins.json", "brushes.json", "extras.json", "LICENSE", "patches/trial.patch"]
        self.files += ["crates/processor/src/" + name for name in ("host.py", "update.py", "assets.py", "management.py", "bundles.py")]
        self.trial = ["shelf_trial.desktop", "shelf_trial/__init__.py"]
        for name in self.files + ["trial/" + n for n in self.trial]:
            path = Path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        self.messages = []
        self.enterContext(patch("subprocess.check_output", self.cargo))

    def cargo(self, args, **kwargs):
        if args == ["cargo", "-vV"]:
            return "host: " + HOST
        self.assertEqual(args[args.index("--target-dir") + 1], "target")
        self.assertIn("--locked", args)
        self.assertIn("--message-format=json-render-diagnostics", args)
        return b"\n".join(json.dumps(m).encode() for m in self.messages)

    def outputs(self, triple, suffix=""):
        for name in ("krita-plugins", "krita-shelf"):
            stale = Path("target/debug") / (name + suffix)
            stale.parent.mkdir(parents=True, exist_ok=True)
            stale.write_bytes(b"stale")
            binary = Path.cwd() / "target" / triple / "debug" / (name + suffix)
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.write_text(name)
            binary.chmod(0o755)
            self.messages.append({
                "reason": "compiler-artifact", "target": {"name": name, "kind": ["bin"]},
                "executable": str(binary), "fresh": True,
                "manifest_path": str(Path.cwd() / "crates/processor/Cargo.toml"),
            })
        self.messages.append({"reason": "build-finished", "success": True})

    def test_windows_archive_contains_only_this_build(self):
        self.outputs("", ".exe")
        stage(True)
        output = Path("target/Krita-Shelf-Windows.zip")
        original = output.read_bytes()
        root = Path("target/Krita Shelf")
        (root/"unrelated.txt").write_text("exclude")
        for name in self.files:
            os.utime(name, (1700000000, 1700000000))
        stage(True)
        self.assertEqual(original, output.read_bytes())
        expected = {"krita-plugins.exe", "krita-shelf.exe", "Shelf-Trial.zip"}
        expected.update("Resources/"+name for name in self.files)
        with ZipFile(output) as package:
            self.assertEqual(sorted(package.namelist()), sorted("Krita Shelf/"+n for n in expected))
            for n in expected:
                self.assertEqual(package.read("Krita Shelf/"+n), (root/n).read_bytes())
        replace = Path.replace
        def locked(src, dest):
            if dest == output:
                raise PermissionError("held ZIP")
            return replace(src, dest)
        Path(self.messages[0]["executable"]).write_bytes(b"new cli")
        with patch.object(Path, "replace", locked), self.assertRaisesRegex(PermissionError, "held ZIP"):
            stage(True)
        self.assertEqual(original, output.read_bytes())
        self.assertEqual((root/"krita-plugins.exe").read_text(), "krita-plugins")

    def test_stage_current_native_build(self):
        for windows, suffix, triple in ((False, "", HOST), (True, ".exe", "")):
            with self.subTest(windows=windows):
                self.messages.clear()
                self.outputs(triple, suffix)
                stage(windows)
                root = Path("target/Krita Shelf" if windows else "target/Krita Shelf.app/Contents")
                for name in ("krita-plugins", "krita-shelf"):
                    binary = (root if windows else root / "MacOS") / (name + suffix)
                    self.assertEqual(binary.read_text(), name)
                for name in self.files:
                    self.assertEqual((root / "Resources" / name).read_text(), name)
                with ZipFile((root if windows else Path("target")) / "Shelf-Trial.zip") as package:
                    self.assertCountEqual(package.namelist(), ["shelf_trial/", *self.trial])
                    for name in self.trial:
                        self.assertEqual(package.read(name), ("trial/" + name).encode())

    def test_trial_survives_epoch_mtime_and_is_reproducible(self):
        self.outputs(HOST)
        trial = Path("target/Shelf-Trial.zip")
        stage(False)
        original = trial.read_bytes()
        for name in self.trial:
            os.utime(Path("trial") / name, (0, 0))
        stage(False)
        self.assertEqual(trial.read_bytes(), original)
        with ZipFile(trial) as package:
            self.assertIsNone(package.testzip())
            self.assertTrue(package.getinfo("shelf_trial/").is_dir())
            for entry in package.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(entry.create_system, 3)
                self.assertEqual(entry.external_attr >> 16, 0o40755 if entry.is_dir() else 0o100644)
            for name in self.trial:
                self.assertEqual(package.read(name), (Path("trial") / name).read_bytes())

    def test_late_replace_failure_restores_the_previous_set_and_allows_retry(self):
        self.outputs("", ".exe")
        stage(True)
        app = Path("target/Krita Shelf")
        (app / "unmanaged").write_bytes(b"untouched")

        def snapshot():
            return {p: p.read_bytes() for p in app.rglob("*") if p.is_file()}

        before = snapshot()
        Path(self.messages[0]["executable"]).write_bytes(b"replacement")
        Path("patches/new.patch").write_bytes(b"new")
        Path("plugins.json").write_bytes(b"changed")
        replace = Path.replace

        def held_trial(source, dest):
            if dest == app / "Shelf-Trial.zip":
                raise PermissionError("locked archive")
            return replace(source, dest)

        with patch.object(Path, "replace", held_trial), self.assertRaisesRegex(PermissionError, "locked archive"):
            stage(True)
        self.assertEqual(snapshot(), before)
        self.assertFalse(list(Path("target").glob(".shelf-*")))
        stage(True)
        self.assertEqual((app / "krita-plugins.exe").read_bytes(), b"replacement")
        self.assertEqual((app / "Resources/patches/new.patch").read_bytes(), b"new")

    def test_rollback_keeps_backups_if_a_different_writer_replaced_the_file(self):
        self.outputs("", ".exe")
        stage(True)
        app = Path("target/Krita Shelf")
        first = app / "krita-plugins.exe"
        Path(self.messages[0]["executable"]).write_bytes(b"update")
        replace = Path.replace

        def concurrent_writer(source, dest):
            if dest == app / "krita-shelf.exe":
                other = Path("other")
                other.write_bytes(b"concurrent")
                replace(other, first)
                raise PermissionError("locked executable")
            return replace(source, dest)

        with patch.object(Path, "replace", concurrent_writer), self.assertRaises(PermissionError) as result:
            stage(True)
        self.assertEqual(first.read_bytes(), b"concurrent")
        backup, = Path("target").glob(".shelf-rollback-*")
        self.assertEqual((backup / first.relative_to("target")).read_bytes(), b"krita-plugins")
        self.assertIn(str(backup), result.exception.__notes__[0])

    def test_reject_cross_or_uncertain_outputs_before_packaging(self):
        for defect in ("cross", "missing", "duplicate", "foreign", "mismatch", "empty", "failed", "interrupted"):
            with self.subTest(defect=defect):
                self.messages.clear()
                self.outputs("x86_64-pc-windows-msvc" if defect == "cross" else "")
                if defect == "missing":
                    self.messages.pop(1)
                elif defect == "duplicate":
                    self.messages.insert(1, self.messages[0])
                elif defect == "foreign":
                    self.messages[1]["manifest_path"] = str(Path.cwd() / "Cargo.toml")
                elif defect == "mismatch":
                    self.messages[1]["executable"] = self.messages[0]["executable"]
                elif defect == "empty":
                    Path(self.messages[1]["executable"]).write_bytes(b"")
                elif defect == "failed":
                    self.messages[-1]["success"] = False
                elif defect == "interrupted":
                    self.messages.pop()
                with self.assertRaises(SystemExit):
                    stage(False)
                self.assertFalse(Path("target/Krita Shelf.app").exists())

    def test_reject_linked_resource_before_replacing_executables(self):
        self.outputs("", ".exe")
        app = Path("target/Krita Shelf")
        app.mkdir()
        old = app / "krita-plugins.exe"
        old.write_bytes(b"old")
        sentinel = Path("outside")
        sentinel.write_bytes(b"untouched")
        resource = app / "Resources" / "plugins.json"
        resource.parent.mkdir()
        os.link(sentinel, resource)
        with self.assertRaises(SystemExit):
            stage(True)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(sentinel.read_bytes(), b"untouched")

    @unittest.skipUnless(os.name == "posix", "POSIX symlink")
    def test_reject_redirected_app_directory(self):
        self.outputs("")
        outside = Path("outside")
        outside.mkdir()
        Path("target/Krita Shelf.app").symlink_to(outside.resolve(), target_is_directory=True)
        with self.assertRaises(SystemExit):
            stage(False)
        self.assertFalse(list(outside.iterdir()))

    def test_pack_failure_preserves_previous_app_and_archive(self):
        self.outputs("", ".exe")
        stage(True)
        app = Path("target/Krita Shelf")
        archive = app / "Shelf-Trial.zip"
        before = archive.read_bytes()
        Path(self.messages[0]["executable"]).write_text("replacement")
        with (
            patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "pack-trial")),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            stage(True)
        with patch("subprocess.run"), self.assertRaises(FileNotFoundError):
            stage(True)
        self.assertEqual((app / "krita-plugins.exe").read_text(), "krita-plugins")
        self.assertEqual(archive.read_bytes(), before)

    def test_copy_failure_leaves_the_previous_app_intact(self):
        self.outputs("")
        stage(False)
        changed = Path(self.messages[0]["executable"])
        changed.write_text("replacement")
        original = shutil.copy2

        def interrupted(source, dest):
            if source.name == "assets.py":
                dest.write_bytes(b"partial")
                raise OSError("interrupted")
            return original(source, dest)

        with patch("shutil.copy2", interrupted), self.assertRaisesRegex(OSError, "interrupted"):
            stage(False)
        app = Path("target/Krita Shelf.app/Contents")
        self.assertEqual((app / "MacOS/krita-plugins").read_text(), "krita-plugins")
        self.assertEqual((app / "Resources" / self.files[2]).read_text(), self.files[2])
        assets = "crates/processor/src/assets.py"
        self.assertEqual((app / "Resources" / assets).read_text(), assets)
        self.assertFalse(list(Path("target").glob(".shelf-*")))

    @unittest.skipUnless(os.name == "posix", "POSIX execute bit")
    def test_reject_permission_drift(self):
        self.outputs("")
        Path(self.messages[0]["executable"]).chmod(0o644)
        with self.assertRaises(SystemExit):
            stage(False)
        self.assertFalse(Path("target/Krita Shelf.app").exists())


if __name__ == "__main__":
    unittest.main()
