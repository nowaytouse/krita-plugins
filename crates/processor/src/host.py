"""Validate a short-lived Shelf Trial consent against a live desktop process.

This is a local user confirmation, not a security boundary against software
already running as that user. Never launch a program named in a profile.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

WINDOWS = sys.platform == "win32"
NATIVE = (Path("/usr/bin/krita"), Path("/usr/local/bin/krita"))
TICKET = "shelf-once.json"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def processes():
    if WINDOWS:
        exe = Path(os.environ["SystemRoot"])/"System32/tasklist.exe"
        raw = subprocess.check_output([exe, "/FO", "CSV", "/NH"], timeout=15)
        rows = [re.match(rb'^"([^"]+)","([0-9]+)",', line) for line in raw.splitlines()]
        check(rows and all(rows), "Unknown process state")
        return {int(row[2]) for row in rows if row[1].lower() in (b"krita.exe", b"krita.com")}
    result = subprocess.run(["/usr/bin/pgrep", "-xi", r"krita(\.bin|\.appimage)?"],
                            capture_output=True, timeout=10)
    check(result.returncode in (0, 1) and not result.stderr, "Unknown process state")
    return {int(line) for line in result.stdout.splitlines()}


def process_file(pid, created):
    if not WINDOWS:
        path = Path("/proc")/str(pid)/"exe"
        exe = path.resolve(strict=True)
        check(path.samefile(exe), "Host replaced")
        ticks = int(path.with_name("stat").read_bytes().rsplit(b") ", 1)[1].split()[19])
        uptime = float(Path("/proc/uptime").read_bytes().split()[0])
        check(time.time() - uptime + ticks/os.sysconf("SC_CLK_TCK") <= created, "Krita restarted")
        return exe
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)
    check(handle, "Cannot identify Krita process")
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        check(kernel.GetProcessTimes(wintypes.HANDLE(handle), *(ctypes.byref(t) for t in times)),
              "Unknown process age")
        started = (times[0].dwHighDateTime << 32) + times[0].dwLowDateTime
        check(started / 10000000 - 11644473600 <= created, "Krita restarted")
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        check(kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buf, ctypes.byref(size)),
              "Cannot identify Krita executable")
        return Path(buf.value).resolve(strict=True)
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def identity(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def windows_installation():
    """Read the x64 NSIS machine registration. Never run registry commands."""
    import winreg

    def read(key, *names):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            values = {}
            for name in names:
                value, kind = winreg.QueryValueEx(handle, name)
                check(kind == winreg.REG_SZ and value, "Unknown Windows installation")
                values[name] = value
            return values

    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
    try:
        root = read(base, "ProgramFilesDir")["ProgramFilesDir"]
        record = read(base + r"\Uninstall\Krita_x64", "InstallLocation", "DisplayVersion")
    except OSError as error:
        raise ValueError("Cannot verify the standard Windows installation") from error
    return Path(root), record


def ticket_bytes(path):
    try:
        with path.open("rb") as ticket:
            return ticket.read(16385)
    except FileNotFoundError as error:
        raise ValueError("Approval revoked") from error


def stable(root, rc, data, manage):
    check((root, rc) == manage["paths"]() and root.is_absolute() and rc.is_absolute()
          and Path(data["root"]) == root and Path(data["rc"]) == rc, "Profile mismatch")
    binary = Path(data["binary"])
    check(binary.is_absolute() and all(manage["plain"](p) for path in (root, rc, binary)
          for p in (path, *path.parents)), "Linked profile or host")
    check(root.is_dir() and rc.is_file() and binary.is_file() and identity(binary) == data["image"]
          and identity(root)[:2] == data["directory"], "Host or resource directory changed")
    check(not any(re.match(r"(?i)^(?:krita[-_ ]?)?5(?:[.\-_]|$)", p.name) for p in root.iterdir()),
          "Possible shared Krita 5 profile")
    check(not any(k in os.environ for k in ("FLATPAK_ID", "SNAP", "APPX_PACKAGE_FAMILY_NAME"))
          and ".var/app/" not in root.as_posix() and "WindowsApps" not in binary.parts,
          "Unsupported sandbox")
    if WINDOWS:
        base, record = windows_installation()
        install = base/"Krita (x64)"
        uninstaller = install/"uninstall.exe"
        check(base.is_absolute() and base == Path(os.environ["ProgramFiles"])
              and Path(record["InstallLocation"]) == install
              and re.fullmatch(r"6[.]\d+[.]\d+(?:[.]\d+)?", record["DisplayVersion"])
              and binary == install/"bin/krita.exe" and binary.resolve(strict=True) == binary
              and manage["plain"](uninstaller) and uninstaller.is_file()
              and data["kind"] == "native", "Expected the standard Windows installation")
    elif data["kind"] == "appimage":
        check(binary.suffix.lower() == ".appimage" and not any(
            os.path.lexists(str(binary)+s) for s in (".home", ".config")), "Portable AppImage")
    else:
        check(data["kind"] == "native" and binary in NATIVE, "Unsupported Linux host")
    manage["settings"](root, rc)


def observe(root, rc, manage):
    state = root.parent/"krita-plugin-maintenance"
    path = state/TICKET
    check(manage["plain"](state) and manage["plain"](path) and path.is_file(), "Confirm one change inside Krita")
    raw = ticket_bytes(path)
    check(len(raw) <= 16384, "Invalid approval")
    data = json.loads(raw)
    check(isinstance(data, dict) and data["exclusive"] is True
          and re.fullmatch(r"6\.\d+\.\d+(?:[-+ ].*)?", data["version"])
          and data["qt"] == 6 and data["python"] == 3
          and 0 <= time.time()-data["created"] < 180, "Expired or incompatible host")
    stable(root, rc, data, manage)
    pid = data["pid"]
    check(type(pid) is int and pid > 0 and processes() == {pid}, "Need exactly one live Krita host")
    exe = process_file(pid, data["created"])
    check(exe == Path(data["exe"]) and exe.name.lower() in ("krita", "krita.exe", "krita.bin"),
          "Host process mismatch")
    if data["kind"] == "appimage":
        check(exe.is_relative_to(Path(data["mount"])) and Path(data["mount"]).name.startswith(".mount_"),
              "Unknown AppImage mount")
    else:
        check(exe == Path(data["binary"]), "Wrong executable")
    check(0 <= time.time()-data["created"] < 180, "Approval expired")
    return path, raw, data


def wait_for_exit(root, rc, manage, observed):
    """Caller holds the maintenance lock. Consume only after a manual exit."""
    path, raw, data = observed
    start = time.monotonic()
    deadline = start + 180 - (time.time() - data["created"])

    def fresh():
        check(time.monotonic() < deadline and 0 <= time.time()-data["created"] < 180,
              "Approval expired")

    check(observe(root, rc, manage) == observed, "Approval changed")
    before = manage["directory_ids"](root, root/"pykrita", path.parent)
    index = manage["plugin_index"](root/"pykrita")
    flags = manage["flags"](manage["settings"](root, rc))[0]
    fresh()
    print("Close Krita normally to continue. Revoke in Shelf Trial to cancel.", flush=True)
    while True:
        fresh()
        check(manage["plain"](path) and ticket_bytes(path) == raw, "Approval revoked")
        active = processes()
        if not active:
            break
        check(active == {data["pid"]} and process_file(data["pid"], data["created"]) == Path(data["exe"]),
              "Host restarted or another Krita opened")
        time.sleep(0.5)
    check(manage["flags"](manage["settings"](root, rc))[0] == flags
          and manage["plugin_index"](root/"pykrita") == index, "Plugin state changed during exit")
    stable(root, rc, data, manage)
    check(manage["plain"](path) and ticket_bytes(path) == raw, "Approval revoked")
    fresh()
    try:
        path.unlink()
    except FileNotFoundError as error:
        raise ValueError("Approval revoked") from error

    def recheck():
        check(manage["directory_ids"](root, root/"pykrita", path.parent) == before
              and not os.path.lexists(path), "Profile or approval changed")
        stable(root, rc, data, manage)
        check(not processes(), "Krita reopened")
        fresh()
    recheck()
    return recheck
