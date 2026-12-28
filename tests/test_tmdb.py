import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from apposoflix.tmdb import TMDB, TMDBError, best_match

SEEN = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        SEEN.append((u.path, q, self.headers.get("Authorization")))
        if q.get("api_key") == "ruim":
            return self._send(401, {})
        if u.path == "/3/search/tv":
            body = {"results": [
                {"id": 1, "name": "Outra Coisa", "first_air_date": "2001-01-01", "vote_count": 3},
                {"id": 112, "name": "Nora Vidal e os Lampiões", "original_name": "Nora Vidal and the Lanterns",
                 "first_air_date": "2023-12-19", "vote_count": 900, "poster_path": "/p.jpg"}]}
        elif u.path == "/3/tv/112":
            body = {"id": 112, "name": "Nora Vidal e os Lampiões", "first_air_date": "2023-12-19",
                    "genres": [{"name": "Aventura"}], "number_of_seasons": 3, "vote_average": 7.3,
                    "external_ids": {"imdb_id": "tt123", "tvdb_id": 456}}
        elif u.path == "/3/tv/112/season/3":
            body = {"episodes": [{"episode_number": 5, "name": "O Labirinto", "overview": "…"}]}
        elif u.path == "/img/w342/p.jpg":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"JPEG")
            return
        else:
            return self._send(404, {})
        self._send(200, body)

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class TMDBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def client(self, key, cache=None):
        return TMDB(key, cache_dir=cache, base=self.base + "/3/", images=self.base + "/img/")

    def test_busca_detalhes_temporada_e_cache(self):
        with tempfile.TemporaryDirectory() as d:
            c = self.client("k" * 32, Path(d))
            res = c.search("serie", "Nora Vidal and the Lanterns", 2023)
            w = best_match(res, "Nora Vidal and the Lanterns", 2023)
            self.assertEqual(w.id, 112)
            full = c.details("serie", 112)
            self.assertEqual((full.year, full.seasons, full.imdb_id, full.tvdb_id), (2023, 3, "tt123", 456))
            self.assertEqual(c.season(112, 3)[0].name, "O Labirinto")
            self.assertEqual(c.image("/p.jpg"), b"JPEG")
            n = len(SEEN)
            c.search("serie", "Nora Vidal and the Lanterns", 2023)     # do cache, sem pedir de novo
            self.assertEqual(len(SEEN), n)
            self.assertEqual(SEEN[0][1]["language"], "pt-BR")
            self.assertFalse(any("k" * 32 in p.name for p in Path(d).iterdir()))   # chave não vai para o disco

    def test_token_vai_no_cabecalho(self):
        self.client("eyJtoken").search("serie", "x")
        path, q, auth = SEEN[-1]
        self.assertEqual(auth, "Bearer eyJtoken")
        self.assertNotIn("api_key", q)

    def test_chave_ruim(self):
        with self.assertRaises(TMDBError):
            self.client("ruim").search("filme", "x")


class TituloLegivelTest(unittest.TestCase):
    """Sem título em português, o TMDB devolve o original: vale o inglês. Obras inventadas."""

    def client(self, english="Glass Harbor", alternative=(), language="pt-BR"):
        from unittest import mock
        t = TMDB("chave", language=language)
        asked = []

        def get(path, **q):
            asked.append((path, q.get("language")))
            if path.endswith("alternative_titles"):
                return {"titles": [{"iso_3166_1": c, "title": n} for c, n in alternative]}
            title = english if q.get("language") == "en-US" else "硝子の港"
            one = {"id": 7, "title": title, "original_title": "硝子の港", "release_date": "2003-05-01"}
            other = {"id": 8, "title": "Porto", "original_title": "Porto"}
            return {"results": [one, other]} if path.startswith("search") else one
        patch = mock.patch.object(t, "_get", get)
        patch.start()
        self.addCleanup(patch.stop)
        return t, asked

    def test_ingles_no_lugar_do_japones(self):
        t, _ = self.client()
        w = t.details("filme", 7)
        self.assertEqual((w.title, w.original_title), ("Glass Harbor", "硝子の港"))
        self.assertEqual([w.title for w in t.search("filme", "Glass Harbor")], ["Glass Harbor", "Porto"])

    def test_sem_ingles_vale_o_alternativo(self):
        t, _ = self.client(english="硝子の港", alternative=[("JP", "Garasu no Minato"), ("JP", "ガラス"), ("US", "Harbor of Glass")])
        self.assertEqual(t.details("filme", 7).title, "Harbor of Glass")
        t, _ = self.client(english="硝子の港")
        self.assertEqual(t.details("filme", 7).title, "硝子の港", "sem nenhum, fica o original")

    def test_quem_le_japones_fica_com_ele(self):
        t, asked = self.client(language="ja-JP")
        self.assertEqual(t.details("filme", 7).title, "硝子の港")
        self.assertEqual(len(asked), 1)


class TituloOriginalTest(unittest.TestCase):
    """O original aparece no painel de informações e na aba, só quando é outro."""

    def open(self, name):
        from .harness import Bench, video
        b = Bench(self)
        w = b.window()
        w.ws.add_paths([str(video(b.root / "Downloads" / name))])
        b.idle(w.ws)
        w.ws.table.selectRow(0)
        b.idle(w.ws)
        return w

    def test_mostra_quando_e_diferente(self):
        w = self.open("Kazemori.1996.1080p.BluRay.x264.mkv")
        self.assertEqual((w.ws.info.original.text(), w.ws.info.original.isHidden()), ("風森", False))
        self.assertEqual(w.tabs.tabText(0), "Kazemori (1996) · 風森")
        self.assertIn("Título original: 風森", w.tabs.tabToolTip(0))
        self.assertNotIn("風森", str(w.ws.planned_output(w.ws.episodes[0])), "o nome do arquivo não muda")

    def test_igual_nao_repete(self):
        w = self.open("Nora.Vidal.2001.1080p.mkv")
        self.assertTrue(w.ws.info.original.isHidden())
        self.assertEqual(w.tabs.tabText(0), "Nora Vidal (2001)")


class TermosTest(unittest.TestCase):
    """O que os termos da API do TMDB pedem (conferidos em 2026-12-19)."""

    def test_nada_do_tmdb_vai_para_a_traducao(self):
        from types import SimpleNamespace
        from apposoflix.app import TranslateWorker
        from apposoflix.library import Identity
        from apposoflix.match import Pair
        from apposoflix.naming import EpisodeKey
        ep = SimpleNamespace(pair=Pair(Path("/v/Minha Serie (2020)/S1/Minha Serie S01E01.mkv"), EpisodeKey(1, 1)),
                             ident=Identity("serie", "Título do TMDB", 2020, 9), work=SimpleNamespace(overview="sinopse", original_title="X"),
                             ep_info=SimpleNamespace(overview="sinopse"))
        scene = TranslateWorker([], Path("/tmp"), "m", None).scene(ep)
        self.assertEqual((scene.title, scene.overview, scene.characters, scene.glossary), ("Minha Serie", "", [], []))

    def test_guardado_por_muito_tempo_e_apagado(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = Path(d) / "velho.json", Path(d) / "novo.json"
            old.write_text("{}")
            new.write_text("{}")
            os.utime(old, (time.time() - 160 * 86400,) * 2)
            TMDB("chave", cache_dir=Path(d))
            self.assertEqual([p.name for p in Path(d).iterdir()], ["novo.json"])

    def test_logotipo_e_aviso(self):
        from apposoflix.tmdb import LOGO, NOTICE
        self.assertIn("<svg", LOGO.read_text())
        self.assertIn("não é endossado, certificado nem aprovado", NOTICE)
