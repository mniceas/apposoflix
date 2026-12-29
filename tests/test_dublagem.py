"""Dublagem no idioma principal: existe? onde passa? há uma cópia dublada nos arquivos da pessoa? Obras e listas inventadas."""
import gzip
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QPoint

from apposoflix import app as A
from apposoflix import config, dubs
from apposoflix.naming import EpisodeKey
from apposoflix.tmdb import Work
from tests.harness import Bench, ffmpeg

SHOW = Work("serie", 9001, "Mirante", "展望台", 2012, animation=True, countries=["JP"],
            season_list=[(1, "Terra Firme", 26), (5, "Vento Sul", 38)])
FILM = Work("filme", 9002, "Kazemori", "風森", 1996, animation=True)
MAP = [{"mal_id": 1, "themoviedb_id": {"tv": 9001}, "season": {"tmdb": 1}},
       {"mal_id": 2, "themoviedb_id": {"tv": 9001}, "season": {"tmdb": 5}},
       {"mal_id": 3, "themoviedb_id": {"tv": 9001}, "season": {"tmdb": 5}, "episode_offset": {"tmdb": 24}},
       {"mal_id": 4, "themoviedb_id": {"movie": [9002]}}, {"mal_id": 5, "themoviedb_id": None}, {"mal_id": None, "themoviedb_id": {"tv": 7}}]
COUNTS = {"1": 3, "3": 2, "4": 1, "77": 5, "partial": [77]}


class Answer:
    def __init__(self, data):
        self.data = gzip.compress(json.dumps(data).encode())

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class ListaTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.asked = Path(t.name) / "d", []
        self.list = dubs.DubList(self.dir, "pt-br")
        self.online = True

        def urlopen(req, timeout=0):
            self.asked.append(req.full_url)
            if not self.online:
                raise OSError("sem internet")
            return Answer(MAP if "anime-list" in req.full_url else COUNTS)
        p = mock.patch.object(dubs.urllib.request, "urlopen", urlopen)
        p.start()
        self.addCleanup(p.stop)

    def test_temporada_em_partes_e_filme(self):
        s = self.list.sources
        self.assertEqual([s(SHOW, EpisodeKey(1, 5)), s(SHOW, EpisodeKey(5, 24)), s(SHOW, EpisodeKey(5, 25)), s(FILM, None)], [3, 0, 2, 1])
        self.assertIsNone(s(SHOW, EpisodeKey(2, 1)), "temporada fora do mapa: não sabe")
        self.assertIsNone(s(Work("serie", 9001, "x", animation=False), EpisodeKey(1, 1)), "só animação")
        self.assertNotIn("77", self.list.counts())
        self.assertEqual(len(self.asked), 2, "cada lista baixada uma vez só")
        self.assertFalse(any("9001" in u or "Mirante" in u for u in self.asked), "nada sobre a obra sai do computador")

    def test_lista_velha_sem_internet_ainda_serve(self):
        self.list.counts()
        old = time.time() - 30 * 86400
        os.utime(next(self.dir.glob("dublagens-*.json")), (old, old))
        self.online = False
        self.assertEqual(self.list.counts()["1"], 3)
        with self.assertRaises(dubs.DubError):
            self.list.counts(force=True)
        with self.assertRaises(dubs.DubError):
            dubs.DubList(self.dir / "nova", "pt-br").counts()

    def test_servicos_sem_repetir(self):
        self.assertEqual(dubs.services(["Netflix", "Netflix Standard with Ads", "Crunchyroll", "Crunchyroll Amazon Channel"]),
                         ["Netflix", "Crunchyroll"])


