"""Filme longo: a sincronia ouve só uns trechos do áudio, e transcreve tudo só quando eles não dão certeza."""
import os
import random
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import autosync as A  # noqa: E402
from apposoflix import transcribe as T  # noqa: E402
from apposoflix.autosync import SyncResult  # noqa: E402

FILM = 7200.0


def talk(seed, duration=FILM):
    """Falas de um filme: em conversas, com pausas entre elas."""
    rnd, t, out = random.Random(seed), 60.0, []
    while t < duration - 60:
        for _ in range(rnd.randint(4, 14)):
            end = t + rnd.uniform(0.8, 4.0)
            out.append((t, end))
            t = end + rnd.uniform(0.1, 1.5)
        t += rnd.uniform(3, 25)
    return out


class TrechosTest(unittest.TestCase):
    def setUp(self):
        self.said, self.starts = talk(1), A.clip_starts(FILM)
        rnd = random.Random(2)                              # como o whisper ouve: tempos tremidos, falas que faltam
        self.heard = [[(a + rnd.gauss(0, .25), b + rnd.gauss(0, .25)) for a, b in self.said
                       if at + .5 < a < at + A.CLIP_SPAN - .5 and rnd.random() < .85] for at in self.starts]

    def sync(self, cues):
        with mock.patch.object(A, "track_cues", lambda *_a: cues):
            return A.sync_with_clips(SimpleNamespace(duration=FILM, path=Path("x")), None, self.starts, self.heard)

    def test_acha_o_ajuste(self):
        for late in (0.0, 12.4, -95.2):
            r = self.sync([(a + late, b + late) for a, b in self.said])
            self.assertTrue(r.reliable)
            self.assertAlmostEqual(r.offset, -late, delta=0.3)
            self.assertEqual(r.scale, 1.0)
            self.assertFalse(A.other_episode(r), "a nota é outra medida: 0,5 aqui é muito bom")
        r = self.sync([(a * 23.976 / 25, b * 23.976 / 25) for a, b in self.said])
        self.assertAlmostEqual(r.scale, 25 / 23.976, places=5)

    def test_cena_cortada_ou_outro_filme_nao_da_certeza(self):
        self.assertIsNone(self.sync(talk(9)))
        for at, extra in ((0.3, 40), (0.5, 6), (0.7, -20)):
            cut = at * FILM
            self.assertIsNone(self.sync([(a, b) if a < cut else (a + extra, b + extra) for a, b in self.said
                                         if extra > 0 or not cut <= a < cut - extra]), (at, extra))

    def test_quase_sem_fala_nao_da_certeza(self):
        self.heard = [[] for _ in self.starts]
        self.assertIsNone(self.sync(self.said))
        self.heard = [[(at, at + 20)] for at in self.starts]         # o "obrigado" que o whisper inventa em trecho mudo
        self.assertIsNone(self.sync(self.said))

    def test_ouve_os_trechos_numa_chamada_so(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            sound, model, fake = d / "som.wav", d / "modelo.bin", d / "whisper-cli"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=20", str(sound)], check=True)
            fake.write_text('#!/bin/sh\necho x >> "%s"\nwhile [ $# -gt 0 ]; do if [ "$1" = -f ]; then shift\n'
                            'printf "1\\n00:00:01,000 --> 00:00:02,500\\nolá %%s\\n\\n" "$1" > "$1.srt"; fi; shift; done\n' % (d / "vezes"))
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            info, audio = SimpleNamespace(path=sound, duration=20.0), SimpleNamespace(stream=0, channels=1, language="por")
            seen = []
            got = T.transcribe_clips(info, audio, [2.0, 12.0, 500.0], 4.0, seen.append, whisper=fake, model=model)
            self.assertEqual(got, [[(3.0, 4.5)], [(13.0, 14.5)], []], "no tempo do vídeo; fora dele, nada")
            self.assertEqual((d / "vezes").read_text().count("x"), 1)
            self.assertEqual(seen[-1], 1.0)
            with self.assertRaises(T.TranscribeError):
                T.transcribe_clips(info, audio, [2.0], 4.0, should_stop=lambda: True, whisper=fake, model=model)


class CaminhoTest(unittest.TestCase):
    """Quando o SyncWorker ouve trechos, e quando transcreve tudo."""

    def run_it(self, duration=FILM, clips=SyncResult(1.5, 1.0, 0.5, A.CLIPS_REFERENCE, A.CLIPS_THRESHOLD), longer=False, compare=True,
               failure=None):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        self.qt = QApplication.instance() or QApplication([])
        from apposoflix import app
        calls, results = [], []
        track = SimpleNamespace(external=False, language="por", kind="subtitle", path=None)
        audio = SimpleNamespace(stream=1, language="eng", channels=2)
        with tempfile.TemporaryDirectory() as d:
            ep = SimpleNamespace(info=SimpleNamespace(duration=duration, path=Path(d) / "Filme.mkv"), tracks=[track],
                                 pair=SimpleNamespace(video=Path(d) / "Filme.mkv"))

            def hear(*_a, **_k):
                calls.append("trechos")
                if failure:
                    raise failure
                return [[]]

            def everything(_i, _a, path, *_x, **_k):
                calls.append("tudo")
                path.write_text("")
            fakes = {"apposoflix.transcribe.find_whisper": lambda: Path("w"), "apposoflix.transcribe.find_model": lambda: Path("m"),
                     "apposoflix.transcribe.pick_audio": lambda _t: audio, "apposoflix.transcribe.spoken_language": lambda *_a: "eng",
                     "apposoflix.transcribe.transcribe_clips": hear, "apposoflix.transcribe.transcribe": everything,
                     "apposoflix.autosync.longer_than_video": lambda *_a: longer, "apposoflix.autosync.sync_with_clips": lambda *_a: clips,
                     "apposoflix.autosync.sync": lambda *_a: SyncResult(9.0, 1.0, 3.0, "áudio"),
                     "apposoflix.autosync.sync_with_transcript": lambda *_a: SyncResult(2.0, 1.0, 7.0, "transcrição", 5.5)}
            for name, fake in fakes.items():
                p = mock.patch(name, fake)
                p.start()
                self.addCleanup(p.stop)
            w = app.SyncWorker([(ep, track)], Path(d), compare=compare)
            w.done.connect(lambda _e, _t, r, _x: results.append(r), Qt.DirectConnection)
            w.work()
        return calls, results[0].offset

    def test_filme_com_certeza_nao_transcreve_tudo(self):
        self.assertEqual(self.run_it(), (["trechos"], 1.5))

    def test_vale_tambem_quando_o_audio_nao_deu_certeza(self):
        self.assertEqual(self.run_it(compare=False), (["trechos"], 1.5))

    def test_sem_certeza_transcreve_tudo(self):
        self.assertEqual(self.run_it(clips=None), (["trechos", "tudo"], 2.0))

    def test_falha_nos_trechos_transcreve_tudo(self):
        self.assertEqual(self.run_it(failure=T.TranscribeError("não deu")), (["trechos", "tudo"], 2.0))

    def test_episodio_e_versao_estendida_vao_direto_ao_todo(self):
        self.assertEqual(self.run_it(duration=2700.0), (["tudo"], 2.0))
        self.assertEqual(self.run_it(longer=True), (["tudo"], 2.0))


if __name__ == "__main__":
    unittest.main()
