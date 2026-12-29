"""Run with python -I -B tests/brush_variants.py on a trusted local fork build."""
import math
import sys
from dataclasses import dataclass
from unittest.mock import MagicMock, patch
from zipfile import ZipFile


@dataclass
class Preset:
    # Krita returns a fresh Resource wrapper. Equality compares resource IDs.
    resource_id: int

    def filename(self):
        return "ink.kpp"

    def name(self):
        return "Ink"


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
    resource_id = 1
    view.currentBrushPreset.side_effect = lambda: Preset(resource_id)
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
    docker.restore_button.setEnabled.assert_called_with(False)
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

    # Identical labels and filenames from two different resources.
    resource_id = 2
    docker.restore()
    view.setBrushSize.assert_not_called()
    docker.restore_button.setEnabled.assert_called_with(True)
    original_color = view.foregroundColor.return_value
    other_color = MagicMock()
    view.foregroundColor.return_value = other_color
    view.brushSize.return_value = 24
    view.brushRotation.return_value = 15
    view.paintingOpacity.return_value = 0.8
    view.paintingFlow.return_value = 0.4
    docker.trigger_mutate()
    resource_id = 1
    docker.trigger_mutate()
    docker.restore()
    view.setBrushSize.assert_called_once_with(1200)
    view.setBrushRotation.assert_called_with(30)
    view.setPaintingOpacity.assert_called_once_with(0)
    view.setPaintingFlow.assert_called_once_with(0)
    view.setForeGroundColor.assert_called_once_with(original_color)
    docker.restore_button.setEnabled.assert_called_with(True)
    resource_id = 2
    docker.restore()
    view.setBrushSize.assert_called_with(24)
    view.setBrushRotation.assert_called_with(15)
    view.setPaintingOpacity.assert_called_with(0.8)
    view.setPaintingFlow.assert_called_with(0.4)
    view.setForeGroundColor.assert_called_with(other_color)
    docker.restore_button.setEnabled.assert_called_with(False)

    view.foregroundColor.return_value = original_color
    for resource_id in range(docker.MAX_ORIGINALS):
        view.brushSize.return_value = 10 + resource_id
        docker.trigger_mutate()
    resource_id = docker.MAX_ORIGINALS
    view.brushSize.return_value = 42
    view.setBrushRotation.reset_mock()
    docker.trigger_mutate()
    view.setBrushRotation.assert_not_called()
    assert "restore" in view.showFloatingMessage.call_args.args[0].lower()
    resource_id = 0
    docker.trigger_mutate()
    view.setBrushRotation.assert_called_once()
    docker.restore()
    view.setBrushSize.assert_called_with(10)
    resource_id = docker.MAX_ORIGINALS
    docker.trigger_mutate()
    docker.restore()
    view.setBrushSize.assert_called_with(42)
    docker.canvasChanged(None)
    docker.restore_button.setEnabled.assert_called_with(False)
    resource_id = 1
    view.setBrushSize.reset_mock()
    docker.restore()
    view.setBrushSize.assert_not_called()
    # Reusing the same preset on the new canvas starts a fresh snapshot.
    view.brushSize.return_value = 72
    docker.trigger_mutate()
    docker.restore()
    view.setBrushSize.assert_called_once_with(72)
    docker.restore_button.setEnabled.assert_called_with(False)
    docker.update_rotation_mut(0)
    docker.update_fgc_value_mut(100)
    with patch.object(plugin["random"], "uniform", return_value=math.pi / 2):
        docker.trigger_mutate()
    color.setHsvF.assert_called_once_with(0.5, 0.5, 0.75, 0.75)
    view.setForeGroundColor.assert_called_with(krita.ManagedColor.fromQColor.return_value)
    docker.canvasChanged(None)
    window.activeView.return_value = None
    docker.trigger_mutate()
    docker.restore_button.setEnabled.assert_called_with(False)
    print("OK Brush Variants: zero sliders, repeat, independent presets, capacity, restore, color, canvas change")


if __name__ == "__main__":
    check(sys.argv[1] if len(sys.argv) > 1 else "target/dist/brush_variants-fork.zip")