class MesmoVideoTest(unittest.TestCase):
    def same(self, path, work=SHOW, key=EpisodeKey(5, 31), names=("Mirante Part 6 - Vento Sul (Part 3)",)):
        return dubs.same_video(Path(path), work, key, list(names))

    def test_series(self):
        for p in ("/v/Mirante (2012) [tmdbid-9001]/Season 05/Mirante S05E31.mkv", "/d/Mirante S05E31 1080p DUAL.mkv",
                  "/d/[Grupo] Mirante - Vento Sul - 31 [1080p].mkv", "/d/Mirante Vento Sul 25-38/Mirante Vento Sul 31.mkv",
                  "/d/Mirante - 57.mkv"):
            self.assertTrue(self.same(p), p)
        for p in ("/v/Mirante (2012) [tmdbid-9001]/Season 05/Mirante S05E30.mkv", "/v/Outra [tmdbid-8]/Season 05/Mirante S05E31.mkv",
                  "/d/Mirante Z S05E31.mkv", "/d/Outra Obra S05E31.mkv", "/d/Mirante - Terra Firme - 31.mkv", "/d/Mirante - 31.mkv",
                  "/d/Mirante S01E31.mkv", "/d/Mirante.mkv"):
            self.assertFalse(self.same(p), p)

    def test_filmes(self):
        for p, want in (("/d/Kazemori (1996) 1080p.mkv", True), ("/d/Kazemori.1996.DUAL.1080p.BluRay.x264.mkv", True),
                        ("/d/Kazemori 2 (1999).mkv", False), ("/d/Kazemori (2020).mkv", False), ("/d/Kazemori S01E01.mkv", False)):
            self.assertEqual(self.same(p, FILM, None, ()), want, p)


def video(path, *langs):
    path.parent.mkdir(parents=True, exist_ok=True)
    args = ["-f", "lavfi", "-i", "testsrc=s=128x72:r=10:d=3"] + ["-f", "lavfi", "-i", "sine=440:d=3"] * len(langs) + ["-map", "0"]
    for i, l in enumerate(langs):
        args += ["-map", str(i + 1), f"-metadata:s:a:{i}", f"language={l}"]
    ffmpeg(*args, "-c:v", "mpeg4", "-c:a", "aac", str(path))


