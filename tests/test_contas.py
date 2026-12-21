"""SubDL e a conferência das contas ao abrir o app (servidor falso local, sem internet)."""
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QSettings

from apposoflix import accounts
from apposoflix.subdl import SubDL, SubDLError

GOOD = "chave-boa"


def zipped(files: dict) -> bytes:
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


SRT = "1\n00:00:01,000 --> 00:00:02,000\nOi {n}\n\n"


class FakeSubDL(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        FakeSubDL.seen.append(self.path)
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path.startswith("/subtitle/"):
            if u.path.endswith(".zip"):
                raw = zipped({"Mirante.S01E03.WEB.pt.srt": SRT.format(n=3)} if "single" in u.path else
                             {"filme/Kazemori.2020.1080p.BluRay.ass": "[Script Info]\n"})
            else:
                raw = SRT.format(n=u.path.rsplit("/", 1)[-1]).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if q.get("api_key") != [GOOD]:
            code, body = 403, {"status": False, "statusCode": 403, "error": "not_authorized", "message": "Not Authorized"}
        elif q.get("type") == ["tv"]:
            key = f"?api_key={GOOD}"
            pack = {"language": "BR_PT", "season": 1, "episode": None, "full_season": True, "hi": False, "fps": "23.976",
                    "release_name": "Mirante.S01.1080p.WEB", "name": "pack.zip", "url": f"/subtitle/1-100.zip{key}",
                    "unpack_files": [{"episode": e, "name": f"Mirante.S01E0{e}.srt", "url": f"/subtitle/pk/ep{e}{key}"}
                                     for e in (1, 2, 3)]}
            single = {"language": "EN", "season": 1, "episode": 3, "full_season": False, "hi": True, "fps": None,
                      "release_name": "Mirante.S01E03.WEB", "name": "x.zip", "url": f"/subtitle/single-200.zip{key}",
                      "unpack_files": [{"episode": 3, "name": "Mirante.S01E03.WEB.en.srt", "url": f"/subtitle/sg/e3{key}"}]}
            other_pack = dict(pack, url=f"/subtitle/2-300.zip{key}", unpack_files=[{"episode": 9, "name": "Mirante.S01E09.srt",
                                                                                   "url": f"/subtitle/pk2/ep9{key}"}])
            code, body = 200, {"status": True, "results": [{"tmdb_id": 9001, "type": "tv", "name": "Mirante", "year": 2024}],
                               "subtitles": [pack, single, other_pack]}
        else:
            code, body = 200, {"status": True, "results": [{"tmdb_id": 500, "type": "movie", "name": "Kazemori", "year": 2020}],
                               "subtitles": [{"language": "BR_PT", "hi": False, "fps": None, "release_name": "Kazemori.2020.1080p.BluRay",
                                              "name": "k.zip", "url": f"/subtitle/9-400.zip?api_key={GOOD}"}]}
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class SubDLTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeSubDL)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_chave_boa_e_recusada(self):
        SubDL(GOOD, base=self.base).check_key()
        with self.assertRaises(SubDLError) as e:
            SubDL("errada", base=self.base).check_key()
        self.assertTrue(e.exception.refused)

    def test_busca_de_episodio_pega_o_arquivo_certo_do_pacote(self):
        from pathlib import Path
        c = SubDL(GOOD, base=self.base)
        res = c.search(Path("Mirante S01E03.mkv"), ["pt-br", "eng"], season=1, episode=3, tmdb_id=9001)
        self.assertEqual(sorted(r.language for r in res), ["eng", "pt-br"], "o pacote sem o episódio 3 sai")
        pt = next(r for r in res if r.language == "pt-br")
        self.assertEqual((pt.source, pt.url, pt.file_name), ("SubDL", "/subtitle/pk/ep3", "Mirante.S01E03.srt"))
        self.assertTrue(all("api_key" not in r.url and GOOD not in json.dumps(r.to_dict()) for r in res), "a chave não fica guardada")
        query = parse_qs(urlparse(FakeSubDL.seen[-1]).query)
        self.assertEqual(query["languages"], ["BR_PT,EN"])
        self.assertEqual((query["tmdb_id"], query["episode_number"], query["unpack"]), (["9001"], ["3"], ["1"]))

    def test_download_solto_e_de_zip(self):
        import tempfile as tf
        from pathlib import Path
        c = SubDL(GOOD, base=self.base)
        import apposoflix.subdl as sd
        old, sd.DL = sd.DL, self.base.rstrip("/")
        try:
            with tf.TemporaryDirectory() as d:
                ep = c.search(Path("Mirante S01E03.mkv"), ["pt-br"], season=1, episode=3, tmdb_id=9001)
                got = c.download(next(r for r in ep if r.language == "pt-br"), Path(d) / "a.pt-BR.srt")
                self.assertIn("Oi ep3", got.read_text())
                film = c.search(Path("Kazemori.mkv"), ["pt-br"], tmdb_id=500)
                got = c.download(film[0], Path(d) / "b.pt-BR.srt")
                self.assertEqual(got.suffix, ".ass", "do zip: o arquivo de dentro, com a extensão dele")
                self.assertTrue(got.read_text().startswith("[Script Info]"))
        finally:
            sd.DL = old

    def test_sem_conexao_nao_e_recusa(self):
        with self.assertRaises(SubDLError) as e:
            SubDL(GOOD, base="http://127.0.0.1:9/", timeout=2).check_key()
        self.assertFalse(e.exception.refused)


class ContasTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.s = QSettings(os.path.join(self.dir.name, "t.conf"), QSettings.IniFormat)

    def tearDown(self):
        self.dir.cleanup()

    def test_so_confere_de_tempos_em_tempos(self):
        real = accounts.real_due          # tests/__init__ troca accounts.due por "nunca"
        now = datetime(2026, 12, 21, 13, 0)
        self.assertTrue(real(self.s, now))
        self.s.setValue(accounts.WHEN, (now - timedelta(hours=1)).isoformat())
        self.assertFalse(real(self.s, now))
        self.s.setValue(accounts.WHEN, (now - timedelta(hours=7)).isoformat())
        self.assertTrue(real(self.s, now))

    def test_grava_o_resultado(self):
        self.s.setValue("subdl/chave", "x")
        self.s.setValue("tmdb/conferido", "01/12 10:00")
        refused = SubDLError("O SubDL recusou a chave da API.")
        refused.refused = True
        offline = RuntimeError("Sem conexão com o TMDB.")
        values = {"os_key": "", "os_user": "", "os_password": "", "tmdb": "t", "subdl": "x"}
        out = accounts.store(self.s, values, {"subdl": refused, "tmdb": offline}, datetime(2026, 12, 21, 13, 0))
        self.assertEqual(out, ["SubDL"])
        self.assertEqual(self.s.value("subdl/conferido"), "")
        self.assertIn("recusou", self.s.value("subdl/erro"))
        self.assertEqual(self.s.value("tmdb/conferido"), "01/12 10:00")       # sem internet não apaga nada
        accounts.store(self.s, values, {"subdl": True}, datetime(2026, 12, 21, 14, 5))
        self.assertEqual(self.s.value("subdl/conferido"), "21/12 14:05")
        self.assertEqual(self.s.value("subdl/erro"), "")


if __name__ == "__main__":
    unittest.main()


class AoAbrirTest(unittest.TestCase):
    def test_janela_confere_sozinha_e_avisa_recusa(self):
        from unittest import mock
        from tests.harness import Bench
        b = Bench(self)
        w = b.window()
        w.settings.setValue("subdl/chave", "x")
        w.settings.setValue("tmdb/chave", "t" * 32)
        asked = []

        def fake(values):
            asked.append(values)
            e = SubDLError("O SubDL recusou a chave da API.")
            e.refused = True
            return {"subdl": e, "tmdb": True}
        with mock.patch.object(accounts, "due", lambda *_a: True), mock.patch.object(accounts, "check_online", fake):
            w._check_accounts()
            b.wait(lambda: getattr(w, "accounts_warning", ""), 10)
        self.assertEqual(len(asked), 1)
        self.assertIn("SubDL recusou a chave", w.ws.hint.text())
        conf = w.actions_by_name["configuracoes"]
        self.assertIn("SubDL recusou", conf.toolTip())
        w.open_settings()                                          # abriu as Configurações: o alerta sai
        self.assertEqual(conf.toolTip(), "Configurações")
        self.assertEqual(w.settings.value("subdl/conferido"), "")
        self.assertTrue(w.settings.value("tmdb/conferido"))
        self.assertTrue(w.settings.value(accounts.WHEN))
