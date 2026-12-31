"""Tamanho estimado da compressão (estimate.py) e o HDR ao comprimir."""
import random
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from apposoflix import estimate
from apposoflix.estimate import Book, Sample, predict
from apposoflix.plan import Options, build, estimate_size, tracks_from
from apposoflix.probe import MediaInfo, Stream, probe

from .harness import Bench, video

CPU = Options(video="av1", av1_encoder="libsvtav1", av1_preset="fast")


def info(name="Mirante.mkv", rate=1_000_000, duration=1500.0, **v):
    v = {"width": 1920, "height": 1080, "fps": 23.976} | v
    return MediaInfo(Path(name), duration, int(rate * duration), streams=[
        Stream(0, "video", v.pop("codec", "h264"), **v), Stream(1, "audio", "eac3", channels=6, bit_rate=640_000)])


class ContaTest(unittest.TestCase):
    def test_acompanha_o_peso_do_original(self):
        """Trechos caídos em cenas pesadas não enganam: a taxa média do original corrige."""
        rnd = random.Random(3)
        heavy = [Sample(x := rnd.uniform(1.5e6, 3e6), 50_000 + 0.2 * x + rnd.gauss(0, 5000)) for _ in range(40)]
        got = predict(heavy, 1.6e6, 1000)
        self.assertAlmostEqual(got.video / 1000, 50_000 + 0.2 * 1.6e6, delta=10_000)
        self.assertLess(got.error, 0.05)

    def test_poucos_trechos_nao_dizem_nada(self):
        self.assertIsNone(predict([Sample(1, 1)] * 2, 1, 10))
        i, book = info(), Book()
        for n in range(estimate.SHOW_AT - 1):
            book.add(i, CPU, n, Sample(9e5, 1e5))
        self.assertIsNone(book.size(i, CPU))
        book.add(i, CPU, 99, Sample(9e5, 1e5))
        self.assertAlmostEqual(book.size(i, CPU).video, 1e5 * 1500, delta=1e6)

    def test_meia_resolucao_em_4k_no_processador(self):
        """A maioria dos trechos só em meia resolução; os medidos dos dois jeitos corrigem a conta."""
        rnd = random.Random(5)
        real = [rnd.uniform(1e5, 9e5) for _ in range(30)]
        some = [Sample(1e6, x if estimate._both(n) else 0.0, quick=x / 2.4 * rnd.uniform(.95, 1.05)) for n, x in enumerate(real)]
        got = predict(some, 1e6, 1000)
        self.assertAlmostEqual(got.video / (sum(real) / 30 * 1000), 1, delta=0.06)
        self.assertGreater(estimate.complete(some)[1], 0, "a correção entra na margem")
        self.assertIsNone(predict([Sample(1e6, 0.0, quick=1e5)] * 9, 1e6, 1000), "sem os pares não há número")
        film = info(width=3840, height=1600).videos[0]
        self.assertTrue(estimate.slow(film, CPU))
        self.assertFalse(estimate.slow(film, Options(video="av1", av1_encoder="av1_vaapi")))
        self.assertFalse(estimate.slow(info().videos[0], CPU))

    def test_para_quando_basta_ou_quando_demora(self):
        i, book, rnd = info(), Book(), random.Random(1)
        wild = [Sample(1e6, rnd.choice((1e4, 4e5)), seconds=8) for _ in range(40)]
        for n, s in enumerate(wild[:14]):
            book.add(i, CPU, n, s)
        self.assertTrue(book.missing([i], CPU), "112 s: ainda cabe mais um")
        book.add(i, CPU, 14, wild[14])
        self.assertEqual(book.missing([i], CPU), [], "2 minutos: para, com a margem que tiver")
        self.assertGreater(book.size(i, CPU).error, estimate.ENOUGH)
        slow = Book()
        for n in range(estimate.SHOW_AT - 1):
            slow.add(i, CPU, n, Sample(1e6, 1e5, seconds=60))
        self.assertTrue(slow.missing([i], CPU), "nunca para sem ter um número para mostrar")

    def test_tempo_do_video_inteiro(self):
        i, book = info(duration=3000), Book()
        book.add(i, CPU, 0, Sample(1e6, 1e5, encode=9))
        self.assertIsNone(book.time(i, CPU))
        book.add(i, CPU, 1, Sample(1e6, 0.0, quick=1e5))          # só meia resolução: não diz nada do tempo
        book.add(i, CPU, 2, Sample(1e6, 1e5, encode=6))
        self.assertAlmostEqual(book.time(i, CPU), 7.5 / 3 * 3000)
        self.assertAlmostEqual(book.time(info("outro.mkv", duration=600), CPU, [i]), 7.5 / 3 * 600)

    def test_temporada_divide_os_trechos(self):
        eps, book = [info(f"Mirante {n}.mkv") for n in range(24)], Book()
        jobs = book.missing(eps, CPU)
        self.assertEqual(len(jobs), estimate.CLIPS)
        self.assertEqual(len({i.path for i, _ in jobs}), estimate.VIDEOS)
        for i, n in jobs:
            book.add(i, CPU, n, Sample(9e5, 1e5))
        self.assertEqual(book.missing(eps, CPU), [])
        self.assertTrue(all(book.size(e, CPU, eps) for e in eps), "os que não foram medidos seguem a conta dos outros")
        self.assertIsNone(book.size(info("4K.mkv", height=2160), CPU, eps), "outro formato, outra conta")
        self.assertEqual(len(book.missing(eps, Options(video="av1", av1_preset="high"))), estimate.CLIPS, "outra opção mede de novo")

    def test_trechos_cabem_no_video(self):
        i = info(duration=100)
        at = [estimate.clip(i, n)[0] for n in range(40)]
        self.assertTrue(all(0 <= t <= 97 for t in at))
        self.assertLess(max(b - a for a, b in zip(sorted(at), sorted(at)[1:])), 8, "espalhados")

    def test_cenas_pesadas_sao_mais_medidas_sem_aumentar_a_conta(self):
        """10% do vídeo pesa 10× mais no original e 30× mais comprimido: a conta acerta mesmo assim."""
        curve, at = [], 0
        for t in range(0, 1500, 2):
            curve.append((float(t), at))
            at += 2 * (5_000_000 if 300 <= t < 450 else 500_000)
        i = MediaInfo(Path("curva.mkv"), 1500.0, at, streams=[Stream(0, "video", "h264", height=1080)])
        with mock.patch.object(estimate, "weight_curve", return_value=curve):
            clips = [estimate.clip(i, n) for n in range(40)]
        heavy = sum(300 <= a < 450 for a, _ in clips)
        self.assertGreater(heavy, 20)
        rate = estimate.video_rate(i)
        got = predict([Sample(0, 0, (900_000 if 300 <= a < 450 else 30_000) * w / rate) for a, w in clips], rate, 1500)
        self.assertAlmostEqual(got.video / (150 * 900_000 + 1350 * 30_000), 1, delta=0.1)

    def test_espaco_no_disco_usa_o_medido(self):
        with tempfile.TemporaryDirectory() as d:
            i = info(Path(d) / "a.mkv")
            plan = build(i, tracks_from(i, []), CPU)
            plan.expected = 123
            self.assertEqual(estimate_size(plan, CPU), 123)