class AbaTest(unittest.TestCase):
    def setUp(self):
        self.b = b = Bench(self)
        self.dir, self.lib = b.root / "Mirante", b.root / "Animes"
        self.lib.mkdir()
        self.win = b.window()
        self.ws = self.win.ws
        self.win.settings.setValue("tmdb/chave", "x")
        b.tmdb.where_to_watch = lambda work, season, country: (["Netflix", "Netflix Standard with Ads"], "https://exemplo.invalid/assistir")
        self.n = 2
        for name, new in (("sources", lambda _s, work, key: self.n),):
            p = mock.patch.object(dubs.DubList, name, new)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(config, "dub_folders", lambda _s: [self.lib])
        p.start()
        self.addCleanup(p.stop)

    def open(self):
        self.ws.add_paths([str(self.dir)])
        self.b.wait(lambda: all(ep.dub is not None or not self.ws._lacks_dub(ep) for ep in self.ws.episodes) and self.ws.episodes
                    and not self.ws.meta_state and not self.ws.dub_queue)
        self.b.idle(self.ws)
        self.ws.table.selectRow(0)
        self.b.idle(self.ws)
        return self.ws.episodes

    def test_diz_se_existe_e_onde_passa(self):
        video(self.dir / "Mirante S01E01.mkv", "jpn")
        self.open()
        text = self.ws.info.dub.text()
        for part in ("Dublagem em português", "existe", "Netflix", "MyDubList", "JustWatch"):
            self.assertIn(part, text)
        self.assertNotIn("with Ads", text)
        self.assertNotIn("para juntar", self.status(0))
        self.assertEqual(config.dubs_status(self.win.settings)[0], "ok")

    def test_quem_ja_tem_dublagem_nao_ve_nada(self):
        video(self.dir / "Mirante S01E01.mkv", "jpn", "por")
        ep = self.open()[0]
        self.assertIsNone(ep.dub)
        self.assertTrue(self.ws.info.dub.isHidden())

    def test_desligado(self):
        self.win.settings.setValue("idiomas/dublagem", False)
        video(self.dir / "Mirante S01E01.mkv", "jpn")
        self.ws.add_paths([str(self.dir)])
        self.b.idle(self.ws)
        self.assertIsNone(self.ws.episodes[0].dub)
        self.assertEqual(self.ws.dub_queue, [])

    def status(self, row):
        return self.ws.table.item(row, A.COL_STATUS).text()

    def press(self, how):
        if how == "processar":
            for ep in self.ws.episodes:
                self.ws._mark(ep)
            self.b.answer(lambda box: box.reject(), self.b.button("Juntar a dublagem"))
            self.ws.start()                                          # Cancelar: nada acontece
            self.assertFalse(self.ws.busy())
            self.ws.start()
            self.assertFalse(self.ws.busy_muxing(), "junta primeiro; processa no próximo clique")
        elif how == "aviso":
            row = self.ws.message.actions_row
            next(w for w in (row.itemAt(i).widget() for i in range(row.count())) if w.text() == "Juntar a dublagem").click()
        else:
            self.ws.message.hide()                                   # fechou o aviso: sobra o botão direito
            class Menu(A.QMenu):
                def exec(menu, *_):
                    next(x for x in menu.actions() if x.text() == "Juntar a dublagem").trigger()
            self.ws.table.selectRow(0)
            with mock.patch.object(A, "QMenu", Menu):
                self.ws._episode_menu(QPoint(5, self.ws.table.rowViewportPosition(0) + 5))

    def test_junta_pelo_aviso(self):
        self.acha_a_copia_e_junta_so_o_audio("aviso")

    def test_processar_avisa_que_falta_juntar(self):
        self.acha_a_copia_e_junta_so_o_audio("processar")

    def test_junta_pelo_botao_direito(self):
        self.acha_a_copia_e_junta_so_o_audio("menu")

    def acha_a_copia_e_junta_so_o_audio(self, how):
        for n in (1, 2):
            video(self.dir / f"Mirante S01E0{n}.mkv", "jpn")
        old = self.lib / "Mirante (2024) [tmdbid-9001]" / "Season 01"
        video(old / "Mirante S01E01.mkv", "jpn", "eng", "por")
        video(old / "Mirante S01E02.mkv", "jpn")                    # sem dublagem: não serve
        a, b = self.open()
        self.assertEqual((a.dub.file, b.dub.file), (old / "Mirante S01E01.mkv", None))
        self.assertIn("Achei nos seus arquivos a dublagem em português de 1 vídeo", self.ws.message.full)
        self.assertTrue(self.ws.info.dub.isHidden(), "o painel é só de informações")
        self.assertIn("dublagem para juntar", self.status(a.row))
        self.assertNotIn("para juntar", self.status(b.row))
        self.press(how)
        self.b.idle(self.ws)
        self.assertEqual([(t.language, t.donor is not None) for t in a.tracks if t.kind == "audio"][0], ("jpn", False))
        new = [t for t in a.tracks if t.donor]
        self.assertEqual([(t.kind, t.default, t.path) for t in new], [("audio", True, old / "Mirante S01E01.mkv")])
        self.assertEqual([t for t in b.tracks if t.donor], [])
        self.assertNotIn("para juntar", self.status(a.row), "já juntou")

    def test_obra_corrigida_pergunta_de_novo(self):
        video(self.dir / "Mirante S01E01.mkv", "jpn")
        ep = self.open()[0]
        self.n = 0
        self.ws.fetch_metadata({id(ep): 9001}, [ep])
        self.b.wait(lambda: ep.dub is not None and ep.dub.sources == 0)
        self.b.idle(self.ws)
        self.assertIn("não consta na lista", self.ws.info.dub.text())


if __name__ == "__main__":
    unittest.main()
