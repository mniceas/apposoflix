"""Leitura de legenda de imagem (PGS) montada aqui mesmo, sem arquivo de verdade."""
import itertools
import struct
import unittest
from pathlib import Path

import numpy as np

from apposoflix import ocr
from apposoflix.app import Workspace
from apposoflix.plan import Track


def seg(pts, kind, body):
    return b"PG" + struct.pack(">IIBH", int(pts * 90000), 0, kind, len(body)) + body


def rle(img):
    out = bytearray()
    for row in img:
        for c, run in itertools.groupby(row):
            n = len(list(run))
            while n > 0:                      # até 63 por vez: 0, quantos (transparente) ou 0, 0x80 + quantos, cor
                k = min(n, 63)
                out += bytes([0, 0x80 | k, c]) if c else bytes([0, k])
                n -= k
        out += b"\x00\x00"
    return bytes(out)


def sup(img, start, end):
    h, w = img.shape
    data = rle(img)
    size = struct.pack(">I", len(data) + 4)[1:]
    obj = struct.pack(">HBB", 0, 0, 0xC0) + size + struct.pack(">HH", w, h) + data
    show = struct.pack(">HHBHBBBB", 1920, 1080, 16, 0, 0x80, 0, 0, 1) + struct.pack(">HBBHH", 0, 0, 0, 800, 900)
    hide = struct.pack(">HHBHBBBB", 1920, 1080, 16, 1, 0, 0, 0, 0)
    pal = bytes([0, 0]) + bytes([1, 235, 128, 128, 255]) + bytes([2, 16, 128, 128, 255])
    return (seg(start, 0x16, show) + seg(start, 0x14, pal) + seg(start, 0x15, obj) + seg(start, 0x80, b"")
            + seg(end, 0x16, hide) + seg(end, 0x80, b""))


class OcrTest(unittest.TestCase):
    def test_le_tempos_e_imagem(self):
        img = np.zeros((6, 9), dtype=np.uint8)
        img[2:4, 3:7] = 1                     # letra branca
        img[1, 3:7] = 2                       # contorno preto: não pode virar tinta
        pics = ocr.read_sup(sup(img, 10.0, 12.5) + sup(img, 20.0, 21.0))
        self.assertEqual([(round(p.start, 2), round(p.end, 2)) for p in pics], [(10.0, 12.5), (20.0, 21.0)])
        page = ocr.render(pics[0])
        self.assertEqual(page[22, 24], 0)
        self.assertGreater(page[21, 24], 200)
        self.assertEqual(page[0, 0], 255)

    def test_arquivo_estranho_nao_passa(self):
        with self.assertRaises(ocr.OcrError):
            ocr.read_sup(b"isto nao e uma legenda")

    def test_arruma_trocas_comuns(self):
        self.assertEqual(ocr.tidy("What Is this?\n| know. l'm here."), "What is this?\nI know. I'm here.")
        self.assertEqual(ocr.tidy(".. if he has not"), "...if he has not")

    @unittest.skipUnless(ocr.available("eng"), "sem Tesseract")
    def test_reconhece_texto(self):
        from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
        app = QGuiApplication.instance() or QGuiApplication(["x", "-platform", "offscreen"])
        im = QImage(700, 80, QImage.Format_Grayscale8)
        im.fill(QColor("white"))
        p = QPainter(im)
        p.setPen(QColor("black"))
        font = QFont("DejaVu Sans")
        font.setPixelSize(42)
        p.setFont(font)
        p.drawText(20, 55, "Follow the money, Inspector.")
        p.end()
        page = np.frombuffer(im.constBits(), np.uint8).reshape(80, im.bytesPerLine())[:, :700]
        t = ocr.Tesseract("eng")
        self.assertEqual(ocr.tidy(t.read(page.copy())), "Follow the money, Inspector.")
        t.close()
        del app


class FonteDaTraducaoTest(unittest.TestCase):
    def test_imagem_em_ingles_serve_e_transcricao_fica_por_ultimo(self):
        pgs = Track("subtitle", stream=2, codec="hdmv_pgs_subtitle", language="eng")
        heard = Track("subtitle", path=Path("/x/v [transcrição].en.srt"), language="eng")
        text = Track("subtitle", stream=3, codec="subrip", language="eng", sdh=True)
        pick = Workspace.pick_translation_source
        self.assertIs(pick([heard, pgs, text]), text)
        self.assertIs(pick([heard, pgs]), pgs if ocr.available("eng") else heard)
        self.assertIs(pick([heard]), heard)


if __name__ == "__main__":
    unittest.main()
