import tempfile
import unittest
from pathlib import Path

from apposoflix.subshift import shift_file

SRT = "1\n00:00:00,500 --> 00:00:01,000\nAntes\n\n2\n00:00:01,200 --> 00:00:03,000\nCorta\n\n3\n00:01:00,000 --> 00:01:02,500\nDepois\n"
ASS = ("[Script Info]\nScriptType: v4.00+\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
       "Dialogue: 0,0:00:00.50,0:00:01.00,Default,,0,0,0,,Antes\n"
       "Dialogue: 0,0:00:59.90,0:01:02.00,Default,,0,0,0,,{\\i1}Depois, com vírgula{\\i0}\n")
VTT = "WEBVTT\n\n00:00:05.000 --> 00:00:06.000 align:start\nOi\n"


class ShiftTest(unittest.TestCase):
    def shift(self, name, text, offset):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / name, Path(d) / ("out" + Path(name).suffix)
            src.write_text(text, encoding="utf-8")
            shift_file(src, dst, offset)
            return dst.read_text(encoding="utf-8")

    def test_srt_atrasar(self):
        out = self.shift("a.srt", SRT, 2.25)
        self.assertIn("00:00:02,750 --> 00:00:03,250\nAntes", out)
        self.assertIn("00:01:02,250 --> 00:01:04,750\nDepois", out)

    def test_srt_adiantar_some_e_corta(self):
        out = self.shift("a.srt", SRT, -1.5)
        self.assertNotIn("Antes", out)
        self.assertTrue(out.startswith("1\n00:00:00,000 --> 00:00:01,500\nCorta"))
        self.assertIn("2\n00:00:58,500 --> 00:01:01,000\nDepois", out)

    def test_ass(self):
        out = self.shift("a.ass", ASS, -0.75)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:00.25,Default,,0,0,0,,Antes", out)   # 0,50–1,00 → corta no zero
        self.assertNotIn("Antes", self.shift("a.ass", ASS, -1.5))
        self.assertIn("Dialogue: 0,0:00:59.15,0:01:01.25,Default,,0,0,0,,{\\i1}Depois, com vírgula{\\i0}", out)
        self.assertIn("[Script Info]", out)

    def test_vtt(self):
        out = self.shift("a.vtt", VTT, 1)
        self.assertTrue(out.startswith("WEBVTT"))
        self.assertIn("00:00:06.000 --> 00:00:07.000 align:start\nOi", out)


if __name__ == "__main__":
    unittest.main()
