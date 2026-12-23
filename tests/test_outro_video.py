"""Áudio e legenda de outro vídeo da mesma obra: a dublagem do 720p na imagem 4K. Som sintético: mesma "música", "falas" diferentes."""
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
import wave
from pathlib import Path

import numpy as np

from PySide6.QtCore import QMimeData, QPointF, QUrl
from PySide6.QtWidgets import QLabel, QRadioButton

from tests.harness import SRT_PT, Bench, ffmpeg

from apposoflix import donor, dubsync
from apposoflix import app as A
from apposoflix.match import Pair
from apposoflix.naming import episode_key
from apposoflix.plan import Options, Track, audio_shift, build
from apposoflix.probe import MediaInfo, Stream, probe
from apposoflix.runner import run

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

        def match(mine, theirs, at=0):
            ps = [Pair(Path("/a", f"Mirante {x}.mkv"), episode_key(Path(f"Mirante {x}.mkv"))) for x in mine]
            got = donor.match_files(ps, [Path("/b", f"Mirante - {x} DUBLADO.mp4") for x in theirs], ps[at])[0]
            return [(p.video.stem.split()[-1], f.stem.split()[2]) for p, f in got]
        s2 = ["S02E01", "S02E02", "S02E03"]
        self.assertEqual(match(s2, ["13", "14", "15"]), list(zip(s2, ["13", "14", "15"])), "numeração corrida")
        self.assertEqual(match(s2, ["13", "15"]), [], "contagem com buraco: não adivinha")
        self.assertEqual(match(["S01E01", "S01E02"], ["13", "14"]), [], "na 1ª temporada não há contagem anterior")
        self.assertEqual(match(["S01E01", "S01E02", *s2[:2]], ["01", "02"], at=2), [("S02E01", "01"), ("S02E02", "02")],
                         "duas temporadas abertas: vale a do vídeo selecionado")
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
        self.ws.bring_from([self.hd])               # um arquivo com poucas faixas: tudo entra na lista, sem pergunta
        self.b.idle(self.ws)
        self.assertEqual([i.path for i in ep.pictures], [self.uhd, self.hd])
        self.assertIs(ep.info, ep.opened)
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
        self.ws.bring_from([self.uhd])
        self.b.idle(self.ws)
        picks = [self.ws.tracks.cellWidget(r, A.T_KEEP).findChild(QRadioButton) for r in range(2)]
        self.assertEqual([p.isChecked() for p in picks], [True, False])
        self.assertIn("vídeo 2", self.ws.message.text.text())
        self.assertIs(self.ws.message.parentWidget(), self.ws.low, "o aviso é das faixas: fica em cima delas")
        first = next(t for t in ep.tracks if t.donor)
        self.assertAlmostEqual(first.segments[0][1], 3, delta=0.05)
        saved = first.segments
        picks[1].click()
        self.b.idle(self.ws)
        self.assertEqual((ep.pair.video, ep.info.path), (self.hd, self.uhd))     # o arquivo aberto continua sendo o original
        self.assertEqual([(t.kind, t.language[:2], bool(t.donor), t.keep) for t in ep.tracks],
                         [("audio", "pt", True, True), ("audio", "en", False, True), ("subtitle", "pt", True, True)])
        self.assertTrue(all(t.segments for t in ep.tracks if t.donor), [t.segments for t in ep.tracks])
        self.assertFalse(any(t.retimed for t in ep.tracks if not t.donor))
        there = ep.tracks[0].segments
        # ida e volta: os tempos de antes, sem comparar de novo
        for picture, segments in ((ep.opened, saved), (ep.sources[1], there)):
            self.ws.use_picture(ep, picture)
            self.b.idle(self.ws)
            self.assertIs(ep.info, picture)
            self.assertEqual(next(t for t in ep.tracks if t.donor and t.kind == "audio").segments, segments)
        self.assertEqual(len(ep.tracks), 3)
        next(t for t in ep.tracks if t.language == "eng").keep = False
        info = probe(self.process(ep))
        self.assertEqual((info.videos[0].width, [s.language for s in info.audios], len(info.subtitles)), (640, ["por"], 1))

    def test_outra_obra_entra_sem_ajuste_e_avisa(self):
        ep = self.open(self.uhd)
        wrong = movie(self.b.root / "hd" / "Mirante S01E01.mkv", [("por", voice(music(seed=40), 5))])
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
        self.b.answer(lambda box: box.button(box.StandardButton.No).click())
        self.ws.bring_from([pal])
        self.b.idle(self.ws)
        self.assertFalse(any(t.donor for t in ep.tracks), "sem autorização, o áudio não entra")
        self.assertTrue(ep.tracks[0].default)
        self.b.answer(lambda box: box.button(box.StandardButton.Yes).click())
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

    def test_lista_mostra_o_video_e_de_onde_vem_cada_faixa(self):
        ep = self.open(self.uhd)
        cell = lambda r, c: self.ws.tracks.item(r, c).text()      # noqa: E731
        self.assertEqual((cell(0, A.T_KIND), cell(1, A.T_KIND)), ("Vídeo", "Áudio"))
        self.assertIn("MB", self.ws.tracks.cellWidget(0, A.T_TITLE).full)
        self.ws.bring_from([self.hd])
        self.b.idle(self.ws)
        self.assertEqual([cell(r, A.T_KIND) for r in range(5)],
                         ["Vídeo 1", "Vídeo 2", "Áudio · vídeo 1", "Áudio · vídeo 2", "Legenda · vídeo 2"])
        self.assertIn(self.hd.name, self.ws.tracks.cellWidget(1, A.T_TITLE).full)
        self.assertIn("vídeo 2 em sincronia", ep.status)

    def test_troca_da_imagem_no_lugar_do_original(self):
        """Abriu o 720p, usou a imagem do 4K e manda o original para a lixeira: sai o aberto, nunca o outro."""
        import shutil
        hd = self.b.root / "f" / "Mirante S01E01.mkv"
        hd.parent.mkdir()
        shutil.copy(self.hd, hd)
        (hd.parent / "Mirante S01E01.por.srt").write_text(SRT_PT)
        ep = self.open(hd)
        loose = next(t for t in ep.tracks if t.external)
        loose.offset, loose.segments = 0.5, ()
        self.ws.bring_from([self.uhd])
        self.b.idle(self.ws)
        self.ws.use_picture(ep, ep.sources[1])
        self.b.idle(self.ws)
        opt = Options(replace_original=True)
        plan = build(ep.info, ep.tracks, opt, output=hd, original=hd)
        self.assertEqual((plan.errors, plan.source.path, plan.original), ([], self.uhd, hd))
        self.assertTrue(any("vem a imagem" in e for e in build(ep.info, ep.tracks, opt, output=self.uhd, original=hd).errors))
        self.assertEqual(self.ws.planned_output(ep, opt), hd)
        gone = []
        with mock.patch("apposoflix.runner.trash", lambda p: (gone.append(p), p.unlink())):
            run(plan)
        self.assertEqual(gone, [hd])
        self.assertTrue(self.uhd.exists())
        self.assertEqual(probe(hd).videos[0].width, 640)

    def test_legenda_solta_acompanha_a_imagem_nova(self):
        """A mesma versão, só 2 s adiantada: a legenda solta, com o ajuste feito à mão, ganha esses 2 s."""
        late = movie(self.b.root / "b" / "Mirante S01E01 1080p.mkv", [("por", voice(np.concatenate([music(2, 5), self.base]), 7))], "320x180")
        ep = self.open(self.uhd)
        srt = self.b.root / "solta.srt"
        srt.write_text(SRT_PT)
        self.ws._add_track(ep, srt, sync=False)
        loose = ep.tracks[-1]
        loose.offset = 0.5
        self.ws.bring_from([late])
        self.b.idle(self.ws)
        self.ws.use_picture(ep, ep.sources[1])
        self.b.idle(self.ws)
        self.assertAlmostEqual(loose.offset, 2.5, delta=0.05)
        self.assertAlmostEqual(next(t for t in ep.tracks if t.language == "eng").offset, 2, delta=0.05)
        self.ws.use_picture(ep, ep.opened)
        self.b.idle(self.ws)
        self.assertEqual(loose.offset, 0.5)

    def test_varios_episodios_perguntam_e_trocam_a_imagem(self):
        import shutil
        d = self.b.root / "t"
        d.mkdir()
        for n in (1, 2):
            shutil.copy(self.hd, d / f"Mirante S01E0{n}.mkv")
            shutil.copy(self.uhd, self.b.root / f"Mirante S01E0{n} 4K.mkv")
        self.ws.load([str(d)])
        self.b.idle(self.ws)
        self.ws.table.selectRow(0)
        self.b.answer(lambda dlg: (self.assertTrue(dlg.picture.isChecked()), dlg.accept()))
        self.ws.bring_from([self.b.root / f"Mirante S01E0{n} 4K.mkv" for n in (1, 2)])
        self.b.idle(self.ws, 60)
        for ep in self.ws.episodes:
            self.assertEqual(ep.info.videos[0].width, 640)
            self.assertTrue(all(t.segments for t in ep.tracks if t.donor), ep.status)

    def test_temporada_de_anime_ganha_a_dublagem_de_outra_pasta(self):
        """Nomes diferentes, cada episódio com o seu atraso, um arquivo errado e um a mais. Do começo até os vídeos prontos."""
        mine, dubs = self.b.root / "anime", self.b.root / "dublado"
        delays = {1: 0, 2: 2, 3: 5}
        jobs = []
        for n in (1, 2, 3, 4):
            sound_ = music(90, seed=20 + n)
            jobs.append((mine / f"[Grupo] Mirante - {n:02d} [BD 1080p].mkv", [("jpn", voice(sound_, 1))], "320x180"))
            other = music(90, seed=90) if n == 4 else np.concatenate([music(delays[n], 5), sound_]) if delays[n] else sound_
            jobs.append((dubs / f"Mirante.S01E{n:02d}.480p.DUBLADO.mkv", [("por", voice(other, 2)), ("jpn", voice(other, 1))], "160x90"))
        jobs.append((dubs / "Mirante.S01E09.480p.DUBLADO.mkv", [("por", music(20))], "160x90"))
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda j: movie(*j), jobs))
        ws = self.ws
        ws.load([str(mine)])
        self.b.idle(ws)
        ws.table.selectRow(0)
        seen = {}

        def pick(dlg):
            seen["note"] = " ".join(x.text() for x in dlg.findChildren(QLabel))
            seen["boxes"] = [(c.track.language, box.isChecked()) for c, box in dlg.boxes]
            seen["picture"] = dlg.picture.isChecked()
            dlg.accept()
        self.b.answer(pick)
        ws.bring_from(sorted(dubs.iterdir()))
        self.b.idle(ws, 60)
        self.assertIn("S01E09", seen["note"], "diz o que ficou de fora")
        self.assertEqual((seen["boxes"], seen["picture"]), ([("pt-br", True), ("jpn", False)], False), "só a dublagem, e a imagem boa fica")
        eps = {ep.pair.key.episode: ep for ep in ws.episodes}
        for n, delay in delays.items():
            t = next(t for t in eps[n].tracks if t.donor)
            self.assertEqual((t.unsure, len([x for x in eps[n].tracks if x.donor])), (False, 1))
            self.assertAlmostEqual(t.offset, -delay, delta=0.05, msg=f"episódio {n}")
        self.assertTrue(next(t for t in eps[4].tracks if t.donor).unsure)
        self.assertIn("confira", eps[4].status)
        self.assertIn("Sem certeza", ws.message.text.text())
        self.assertIn("04", ws.message.text.text())
        ws._set_checked(eps[4], False) if hasattr(ws, "_set_checked") else setattr(eps[4], "checked", False)
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("custom"))
        ws.out_dir.setText(str(self.b.root / "saida"))
        ws.go.click()
        self.b.idle(ws, 60)
        for n in delays:
            out = Path(eps[n].done_output)
            info = probe(out)
            self.assertEqual(([s.language for s in info.audios], info.videos[0].width), (["jpn", "por"], 320))
            a, b = (dubsync._even(dubsync._attacks(sound(out, k))) for k in (0, 1))
            check = dubsync.align(a, b)
            self.assertTrue(check.reliable and abs(check.offset) <= 0.05, f"episódio {n}: {check}")
        self.assertFalse(eps[4].done_output)
        self.assertEqual(len(list(dubs.iterdir())), 5, "os arquivos da dublagem não mudam")

    def test_arrastar_para_as_faixas_junta(self):
        w = self.b.window()
        w.ws.load([str(self.uhd)])
        self.b.idle(w.ws)
        w.ws.table.selectRow(0)
        self.b.app.processEvents()
        inside = w.ws.tracks_box.mapTo(w, w.ws.tracks_box.rect().center())
        self.assertTrue(w.ws.takes_drop(inside, w, [str(self.hd)]))
        self.assertTrue(w.ws.takes_drop(inside, w, [str(self.hd.parent)]), "uma pasta com vídeos também")
        empty = self.b.root / "so-legendas"
        empty.mkdir()
        (empty / "Mirante S01E01.srt").write_text(SRT_PT)
        self.assertFalse(w.ws.takes_drop(inside, w, [str(empty)]), "sem vídeo nem áudio: segue o caminho das legendas")
        self.assertFalse(w.ws.takes_drop(w.ws.table.mapTo(w, w.ws.table.rect().center()), w, [str(self.hd)]))

    def test_aviso_das_faixas_some_ao_escolher_outro_video(self):
        ep = self.open(self.uhd)
        ws = self.ws
        ws.say("sobre as faixas", tracks=True)
        self.assertLess(ws.low_lay.indexOf(ws.message), ws.low_lay.indexOf(ws.bottom))
        ws._show_tracks()
        self.assertFalse(ws.message.isHidden(), "o mesmo vídeo redesenhado não fecha o aviso")
        ws.current = None
        ws._show_tracks()
        self.assertTrue(ws.message.isHidden())
        ws.current = ep
        ws.say("sobre a lista")
        self.assertGreaterEqual(ws.top_lay.indexOf(ws.message), 0)
        ws.current = None
        ws._show_tracks()
        self.assertFalse(ws.message.isHidden(), "recado geral não depende do vídeo escolhido")

    def test_pasta_de_dublagens_solta_nas_faixas(self):
        import shutil
        mine, dubs = self.b.root / "anime", self.b.root / "dublado"
        mine.mkdir(), (dubs / "extras").mkdir(parents=True)
        for n in (1, 2):
            shutil.copy(self.uhd, mine / f"[Grupo] Mirante - {n:02d}.mkv")
            shutil.copy(self.hd, dubs / f"Mirante.S01E{n:02d}.DUBLADO.mkv")
        shutil.copy(self.hd, dubs / "extras" / "Mirante.S01E01.sample.mkv")
        (dubs / "leia.txt").write_text("x")
        w = self.b.window()
        ws = w.ws
        ws.load([str(mine)])
        self.b.idle(ws)
        ws.table.selectRow(0)
        self.b.app.processEvents()
        inside = ws.tracks_box.mapTo(w, ws.tracks_box.rect().center())
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(dubs))])
        left = []
        self.b.answer(lambda dlg: (left.append(" ".join(x.text() for x in dlg.findChildren(QLabel))), dlg.accept()))
        w.dropEvent(mock.Mock(mimeData=lambda: data, position=lambda: QPointF(inside)))
        self.b.idle(ws, 60)
        self.assertNotIn("fica de fora", left[0], "a amostra e o texto nem entram na conta")
        self.assertEqual(len(ws.episodes), 2, "nada foi aberto na lista")
        for ep in ws.episodes:
            t = next(t for t in ep.tracks if t.donor)
            self.assertEqual((t.kind, t.unsure, t.donor.path.parent), ("audio", False, dubs))

    def test_menu_e_arquivo_repetido(self):
        ep = self.open(self.uhd)
        for _ in range(2):
            self.ws.bring_from([self.hd])
            self.b.idle(self.ws)
        self.assertEqual(sum(bool(t.donor) for t in ep.tracks), 2)
        self.assertEqual(len(ep.pictures), 2)
        dub = next(t for t in ep.tracks if t.donor)
        self.ws.remove_track(dub)
        self.assertEqual(sum(bool(t.donor) for t in ep.tracks), 1)
        self.ws.tracks.selectRow(0)
        self.assertFalse(self.ws.del_sub.isEnabled(), "o vídeo aberto não sai por aqui")
        self.ws.tracks.selectRow(1)
        self.ws.del_sub.click()
        self.assertEqual((len(ep.pictures), sum(bool(t.donor) for t in ep.tracks)), (1, 0))
        self.assertTrue(self.hd.exists())
        self.ws.bring_from([Path("/nao/existe.mkv")])
        self.b.idle(self.ws)
        self.assertTrue(self.b.problems)


if __name__ == "__main__":
    unittest.main()
