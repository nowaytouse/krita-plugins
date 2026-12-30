"""Synthetic Qt and release data. Real OS process lookup, consent, lock and transactions."""
from contextlib import contextmanager, chdir
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from unittest import TestCase
from unittest.mock import Mock, patch

win = sys.platform == "win32"
source = Path("crates/processor/src/update.py")
# Exercise the staged Windows processor even on runners which reset ProgramFiles
# at process creation and cannot represent a positive host in a child process.
update = runpy.run_path(str(Path("target/Krita Shelf/Resources")/source if win else source))["update"]
scope = update.__globals__
host = scope["host"]["observe"].__globals__
release = runpy.run_path("tests/synthetic_release.py")["release"]
target = Path("target").resolve()
bridge = Path("trial/shelf_trial/__init__.py").absolute()
reject = TestCase().assertRaises


@contextmanager
def live(exe):
    # Only this disposable process is ever asked to exit. No real Krita required.
    args = [exe, "-S", "-c", "import sys; sys.stdin.read()"] if win else [exe]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        def close():
            proc.stdin.close()
            assert proc.wait(timeout=10) == 0
        try:
            time.sleep(0.08)
            yield proc.pid, close
        finally:
            close()


def exercise(base, image):
    root, rc = scope["manage"]["paths"]()
    folder = root/"pykrita"
    folder.mkdir(parents=True)
    rc.parent.mkdir(parents=True)
    stale = b"[python]\nenable_ink=true\n"
    rc.write_bytes(stale)
    ticket = root.parent/"krita-plugin-maintenance/shelf-once.json"
    exe = base/("Krita (x64)/bin/krita.exe" if win else ".mount_demo/usr/bin/krita" if image else "bin/krita")
    exe.parent.mkdir(parents=True)
    shutil.copy2(sys.executable if win else "/bin/cat", exe)
    if win:
        (exe.parent.parent/"uninstall.exe").touch()
        host["windows_installation"] = lambda: (base, dict(
            InstallLocation=str(exe.parent.parent), DisplayVersion="6.0.5.0"))
    if image:
        binary = base/"Krita.AppImage"
        binary.write_bytes(b"synthetic")
        os.environ.update(APPIMAGE=str(binary), APPDIR=str(base/".mount_demo"))
    else:
        host["NATIVE"] = (exe,)
    core, box, app = Mock(), Mock(), Mock()
    core.QStandardPaths.writableLocation.return_value = str(rc.parent)
    core.QCoreApplication.applicationFilePath.return_value = str(exe)
    core.qVersion.return_value = "6.9.0"
    app.getAppDataLocation.return_value = str(root)
    app.version.return_value = "6.0.5"
    box.StandardButton.Yes, box.StandardButton.No = 1, 2
    box.question.return_value = 1
    sys.modules.update({"krita": Mock(), "PyQt6.QtWidgets": Mock(QMessageBox=box),
                        "PyQt6.QtCore": core})
    sys.modules["krita"].Extension = type("Extension", (), {"__init__": lambda self, parent: None})
    confirm = runpy.run_path(str(bridge))["confirm_host"]
    Path("plugins.json").write_text(json.dumps({"ink": {"repo": "artist/ink", "upstream": "abc"}}))
    info, files = release(1)

    def api(endpoint, accept="", output=None):
        if endpoint.endswith("/latest"):
            return json.dumps(info)
        output.write(files[int(endpoint.rsplit("/", 1)[1])])
    scope["api"] = api

    def approve(pid):
        with patch("os.getpid", return_value=pid):
            confirm(app)

    def allowed():
        return not scope["write_blocker"]()

    with live(exe) as (pid, _):
        app.version.return_value = "5.3.5"
        with reject(ValueError):
            approve(pid)
        app.version.return_value = "6.0.5"
        box.question.return_value = 2
        approve(pid)
        assert not allowed()
        box.question.return_value = 1
        approve(pid)
        assert allowed()
        saved = ticket.read_bytes()
        with live(exe):
            assert not allowed()
        marker = root/"krita-5.3"
        marker.touch()
        assert not allowed()
        marker.unlink()
        rc.write_bytes(b"ResourceDirectory=elsewhere")
        assert not allowed()
        rc.write_bytes(stale)
        if image:
            portable = Path(str(binary)+".home")
            portable.mkdir()
            assert not allowed()
            portable.rmdir()
        ticket.write_text(json.dumps(dict(json.loads(saved), created=time.time()-181)))
        assert not allowed()
        ticket.write_bytes(saved)
        approve(pid)
        assert not allowed() and not ticket.exists()
    ticket.write_bytes(saved)
    with live(exe):
        assert not allowed()
    ticket.unlink()

    def change(op):
        with live(exe) as (pid, close):
            approve(pid)
            def on_message(message, *args, **kwargs):
                if str(message).startswith("Close Krita normally"):
                    close()
            with patch("builtins.print", side_effect=on_message):
                update(root, ["ink"], single=True, install=op == "install", rc=rc,
                       action=None if op in ("install", "update") else op)
        assert not ticket.exists() and not allowed()

    desktop = folder/"other.desktop"
    desktop.write_text("[Desktop Entry]\nName=Other\nServiceTypes=Krita/PythonPlugin\nX-KDE-Library=ink\n")
    (folder/"ink.py").touch()
    with reject((RuntimeError, ValueError)):
        change("install")
    desktop.unlink()
    (folder/"ink.py").unlink()
    original = scope["fingerprint"]

    def broken(path):
        if path.parent == folder:
            raise RuntimeError("injected readback failure")
        return original(path)
    with patch.dict(scope, fingerprint=broken), TestCase().assertRaisesRegex(RuntimeError, "injected"):
        change("install")
    assert not list(folder.iterdir()) and rc.read_bytes() == stale and not (ticket.parent/"installed.json").exists()

    def replace_host(endpoint, accept="", output=None):
        if endpoint.endswith("/latest"):
            # Simulate a second launcher replacing the host while fetching an update.
            target_binary = binary if image else exe
            target_binary.touch()
        return api(endpoint, accept, output)
    with patch.dict(scope, api=replace_host), TestCase().assertRaisesRegex(ValueError, "Host or resource directory changed"):
        change("install")
    assert not list(folder.iterdir()) and rc.read_bytes() == stale

    def edit(endpoint, accept="", output=None):
        if endpoint.endswith("/latest"):
            rc.write_bytes(b"ResourceDirectory=other")
        return api(endpoint, accept, output)
    with patch.dict(scope, api=edit), TestCase().assertRaisesRegex((ValueError,RuntimeError), "Custom resource"):
        change("install")
    assert not list(folder.iterdir()) and rc.read_bytes() == b"ResourceDirectory=other"
    rc.write_bytes(stale)
    print("PASS post-exit image and profile changes blocked")
    change("install")
    enabled = lambda: scope["manage"]["flags"](rc.read_bytes())[0].get("ink", False)
    assert not enabled()
    change("enable")
    assert enabled()
    info, files = release(2)
    change("update")
    module = folder/"ink/__init__.py"
    assert enabled() and module.read_bytes() == b"version = 2"
    change("disable")
    assert not enabled()
    change("uninstall")
    assert not module.exists()
    change("restore")
    assert module.is_file() and not enabled()
    module.write_bytes(b"modified")
    with reject((ValueError, RuntimeError)):
        change("enable")
    # A failed preflight must not consume consent. Shelf Trial's next
    # invocation revokes that stale ticket before a new host can approve.
    assert not enabled() and ticket.exists() and not allowed()
    with live(exe) as (pid, _):
        approve(pid)
        assert not ticket.exists() and not allowed()
    module.write_bytes(b"version = 2")
    if win or image:
        if win:
            cli = target/"Krita Shelf/krita-plugins.exe"
        else:
            with tarfile.open(target/"Krita-Shelf-Linux.tar.gz") as archive:
                archive.extractall(base, filter="data")
            cli = base/"Krita Shelf/krita-plugins"
        # Exercise the actual bundled command with a catalog ID and offline receipt.
        (folder/"ink").rename(folder/"timer_watch")
        descriptor = folder/"ink.desktop"
        (folder/"timer_watch.desktop").write_bytes(descriptor.read_bytes().replace(b"Library=ink", b"Library=timer_watch"))
        descriptor.unlink()
        record = ticket.parent/"installed.json"
        record.write_text(json.dumps({"plugins": {"timer_watch": {"files": original(folder/"timer_watch")}}}))
        with live(exe) as (pid, close):
            approve(pid)
            assert ticket.is_file() and allowed()
            env = dict(os.environ)
            if win:
                # The staged CLI has no injected machine registration. A
                # copied executable under a redirected environment is read-only.
                denied = subprocess.run([cli, "enable", "timer_watch"], env=env,
                                        capture_output=True, timeout=30)
                assert denied.returncode and b"standard Windows installation" in denied.stderr
                assert b"enable_timer_watch=true" not in rc.read_bytes() and ticket.exists()
                print("PASS Windows packaged refusal of synthetic installation")
                return
            with subprocess.Popen([cli, "enable", "timer_watch"], env=env, stdout=subprocess.PIPE) as proc:
                assert b"Close Krita normally" in proc.stdout.readline()
                close()
                assert proc.wait(timeout=30) == 0
        assert b"enable_timer_watch=true" in rc.read_bytes() and not ticket.exists()
        print("PASS packaged enable and manual exit")
    print("PASS synthetic host lifecycle:", "AppImage" if image else sys.platform)


for image in ([False] if win else [False, True]):
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), patch.dict(sys.modules), \
            patch.dict(scope), patch.dict(host), chdir(tmp):
        base = Path.cwd().resolve()
        os.environ.update(HOME=str(base), APPDATA=str(base/"data"), LOCALAPPDATA=str(base/"config"),
                          ProgramFiles=str(base), XDG_DATA_HOME=str(base/"data"), XDG_CONFIG_HOME=str(base/"config"),
                          PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ["PATH"], PYTHONHOME=sys.base_prefix)
        exercise(base, image)
