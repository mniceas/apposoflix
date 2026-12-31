"""A divisão entre a lista de vídeos e as faixas: o lugar vazio da lista vai para as faixas cortadas, sem esconder vídeo
nenhum; quem arrasta manda; o ajuste automático não vira a divisão lembrada."""
import unittest

from tests.harness import Bench, sub, video

from apposoflix.check import Found


class DivisaoTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()
        self.ws.window().resize(1910, 1040)
        self.ws.window().show()
        self.ws.resize(1900, 960)

    def film(self, subs=4):
        folder = self.b.root / "Filmes" / "Mar de Vidro (2011)"
        path = folder / "Mar de Vidro (2011).mkv"
        video(path)
        for n in range(subs):
            sub(folder / f"Mar de Vidro (2011).{('pt-BR', 'eng', 'spa', 'fre')[n]}.srt")
        return path

    def fits(self, table):
        self.assertEqual(table.verticalScrollBar().maximum(), 0, "todas as linhas aparecem")

    def test_verificar_um_filme_mostra_todas_as_faixas(self):
        path = self.film(0)
        self.ws.open_fixes([[Found(path, "sincronia", "atrasada 3,2 s")]])
        self.b.idle(self.ws)
        self.assertTrue(self.ws.in_place)
        self.fits(self.ws.tracks)
        self.fits(self.ws.table)

    def test_filme_com_muitas_faixas(self):
        self.ws.add_paths([str(self.film().parent)])
        self.b.idle(self.ws)
        self.assertGreaterEqual(self.ws.tracks.rowCount(), 7)
        self.fits(self.ws.tracks)
        self.fits(self.ws.table)

    def test_quem_arrasta_manda_e_so_isso_e_lembrado(self):
        ws, split = self.ws, self.ws.splitters["lista"]
        remembered = bytes(ws.split_state)
        ws.add_paths([str(self.film().parent)])
        self.b.idle(ws)
        ws.save_settings()
        self.assertEqual(bytes(ws.settings.value(ws._split_key("lista"))), remembered, "o ajuste sozinho não é gravado")
        split.moveSplitter(600, 1)
        self.b.idle(ws)
        dragged = split.sizes()
        ws._rebuild_tracks()
        self.b.idle(ws)
        self.assertEqual(split.sizes(), dragged)
        ws.save_settings()
        self.assertNotEqual(bytes(ws.settings.value(ws._split_key("lista"))), remembered)

    def test_notebook_pequeno_com_um_filme(self):
        self.ws.resize(1090, 500)
        self.ws.open_fixes([[Found(self.film(0), "sincronia", "atrasada 3,2 s")]])
        self.b.idle(self.ws)
        self.fits(self.ws.table)
        t = self.ws.tracks
        self.assertGreaterEqual(t.viewport().height() / t.rowHeight(0), 2, "mais de uma faixa à vista")

    def test_notebook_com_temporada_divide_o_lugar(self):
        folder = self.b.root / "Séries" / "Kazemori" / "Season 01"
        for n in range(1, 13):
            video(folder / f"Kazemori S01E{n:02d}.mkv")
        self.ws.resize(1366, 650)
        self.ws.open_fixes([[Found(p, "sincronia", "atrasada 3,2 s")] for p in sorted(folder.iterdir())])
        self.b.idle(self.ws, 60)
        for table in (self.ws.table, self.ws.tracks):
            self.assertGreaterEqual(table.viewport().height() / table.rowHeight(0), 2.9)

    def test_lista_cheia_nao_perde_lugar_para_as_faixas(self):
        folder = self.b.root / "Séries" / "Kazemori" / "Season 01"
        first = folder / "Kazemori S01E01.mkv"
        video(first)
        for n in range(2, 31):
            (folder / f"Kazemori S01E{n:02d}.mkv").write_bytes(first.read_bytes())
        self.ws.add_paths([str(folder)])
        self.b.idle(self.ws, 60)
        top, low = self.ws.splitters["lista"].sizes()
        self.assertGreater(self.ws.table.verticalScrollBar().maximum(), 0)
        self.assertAlmostEqual(top / (top + low), self.ws.split_share, delta=0.12)


if __name__ == "__main__":
    unittest.main()
