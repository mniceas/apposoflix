"""Legenda lida pelo índice do MKV: tem de sair igual à que o ffmpeg extrai lendo o arquivo todo."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apposoflix import mkvindex as M
from apposoflix.probe import probe

ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 640

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Fala,Arial,20,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


class IndiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = d = Path(tmp.name)
        (d / "a.srt").write_text("\n".join(f"{i}\n00:0{i // 12}:{i * 5 % 60:02d},{i * 7:03d} --> 00:0{i // 12}:{i * 5 % 60 + 2:02d},500\n"
                                           f"<i>não é a fala {i}</i>\nsegunda linha, com vírgula\n" for i in range(1, 60)))
        (d / "b.ass").write_text(ASS + "".join(f"Dialogue: 0,0:0{i // 12}:{i * 5 % 60:02d}.10,0:0{i // 12}:{i * 5 % 60 + 2:02d}.50,Fala,,0,0,0,,"
                                               f"{{\\\\i1}}olá, {i}\\\\Nde novo\n" for i in range(1, 60)))
        ffmpeg("-f", "lavfi", "-i", "color=s=64x36:r=5:d=300", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-i", d / "a.srt", "-i", d / "b.ass",
               "-map", 0, "-map", 1, "-map", 2, "-map", 3, "-t", 300, "-c:v", "mpeg4", "-c:a", "ac3", "-c:s", "copy", d / "v.mkv")
        cls.info = probe(d / "v.mkv")

    def test_igual_ao_ffmpeg(self):
        self.assertEqual([s.codec for s in self.info.subtitles], ["subrip", "ass"])
        for s in self.info.subtitles:
            self.assertEqual(M.lines(self.info, s.index), 59)
            small = M.extract(self.info, s.index, self.dir)
            self.assertIsNotNone(small)
            ffmpeg("-i", small, self.dir / "x.srt")
            ffmpeg("-i", self.info.path, "-map", f"0:{s.index}", self.dir / "y.srt")
            self.assertEqual((self.dir / "x.srt").read_text(), (self.dir / "y.srt").read_text())

    def test_na_duvida_fica_para_o_ffmpeg(self):
        srt, ass = self.info.subtitles
        audio = self.info.audios[0].index
        self.assertEqual(M.source(self.info, audio, self.dir), (self.info.path, audio))          # não é legenda
        with mock.patch.object(srt, "count", 80):                                                 # o índice não tem todas
            self.assertIsNone(M.extract(self.info, srt.index, self.dir))
        data = self.info.path.read_bytes()
        bad = self.dir / "ruim.mkv"
        for cut in (b"", b"isto nao e um video" * 9, data[:100], data[: len(data) // 2], data.replace(b"\x1c\x53\xbb\x6b", b"\x1c\x53\xbb\x6c")):
            bad.write_bytes(cut)
            with mock.patch.object(self.info, "path", bad):
                self.assertIsNone(M.extract(self.info, srt.index, self.dir))
                self.assertEqual(M.lines(self.info, ass.index), 0)

    def test_leitura_usa_o_indice(self):
        """A sincronia e o texto não percorrem mais o vídeo."""
        from apposoflix import autosync, transcribe
        from apposoflix.plan import tracks_from
        t = next(t for t in tracks_from(self.info) if t.kind == "subtitle")
        used, run = [], subprocess.run

        def spy(cmd, *a, **k):
            used.append(str(cmd[cmd.index("-i") + 1]))
            return run(cmd, *a, **k)
        autosync._CUES.clear()
        with mock.patch.object(subprocess, "run", spy):
            self.assertEqual(len(autosync.track_cues(self.info, t)), 59)
            self.assertEqual(len(transcribe.subtitle_cues(self.info, t)), 59)
        self.assertNotIn(str(self.info.path), used)


if __name__ == "__main__":
    unittest.main()
