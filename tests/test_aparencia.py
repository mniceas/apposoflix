"""Aparência na janela de verdade: abrir o app com estilo, cor de destaque e modo de cor escolhidos, e trocar pelas Configurações."""
import unittest

from tests.harness import Bench, video


class AparenciaJanelaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        from apposoflix import tema
        self.tema = tema
        self.addCleanup(lambda: (tema._unforce(), tema.apply_style("")))

    def settings(self):
        from PySide6.QtCore import QSettings
        return QSettings(self.b.A.APP, self.b.A.APP)

    def test_abre_com_tudo_escolhido(self):
        """Defeito achado: com estilo/destaque escolhidos, as cores eram aplicadas antes de existirem as abas (erro ao abrir)."""
        s = self.settings()
        s.setValue("aparencia/estilo", "Windows")
        s.setValue("aparencia/destaque", "#9b59b6")
        s.setValue("aparencia/modo", "escuro")
        s.sync()
        w = self.b.window()
        from PySide6.QtGui import QPalette
        self.assertEqual(self.b.app.style().name().lower(), "windows")
        self.assertEqual(self.b.app.palette().color(QPalette.Highlight).name(), "#9b59b6")
        video(self.b.root / "Mirante" / "Season 01" / "Mirante S01E01.mkv")
        w.ws.add_paths([str(self.b.root / "Mirante")])
        self.b.idle(w.ws)
        self.assertEqual(len(w.ws.episodes), 1)

    def test_volta_ao_sistema_pelas_configuracoes(self):
        s = self.settings()
        s.setValue("aparencia/destaque", "#27ae60")
        s.sync()
        w = self.b.window()
        self.assertTrue(self.tema.forced())
        s.setValue("aparencia/destaque", "")
        w.apply_appearance()
        self.assertEqual(self.tema.forced(), "")


    def test_escolher_um_esquema_na_galeria(self):
        from apposoflix.settings_ui import SettingsDialog
        w = self.b.window()
        s = self.settings()
        d = SettingsDialog(w, s, "aparencia")
        self.addCleanup(d.close)
        d.applied.connect(w.apply_appearance)
        d.show()
        g = d.scheme_box
        self.assertEqual(g.currentData(), "")
        self.assertFalse(g.item(0).icon().isNull(), "miniaturas desenhadas ao aparecer")
        g.setCurrentRow([k for k, *_ in self.tema.SCHEMES].index("dracula"))
        self.assertIn("Alucard", d.scheme_note.text())
        d.look.setCurrentIndex(d.look.findData("escuro"))
        d.apply()
        self.assertEqual(self.tema.forced(), "DraculaEscuro")
        self.assertEqual(SettingsDialog(w, s, "aparencia").scheme_box.currentData(), "dracula")
        s.setValue("aparencia/esquema", "não existe mais")
        from apposoflix import config
        self.assertEqual(config.color_scheme(s), "")

    def test_ver_o_tema_antes_de_aplicar(self):
        """Clicar na miniatura já pinta o app; Cancelar volta, OK grava, e a conferência de cada minuto não desfaz a prévia."""
        from PySide6.QtTest import QTest
        w, s, seen = self.b.window(), self.settings(), []

        def pick(accept):
            def go(d):
                keys = [k for k, *_ in self.tema.SCHEMES]
                d.look.setCurrentIndex(d.look.findData("escuro"))
                d.scheme_box.setCurrentRow(keys.index("nord"))
                d.scheme_box.setCurrentRow(keys.index("dracula"))
                QTest.qWait(150)
                w.apply_appearance()                                  # a do relógio
                seen.append((self.tema.forced(), str(s.value("aparencia/esquema", "") or "")))
                d.save() if accept else d.reject()
            return go
        start = self.tema.forced()
        self.b.answer(pick(False))
        w.open_settings("aparencia")
        self.assertEqual(seen, [("DraculaEscuro", "")], "aparece sem gravar")
        self.assertEqual(self.tema.forced(), start, "Cancelar desfaz")
        self.b.answer(pick(True))
        w.open_settings("aparencia")
        self.assertEqual(self.tema.forced(), "DraculaEscuro")
        self.assertEqual(s.value("aparencia/esquema"), "dracula")

    def test_configuracoes_em_janela_estreita(self):
        """Nada cortado: a lista de seções vira só ícones e as miniaturas e bolinhas passam para a linha de baixo."""
        from apposoflix.settings_ui import SettingsDialog
        d = SettingsDialog(self.b.window(), self.settings(), "aparencia")
        self.addCleanup(d.close)
        d.show()
        for width in (940, 860, 859, 700):
            d.resize(width, 480)
            for i, (name, title, _) in enumerate(d.PAGES):
                d.go(name)
                self.b.app.processEvents()
                self.b.app.processEvents()
                self.assertEqual(d.stack.widget(i).horizontalScrollBar().maximum(), 0, (width, name))
                self.assertEqual(d.nav.item(i).text() or d.nav.item(i).toolTip(), title)
            d.go("aparencia")
            self.b.app.processEvents()
            g = d.scheme_box
            last = g.visualItemRect(g.item(g.count() - 1))
            self.assertTrue(g.viewport().rect().contains(last), (width, last, g.size()))
        self.assertEqual(d.nav.width(), d.NAV_SLIM)

    def test_idioma_acompanha_o_tamanho_da_janela(self):
        w = self.b.window()
        video(self.b.root / "Mirante" / "Mirante S01E01.mkv")
        w.ws.add_paths([str(self.b.root / "Mirante")])
        self.b.idle(w.ws)
        w.ws.table.selectRow(0)
        for size in ((1440, 900), (1150, 700), (1440, 900)):
            w.resize(*size)
            self.b.idle(w.ws)
            combo = w.ws.tracks.cellWidget(1, 4)
            self.assertEqual(combo.minimumContentsLength(), w.ws._lang_chars(), size)


class TelaVaziaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)

    def test_aparece_vazia_e_some_com_videos(self):
        from PySide6.QtCore import Qt
        w = self.b.window()
        ws = w.ws
        self.assertTrue(ws.empty.isVisible())
        self.assertEqual(ws.empty.title.text(), "Comece por uma pasta")
        self.assertEqual(ws.empty.contextMenuPolicy(), Qt.NoContextMenu, "botão direito continua indo para a lista")
        self.assertFalse(ws.empty.acceptDrops(), "arrastar continua indo para a janela")
        (self.b.root / "nada").mkdir()
        ws.add_paths([str(self.b.root / "nada")])
        self.b.idle(ws)
        self.assertEqual(ws.empty.title.text(), "Nenhum vídeo encontrado")
        ws.clear()
        video(self.b.root / "Mirante" / "Season 01" / "Mirante S01E01.mkv")
        ws.add_paths([str(self.b.root / "Mirante")])
        self.b.idle(ws)
        self.assertFalse(ws.empty.isVisible())
        ws.clear()
        self.b.idle(ws)
        self.assertTrue(ws.empty.isVisible(), "Limpar: volta a tela vazia")


class RecadoTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)

    def test_faixa_no_lugar_da_janela(self):
        w = self.b.window()
        ws = w.ws
        video(self.b.root / "Mirante" / "Season 01" / "Mirante S01E01.mkv")
        ws.add_paths([str(self.b.root / "Mirante")])
        self.b.idle(ws)
        for ep in ws.episodes:
            ep.checked = False
        n = len(self.b.dialogs)
        ws.start()
        self.b.idle(ws)
        self.assertEqual(len(self.b.dialogs), n, "nenhuma janela abriu")
        self.assertTrue(ws.message.isVisible())
        self.assertIn("Nenhum vídeo marcado", ws.message.text.text())
        self.assertTrue(ws.message.timer.isActive(), "informação some sozinha")

    def test_aviso_com_acao_fica_e_a_acao_fecha(self):
        ws = self.b.window().ws
        got = []
        ws.say("Falta a pasta da biblioteca.", "warning", [("Abrir Pastas", lambda: got.append(1))])
        self.assertFalse(ws.message.timer.isActive(), "aviso com ação fica até a pessoa resolver")
        from PySide6.QtWidgets import QPushButton
        b = next(x for x in ws.message.findChildren(QPushButton) if x.text() == "Abrir Pastas")
        b.click()
        self.assertEqual(got, [1])
        self.assertFalse(ws.message.isVisible())
        ws.say("Outro recado, sem ação.", "error")
        self.assertEqual([x.text() for x in ws.message.findChildren(QPushButton) if not x.isHidden()], [],
                         "o botão do recado anterior não pode sobrar")

    def test_cor_do_tipo_acompanha_o_tema(self):
        from apposoflix import tema
        ws = self.b.window().ws
        ws.say("x", "error")
        self.assertIn(tema.current().raw["negative"].name(), ws.message.styleSheet())
        ws.say("x", "positive")
        self.assertIn(tema.current().raw["positive"].name(), ws.message.styleSheet())
        self.assertEqual(ws.message.text.textFormat(), __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.PlainText,
                         "nome de arquivo com < > não vira HTML")


class JanelaCentralizadaTest(unittest.TestCase):
    def _shown(self, make):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        seen = {}
        def look():
            box = QApplication.activeModalWidget()
            g = box.layout()
            seen["cols"] = {g.getItemPosition(i)[1] for i in range(g.count())}
            seen["native"] = not box.testOption(box.Option.DontUseNativeDialog)
            seen["center"] = box.findChild(__import__("PySide6.QtWidgets", fromlist=["x"]).QDialogButtonBox).centerButtons()
            box.reject()
        QTimer.singleShot(50, look)
        result = make()
        return seen, result

    def test_tudo_numa_coluna_e_sem_janela_do_kde(self):
        from apposoflix.dialogos import MessageBox
        seen, result = self._shown(lambda: MessageBox.question(None, "x", "Apagar?"))
        self.assertEqual(seen, {"cols": {0}, "native": False, "center": True})
        self.assertEqual(result, MessageBox.No, "Esc numa pergunta Sim/Não é Não, como na QMessageBox")

    def test_o_app_usa_a_centralizada(self):
        from apposoflix import app, dialogos, report, settings_ui, update_ui
        for module in (app, report, settings_ui, update_ui):
            self.assertIs(module.QMessageBox, dialogos.MessageBox, module.__name__)

if __name__ == "__main__":
    unittest.main()
