"""Local Shelf operations. Never import plugin code or export the user's kritarc."""
import base64
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

WIN = sys.platform == "win32"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def paths():
    if WIN:
        return Path(os.environ["APPDATA"])/"krita", Path(os.environ["LOCALAPPDATA"])/"kritarc"
    return (Path.home()/"Library/Application Support/krita",
            Path.home()/"Library/Preferences/kritarc")


def plain(path):
    return not (path.is_symlink() or getattr(path, "is_junction", lambda: False)()
                or (WIN and os.path.lexists(path) and path.lstat().st_file_attributes & 1024))


def settings(root, rc):
    check(plain(rc), "Unexpected settings link")
    data = rc.read_bytes() if rc.exists() else b""
    for line in data.splitlines():
        if line.startswith(b"ResourceDirectory=") and line.split(b"=", 1)[1]:
            location = line.split(b"=", 1)[1].decode().replace("\\\\", "\\")
            check(Path(location).resolve() == root.resolve(), "Custom resource directory, operation stopped")
    return data


def flags(data, changes=None):
    """Only edit enable_* keys in [python], keeping other settings byte-for-byte."""
    result, found, active, values = [], False, False, {}
    todo = dict(changes or {})
    nl = b"\r\n" if b"\r\n" in data else b"\n"

    def append_missing():
        if todo:
            if result and not result[-1].endswith(b"\n"):
                result.append(nl)
            for name, enabled in sorted(todo.items()):
                result.append(f"enable_{name}={str(enabled).lower()}".encode() + nl)
            todo.clear()

    for line in data.splitlines(keepends=True):
        if line.strip().startswith(b"["):
            if active:
                append_missing()
            active = line.strip() == b"[python]"
            if active:
                check(not found, "Duplicate [python] group")
                found = True
        elif active and line.strip().startswith(b"enable_"):
            match = re.fullmatch(rb"enable_([^=\r\n]+)=(true|false|1|0)", line.rstrip(b"\r\n"), re.I)
            check(match, "Ambiguous plugin setting")
            name = match[1].decode()
            check(name not in values, "Duplicate plugin setting")
            values[name] = match[2].lower() in (b"true", b"1")
            if name in todo:
                line = line[:match.start(2)] + str(todo.pop(name)).lower().encode() + line[match.end(2):]
        result.append(line)
    if not found and todo:
        result.append((nl if data and not data.endswith(b"\n") else b"") + b"[python]" + nl)
    append_missing()
    return values, b"".join(result)


def valid_plugin(folder, name):
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name), "Invalid module")
    desktop = folder/(name + ".desktop")
    module = folder/name
    check(all(plain(p) for p in (folder, desktop, module, module/"__init__.py")) and
          desktop.is_file() and (module/"__init__.py").is_file(), "Missing or linked plugin files")
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(desktop, encoding="utf-8")
    check(config.get("Desktop Entry", "X-KDE-Library", fallback=None) == name, "Wrong module identity")


