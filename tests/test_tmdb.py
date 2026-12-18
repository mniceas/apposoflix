import json
import tempfile
import threading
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
                {"id": 112, "name": "Percy Jackson e os Olimpianos", "original_name": "Percy Jackson and the Olympians",
                 "first_air_date": "2023-12-19", "vote_count": 900, "poster_path": "/p.jpg"}]}
        elif u.path == "/3/tv/112":
            body = {"id": 112, "name": "Percy Jackson e os Olimpianos", "first_air_date": "2023-12-19",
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
            res = c.search("serie", "Percy Jackson and the Olympians", 2023)
            w = best_match(res, "Percy Jackson and the Olympians", 2023)
            self.assertEqual(w.id, 112)
            full = c.details("serie", 112)
            self.assertEqual((full.year, full.seasons, full.imdb_id, full.tvdb_id), (2023, 3, "tt123", 456))
            self.assertEqual(c.season(112, 3)[0].name, "O Labirinto")
            self.assertEqual(c.image("/p.jpg"), b"JPEG")
            n = len(SEEN)
            c.search("serie", "Percy Jackson and the Olympians", 2023)     # do cache, sem pedir de novo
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
