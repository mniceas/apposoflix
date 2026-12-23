"""Áudio e legenda de outro vídeo da mesma obra: a dublagem do 720p na imagem 4K. Som sintético: mesma "música", "falas" diferentes."""
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from tests.harness import SRT_PT, Bench, ffmpeg

from apposoflix import donor, dubsync
from apposoflix.match import Pair
from apposoflix.naming import episode_key
from apposoflix.plan import Options, Track, audio_shift, build
from apposoflix.probe import MediaInfo, Stream, probe

HZ, LONG = 8000, 150
_CACHE = {}


def music(seconds=LONG, seed=1):
    """Batidas e efeitos em horas irregulares, em estéreo: o que as duas versões têm em comum."""
    r = np.random.default_rng(seed)
    x = np.zeros((seconds * HZ, 2))
    for at in np.cumsum(r.uniform(0.15, 0.7, seconds * 4)):
        i = int(at * HZ)
        if i + 2400 >= len(x):
            break
        t = np.arange(2400) / HZ
        hit = np.sin(2 * np.pi * r.uniform(80, 3000) * t) * np.exp(-t * 18) * r.uniform(0.2, 0.5)
        x[i:i + 2400] += hit[:, None] * r.uniform(0.2, 1, 2)
    return x


def voice(x, seed):
    """Falas: iguais nos dois canais e diferentes em cada idioma."""
    r = np.random.default_rng(seed)
    y = x.copy()
    for at in range(1, len(x) // HZ - 2, 2):
        i, n = int((at + r.uniform(0, .6)) * HZ), int(r.uniform(.4, 1.1) * HZ)
        t = np.arange(n) / HZ
        y[i:i + n] += (0.15 * np.sin(2 * np.pi * r.uniform(150, 350) * t) * (1 + np.sin(2 * np.pi * 4 * t)))[:, None]
    return y


def movie(path: Path, sounds: list[tuple[str, np.ndarray]], size="160x90", srt="", codec="ac3"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        seconds = len(sounds[0][1]) / HZ
        args = ["-f", "lavfi", "-i", f"testsrc=s={size}:r=5:d={seconds}"]
        for n, (_, x) in enumerate(sounds):
            with wave.open(f"{d}/{n}.wav", "wb") as w:
                w.setnchannels(2), w.setsampwidth(2), w.setframerate(HZ)
                w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())
            args += ["-i", f"{d}/{n}.wav"]
        if srt:
            Path(f"{d}/x.srt").write_text(srt)
            args += ["-i", f"{d}/x.srt"]
        for n in range(1 + len(sounds) + bool(srt)):
            args += ["-map", str(n)]
        args += ["-c:v", "mpeg4", "-c:a", codec, "-ar", "48000", "-c:s", "srt"]
        for n, (lang, _) in enumerate(sounds):
            args += [f"-metadata:s:a:{n}", f"language={lang}"]
        if srt:
            args += ["-metadata:s:s:0", "language=por"]
        ffmpeg(*args, path)
    return path


def sound(path, stream):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:a:{stream}", "-af", "aresample=async=1:first_pts=0",
                        "-ac", "2", "-ar", str(HZ), "-f", "s16le", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.int16).reshape(-1, 2) / 32000


class MontagemTest(unittest.TestCase):
    def test_filtro_dos_pacotes(self):
        t = Track("audio", stream=1, offset=0.5, segments=((0.0, -2.0), (30.0, None), (35.0, -7.0)))
        text = audio_shift(t, 100)
        self.assertIn("if(gte(TS*TB,35.000),-6.500,-1.500)", text)
        self.assertIn("between(pts*tb,30.000,35.040)", text)
        self.assertNotIn("T+", text.replace("pts*tb+", "").replace("TS+", ""))

    def test_nunca_grava_por_cima_do_outro_video(self):
        info = MediaInfo(Path("/x/a.mkv"), 10, 10, streams=[Stream(0, "video", "h264")])
        other = MediaInfo(Path(__file__), 10, 10)
        plan = build(info, [Track("audio", stream=1, path=other.path, donor=other)], Options(), output=Path(__file__))
        self.assertTrue(any("mude o nome" in e for e in plan.errors), plan.errors)

    def test_arquivos_casam_pelo_episodio(self):
        pairs = [Pair(Path(f"/4k/Mirante S01E0{n}.mkv"), episode_key(Path(f"Mirante S01E0{n}.mkv"))) for n in (1, 2, 3)]
        files = [Path("/hd/Mirante 1x02 dublado.mkv"), Path("/hd/Mirante.S01E03.720p.mkv"), Path("/hd/Mirante S01E09.mkv")]
        got, left = donor.match_files(pairs, files, pairs[0])
        self.assertEqual([(p.video.name, f.name) for p, f in got],
                         [("Mirante S01E02.mkv", files[0].name), ("Mirante S01E03.mkv", files[1].name)])
        self.assertEqual(left, [files[2]])
        self.assertEqual(donor.match_files(pairs, [Path("/hd/dublagem.mka")], pairs[1])[0][0][0], pairs[1])


class OutroVideoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="apposoflix-dub-")
        cls.addClassCleanup(cls.tmp.cleanup)
        d = Path(cls.tmp.name)
        base = music()
        cls.base = base
        cls.uhd = movie(d / "4k" / "Mirante S01E01.mkv", [("eng", voice(base, 2))], "640x360")
        # a versão dublada: 3 s de vinheta no começo e, aos 80 s, 6 s de uma cena a mais
        extra = music(20, seed=9)
        cls.dubbed = np.concatenate([extra[:3 * HZ], base[:80 * HZ], extra[5 * HZ:11 * HZ], base[80 * HZ:]])
        srt = "".join(f"{n}\n00:{s // 60:02d}:{s % 60:02d},000 --> 00:{s // 60:02d}:{s % 60:02d},900\nfala {n}\n\n"
                      for n, s in enumerate((13, 53, 85, 109), 1))                  # 85 s: dentro da cena a mais
        cls.hd = movie(d / "hd" / "Mirante.S01E01.720p.DUBLADO.mkv", [("por", voice(cls.dubbed, 3))], srt=srt)

    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()

    def open(self, path):
        self.ws.load([str(path)])
        self.b.idle(self.ws)
        self.ws.table.selectRow(0)
        self.b.app.processEvents()
        return self.ws.episodes[0]

    def process(self, ep):
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("custom"))
        self.ws.out_dir.setText(str(self.b.root / "saida"))
        self.ws.go.click()
        self.b.idle(self.ws)
        self.assertTrue(ep.done_output, ep.status)
        return Path(ep.done_output)

    def test_dublagem_entra_em_sincronia_e_sem_recomprimir(self):
        ep = self.open(self.uhd)
        self.assertTrue(self.ws.add_other.isEnabled())
        seen = {}

        def choose(dlg):
            seen["marcadas"] = {k[:2] for k in dlg.chosen()}
            seen["imagem"] = dlg.picture.isChecked()
            for c, box in dlg.boxes:
                box.setChecked(True)
            dlg.accept()
        self.b.answer(choose)
        self.ws.bring_from([self.hd])
        self.b.idle(self.ws)
        self.assertEqual(seen, {"marcadas": {("audio", "por")}, "imagem": False})
        audio = next(t for t in ep.tracks if t.donor and t.kind == "audio")
        self.assertEqual([t.kind for t in ep.tracks], ["audio", "audio", "subtitle"])
        self.assertTrue(audio.default and audio.keep and ep.checked)
        self.assertIn("2 trechos", ep.status)
        self.assertAlmostEqual(audio.segments[0][1], -3, delta=0.05)
        self.assertAlmostEqual(audio.segments[-1][1], -9, delta=0.05)
        self.assertAlmostEqual(audio.segments[1][0], 83, delta=0.6)
        self.assertEqual(next(t for t in ep.tracks if t.kind == "subtitle").segments, audio.segments)
        out = self.process(ep)
        info = probe(out)
        self.assertEqual([(s.codec, s.language) for s in info.audios], [("ac3", "eng"), ("ac3", "por")])
        self.assertEqual(info.videos[0].width, 640)
        self.assertLess(abs(info.duration - LONG), 1.5)
        # o som que saiu acompanha o original, antes e depois da cena a mais
        eng, por = (dubsync._even(dubsync._attacks(sound(out, n))) for n in (0, 1))
        check = dubsync.align(eng, por)
        self.assertTrue(check.reliable)
        self.assertLessEqual(abs(check.offset), 0.04, check)
        self.assertEqual(check.segments, ())
        text = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-"], capture_output=True, text=True).stdout
        self.assertIn("00:00:10,0", text)
        self.assertIn("00:01:40,0", text)
        self.assertNotIn("fala 3", text, "a fala da cena a mais sai")
        self.assertTrue(self.hd.exists() and self.uhd.exists())

    def test_abriu_o_720p_e_usa_a_imagem_do_4k(self):
        ep = self.open(self.hd)
        self.b.answer(lambda dlg: (self.assertTrue(dlg.picture.isChecked()), dlg.accept()))
        self.ws.bring_from([self.uhd])
        self.b.idle(self.ws)
        self.assertEqual(ep.pair.video, self.uhd)
        self.assertEqual([(t.kind, t.language[:2], bool(t.donor), t.keep) for t in ep.tracks],
                         [("audio", "en", False, False), ("audio", "po", True, True), ("subtitle", "po", True, True)])
        info = probe(self.process(ep))
        self.assertEqual((info.videos[0].width, [s.language for s in info.audios], len(info.subtitles)), (640, ["por"], 1))

    def test_outra_obra_entra_sem_ajuste_e_avisa(self):
        ep = self.open(self.uhd)
        wrong = movie(self.b.root / "hd" / "Mirante S01E01.mkv", [("por", voice(music(seed=40), 5))])
        self.b.answer(lambda dlg: dlg.accept())
        self.ws.bring_from([wrong])
        self.b.idle(self.ws)
        audio = next(t for t in ep.tracks if t.donor)
        self.assertFalse(audio.retimed)
        self.assertIn("confira a sincronia", ep.status)

    def test_outra_velocidade_pergunta_antes_de_recomprimir(self):
        x = voice(self.base, 6)
        at = np.arange(0, len(x) - 1, 25 / 23.976)
        pal = movie(self.b.root / "hd" / "Mirante S01E01.mkv", [("por", x[at.astype(int)])])
        ep = self.open(self.uhd)
        self.b.answer(lambda dlg: dlg.accept(), lambda box: box.button(box.StandardButton.No).click())
        self.ws.bring_from([pal])
        self.b.idle(self.ws)
        self.assertFalse(any(t.donor for t in ep.tracks), "sem autorização, o áudio não entra")
        self.assertTrue(ep.tracks[0].default)
        self.b.answer(lambda dlg: dlg.accept(), lambda box: box.button(box.StandardButton.Yes).click())
        self.ws.bring_from([pal])
        self.b.idle(self.ws)
        out = self.process(ep)
        eng, por = (dubsync._even(dubsync._attacks(sound(out, n))) for n in (0, 1))
        check = dubsync.align(eng, por)
        self.assertEqual(check.scale, 1)
        self.assertTrue(check.reliable and abs(check.offset) < 0.08, check)

    def test_teste_do_trecho_toca_a_dublagem_no_lugar(self):
        from apposoflix.preview import video_clip
        info, other = probe(self.uhd), probe(self.hd)
        mine = Track("audio", stream=1, language="eng", channels=2, default=True)
        dub = Track("audio", stream=1, path=self.hd, donor=other, language="por", channels=2, segments=((0.0, -3.0), (83.0, None), (89.0, -9.0)))
        at = {}
        for name, audio in (("eng", mine), ("por", dub)):
            clip = video_clip(info, [mine, dub], None, self.b.root / name, 95, seconds=40, audio=audio)
            at[name] = dubsync._even(dubsync._attacks(sound(clip, 0)))
        lag, sure = dubsync._lag(at["eng"], at["por"], -500, 500)
        self.assertGreater(sure, 8)
        self.assertLessEqual(abs(lag), 6)

    def test_menu_e_arquivo_repetido(self):
        ep = self.open(self.uhd)
        for _ in range(2):
            self.b.answer(lambda dlg: dlg.accept())
            self.ws.bring_from([self.hd])
            self.b.idle(self.ws)
        self.assertEqual(sum(bool(t.donor) for t in ep.tracks), 1)
        dub = next(t for t in ep.tracks if t.donor)
        self.ws.remove_track(dub)
        self.assertFalse(any(t.donor for t in ep.tracks))
        self.ws.bring_from([Path("/nao/existe.mkv")])
        self.b.idle(self.ws)
        self.assertTrue(self.b.problems)


if __name__ == "__main__":
    unittest.main()
