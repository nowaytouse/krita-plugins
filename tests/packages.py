"""Check releases against Krita's ZIP layout without executing plugin code."""
import argparse
import builtins
import hashlib
import json
import runpy
import subprocess
import sys
from configparser import ConfigParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

def verify(path, module, commit, fork, importer):
    with ZipFile(path) as archive:
        paths = archive.namelist()
        assert len(set(paths)) == len(paths)
        assert f"{module}/" in paths and f"{module}/__init__.py" in paths
        assert "LICENSE" in paths and commit in archive.read("ORIGIN.txt").decode()
        license_text = archive.read("LICENSE")
        if module == "brush_variants":
            assert b"Licensed under the MIT License." in license_text
        else:
            assert b"GNU GENERAL PUBLIC LICENSE" in license_text and b"Version 3" in license_text
        if module == "ai_diffusion":
            assert "ai_diffusion/websockets/LICENSE" in paths
            assert "ai_diffusion/websockets/src/websockets/__init__.py" in paths
            if fork:
                assert b"root.autostart(" not in archive.read("ai_diffusion/extension.py")
                assert b"if not root.connection.client_if_connected:" in archive.read("ai_diffusion/document.py")
                settings = archive.read("ai_diffusion/settings.py")
                assert b'_("Enable Automatic Updates"), False' in settings
                assert b'_("Collect model information from civitai.com"), False' in settings
        if fork and module == "brush_variants":
            code = archive.read("brush_variants/__init__.py")
            assert b"QAction.Trigger" not in code and b"def restore(" in code
        if fork and module == "comics_preview_docker":
            assert b"os.path.commonpath" in archive.read(f"{module}/{module}.py")
        if fork and module == "shortcut_composer":
            assert b"ReleaseKeyEventFilter(window.qwindow())" in archive.read(
                "shortcut_composer/input_adapter/action_manager.py")
        if fork and module == "timer_watch":
            assert b"literal_eval(" in archive.read("timer_watch/timer_watch_docker.py")
        qt6 = False
        cfg = ConfigParser(interpolation=None)
        cfg.read_string(archive.read(module + ".desktop").decode())
        assert cfg["Desktop Entry"]["X-KDE-Library"] == module
        for f in paths:
            assert not f.startswith("/") and ".." not in f.split("/") and "\\" not in f
            assert not f.lower().endswith((".so", ".dll", ".dylib", ".exe", ".pyc", ".pyd", ".sh"))
            if f.endswith(".py"):
                source = archive.read(f)
                compile(source, f, "exec")
                qt6 |= f.startswith(module + "/") and b"PyQt6" in source
            if fork:
                # Krita 6 already reads actions inside the module.
                assert Path(f).name != module + ".action"
        assert not fork or qt6, f"{module} lost Qt 6 support"
        if importer:
            with TemporaryDirectory() as tmp:
                loader = importer(str(path), tmp, lambda _: False)
                assert [info["name"] for info in loader.get_plugin_info()] == [module]
                loader.import_all()
                for f in paths:
                    if f == module + ".desktop" or (f.startswith(module + "/") and not f.endswith("/")):
                        assert (Path(tmp) / "pykrita" / f).read_bytes() == archive.read(f)
    print("OK", path.name)

def verify_shelf_trial(importer):
    files = ("shelf_trial.desktop", "shelf_trial/__init__.py")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([sys.executable, "-I", "-B", "scripts/pack-trial.py", tmp], check=True)
        path = root / "Shelf-Trial.zip"
        resource_dir = root / "resources"
        resource_dir.mkdir()
        loader = importer(str(path), str(resource_dir), lambda _: False)
        with closing(loader.archive):
            assert [info["name"] for info in loader.import_all()] == ["shelf_trial"]
        for name in files:
            assert (resource_dir / "pykrita" / name).read_bytes() == (Path("trial") / name).read_bytes()
    print("OK Shelf-Trial.zip")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--importer", type=Path, help="directory containing Krita's plugin_importer.py")
    parser.add_argument("--candidates", action="store_true")
    args = parser.parse_args()
    importer = None
    if args.importer:
        builtins.i18n = lambda text: text
        sys.path.insert(0, str(args.importer.resolve()))
        # The importer can live inside a signed macOS app. Never add bytecode there.
        sys.dont_write_bytecode = True
        from plugin_importer import PluginImporter
        importer = PluginImporter
        verify_shelf_trial(importer)

    reviewed = json.loads(Path("plugins.json").read_text())
    catalog = reviewed
    if args.candidates:
        catalog = json.loads(Path("target/candidates/plugins.json").read_text())
        assert catalog.keys() == reviewed.keys()
    else:
        extras = runpy.run_path("crates/processor/src/update.py")
        catalog["ai_diffusion"] = {"upstream": extras["AI_SHA"]}
        catalog["brush_variants"] = {"upstream": extras["MUTATOR_SHA"]}
    for name, p in catalog.items():
        root = Path("target/dist")
        if args.candidates:
            if p == reviewed[name]:
                continue
            root = Path("target/candidates") / name / p["upstream"]
        checksums = (root / "SHA256SUMS").read_text().splitlines()
        for channel in ["upstream", "fork"]:
            fork = channel == "fork"
            sha = p.get("fork_base", p["upstream"]) if fork else p["upstream"]
            path = root / f"{name}-{channel}.zip"
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            assert f"{digest}  {path.name}" in checksums
            verify(path, name, sha, fork, importer)

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    main()
