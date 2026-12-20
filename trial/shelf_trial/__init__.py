"""The only action runs on an explicit user request inside Krita."""
from pathlib import Path
import json
import sqlite3
from contextlib import closing

from krita import Krita, Extension
from PyQt6.QtWidgets import QMessageBox


def trial(app, selection):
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


class ShelfTrial(Extension):
    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("shelf_trial", "Shelf 试画", "tools/scripts")
        action.triggered.connect(self.run)

    def run(self):
        app = Krita.instance()
        path = Path(app.getAppDataLocation()).parent/"krita-plugin-maintenance"/"shelf-trial.json"
        try:
            if path.is_symlink() or path.stat().st_size > 16384:
                raise ValueError("无效的试画请求。")
            trial(app, json.loads(path.read_bytes()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, sqlite3.Error) as exc:
            QMessageBox.warning(None, "Krita Shelf", f"请先在 Shelf 选择笔刷并点击试画。\n{exc}")


Krita.instance().addExtension(ShelfTrial(Krita.instance()))
