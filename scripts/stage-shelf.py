"""Build and stage both Shelf executables and their shared resources."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

BINS = ("krita-shelf", "krita-plugins")
PROCESSOR = Path("crates/processor")
TRIAL_PACKER = Path(__file__).absolute().with_name("pack-trial.py")


def build(suffix):
    # Use the workspace target used by Smart Build, even under a shared Cargo
    # environment. A configured build.target can still add a triple subdirectory.
    messages = subprocess.check_output([
        "cargo", "build", "--locked", "--features", "store", "--bins",
        "--target-dir", "target", "--message-format=json-render-diagnostics",
    ])
    artifacts = {}
    finished = []
    for line in messages.splitlines():
        item = json.loads(line)
        if item["reason"] == "build-finished":
            finished.append(item["success"])
        if item["reason"] != "compiler-artifact" or not item["executable"]:
            continue
        target = item["target"]
        name = target["name"]
        if target["kind"] != ["bin"] or name not in BINS:
            continue
        path = Path(item["executable"])
        if (name in artifacts or Path(item["manifest_path"]).resolve() != PROCESSOR.resolve() / "Cargo.toml"
                or path.name != name + suffix or path.is_symlink() or not path.is_file()
                or path.stat().st_size == 0 or not (suffix or os.access(path, os.X_OK))):
            raise SystemExit(f"Invalid or ambiguous Cargo output for {name}")
        artifacts[name] = path
    if finished != [True]:
        raise SystemExit("Cargo did not confirm a successful build")
    if artifacts.keys() != set(BINS):
        raise SystemExit("Cargo did not report both Shelf executables")
    folders = {p.parent.resolve() for p in artifacts.values()}
    target_dir = Path("target").resolve()
    if folders != {target_dir / "debug"}:
        version = subprocess.check_output(["cargo", "-vV"], text=True)
        host = next((s[6:] for s in version.splitlines() if s.startswith("host: ")), None)
        if not host or folders != {target_dir / host / "debug"}:
            raise SystemExit("Expected one native Shelf build. Check CARGO_BUILD_TARGET and build.target")
    return artifacts.values()


def check_path(path, *, directory=False):
    # Inspect ancestors in order without following symlinks or Windows junctions.
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            return
        if directory or component != path:
            valid = stat.S_ISDIR(info.st_mode)
        else:
            valid = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        if not valid or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SystemExit(f"Unsafe Shelf path: {component}")


def publish(prepared):
    # Keep a private copy of each old file until the entire set is in place.
    # A running Shelf executable can prevent a later replacement on Windows.
    backup = Path(tempfile.mkdtemp(dir="target", prefix=".shelf-rollback-"))
    changed = []
    failed = []
    try:
        for staged, dest in prepared:
            check_path(dest)
            previous = backup / dest.relative_to("target") if dest.exists() else None
            if previous is not None:
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, previous)
            identity = staged.stat()
            staged.replace(dest)
            changed.append((dest, previous, identity))
    except BaseException as error:
        for dest, previous, identity in reversed(changed):
            try:
                check_path(dest)
                current = dest.stat()
                if (not os.path.samestat(current, identity) or current.st_size != identity.st_size
                        or current.st_mtime_ns != identity.st_mtime_ns):
                    raise OSError(f"Shelf output changed during rollback: {dest}")
                if previous is not None:
                    previous.replace(dest)
                else:
                    dest.unlink()
            except (OSError, SystemExit) as failure:
                failed.append(f"{dest}: {failure}")
        if failed:
            error.add_note(f"Rollback incomplete. Previous files kept in {backup}: {failed}")
        raise
    finally:
        if not failed:
            shutil.rmtree(backup)


def windows_archive(prepared, root, path):
    """Only package verified staging inputs, never leftover files in the app directory."""
    with ZipFile(path, "x") as archive:
        for staged, dest in sorted(prepared, key=lambda pair: pair[1].as_posix()):
            info = ZipInfo(dest.relative_to(root.parent).as_posix())
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            with staged.open("rb") as source, archive.open(info, "w") as output:
                shutil.copyfileobj(source, output)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise SystemExit("Invalid Windows Shelf archive")


def stage(windows):
    check_path(Path("target/debug"), directory=True)
    check_path(Path("patches"), directory=True)
    binaries = build(".exe" if windows else "")
    root = Path("target/Krita Shelf" if windows else "target/Krita Shelf.app/Contents")
    executables = root if windows else root / "MacOS"
    resources = root / "Resources"
    patches = sorted(Path("patches").glob("*.patch"))
    if not patches:
        raise SystemExit("Missing Shelf patches")
    sources = [PROCESSOR / "src" / name for name in ("host.py", "update.py", "management.py", "bundles.py", "assets.py")]
    inputs = [Path("plugins.json"), Path("extras.json"), Path("brushes.json"), Path("LICENSE"), *patches, *sources]
    copies = [(binary, executables / binary.name) for binary in binaries]
    copies.extend((path, resources / path) for path in inputs)

    # Include the files subsequently written by the platform packaging scripts.
    for source in [*inputs, Path("trial/shelf_trial.desktop"), Path("trial/shelf_trial/__init__.py")]:
        check_path(source)
    for _, dest in copies:
        check_path(dest)
    trial = (root if windows else Path("target")) / "Shelf-Trial.zip"
    check_path(trial)
    if not windows:
        check_path(root / "Info.plist")
        check_path(root / "_CodeSignature/CodeResources")

    # Prepare outside the app. Copy errors leave the old files untouched.
    # Replacement is atomic per file, not across an entire signed bundle.
    with tempfile.TemporaryDirectory(dir="target", prefix=".shelf-") as temp:
        prepared = []
        for source, dest in copies:
            staged = Path(temp) / str(len(prepared))
            shutil.copy2(source, staged)
            prepared.append((staged, dest))
        subprocess.run([sys.executable, "-I", "-B", TRIAL_PACKER, temp], check=True)
        archive = Path(temp) / trial.name
        check_path(archive)
        with ZipFile(archive) as package:
            if not package.namelist() or package.testzip() is not None:
                raise SystemExit("Invalid Shelf trial package")
        prepared.append((archive, trial))
        if windows:
            bundle = Path("target/Krita-Shelf-Windows.zip")
            check_path(bundle)
            staged = Path(temp) / bundle.name
            windows_archive(prepared, root, staged)
            prepared.append((staged, bundle))
        for _, dest in prepared:
            dest.parent.mkdir(parents=True, exist_ok=True)
        publish(prepared)


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("Shelf packaging requires Python 3.11+ on PATH.")
    if sys.platform not in ("darwin", "win32"):
        sys.exit("Shelf requires macOS or Windows")
    try:
        stage(sys.platform == "win32")
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
