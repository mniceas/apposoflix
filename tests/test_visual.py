"""Cartões, barra de status, barra lateral das Configurações e janelas com o topo centralizado."""
import os
import tempfile
import unittest

from tests.harness import Bench
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class VisualTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        self.qapp = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = QSettings(str(Path(tmp.name) / "t.conf"), QSettings.IniFormat)

    def workspace(self, w, h):
        from apposoflix import app as A
        ws = A.Workspace(self.settings)
        self.addCleanup(ws.deleteLater)
        ws.resize(w, h)
        ws.show()
        self.qapp.processEvents()
        return ws

    def test_cartao_guarda_lugar_para_o_titulo(self):
        from PySide6.QtWidgets import QLabel, QVBoxLayout
        from apposoflix.cartao import Card
        c = Card("Faixas")
        self.addCleanup(c.deleteLater)
        label = QLabel("dentro")
        QVBoxLayout(c).addWidget(label)
        c.resize(200, 100)
        c.show()
        self.qapp.processEvents()
        top = label.y()
        self.assertGreater(top, c.fontMetrics().height(), "o conteúdo começa embaixo do título")
        self.assertEqual((c.title(), c.accessibleName()), ("Faixas", "Faixas"))
        c.setTitle("")
        self.qapp.processEvents()
        self.assertLess(label.y(), top, "sem título, o lugar dele é do conteúdo")

    def test_barra_de_status_embaixo_de_tudo(self):
        ws = self.workspace(1500, 900)
        ws.counts.setText("4 vídeos")
        ws.hint.setText("Um recado")
        ws.total.show()
        ws.ai_box.show()
        self.qapp.processEvents()
        bottom = ws.go.mapTo(ws, ws.go.rect().bottomLeft()).y()
        for w in (ws.counts, ws.hint, ws.total, ws.ai_box):
            self.assertGreater(w.mapTo(ws, w.rect().topLeft()).y(), bottom)
        self.assertLess(ws.counts.x(), ws.hint.x())
        self.assertLess(ws.hint.x(), ws.total.x())
        self.assertLess(ws.ai_box.y(), ws.counts.y(), "a tradução tem a linha dela, acima da barra")

    def test_andamento_nao_alarga_a_janela_estreita(self):
        ws = self.workspace(680, 640)
        ws.counts.setText("12 vídeos (12 selecionados) · 12 legendas marcadas · 12 legendas de arquivo")
        ws.hint.setText("Um recado bem comprido, desses que explicam o que fazer e quebram em mais de uma linha na janela estreita. " * 2)
        ws.ai_label.setText("Traduzindo S01E05 (3 de 12) · há 40 s · faltam uns 2 min · 4 na fila")
        ws.total.show()
        ws.ai_box.show()
        self.qapp.processEvents()
        self.assertLessEqual(ws.minimumSizeHint().width(), 680, "o andamento não alarga a janela")

    def test_configuracoes_com_a_lista_na_borda(self):
        from apposoflix.settings_ui import SettingsDialog
        d = SettingsDialog(None, self.settings)
        self.addCleanup(d.deleteLater)
        d.show()
        self.qapp.processEvents()
        self.assertEqual((d.nav.x(), d.nav.y(), d.nav.height()), (0, 0, d.height()))
        for name, title, _ in d.PAGES:
            d.go(name)
            self.assertEqual(d.page_title.text(), title)
            self.assertEqual(d.stack.currentIndex(), d.nav.currentRow())
        while not d.check_btn.isEnabled():
            self.qapp.processEvents()

    def test_janela_nao_passa_da_tela(self):
        from PySide6.QtWidgets import QDialog
        from apposoflix.dialogos import fit
        d = QDialog()
        self.addCleanup(d.deleteLater)
        fit(d, 5000, 5000)
        room = d.screen().availableGeometry()
        self.assertLess(d.width(), room.width())
        self.assertLess(d.height(), room.height())

    def test_transicao_entre_secoes(self):
        import time
        from unittest import mock
        from PySide6.QtWidgets import QLabel
        from apposoflix.cartao import Pages, _Fading
        p = Pages()
        self.addCleanup(p.deleteLater)
        for text in "abc":
            p.addWidget(QLabel(text))
        p.show()
        self.qapp.processEvents()
        with mock.patch.object(p, "style") as style:
            style.return_value.styleHint.return_value = 60
            p.setCurrentIndex(1)
            p.setCurrentIndex(2)               # clique rápido: a troca não espera a transição
            self.assertEqual(p.currentIndex(), 2)
            end = time.time() + 3
            while p.findChildren(_Fading) and time.time() < end:
                self.qapp.processEvents()
                self.qapp.sendPostedEvents(None, 52)          # DeferredDelete
            self.assertEqual(p.findChildren(_Fading), [], "a foto sai sozinha")
            style.return_value.styleHint.return_value = 0
            p.setCurrentIndex(0)
            self.assertEqual(p.findChildren(_Fading), [], "animação desligada no sistema: sem transição")


class SetinhaDarklyTest(unittest.TestCase):
    """O Darkly não desenha a seta dos botões que só abrem menu; e um sizeHint() próprio neles derrubava o app nesse estilo."""

    def test_abre_no_darkly(self):
        from PySide6.QtWidgets import QStyleFactory
        if "darkly" not in {k.lower() for k in QStyleFactory.keys()}:
            self.skipTest("sem o estilo Darkly aqui")
        from apposoflix import tema
        from tests.harness import Bench
        b = Bench(self)
        self.addCleanup(lambda: tema.apply_style(""))
        w = b.window()
        tema.apply_style("Darkly")
        for size in ((1440, 900), (900, 600), (1200, 760)) * 5:
            w.resize(*size)
            b.app.processEvents()
        self.assertGreaterEqual(w.help_btn.width(), w.help_btn.sizeHint().width() + 14, "a seta cabe")
        self.assertFalse(w.help_btn.grab().isNull())
        tema.apply_style("Fusion")
        b.app.processEvents()
        self.assertEqual(w.help_btn.minimumWidth(), 0, "nos outros estilos a seta é a deles")


class TextoInteiroTest(unittest.TestCase):
    def test_pergunta_nao_corta_o_texto(self):
        """Uma frase de umas 90 letras aparecia pela metade: a janela ficava com uma linha só."""
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtWidgets import QApplication, QLabel
        from apposoflix.dialogos import MessageBox
        app = QApplication.instance() or QApplication([])
        for size in (3, 45, 60, 75, 90, 110, 160, 600):
            text = ("palavra comprida e outra " * 30)[:size].strip() + "?"
            for info in ("", "explicação de baixo " * 12):
                box = MessageBox(MessageBox.Question, "ApposoFlix", text, MessageBox.Yes | MessageBox.No)
                box.setInformativeText(info)
                box.show()
                for _ in range(5):
                    app.processEvents()
                for name in ("qt_msgbox_label", "qt_msgbox_informativelabel"):
                    label = box.findChild(QLabel, name)
                    if label is None or not label.text():
                        continue
                    flags = Qt.TextWordWrap if label.wordWrap() else 0
                    need = label.fontMetrics().boundingRect(QRect(0, 0, label.width(), 9999), int(flags), label.text())
                    self.assertLessEqual(need.width(), label.width() + 2, (size, name))
                    self.assertLessEqual(need.height(), label.height() + 2, (size, name))
                box.close()
