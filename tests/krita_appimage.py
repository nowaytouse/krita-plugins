"""Opt-in official Krita integration test, only on an ephemeral CI X server."""
import builtins
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tarfile
import tempfile
import time
from unittest.mock import patch

IMAGE = "krita-6.0.5-x86_64.AppImage"
DIGEST = "e269c691f1968878f647d8e5f9a9289953a33a7652cc8b972c81867582618cbb"

# This driver is created only in the throwaway profile. It exercises the real
# bridge QAction, clicks its Qt buttons and closes the empty window normally.
DRIVER = """
import json, os, sys
from pathlib import Path
from krita import Krita
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

app = Krita.instance()
base = Path(os.environ["SHELF_TEST_DIR"])
(base/"driver").touch()
assert Path(app.getAppDataLocation()) == base/"data/krita" and base == Path.home()
assert os.environ["SHELF_TEST_ID"] == (base/"nonce").read_text()
timer = QTimer()
timer.setInterval(250)
started = False

def tick():
    global started
    dialog = QApplication.activeModalWidget()
    if isinstance(dialog, QMessageBox):
        if dialog.windowTitle() == "Shelf · One plugin change":
            dialog.button(QMessageBox.StandardButton.Yes).click()
        elif dialog.windowTitle() == "Shelf" and dialog.text().startswith("Keep Krita open"):
            dialog.accept()
        else:
            (base/"unexpected").touch()
        return
    window = app.activeWindow()
    if not window or not window.qwindow() or not window.qwindow().isVisible() or app.documents():
        return
    if (base/"close").exists():
        timer.stop()
        window.qwindow().close()
        return
    if not started:
        action = app.action("shelf_allow_once")
        if action is None:
            return
        started = True
        plugin = base/"data/krita/pykrita/ink/__init__.py"
        versions = [str(m.version) for n,m in list(sys.modules.items())
                    if n.split(".")[-1] == "ink" and getattr(m, "__file__", None) == str(plugin)]
        (base/"seen").write_text(json.dumps([app.version(), versions]))
        QTimer.singleShot(0, action.trigger)

timer.timeout.connect(tick)
timer.start()
"""


def step(base, command, op, version):
    root, rc = base/"data/krita", base/"config/kritarc"
    ticket = base/"data/krita-plugin-maintenance/shelf-once.json"
    for item in ("seen", "close", "unexpected"):
        (base/item).unlink(missing_ok=True)
    assert not ticket.exists()
    with (base/"output").open("wb") as out:
        proc = subprocess.Popen([command], stdout=out, stderr=out)
        try:
            for _ in range(300):
                if ticket.exists() or proc.poll() is not None or (base/"unexpected").exists():
                    break
                time.sleep(.2)
            seen = (base/"seen").read_text() if (base/"seen").exists() else ""
            print("Krita window and action:", bool(seen), "consent:", ticket.exists(),
                  "unexpected dialog:", (base/"unexpected").exists(), "exit:", proc.poll(), flush=True)
            if not seen or not ticket.exists():
                log = (base/"output").read_bytes().lower()
                libraries = re.findall(rb"[a-z0-9_+.-]+[.]so(?:[.]\d+)*: cannot open shared object", log)
                print("Missing libraries:", sorted(set(libraries)), flush=True)
                for category in (b"fuse", b"not found", b"cannot load", b"traceback", b"shelf_trial", b"shelftest",
                                 b"qpa.", b"could not", b"pykrita", b"missing", b"error", b"no module"):
                    if category in log:
                        print("Startup diagnostic:", category.decode(), flush=True)
                print("Driver loaded:", (base/"driver").exists(), flush=True)
            assert seen and ticket.exists()
            proof = json.loads(ticket.read_bytes())
            host_version, versions = json.loads(seen)
            # Official builds may include a build suffix after the version.
            assert host_version == proof["version"] and re.fullmatch(r"6\.0\.5(?: .*)?", host_version)
            print("Expected loaded versions:", version or "none", "count:", len(versions), flush=True)
            assert versions == ([version] if version else [])
            assert proof["exclusive"] and proof["qt"] == 6 and 0 <= time.time()-proof["created"] < 180
            assert Path(proof["rc"]) == rc and Path(proof["root"]) == root
            print("PASS Krita 6.0.5, live PyQt6, bridge approval, loaded synthetic version", version or "none", flush=True)
            if op is None:
                return
            observed = update.__globals__["host"]
            print("Single host:", observed["processes"]() == {proof["pid"]},
                  "mount:", Path(proof["mount"]).name.startswith(".mount_"), flush=True)
            observed["observe"](root, rc, update.__globals__["manage"])
            metadata, files = release(2 if op == "update" else 1)

            def api(endpoint, accept="", output=None):
                if endpoint.endswith("/latest"):
                    return json.dumps(metadata)
                output.write(files[int(endpoint.rsplit("/", 1)[1])])

            def request_exit(message, *args, **kwargs):
                if str(message).startswith("Close Krita normally"):
                    (base/"close").touch()
                    assert proc.wait(timeout=45) == 0

            # Keep real process, lock, identity and transaction checks. Only
            # the release is synthetic. Do not distribute or fetch third-party code.
            with patch.dict(update.__globals__, api=api), patch("builtins.print", side_effect=request_exit):
                update(root, ["ink"], single=True, install=op == "install", rc=rc,
                       action=None if op in ("install", "update") else op)
            assert not ticket.exists()
            enabled = update.__globals__["manage"]["flags"](rc.read_bytes())[0].get("ink", False)
            assert enabled == (op in ("enable", "update"))
            assert (root/"pykrita/ink/__init__.py").exists() == (op != "uninstall")
            print("PASS", op, "enabled", enabled, flush=True)
        finally:
            (base/"close").touch()
            if proc.poll() is None:
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=15)


