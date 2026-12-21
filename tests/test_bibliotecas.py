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
        shelves._NAMED.clear()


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

    def test_lugares_incluem_pasta_de_servidor_na_pasta_pessoal(self):
        home = self.root.parent
        for d in ("Jellyfin Server Media/SÉRIE", "Jellyfin Server Media/FILMES", "Documentos"):
            (home / d).mkdir(parents=True)
        with mock.patch.object(Path, "home", return_value=home):
            places = shelves.places()
        self.assertIn(home / "Jellyfin Server Media", places)
        self.assertNotIn(home / "Documentos", places)
        self.assertEqual([s.name for s in shelves.suggest([home / "Jellyfin Server Media"])], ["FILMES", "SÉRIE"])

    def test_variacoes_de_nome(self):
        for name, kind in (("Doramas Coreanos", "dorama"), ("Asian Dramas", "dorama"), ("Animes Antigos", "anime"),
                           ("Novelas", "serie"), ("TV Shows", "serie"), ("Filmes Infantis", "filme"),
                           ("Filmes de Anime", "filme_anime"), ("Anime Movies", "filme_anime"),
                           ("Desenhos", shelves.CONTENT), ("Animações", shelves.CONTENT), ("Kids", shelves.CONTENT),
                           ("Documentários", shelves.CONTENT), ("Filmes e Séries", ""), ("Documentos", ""), ("Mangá", "")):
            self.assertEqual(shelves.library_name(name), kind, name)

    def test_desenhos_pelo_conteudo(self):
        main = self.root.parent / "Servidor"
        for f in ("SÉRIE/x", "FILMES/y", "Desenhos/Farolito/Season 01/Farolito S01E01.mkv", "Desenhos/Farolito/Season 01/Farolito S01E02.mkv",
                  "Documentários/Mares (2001)/Mares (2001).mkv"):
            (main / f).parent.mkdir(parents=True, exist_ok=True)
            (main / f).touch()
        got = {s.name: s.kind for s in shelves.find(main)}
        self.assertEqual(got, {"SÉRIE": "serie", "FILMES": "filme", "Desenhos": "serie", "Documentários": "filme"})
        self.assertEqual(shelves.refine(main, Identity("serie", "Farolito")), main / "Desenhos", "a obra já está lá")

    def test_filme_de_anime(self):
        libs = [Shelf(self.root / "Filmes", "filme"), Shelf(self.root / "Animes", "filme_anime"), Shelf(self.root / "Séries", "serie")]
        anime = Work("filme", 1, "Nuvens", countries=["JP"], animation=True)
        other = Work("filme", 2, "Ventos", countries=["US"], animation=True)
        chinese = Work("filme", 3, "Lanterna", countries=["CN"], animation=True)
        self.assertEqual(shelves.route(libs, Identity("filme", "Lanterna"), chinese), self.root / "Filmes", "filme animado chinês: Filmes")
        self.assertEqual(shelves.route(libs, Identity("filme", "Nuvens"), anime), self.root / "Animes")
        self.assertEqual(shelves.route(libs, Identity("filme", "Ventos"), other), self.root / "Filmes")
        self.assertTrue(shelves.fits("filme_anime", Identity("filme", "x")))
        self.assertFalse(shelves.fits("filme_anime", Identity("serie", "x")))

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
        self.assertEqual(self.go("Baleia do Vale", countries=["CN"], animation=True), "Animes", "desenho chinês também é anime")
        self.assertEqual(self.go("Rio Sul", countries=["KR"], animation=True), "Animes")
        self.assertEqual(self.go("Goblin", countries=["KR"]), "Doramas")
        self.assertEqual(self.go("Nuvens", "filme", countries=["JP"], animation=True), "Filmes")
        self.assertEqual(self.go("Sem TMDB", "filme"), "Filmes")

    def test_onde_a_obra_ja_esta(self):
        self.assertEqual(self.go("Kazemori"), "Animes")                          # mesmo sem TMDB
        self.assertEqual(self.go("Mirante"), "Séries")
        self.assertEqual(self.go("Título em Português", countries=["US"], original_title="Mirante"), "Séries")

    def test_titulo_com_dois_pontos_e_pasta_com_codigo(self):
        """O TMDB diz "Obra: Subtítulo", a pasta tem "Obra - Subtítulo (2025) [tmdbid-N]": é a mesma, mesmo sendo de outro tipo."""
        (self.root / "Animes" / "Cais Azul - Retorno (2025) [tmdbid-777]").mkdir()
        self.assertEqual(self.go("Cais Azul: Retorno", year=2025, countries=["US"]), "Animes")
        (self.root / "Animes" / "Outro Nome (2020) [tmdbid-888]").mkdir()
        got = shelves.route(shelves.find(self.root), Identity("serie", "Nome Traduzido", 2020, 888), Work("serie", 888, "x", countries=["US"]))
        self.assertEqual(got.name, "Animes", "pelo código do TMDB")

    def test_mesmo_nome_outro_ano_nao_conta(self):
        (self.root / "Animes" / "Breu (1999)").mkdir()
        self.assertEqual(self.go("Breu", year=2019), "Coisas")
        self.assertEqual(self.go("Breu", year=1999), "Animes")

    def test_pasta_escolhida_com_series_e_filmes_dentro(self):
        """Relatório da 0.6.3: escolheu a pasta principal ("Jellyfin Server Media" com SÉRIE e FILMES) e a série caiu nela."""
        main = self.root.parent / "Media Server"
        for d in ("SÉRIE", "FILMES"):
            (main / d).mkdir(parents=True)
        self.assertEqual(shelves.refine(main, Identity("serie", "Cofre")), main / "SÉRIE")
        self.assertEqual(shelves.refine(main, Identity("filme", "Kazemori")), main / "FILMES")
        self.assertEqual(shelves.refine(main / "FILMES", Identity("serie", "Cofre")), main / "SÉRIE", "escolheu FILMES, mas é série")
        self.assertEqual(shelves.refine(main / "FILMES", Identity("filme", "Kazemori")), main / "FILMES")
        self.assertEqual(shelves.refine(self.root / "Papéis", Identity("serie", "Cofre")), self.root / "Papéis")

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
