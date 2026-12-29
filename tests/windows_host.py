"""Ephemeral Windows runner only. No installer or persistent runner configuration."""
import builtins
from contextlib import chdir
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

if (not __debug__ or not sys.flags.isolated or sys.platform != "win32"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or os.getenv("GITHUB_ACTIONS") != "true"):
    sys.exit("Requires disposable Windows CI")
release = runpy.run_path("tests/synthetic_release.py")["release"]
driver = runpy.run_path("tests/krita_appimage.py")["DRIVER"]
driver = driver.replace('base/"data/krita"', 'Path(os.environ["APPDATA"])/"krita"')
driver = driver.replace('base == Path.home()', 'base.parent == Path(os.environ["RUNNER_TEMP"])')
driver = driver.replace('base/"data/krita/pykrita/ink/__init__.py"', 'Path(app.getAppDataLocation())/"pykrita/ink/__init__.py"')
driver = driver.replace('getattr(m, "__file__", None) == str(plugin)', 'Path(getattr(m,"__file__","")) == plugin')
driver = driver.replace('dialog.button(QMessageBox.StandardButton.Yes).click()', '''
            assert str(base) in dialog.text() and "3 minutes" in dialog.text()
            (base/"question").touch()
            dialog.button(QMessageBox.StandardButton.Yes).click()''')
driver = driver.replace('dialog.accept()', '(base/"accepted").touch(); dialog.accept()')
driver = driver.replace('    if not started:', '''    (base/"visible").touch()
    if not started:''')
compile(driver,"shelftest","exec")

shelf = Path("shelf").resolve()
update = runpy.run_path(str(shelf/"Resources/crates/processor/src/update.py"))["update"]
scope = update.__globals__
host, manage = scope["host"], scope["manage"]
root, rc = manage["paths"]()
state = root.parent/"krita-plugin-maintenance"
ticket = state/"shelf-once.json"
assert not any(os.path.lexists(p) for p in (root, rc, state))
assert root.is_relative_to(Path.home()) and rc.is_relative_to(Path.home())
assert not host["processes"]()
[exe] = list(Path("kde").resolve().rglob("bin/krita.exe"))
[importer] = list(exe.parents[1].rglob("plugin_importer/plugin_importer.py"))


