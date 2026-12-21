"""Áudio de comentários (duas faixas no mesmo idioma com conteúdo diferente) e legenda de outro episódio."""
import random
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from tests.harness import ffmpeg

from apposoflix import fixes
from apposoflix.autosync import OTHER_EPISODE, SyncResult, other_episode
from apposoflix.check import What, check_video, commentary, find_videos
from apposoflix.plan import tracks_from
from apposoflix.probe import probe

LENGTH = 150


def times(seed, n=45):
    rnd, t, out = random.Random(seed), 2.0, []
    for _ in range(n):
        d = rnd.uniform(0.8, 2.2)
        if t + d >= LENGTH - 1:
            break
        out.append((t, t + d))
        t += d + rnd.uniform(0.4, 2.5)
    return out


def voice(path: Path, spans, level=0.5):
    """Áudio com "falas" (ruído na faixa da voz) nos trechos dados, e um fundo baixo."""
    rate = 8000
    rnd = np.random.default_rng(1)
    x = rnd.normal(0, 0.01, LENGTH * rate)
    for a, b in spans:
        i, j = int(a * rate), int(b * rate)
        t = np.arange(j - i) / rate
        x[i:j] += level * np.sin(2 * np.pi * 900 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 5 * t))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())


def srt(spans):
    ts = lambda t: f"00:{int(t) // 60:02}:{int(t) % 60:02},{int(t * 1000) % 1000:03}"  # noqa: E731
    return "".join(f"{i}\n{ts(a)} --> {ts(b)}\nFala {i}\n\n" for i, (a, b) in enumerate(spans, 1))


class ComentariosTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.film = times(1)
        voice(self.d / "filme.wav", self.film)
        voice(self.d / "comentario.wav", times(2, 60), level=0.6)
        voice(self.d / "filme_baixo.wav", self.film, level=0.25)
        src = tempfile.TemporaryDirectory()
        self.addCleanup(src.cleanup)
        self.src = Path(src.name) / "pt.srt"                            # longe dos vídeos: não entra sozinha
        self.src.write_text(srt(self.film))

    def make(self, name, second, title2="", subtitle=True):
        out = self.d / name
        args = ["-f", "lavfi", "-i", f"color=s=64x36:r=2:d={LENGTH}", "-i", self.d / "filme.wav", "-i", self.d / second]
        if subtitle:
            args += ["-i", self.src]
        args += ["-map", "0", "-map", "1", "-map", "2"] + (["-map", "3", "-c:s", "srt", "-metadata:s:s:0", "language=por"] if subtitle else [])
        args += ["-c:v", "mpeg4", "-c:a", "aac", "-b:a", "24k", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=eng",
                 "-metadata:s:a:1", f"title={title2}", "-shortest", out]
        ffmpeg(*args)
        return out

    def twin(self, video):
        info = probe(video)
        tracks = tracks_from(info, [])
        got = commentary(info, tracks)
        audio = [t for t in tracks if t.kind == "audio"]
        return None if got is None else (audio.index(got[0]) + 1, got[1])

    def test_comentarios_com_legenda_tem_certeza(self):
        self.assertEqual(self.twin(self.make("a.mkv", "comentario.wav")), (2, True))

    def test_mesma_faixa_em_outra_mixagem_nao_e_comentario(self):
        self.assertIsNone(self.twin(self.make("b.mkv", "filme_baixo.wav")))

    def test_sem_legenda_avisa_sem_certeza(self):
        self.assertEqual(self.twin(self.make("c.mkv", "comentario.wav", subtitle=False)), (2, False))

    def test_titulo_diz_comentario(self):
        self.assertEqual(self.twin(self.make("d.mkv", "comentario.wav", "Director's Commentary", subtitle=False)), (2, True))

    def test_verificar_desmarca_e_a_aba_resolve(self):
        video = self.make("e.mkv", "comentario.wav")
        found = check_video(find_videos([video])[0], What(True, False))
        f = next(f for f in found if f.kind == "comentario")
        self.assertIn("faixa de áudio 2", f.reason)
        info = probe(video)
        tracks = tracks_from(info, [])
        for t in tracks:
            for attr, value in f.changes.get(t.stream, {}).items():
                setattr(t, attr, value)
        audio = [t for t in tracks if t.kind == "audio"]
        self.assertEqual([t.keep for t in audio], [True, False])
        done, todo = fixes.state([f], tracks, True)
        self.assertIn("áudio de comentários fica de fora", done)
        audio[1].keep = True                               # a pessoa marcou de volta: respeita
        done, todo = fixes.state([f], tracks, True)
        self.assertFalse(todo)

    def test_sem_certeza_pede_para_ouvir(self):
        video = self.make("f.mkv", "comentario.wav", subtitle=False)
        found = check_video(find_videos([video])[0], What(True, False))
        f = next(f for f in found if f.kind == "comentario")
        tracks = tracks_from(probe(video), [])
        done, todo = fixes.state([f], tracks, True)
        self.assertEqual(todo[0][0], "comentario")
        self.assertIn("Ouvir 20 s", [b[0] for b in fixes.buttons("comentario")])
        done, todo = fixes.state([f], tracks, True, audio_ok=True)
        self.assertFalse(todo)

    def test_verificar_tirar_e_reprocessar(self):
        from tests.harness import Bench
        b = Bench(self)
        folder = b.root / "Séries" / "Mirante (2024) [tmdbid-9001]" / "Season 01"
        folder.mkdir(parents=True)
        video = self.make("x.mkv", "comentario.wav")
        target = folder / "Mirante S01E01.mkv"
        video.rename(target)
        w = b.window()
        w._checker().run([folder])
        b.wait(lambda: w.checker.scan is None and w.ws.episodes, 60, "a verificação")
        ws = w.ws
        b.idle(ws, 60)
        ep = ws.episodes[0]
        audio = [t for t in ep.tracks if t.kind == "audio"]
        self.assertEqual([t.keep for t in audio], [True, False], "a de comentários já vem desmarcada")
        self.assertIn("áudio de comentários fica de fora", ws.fix_state(ep)[0])
        ep.checked = True
        b.answer(b.button("Substituir os originais"))
        ws.start()
        b.idle(ws, 60)
        self.assertEqual(len([s for s in probe(target).streams if s.kind == "audio"]), 1, ep.status)


