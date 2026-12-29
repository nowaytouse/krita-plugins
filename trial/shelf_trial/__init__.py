"""Trial and host confirmation run only on explicit user requests."""
from pathlib import Path
import json
from contextlib import closing

from krita import Krita, Extension
from PyQt6.QtWidgets import QMessageBox


def trial(app, selection):
    # Some official AppImages ship sqlite3 without the _sqlite3 extension.
    # Never skip the preset identity check or block unrelated host consent.
    try:
        import sqlite3
    except ImportError as error:
        raise ValueError("当前 Krita 缺少 SQLite 支持，无法安全核验试画笔刷。") from error
    try:
        verified_trial(app, selection, sqlite3)
    except sqlite3.Error as error:
        raise ValueError("无法核验笔刷数据库，请在 Krita 检查资源。") from error


def verified_trial(app, selection, sqlite3):
    window = app.activeWindow()
    preset = app.resources("preset").get(selection["name"])
    if not window or not preset or preset.filename() != selection["filename"]:
        raise ValueError("没有找到匹配的笔刷，请刷新 Shelf 并重新选择。")
    # Krita exposes presets by name, without a storage ID. Check the live
    # index before creating a document, even when the filename still matches.
    path = Path(app.getAppDataLocation())/"resourcecache.sqlite"
    expected = selection.get("md5sum")
    if not expected or path.is_symlink() or not path.is_file():
        raise ValueError("无法确认笔刷版本，请刷新 Shelf 并重新选择。")
    with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        rows = db.execute("""
            SELECT DISTINCT r.md5sum FROM resources r
            JOIN resource_types t ON r.resource_type_id=t.id
            JOIN storages s ON r.storage_id=s.id
            WHERE t.name='paintoppresets' AND r.name=? AND r.filename=?
              AND r.status=1 AND r.temporary=0 AND s.active=1 LIMIT 2
        """, (selection["name"], selection["filename"])).fetchall()
    if rows != [(expected,)]:
        raise ValueError("同名笔刷存在冲突或内容已变化，请在 Krita 检查资源并刷新 Shelf。")
    doc = app.createDocument(1280, 800, "Shelf · 试画", "RGBA", "U8", "", 144.0)
    if not doc:
        raise ValueError("无法新建试画画布。")
    view = window.addView(doc)
    if not view:
        doc.close()
        raise ValueError("无法打开试画画布。")
    window.showView(view)
    view.setCurrentBrushPreset(preset)
    actual = view.currentBrushPreset()
    if not actual or actual.name() != preset.name() or actual.filename() != preset.filename():
        raise ValueError("Krita 未能切换到选定预设，请检查资源库。")


def identity(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def confirm_host(app):
    """Explicit one-use consent. Never invoked when the extension loads."""
    from PyQt6.QtCore import QCoreApplication, QStandardPaths, qVersion
    import os
    import sys
    import tempfile
    import time

    root = Path(app.getAppDataLocation())
    state = root.parent/"krita-plugin-maintenance"
    ticket = state/"shelf-once.json"
    for path in (root, *root.parents, state, ticket):
        if path.is_symlink() or (os.name == "nt" and os.path.lexists(path)
                                and path.lstat().st_file_attributes & 1024):
            raise ValueError("Linked maintenance directory")
    if ticket.exists():
        ticket.unlink()
        QMessageBox.information(None, "Shelf", "Previous permission removed. Run again to confirm a new change.")
        return
    if sys.platform not in ("win32", "linux") or any(
            k in os.environ for k in ("FLATPAK_ID", "SNAP", "APPX_PACKAGE_FAMILY_NAME")):
        raise ValueError("Unsupported host")
    version = app.version()
    if not version.startswith("6.") or not qVersion().startswith("6.") or sys.version_info.major != 3:
        raise ValueError("Krita 6 with PyQt6 required")
    rc = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation))/"kritarc"
    exe = Path(QCoreApplication.applicationFilePath()).resolve(strict=True)
    binary = Path(os.environ.get("APPIMAGE", str(exe)))
    mount = os.environ.get("APPDIR", "")
    kind = "appimage" if "APPIMAGE" in os.environ else "native"
    if kind == "appimage" and (not mount or any(os.path.lexists(str(binary)+s) for s in (".home", ".config"))):
        raise ValueError("Portable AppImage profiles are read-only")
    if not rc.is_file() or not root.is_dir() or not binary.is_file():
        raise ValueError("Start Krita with a saved, standard profile first.")
    answer = QMessageBox.question(None, "Shelf · One plugin change",
        f"Krita {version} · PyQt6\n{binary}\nResources: {root}\nSettings: {rc}\n\n"
        "Check About and Open Resource Folder. Is this profile used ONLY by this Krita 6 installation? "
        "Choose No for shared, portable or uncertain profiles. Allow one plugin operation for 3 minutes?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
    if answer != QMessageBox.StandardButton.Yes:
        return
    data = dict(exclusive=True, version=version, qt=6, python=3, pid=os.getpid(), created=time.time(),
                root=str(root), rc=str(rc), directory=identity(root)[:2], binary=str(binary),
                image=identity(binary), exe=str(exe), kind=kind, mount=mount)
    state.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=state, delete=False) as output:
        output.write(json.dumps(data).encode())
    Path(output.name).replace(ticket)
    QMessageBox.information(None, "Shelf",
        "Keep Krita open. Refresh Shelf and choose one plugin operation. "
        "Then save your work and close Krita normally. Run this action again to revoke.")


class ShelfTrial(Extension):
    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("shelf_trial", "Shelf 试画", "tools/scripts")
        action.triggered.connect(self.run)
        import sys
        if sys.platform in ("linux", "win32"):
            grant = window.createAction("shelf_allow_once", "Shelf · Allow / revoke one change", "tools/scripts")
            grant.triggered.connect(self.confirm)

    def confirm(self):
        try:
            confirm_host(Krita.instance())
        except (OSError, ValueError, RuntimeError):
            QMessageBox.warning(None, "Shelf", "Cannot confirm this profile. No new permission granted.")

    def run(self):
        app = Krita.instance()
        path = Path(app.getAppDataLocation()).parent/"krita-plugin-maintenance"/"shelf-trial.json"
        try:
            if path.is_symlink() or path.stat().st_size > 16384:
                raise ValueError("无效的试画请求。")
            trial(app, json.loads(path.read_bytes()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            QMessageBox.warning(None, "Krita Shelf", f"请先在 Shelf 选择笔刷并点击试画。\n{exc}")


Krita.instance().addExtension(ShelfTrial(Krita.instance()))
