"""Identificação de filme × série (relatório da 0.6.3): filme com "6CH" ou número de quem subiu não vira episódio,
resultado do TMDB com nome nada parecido não é aceito, e a janela "Qual é este título?" busca pelo nome do arquivo."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix.library import identify  # noqa: E402
from apposoflix.match import Pair  # noqa: E402
from apposoflix.naming import EpisodeKey, episode_key  # noqa: E402
from apposoflix.tmdb import Work, looks_like  # noqa: E402

SERIES = [Work("serie", 7, "Cofre de Cromo", "Tresor aus Chrom", 2019)]
MOVIES = [Work("filme", 40, "Kazemori", "Kazemori", 2019), Work("filme", 41, "Kazemori Returns", "", 2023)]


class FakeTMDB:
    def __init__(self):
        self.calls = []

    def search(self, kind, query, year=None):
        self.calls.append((kind, query, year))
        return list(SERIES if kind == "serie" else MOVIES)

    def find(self, kind, title, year=None):
        from apposoflix.tmdb import TMDB
        return TMDB.find(self, kind, title, year)

    def season_names(self, show_id):
        return {}

    def episode_groups(self, show_id):
        return []

    def season_translations(self, show_id, seasons):
        return {}

    def details(self, kind, id_):
        return next(w for w in SERIES + MOVIES if w.id == id_ and w.kind == kind)

    def season(self, show_id, season):
        return []

    def image(self, path, size="w342"):
        return None


class ParecidoTest(unittest.TestCase):
    def test_nome_parecido(self):
        self.assertTrue(looks_like(MOVIES[0], "Kazemori"))
        self.assertTrue(looks_like(Work("filme", 1, "Até o Último Farol", "Lighthouse"), "Ate o ultimo farol"))
        self.assertFalse(looks_like(SERIES[0], "Kazemori"))
        self.assertFalse(looks_like(None, "Kazemori"))


class MetadadosTest(unittest.TestCase):
    def run_worker(self, eps):
        from apposoflix.app import MetadataWorker
        got = []
        w = MetadataWorker(FakeTMDB(), [eps])
        w.done.connect(lambda *a: got.append(a))
        w.work()
        return got[0]

    def test_serie_com_nome_nada_parecido_vira_filme(self):
        from apposoflix.app import Episode
        video = Path("/x/Kazemori S01E06.mkv")        # um número que parecia episódio
        ep = Episode(Pair(video, EpisodeKey(None, 6)), ident=identify(video, EpisodeKey(None, 6)))
        self.assertEqual(ep.ident.kind, "serie")
        eps, work, *_ = self.run_worker([ep])
        self.assertEqual((work.kind, work.id), ("filme", 40))

    def test_varios_episodios_nunca_viram_filme(self):
        from apposoflix.app import Episode
        eps = [Episode(Pair(Path(f"/x/Kazemori/Kazemori - 0{n}.mkv"), EpisodeKey(None, n)),
                       ident=identify(Path(f"/x/Kazemori/Kazemori - 0{n}.mkv"), EpisodeKey(None, n))) for n in (1, 2)]
        _, work, *_ = self.run_worker(eps)
        self.assertEqual(work.kind, "serie")

    def test_filme_corrigido_perde_o_episodio(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix.app import Episode, Workspace
        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat))
            video = Path(tmp) / "Kazemori S01E06.mkv"
            ep = Episode(Pair(video, EpisodeKey(1, 6)), ident=identify(video, EpisodeKey(1, 6)))
            ws.episodes = [ep]
            ws._render = lambda e: None
            ws._metadata_done([ep], MOVIES[0], {}, None, "")
            self.assertIsNone(ep.pair.key)
            self.assertEqual((ep.ident.kind, ep.ident.tmdb_id), ("filme", 40))


class JanelaQualTituloTest(unittest.TestCase):
    def test_troca_para_filme_busca_pelo_nome_do_arquivo(self):
        from PySide6.QtWidgets import QApplication
        from apposoflix.app import IdentifyDialog
        from apposoflix.library import Identity
        QApplication.instance() or QApplication([])
        client = FakeTMDB()
        wrong = Identity("serie", "Cofre de Cromo", 2019, 7)          # o que o TMDB tinha dado, errado
        dlg = IdentifyDialog(None, client, wrong, {"serie": "Kazemori 2019", "filme": "Kazemori 2019"})
        self.assertEqual(dlg.query.text(), "Kazemori 2019", "o texto vem do arquivo, não do título errado")
        dlg.kind.setCurrentIndex(1)
        self.assertEqual(client.calls[-1], ("filme", "Kazemori", 2019), "trocar para Filme busca de novo")
        self.assertEqual(dlg.chosen(), ("filme", 40))


class NomesTest(unittest.TestCase):
    def test_filmes_de_release(self):
        for name in ("Kazemori.2019.1080p.WEB-DL.6CH.x264.DUAL-WWW.SITE.TV.mkv",
                     "Kazemori (2019) BrRip 1080p Dual Audio - 1046.mkv"):
            ident = identify(Path(name), episode_key(name))
            self.assertEqual((ident.kind, ident.title, ident.year), ("filme", "Kazemori", 2019), name)


class BuscaDeLegendaTest(unittest.TestCase):
    def test_nome_para_buscar_no_site(self):
        from apposoflix.app import Episode, search_name
        from apposoflix.library import Identity
        ep = Episode(Pair(Path("/x/a.mkv"), None), ident=Identity("filme", "Kazemori", 2001))
        ep.work = Work("filme", 1, "Clube do Vento", "風森足球", 2001)
        self.assertEqual(search_name(ep), "Clube do Vento", "título em ideogramas não acha nada no site")
        ep.work = Work("filme", 1, "Clube do Vento", "Kazemori Fútbol", 2001)
        self.assertEqual(search_name(ep), "Kazemori Fútbol")


class OndeVaiTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix import config
        from apposoflix.app import Workspace
        from apposoflix.shelves import Shelf
        QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name) / "Media Server"
        for d in ("SÉRIE", "FILMES", "Downloads"):
            (self.main / d).mkdir(parents=True)
        settings = QSettings(str(Path(tmp.name) / "t.conf"), QSettings.IniFormat)
        config.save_libraries(settings, [Shelf(self.main / "SÉRIE", "serie"), Shelf(self.main / "FILMES", "filme")])
        self.ws = Workspace(settings)

    def ep(self, video, kind="filme"):
        from apposoflix.app import Episode
        from apposoflix.library import Identity
        return Episode(Pair(video, None), ident=Identity(kind, "Kazemori", 2016, 40))

    def test_verificar_filme_que_estava_em_series_vai_para_filmes(self):
        from apposoflix.library import Identity
        video = self.main / "SÉRIE" / "Kazemori.2019.mkv"
        self.ws.fix_roots = {video: self.main / "SÉRIE"}
        self.assertEqual(self.ws._library_root(self.ep(video), Identity("filme", "Kazemori", 2016, 40)), self.main / "FILMES")
        self.assertEqual(self.ws._library_root(self.ep(video), Identity("serie", "Kazemori", 2016, 40)), self.main / "SÉRIE")

    def test_pasta_antiga_so_se_for_da_obra(self):
        from apposoflix.plan import Options
        out = self.main / "FILMES" / "Kazemori (2016) [tmdbid-40]" / "Kazemori (2016).mkv"
        opt = Options(output_mode="library", replace_original=True)
        old = self.main / "FILMES" / "Kazemori 2017 (1080p)" / "Kazemori.2017.mkv"
        self.assertEqual(self.ws._tidy_root(self.ep(old), out, opt), self.main / "FILMES")
        loose = self.main / "Downloads" / "Kazemori.2017.mkv"
        self.assertIsNone(self.ws._tidy_root(self.ep(loose), out, opt), "a pasta de downloads nunca")
        self.assertIsNone(self.ws._tidy_root(self.ep(old), out, Options(output_mode="library")), "sem trocar o original, nada")


class BibliotecaNaAbaTest(OndeVaiTest):
    def test_aba_nova_comeca_em_automatica(self):
        """Relatório: um filme aparecia com “Biblioteca: Séries”, a última escolhida em outra aba."""
        from PySide6.QtCore import QSettings
        from apposoflix.app import Workspace
        s = self.ws.settings
        s.setValue("saida/out_mode", "library")
        s.setValue("saida/out_dir_jellyfin", str(self.main / "SÉRIE"))
        ws = Workspace(s)
        self.assertEqual(ws.shelf.currentText(), "Automática")
        ws.out_dir.setText(str(self.main / "SÉRIE"))
        ws.mode_dirs["library"] = str(self.main / "SÉRIE")
        ws.save_settings()
        self.assertEqual(s.value("saida/out_dir_jellyfin"), "", "uma biblioteca da lista não vira padrão")
        s.setValue("saida/out_dir_jellyfin", "/outra/pasta")
        self.assertEqual(Workspace(s).mode_dirs["library"], "/outra/pasta", "“Outra pasta…” continua lembrada")

    def test_escolheu_series_para_um_filme(self):
        from apposoflix.app import Episode
        from apposoflix.library import Identity
        from apposoflix.match import Pair
        from apposoflix.probe import MediaInfo
        ws = self.ws
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library"))
        ws._refresh_output_rows()
        ws.shelf.setCurrentIndex(ws.shelf.findData(str(self.main / "SÉRIE")))
        ws._shelf_picked(0)
        video = self.main / "Downloads" / "Kazemori.1996.mkv"
        ep = Episode(Pair(video, None), ident=Identity("filme", "Kazemori", 1996, 40))
        ep.info = MediaInfo(video)
        ws.episodes, ws.current = [ep], ep
        ws._show_target()
        self.assertEqual(ws.planned_output(ep).parent.parent, self.main / "FILMES")
        self.assertIn("vai para “FILMES”", ws.shelf_note.text())
        self.assertEqual(ws.tree.names[0], "FILMES", "a árvore mostra a biblioteca de verdade")


if __name__ == "__main__":
    unittest.main()


class TemporadaPeloTMDBTest(unittest.TestCase):
    """Série com várias temporadas, arquivo sem a temporada no nome."""
    WORK = Work("serie", 70, "Aventuras de Kazemori", "風森の冒険", 2012,
                season_list=[(1, "Primeira Viagem", 26), (2, "As Ilhas", 48), (3, "O Farol", 39), (4, "Vento Sul", 39)])
    NAMES = {1: ["Primeira Viagem", "Old Blood"], 2: ["As Ilhas", "Crusaders"], 3: ["Diamante", "Diamond"],
             4: ["Vento Sul", "South Wind"]}
    OTHERS = {1: ["Premier Voyage"], 2: ["Le Isole"], 3: ["ダイヤモンド"], 4: ["Vento Meridionale", "南の風", "Viento del Sur"]}

    def keys(self, *names):
        from apposoflix.app import Episode, MetadataWorker
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.tmdb import season_by_name, season_by_number
        client = FakeTMDB()
        client.season_names = lambda _id: self.NAMES
        client.season_translations = lambda _id, _n: self.OTHERS
        eps = [Episode(Pair(Path(n), episode_key(Path(n)))) for n in names]
        got = MetadataWorker(client, [eps])._seasons(self.WORK, eps, season_by_name, season_by_number)
        return [got[id(e)].label() if got.get(id(e)) else ("?" if id(e) in got else None) for e in eps]

    def test_pelo_nome_da_parte(self):
        self.assertEqual(self.keys("/a/Aventuras de Kazemori - South Wind/Kazemori - South Wind - 05.mkv",
                                   "/a/Aventuras de Kazemori/Kazemori Vento Sul - 06.mkv"), ["S04E05", "S04E06"])

    def test_pelo_nome_em_outra_lingua(self):
        self.assertEqual(self.keys("/a/Kazemori - Vento Meridionale/Kazemori - Vento Meridionale - 05.mkv",
                                   "/a/風森の冒険 南の風/風森の冒険 南の風 06.mkv"), ["S04E05", "S04E06"])

    def test_pelo_nome_japones_em_letras_latinas(self):
        try:
            import pykakasi  # noqa: F401
        except ImportError:
            self.skipTest("pykakasi não instalado (vem no RPM e no Flatpak; rodando do código: pip install pykakasi)")
        self.assertEqual(self.keys("/a/Kazemori no Bouken - Minami no Kaze/Kazemori no Bouken - Minami no Kaze - 07.mkv"),
                         ["S04E07"])

    def test_numeracao_corrida(self):
        self.assertEqual(self.keys("/a/Aventuras de Kazemori/Aventuras de Kazemori - 118.mkv"), ["S04E05"])

    def test_na_duvida_fica(self):
        self.assertEqual(self.keys("/a/Aventuras de Kazemori/Aventuras de Kazemori - 05.mkv"), ["?"], "não sabe: avisa")

    def test_making_of_nao_ganha_do_filme(self):
        from apposoflix.tmdb import best_match
        extra = Work("filme", 1, "Unexpected Tours: The Making of Harbor Godmothers", "", 2004, votes=0)
        film = Work("filme", 2, "Madrinhas do Porto", "港のゴッドマザーズ", 2003, votes=1632)
        self.assertIs(best_match([extra, film], "Harbor Godmothers", None), film)
        self.assertIs(best_match([extra, film], "Harbor Godmothers Making Of", None), extra)

    def test_nome_sem_ova_e_sem_a_parte(self):
        from apposoflix.tmdb import TMDB
        client = FakeTMDB()
        client.search = lambda kind, q, year=None: [MOVIES[0]] if q == "Kazemori" else []
        self.assertEqual(TMDB.find(client, "filme", "Kazemori - OVA")[1], "Kazemori")
        self.assertEqual(TMDB.find(client, "filme", "Kazemori - Minami no Kaze")[1], "Kazemori")

    def test_episodio_que_nao_existe_avisa(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix.app import Episode, Workspace
        from apposoflix.match import Pair
        from apposoflix.naming import EpisodeKey
        from apposoflix.tmdb import EpisodeInfo
        QApplication.instance() or QApplication([])
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat))
            ep = Episode(Pair(Path(tmp) / "Kazemori - 30.mkv", EpisodeKey(None, 30)), status="pronto")
            ws.episodes = [ep]
            show = Work("serie", 7, "Cofre de Cromo", "", 2019, season_list=[(1, "Temporada 1", 12)])
            ws._metadata_done([ep], show, {(1, n): EpisodeInfo(1, n) for n in range(1, 13)}, None, "", {})
            self.assertIn("S01E30 não existe no TMDB", ep.not_found)
            self.assertIn("vai até o 12", ws._info_cell(ep)[0])
            ws.deleteLater()


class NumeracaoDoTMDBTest(unittest.TestCase):
    def test_temporadas_juntas_no_tmdb(self):
        from apposoflix.tmdb import renumber
        groups = [{1: [(1, i) for i in range(1, 13)], 2: [(1, i) for i in range(13, 25)]}]
        known = {(1, i) for i in range(1, 25)}
        self.assertEqual(renumber(groups, [(1, 5), (2, 1), (2, 12)], known), {(2, 1): (1, 13), (2, 12): (1, 24)})
        self.assertIsNone(renumber(groups, [(1, 5), (3, 1)], known), "não explica todos: não mexe")
        other = [{1: [(1, i) for i in range(2, 14)], 2: [(1, i) for i in range(14, 25)]}]
        self.assertIsNone(renumber(other, [(1, 5), (2, 1)], known), "mudaria quem já batia: não serve")


class SoASegundaTemporadaTest(unittest.TestCase):
    def test_pasta_s2_sozinha_vira_a_numeracao_do_tmdb(self):
        from apposoflix.app import Episode, MetadataWorker
        from apposoflix.match import Pair
        from apposoflix.naming import EpisodeKey
        from apposoflix.tmdb import EpisodeInfo
        show = Work("serie", 7, "Cofre de Cromo", "", 2024, season_list=[(1, "Temporada 1", 24)])
        client = FakeTMDB()
        client.search = lambda kind, q, year=None: [show]
        client.details = lambda kind, id_: show
        client.season = lambda sid, n: [EpisodeInfo(1, e) for e in range(1, 25)] if n == 1 else []
        client.episode_groups = lambda sid: [{1: [(1, i) for i in range(1, 13)], 2: [(1, i) for i in range(13, 25)]}]
        eps = [Episode(Pair(Path(f"/a/Cofre de Cromo/S2/Cofre de Cromo S2 - {n:02}.mkv"), EpisodeKey(2, n)),
                       ident=__import__("apposoflix.library", fromlist=["x"]).Identity("serie", "Cofre de Cromo", None))
               for n in (1, 12)]
        out = []
        w = MetadataWorker(client, [eps])
        w.done.connect(lambda e, work, episodes, poster, err, keys: out.append(keys))
        w.work()
        self.assertEqual([out[0][id(e)].label() for e in eps], ["S01E13", "S01E24"])
