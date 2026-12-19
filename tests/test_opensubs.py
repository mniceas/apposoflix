import json
import os
import struct
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from apposoflix.opensubs import OpenSubtitles, OSError_, QuotaExceeded, moviehash


class Fake(BaseHTTPRequestHandler):
    seen = []
    quota_over = False

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        u = urlparse(self.path)
        Fake.seen.append(("GET", u.path, parse_qs(u.query), dict(self.headers)))
        if u.path.endswith("/subtitles"):
            item = lambda fid, lang, rel, hm, dl: {"attributes": {   # noqa: E731
                "language": lang, "release": rel, "moviehash_match": hm, "download_count": dl,
                "hearing_impaired": False, "foreign_parts_only": False, "files": [{"file_id": fid, "file_name": rel}]}}
            self._send(200, {"data": [item(1, "en", "Show.S01E02.1080p.WEB-DL", False, 9000),
                                      item(2, "pt-BR", "Outra.Release.720p", False, 50000),
                                      item(3, "pt-BR", "Show.S01E02.1080p.WEB-DL", True, 10)]})
        elif u.path == "/arquivo.srt":
            raw = b"1\n00:00:01,000 --> 00:00:02,000\nOi\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    def do_POST(self):
        u = urlparse(self.path)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.seen.append(("POST", u.path, body, dict(self.headers)))
        if u.path.endswith("/login"):
            if body["password"] != "certa":
                return self._send(401, {"message": "no"})
            return self._send(200, {"token": "tok123", "user": {"allowed_downloads": 20}})
        if u.path.endswith("/download"):
            if Fake.quota_over:
                return self._send(406, {"message": "limit"})
            port = self.server.server_address[1]
            return self._send(200, {"link": f"http://127.0.0.1:{port}/arquivo.srt", "remaining": 19})


class OpenSubtitlesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/api/v1/"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video = Path(cls.tmp.name) / "Show.S01E02.1080p.WEB-DL.mkv"
        cls.video.write_bytes(os.urandom(300_000))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        Fake.seen.clear()
        Fake.quota_over = False

    def test_hash_confere_com_a_definicao(self):
        raw = self.video.read_bytes()
        expected = len(raw)
        for chunk in (raw[:65536], raw[-65536:]):
            expected = (expected + sum(struct.unpack("<8192Q", chunk))) & 0xFFFFFFFFFFFFFFFF
        self.assertEqual(moviehash(self.video), f"{expected:016x}")
        small = Path(self.tmp.name) / "pequeno.mkv"
        small.write_bytes(b"x" * 1000)
        self.assertIsNone(moviehash(small))

    def test_busca_manda_chave_hash_e_episodio_e_ordena(self):
        c = OpenSubtitles("CHAVE", base_url=self.base)
        res = c.search(self.video, ["pt-br", "eng"], query="Show", season=1, episode=2)
        method, path, params, headers = Fake.seen[0]
        self.assertEqual(headers["Api-Key"], "CHAVE")
        self.assertTrue(headers["User-Agent"].startswith("ApposoFlix v"))
        self.assertEqual(params["languages"], ["en,pt-br"])
        self.assertEqual(params["moviehash"], [moviehash(self.video)])
        self.assertEqual((params["season_number"], params["episode_number"]), (["1"], ["2"]))
        # pt-BR feita para o arquivo primeiro; depois a pt-BR mais baixada; inglês por último
        self.assertEqual([r.file_id for r in res], [3, 2, 1])
        self.assertTrue(res[0].hash_match)

    def test_login_e_download(self):
        c = OpenSubtitles("CHAVE", base_url=self.base)
        c.login("usuario", "certa")
        res = c.search(self.video, ["pt-br"])
        dest = c.download(res[0], Path(self.tmp.name) / "baixada.srt")
        self.assertIn("Oi", dest.read_text())
        self.assertEqual(c.remaining, 19)
        post = [s for s in Fake.seen if s[0] == "POST" and s[1].endswith("/download")][0]
        self.assertEqual(post[3]["Authorization"], "Bearer tok123")
        self.assertEqual(post[2], {"file_id": 3, "sub_format": "srt"})

    def test_erros_com_mensagem_clara(self):
        c = OpenSubtitles("CHAVE", base_url=self.base)
        with self.assertRaisesRegex(OSError_, "usuário ou senha"):
            c.login("usuario", "errada")
        with self.assertRaisesRegex(OSError_, "NÃO o e-mail|não o e-mail"):
            c.login("eu@exemplo.com", "certa")
        Fake.quota_over = True
        res = c.search(self.video, ["pt-br"])
        with self.assertRaises(QuotaExceeded):
            c.download(res[0], Path(self.tmp.name) / "x.srt")
        with self.assertRaisesRegex(OSError_, "chave"):
            OpenSubtitles("")


