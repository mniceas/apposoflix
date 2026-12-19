"""Bibliotecas do Jellyfin: achar as pastas, sugerir o tipo e escolher para onde vai cada vídeo."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import config, shelves  # noqa: E402
from apposoflix.library import Identity  # noqa: E402
from apposoflix.shelves import Shelf  # noqa: E402
from apposoflix.tmdb import TMDB, Work  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "disco"
        for f in ("Animes/Kazemori/Season 01/Kazemori S01E01.mkv", "Filmes/Orla (1979)/Orla (1979).mkv",
                  "Séries/Mirante/S1/Mirante S01E01.mkv", "Coisas/Show X/X S01E01.mkv", "Coisas/Show X/X S01E02.mkv",
                  "Papéis/nota.txt", "$RECYCLE.BIN/a.mkv", "Recovery/b.mkv"):
            p = self.root / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
        (self.root / "Doramas").mkdir()
        shelves._LISTED.clear()


class AcharTest(Base):
    def test_pastas_e_tipos(self):
        got = {s.name: s.kind for s in shelves.find(self.root)}
        self.assertEqual(got, {"Animes": "anime", "Doramas": "dorama", "Filmes": "filme", "Séries": "serie",
                               "Coisas": "serie"})                    # sem nome conhecido: pelo conteúdo

    def test_escolheu_direto_uma_biblioteca(self):
        self.assertEqual(shelves.find(self.root / "Filmes"), [Shelf(self.root / "Filmes", "filme")])
        self.assertEqual(shelves.find(self.root / "Coisas"), [Shelf(self.root / "Coisas", "serie")])

    def test_nomes(self):
        for name, kind in (("TV Shows", "serie"), ("Movies", "filme"), ("K-Dramas", "dorama"), ("Drama", ""), ("The Truman Show", ""),
                           ("Filmes e Séries", ""), ("Meus filmes 4K", "filme"), ("Documentos", "")):
            self.assertEqual(shelves.kind_by_name(name), kind, name)

    def test_sugestao(self):
        self.assertEqual([s.name for s in shelves.suggest([self.root.parent, self.root])], ["Animes", "Doramas", "Filmes", "Séries"])
        self.assertEqual(shelves.suggest([self.root / "Papéis"]), [])


class EscolherTest(Base):
    def go(self, title, kind="serie", year=None, **work):
        w = Work(kind, 1, title, **work) if work else None
        got = shelves.route(shelves.find(self.root), Identity(kind, title, year), w)
        return got and got.name

    def test_pelo_tipo(self):
        self.assertEqual(self.go("Nova", countries=["US"]), "Coisas")           # a primeira de séries, na ordem da lista
        self.assertEqual(self.go("Frieren", countries=["JP"], animation=True), "Animes")
        self.assertEqual(self.go("Arcane", countries=["FR"], animation=True), "Coisas")
        self.assertEqual(self.go("Goblin", countries=["KR"]), "Doramas")
        self.assertEqual(self.go("Nuvens", "filme", countries=["JP"], animation=True), "Filmes")
        self.assertEqual(self.go("Sem TMDB", "filme"), "Filmes")

    def test_onde_a_obra_ja_esta(self):
        self.assertEqual(self.go("Kazemori"), "Animes")                          # mesmo sem TMDB
        self.assertEqual(self.go("Mirante"), "Séries")
        self.assertEqual(self.go("Título em Português", countries=["US"], original_title="Mirante"), "Séries")

    def test_mesmo_nome_outro_ano_nao_conta(self):
        (self.root / "Animes" / "Breu (1999)").mkdir()
        self.assertEqual(self.go("Breu", year=2019), "Coisas")
        self.assertEqual(self.go("Breu", year=1999), "Animes")

    def test_sem_biblioteca_do_tipo(self):
        only = [Shelf(self.root / "Séries", "serie"), Shelf(self.root / "Coisas", "manual")]
        anime = Work("serie", 1, "Frieren", countries=["JP"], animation=True)
        self.assertEqual(shelves.route(only, Identity("serie", "Frieren"), anime).name, "Séries")
        self.assertIsNone(shelves.route(only, Identity("filme", "Orla"), None))

    def test_tmdb_diz_pais_e_animacao(self):
        w = TMDB._work("serie", {"id": 1, "name": "x", "origin_country": ["JP"], "genres": [{"id": 16, "name": "Animação"}]})
        self.assertEqual((w.countries, w.animation), (["JP"], True))
        w = TMDB._work("filme", {"id": 1, "title": "x", "production_countries": [{"iso_3166_1": "KR"}]})
        self.assertEqual((w.countries, w.animation), (["KR"], False))


class JanelaTest(Base):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        from apposoflix import app as A, settings_ui as U
        self.A, self.U = A, U
        self.s = QSettings(str(self.root.parent / "t.conf"), QSettings.IniFormat)
        p = mock.patch("apposoflix.translate.model_sizes", lambda *_: {})
        p.start()
        self.addCleanup(p.stop)

    def wait(self, ok):
        from PySide6.QtTest import QTest
        for _ in range(800):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def test_sugestao_so_entra_se_aceitar(self):
        with mock.patch.object(self.U, "suggest", lambda: shelves.suggest([self.root])):
            d = self.U.SettingsDialog(None, self.s, "pastas")
            self.addCleanup(d.deleteLater)
            self.wait(lambda: not d.shelves.tip.isHidden() and d.check_btn.isEnabled())
        self.assertIn("Animes, Doramas, Filmes, Séries", d.shelves.tip_text.text())
        self.assertEqual(d.shelves.shelves(), [])
        d.shelves._use_suggestion()
        self.assertEqual(len(d.shelves.shelves()), 4)
        d.shelves._drop(d.shelves.rows[1])
        with mock.patch.object(self.U.QFileDialog, "getExistingDirectory", lambda *_: str(self.root)):
            d.shelves._scan()                                                    # só oferece as que faltam
        self.assertIn("Coisas, Doramas.", d.shelves.tip_text.text())
        d.save()
        self.assertEqual([(s.name, s.kind) for s in config.libraries(self.s)],
                         [("Animes", "anime"), ("Filmes", "filme"), ("Séries", "serie")])

    def test_escolher_na_aba(self):
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.probe import MediaInfo
        config.save_libraries(self.s, shelves.find(self.root))
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        v = self.root / "Kazemori S01E02.mkv"
        ep = self.A.Episode(Pair(v, episode_key(v.name)), MediaInfo(v), ident=Identity("serie", "Kazemori"))
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library"))
        self.assertEqual(ws.shelf.currentText(), "Automática")
        self.assertTrue(ws.out_dir_row.isHidden())
        self.assertEqual(ws.planned_output(ep).relative_to(self.root).parts[0], "Animes")
        ws.shelf.setCurrentIndex(ws.shelf.findText("Doramas"))
        ws._shelf_picked(0)
        self.assertEqual(ws.planned_output(ep).relative_to(self.root).parts[0], "Doramas")
        with mock.patch.object(self.A.QFileDialog, "getExistingDirectory", lambda *_: ""):
            ws.shelf.setCurrentIndex(ws.shelf.count() - 1)
            ws._shelf_picked(0)                                                  # desistiu: continua Doramas
        self.assertEqual(ws.shelf.currentText(), "Doramas")
        with mock.patch.object(self.A.QFileDialog, "getExistingDirectory", lambda *_: "/x"):
            ws.shelf.setCurrentIndex(ws.shelf.count() - 1)
            ws._shelf_picked(0)
        self.assertEqual((ws.shelf.currentText(), ws.out_dir.text()), ("Outra pasta…", "/x"))
        self.assertFalse(ws.out_dir_row.isHidden())


if __name__ == "__main__":
    unittest.main()
