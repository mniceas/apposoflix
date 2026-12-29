"""Escolher o idioma do aplicativo nas Configurações e os idiomas de legenda da primeira abertura."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402

from apposoflix import config, i18n  # noqa: E402
from tests.harness import Bench  # noqa: E402


class PrimeiraVezTest(unittest.TestCase):
    def languages(self, system, **stored):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "system_language", lambda: system):
            s = QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat)
            for k, v in stored.items():
                s.setValue(k.replace("__", "/"), v)
            config.first_languages(s)
            return config.subtitle_languages(s)

    def test_pelo_sistema(self):
        self.assertEqual(self.languages("pt"), ["pt-br", "eng"])
        self.assertEqual(self.languages("en"), ["eng"])
        self.assertEqual(self.languages("es"), ["spa", "eng"])
        self.assertEqual(self.languages("xx"), ["eng"])

    def test_quem_ja_usava_nao_muda(self):
        self.assertEqual(self.languages("en", janela__versao_vista="0.6.16"), ["pt-br", "eng"])
        self.assertEqual(self.languages("en", idiomas__legendas="jpn, eng"), ["jpn", "eng"])


class TrocarTest(unittest.TestCase):
    def test_trocar_oferece_reiniciar(self):
        from PySide6.QtWidgets import QDialogButtonBox
        from apposoflix import update_ui
        b = Bench(self)
        w = b.window()
        choose = lambda: str(w.settings.value(i18n.KEY, "") or "pt")  # noqa: E731

        def pick(dlg):
            dlg.app_language.setCurrentIndex(dlg.app_language.findData("en"))
            dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
        with mock.patch.object(b.A, "choose", choose), mock.patch.object(update_ui, "reopen") as reopen:
            b.answer(pick, b.button("Depois"))
            w.open_settings("geral")
            self.assertEqual(w.settings.value(i18n.KEY), "en")
            reopen.assert_not_called()
            self.assertTrue(w.isVisible())
            b.answer(lambda dlg: dlg.accept())                 # abrir e fechar de novo não pergunta outra vez
            w.open_settings("geral")
            self.assertTrue(w.isVisible())
            w.settings.setValue(i18n.KEY, "")
            b.answer(pick, b.button("Reiniciar agora"))
            w.open_settings("geral")
            reopen.assert_called_once()
            self.assertFalse(w.isVisible())

    def test_ambiente_do_sistema_ao_reabrir(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "x"}), mock.patch.object(i18n, "LANG", "en"):
            i18n.desktop_language()
            self.assertEqual(os.environ["LANGUAGE"], "en_US")
            self.assertEqual(i18n.clean_env().get("LANGUAGE"), i18n._ORIGINAL)
        from PySide6.QtCore import QLocale
        QLocale.setDefault(QLocale.system())


if __name__ == "__main__":
    unittest.main()
