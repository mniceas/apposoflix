"""Documentação dentro do app."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import config, help_ui as H  # noqa: E402


class AjudaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_paginas_links_e_imagens_existem(self):
        pages = H.pages()
        self.assertEqual(tuple(pages), H.ORDER)
        self.assertEqual({H.page_file(n).name for n in pages}, {p.name for p in H.PAGES_DIR.glob("*.md")})
        for name, text in pages.items():
            for link in re.findall(r"\[\[(.+?)\]\]", text):
                self.assertIn(link, pages, name)
            for img in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
                self.assertTrue((H.PAGES_DIR / img).is_file(), f"{name}: {img}")

    def test_atalhos_da_pagina_sao_os_de_fabrica(self):
        text = H.pages()["Atalhos de teclado"]
        for _, _, label, keys in config.SHORTCUTS:
            row = next((x for x in text.splitlines() if x.startswith(f"| {label} |")), "")
            want = keys.replace("Return", "Enter").replace("Alt+Up", "Alt+↑").replace("Alt+Down", "Alt+↓")
            self.assertIn(f"`{want}`" if want else "sem atalho", row, label)

    def test_navegar_e_procurar(self):
        from PySide6.QtCore import QUrl
        d = H.HelpWindow()
        self.addCleanup(d.deleteLater)
        self.assertIn("Por onde começar", d.view.toPlainText())
        d._link(QUrl("pagina:" + QUrl.toPercentEncoding("Dúvidas e problemas").data().decode()))
        self.assertEqual(d.current, "Dúvidas e problemas")
        self.assertIn("D%C3%BAvidas-e-problemas", bytes(d.web_url().toEncoded()).decode())
        d.search.setText("taxa de quadros")
        self.assertEqual(d.current, "Buscar e sincronizar legendas")
        self.assertEqual(d.view.textCursor().selectedText(), "taxa de quadros")
        d.search.setText("xyzabc")
        self.assertFalse(d.nothing.isHidden())
        with mock.patch.object(H.QDesktopServices, "openUrl") as opened:
            d._link(QUrl("https://ollama.com"))
        opened.assert_called_once()

    def test_menu_ajuda(self):
        from PySide6.QtCore import QSettings
        from apposoflix import app as A
        with tempfile.TemporaryDirectory() as tmp:
            s = QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat)
            with mock.patch.object(A, "QSettings", lambda *_: s):
                w = A.MainWindow()
            self.addCleanup(w.deleteLater)
            texts = [a.text() for a in w.help_btn.menu().actions() if not a.isSeparator() and a.isVisible()]
            self.assertEqual(texts, ["Documentação", "Atalhos de teclado", "Wiki na internet", "Novidades desta versão",
                                     "Relatar um erro…", "Sobre o ApposoFlix"])
            self.assertIsNone(w.tabs.cornerWidget())           # "Nova aba" só na barra (e Ctrl+T)
            w.actions_by_name["nova_aba"].trigger()
            self.assertEqual(w.tabs.count(), 2)
            w.actions_by_name["ajuda"].trigger()
            first = w.help
            self.assertTrue(first.isVisible())
            w.actions_by_name["ajuda"].trigger()
            self.assertIs(w.help, first)
            with mock.patch.object(A, "ReportDialog") as report:
                w.actions_by_name["relatar"].trigger()
            report.return_value.exec.assert_called_once()


if __name__ == "__main__":
    unittest.main()
