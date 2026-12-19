import tempfile
import unittest
from pathlib import Path

from apposoflix.match import pair, scan


class PairTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, *names):
        for n in names:
            p = self.root / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")

    def result(self):
        pairs, left = pair(*scan([self.root]))
        got = {str(p.video.relative_to(self.root)): sorted(str(s.path.relative_to(self.root)) for s in p.subtitles)
               for p in pairs}
        return got, sorted(str(s.path.relative_to(self.root)) for s in left)

    def test_colecao_de_filmes(self):
        self.make("Filmes/Cajueiro (2019)/Cajueiro (2019).mkv",
                  "Filmes/Cajueiro (2019)/Cajueiro.2019.1080p.pt-BR.srt",
                  "Filmes/Boat Story 3 (2010)/Boat Story 3 (2010).mkv",
                  "Filmes/Boat Story 3 (2010)/boat.story.3.pt-br.srt",
                  "Filmes/Boat Story 3 (2010)/boat.story.3.pt-br.forced.srt",
                  "Filmes/Harbor Godmothers/Harbor Godmothers.mp4",
                  "Filmes/Harbor Godmothers/Subs/English.srt")
        got, left = self.result()
        self.assertEqual(got["Filmes/Cajueiro (2019)/Cajueiro (2019).mkv"],
                         ["Filmes/Cajueiro (2019)/Cajueiro.2019.1080p.pt-BR.srt"])
        self.assertEqual(len(got["Filmes/Boat Story 3 (2010)/Boat Story 3 (2010).mkv"]), 2)
        self.assertEqual(got["Filmes/Harbor Godmothers/Harbor Godmothers.mp4"], ["Filmes/Harbor Godmothers/Subs/English.srt"])
        self.assertEqual(left, [])

    def test_serie_com_varias_temporadas(self):
        for s in (1, 2):
            for e in (1, 2):
                self.make(f"Show/S{s}/Show - {e:02d} [BD].mkv", f"Show/S{s}/show.s{s:02d}e{e:02d}.pt-BR.srt")
        got, left = self.result()
        self.assertEqual(got["Show/S2/Show - 01 [BD].mkv"], ["Show/S2/show.s02e01.pt-BR.srt"])
        self.assertEqual(got["Show/S1/Show - 02 [BD].mkv"], ["Show/S1/show.s01e02.pt-BR.srt"])
        self.assertEqual(left, [])

    def test_legenda_nao_pula_para_outra_pasta(self):
        self.make("Show/S1/Show - 01.mkv", "Show/S1/Show - 02.mkv", "Show/S2/show.s02e05.srt")
        got, left = self.result()
        self.assertEqual(left, ["Show/S2/show.s02e05.srt"])

    def test_episodio_unico_nao_engole_legendas_de_outros(self):
        self.make("Show/S1/Show - 01.mkv", "Show/S1/show.s01e01.srt", "Show/S1/show.s01e02.srt")
        got, left = self.result()
        self.assertEqual(got["Show/S1/Show - 01.mkv"], ["Show/S1/show.s01e01.srt"])
        self.assertEqual(left, ["Show/S1/show.s01e02.srt"])

    def test_ignora_lixeira_temporarios_e_saidas(self):
        self.make("Show/Show - 01.mkv", "Show/Show - 01 [ApposoFlix].mkv",
                  "Show/Show - 01.apposoflix-tmp.mkv", "$RECYCLE.BIN/x - 01.mkv", "Show/.oculto - 01.mkv",
                  "Show/Show-apposoflix/Show S01E01.mkv")
        got, _ = self.result()
        self.assertEqual(list(got), ["Show/Show - 01.mkv"])


if __name__ == "__main__":
    unittest.main()
