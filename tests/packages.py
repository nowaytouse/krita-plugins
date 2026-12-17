"""Check releases against Krita's ZIP layout without executing plugin code."""
import argparse
import builtins
import hashlib
import json
import runpy
import sys
from configparser import ConfigParser
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

def verify(path, module, commit, fork, importer):
    with ZipFile(path) as archive:
        paths = archive.namelist()
        assert len(set(paths)) == len(paths)
        assert f"{module}/" in paths and f"{module}/__init__.py" in paths
        assert "LICENSE" in paths and commit in archive.read("ORIGIN.txt").decode()
        if module == "ai_diffusion":
            assert "ai_diffusion/websockets/LICENSE" in paths
            assert "ai_diffusion/websockets/src/websockets/__init__.py" in paths
            assert (b"root.autostart(" in archive.read("ai_diffusion/extension.py")) != fork
            assert (b"if not root.connection.client_if_connected:" in archive.read("ai_diffusion/document.py")) == fork
        if module == "brush_variants":
            code = archive.read("brush_variants/__init__.py")
            assert (b"QAction.Trigger" in code) != fork
            assert (b"def restore(" in code) == fork
        cfg = ConfigParser(interpolation=None)
        cfg.read_string(archive.read(module + ".desktop").decode())
        assert cfg["Desktop Entry"]["X-KDE-Library"] == module
        for f in paths:
            assert not f.startswith("/") and ".." not in f.split("/") and "\\" not in f
            if f.endswith(".py"):
                compile(archive.read(f), f, "exec")
            if fork:
                # Krita 6 already reads actions inside the module.
                assert Path(f).name != module + ".action"
        if importer:
            with TemporaryDirectory() as tmp:
                loader = importer(str(path), tmp, lambda _: False)
                assert [info["name"] for info in loader.get_plugin_info()] == [module]
                loader.import_all()
                for f in paths:
                    if f == module + ".desktop" or (f.startswith(module + "/") and not f.endswith("/")):
                        assert (Path(tmp) / "pykrita" / f).read_bytes() == archive.read(f)
    print("OK", path.name)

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
