"""Exercise the reviewed fork's canvas callbacks without a Qt event loop."""
import ast
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile


class PickerLifecycle(unittest.TestCase):
    def test_detach_timer_and_reattach(self):
        with ZipFile("target/dist/pigment_o-fork.zip") as package:
            source = package.read("pigment_o/picker_docker.py")
        picker = next(node for node in ast.parse(source).body
                      if isinstance(node, ast.ClassDef) and node.name == "Picker_Docker")
        # Only exercise these two methods. Importing the module would register a real docker.
        methods = [node for node in picker.body if isinstance(node, ast.FunctionDef)
                   and node.name in {"canvasChanged", "Krita_Read"}]
        callbacks = {}
        exec(compile(ast.Module(body=methods, type_ignores=[]), "picker_docker.py", "exec"), callbacks)
        active = Mock(side_effect=AssertionError("read during canvas teardown"))
        panel = Mock()
        dock = SimpleNamespace(kwrite=False, Document_Active=active, Panel_Document=panel,
                               Document_None=lambda: {"n_uid": None}, kdocument=active.return_value)
        for canvas in (None, Mock(view=lambda: None)):
            callbacks["canvasChanged"](dock, canvas)
            callbacks["Krita_Read"](dock)
            active.assert_not_called()
            panel.assert_not_called()
            self.assertIsNone(dock.kdocument["n_uid"])
            self.assertIsNone(dock.kview)

        active.side_effect = None
        active.return_value = {"n_uid": 1}
        canvas = Mock()
        callbacks["canvasChanged"](dock, canvas)
        active.assert_called_once_with()
        panel.assert_called_once_with(active.return_value)
        self.assertIs(dock.kview, canvas.view.return_value)
        self.assertIs(dock.kcanvas, canvas)


if __name__ == "__main__":
    unittest.main()
