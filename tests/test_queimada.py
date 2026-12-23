"""Legenda queimada na imagem (burned.py): acha as falas escritas no vídeo, ignora logotipo de canal, e a aba avisa."""
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.harness import Bench, ffmpeg

from apposoflix import burned, ocr
from apposoflix.probe import probe

LINES = ["Você não vai acreditar no que eu vi ontem.", "Eu preciso falar com a sua mãe agora.", "Ninguém sabe onde ele está.",
         "Por que você não me contou antes?", "Vamos embora antes que fique tarde.", "Não tenho medo de nada disso.",
         "Ela disse que voltaria para casa.", "O que vamos fazer com tudo isso?"]


def srt(lines, step=6.0):
    out = []
    for i in range(30):
        a, b = 2 + i * step, 2 + i * step + step - 1
        t = lambda x: f"00:{int(x // 60):02}:{int(x % 60):02},{int(x * 1000 % 1000):03}"   # noqa: E731
        out.append(f"{i + 1}\n{t(a)} --> {t(b)}\n{lines[i % len(lines)]}\n")
    return "\n".join(out)


@unittest.skipUnless(ocr.available("eng"), "sem o Tesseract")
class QueimadaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="apposoflix-queimada-"))
        (cls.dir / "falas.srt").write_text(srt(LINES), encoding="utf-8")
        base = ["-f", "lavfi", "-i", "color=c=0x2a3b4c:s=640x360:r=2:d=180", "-f", "lavfi", "-i", "sine=f=300:d=180"]
        out = ["-map", "0", "-map", "1", "-c:v", "mpeg4", "-q:v", "4", "-c:a", "aac", "-b:a", "16k", "-shortest"]
        cls.burned = cls.dir / "Mirante - 01.mp4"
        ffmpeg(*base, "-vf", f"subtitles={cls.dir / 'falas.srt'}", *out, cls.burned)
        cls.clean = cls.dir / "limpo.mp4"
        ffmpeg(*base, *out, cls.clean)
        # texto fixo no canto (logotipo de canal): não é legenda
        cls.logo = cls.dir / "logo.mp4"
        ffmpeg(*base, "-vf", "drawtext=text='Canal Sete Noticias ao Vivo':fontcolor=white:borderw=2:bordercolor=black:"
                             "fontsize=22:x=w-tw-10:y=h-th-10", *out, cls.logo)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_acha_e_le_as_falas(self):
        found = burned.detect(probe(self.burned))
        self.assertIsNotNone(found)
        self.assertEqual(found.language, "pt-br")
        self.assertGreaterEqual(len(found.lines), burned.NEED)

    def test_sem_legenda_e_logotipo_nao_contam(self):
        self.assertIsNone(burned.detect(probe(self.clean)))
        self.assertIsNone(burned.detect(probe(self.logo)))

    def test_aba_avisa_que_nao_precisa(self):
        b = Bench(self)
        folder = b.root / "Mirante"
        folder.mkdir()
        shutil.copy(self.burned, folder / self.burned.name)
        ws = b.workspace()
        ws.add_paths([str(folder)])
        b.idle(ws, 60)
        ep = ws.episodes[0]
        self.assertIsNotNone(ep.burned)
        from apposoflix.app import COL_STATUS, COL_SUBS
        self.assertIn("na imagem", ws.table.item(ep.row, COL_SUBS).text())
        self.assertIn("não precisa de outra", ws.table.item(ep.row, COL_STATUS).text())
        self.assertIn("queimada", ws.table.item(ep.row, COL_SUBS).toolTip())
        self.assertFalse(ep.checked)              # nada para juntar: não marca para processar

    def test_verificar_nao_reclama(self):
        from apposoflix import check
        from apposoflix.match import pair
        found = check.check_video(pair([self.burned], [])[0][0])
        self.assertEqual([f.kind for f in found], ["ok"])
        self.assertIn("na imagem", found[0].reason)


class TravaTest(unittest.TestCase):
    def test_abrir_o_tesseract_em_varias_threads(self):
        # duas threads abrindo juntas mexiam na mesma variável de ambiente e a segunda caía (KeyError)
        from concurrent.futures import ThreadPoolExecutor
        ocr._forget_library()
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(lambda _: ocr._library(), range(8)))
        self.assertEqual(len({id(x) for x in got}), 1)


if __name__ == "__main__":
    unittest.main()
