"""Run with python -I -B tests/brush_variants.py on a trusted local fork build."""
import math
import sys
from unittest.mock import MagicMock, patch
from zipfile import ZipFile


def check(path):
    with ZipFile(path) as package:
        code = package.read("brush_variants/__init__.py")

    qt = MagicMock()
    qt.QLocale.system.return_value.name.return_value = "en_US"
    krita = MagicMock()
    krita.Extension = type("Extension", (), {"__init__": lambda self, parent: None})
    krita.DockWidget = type("DockWidget", (), {"setWindowTitle": MagicMock(), "setWidget": MagicMock()})
    modules = dict.fromkeys(("PyQt6", "PyQt6.QtGui", "PyQt6.QtWidgets", "PyQt6.QtCore"), qt)
    modules["krita"] = krita
    plugin = {}
    with patch.dict(sys.modules, modules), patch("builtins.i18n", str, create=True):
        exec(code, plugin)

    app = krita.Krita.instance()
    window = app.activeWindow()
    view = window.activeView()
    docker = plugin["MutatorDocker"]()
    window.qwindow.return_value.findChild.return_value = docker
    extension = app.addExtension.call_args.args[0]
    extension.createActions(window)
    action = window.createAction.return_value
    app.action.return_value = action
    action.trigger.side_effect = action.triggered.connect.call_args.args[0]
    preset = view.currentBrushPreset()
    preset.filename.return_value = "a"
    preset.name.return_value = "Ink"
    view.brushSize.return_value = 1200
    view.brushRotation.return_value = 30
    view.paintingOpacity.return_value = 0
    view.paintingFlow.return_value = 0
    color = view.foregroundColor.return_value.colorForCanvas.return_value
    color.hueF.return_value = color.saturationF.return_value = color.valueF.return_value = 0.5
    color.alphaF.return_value = 0.75

    for key in ("size", "rotation", "opacity", "flow", "fgc_hue", "fgc_saturation", "fgc_value"):
        getattr(docker, "update_" + key + "_mut")(0)
    docker.trigger_mutate()
    assert docker.original is None
    docker.update_rotation_mut(50)
    with patch.object(plugin["random"], "uniform", return_value=math.pi / 2):
        docker.trigger_mutate()
        view.setBrushRotation.assert_called_once_with(120)
        view.brushRotation.return_value = 120
        docker.trigger_mutate()
        view.setBrushRotation.assert_called_with(210)
    view.setBrushSize.assert_not_called()
    view.setPaintingOpacity.assert_not_called()
    view.setPaintingFlow.assert_not_called()
    view.setForeGroundColor.assert_not_called()
    view.foregroundColor.return_value.colorForCanvas.assert_not_called()

    preset.filename.return_value = "b"
    docker.restore()
    view.setBrushSize.assert_not_called()
    assert docker.original is not None
    preset.filename.return_value = "a"
    docker.restore()
    view.setBrushSize.assert_called_once_with(1200)
    view.setBrushRotation.assert_called_with(30)
    view.setPaintingOpacity.assert_called_once_with(0)
    view.setPaintingFlow.assert_called_once_with(0)
    view.setForeGroundColor.assert_called_once_with(view.foregroundColor.return_value)
    assert docker.original is None
    docker.restore_button.setEnabled.assert_called_with(False)
    docker.trigger_mutate()
    assert docker.original is not None
    docker.canvasChanged(None)
    assert docker.original is None
    docker.update_rotation_mut(0)
    docker.update_fgc_value_mut(100)
    with patch.object(plugin["random"], "uniform", return_value=math.pi / 2):
        docker.trigger_mutate()
    color.setHsvF.assert_called_once_with(0.5, 0.5, 0.75, 0.75)
    view.setForeGroundColor.assert_called_with(krita.ManagedColor.fromQColor.return_value)
    docker.canvasChanged(None)
    window.activeView.return_value = None
    docker.trigger_mutate()
    assert docker.original is None
    print("OK Brush Variants: zero sliders, repeat, preset mismatch, restore, canvas change")


if __name__ == "__main__":
    check(sys.argv[1] if len(sys.argv) > 1 else "target/dist/brush_variants-fork.zip")