class RankQualityTest(unittest.TestCase):
    def test_4k_prefere_a_qualidade_mais_proxima_e_nao_a_mais_baixada(self):
        from apposoflix.opensubs import Result, rank
        def r(i, rel, fps=23.976, dl=10, machine=False):
            return Result(i, "pt-br", rel, False, False, False, machine, dl, fps, rel)
        res = rank([r(1, "The.Film.2023.720p.WEBRip", dl=31418), r(2, "The.Film.2023.1080p.BluRay", dl=476),
                    r(3, "O Filme 2023 WEB-DL 1080p", dl=15162), r(4, "The.Film.2023.2160p.WEB", 25.0, dl=90000),
                    r(5, "The.Film.2023.2160p.WEB", machine=True)], "The Film (2023).mkv", ["pt-br"], "2160p", 23.976)
        self.assertEqual({res[0].file_id, res[1].file_id}, {2, 3})
        self.assertEqual(res[2].file_id, 1)
        self.assertEqual(res[-1].file_id, 5)

    def test_fps_arredondado_e_fps_nao_informado(self):
        from apposoflix.opensubs import Result, rank
        def r(i, rel, fps, dl):
            return Result(i, "eng", rel, False, False, False, False, dl, fps, rel)
        res = rank([r(1, "A.1080p.WEB", 24.0, 499534), r(2, "A.1080p.WEB", 23.976, 100)],
                   "A.mkv", ["eng"], "2160p", 23.976)
        self.assertEqual([x.file_id for x in res], [2, 1])
        res = rank([r(1, "S.S03E08.720p.WEBRip", 25.0, 10206), r(2, "S.S03E08.1080p.BluRay", 0.0, 497)],
                   "S S03E08 (1080p BluRay).mkv", ["eng"], "1080p", 25.0)
        self.assertEqual([x.file_id for x in res], [2, 1])

    def test_tira_outras_obras(self):
        from apposoflix.opensubs import Result, same_work
        def r(i, tmdb, year, hash_=False):
            return Result(i, "eng", "x", hash_, False, False, False, 1, 0, "x", tmdb_id=tmdb, year=year)
        rs = [r(1, 10, 2023), r(2, 99, 2023), r(3, 0, 1988), r(4, 0, 0), r(5, 99, 1988, True), r(6, 0, 2022)]
        self.assertEqual([x.file_id for x in same_work(rs, 10, 2023)], [1, 4, 5, 6])
        self.assertEqual([x.file_id for x in same_work(rs)], [1, 2, 3, 4, 5, 6])

    def test_combina_por_qualidade_e_fps(self):
        from apposoflix.opensubs import Result, rank
        def r(i, rel, fps, hash_=False, lang="pt-br", dl=10):
            return Result(i, lang, rel, hash_, False, False, False, dl, fps, rel + ".srt")
        res = rank([r(1, "Show.S01E01.720p.HDTV", 23.976, dl=9000),
                    r(2, "Show.S01E01.1080p.WEB-DL", 23.976),
                    r(3, "Show.S01E01.1080p.BluRay", 25.0, dl=5000),
                    r(4, "Show.S01E01.2160p.WEB", 23.976, hash_=True)],
                   "Show.S01E01.1080p.WEB-DL.mkv", ["pt-br"], quality="1080p", fps=23.976)
        self.assertEqual([x.file_id for x in res][:2], [4, 2])      # hash, depois mesma qualidade + fps
        fits = {x.file_id: x.fits for x in res}
        self.assertEqual(fits, {4: True, 2: True, 1: False, 3: False})   # 25 fps nunca "combina"
        self.assertIn("1080p", next(x for x in res if x.file_id == 2).why)
