import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from apposoflix import logbook  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class LimpezaTest(unittest.TestCase):
    def test_tira_nomes_chaves_e_pastas(self):
        home = str(Path.home())
        video = f"{home}/Vídeos/Série Secreta/S01/Série Secreta S01E02.mkv"
        logbook.hide_files([video])
        logbook.hide_secret("chave-muito-secreta", "fulano")
        dirty = (f"{video}: Invalid data\nSérie Secreta S01E02 [tradução]\n"
                 "https://api.themoviedb.org/3/x?api_key=abcdef123&q=1 chave-muito-secreta fulano\n"
                 "Authorization: Bearer eyJhbGciOi.abc.def a.b@exemplo.com\n"
                 "'/mnt/DISCO/Filmes/Outro Filme (2001)/Outro Filme.mp4' e /run/media/fulaninho/HD/Meu Filme.mkv: erro\n"
                 "[Errno 13] '/mnt/DISCO/Pasta Proibida'\n"
                 f'  File "{home}/Projetos/apposoflix/apposoflix/app.py", line 10, in start')
        out = logbook.clean(dirty)
        for secret in ("Secreta", "abcdef123", "muito", "fulan", "eyJ", "exemplo", "Outro", "Meu Filme", "DISCO",
                       "Proibida", home):
            self.assertNotIn(secret, out)
        self.assertIn('File "~/Projetos/apposoflix/apposoflix/app.py", line 10', out)
        self.assertIn("Invalid data", out)


class RelatorioTest(unittest.TestCase):
    def test_cabe_no_endereco_e_e_o_que_aparece(self):
        body, url = logbook.report("Não abre & trava?", "Cliquei em “Abrir”", "Traceback\n  File\nValueError: ç",
                                   "\n".join(f"linha {i} ção" for i in range(2000)), ["ApposoFlix 1"])
        self.assertLessEqual(len(url), logbook.URL_LIMIT)
        q = parse_qs(urlsplit(url).query)
        self.assertEqual(q["title"], ["Não abre & trava?"])
        self.assertEqual(q["body"], [body])
        self.assertIn("ValueError: ç", body)
        self.assertIn("linha 1999", body)             # o fim do registro é o que importa
        self.assertNotIn("linha 0 ", body)

    def test_textos_enormes(self):
        for story, error in (("á" * 20000, ""), ("", "é" * 20000), ("x " * 9000, "\n".join(["y" * 300] * 99))):
            _, url = logbook.report("t", story, error)
            self.assertLessEqual(len(url), logbook.URL_LIMIT)


class QuedaTest(unittest.TestCase):
    def run_app(self, folder, code):
        return subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path\nfrom apposoflix import logbook\n"
                               f"logbook.install(Path({str(folder)!r}))\n{code}"],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_queda_e_lembrada_so_uma_vez(self):
        with tempfile.TemporaryDirectory() as tmp:
            # PR_SET_DUMPABLE=0: a queda de propósito não vai para o visualizador de falhas do sistema
            # (RLIMIT_CORE=0 não basta: o systemd-coredump registra mesmo assim).
            no_core = "import ctypes; assert ctypes.CDLL(None).prctl(4, 0, 0, 0, 0) == 0\n"
            r = self.run_app(tmp, no_core + "logbook.log.info('antes da queda')\nimport faulthandler; faulthandler._sigsegv()")
            self.assertLess(r.returncode, 0)
            show = "print(logbook.previous_crash); print(logbook.previous_log); logbook.close()"
            out = self.run_app(tmp, show).stdout
            self.assertIn("Segmentation fault", out)
            self.assertIn("antes da queda", out)
            self.assertEqual(self.run_app(tmp, show).stdout.strip(), "")
            self.assertEqual([f.name for f in Path(tmp).glob("queda-*")], [])


class JanelaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.handlers = list(logbook.log.handlers)
        hooks = sys.excepthook, logbook.threading.excepthook
        logbook.install(Path(self.tmp.name))

        def undo():
            logbook.close()
            sys.excepthook, logbook.threading.excepthook = hooks
            logbook.on_error = None
            for h in [h for h in logbook.log.handlers if h not in self.handlers]:
                logbook.log.removeHandler(h)
                h.close()
        self.addCleanup(undo)
        err = mock.patch("sys.stderr", None)      # o erro de mentira não suja a saída dos testes
        err.start()
        self.addCleanup(err.stop)

    def wait(self, ok, ms=5000):
        from PySide6.QtTest import QTest
        for _ in range(ms // 10):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def test_erro_num_clique_avisa_e_abre_a_issue(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton, QWidget
        from apposoflix import report
        win = QWidget()
        button = QPushButton("quebra", win)
        button.clicked.connect(lambda: {}["falta"])
        win.show()
        watcher = report.ErrorWatcher(win)
        QTest.mouseClick(button, Qt.LeftButton)
        self.wait(lambda: watcher.box is not None)
        tell = next(b for b in watcher.box.buttons() if "Relatar" in b.text())
        QTest.mouseClick(tell, Qt.LeftButton)
        self.wait(lambda: win.findChildren(report.ReportDialog))
        dlg = win.findChildren(report.ReportDialog)[0]
        self.assertEqual(dlg.title.text(), "KeyError: 'falta'")
        dlg.story.setPlainText("Cliquei no botão")
        opened = []
        with mock.patch.object(report.QDesktopServices, "openUrl", lambda u: (opened.append(u), True)[1]):
            QTest.mouseClick(dlg.send, Qt.LeftButton)
        url = bytes(opened[0].toEncoded()).decode()
        self.assertTrue(url.startswith("https://github.com/mniceas/apposoflix/issues/new?labels=bug&title=KeyError"))
        self.assertEqual(parse_qs(urlsplit(url).query)["body"], [logbook.report(
            dlg.title.text(), "Cliquei no botão", dlg.error, dlg.logtext, dlg.info)[0]])
        QTest.mouseClick(button, Qt.LeftButton)        # o mesmo erro de novo: não avisa outra vez
        QTest.qWait(100)
        self.assertIsNone(watcher.box)

    def test_trabalho_que_quebra_nao_prende_a_aba(self):
        from PySide6.QtCore import QSettings, QThread
        from apposoflix.app import Worker, Workspace, guarded
        from PySide6.QtCore import Signal
        seen = []

        class Broken(Worker):
            finished = Signal()

            @guarded
            def work(self):
                seen.append(QThread.currentThread())
                raise ZeroDivisionError("de propósito")

        errors = []
        logbook.on_error = errors.append
        ws = Workspace(QSettings(self.tmp.name + "/t.conf", QSettings.IniFormat))
        done = []
        ws._spawn(Broken(), lambda: done.append(1))
        self.wait(lambda: done and not ws.busy())
        self.assertIsNot(seen[0], self.app.thread())
        self.assertIn("ZeroDivisionError: de propósito", errors[0])
        self.assertIn("ZeroDivisionError", logbook.tail())

    def test_botao_de_informacoes_so_com_icone_e_f9(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QToolBar
        from PySide6.QtCore import QSettings
        from apposoflix import app as A
        conf = self.tmp.name + "/j.conf"
        with mock.patch.object(A, "QSettings", lambda *a: QSettings(conf, QSettings.IniFormat)):
            w = A.MainWindow()
        self.addCleanup(w.deleteLater)
        w.show()
        texts = [a.text() for a in w.findChild(QToolBar).actions()]
        self.assertNotIn("Informações", texts)
        self.assertNotIn("Relatar problema", texts)          # foi para o menu Ajuda
        ws = w.ws
        self.assertEqual(ws.info_button.text(), "")
        self.assertFalse(ws.info.isHidden())
        QTest.mouseClick(ws.info_button, Qt.LeftButton)
        self.assertTrue(ws.info.isHidden())
        self.assertIn("Mostrar", ws.info_button.toolTip())
        w.activateWindow()
        QTest.qWait(50)
        QTest.keyClick(w, Qt.Key_F9)
        self.assertFalse(ws.info.isHidden())


if __name__ == "__main__":
    unittest.main()
