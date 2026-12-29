"""Smoke test a locally built, trusted archive with an isolated HOME."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time


def wait_title(title):
    for _ in range(150):
        result = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", title],
                                capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.splitlines()[0]
        time.sleep(0.2)
    raise AssertionError(f"Expected visible Shelf window: {title}")


with tempfile.TemporaryDirectory() as td:
    home = Path(td)
    env = dict(os.environ, HOME=td, XDG_DATA_HOME=str(home/"data"), XDG_CONFIG_HOME=str(home/"config"),
               XDG_CACHE_HOME=str(home/"cache"), XDG_STATE_HOME=str(home/"state"))
    with tarfile.open("target/Krita-Shelf-Linux.tar.gz") as archive:
        archive.extractall(home, filter="data")
    app = home/"Krita Shelf"
    gui, cli = app/"krita-shelf", app/"krita-plugins"
    folder = home/"data/krita/pykrita"
    folder.mkdir(parents=True)
    plugin = folder/"alias.desktop"
    plugin.write_text("[Desktop Entry]\nName=Test\nX-KDE-Library=demo\nServiceTypes=Krita/PythonPlugin\n")
    (folder/"demo.py").write_text("raise AssertionError('never run plugin code')")
    before = {p: p.read_bytes() for p in folder.iterdir()}
    report = json.loads(subprocess.check_output([cli, "diagnose"], cwd=home, env=env))
    assert not report["writable"] and report["candidates"][0]["plugin_descriptors"] == 1
    for args in (["install", "timer_watch"], ["repair"], ["update"]):
        result = subprocess.run([cli, *args], cwd=home, env=env, capture_output=True)
        assert result.returncode and b"read-only" in result.stderr
    print("PASS extracted Linux CLI, XDG discovery and write refusals", flush=True)
    if "--x11" in sys.argv:
        bad = subprocess.run([gui], cwd=home, env=dict(env, DISPLAY=":59998", WAYLAND_DISPLAY=""),
                             capture_output=True, timeout=10)
        assert bad.returncode == 1 and b"Cannot connect to X11" in bad.stderr and b"panicked" not in bad.stderr
        print("PASS stale DISPLAY returns an actionable error", flush=True)
        proc = subprocess.Popen([gui], cwd=home, env=env)
        try:
            window = wait_title("Krita Shelf.*1 descriptors")
            plugin.rename(folder/"hidden")
            subprocess.run(["xdotool", "mousemove", "--window", window, "780", "42", "click", "1"], check=True)
            wait_title("Krita Shelf.*0 descriptors")
            (folder/"hidden").rename(plugin)
            print("PASS visible X11 window and Refresh", flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    assert before == {p: p.read_bytes() for p in folder.iterdir()}
    assert not (home/"data/krita-plugin-maintenance").exists()
