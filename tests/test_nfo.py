"""O .nfo com o código da obra: o que vai nele, onde fica e quando não pode ser gravado."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from apposoflix import nfo
from apposoflix.library import Identity
from tests.harness import Bench, video

SHOW = Identity("serie", "Nora Vidal", 2021, 9001)
FILM = Identity("filme", "Harbor Street", 2011, 9002)


class ConteudoTest(unittest.TestCase):
    def test_so_o_codigo(self):
        for ident, root, page in ((SHOW, "tvshow", "tv/9001"), (FILM, "movie", "movie/9002")):
            xml, link = nfo.work_text(ident).rsplit("https://", 1)
            tree = ET.fromstring(xml.encode())
            self.assertEqual((tree.tag, [(e.tag, e.get("type"), e.text) for e in tree]),
                             (root, [("uniqueid", "tmdb", str(ident.tmdb_id))]))     # nada mais do TMDB (termos deles)
            self.assertEqual(link.strip(), "www.themoviedb.org/" + page)
            self.assertNotIn(ident.title, xml)

    def test_onde_fica(self):
        names = lambda *a: [str(p) for p, _ in nfo.files(*a)]   # noqa: E731
        self.assertEqual(names(Path("/b/Nora Vidal (2021)/Season 01/Nora Vidal S01E02.mkv"), SHOW), ["/b/Nora Vidal (2021)/tvshow.nfo"])
        self.assertEqual(names(Path("/b/Outro título [tmdbid-9001]/Season 01/x S01E02.mkv"), SHOW),
                         ["/b/Outro título [tmdbid-9001]/tvshow.nfo"])
        self.assertEqual(names(Path("/b/Nora Vidal/Nora Vidal - 02.mkv"), SHOW), ["/b/Nora Vidal/tvshow.nfo"])
        # Downloads com de tudo: um tvshow.nfo ali viraria a série de todos
        self.assertEqual(names(Path("/home/x/Downloads/Nora Vidal S01E02.mkv"), SHOW), [])
        self.assertEqual(names(Path("/b/Downloads/Harbor Street.mkv"), FILM), ["/b/Downloads/Harbor Street.nfo"])
        self.assertEqual(names(Path("/b/Harbor Street.mkv"), Identity("filme", "Harbor Street")), [])   # sem código

    def test_nunca_troca_o_que_existe(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.nfo", Path(d) / "b.nfo"
            a.write_text("do programa de mídia")
            self.assertEqual(len(nfo.write([(a, "x"), (b, "y")])), 1)
            self.assertEqual((a.read_text(), b.read_text()), ("do programa de mídia", "y"))


class AbaTest(unittest.TestCase):
    def open(self, name="Harbor Street (2011).mkv"):
        self.b = Bench(self)
        self.folder = self.b.root / "entrada"
        self.folder.mkdir()
        self.v = video(self.folder / name) or self.folder / name
        ws = self.b.workspace()
        ws.load([str(self.v)])
        self.b.idle(ws)
        ws.episodes[0].ident = Identity("filme", "Harbor Street", 2011, 9002)
        ws.replace.setChecked(False)
        return ws

    def process(self, ws):
        ws.sub_tpl.setText("prontos")
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("subfolder"))
        ws._mark(ws.episodes[0], True)
        ws.start()
        self.b.idle(ws)
        self.assertTrue(ws.episodes[0].done_output, ws.episodes[0].status)
        return Path(ws.episodes[0].done_output)

    def test_processar_grava(self):
        out = self.process(self.open())
        self.assertIn("9002", out.with_suffix(".nfo").read_text())
        self.assertEqual(list(self.folder.glob("*.nfo")), [])

    def test_desligado(self):
        ws = self.open()
        ws.settings.setValue("pastas/nfo", False)
        self.assertFalse(self.process(ws).with_suffix(".nfo").exists())

    def test_botao_direito_sem_processar(self):
        ws = self.open()
        ws.write_nfo(ws.episodes)
        made = Path(self.v).with_suffix(".nfo")
        self.assertIn("9002", made.read_text())
        made.write_text("meu")
        ws.write_nfo(ws.episodes)
        self.assertEqual(made.read_text(), "meu")


if __name__ == "__main__":
    unittest.main()
