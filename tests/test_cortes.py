"""Sincronia por trechos (cenas cortadas), com falas sintéticas."""
import random
import tempfile
import unittest
from pathlib import Path

from apposoflix.autosync import find_pieces
from apposoflix.subshift import piece_offset, retime, shift_file


def speech(n=400, seed=3):
    rnd, t, out = random.Random(seed), 5.0, []
    for _ in range(n):
        size = rnd.uniform(0.8, 4.0)
        out.append((t, t + size))
        t += size + rnd.choice([0.1, 0.3, 1.2, 3.0, 7.0]) * rnd.uniform(0.8, 1.3)
    return out


class CortesTest(unittest.TestCase):
    def setUp(self):
        # legenda da versão longa; o vídeo não tem as cenas 300–360 s e 900–1020 s e começa 2 s depois
        self.long = speech()
        self.truth = lambda t: 2.0 if t < 300 else None if t < 360 else -58.0 if t < 900 else None if t < 1020 else -178.0
        rnd = random.Random(9)
        self.ref = [(a + o + rnd.uniform(-0.08, 0.08), b + o + rnd.uniform(-0.2, 0.2))
                    for a, b in self.long if (o := self.truth(a)) is not None and rnd.random() > 0.15]

    def test_acha_os_cortes(self):
        p = find_pieces(self.ref, self.long, 0.3, scales=(1.0,))
        right = sum((piece_offset(p.segments, a) is None) == (self.truth(a) is None)
                    and (self.truth(a) is None or abs(piece_offset(p.segments, a) - self.truth(a)) < 0.3)
                    for a, _ in self.long)
        self.assertGreater(right / len(self.long), 0.95)
        self.assertGreater(p.score, 0.6)

    def test_outro_episodio_da_nota_baixa(self):
        wrong = find_pieces(speech(seed=77), self.long, 0.3, scales=(1.0,))
        right = find_pieces(self.ref, self.long, 0.3, scales=(1.0,))
        self.assertLess(wrong.score, right.score - 0.25)

    def test_tempo_so_anda_para_a_frente(self):
        p = find_pieces(self.ref, self.long, 0.3, scales=(1.0,))
        new = [t for a, b in self.long if (t := retime(a, b, 0, 1.0, p.segments))]
        self.assertTrue(all(y[0] > x[0] - 0.5 for x, y in zip(new, new[1:])))

    def test_legenda_certa_fora_de_ordem_fica_inteira(self):
        """ASS com a abertura e as placas gravadas depois das falas: não pode virar uma colcha de trechos."""
        import random
        from pathlib import Path
        from unittest import mock
        from apposoflix import autosync as Y
        from apposoflix.plan import Track
        from apposoflix.probe import MediaInfo
        rnd = random.Random(5)
        ref = [(a + rnd.gauss(0, .5), b + rnd.gauss(0, .5)) for a, b in self.ref if rnd.random() < .8]      # como o whisper ouve
        cues = self.ref[20:] + self.ref[:20]
        plain = Y.SyncResult(0.05, 1.0, 7.0, "transcrição", 5.5)
        target, heard = Track("subtitle", stream=1), Track("subtitle", stream=2)
        info = MediaInfo(Path("/x/a.mkv"), duration=self.ref[-1][1] + 5, streams=[])
        with mock.patch.object(Y, "track_cues", lambda *_: cues), \
                mock.patch("apposoflix.transcribe.subtitle_cues", side_effect=RuntimeError("sem texto")):
            self.assertEqual(Y._with_pieces(info, target, plain, ref, heard, 0.5, "ffmpeg").segments, ())
            # e a versão estendida de verdade continua sendo cortada
            long = list(self.long[20:] + self.long[:20])
            with mock.patch.object(Y, "track_cues", lambda *_: long):
                self.assertTrue(Y._with_pieces(info, target, plain, self.ref, heard, 0.5, "ffmpeg").segments)

    def test_arquivo_sai_sem_as_falas_cortadas(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "a.srt", Path(d) / "b.srt"
            src.write_text("1\n00:00:10,000 --> 00:00:12,000\nfica\n\n2\n00:00:30,000 --> 00:00:32,000\nsai\n\n"
                           "3\n00:01:00,000 --> 00:01:02,000\nadianta\n")
            shift_file(src, dst, 0.5, 1.0, ((0.0, 0.0), (25.0, None), (50.0, -25.0)))
            text = dst.read_text()
        self.assertNotIn("sai", text)
        self.assertIn("00:00:10,500 --> 00:00:12,500\nfica", text)
        self.assertIn("2\n00:00:35,500 --> 00:00:37,500\nadianta", text)


if __name__ == "__main__":
    unittest.main()
