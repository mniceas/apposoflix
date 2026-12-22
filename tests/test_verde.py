"""Vídeo processado fica verde (linha e ✔ na coluna Ep.); a aba fica verde só quando todos os vídeos dela foram processados."""
import unittest

from tests.harness import Bench, sub, video

from PySide6.QtCore import Qt


class VerdeTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.season = self.b.root / "Mirante" / "Season 01"
        for n in (1, 2):
            video(self.season / f"Mirante S01E0{n}.mkv")
            sub(self.season / f"Mirante - 1x0{n} [WEB].pt-BR.srt")

    def green(self, ws, ep):
        from apposoflix.app import COL_EP, COL_VIDEO
        row = [ws.table.item(ep.row, c).data(Qt.BackgroundRole) for c in (COL_EP, COL_VIDEO)]
        return all(b is not None for b in row) and not ws.table.item(ep.row, COL_EP).icon().isNull()

    def test_linha_e_aba_ficam_verdes(self):
        from apposoflix import tema
        DONE_GREEN = tema.color("positive")
        w = self.b.window()
        ws = w.workspaces()[0]
        ws.add_paths([str(self.season)])
        self.b.idle(ws)
        first, second = ws.episodes
        bar = w.tabs.tabBar()
        self.assertFalse(self.green(ws, first) or self.green(ws, second))

        second.checked = False                    # só o primeiro
        ws._render(second)
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("subfolder"))
        ws.start()
        self.b.idle(ws, 60)
        self.assertTrue(self.green(ws, first), first.status)
        self.assertFalse(self.green(ws, second))
        self.assertNotEqual(bar.tabTextColor(0), DONE_GREEN, "metade da aba: ainda não é verde")

        ws._mark(second)                          # agora o outro
        ws.start()
        self.b.idle(ws, 60)
        self.assertTrue(self.green(ws, second), second.status)
        self.assertEqual(bar.tabTextColor(0), DONE_GREEN)
        self.assertFalse(w.tabs.tabIcon(0).isNull())
        self.assertTrue(w.tabs.tabText(0).endswith("✔"))
        self.assertEqual(ws.hint.text(), "Concluído: vídeo pronto.", "conta só os da rodada (antes: “2 de 1 vídeo”)")


if __name__ == "__main__":
    unittest.main()
