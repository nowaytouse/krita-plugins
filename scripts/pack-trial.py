"""Bundle only our bridge, never any local resources."""
from pathlib import Path
import sys
from zipfile import ZipFile

with ZipFile(Path(sys.argv[1])/"Shelf-Trial.zip", "w") as archive:
    archive.mkdir("shelf_trial/")  # Krita looks for an explicit module directory entry.
    for name in ("shelf_trial.desktop", "shelf_trial/__init__.py"):
        archive.write(Path("trial")/name, name)
