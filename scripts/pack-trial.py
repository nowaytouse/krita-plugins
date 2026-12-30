"""Bundle only our bridge, never any local resources."""
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

with ZipFile(Path(sys.argv[1]) / "Shelf-Trial.zip", "w") as archive:
    # Krita needs the directory entry. Freeze ZIP epoch and Unix modes on all hosts.
    for name in ("shelf_trial/", "shelf_trial.desktop", "shelf_trial/__init__.py"):
        entry = ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = (0o40755 << 16) | 0x10 if entry.is_dir() else 0o100644 << 16
        archive.writestr(entry, b"" if entry.is_dir() else (Path("trial") / name).read_bytes())
