"""Exercise patch replay and real atomic Git pushes against a disposable local remote."""
from contextlib import chdir
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


roll = runpy.run_path("scripts/rolling.py")["main"]
publish = runpy.run_path("scripts/publish.py")["publish"]
r, p = roll.__globals__, publish.__globals__
git = r["git"]


class Rolling(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(tmp))
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                                     GITHUB_OUTPUT=str(Path(tmp) / "output")))
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")

    def snapshot(self, text):
        Path("test.py").write_text(text)
        git("add", "test.py")
        return git("write-tree").decode().strip()

    def test_replay(self):
        base = self.snapshot("a\nb\nc\nd\n")
        self.snapshot("a\nfork\nc\nd\n")
        delta = git("diff", "--cached", base)
        tip = self.snapshot("a\nb\nc\nupstream\n")
        out = r["rebase"](Path.cwd(), base, tip, delta)
        git("apply", "--cached", "-", input=out)
        self.assertEqual(git("show", ":test.py"), b"a\nfork\nc\nupstream\n")
        conflict = self.snapshot("a\nother\nc\nd\n")
        with self.assertRaises(subprocess.CalledProcessError):
            r["rebase"](Path.cwd(), base, conflict, delta)
        self.assertEqual(git("write-tree").decode().strip(), conflict)

    def test_roll_and_resume(self):
        Path("Cargo.toml").write_text('[workspace.package]\nversion = "1.2.3"\n')
        Path("Cargo.lock").write_text('name = "krita-plugins"\nversion = "1.2.3"\n')
        Path("CHANGELOG.md").write_text("# Changelog\n")
        Path("plugins.json").write_text("{}\n")
        git("add", "Cargo.toml", "Cargo.lock", "CHANGELOG.md", "plugins.json")
        git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD").decode().strip()
        git("init", "--bare", "-q", ".git/upstream")
        git("remote", "add", "origin", str(Path(".git/upstream").resolve()))
        git("push", "-q", "origin", "main")
        os.environ["GITHUB_SHA"] = base

        def noop(changes):
            pass

        def lookup(endpoint):
            if endpoint.endswith("latest"):
                return {"tag_name": "v1.2.3"}
            return {"object": {"sha": os.environ["GITHUB_SHA"]}}

        with patch.dict(r, get=lookup, plugins=noop, extras=noop, brushes=noop):
            roll()
            self.assertFalse(Path("output").exists())
            with patch.dict(r, plugins=lambda changes: changes.append("sample")):
                roll()
            self.assertEqual(Path("output").read_text(), "tag=v1.2.4\n")
            git("clone", "-q", "--bare", ".", ".git/fixture")
            # Publish from a fresh checkout of the tested base.
            git("clone", "-q", ".git/fixture", "target/clean")
            diff = Path("target/promotion.diff").resolve()
            remote = Path(".git/upstream").resolve()
            with chdir("target/clean"):
                git("remote", "set-url", "origin", str(remote))
                p["promote"]("v1.2.4", diff)
                with self.assertRaises(ValueError):
                    p["promote"]("v1.2.4", diff)
                sha = git("rev-parse", "HEAD").decode().strip()
                for ref in ("refs/heads/main", "refs/tags/v1.2.4"):
                    self.assertEqual(git("ls-remote", "origin", ref).decode().split()[0], sha)
                os.environ["GITHUB_SHA"] = sha
                roll()
                retry = Path("target/promotion.diff")
                self.assertEqual(retry.read_bytes(), b"")
                p["promote"]("v1.2.4", retry)

    def test_sources(self):
        with self.assertRaises(ValueError):
            r["check_added"]([b"subprocess.run(cmd)"])
        with patch.dict(r, get=lambda _: {"status": "diverged"}):
            with self.assertRaises(ValueError):
                r["advance"]("owner/project", "a"*40, "b"*40)
        source = {"kind": "release", "repo": "owner/project", "tag": "0.5.1-beta",
                  "asset": 1, "sha256": "a"*64}
        path = Path("brushes.json")
        path.write_text(json.dumps({"ink.bundle": source}))
        new = {"tag_name": "0.5.1", "assets": [{"id": 2, "name": "ink.bundle",
                                               "digest": "sha256:" + "b"*64}]}
        checked = []
        with patch.dict(r, get=lambda _: new), patch.dict(
                r["u"], download=lambda *_: None, fetch_file=lambda *_: None, sha=lambda _: "c"*64,
                verify_brush=lambda *_: checked.append(True)):
            with self.assertRaises(ValueError):
                r["brushes"]([])
            self.assertEqual(json.loads(path.read_text())["ink.bundle"], source)
            r["u"]["sha"] = lambda _: "b"*64
            r["brushes"]([])
            self.assertEqual(checked, [True])
            self.assertEqual(json.loads(path.read_text())["ink.bundle"]["asset"], 2)
            new["assets"][0]["id"] = 3
            with self.assertRaises(ValueError):
                r["brushes"]([])

    def test_publication(self):
        files = {"asset.zip": "abc"}
        calls = []
        draft = {"name": "Krita Plugins v1.2.4", "tagName": "v1.2.4", "isDraft": True}
        assets = [{"name": "asset.zip", "digest": "sha256:wrong"}]

        def gh(*args):
            calls.append(args[2])
            if args[2] == "list":
                return json.dumps([draft])
            if args[2] == "view":
                return json.dumps({"assets": assets})

        with patch.dict(p, run=gh, verify=lambda _: files):
            with self.assertRaises(ValueError):
                publish(Path("."), "v1.2.4", False)
            self.assertNotIn("edit", calls)
            assets[0]["digest"] = "sha256:abc"
            publish(Path("."), "v1.2.4", False)
            self.assertEqual(calls[-1], "edit")
            draft["isDraft"] = False
            with self.assertRaises(ValueError):
                publish(Path("."), "v1.2.4", False)
            self.assertEqual(calls[-1], "list")


if __name__ == "__main__":
    unittest.main()