class OutroEpisodioTest(unittest.TestCase):
    def test_limite(self):
        mk = lambda conf, ref="transcrição do áudio": SyncResult(0.0, 1.0, conf, ref, 5.5)  # noqa: E731
        self.assertTrue(other_episode(mk(3.4)))
        self.assertFalse(other_episode(mk(5.3)), "sem certeza não é o mesmo que outro episódio")
        self.assertFalse(other_episode(mk(3.0, "áudio do vídeo")), "pelo áudio a nota baixa pode ser só música")
        self.assertLess(3.7, OTHER_EPISODE)
        self.assertLess(OTHER_EPISODE, 5.8)

    def test_painel_pede_para_trocar(self):
        from apposoflix.check import Found
        f = Found(Path("x.mkv"), "duvida", "o áudio não deu certeza")
        done, todo = fixes.state([f], [], True, compared=fixes.OTHER_EPISODE)
        self.assertEqual(todo[0][0], "episodio")
        self.assertIn("Buscar legendas", [b[0] for b in fixes.buttons("episodio")])
        done, todo = fixes.state([f], [], True, confirmed=True, compared=fixes.OTHER_EPISODE)
        self.assertFalse(todo, "conferiu e disse que está certa")

    def test_aba_mostra_o_aviso(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix.app import Episode, Workspace
        from apposoflix.match import Pair
        from apposoflix.plan import Track
        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace(QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat))
            self.addCleanup(ws.deleteLater)
            t = Track("subtitle", stream=2, language="pt-br")
            ep = Episode(Pair(Path(tmp) / "Mirante S01E09.mkv", None), status="pronto", tracks=[t])
            ws.episodes = [ep]

            ws.main.worker = type("W", (), {"compare": True})()
            ws._sync_bar = lambda: None
            ws._synced(ep, t, SyncResult(-138.9, 1.0, 3.4, "transcrição do áudio", 5.5), "")
            self.assertEqual(ws.compared[ep.pair.video], fixes.OTHER_EPISODE)
            self.assertIn("outro episódio", ep.status)
            self.assertEqual(t.offset, 0.0, "nada aplicado")


if __name__ == "__main__":
    unittest.main()
