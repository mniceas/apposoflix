import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class VariasPastasTest(unittest.TestCase):
    def test_escolhe_varias_pastas_com_ctrl(self):
        from PySide6.QtCore import QSettings, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QTreeView
        from apposoflix.app import Workspace
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            for n in "ABCD":
                (Path(tmp) / f"Filme {n}").mkdir()
            settings = QSettings(str(Path(tmp) / "teste.conf"), QSettings.IniFormat)
            settings.setValue("last_dir", tmp)
            ws = Workspace(settings)
            got = []
            ws.add_paths = lambda paths: got.extend(sorted(Path(p).name for p in paths))
            dlg = ws._folders_dialog()
            ws._folders_dialog = lambda: dlg
            dlg.show()
            view = dlg.findChild(QTreeView, "treeView")

            def row_of(name):
                model, root = view.model(), view.rootIndex()
                return next((i for i in (model.index(r, 0, root) for r in range(model.rowCount(root)))
                             if i.data() == name), None)

            for _ in range(300):                      # a lista é lida e ordenada aos poucos
                QTest.qWait(10)
                if all(row_of(f"Filme {n}") for n in "ABCD"):
                    break
            QTest.qWait(200)
            for i, name in enumerate(("Filme A", "Filme B", "Filme D")):
                QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.ControlModifier if i else Qt.NoModifier,
                                 view.visualRect(row_of(name)).center())
            dlg.exec = lambda: (dlg.accept(), dlg.result())[1]
            ws.open_folders()
            self.assertEqual(got, ["Filme A", "Filme B", "Filme D"])
            self.assertEqual(settings.value("last_dir"), tmp)


if __name__ == "__main__":
    unittest.main()
