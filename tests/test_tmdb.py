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
