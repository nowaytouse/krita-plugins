"""Package the Linux Shelf from this Cargo invocation only."""
import gzip
from pathlib import Path
import runpy
import sys
import subprocess
import tarfile
import tempfile

helpers = runpy.run_path(str(Path(__file__).with_name("stage-shelf.py")))
ROOT = Path("Krita Shelf")
OUTPUT = Path("target/Krita-Shelf-Linux.tar.gz")


def package(binaries):
    files = {ROOT/binary.name: binary for binary in binaries}
    resources = [Path(n) for n in ("plugins.json", "extras.json", "LICENSE")]
    resources += [helpers["PROCESSOR"]/"src"/name for name in ("host.py", "update.py", "bundles.py", "management.py")]
    resources += sorted(Path("patches").glob("*.patch"))
    files.update({ROOT/"Resources"/source: source for source in resources})
    helpers["check_path"](OUTPUT)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        subprocess.run([sys.executable, "-I", "-B", helpers["TRIAL_PACKER"], tmp], check=True)
        files[ROOT/"Shelf-Trial.zip"] = Path(tmp)/"Shelf-Trial.zip"
        staged = Path(tmp)/OUTPUT.name
        with gzip.GzipFile(str(staged), "wb", compresslevel=3, mtime=0) as stream, \
                tarfile.open(fileobj=stream, mode="w") as archive:
            for dest, source in sorted(files.items()):
                if dest.parent != ROOT:
                    helpers["check_path"](source)
                info = tarfile.TarInfo(dest.as_posix())
                info.mode = 0o755 if dest.name in helpers["BINS"] else 0o644
                info.size = source.stat().st_size
                with source.open("rb") as data:
                    archive.addfile(info, data)
        with tarfile.open(staged) as archive:
            if archive.getnames() != sorted(p.as_posix() for p in files):
                raise SystemExit("Incomplete Linux package")
        helpers["publish"]([(staged, OUTPUT)])


if __name__ == "__main__":
    if sys.platform != "linux" or sys.version_info < (3, 11):
        sys.exit("Run on Linux with Python 3.11+")
    helpers["check_path"](Path("target/debug"), directory=True)
    helpers["check_path"](Path("patches"), directory=True)
    package(helpers["build"](""))
    print(OUTPUT)