class HdrTest(unittest.TestCase):
    def args(self, opt, **v):
        i = info(**v)
        plan = build(i, tracks_from(i, []), opt)
        return " ".join(plan.args), plan

    def test_placa_mantem_dez_bits(self):
        gpu = Options(video="av1", av1_encoder="av1_vaapi")
        self.assertIn("format=p010|vaapi", self.args(gpu, bits=10, hdr=True)[0])
        self.assertIn("format=nv12|vaapi", self.args(gpu)[0])

    def test_dolby_vision(self):
        film = dict(bits=10, hdr=True, dolby=8, dolby_base=1)
        with mock.patch("apposoflix.plan.writes_dolby", lambda *_a: True):
            args, p = self.args(CPU, **film)
            self.assertIn("-dolbyvision 1 -strict unofficial", args)
            self.assertTrue(p.ok and any("Dolby Vision fica" in w for w in p.warnings))
            for opt, v in ((Options(video="av1", av1_encoder="av1_vaapi"), film), (CPU, film | {"dolby": 7, "dolby_base": 6}),
                           (CPU, film | {"dolby_base": 4}), (CPU, {"bits": 10, "hdr": True})):
                args, p = self.args(opt, **v)
                self.assertNotIn("-dolbyvision", args)
                self.assertEqual(any("tira o Dolby Vision" in w for w in p.warnings), "dolby" in v)
        with mock.patch("apposoflix.plan.writes_dolby", lambda *_a: False):
            self.assertNotIn("-dolbyvision", self.args(CPU, **film)[0], "ffmpeg antigo não conhece a opção")
        _, p = self.args(CPU, bits=10, dolby=5, dolby_only=True)
        self.assertFalse(p.ok, "perfil 5 sem o Dolby Vision fica com as cores erradas")
        self.assertTrue(self.args(Options(), bits=10, dolby=5, dolby_only=True)[1].ok, "sem comprimir, pode")

    def test_le_os_bits_e_o_hdr(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:d=1:r=10", "-vf",
                            "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc", "-pix_fmt", "yuv420p10le",
                            "-c:v", "libsvtav1", "-preset", "12", str(f)], check=True, stderr=subprocess.DEVNULL)
            v = probe(f).videos[0]
            self.assertEqual((v.bits, v.hdr, v.dolby), (10, True, 0))


class AbaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.asked = []

        def fake(i, opt, n, *_a, **_k):
            time.sleep(0.02)
            self.asked.append((i.path.name, opt.av1_preset, n))
            return Sample(1e5, {"high": 5e4, "compact": 1e4}.get(opt.av1_preset, 2e4) * self.factor)
        self.factor = 1
        p = mock.patch.object(estimate, "sample", fake)
        p.start()
        self.addCleanup(p.stop)

    def open(self):
        folder = self.b.root / "Mirante"
        for n in (1, 2):
            video(folder / f"Mirante.S01E0{n}.mkv")
        ws = self.b.workspace()
        ws.add_paths([str(folder)])
        self.b.idle(ws)
        for ep in ws.episodes:
            ep.info.duration, ep.info.size = 1000.0, 400_000_000
            ws._mark(ep)
        ws._refresh_marks()
        return ws

    def choose(self, ws, preset):
        ws.compress.setCurrentIndex(ws.compress.findData(preset))
        self.b.wait(lambda: not ws.size_timer.isActive() and not ws.sizing.running(), 10, "a estimativa")

    def test_espera_o_app_acabar_de_conferir(self):
        ws = self.open()
        with mock.patch("apposoflix.app.short_tasks", lambda: True):
            ws.compress.setCurrentIndex(ws.compress.findData("high"))
            ws._measure_size()
            self.assertEqual(self.asked, [])
            self.assertTrue(ws.size_timer.isActive(), "tenta de novo sozinho")
            self.assertIn("medindo", ws.size_note.text())
            ws._stop_sizing()

    def test_espera_a_transcricao_e_a_traducao(self):
        """As duas disputavam o computador: o filme demorava minutos a mais para sincronizar."""
        import threading
        from apposoflix import app
        from PySide6.QtCore import Signal
        gate = threading.Event()
        self.addCleanup(gate.set)

        class Lento(app.SyncWorker):
            finished = Signal()

            def work(self):
                gate.wait(20)
                self.finished.emit()
        ws, other = self.open(), self.b.workspace()
        ws.compress.setCurrentIndex(ws.compress.findData("high"))
        ws.size_timer.stop()
        sizing = app.SizeWorker([], ws.options())
        pace = app.SizeWorker([], ws.options(), pace=True)
        with mock.patch.object(app, "_THREADS", [(mock.Mock(isFinished=lambda: False), w) for w in (sizing, pace)]):
            other._spawn(Lento([], self.b.root))                 # em outra aba também vale
            self.assertTrue(sizing.stop, "a medição que já rodava para")
            self.assertFalse(pace.stop, "a do ritmo é curta e não recomeça sozinha")
            ws._measure_size()
            self.assertEqual(self.asked, [])
            self.assertIn("quando a tarefa em andamento terminar", ws.size_note.text())
            self.assertTrue(ws.size_timer.isActive(), "tenta de novo sozinho")
            gate.set()
            self.b.wait(lambda: self.asked and not ws.sizing.running() and not ws.size_timer.isActive(), 15, "a estimativa depois")
        self.assertNotIn("quando a tarefa", ws.size_note.text())

    def test_recados_nao_espremem_o_exemplo_das_pastas(self):
        ws = self.open()
        ws.resize(1650, 900)
        ws.show()
        ws.compress.setCurrentIndex(ws.compress.findData("high"))
        ws.size_timer.stop()
        ws.tree.show_names(["Filmes", "Mirante (2020) [tmdbid-1]", "Mirante (2020).mkv"])
        for text in ("curto", "Um recado comprido que quebra em várias linhas na coluna estreita. " * 3):
            for note in (ws.size_note, ws.dolby_note, ws.warn):
                note.setText(text)
            self.b.wait(lambda: not ws.form_timer.isActive() and ws.tree.isVisible(), 5, "o exemplo")
            for w in (ws.tree, ws.size_note, ws.dolby_note, ws.warn):
                self.assertGreaterEqual(w.height(), max(w.heightForWidth(w.width()), w.minimumSizeHint().height()))
        # sem altura para tudo: o exemplo some inteiro (nunca pela metade) e a janela não cresce; com altura, volta
        low = ws.minimumSizeHint().height()
        for high in (max(low, 730), 1000):
            ws.resize(1650, high)
            self.b.wait(lambda: not ws.form_timer.isActive(), 5, "o arranjo")
            self.assertEqual(ws.height(), high)
            self.assertTrue(ws.tree.isHidden() or ws.tree.height() >= ws.tree.sizeHint().height(), high)
        self.assertFalse(ws.tree.isHidden())
        ws._stop_sizing()

    def test_dolby_vision_oferece_o_processador(self):
        ws = self.open()
        for ep in ws.episodes:
            ep.info.videos[0].dolby, ep.info.videos[0].dolby_base = 8, 1
        if ws.encoder.findData("av1_vaapi") < 0:
            ws.encoder.addItem("Placa de vídeo", "av1_vaapi")
        with mock.patch("apposoflix.plan.writes_dolby", lambda *_a: True):
            ws.encoder.setCurrentIndex(ws.encoder.findData("av1_vaapi"))
            self.choose(ws, "high")
            self.assertIn("se perde", ws.dolby_note.text())
            ws.dolby_note.linkActivated.emit("cpu")
            self.b.wait(lambda: not ws.size_timer.isActive() and not ws.sizing.running(), 10, "a estimativa")
            self.assertEqual(ws.options().av1_encoder, "libsvtav1")
            self.assertIn("Dolby Vision fica", ws.dolby_note.text())
            ws.compress.setCurrentIndex(0)
            self.assertEqual(ws.dolby_note.text(), "")

    def test_mostra_e_acompanha_as_opcoes(self):
        ws = self.open()
        self.assertEqual(ws.size_note.text(), "")
        self.choose(ws, "high")
        high = ws.size_note.text()
        self.assertIn("nos 2 vídeos", high)
        self.assertNotIn("refinando", high)
        self.assertLess(len(self.asked), estimate.CLIPS, "trechos iguais: a margem fica pequena logo")
        first = len(self.asked)
        self.choose(ws, "compact")
        self.assertNotEqual(ws.size_note.text(), high)
        both = len(self.asked)
        self.assertGreater(both, first)
        self.choose(ws, "high")
        self.assertEqual((ws.size_note.text(), len(self.asked)), (high, both), "voltar é na hora")
        ws._mark(ws.episodes[0], False)
        ws._refresh_marks()
        self.assertIn("(era ", ws.size_note.text())
        ws.compress.setCurrentIndex(0)
        self.assertEqual(ws.size_note.text(), "")

    def test_diz_quanto_leva_e_aprende(self):
        from apposoflix import config
        ws = self.open()
        self.choose(ws, "high")
        opt = ws.options()
        for ep in ws.episodes:
            for n in (0, 1):
                ws.size_book.add(ep.info, opt, n, Sample(1e6, 1e5, encode=3 * 3600 / ep.info.duration))
        ws._refresh_size()
        self.assertIn("leva cerca de 1 h 20 min", ws.size_note.text())        # 2 vídeos × 1 h × 0,65
        config.learn_pace(ws.settings, "libsvtav1", 1.35)
        self.assertEqual(config.encode_pace(ws.settings, "libsvtav1"), 1.0)
        ws._refresh_size()
        self.assertIn("leva cerca de 2 h", ws.size_note.text())

    def finish(self, ws, trashed=False):
        """Um vídeo que levou 1000 s, processado antes de haver trechos medidos."""
        from apposoflix import app
        ws.compress.setCurrentIndex(ws.compress.findData("high"))
        ws._stop_sizing()
        ep, opt = ws.episodes[0], ws.options()
        ws.size_book.done.clear()
        ws.mux_raw, ws.mux_began = {id(ep): (opt, 0.0)}, time.monotonic() - 1000
        for e in ws.episodes[1:]:
            ws._mark(e, False)
        self.assertEqual(app.PACE_FROM, 60)
        if trashed:
            ep.info.path.unlink()
        with mock.patch.object(ws, "_all_done"):
            ws._ep_done(ep, "ok", "")
        return ep, opt

    def test_processou_sem_medir_aprende_depois(self):
        from apposoflix import config
        ws = self.open()
        ws.jobs_ok = ws.jobs_bad = ws.jobs_done = 0
        ep, opt = self.finish(ws)
        with mock.patch.object(estimate, "sample", lambda *_a, **_k: Sample(1e5, 5e4, encode=3.0)):      # ritmo dos trechos: 1000 s
            ws._measure_pace()
            ws._refresh_size()                           # nada mais marcado: não pode derrubar esta medida
            self.b.wait(lambda: ws.pace_due is None and not ws.sizing.running(), 10, "o ritmo")
        self.assertAlmostEqual(config.encode_pace(ws.settings, "libsvtav1"), (0.65 + 1) / 2, delta=0.01)

    def test_ritmo_espera_a_vez_e_desiste_sem_o_original(self):
        from apposoflix import app, config
        ws = self.open()
        ws.jobs_ok = ws.jobs_bad = ws.jobs_done = 0
        self.finish(ws, trashed=True)
        with mock.patch.object(app, "others_working", lambda _m: True):
            ws.pace_due = (ws.episodes[1].info, *ws.pace_due[1:])
            ws._measure_pace()
            self.assertTrue(ws.pace_timer.isActive() and ws.pace_due)
        ws.pace_due = (ws.episodes[0].info, *ws.pace_due[1:])
        ws._measure_pace()
        self.assertIsNone(ws.pace_due)
        self.assertEqual(config.encode_pace(ws.settings, "libsvtav1"), 0.65)

    def test_trechos_do_ritmo_sao_os_de_verdade(self):
        from types import SimpleNamespace
        with mock.patch.object(estimate, "slow", lambda *_: True):
            got = estimate.pace_clips(SimpleNamespace(videos=[None]), CPU)
        self.assertEqual(len(got), estimate.SHOW_AT)
        self.assertTrue(all(estimate._both(n) for n in got))

    def test_avisa_quando_nao_compensa(self):
        self.factor = 100
        ws = self.open()
        self.choose(ws, "high")
        self.assertIn("Quase não economiza", ws.size_note.text())

    def test_erro_nao_fica_tentando(self):
        ws = self.open()
        with mock.patch.object(estimate, "sample", side_effect=RuntimeError("x")) as s:
            self.choose(ws, "high")
            time.sleep(0.05)
            ws._refresh_marks()
            self.assertEqual(s.call_count, 1)
        self.assertIn("não deu para medir", ws.size_note.text())


class DeVerdadeTest(unittest.TestCase):
    def test_bate_com_o_video_comprimido(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "mandelbrot=s=320x180:r=24", "-t", "30", "-c:v", "mpeg4", "-b:v", "2M",
                            str(f)], check=True)
            i, book = probe(f), Book()
            for info_, n in book.missing([i], CPU)[:14]:
                book.add(i, CPU, n, estimate.sample(i, CPU, n))
            plan = build(i, [], CPU, output=Path(d) / "b.mkv")
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), *estimate.video_codec(i.videos[0], CPU), str(plan.output)], check=True,
                           stderr=subprocess.DEVNULL)
            self.assertAlmostEqual(book.size(i, CPU).video / plan.output.stat().st_size, 1, delta=0.35)

    def test_parar(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.mkv"
            video(f)
            i = probe(f)
            i.duration = max(i.duration, 7)
            t = time.time()
            self.assertIsNone(estimate._run(["sleep", "20"], lambda: True))
            self.assertLess(time.time() - t, 3)


if __name__ == "__main__":
    unittest.main()
