"""Extras opcionais (extras.py): baixar o modelo com SHA-256 conferido, ver o tamanho e remover. Servidor local de mentira."""
import hashlib
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import extras  # noqa: E402


FILES = {"/modelo.bin": b"m" * 5000}


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        body = FILES.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def pkg(base, path, good=True):
    body = FILES[path]
    return extras.Package(base + path, hashlib.sha256(body).hexdigest() if good else "0" * 64, len(body))


class ExtrasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)
        b = self.base
        fake = {"w": extras.Extra("w", "Modelo", "teste", (pkg(b, "/modelo.bin"),), "whisper", file="ggml-teste.bin"),
                "ruim": extras.Extra("ruim", "Ruim", "teste", (pkg(b, "/modelo.bin", good=False),), "whisper",
                                     file="ggml-ruim.bin")}
        patch = mock.patch.dict(extras.EXTRAS, fake, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        import apposoflix.transcribe as T
        patch = mock.patch.object(T, "find_model", self._find_model)
        patch.start()
        self.addCleanup(patch.stop)

    def _find_model(self, name="x"):
        p = self.data / "apposoflix" / "modelos" / name
        return p if p.is_file() else None

    def test_soma_errada_nao_instala(self):
        with self.assertRaises(extras.ExtraError):
            extras.install("ruim")
        self.assertIsNone(extras.installed("ruim"))
        self.assertEqual(list((self.data / "apposoflix" / "modelos").glob("*")), [])

    def test_modelo_do_whisper(self):
        extras.install("w")
        self.assertEqual(extras.installed("w").read_bytes(), FILES["/modelo.bin"])
        self.assertTrue(extras.removable("w"))
        self.assertEqual(extras.used("w"), 5000)
        extras.remove("w")
        self.assertIsNone(extras.installed("w"))

    def test_parar_no_meio(self):
        with self.assertRaises(extras.ExtraError):
            extras.install("w", should_stop=lambda: True)
        self.assertIsNone(extras.installed("w"))

    def test_o_que_o_app_nao_baixou_nao_se_remove(self):
        other = self.data / "outro" / "ggml-teste.bin"
        other.parent.mkdir()
        other.write_bytes(FILES["/modelo.bin"])
        import apposoflix.transcribe as T
        with mock.patch.object(T, "find_model", lambda name="x": other):
            self.assertFalse(extras.removable("w"))
            with self.assertRaises(extras.ExtraError):
                extras.remove("w")
        self.assertTrue(other.exists())


class ExtrasNaJanelaTest(unittest.TestCase):
    def test_configuracoes_mostram_e_removem(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from apposoflix import settings_ui as U
        with tempfile.TemporaryDirectory() as tmp:
            s = QSettings(str(Path(tmp) / "t.conf"), QSettings.IniFormat)
            d = U.SettingsDialog(None, s)
            d.go("traducao")
            keys = [d.extra_table.item(r, 0).data(0x0100) for r in range(d.extra_table.rowCount())]
            self.assertEqual(keys, list(extras.EXTRAS))
            row = keys.index("whisper")
            d.extra_table.selectRow(row)
            app.processEvents()
            with mock.patch.object(extras, "installed", lambda k: Path(tmp)), \
                    mock.patch.object(extras, "removable", lambda k: True), mock.patch.object(extras, "used", lambda k: 10):
                d._show_extras()
                self.assertTrue(d.extra_remove.isVisibleTo(d))       # sempre dá para remover o que o app instalou
                self.assertFalse(d.extra_install.isVisibleTo(d))
            d._show_extras()
            self.assertTrue(d.extra_install.isVisibleTo(d), "não instalado (nos testes): botão de instalar")
            d.reject()


if __name__ == "__main__":
    unittest.main()
