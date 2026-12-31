import time
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from apposoflix.autosync import SyncResult
from apposoflix.steps import Step, duration

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class StepTest(unittest.TestCase):
    def test_tempo_que_falta_anda_entre_as_medidas(self):
        s = Step("transcrevendo", started=100.0)
        s.advance(0.0, 100)
        self.assertEqual(s.text(107), "transcrevendo… 0% · há 7 s")
        s.advance(0.25, 130)
        self.assertEqual(s.text(130), "transcrevendo… 25% · faltam cerca de 1 min 30 s")
        s.advance(0.25, 140)                                   # mesma porcentagem: não muda o ritmo
        self.assertEqual(s.text(140), "transcrevendo… 25% · faltam cerca de 1 min 20 s")
        self.assertEqual(s.text(230), "transcrevendo… 25% · quase no fim, há 2 min 10 s")
        self.assertEqual(Step("ouvindo", started=0).text(3), "ouvindo… · há 3 s")
        self.assertEqual([duration(x) for x in (0, 59.6, 60, 725, 3600, 18600)],
                         ["0 s", "1 min", "1 min", "12 min", "1 h", "5 h 10 min"])

    def test_compressao_longa_diz_logo_quanto_falta(self):
        s = Step("comprimindo", started=0.0, long=True, guess=18000.0)
        s.advance(0.001, 20)
        self.assertEqual(s.time_text(20), "faltam cerca de 5 h", "ainda sem ritmo: vale a estimativa")
        s.advance(0.02, 480)
        self.assertEqual(s.time_text(480), "faltam cerca de 6 h 30 min", "com 2% já vale o ritmo de verdade")
        self.assertEqual(Step("x", fraction=0.02, started=0.0, measured=480.0).time_text(480), "há 8 min")


class SincroniaMostraTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        from apposoflix import app as A
        self.A = A
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for k in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            p = mock.patch.dict(os.environ, {k: str(self.root / k)})
            p.start()
            self.addCleanup(p.stop)
        video = self.root / "Teste S01E01.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:d=2", "-f", "lavfi", "-i", "sine=d=2",
                        "-c:v", "mpeg4", "-metadata:s:a:0", "language=eng", str(video)], check=True)
        self.sub = self.root / "nova.pt-BR.srt"
        self.sub.write_text("1\n00:00:00,500 --> 00:00:01,000\noi\n")
        self.w = A.MainWindow()
        self.ws = self.w.ws
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.ws.shutdown)
        self.ws.add_paths([video])
        self.wait(lambda: self.ws.episodes and self.ws.episodes[0].tracks and not self.ws.busy())
        self.ep = self.ws.episodes[0]
        self.ws._add_track(self.ep, self.sub, sync=False)

    def wait(self, ok, seconds=15):
        import time
        end = time.monotonic() + seconds
        while not ok():
            self.assertLess(time.monotonic(), end, "demorou demais")
            self.app.processEvents()
            time.sleep(0.01)

    def run_sync(self):
        """Sincroniza com o áudio sem certeza e uma transcrição que só anda quando o teste deixa."""
        self.go, self.half = threading.Event(), threading.Event()

        def transcribe(info, audio, dest, progress=None, should_stop=lambda: False, **k):
            progress(0.4)
            self.half.set()
            while not self.go.wait(0.02):
                if should_stop():
                    raise RuntimeError("cancelado")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("")
            return dest
        for name, value in {"apposoflix.autosync.sync": lambda *a, **k: SyncResult(5.9, 1.0, 7.4, "áudio"),
                            "apposoflix.autosync.longer_than_video": lambda *a: False,
                            "apposoflix.autosync.sync_with_transcript": lambda *a: SyncResult(6.0, 1.0, 9.0, "transcrição", threshold=5.5),
                            "apposoflix.transcribe.transcribe": transcribe, "apposoflix.transcribe.find_whisper": lambda: Path("w"),
                            "apposoflix.transcribe.find_model": lambda: Path("m")}.items():
            p = mock.patch(name, value)
            p.start()
            self.addCleanup(p.stop)
        self.ws._run_sync([(self.ep, self.ep.tracks[-1])])
        self.wait(lambda: self.half.is_set() and "40%" in self.ep.status)

    def test_mostra_a_etapa_a_porcentagem_e_o_relogio(self):
        self.run_sync()
        self.assertIn("transcrevendo para conferir a sincronia… 40%", self.ep.status)
        self.assertIn("transcrevendo as falas", self.ws.hint.text())
        self.assertFalse(self.ws.total.isHidden())
        self.assertEqual(self.ws.total.value(), 40)
        self.assertRegex(self.ws.total.text(), r"^40%$")
        self.assertRegex(self.ws.doing.full, r"^Transcrevendo para conferir a sincronia · .+")
        self.assertFalse(self.ws.doing.isHidden())
        before = self.ep.status
        self.wait(lambda: self.ep.status != before, 4)                       # o relógio anda sozinho
        self.go.set()
        self.wait(lambda: not self.ws.busy())
        self.assertIn("+6,00 s", self.ep.status)
        self.assertEqual(self.ep.tracks[-1].offset, 6.0)
        self.assertTrue(self.ws.total.isHidden() and self.ws.doing.isHidden())
        self.assertFalse(self.ws.steps)

    def test_pelos_trechos_a_legenda_certa_nao_ganha_ajuste(self):
        """A nota dos trechos vai de 0 a 1: não pode ser comparada com os números da transcrição inteira."""
        from types import SimpleNamespace
        from apposoflix.autosync import CLIPS_REFERENCE, CLIPS_THRESHOLD
        t = self.ep.tracks[-1]
        with mock.patch.object(self.ws.main, "worker", SimpleNamespace(compare=True, stop=False)):
            self.ws.sync_results = []
            self.ws._synced(self.ep, t, SyncResult(0.12, 1.0, 0.53, CLIPS_REFERENCE, CLIPS_THRESHOLD), "")
            self.assertEqual(t.offset, 0.0)
            self.assertIn("já estava certa", self.ep.status)
            self.ws._synced(self.ep, t, SyncResult(-7.2, 1.0, 0.53, CLIPS_REFERENCE, CLIPS_THRESHOLD), "")
            self.assertEqual(t.offset, -7.2)

    def test_parar_nao_pergunta_nem_aplica(self):
        from apposoflix.dialogos import MessageBox as QMessageBox
        self.run_sync()
        with mock.patch.object(QMessageBox, "question") as ask:
            self.ws.cancel.click()
            self.wait(lambda: not self.ws.busy())
        ask.assert_not_called()
        self.assertEqual((self.ep.tracks[-1].offset, self.ep.status), (0.0, "pronto"))
        self.assertIn("Sincronia parada", self.ws.hint.text())

    def test_descricao_de_uma_tarefa_com_varios_videos(self):
        from apposoflix import app as A
        ws = self.ws
        ws.auto.active, ws.main.active = False, True
        ws.main.worker, ws.main.seen, ws.main.step = A.ProbeWorker([self.ep, self.ep, A.Episode(self.ep.pair)]), 0, A.Step("")
        text, fraction = ws.activity()
        self.assertRegex(text, r"^Lendo o arquivo · .+ · 1 de 3$")
        self.assertIsNone(fraction, "nada pronto ainda: a barra só se mexe")
        ws.main.seen = 2
        text, fraction = ws.activity()
        self.assertIn("3 de 3", text)
        self.assertAlmostEqual(fraction, 2 / 3)
        ws.main.worker.stop = True
        self.assertEqual(ws.activity(), ("Parando…", None))
        ws.main.active = False
        self.assertIsNone(ws.activity())


class IconeTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        from apposoflix.app import TaskbarProgress
        self.bar, self.sent = TaskbarProgress(), []
        self.bar._send = lambda v: (self.sent.append(v), setattr(self.bar, "last", v))

    def at(self, seconds):
        self.bar.since = time.monotonic() - self.bar.WAIT - seconds
        self.bar._wave()
        return self.sent[-1] if self.sent else None

    def test_onda_vai_e_volta_e_some_no_fim(self):
        self.bar.update(None, True)
        self.assertIsNone(self.at(-0.3), "tarefa de um instante não mexe no ícone")
        with mock.patch("apposoflix.app.QApplication.style") as style:
            style().styleHint.return_value = 100
            self.assertAlmostEqual(self.at(0.6), 0.5, delta=0.05)
            self.assertAlmostEqual(self.at(1.2), 1, delta=0.05)
            self.assertAlmostEqual(self.at(2.4), 0, delta=0.05)
            style().styleHint.return_value = 0
            self.assertEqual(self.at(0.6), 1.0, "animações desligadas no sistema: aceso, parado")
        self.bar.update(None, False)
        self.assertIsNone(self.sent[-1])
        self.assertFalse(self.bar.timer.isActive())

    def test_processando_mostra_a_porcentagem(self):
        self.bar.update(None, True)
        self.bar.update(0.4, True)
        self.assertEqual(self.sent[-1], 0.4)
        self.assertFalse(self.bar.timer.isActive())

    def test_nunca_mais_estreito_que_os_cantos_do_tema(self):
        """Abaixo de 40% da largura, num painel pequeno, o Plasma desenha o verde para fora do quadrado do ícone."""
        from apposoflix.app import TaskbarProgress
        bar = TaskbarProgress()
        bar.bus, bar.Message = mock.Mock(), mock.Mock()
        got = []
        for v in (0.0, 0.1, 0.5, 1.0, None):
            bar._send(v)
            got.append(bar.Message.createSignal.return_value.setArguments.call_args[0][0][1])
        self.assertEqual([g["progress"] for g in got[:4]], [0.4, 0.46, 0.7, 1.0])
        self.assertEqual([g["progress-visible"] for g in got], [True] * 4 + [False])


if __name__ == "__main__":
    unittest.main()