def run(base):
    image = base/IMAGE
    subprocess.run(["curl", "-q", "-fsSL", "--retry", "2", "--proto", "=https", "--max-time", "180",
                    "-o", image, "https://download.kde.org/stable/krita/6.0.5/"+IMAGE], check=True)
    with image.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == DIGEST
    image.chmod(0o700)
    subprocess.run([image, "--appimage-extract"], check=True, stdout=subprocess.DEVNULL)
    # The official image relies on the host GL dispatch libraries. The
    # minimal runner may omit them. Unpack signed-repository packages in
    # this temporary directory only, never install them or run maintainer scripts.
    cache = subprocess.check_output(["ldconfig", "-p"], text=True)
    deps = {"libOpenGL.so.0": "libopengl0", "libEGL.so.1": "libegl1", "libGLX.so.0": "libglx0",
            "libX11-xcb.so.1": "libx11-xcb1", "libfuse.so.2": "libfuse2t64"}
    missing = [pkg for lib, pkg in deps.items() if lib not in cache]
    if missing:
        print("Runner libraries absent:", missing, flush=True)
        subprocess.run(["apt-get", "download", *missing], check=True)
        for deb in base.glob("*.deb"):
            subprocess.run(["dpkg-deb", "-x", deb, "runtime"], check=True)
        os.environ["LD_LIBRARY_PATH"] = str(base/"runtime/usr/lib/x86_64-linux-gnu")
    resources = base/"data/krita"
    folder = resources/"pykrita"
    folder.mkdir(parents=True)
    (base/"config").mkdir()
    (base/"config/kritarc").write_text("[python]\nenable_shelf_trial=true\nenable_shelftest=true\n")
    importer = base/"squashfs-root/usr/share/krita/pykrita/plugin_importer/plugin_importer.py"
    with patch.object(builtins, "i18n", lambda s: s, create=True):
        plugin = runpy.run_path(str(importer))["PluginImporter"]
        assert plugin("Krita Shelf/Shelf-Trial.zip", str(resources), lambda _: False).import_all()
    (folder/"shelftest").mkdir()
    (folder/"shelftest/__init__.py").write_text(DRIVER)
    (folder/"shelftest.desktop").write_text("[Desktop Entry]\nType=Service\nServiceTypes=Krita/PythonPlugin\n"
                                           "X-KDE-Library=shelftest\nX-Python-2-Compatible=false\nName=Shelf Test\n")
    (base/"nonce").write_text(os.environ["SHELF_TEST_ID"])
    (base/"plugins.json").write_text(json.dumps({"ink": {"repo": "artist/ink", "upstream": "abc"}}))
    if not os.access("/dev/fuse", os.R_OK | os.W_OK):
        print("No FUSE. Extracted host only, no write claim.", flush=True)
        step(base, base/"squashfs-root/AppRun", None, "")
        return
    for op, version in [("install", ""), ("enable", ""), ("update", "1"), ("uninstall", "2"),
                        ("restore", ""), (None, "")]:
        step(base, image, op, version)


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true" or not sys.flags.isolated or not __debug__:
        sys.exit("Requires isolated CI with assertions")
    release = runpy.run_path("tests/synthetic_release.py")["release"]
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        with tarfile.open("target/Krita-Shelf-Linux.tar.gz") as archive:
            archive.extractall(base, filter="data")
        update = runpy.run_path(str(base/"Krita Shelf/Resources/crates/processor/src/update.py"))["update"]
        env = {k: os.environ[k] for k in ("PATH", "DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
                                          "XDG_RUNTIME_DIR", "LANG") if k in os.environ}
        env.update(HOME=tmp, XDG_DATA_HOME=str(base/"data"), XDG_CONFIG_HOME=str(base/"config"),
                   XDG_CACHE_HOME=str(base/"cache"), XDG_STATE_HOME=str(base/"state"), TMPDIR=tmp,
                   SHELF_TEST_DIR=tmp, SHELF_TEST_ID=os.urandom(16).hex(), QT_QPA_PLATFORM="xcb",
                   LIBGL_ALWAYS_SOFTWARE="1")
        with patch.dict(os.environ, env, clear=True), chdir(base):
            run(base)
