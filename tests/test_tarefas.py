"""Enquanto a legenda é traduzida, a aba continua livre (e só a thread da janela mexe na janela)."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRT = "1\n00:00:01,000 --> 00:00:02,000\nHello there.\n"


class TarefasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        from apposoflix import app as A
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.plan import Track
        from apposoflix.probe import MediaInfo
        self.A = A
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.ws = ws = A.Workspace(QSettings(str(self.tmp / "t.conf"), QSettings.IniFormat))
        self.addCleanup(ws.deleteLater)
        self.folder = self.tmp / "Serie.Teste.S01.1080p.WEB"
        self.folder.mkdir()
        for n in (1, 2, 3):
            video = self.folder / f"Série S01E0{n}.mkv"
            video.touch()
            sub = self.tmp / f"en{n}.srt"
            sub.write_text(SRT)
            info = MediaInfo(path=video, duration=100.0, size=10, streams=[])
            ep = A.Episode(Pair(video, episode_key(video.name)), info, status="pronto",
                           ident=A.identify(video, episode_key(video.name)))
            ep.tracks = [Track("audio", stream=0, language="eng", default=True),
                         Track("subtitle", path=sub, language="eng")]
            ws.episodes.append(ep)
        ws._render_all()
        ws.table.selectRow(0)
        ws._refresh_busy()
        # tradução de mentira: anda quando o teste deixa
        self.turn = threading.Semaphore(0)
        self.addCleanup(self._finish)
        self.calls = []

        def fake(cues, lang, model, progress=None, should_stop=lambda: False, **_):
            self.calls.append(threading.get_ident())
            progress(0.5)
            while not self.turn.acquire(timeout=0.02):
                if should_stop():
                    raise RuntimeError("parado")
            return cues
        for p in (mock.patch("apposoflix.translate.translate_cues", fake),
                  mock.patch.object(A.QStandardPaths, "writableLocation", lambda *_: str(self.tmp / "cache")),
                  mock.patch.object(A.Workspace, "_translation_ready", lambda s: True),
                  mock.patch.object(A.Workspace, "_choose_quality", lambda *_: True),
                  mock.patch.object(A, "tmdb_client", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def _menu(self, row, choose):
        """Botão direito na faixa: devolve o que o menu mostra e clica em `choose`."""
        from PySide6.QtCore import QPoint
        seen = []

        class Menu(self.A.QMenu):
            def exec(self, *_):
                seen.extend(a.text() for a in self.actions() if a.text())
                next(a for a in self.actions() if a.text() == choose).trigger()
        with mock.patch.object(self.A, "QMenu", Menu):
            self.ws._track_menu(QPoint(5, self.ws.tracks.rowViewportPosition(row) + 5))
        return seen

    def test_botao_direito_remove_a_faixa(self):
        from apposoflix.plan import Track
        ws = self.ws
        for ep in ws.episodes:
            ep.tracks[1:] = [Track("audio", stream=1, language="jpn", orig_title="JP", origin=("audio", "jpn", False, False, 0)),
                             Track("subtitle", stream=2, language="pt-br", orig_title="BR",
                                   origin=("subtitle", "pt-br", False, False, 0))]
            ep.tracks[0].origin = ("audio", "eng", False, False, 0)
        ws.episodes[2].tracks[0].keep = False           # neste, o japonês é o único áudio
        ws._show_tracks()
        self._menu(2, "Remover esta legenda")
        first = ws.episodes[0].tracks
        self.assertEqual([t.keep for t in first], [True, True, False])
        self.assertTrue(ws.episodes[0].checked)
        self.assertIn("Manter esta legenda", self._menu(2, "Manter esta legenda"))
        self.assertTrue(first[2].keep)
        self._menu(1, "Remover este áudio de todos os vídeos da aba")
        self.assertEqual([ep.tracks[1].keep for ep in ws.episodes], [False, False, True])
        self.assertIn("único áudio", ws.hint.text())
        self._menu(2, "Remover esta legenda de todos os vídeos da aba")
        self.assertEqual([ep.tracks[2].keep for ep in ws.episodes], [False] * 3)

    def test_saida_organizada(self):
        ws = self.ws
        ws.resize(1300, 900)
        ws.show()
        self.addCleanup(ws.hide)
        self.assertFalse(ws.output_box.isAncestorOf(ws.replace) or ws.output_box.isAncestorOf(ws.trash_subs))
        self.assertTrue(ws.replace.isVisible() and ws.trash_subs.isVisible())
        ws.compress.setCurrentIndex(0)
        self.assertTrue(ws.encoder.isHidden())                  # "Comprimir com" só aparece para quem comprime
        ws.compress.setCurrentIndex(1)
        self.assertFalse(ws.encoder.isHidden())
        ws.tree.show_names(["Série muito comprida " * 8, "Season 01", "Série S01E01.mkv"])
        self.assertEqual(len(ws.tree.text().splitlines()), 3)
        self.assertIn("…", ws.tree.text().splitlines()[0])

    def test_botao_direito_remove_legenda_de_arquivo(self):
        ws = self.ws
        ws._show_tracks()
        self._menu(1, "Remover esta legenda")
        self.assertEqual([len(ep.tracks) for ep in ws.episodes], [1, 2, 2])

    def _finish(self):
        self.ws.stop_ai()
        self.ws.shutdown()

    def wait(self, ok, ms=5000):
        from PySide6.QtTest import QTest
        for _ in range(ms // 10):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def pt(self, ep):
        return [t for t in ep.tracks if t.language == "pt-br"]

    def test_avisos_chegam_na_thread_da_janela(self):
        seen = []
        original = self.ws._set_status
        self.ws._set_status = lambda *a, **k: (seen.append(threading.get_ident()), original(*a, **k))
        self.ws.translate([self.ws.episodes[0]])
        self.turn.release()
        self.wait(lambda: not self.ws.busy_ai())
        self.assertNotEqual(self.calls[0], threading.get_ident())      # a tradução roda fora da janela…
        self.assertEqual(set(seen), {threading.get_ident()})           # …e os avisos, dentro
        self.assertEqual(len(self.pt(self.ws.episodes[0])), 1)
        self.assertEqual(self.ws.episodes[0].status, "legenda traduzida")

    def test_aba_livre_durante_a_traducao(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        ws.translate([a])
        self.wait(lambda: "50%" in a.status)
        self.assertFalse(ws.busy())
        self.assertFalse(ws.ai_box.isHidden())
        self.assertTrue(ws.tracks_box.isEnabled() and ws.output_box.isEnabled() and ws.go.isEnabled())
        # mudar faixa de outro vídeo e digitar um nome no vídeo que está sendo traduzido
        ws.table.selectRow(1)
        ws._edit(b.tracks[1], forced=True)
        self.assertTrue(b.tracks[1].forced)
        ws.table.selectRow(0)
        title = ws.tracks.cellWidget(ws._first_track() + 1, self.A.T_TITLE)
        title.setText("Meu nome")
        # outra tarefa da mesma aba ao mesmo tempo
        ran = []

        class Short(self.A.Worker):
            finished = self.A.Signal()

            @self.A.guarded
            def work(self):
                ran.append(1)
                self.finished.emit()
        ws._spawn(Short())
        self.wait(lambda: ran and not ws.busy())
        self.assertTrue(ws.ai.running())
        with mock.patch.object(self.A.QApplication, "focusWidget", lambda: title):
            self.turn.release()
            self.wait(lambda: not ws.busy_ai())
        self.assertEqual(a.tracks[1].title, "Meu nome")                # o que estava sendo digitado não se perde
        self.assertTrue(ws.ai_box.isHidden())

    def test_segunda_traducao_espera_a_vez(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        ws.translate([a])
        self.wait(lambda: self.calls)
        ws.translate([a, b])                     # a já está em andamento: só b entra na fila
        self.assertEqual([[j[0] for j in jobs] for jobs, _ in ws.ai_queue], [[b]])
        self.assertEqual(ws.ai_pending(), [a, b])
        self.turn.release(2)
        self.wait(lambda: not ws.busy_ai())
        self.assertEqual([len(self.pt(e)) for e in (a, b, c)], [1, 1, 0])

    def test_parar_limpa_a_fila_e_os_avisos(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        ws.translate([a, b])
        self.wait(lambda: "50%" in a.status)
        ws.translate([c])
        ws.stop_ai()
        self.wait(lambda: not ws.busy_ai())
        self.assertEqual([e.status for e in (a, b, c)], ["pronto"] * 3)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(ws.ai_box.isHidden())

    def test_tirar_da_lista_o_que_esta_traduzindo(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        ws.translate([a, b])
        self.wait(lambda: self.calls)
        ws.remove_episodes([a])
        self.wait(lambda: len(self.calls) == 2)          # pula o que saiu e segue no próximo
        self.turn.release()
        self.wait(lambda: not ws.busy_ai())
        self.assertEqual(ws.episodes, [b, c])
        self.assertEqual([len(self.pt(e)) for e in (a, b)], [0, 1])
        ws.translate([b])
        self.wait(lambda: len(self.calls) == 3)
        ws.clear()
        self.wait(lambda: not ws.busy_ai())
        self.assertEqual(ws.episodes, [])

    def test_processar_deixa_de_fora_quem_espera_traducao(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        for e in (a, b):
            ws._mark(e)
        ws.translate([a])
        self.wait(lambda: self.calls)
        from apposoflix.plan import Plan
        started, asked = [], []
        ws._spawn = lambda worker, *_a, **_k: started.append(worker)
        with mock.patch.object(self.A.QMessageBox, "question",
                               lambda *x: (asked.append(x[2]), self.A.QMessageBox.Yes)[1]), \
                mock.patch.object(self.A, "space_problems", lambda *_: []), \
                mock.patch.object(self.A, "build", lambda info, tracks, opt, key, output, original, chapters: Plan(info, output, output, [])):
            ws.start()
        self.assertIn("1 vídeo marcado ainda espera a tradução", asked[0])
        self.assertIn("só o outro?", asked[0])
        self.assertEqual([ep for ep, _ in started[0].jobs], [b])
        self.assertTrue(a.checked)

    def test_textos_e_lugares(self):
        ws = self.ws
        self.assertEqual(self.A.EP_HEADERS[-1], "Status")
        self.assertTrue(ws.tracks_box.isAncestorOf(ws.mark_subs))
        self.assertFalse(ws.tracks_box.isAncestorOf(ws.mark_videos))
        self.assertEqual(ws.mark_videos.text(), "Marcar todos os arquivos")
        self.assertEqual(ws.counts.text(), "3 vídeos (0 selecionados) · 3 legendas marcadas · 3 legendas de arquivo")
        ws._toggle_videos()
        self.assertIn("(3 selecionados)", ws.counts.text())
        self.assertEqual(ws.t_source.full, "Série S01E01.mkv")

    def test_pasta_completa_do_jellyfin_junto_do_video(self):
        ws = self.ws
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library_here"))
        ident = ws.episodes[0].ident
        self.assertEqual(ws.planned_output(ws.episodes[1]),
                         self.folder / ident.folder() / "Season 01" / f"{ident.title} S01E02.mkv")
        self.assertIn("Season 01", ws.tree.text())
        ws.out_mode.setCurrentIndex(0)
        self.assertEqual(ws.tree.text(), "")

    def test_cabecalho_do_nome_da_faixa_nunca_e_cortado(self):
        from PySide6.QtTest import QTest
        ws = self.ws
        for width in (1440, 1000):
            ws.resize(width, 900)
            ws.show()
            QTest.qWait(80)
            th = ws.tracks.horizontalHeader()
            self.assertGreaterEqual(th.sectionSize(self.A.T_TITLE), th.sectionSizeHint(self.A.T_TITLE))

    def test_marcar_uma_faixa_nao_volta_a_rolagem(self):
        """Relato do usuário: com 30 legendas, marcar uma lá embaixo fazia a lista de faixas voltar ao começo."""
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QCheckBox
        ws = self.ws
        ep = ws.current
        from apposoflix.plan import Track
        ep.tracks += [Track("subtitle", stream=10 + i, language="swe", codec="subrip", keep=False) for i in range(30)]
        ws.resize(1200, 700)
        ws.show()
        ws._show_tracks()
        QTest.qWait(50)
        bar = ws.tracks.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        ws.tracks.setCurrentCell(0, self.A.T_KIND)          # a linha escolhida é a de cima
        bar.setValue(bar.maximum())
        before = bar.value()
        self.assertGreater(before, 0)
        row = len(ep.tracks) - 2
        ws.tracks.cellWidget(ws._first_track() + row, self.A.T_KEEP).findChild(QCheckBox).setChecked(True)      # centered(): a caixa fica dentro
        QTest.qWait(50)
        self.assertTrue(ep.tracks[row].keep)
        self.assertEqual(bar.value(), before)

    def test_nome_editado_aparece_como_personalizado_so_neste_video(self):
        from PySide6.QtTest import QTest
        ws, (a, b, c) = self.ws, self.ws.episodes
        box = ws.name_mode
        box.setCurrentIndex(box.findData("{jellyfin}"))
        options = box.count()
        ws.t_name.selectAll()
        QTest.keyClicks(ws.t_name, "Outro nome")
        self.assertIn("Personalizado neste", box.currentText())     # já enquanto digita
        ws.t_name.editingFinished.emit()
        self.assertEqual(a.custom_name, "Outro nome")
        self.assertEqual(ws.options().name_template, "{jellyfin}")      # a opção da aba não mudou
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library_here"))
        self.assertEqual(ws.planned_output(a).name, "Outro nome.mkv")   # mudar onde salvar não perde o nome
        ws.table.selectRow(1)                                           # outro vídeo: segue a opção da aba
        self.assertIn("Padrão do Jellyfin", box.currentText())
        self.assertEqual(box.count(), options)
        self.assertTrue(ws.planned_output(b).stem.endswith("S01E02"))
        ws.table.selectRow(0)
        self.assertIn("Personalizado neste", box.currentText())
        box.setCurrentIndex(box.findData("{name}"))                     # escolheu outra opção: volta ao automático
        self.assertEqual((a.custom_name, box.count()), ("", options))
        self.assertEqual(ws.t_name.text(), ws.planned_output(a).stem)

    def test_pasta_editada_tambem(self):
        ws, (a, b, c) = self.ws, self.ws.episodes
        ws.t_dir.setText(str(self.tmp / "x"))
        ws.t_dir.editingFinished.emit()
        self.assertIn("Personalizada neste", ws.out_mode.currentText())
        self.assertEqual(ws.options().output_mode, "same")
        ws.save_settings()
        self.assertEqual(ws.settings.value("saida/out_mode"), "same")
        ws._reset_target()
        self.assertEqual((a.custom_dir, ws.out_mode.currentIndex()), ("", 0))

    def test_desmarcar_todos_os_audios_e_voltar(self):
        from apposoflix.plan import Track
        ws, a = self.ws, self.ws.episodes[0]
        a.tracks.insert(1, Track("audio", stream=1, language="por"))     # o padrão é o inglês
        ws._show_tracks()
        self.assertEqual(ws.mark_audios.text(), "Desmarcar todos os áudios")
        ws.mark_audios.click()
        self.assertEqual([t.keep for t in a.tracks], [False, False, True])     # a legenda não muda
        self.assertEqual(ws.mark_audios.text(), "Marcar todos os áudios")
        self.assertIn("Nenhum áudio", ws.hint.text())
        ws._edit(a.tracks[1], keep=True)
        self.assertEqual(ws.hint.text(), "")
        ws._edit(a.tracks[1], keep=False)
        ws.mark_audios.click()
        self.assertEqual([(t.keep, t.default) for t in a.tracks[:2]], [(True, True), (True, False)])
        self.assertEqual(ws.hint.text(), "")


if __name__ == "__main__":
    unittest.main()
