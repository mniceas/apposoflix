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

    def test_volta_com_as_mesmas_pastas(self):
        from apposoflix import update_ui
        from tests.harness import video
        b = Bench(self)
        a = video(b.root / "Mirante" / "Season 01" / "Mirante S01E01.mkv")
        c = video(b.root / "Filmes" / "Nora.Vidal.2001.1080p.WEB-DL.mkv")
        w = b.window()
        w.ws.add_paths([str(a.parent)])
        w.new_tab([str(c)])
        w.new_tab()
        for ws in w.workspaces():
            b.idle(ws)
        w.tabs.setCurrentIndex(1)
        with mock.patch.object(update_ui, "reopen") as reopen:
            b.answer(b.button("Reiniciar agora"))             # uma pergunta só: ela já diz o que se perde
            w._offer_restart()
            reopen.assert_called_once()
        self.assertFalse(w.isVisible(), b.dialogs)
        new = b.window()
        new.restore_tabs()
        for ws in new.workspaces():
            b.idle(ws)
        self.assertEqual([[ep.pair.video for ep in ws.episodes] for ws in new.workspaces()], [[a], [c]])
        self.assertEqual(new.tabs.currentIndex(), 1)
        other = b.window()
        other.restore_tabs()                                   # vale uma vez só
        self.assertEqual([ws.episodes for ws in other.workspaces()], [[]])

    def test_nao_reabre_o_que_e_antigo_ou_sumiu(self):
        import json
        import tempfile
        from pathlib import Path
        from apposoflix import comeback
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x" / "reabrir.json"
            comeback.save(f, [[]])
            self.assertFalse(f.exists(), "nada aberto, nada a guardar")
            comeback.save(f, [["/nao/existe"], [d]], 1)
            self.assertEqual(comeback.take(f), ([[d]], 0))
            self.assertFalse(f.exists())
            comeback.save(f, [[d]])
            f.write_text(json.dumps(json.loads(f.read_text()) | {"quando": 1}))
            self.assertEqual(comeback.take(f), ([], 0))
            for bad in ("", "[]", '{"quando": "x"}'):
                f.write_text(bad)
                self.assertEqual(comeback.take(f), ([], 0), bad)

    def test_ambiente_do_sistema_ao_reabrir(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "x"}), mock.patch.object(i18n, "LANG", "en"):
            i18n.desktop_language()
            self.assertEqual(os.environ["LANGUAGE"], "en_US")
            self.assertEqual(i18n.clean_env().get("LANGUAGE"), i18n._ORIGINAL)
        from PySide6.QtCore import QLocale
        QLocale.setDefault(QLocale.system())


if __name__ == "__main__":
    unittest.main()
