"""Primeira vez salvando na biblioteca sem nenhuma cadastrada: o app procura e oferece as que achou."""
import unittest
from unittest import mock

from tests.harness import Bench

from apposoflix import config, shelves
from apposoflix.shelves import Shelf


class OfertaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.disk = self.b.root / "disco"
        for name in ("Séries", "Filmes", "Animes"):
            (self.disk / name).mkdir(parents=True)
        self.found = [Shelf(self.disk / "Séries", "serie"), Shelf(self.disk / "Filmes", "filme"), Shelf(self.disk / "Animes", "anime")]
        p = mock.patch.object(shelves, "suggest", lambda *a, **k: self.found)
        p.start()
        self.addCleanup(p.stop)

    def library_mode(self, ws):
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library"))
        ws._refresh_output_rows()

    def test_usar_as_achadas(self):
        ws = self.b.workspace()
        self.b.answer(self.b.button("Usar estas"))
        self.library_mode(ws)
        self.assertEqual([s.kind for s in config.libraries(ws.settings)], ["serie", "filme", "anime"])
        self.assertFalse(ws.shelf.isHidden())
        self.assertEqual(ws.shelf.itemText(0), "Automática")
        self.assertTrue(any("Achei estas bibliotecas" in d for d in self.b.dialogs))

    def test_mudar_abre_as_configuracoes(self):
        ws = self.b.workspace()
        wanted = []
        ws.settings_wanted.connect(wanted.append)
        self.b.answer(self.b.button("Mudar…"))
        self.library_mode(ws)
        self.b.wait(lambda: wanted, 5, "as Configurações")
        self.assertEqual(wanted, ["pastas"])
        self.assertEqual(len(config.libraries(ws.settings)), 3)

    def test_recusou_nao_pergunta_de_novo(self):
        ws = self.b.workspace()
        self.b.answer(self.b.button("Escolher uma pasta só"), lambda box: box.reject())     # e a janela de pasta
        self.library_mode(ws)
        self.assertEqual(config.libraries(ws.settings), [])
        asked = sum("Achei estas bibliotecas" in d for d in self.b.dialogs)
        ws2 = self.b.workspace()
        ws2.out_mode.setCurrentIndex(ws2.out_mode.findData("custom"))
        ws2._refresh_output_rows()
        self.library_mode(ws2)
        self.assertEqual(sum("Achei estas bibliotecas" in d for d in self.b.dialogs), asked)

    def test_ja_cadastradas_nao_pergunta(self):
        ws = self.b.workspace()
        config.save_libraries(ws.settings, self.found[:2])
        self.library_mode(ws)
        self.assertFalse(any("Achei estas bibliotecas" in d for d in self.b.dialogs))


if __name__ == "__main__":
    unittest.main()
