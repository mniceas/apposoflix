"""Legenda de imagem (PGS) → texto: a leitura, o que acontece com as faixas e o download dos dados do idioma."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from apposoflix import extras, ocr
from apposoflix.plan import Track
from apposoflix.subshift import retimed_cues
from apposoflix.transcribe import Cue
from tests import harness
from tests.test_ocr import sup


def drawn(text: str) -> np.ndarray:
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    im = QImage(720, 80, QImage.Format_Grayscale8)
    im.fill(QColor("black"))
    p = QPainter(im)
    p.setPen(QColor("white"))
    font = QFont("DejaVu Sans")
    font.setPixelSize(42)
    p.setFont(font)
    p.drawText(20, 55, text)
    p.end()
    return (np.frombuffer(im.constBits(), np.uint8).reshape(80, im.bytesPerLine())[:, :720] > 127).astype(np.uint8)


class TextoTest(unittest.TestCase):
    def test_trocas_do_portugues(self):
        self.assertEqual(ocr.tidy("...€ eu sou\nPOr nos trazer O fogo", english=False), "...e eu sou\nPor nos trazer o fogo")
        self.assertEqual(ocr.tidy("Custa €5 ou € 20.\nO fogo.", english=False), "Custa €5 ou € 20.\nO fogo.")

    def test_a_sincronia_da_faixa_vai_junto(self):
        t = Track("subtitle", stream=2, codec="hdmv_pgs_subtitle", offset=1.5)
        self.assertEqual([(c.start, c.end) for c in retimed_cues([Cue(1.0, 2.0, "a")], t)], [(2.5, 3.5)])


class ExtraTest(unittest.TestCase):
    def test_tamanho_em_mb_na_tabela(self):
        from apposoflix.settings_ui import small_size
        self.assertRegex(small_size(extras.EXTRAS["leitura"].size), r"^1\d,\d MB$")

    def test_baixa_so_o_que_falta_e_remove_so_o_que_baixou(self):
        got = []

        def fetch(pkg, dest, progress, done, total, stop):
            got.append(dest.name)
            dest.write_bytes(b"x")
            return done + pkg.size
        with mock.patch.object(ocr, "find_tessdata", lambda n: Path("/sistema") if n == "eng" else
                               (extras._tess_dir() if (extras._tess_dir() / f"{n}.traineddata").is_file() else None)), \
                mock.patch.object(extras, "_fetch", fetch):
            self.assertIsNone(extras.installed("leitura"))
            extras.install("leitura")
            self.assertNotIn("eng.traineddata", got)
            self.assertIn("por.traineddata", got)
            self.assertTrue(extras.removable("leitura"))
            extras.remove("leitura")
            self.assertIsNone(extras.installed("leitura"))


@unittest.skipUnless(ocr.available("eng"), "sem Tesseract")
class JanelaTest(unittest.TestCase):
    def setUp(self):
        self.b = harness.Bench(self)

    def _open(self, language="eng", n=1):
        d = self.b.root / "Serie"
        s = self.b.root / "faixa.sup"
        s.write_bytes(sup(drawn("Follow the money, Inspector."), 0.2, 0.9) + sup(drawn("Not today."), 1.0, 1.8))
        for i in range(1, n + 1):
            base = harness.video(self.b.root / "base.mkv", subs=False)
            d.mkdir(exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-copyts", "-i", base, "-i", s, "-map", "0", "-map", "1", "-c", "copy",
                            "-metadata:s:s:0", f"language={language}", "-disposition:s:0", "default", d / f"Mirante S01E0{i}.mkv"], check=True)
        ws = self.b.workspace()
        ws.load([str(d)])
        self.b.idle(ws)
        return ws

    def test_vira_texto_e_assume_o_lugar_da_imagem(self):
        ws = self._open(n=2)
        ws.read_images(ws.episodes)
        self.b.idle(ws)
        self.assertFalse(self.b.errors, self.b.errors)
        for ep in ws.episodes:
            old, new = [t for t in ep.tracks if t.kind == "subtitle"]
            self.assertTrue(old.image and not old.keep and not old.default)
            self.assertEqual((new.language, new.keep, new.default), ("eng", True, True))
            text = new.path.read_text()
            self.assertIn("Follow the money, Inspector.", text)
            self.assertIn("00:00:01,000 --> 00:00:01,800\nNot today.", text)
        ws.read_images(ws.episodes[:1], source=ws.episodes[0].tracks[-2])         # de novo: não repete a faixa
        self.b.idle(ws)
        self.assertEqual(sum(t.kind == "subtitle" for t in ws.episodes[0].tracks), 2)

    def test_sem_os_dados_do_idioma_oferece_baixar(self):
        ws = self._open("spa")
        with mock.patch.object(ocr, "available", lambda lang: lang == "eng"), mock.patch.object(extras, "install") as install:
            ws.read_images(ws.episodes)
            self.b.idle(ws)
            self.assertTrue(any("Leitura de" in d for d in self.b.dialogs), self.b.dialogs)
            install.assert_not_called()                # sem resposta, não baixa

    def test_idioma_que_nao_sabe_ler(self):
        ws = self._open("jpn")
        ws.read_images(ws.episodes)
        self.b.idle(ws)
        self.assertEqual(sum(t.kind == "subtitle" for t in ws.episodes[0].tracks), 1)


if __name__ == "__main__":
    unittest.main()