def run_step(op, version):
    for marker in ("seen","unexpected","close","visible","question","accepted","driver"):
        (base/marker).unlink(missing_ok=True)
    assert not ticket.exists()
    with (base/"out").open("wb") as stream:
        proc = subprocess.Popen([exe], cwd=exe.parent, env=env, stdout=stream, stderr=stream)
        def close():
            (base/"close").touch()
            assert proc.wait(timeout=40) == 0
            print("PASS normal window exit")
        try:
            for _ in range(400):
                if (base/"accepted").exists() or (base/"unexpected").exists() or proc.poll() is not None:
                    break
                time.sleep(.2)
            print("Qt checkpoints", {m:(base/m).exists() for m in
                  ("driver","visible","seen","question","accepted","unexpected")}, "exit",proc.poll())
            if not (base/"accepted").exists():
                log=(base/"out").read_bytes().lower()
                print("Diagnostic categories", [s for s in ("traceback","module","sqlite","shelf_trial","shelftest","pykrita","qpa","error") if s.encode() in log])
                raise AssertionError("No completed Qt bridge dialog")
            proof=json.loads(ticket.read_bytes())
            observed, modules=json.loads((base/"seen").read_bytes())
            assert observed == proof["version"] and re.fullmatch(r"6\.0\.5(?: .*)?", observed)
            assert modules == ([version] if version else [])
            assert proof["exclusive"] and proof["qt"] == 6 and 0 <= time.time()-proof["created"] < 180
            print("PASS visible Krita 6.0.5 PyQt6, approval, loaded ink",version or "none")
            print("Matches",Path(proof["root"])==root,Path(proof["rc"])==rc,proof["pid"]==proc.pid,
                  host["processes"]()=={proc.pid},host["process_file"](proc.pid,proof["created"])==exe)
            assert Path(proof["root"]) == root and Path(proof["rc"]) == rc
            assert proof["pid"]==proc.pid and host["processes"]()=={proc.pid}
            assert host["process_file"](proc.pid,proof["created"])==exe==Path(proof["binary"])
            if op is None:
                close()
                return
            # Ordinary ZIP location must stay read-only with the real Windows environment.
            assert not exe.is_relative_to(Path(os.environ["ProgramFiles"]))
            try:
                host["observe"](root,rc,manage)
            except ValueError as exc:
                assert "Expected the standard Windows installation" in str(exc)
            else:
                raise AssertionError("Portable write gate open")
            print("PASS unmodified portable context refuses writes")
            metadata, payloads = release(2 if op=="update" else 1)
            def api(endpoint,accept="",output=None):
                if endpoint.endswith("/latest"):
                    return json.dumps(metadata)
                output.write(payloads[int(endpoint.rsplit("/",1)[1])])
            def on_message(message,*args,**kw):
                if str(message).startswith("Close Krita normally"):
                    close()
            # Positive control only. A staged installation tree, never a claim of
            # portable support. Neither the host nor the OS sees this process-local mapping.
            print("STAGED ProgramFiles control",op)
            with patch.dict(os.environ,ProgramFiles=str(base)), patch.dict(scope,api=api), patch("builtins.print",side_effect=on_message):
                host["observe"](root,rc,manage)
                update(root,["ink"],single=True,install=op=="install",rc=rc,
                       action=None if op in ("install","update") else op)
            assert proc.returncode == 0 and not ticket.exists()
            enabled = manage["flags"](rc.read_bytes())[0].get("ink",False)
            assert enabled == (op in ("enable","update"))
            assert (root/"pykrita/ink/__init__.py").exists() == (op!="uninstall")
            print("PASS staged",op,"normal exit",proc.returncode,"enabled",enabled)
        finally:
            (base/"close").touch()
            if proc.poll() is None:
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=10)


with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"],ignore_cleanup_errors=True) as td:
    base=Path(td)
    # Move the verified tree on the disposable runner. Keep real Known Folder
    # locations, with a previously unused account profile, for both Krita and Shelf.
    import shutil
    shutil.move(str(exe.parents[1]),str(base/"Krita (x64)"))
    importer=base/"Krita (x64)"/importer.relative_to(exe.parents[1])
    exe=base/"Krita (x64)/bin/krita.exe"
    assert exe.is_file() and importer.is_file()
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "PATH","SYSTEMROOT","WINDIR","TEMP","TMP","USERPROFILE","APPDATA","LOCALAPPDATA",
        "PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","PROGRAMW6432","COMSPEC","HOMEDRIVE","HOMEPATH","RUNNER_TEMP"}}
    env.update(SHELF_TEST_DIR=td,SHELF_TEST_ID=os.urandom(16).hex(),QT_OPENGL="software")
    (base/"nonce").write_text(env["SHELF_TEST_ID"])
    folder=root/"pykrita"
    folder.mkdir(parents=True)
    rc.write_bytes(b"[python]\nenable_shelf_trial=true\nenable_shelftest=true\n")
    with patch.object(builtins,"i18n",lambda s:s,create=True):
        factory=runpy.run_path(str(importer))["PluginImporter"]
        assert factory(str(shelf/"Shelf-Trial.zip"),str(root),lambda _:False).import_all()
    (folder/"shelftest").mkdir()
    (folder/"shelftest/__init__.py").write_text(driver,encoding="utf8")
    (folder/"shelftest.desktop").write_text("[Desktop Entry]\nType=Service\nServiceTypes=Krita/PythonPlugin\n"
        "X-KDE-Library=shelftest\nX-Python-2-Compatible=false\nName=Shelf Test\n")
    (base/"plugins.json").write_text(json.dumps({"ink":{"repo":"artist/ink","upstream":"abc"}}))
    with chdir(base):
        for op,version in [("install",""),("enable",""),("update","1"),("uninstall","2"),("restore",""),(None,"")]:
            run_step(op,version)
