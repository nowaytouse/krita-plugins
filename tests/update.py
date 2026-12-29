"""Exercise the update transaction without credentials, network or a real profile."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
from unittest.mock import Mock, patch
from zipfile import ZipFile

update = runpy.run_path("crates/processor/src/update.py")["update"]
scope = update.__globals__
bundles = scope["bundles"]
name = "sample.bundle"


def pack(path, body, md5=None, add=False):
    md5 = md5 or hashlib.md5(body, usedforsecurity=False).hexdigest()
    with ZipFile(path, "w") as z:
        z.writestr("mimetype", bundles["MEDIA"])
        z.writestr("paintoppresets/test.kpp", body)
        extra = ""
        if add:
            z.writestr("paintoppresets/other.kpp", b"new")
            checksum = hashlib.md5(b"new").hexdigest()
            extra = f'<m:file-entry m:full-path="paintoppresets/other.kpp" m:md5sum="{checksum}"/>'
        z.writestr("META-INF/manifest.xml", f"""
            <m:manifest xmlns:m="{bundles['NS']}">
              <m:file-entry m:full-path="/"/>
              <m:file-entry m:full-path="paintoppresets/test.kpp" m:md5sum="{md5}"/>
              {extra}
            </m:manifest>""")
    return scope["sha"](path)


def release(version, extra=None, metadata="Name=Ink\nServiceTypes=Krita/PythonPlugin\n"):
    with ZipFile("fork.zip", "w") as z:
        z.writestr("ORIGIN.txt", "Channel: fork\n")
        z.writestr("ink.desktop", f"[Desktop Entry]\n{metadata}X-KDE-Library=ink\n")
        z.writestr("ink/__init__.py", f"version = {version}")
        if extra:
            z.writestr(extra, b"")
    data = Path("fork.zip").read_bytes()
    files = [data, (hashlib.sha256(data).hexdigest()+"  ink-fork.zip\n").encode()]
    assets = [{"name": key, "id": i, "digest": "sha256:"+hashlib.sha256(files[i]).hexdigest()}
              for i, key in enumerate(["ink-fork.zip", "SHA256SUMS"])]
    return {"tag_name": f"v1.0.{version}", "assets": assets}, files


def api(endpoint, accept="", output=None):
    if endpoint.endswith("/latest"):
        return json.dumps(info)
    if "/contents/brushes.json" in endpoint:
        return json.dumps({name: item})
    if endpoint.endswith("/assets/99"):
        output.write(Path("new.bundle").read_bytes())
    else:
        output.write(files[int(endpoint.rsplit("/", 1)[1])])


def run():
    update(root, ["ink", "absent"])


def rejected():
    try:
        run()
    except (RuntimeError, ValueError):
        return
    raise AssertionError("Unexpected success")


with tempfile.TemporaryDirectory() as td, patch.dict(scope, api=api, running=lambda: False, write_blocker=lambda: ""):
    old_cwd = Path.cwd()
    os.chdir(td)
    try:
        root = Path(td)/"krita"
        plugins = root/"pykrita"
        plugins.mkdir(parents=True)
        item = {"kind": "release", "repo": "sample/brushes", "asset": 99,
                "sha256": pack(root/name, b"old")}
        Path("brushes.json").write_text(json.dumps({name: item}))
        info, files = release(1)
        Path("plugins.json").write_text(json.dumps({"ink": {"repo": "artist/ink", "upstream": "abc"}}))
        isolated = Path(td)/"fresh"/"krita"
        isolated.mkdir(parents=True)
        rc = isolated.parent/"kritarc"
        stale = b"[python]\nenable_ink=true\n[Keep]\nother=1"
        rc.write_bytes(stale)
        inventory = scope["inventory"]
        assert inventory(isolated, ["ink"], True)["rows"][0]["status"] == "absent"
        assert not list(isolated.iterdir())
        with patch.dict(scope, running=lambda: True):
            try:
                update(isolated, ["ink"], install=True, rc=rc)
                raise AssertionError("Installed while Krita was open")
            except (RuntimeError, ValueError) as err:
                assert "Close Krita" in str(err)
        # A failed readback must roll back both new files and the receipt.
        original_fingerprint = scope["fingerprint"]
        def fail_readback(path):
            if path.parent == isolated/"pykrita":
                raise RuntimeError("simulated readback failure")
            return original_fingerprint(path)
        with patch.dict(scope, fingerprint=fail_readback):
            try:
                update(isolated, ["ink"], install=True, rc=rc)
                raise AssertionError("Failed verification accepted")
            except (RuntimeError, ValueError) as err:
                assert "simulated" in str(err)
        assert not list((isolated/"pykrita").iterdir())
        assert not (isolated.parent/"krita-plugin-maintenance"/"installed.json").exists()
        assert rc.read_bytes() == stale
        desktop = isolated/"pykrita/ink.desktop"
        desktop.write_text("keep")
        try:
            update(isolated, ["ink"], install=True, rc=rc)
            raise AssertionError("Existing desktop overwritten")
        except (RuntimeError, ValueError) as err:
            assert "already exists" in str(err)
        assert desktop.read_text() == "keep"
        desktop.unlink()
        def blocked():
            try:
                update(isolated, ["ink"], install=True, rc=rc)
            except (ValueError, RuntimeError):
                assert not (isolated/"pykrita/ink").exists()
                assert not (isolated.parent/"krita-plugin-maintenance/installed.json").exists()
                return
            raise AssertionError("Unsafe installation accepted")
        for fields in ("Name=Ink\n", "ServiceTypes=Krita/PythonPlugin\n", "Name=Ink\nServiceTypes=Other\n"):
            info, files = release(1, metadata=fields)
            blocked()
        info, files = release(1)
        other = desktop.with_name("independent.desktop")
        single = desktop.with_suffix(".py")
        single.touch()
        other.write_text("[Desktop Entry]\nName=Ink\nServiceTypes=Krita/PythonPlugin\nX-KDE-Library=ink\n")
        blocked()
        other.unlink()
        blocked()
        single.unlink()
        prepare = scope["prepare_plugins"]
        def changed(*args, **kwargs):
            result = prepare(*args, **kwargs)
            rc.write_bytes(b"ResourceDirectory=elsewhere\n")
            return result
        with patch.dict(scope, prepare_plugins=changed):
            blocked()
        assert rc.read_bytes() == b"ResourceDirectory=elsewhere\n"
        rc.write_bytes(stale)
        def appeared(*args, **kwargs):
            result = prepare(*args, **kwargs)
            single.touch()
            return result
        with patch.dict(scope, prepare_plugins=appeared):
            blocked()
        single.unlink()
        def swapped(*args, **kwargs):
            result = prepare(*args, **kwargs)
            desktop.parent.rename(isolated/"previous")
            desktop.parent.mkdir()
            return result
        with patch.dict(scope, prepare_plugins=swapped):
            blocked()
        with patch.dict(scope, running=Mock(side_effect=[False, False, False, True])):
            blocked()
        assert rc.read_bytes() == stale
        update(isolated, ["ink"], install=True, rc=rc)
        assert rc.read_bytes() == stale.replace(b"=true", b"=false")
        rc.write_bytes(stale)
        assert inventory(isolated, ["ink"], False)["rows"][0]["status"] == "tracked"
        assert inventory(isolated, ["ink"], True)["rows"][0]["status"] == "current"
        info, files = release(2)
        assert inventory(isolated, ["ink"], True)["rows"][0]["status"] == "update"
        with patch.dict(scope, prepare_brushes=lambda *_: (_ for _ in ()).throw(AssertionError())):
            update(isolated, ["ink"], single=True, rc=rc)
        assert rc.read_bytes() == stale
        installed_py = isolated/"pykrita/ink/__init__.py"
        assert installed_py.read_text() == "version = 2"
        installed_py.write_text("# local edit")
        assert inventory(isolated, ["ink"], True)["rows"][0]["status"] == "local"
        update(isolated, ["ink"], single=True, rc=rc)
        assert installed_py.read_text() == "# local edit"
        info, files = release(1)
        scope["unpack"](Path("fork.zip"), plugins/"ink")
        published = info["assets"].pop(0)
        record = Path(td)/"krita-plugin-maintenance/installed.json"
        record.parent.mkdir()
        entry = {"files": scope["fingerprint"](plugins/"ink"), "version": [0, 0, 0],
                 "zip": scope["sha"](Path("fork.zip"))}
        record.write_text(json.dumps({"plugins": {"ink": entry}}))
        run()
        assert json.loads(record.read_text())["plugins"]["ink"] == entry
        info["assets"].append(published)
        run()
        assert json.loads(record.read_text())["plugins"]["ink"]["version"] == [1, 0, 1]
        info["assets"].pop()
        rejected()
        # A new release can repackage identical plugin files with new provenance.
        info, files = release(1, "NOTICE")
        info["tag_name"] = "v1.0.2"
        installed = (plugins/"ink/__init__.py").stat().st_ino
        with patch.dict(scope, running=lambda: True):
            run()
        assert (plugins/"ink/__init__.py").stat().st_ino == installed
        assert json.loads(record.read_text())["plugins"]["ink"]["version"] == [1, 0, 2]
        info, files = release(2)
        rejected()  # Different bytes under the same already adopted tag.
        info["tag_name"] = "v1.0.3"
        item["sha256"] = pack(Path("new.bundle"), b"new")
        py = plugins/"ink/__init__.py"
        with patch.dict(scope, running=lambda: True):
            rejected()
        assert py.read_text() == "version = 1"
        item["sha256"] = pack(Path("new.bundle"), b"new", "0"*32)
        rejected()
        assert py.read_text() == "version = 1"
        item["sha256"] = pack(Path("new.bundle"), b"new")
        rejected()  # A valid digest cannot authorize changing a brush stroke.
        assert py.read_text() == "version = 1"
        item["sha256"] = pack(Path("new.bundle"), b"old", add=True)
        with patch.dict(scope, sha=lambda p: "0"*64):
            rejected()
        assert py.read_text() == "version = 1"
        run()
        assert py.read_text() == "version = 2"
        assert (root/name).read_bytes() == Path("new.bundle").read_bytes()
        assert not (plugins/"absent").exists()
        run()
        info, files = release(4, "ink/../escape")
        rejected()
        assert not (root/"escape").exists()
        info, files = release(1)
        rejected()
        info, files = release(4)
        py.write_text("custom")
        (root/name).write_bytes(b"custom")
        run()
        assert py.read_text() == "custom" and (root/name).read_bytes() == b"custom"
        try:
            scope["replace"]([(Path("new.bundle"), root/name)], Path("backup"),
                             lambda: (_ for _ in ()).throw(ValueError("readback failed")))
        except ValueError:
            pass
        assert (root/name).read_bytes() == b"custom" and not Path("backup").exists()
    finally:
        os.chdir(old_cwd)
print("Update tests passed")
