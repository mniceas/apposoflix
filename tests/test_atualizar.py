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

from PySide6.QtCore import QObject, QSettings, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from apposoflix import __version__, config, updates  # noqa: E402
from apposoflix.update_ui import UpdatePanel  # noqa: E402

PACKAGE = b"pacote de mentira " * 5000
RELEASE = {"tag_name": "v99.1.0", "html_url": "https://example.invalid/r", "body": "## Novidades\n- coisa nova",
           "assets": []}


class FakePortal(QObject):
    progress, done = Signal(float), Signal(str)

    def start(self):
        self.started = True

    def close(self):
        self.closed = True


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
        d = UpdatePanel(w, w.pending_release, self.settings, kind="flatpak")
        self.addCleanup(d.deleteLater)
        self.assertTrue(d.go.isEnabled())
        with mock.patch("apposoflix.update_ui.downloads_folder", lambda: Path(self.tmp.name)), \
                mock.patch("apposoflix.update_ui.flatpak_update.PortalUpdate", FakePortal), \
                mock.patch("apposoflix.update_ui.flatpak_update.per_user", lambda: False), \
                mock.patch("apposoflix.update_ui.QDesktopServices.openUrl") as opened:
            d.start()
            d.portal.done.emit("sem repositório")                     # o portal não deu: baixa o pacote
            while d.getter is not None:
                self.app.processEvents()
                d.getter and d.getter.wait(50)
        opened.assert_not_called()                                    # o Discover não atualiza app instalado por pacote
        self.assertEqual((Path(self.tmp.name) / "ApposoFlix-99.1.0.flatpak").read_bytes(), PACKAGE)
        self.assertIn("flatpak install --user", d.how.text())
        self.assertIn("flatpak uninstall --system", d.how.text())     # a cópia do sistema não pode sobrar
        _, w2 = self._window()                       # abrir de novo: verde desde o começo, antes de perguntar ao GitHub
        self.assertIn("99.1.0", w2.update_button.text())
        d.skip()
        self.assertEqual(self.settings.value("atualizacoes/pular"), "99.1.0")

    def test_rpm_instala_com_dnf(self):
        r = updates.latest(self.api)
        parent = QWidget()
        d = UpdatePanel(parent, r, self.settings, kind="rpm")
        self.addCleanup(parent.deleteLater)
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
        self.assertIn("instalada", d.how.text())
        self.assertEqual(d.go.text(), "Reiniciar o aplicativo")

    def test_codigo_fonte_nao_baixa(self):
        parent = QWidget()
        d = UpdatePanel(parent, updates.latest(self.api), self.settings, kind="source")
        self.addCleanup(parent.deleteLater)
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

    def test_flatpak_instala_sem_sair_do_app(self):
        A, w = self._window()
        w.pending_release = updates.latest(self.api)
        with mock.patch.object(updates, "how_installed", lambda: "flatpak"), \
                mock.patch("apposoflix.update_ui.flatpak_update.PortalUpdate", FakePortal), \
                mock.patch("apposoflix.update_ui.QDesktopServices.openUrl") as opened:
            w.open_update()
            p = w.update_panel
            p.go.click()
            self.assertTrue(p.portal.started)
            p.portal.progress.emit(0.5)
            self.assertEqual(w.update_button.text(), "Baixando… 50%")
            p.portal.done.emit("")
        opened.assert_not_called()
        self.assertFalse(p.running())
        self.assertEqual(p.go.text(), "Reiniciar o aplicativo")
        self.assertEqual(w.update_button.text(), "Reiniciar o aplicativo")
        self.assertIn("instalada", p.title.text())
        with mock.patch("apposoflix.update_ui.reopen") as again:
            with mock.patch.object(w, "_may_quit", lambda: False):
                p.go.click()
            again.assert_not_called()                                 # a pessoa desistiu de fechar
            p.go.click()
            again.assert_called_once_with("flatpak")

    def test_flatpak_do_usuario_nao_vira_duas_copias(self):
        """O Discover instala para o sistema todo; a cópia do usuário (antiga) continuaria abrindo."""
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        d = UpdatePanel(parent, updates.latest(self.api), self.settings, kind="flatpak")
        d.path = Path(self.tmp.name) / "x.flatpak"
        with mock.patch("apposoflix.update_ui.flatpak_update.per_user", lambda: True), \
                mock.patch("apposoflix.update_ui.QDesktopServices.openUrl") as opened:
            d._hand_over()
        opened.assert_not_called()
        self.assertIn("flatpak install --user", QApplication.clipboard().text())
        self.assertNotIn("uninstall", QApplication.clipboard().text())

    def test_onde_o_flatpak_esta_instalado(self):
        from apposoflix.flatpak_update import per_user
        info = Path(self.tmp.name) / "info"
        for path, mine in (("/var/lib/flatpak/app/x/files", False), ("/casa/eu/.local/share/flatpak/app/x/files", True)):
            info.write_text(f"[Instance]\napp-path={path}\n")
            self.assertEqual(per_user(str(info)), mine)
        self.assertFalse(per_user(str(info) + "-nao-existe"))

    def test_painel_desce_do_botao(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        A, w = self._window()
        w.resize(1300, 800)
        w.show()
        self.app.processEvents()
        w.pending_release = updates.latest(self.api)
        w._show_update()
        b = w.update_button
        self.assertIn("background", b.styleSheet(), "pintado, para chamar a atenção")
        self.app.processEvents()
        b.click()
        p = w.update_panel
        self.app.processEvents()
        self.assertTrue(p.isVisible())
        self.assertFalse(p.isWindow(), "dentro da janela, não é outra")
        under = b.mapTo(w, b.rect().bottomRight())
        self.assertGreaterEqual(p.box.y(), under.y())
        self.assertLessEqual(abs(p.box.geometry().right() - under.x()), 8)
        for size in ((700, 500), (1300, 800)):
            w.resize(*size)
            self.app.processEvents()
            self.assertTrue(w.rect().contains(p.box.geometry()), size)
            self.assertEqual(w.version_label.isVisible(), size[0] >= 1180)
        QTest.mouseClick(p, Qt.LeftButton, Qt.NoModifier, QPoint(20, 400))
        self.assertTrue(p.isHidden(), "clicar fora fecha")
        b.click()
        self.assertTrue(p.isVisible())
        QTest.keyClick(p.go, Qt.Key_Escape)
        self.assertTrue(p.isHidden(), "Esc fecha")
        # fechado no meio do download: o botão mostra o andamento
        p.getter, p.fraction = mock.Mock(), 0.42
        p.moved.emit()
        self.assertEqual(b.text(), "Baixando… 42%")
        p._done(None, "sem internet")
        self.assertTrue(p.isVisible(), "o erro abre o painel de novo")
        self.assertIn("sem internet", p.how.text())
        p.skip()
        self.assertTrue(p.isHidden())
        self.assertNotIn("background", b.styleSheet(), "pulou esta versão: não chama mais a atenção")
        self.assertIn("99.1.0", b.text())
        w.hide()

    def test_novidades_sem_o_que_nao_interessa(self):
        from apposoflix.update_ui import clean_notes
        text = "*Lema.*\n\n![Tela](https://x/y.png)\n\nResumo com *ênfase*.\n\n## Novo\n- item\n\n## Instalar\n    flatpak install\n\n## SHA-256\nabc"
        self.assertEqual(clean_notes(text), "### Novo\n- item")
        self.assertEqual(clean_notes("*Lema.*\n\nSó um resumo."), "Só um resumo.")

    def test_aviso_nao_muda_de_lugar(self):
        """Clicar de novo alternava a faixa entre cima e baixo dos botões de marcar."""
        A, w = self._window()
        w.resize(1300, 900)
        w.show()
        seen = set()
        for tracks in (False, False, False, True, False, True, True, False):
            w.ws.say("recado", "positive", tracks=tracks)
            self.app.processEvents()
            self.app.processEvents()
            m = w.ws.message
            seen.add((tracks, m.mapTo(w, m.rect().topLeft()).y()))
        self.assertEqual(len(seen), 2, seen)                          # um lugar para cada assunto
        self.assertGreaterEqual(dict(seen)[False], w.ws.top_marks.mapTo(w, w.ws.top_marks.rect().topLeft()).y())
        self.assertGreater(dict(seen)[True], dict(seen)[False])
        w.hide()

    def test_recado_de_versao_nova_a_direita(self):
        from PySide6.QtCore import Qt
        A, w = self._window()
        w.settings.setValue("janela/versao_vista", "0.0.1")
        w._whats_new()
        self.assertIn("Atualizado para", w.ws.hint.text())
        self.assertTrue(w.ws.hint.alignment() & Qt.AlignRight)
        w.ws.hint.setText("outro recado")                              # os demais continuam à esquerda
        self.assertTrue(w.ws.hint.alignment() & Qt.AlignLeft)

    def test_novidades_na_ajuda(self):
        A, w = self._window()
        w.open_help("Novidades")
        self.assertEqual(w.help.current, "Novidades")
        self.assertIn(__version__, w.help.view.toPlainText())
        self.assertIn("releases", w.help.view.toPlainText())
        w.help.close()


if __name__ == "__main__":
    unittest.main()
