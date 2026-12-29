import hashlib
from pathlib import Path
from zipfile import ZipFile


def release(version, extra=None, metadata="Name=Ink\nServiceTypes=Krita/PythonPlugin\n"):
    with ZipFile("fork.zip", "w") as z:
        z.writestr("ORIGIN.txt", "Channel: fork\n")
        z.writestr("a_ink.desktop", f"[Desktop Entry]\n{metadata}X-KDE-Library=a_ink\n")
        z.writestr("a_ink/__init__.py", f"version = {version}")
        if extra:
            z.writestr(extra, b"")
    data = Path("fork.zip").read_bytes()
    files = [data, (hashlib.sha256(data).hexdigest()+"  a_ink-fork.zip\n").encode()]
    assets = [{"name": key, "id": i, "digest": "sha256:"+hashlib.sha256(files[i]).hexdigest()}
              for i, key in enumerate(["a_ink-fork.zip", "SHA256SUMS"])]
    return {"tag_name": f"v1.0.{version}", "assets": assets}, files
