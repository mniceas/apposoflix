"""Telas de todos os tamanhos (relatório da 0.6.3: notebook 1366×768 a 125%, uns 1093×570 livres). A aba se reorganiza
para caber SEM barra de rolagem nos painéis (só as listas de vídeos e faixas rolam, quando há muitos itens), sem botão
fora da janela ou por cima de outro, e volta ao arranjo completo quando a janela cresce."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from apposoflix.i18n import tr

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Área da ABA (sem a barra de ferramentas e as abas) em telas comuns
SIZES = {"Full HD": (1910, 960), "1366×768": (1360, 640), "notebook a 125%": (1090, 500), "1280×720 a 125%": (1020, 465),
         "meia tela de 1366": (680, 640)}


class Base(unittest.TestCase):
    def open(self, compact: bool = False):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix import app as A
        self.qapp = QApplication.instance() or QApplication([])
        old = os.environ.get("APPOSOFLIX_COMPACT")
        os.environ["APPOSOFLIX_COMPACT"] = "1" if compact else "0"
        self.addCleanup(lambda: os.environ.pop("APPOSOFLIX_COMPACT") if old is None
                        else os.environ.__setitem__("APPOSOFLIX_COMPACT", old))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = A.Workspace(QSettings(str(Path(tmp.name) / "t.conf"), QSettings.IniFormat))
        self.addCleanup(ws.deleteLater)
        ws.fix_bar.show_state("O vídeo está pronto. Clique em “Reprocessar”.",
                              [("O nome do arquivo não diz a temporada: usei a 1.", [("Mudar a temporada…", "edit", lambda: None)], None),
                               ("Sincronia que não deu para confirmar: S01E01–E04",
                                [("Comparar com a transcrição", "mic", lambda: None), ("Já conferi: está certa", "ok", lambda: None)], None)],
                              "Vai ficar em: FILMES/Kazemori (2016) [tmdbid-1]/Kazemori (2016).mkv. O original vai para a lixeira.")
        ws.show()
        return A, ws

    def size(self, ws, w, h):
        ws.resize(w, h)
        for _ in range(15):
            self.qapp.processEvents()
            time.sleep(0.005)


class TodosOsTamanhosTest(Base):
    def test_cabe_com_aviso_das_faixas_e_tarefa_em_andamento(self):
        """O pior caso: painel da verificação, aviso do vídeo 2, tradução e sincronia ao mesmo tempo."""
        def busy(ws):
            ws.say("“Kazemori.S01E01.1080p.WEB-DL.DUAL.mkv” entrou nas faixas como vídeo 2. A imagem continua a do vídeo 1: para trocar, "
                   "marque o vídeo 2 na lista de faixas.", "info", [("Usar a imagem do vídeo 2", lambda: None)], tracks=True)
            ws.counts.setText("12 vídeos (12 selecionados) · 12 legendas marcadas · 12 legendas de arquivo")
            ws.doing.setText("Transcrevendo as falas para conferir a sincronia · Kazemori da Montanha S01E01 · 1 de 12 faixas · faltam cerca de 2 min")
            ws.ai_label.setText("Traduzindo S01E05 (3 de 12) · há 40 s · faltam uns 2 min · 4 na fila")
            for w in (ws.doing, ws.total, ws.ai_box, ws.cancel):
                w.show()
            ws._save_height()
        self.check(busy)

    def test_aviso_em_janela_baixa_fica_numa_linha(self):
        A, ws = self.open()
        ws.fix_bar.hide()
        self.size(ws, *SIZES["notebook a 125%"])
        alone = ws.minimumSizeHint().height()
        text = "Um aviso comprido, que na janela grande quebraria em duas ou três linhas. " * 4
        ws.say(text, "warning", tracks=True)
        self.size(ws, *SIZES["notebook a 125%"])
        self.assertTrue(ws.top_marks.isHidden())
        self.assertLessEqual(ws.minimumSizeHint().height(), alone + 5, "o aviso não aumenta a janela")
        self.assertTrue(ws.message.text.text().endswith("…"))
        self.assertEqual(ws.message.text.toolTip(), text.strip())
        ws.say(text, "error", tracks=True)
        self.assertEqual(ws.message.text.text(), text.strip(), "erro aparece inteiro")
        ws.message.hide()
        self.assertFalse(ws.top_marks.isHidden(), "fechou o aviso: os botões voltam")
        ws.say(text, "warning", tracks=True)
        self.size(ws, *SIZES["Full HD"])
        self.assertEqual(ws.message.text.text(), text.strip())
        self.assertFalse(ws.top_marks.isHidden())

    def test_cabe_sem_rolar_e_sem_sobrepor(self):
        self.check()

    def check(self, prepare=None):
        from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QScrollBar
        A, ws = self.open()
        if prepare:
            prepare(ws)
        for name, (w, h) in SIZES.items():
            with self.subTest(name):
                self.size(ws, w, h)
                need = ws.minimumSizeHint()
                self.assertLessEqual(need.width(), w, "largura mínima")
                self.assertLessEqual(need.height(), h, "altura mínima")
                bars = [b for b in ws.findChildren(QScrollBar) if b.isVisible() and not _in_list(b, QAbstractItemView)]
                self.assertEqual(bars, [], "nenhum painel rola (só as listas)")
                buttons = [b for b in ws.findChildren(QAbstractButton) if b.isVisible() and b.window() is ws
                           and not _in_list(b, QAbstractItemView)]
                rects = [(b, b.rect().translated(b.mapTo(ws, b.rect().topLeft()))) for b in buttons]
                for b, r in rects:
                    self.assertTrue(ws.rect().contains(r), f"“{b.text() or b.toolTip()[:30]}” fora da janela")
                for i, (a, ra) in enumerate(rects):
                    for b, rb in rects[i + 1:]:
                        self.assertFalse(ra.intersects(rb), f"“{a.text()}” por cima de “{b.text()}”")

    def test_janela_pequena_se_reorganiza_e_volta(self):
        A, ws = self.open()
        self.size(ws, *SIZES["Full HD"])
        self.assertFalse(ws.output_box.isHidden())
        self.assertFalse(ws.info.isHidden())
        self.assertTrue(ws.out_summary.isHidden())
        self.assertFalse(ws.fix_bar.detail.isHidden())
        self.size(ws, *SIZES["notebook a 125%"])
        self.assertTrue(ws.output_box.isHidden(), "a saída vira uma linha de resumo")
        self.assertFalse(ws.out_summary.isHidden())
        self.assertIn(tr("<b>Saída:</b> ").strip(), ws.out_summary_text.text())
        self.assertTrue(ws.info.isHidden(), "a coluna de informações fecha sozinha")
        self.assertTrue(ws.fix_bar.more.isVisible(), "o painel da verificação vira uma linha com “Ver o que falta”")
        self.assertIn("(2)", ws.fix_bar.more.text())
        self.assertEqual(ws.mark_subs.text(), tr("Desmarcar todas as legendas"))     # o texto continua (na dica)
        self.assertIn(tr("Desmarcar todas as legendas"), ws.mark_subs.toolTip())
        self.size(ws, *SIZES["Full HD"])
        self.assertFalse(ws.output_box.isHidden())
        self.assertFalse(ws.info.isHidden(), "fechou sozinha: abre sozinha")
        self.assertFalse(ws.fix_bar.detail.isHidden())
        self.assertIs(ws.after_box.parent(), ws, "as opções de lixeira voltam para perto do botão")

    def test_informacoes_fechadas_pela_pessoa_ficam_fechadas(self):
        A, ws = self.open()
        self.size(ws, *SIZES["Full HD"])
        ws.show_info(False)
        self.size(ws, *SIZES["notebook a 125%"])
        self.size(ws, *SIZES["Full HD"])
        self.assertTrue(ws.info.isHidden())

    def test_alterar_abre_as_opcoes_de_saida(self):
        A, ws = self.open()
        self.size(ws, *SIZES["notebook a 125%"])
        ws.open_output_dialog()
        self.qapp.processEvents()
        d = ws.output_dialog
        self.assertTrue(d.isVisible())
        self.assertTrue(d.isAncestorOf(ws.out_mode))
        self.assertTrue(d.isAncestorOf(ws.replace), "lixeira junto das opções de saída")
        ws.replace.setChecked(True)
        self.assertIn(tr("original vai para a lixeira"), ws.out_summary_text.text())
        d.close()
        self.size(ws, *SIZES["Full HD"])
        self.assertTrue(ws.output_box.isAncestorOf(ws.out_mode), "as opções voltam para o painel")

    def test_ver_o_que_falta(self):
        A, ws = self.open()
        self.size(ws, *SIZES["notebook a 125%"])
        calls = []
        ws.fix_bar.show_state("Título", [("Falta algo", [("Resolver", "ok", lambda: calls.append(1))], None)], "")
        ws.fix_bar.more.click()
        self.qapp.processEvents()
        self.assertTrue(ws.fix_bar.pop.isVisible())
        button = next(b for b in ws.fix_bar.detail.findChildren(A.QPushButton) if b.text() == "Resolver")
        button.click()
        self.assertEqual(calls, [1])
        self.assertFalse(ws.fix_bar.pop.isVisible(), "o quadro fecha ao resolver")


class TelaPequenaAoAbrirTest(Base):
    def test_janela_solta_nao_passa_da_tela(self):
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication
        from tests.harness import Bench
        w = Bench(self).window()
        w.hide()
        w.screen = lambda: mock.Mock(availableGeometry=lambda: QRect(0, 0, 1024, 576))
        w.resize(1024, 700)
        w.show()
        for _ in range(20):
            QApplication.instance().processEvents()
            time.sleep(0.005)
        self.assertLessEqual(w.height(), 576)
        self.assertLessEqual(w.width(), 1024)

    def test_informacoes_comecam_fechadas(self):
        A, ws = self.open(compact=True)
        self.assertTrue(ws.info.isHidden())


def _in_list(w, kind) -> bool:
    p = w.parent()
    while p is not None:
        if isinstance(p, kind):
            return True
        p = p.parent()
    return False


if __name__ == "__main__":
    unittest.main()
