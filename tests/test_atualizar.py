"""Atualização dentro do app: GitHub de mentira (servidor local), download conferido pelo SHA-256, janela e menu Ajuda."""
import hashlib
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apposoflix import __version__, config, updates  # noqa: E402

PACKAGE = b"pacote de mentira " * 5000
RELEASE = {"tag_name": "v99.1.0", "html_url": "https://example.invalid/r", "body": "## Novidades\n- coisa nova",
           "assets": []}


class FakeGitHub(BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):
        if self.path == "/latest":
            body = json.dumps(RELEASE).encode()
        elif self.path.startswith("/files/"):
            body = PACKAGE
        else:
            self.send_error(404)
            return
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class AtualizarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.server = HTTPServer(("127.0.0.1", 0), FakeGitHub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.api = base + "/latest"
        digest = hashlib.sha256(PACKAGE).hexdigest()
        RELEASE["assets"] = [
            {"name": "apposoflix-99.1.0-1.fc45.noarch.rpm", "browser_download_url": base + "/files/a.rpm",
             "size": len(PACKAGE), "digest": "sha256:" + digest},
            {"name": "apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm", "browser_download_url": base + "/files/w.rpm",
             "size": 1, "digest": "sha256:" + digest},
            {"name": "ApposoFlix-99.1.0.flatpak", "browser_download_url": base + "/files/a.flatpak",
             "size": len(PACKAGE), "digest": "sha256:" + digest}]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = QSettings(str(Path(self.tmp.name) / "t.conf"), QSettings.IniFormat)

    def test_versoes(self):
        self.assertTrue(updates.newer("0.10.0", "0.9.9"))
        self.assertTrue(updates.newer("v0.6.5", "0.6.4"))
        self.assertFalse(updates.newer("0.6.4", "0.6.4"))
        self.assertFalse(updates.newer("0.6.3", "0.6.4"))

    def test_ultima_release_e_pacote_certo(self):
        r = updates.latest(self.api)
        self.assertEqual(r.version, "99.1.0")
        self.assertIn("coisa nova", r.notes)
        self.assertEqual(updates.pick(r, "rpm").name, "apposoflix-99.1.0-1.fc45.noarch.rpm")      # não o whisper
        self.assertEqual(updates.pick(r, "flatpak").name, "ApposoFlix-99.1.0.flatpak")
        self.assertIsNone(updates.pick(r, "source"))

    def test_sem_conexao(self):
        with self.assertRaises(updates.UpdateError):
            updates.latest("http://127.0.0.1:9/nada", timeout=2)

    def test_download_conferido(self):
        r = updates.latest(self.api)
        seen = []
        path = updates.download(updates.pick(r, "flatpak"), Path(self.tmp.name), seen.append)
        self.assertEqual(path.read_bytes(), PACKAGE)
        self.assertAlmostEqual(seen[-1], 1.0)
        bad = updates.Asset("x.flatpak", r.assets[2].url, 0, "0" * 64)
        with self.assertRaises(updates.UpdateError):
            updates.download(bad, Path(self.tmp.name))
        self.assertFalse((Path(self.tmp.name) / "x.flatpak").exists())         # arquivo errado não fica
        self.assertFalse((Path(self.tmp.name) / "x.flatpak.part").exists())

    def test_status(self):
        self.assertEqual(config.update_status(self.settings)[0], "falta")
        config.store_update_check(self.settings, updates.Release(__version__, ""))
        self.assertEqual(config.update_status(self.settings)[0], "ok")
        config.store_update_check(self.settings, updates.Release("99.0.0", ""))
        state, text = config.update_status(self.settings)
        self.assertEqual(state, "erro")
        self.assertIn("99.0.0", text)
        config.store_update_check(self.settings, None, "sem conexão com o GitHub")
        self.assertIn("sem conexão", config.update_status(self.settings)[1])

    def _window(self):
        from apposoflix import app as A
        with mock.patch.object(A, "QSettings", lambda *_: self.settings):
            w = A.MainWindow()
        self.addCleanup(w.deleteLater)
        return A, w

    def _wait(self, w):
        while w.updates_check is not None:
            self.app.processEvents()
            w.updates_check and w.updates_check.wait(50)
        self.app.processEvents()

    def test_menu_avisa_versao_nova_e_janela(self):
        A, w = self._window()
        self.assertEqual(w.update_button.text(), "Procurar atualização")
        self.assertIn(__version__, w.version_label.text())
        real = updates.latest
        with mock.patch.object(updates, "latest", lambda *_a, **_k: real(self.api)), \
                mock.patch.object(updates, "AUTO", True), \
                mock.patch.object(config, "check_updates", lambda *_: True):
            w._check_updates()
            self._wait(w)
        self.assertIn("99.1.0", w.update_button.text())
        self.assertIn("99.1.0", w.ws.hint.text())
        self.assertEqual(config.update_status(self.settings)[0], "erro")          # Status mostra que há versão nova
        from apposoflix.update_ui import UpdateDialog
        d = UpdateDialog(w, w.pending_release, self.settings, kind="flatpak")
        self.addCleanup(d.deleteLater)
        self.assertTrue(d.go.isEnabled())
        with mock.patch("apposoflix.update_ui.downloads_folder", lambda: Path(self.tmp.name)), \
                mock.patch("apposoflix.update_ui.QDesktopServices.openUrl") as opened:
            d.start()
            while d.getter is not None:
                self.app.processEvents()
                d.getter and d.getter.wait(50)
        opened.assert_called_once()
        self.assertEqual((Path(self.tmp.name) / "ApposoFlix-99.1.0.flatpak").read_bytes(), PACKAGE)
        self.assertIn("Instalar", d.how.text())
        _, w2 = self._window()                       # abrir de novo: verde desde o começo, antes de perguntar ao GitHub
        self.assertIn("99.1.0", w2.update_button.text())
        d.skip()
        self.assertEqual(self.settings.value("atualizacoes/pular"), "99.1.0")

    def test_rpm_instala_com_dnf(self):
        from apposoflix.update_ui import UpdateDialog
        r = updates.latest(self.api)
        d = UpdateDialog(None, r, self.settings, kind="rpm")
        self.addCleanup(d.deleteLater)
        calls = []

        def run(cmd, **_):
            calls.append(cmd)
            return mock.Mock(returncode=0, stderr="")
        with mock.patch("apposoflix.update_ui.downloads_folder", lambda: Path(self.tmp.name)), \
                mock.patch("apposoflix.update_ui.subprocess.run", run):
            d.start()
            while d.getter is not None:
                self.app.processEvents()
                d.getter and d.getter.wait(50)
        self.assertEqual(calls[0][:4], ["pkexec", "dnf", "install", "-y"])
        self.assertTrue(calls[0][4].endswith(".noarch.rpm"))
        self.assertIn("Instalado", d.how.text())

    def test_codigo_fonte_nao_baixa(self):
        from apposoflix.update_ui import UpdateDialog
        d = UpdateDialog(None, updates.latest(self.api), self.settings, kind="source")
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.go.isEnabled())
        self.assertIn("git pull", d.how.text())

    def test_ja_tem_a_mais_nova(self):
        A, w = self._window()
        with mock.patch.object(updates, "latest", lambda *_a, **_k: updates.Release(__version__, "")):
            w.update_button.click()                                   # sem versão conhecida: procura na hora
            self._wait(w)
        self.assertFalse(w.ws.message.isHidden(), "o recado vem na faixa em cima da lista, sem janela")
        self.assertIn("versão mais nova", w.ws.message.text.text())
        self.assertEqual(w.ws.message.kind, "positive")
        self.assertEqual(w.update_button.text(), "Procurar atualização")

    def test_novidades_na_ajuda(self):
        A, w = self._window()
        w.open_help("Novidades")
        self.assertEqual(w.help.current, "Novidades")
        self.assertIn(__version__, w.help.view.toPlainText())
        self.assertIn("releases", w.help.view.toPlainText())
        w.help.close()


if __name__ == "__main__":
    unittest.main()