def repair_state(path):
    check(plain(path), "Unsafe repair state")
    data = json.loads(path.read_bytes())
    check(isinstance(data, dict) and data, "Invalid repair state")
    if not isinstance(data.get("enabled"), dict):
        data = dict(enabled=data, suspects=sorted(data), testing=[])
    enabled, suspects, testing = data["enabled"], data["suspects"], data["testing"]
    check(enabled and all(v is True and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", k)
                          for k, v in enabled.items()), "Invalid repair plugin")
    check(isinstance(suspects, list) and suspects and set(suspects) <= enabled.keys()
          and len(set(suspects)) == len(suspects)
          and testing in ([], suspects[:len(suspects)//2]), "Invalid repair group")
    return data


def change(root, rc, state, work, mode, modules, replace, running, fingerprint):
    """Caller holds the updater lock. Quarantine moves can be undone without a download."""
    folder = root/"pykrita"
    before = settings(root, rc)
    current, _ = flags(before)
    saved = state/"repair.json"
    profile = state/"plugin-profile.json"
    check(all(plain(p) for p in (folder, saved, profile, state/"removed")), "Unexpected link")
    check(not running(), "Close Krita before changing resources")
    pairs, changes = [], {}
    plugins = set(modules)
    name = modules[0] if len(modules) == 1 else None
    if mode in ("enable", "disable", "uninstall", "restore"):
        check(name and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name), "Expected one known module")
        check(not saved.exists(), "Finish repair mode first")
        if mode in ("enable", "disable"):
            if mode == "enable":
                valid_plugin(folder, name)
            changes[name] = mode == "enable"
        else:
            removed = state/"removed"
            source, target = (removed, folder) if mode == "restore" else (folder, removed)
            valid_plugin(source, name)
            check(plain(state/"installed.json"), "Unsafe receipt")
            entry = json.loads((state/"installed.json").read_bytes())["plugins"][name]
            check(fingerprint(source/name) == entry["files"], "Local changes preserved")
            target.mkdir(exist_ok=True)
            for file in (name, name + ".desktop"):
                check(not os.path.lexists(target/file), "Destination already exists")
                pairs.append((source/file, target/file))
            changes[name] = False
    elif mode in ("repair", "export"):
        if mode == "repair":
            check(not saved.exists(), "Repair already active")
            # Include third-party plugins outside the catalog, never Krita's built-ins.
            plugins |= {p.stem for p in folder.glob("*.desktop")
                        if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", p.stem)}
        values = {p: current.get(p, False) for p in plugins if (folder/p).is_dir()}
        if mode == "repair":
            values = {p: True for p in values if values[p]}
            check(values, "No enabled third-party plugins")
            changes = dict.fromkeys(values, False)
        else:
            check(not saved.exists(), "Finish repair mode first")
        dest = saved if mode == "repair" else profile
        new = work/dest.name
        new.write_text(json.dumps(values, sort_keys=True, indent=2), encoding="utf-8")
        pairs.append((new, dest))
    elif mode in ("passed", "reproduced"):
        values = repair_state(saved)
        suspects, testing = values["suspects"], values["testing"]
        check(len(suspects) > 1, "只剩一个候选，请恢复后单独验证。")
        check(testing or mode == "passed", "全部关闭后仍复现，请检查本体或资源。")
        for key in values["enabled"]:
            check(current.get(key, False) == (key in testing), "插件开关发生变化，请恢复后重试。")
            valid_plugin(folder, key)
        candidates = testing if mode == "reproduced" else suspects[len(testing):]
        group = candidates[:len(candidates)//2]
        values.update(suspects=candidates, testing=group)
        changes = {key: key in group for key in values["enabled"]}
        dest = saved
        new = work/dest.name
        new.write_text(json.dumps(values, sort_keys=True), encoding="utf-8")
        pairs.append((new, dest))
    elif mode in ("resume", "import"):
        resume = mode == "resume"
        check(resume or not saved.exists(), "Finish repair mode first")
        values = repair_state(saved)["enabled"] if resume else json.loads(profile.read_bytes())
        check(isinstance(values, dict) and values, "Missing plugin states")
        for key, value in values.items():
            check(type(value) is bool and (resume or key in plugins), "Unknown plugin or invalid setting")
            check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", key), "Invalid module")
            if not (folder/key).exists():
                print("SKIPPED", key, "not installed")
                continue
            if value:
                try:
                    valid_plugin(folder, key)
                except (ValueError, configparser.Error, OSError):
                    if not resume:
                        raise
                    print("SKIPPED", key, "invalid plugin remains disabled")
                    continue
            changes[key] = value
        check(resume or changes, "No matching plugins")
    else:
        raise ValueError("Unknown operation")
    after = flags(before, changes)[1]
    if before != after:
        new = work/"kritarc"
        new.write_bytes(after)
        new.chmod(0o600)
        pairs.append((new, rc))
    check(settings(root, rc) == before and not running(), "Krita or settings changed during operation")

    def verify():
        check(settings(root, rc) == after, "Settings verification failed")
        if mode in ("uninstall", "restore"):
            check(fingerprint(target/name) == entry["files"], "Plugin move verification failed")
        elif mode in ("repair", "export", "passed", "reproduced"):
            check(json.loads(dest.read_bytes()) == values, "Profile readback failed")
    if pairs:
        replace(pairs, state/"pending-update", verify)
    if mode == "resume":
        saved.unlink()
    print("APPLIED", mode, len(changes) if mode != "export" else len(values))


def diagnostics(root):
    reports = Path.home()/"Library/Logs/DiagnosticReports"
    if not WIN:
        for path in sorted(reports.glob("krita-*.ips"), reverse=True)[:5]:
            if not plain(path) or path.stat().st_size > 16_000_000:
                continue
            try:
                crash = json.loads(path.read_bytes().split(b"\n", 1)[1])
                frames = crash["threads"][crash["faultingThread"]]["frames"]
                stack = " ".join(f.get("symbol", "") for f in frames[:30])
                if "KisMimeData::retrieveData" in stack and "startDrag" in stack:
                    hint = "拖拽图像数据。暂用图层面板的上移、下移按钮。"
                elif "KisClipboard::KisClipboard" in stack:
                    hint = "启动时访问剪贴板。重开前可手动复制一段纯文本。"
                elif "KisMainWindow::~" in stack:
                    hint = "窗口销毁。可在修复模式下对比正常退出。"
                else:
                    hint = "未分类，需核对崩溃报告。"
                modules = [p.stem for p in (root/"pykrita").glob("*.desktop")
                           if re.fullmatch(r"[A-Za-z0-9_-]+", p.stem)
                           and re.search(r"(?<!\w)" + re.escape(p.stem) + r"(?:\.|::)", stack)]
                print(path.stem, hint, "故障栈同名线索（未确认因果）" + ", ".join(modules)
                      if modules else "未识别插件符号")
            except (KeyError, IndexError, ValueError, TypeError):
                print(path.stem, "报告无法解析")
    seen = set()
    count = size = 0
    for sub in ("paintoppresets", "brushes", "patterns", "palettes", "gradients"):
        if not plain(root/sub):
            continue
        for file in (root/sub).glob("*"):
            if file.is_file() and plain(file) and not file.name.startswith("."):
                with file.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").digest()
                if digest in seen:
                    count += 1
                    size += file.stat().st_size
                seen.add(digest)
    print(f"散装素材中有 {count} 个同内容候选，共 {size} 字节。保留所有引用。")


def preview(path):
    if not plain(path) or not path.is_file():
        return ""
    try:
        with ZipFile(path) as archive:
            info = archive.getinfo("preview.png")
            if info.file_size > 256 * 1024:
                return ""
            data = archive.read(info)
        if (data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and
                all(0 < int.from_bytes(data[i:i+4], "big") <= 1024 for i in (16, 20))):
            return base64.b64encode(data).decode()
    except (KeyError, OSError, ValueError, BadZipFile, RuntimeError):
        pass
    return ""
