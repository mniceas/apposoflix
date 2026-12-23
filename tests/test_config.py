"""Configurações: idiomas, pastas, padrões, contas, modelos e atalhos."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import config, naming  # noqa: E402
from apposoflix.plan import Track, prefer_audio  # noqa: E402
from apposoflix.shelves import Shelf  # noqa: E402


class ConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        from apposoflix import app as A, settings_ui as U
        self.A, self.U = A, U
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.s = QSettings(str(self.tmp / "t.conf"), QSettings.IniFormat)
        self.addCleanup(naming.set_preferred, ["pt-br", "eng"])
        self.models = {"translategemma:4b": 3_300_000_000, "outro:7b": 4_000_000_000}
        p = mock.patch("apposoflix.translate.model_sizes", lambda *_: self.models)
        p.start()
        self.addCleanup(p.stop)

    def wait(self, ok, ms=8000):
        from PySide6.QtTest import QTest
        for _ in range(ms // 10):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def dialog(self, page="status"):
        d = self.U.SettingsDialog(None, self.s, page)
        self.addCleanup(d.deleteLater)
        self.wait(d.check_btn.isEnabled)
        return d

    def window(self):
        with mock.patch.object(self.A, "QSettings", lambda *_: self.s):
            w = self.A.MainWindow()
        self.addCleanup(w.deleteLater)
        return w

    # ------------------------------------------------ idiomas

    def test_idiomas_de_fabrica_e_da_versao_antiga(self):
        self.assertEqual(config.subtitle_languages(self.s), ["pt-br", "eng"])
        self.assertEqual(config.metadata_language(self.s), "pt-BR")          # o do app
        self.s.setValue("opensubtitles/idiomas", "pt-br, eng, spa")          # até a 0.5 ficava aqui
        self.assertEqual(config.subtitle_languages(self.s), ["pt-br", "eng", "spa"])

    def test_principal_em_espanhol_vale_no_app(self):
        naming.set_preferred(["spa", "eng"])
        subs = [Track("subtitle", stream=1, language="por"), Track("subtitle", stream=2, language="spa")]
        ep = mock.Mock(tracks=subs)
        self.assertEqual(self.A.Workspace._what_is_missing(ep), "já tem legenda em espanhol")
        ep.tracks = subs[:1]
        self.assertEqual(self.A.Workspace._what_is_missing(ep), "sem legenda em espanhol")
        naming.set_preferred(["pt-br"])
        self.assertEqual(self.A.Workspace._what_is_missing(ep), "já tem legenda em português")

    def test_audio_preferido(self):
        tracks = [Track("audio", stream=0, language="eng", default=True), Track("audio", stream=1, language="por")]
        self.assertFalse(prefer_audio(tracks, ""))
        self.assertFalse(prefer_audio(tracks, "jpn"))                        # não tem: fica como estava
        self.assertTrue(tracks[0].default)
        self.assertTrue(prefer_audio(tracks, "pt-br"))
        self.assertEqual([t.default for t in tracks], [False, True])

    # ------------------------------------------------ janela

    def test_grava_e_reabre(self):
        d = self.dialog("idiomas")
        d.langs.add.setCurrentIndex(d.langs.add.findData("spa"))
        d.langs._added(d.langs.add.currentIndex())
        d.langs._move(-1)
        d.langs._move(-1)
        self.assertEqual(d.langs.languages(), ["spa", "pt-br", "eng"])
        self.assertIn("principal", d.langs.list.item(0).text())
        d.meta.setCurrentIndex(d.meta.findData("en-US"))
        d.audio.setCurrentIndex(d.audio.findData("jpn"))
        d.shelves.add_all([Shelf(Path("/j/Séries"), "serie")])
        d.folders["legendas"].edit.setText("/j/leg")
        d.keys["traduzir"].setKeySequence("Ctrl+Alt+T")
        d.keys["buscar_legendas"].clear()
        d.save()
        self.assertEqual(config.subtitle_languages(self.s), ["spa", "pt-br", "eng"])
        self.assertEqual(config.metadata_language(self.s), "en-US")
        self.assertEqual(config.audio_language(self.s), "jpn")
        self.assertEqual(config.libraries(self.s), [Shelf(Path("/j/Séries"), "serie")])
        self.assertEqual(config.subtitles_dir(self.s, "baixadas"), Path("/j/leg/baixadas"))
        self.assertEqual(config.shortcut(self.s, "traduzir"), "Ctrl+Alt+T")
        self.assertEqual(config.shortcut(self.s, "buscar_legendas"), "")     # sem atalho de propósito
        self.assertEqual(config.shortcut(self.s, "nova_aba"), "Ctrl+T")
        self.assertEqual(os.stat(self.s.fileName()).st_mode & 0o777, 0o600)
        again = self.dialog()
        self.assertEqual(again.langs.languages(), ["spa", "pt-br", "eng"])
        self.assertEqual([s.folder for s in again.shelves.shelves()], [Path("/j/Séries")])

    def test_modelos_recomendado_tamanho_e_instalado(self):
        d = self.dialog("traducao")
        t = d.model_table

        def rows():
            return {t.item(r, 0).text(): (t.item(r, 1).text(), t.item(r, 2).text()) for r in range(t.rowCount())}
        self.assertEqual(rows(), {"translategemma:4b  ★ recomendado": ("3,3 GB", "✔ em uso"), "outro:7b": ("4,0 GB", "✔ sim")})
        d.more_models.setChecked(True)                                       # os pesados só aparecem se pedir
        self.assertEqual(rows()["translategemma:12b"], ("8,1 GB", "não"))
        t.selectRow(1)
        self.assertFalse(d.install_btn.isHidden())
        self.assertTrue(d.use_btn.isHidden())
        self.assertTrue(d.remove_btn.isHidden())

    def test_clicar_num_modelo_nao_o_escolhe(self):
        """Olhar ou remover o qwen fazia o app cobrar o qwen no Status."""
        self.models["qwen3:8b"] = 5
        d = self.dialog("traducao")
        row = next(r for r in range(d.model_table.rowCount()) if "qwen" in d.model_table.item(r, 0).text())
        d.model_table.selectRow(row)
        del self.models["qwen3:8b"]                                          # removido
        d.check(online=False)
        self.wait(d.check_btn.isEnabled)
        self.assertEqual((d.in_use, d.marks["modelo"].text()), ("translategemma:4b", "✔"))
        self.assertIn("translategemma:4b", d.texts["modelo"].text())
        d.model_table.selectRow(1)
        d.use_btn.click()
        self.wait(d.check_btn.isEnabled)
        d.save()
        self.assertEqual(config.translate_config(self.s)["model"], "outro:7b")

    def test_modelo_escolhido_sumiu_usa_o_leve(self):
        self.s.setValue("traducao/modelo", "qwen3:8b")
        self.s.setValue("traducao/revisao", "qwen3:8b")
        d = self.dialog("traducao")
        self.assertEqual((d.in_use, d.marks["modelo"].text()), ("translategemma:4b", "✔"))
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        self.assertTrue(ws._translation_ready())
        self.assertEqual(config.translate_config(self.s), {"model": "translategemma:4b", "reviewer": ""})

    def test_ollama_parado_nao_perde_a_escolha(self):
        self.s.setValue("traducao/modelo", "outro:7b")
        self.models = None
        d = self.dialog("traducao")
        self.assertEqual((d.in_use, d.marks["ollama"].text()), ("outro:7b", "✘"))

    def test_status_das_contas(self):
        from apposoflix.tmdb import TMDB, TMDBError
        d = self.dialog()
        self.assertEqual((d.marks["tmdb"].text(), d.texts["tmdb"].text()), ("○", "sem chave"))
        d.tmdb.setText("k" * 32)
        with mock.patch.object(TMDB, "check_key", lambda self: None):
            d.check(online=True)
            self.wait(d.check_btn.isEnabled)
        self.assertEqual(d.marks["tmdb"].text(), "✔")
        self.assertIn("chave válida", d.texts["tmdb"].text())
        self.assertIn("Conectado", d.tmdb_status.text())                     # igual ao OpenSubtitles, na própria seção
        self.assertTrue(d.tmdb.parentWidget().isHidden())
        self.assertFalse(d.tmdb_change.isHidden())

        def refuse(self):
            raise TMDBError("O TMDB recusou a chave")
        with mock.patch.object(TMDB, "check_key", refuse):
            d.tmdb_btn.click()
            self.wait(d.check_btn.isEnabled)
        self.assertEqual(d.marks["tmdb"].text(), "✘")
        self.assertEqual(self.s.value("tmdb/conferido"), "")
        self.assertIn("recusou", d.tmdb_status.text())
        self.assertFalse(d.tmdb.parentWidget().isHidden())

    def test_subdl_aparece_no_status(self):
        from apposoflix.subdl import SubDL, SubDLError
        d = self.dialog()
        self.assertEqual((d.marks["subdl"].text(), d.texts["subdl"].text()), ("○", "sem chave"))
        d.subdl.setText("chave-do-subdl")
        with mock.patch.object(SubDL, "check_key", lambda self: None):
            d.subdl_btn.click()
            self.wait(d.check_btn.isEnabled)
        self.assertEqual(d.marks["subdl"].text(), "✔")
        self.assertIn("chave válida", d.texts["subdl"].text())
        self.assertIn("Conectado", d.subdl_status.text())                    # igual ao TMDB e ao OpenSubtitles
        self.assertTrue(d.subdl.parentWidget().isHidden())
        self.assertFalse(d.subdl_change.isHidden())
        self.assertEqual(d.subdl_btn.text(), "Conferir de novo")

        def refuse(self):
            e = SubDLError("O SubDL recusou a chave da API.")
            e.refused = True
            raise e
        with mock.patch.object(SubDL, "check_key", refuse):
            d.check(online=True)
            self.wait(d.check_btn.isEnabled)
        self.assertEqual(d.marks["subdl"].text(), "✘")
        self.assertIn("recusou", d.texts["subdl"].text())
        self.assertIn("Não conectou", d.subdl_status.text())
        self.assertFalse(d.subdl.parentWidget().isHidden())                 # campos voltam para trocar a chave

    def test_atalho_repetido_nao_grava(self):
        d = self.dialog("atalhos")
        d.keys["processar"].setKeySequence("Ctrl+O")
        self.assertIn("“Abrir pasta” e “Processar", d.key_warning.text())
        d.save()
        self.assertEqual(d.result(), 0)
        self.assertFalse(self.s.contains("atalhos/processar"))

    def test_atalhos_de_fabrica_nao_se_repetem_e_todos_funcionam(self):
        keys = [x[3] for x in config.SHORTCUTS if x[3]]
        self.assertEqual(len(keys), len(set(keys)))
        w = self.window()
        self.assertEqual(set(w.actions_by_name), {x[0] for x in config.SHORTCUTS})
        self.s.setValue("atalhos/nova_aba", "Ctrl+Alt+N")
        w.apply_shortcuts()
        self.assertEqual(w.actions_by_name["nova_aba"].shortcut().toString(), "Ctrl+Alt+N")
        w.actions_by_name["nova_aba"].trigger()
        self.assertEqual(w.tabs.count(), 2)
        w.actions_by_name["proxima_aba"].trigger()
        self.assertEqual(w.tabs.currentIndex(), 0)
        for name in ("marcar_arquivos", "marcar_legendas", "marcar_audios", "manter_idiomas", "adicionar_legenda", "faixas_de_outro",
                     "subir_faixa", "descer_faixa", "aplicar_todos", "sincronizar", "traduzir", "transcrever",
                     "processar", "parar", "testar", "pasta_gerado"):        # sem vídeo: não fazem nada, sem erro
            w.actions_by_name[name].trigger()

    # ------------------------------------------------ saída

    def test_biblioteca_separada_para_series_e_filmes(self):
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.probe import MediaInfo
        self.s.setValue("pastas/series", str(self.tmp / "Séries"))
        self.s.setValue("pastas/filmes", str(self.tmp / "Filmes"))
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library"))
        out = []
        for name in ("Minha.Serie.S02E03.mkv", "O Farol (1998).mkv"):
            v = self.tmp / name
            ep = self.A.Episode(Pair(v, episode_key(name)), MediaInfo(v), ident=self.A.identify(v, episode_key(name)))
            out.append(ws.planned_output(ep).relative_to(self.tmp).parts[0])
            self.assertEqual(ws.options().output_mode, "library")
        self.assertEqual(out, ["Séries", "Filmes"])
        ws.out_dir.setText(str(self.tmp / "Outra"))                          # pasta da aba vence
        self.assertEqual(ws.planned_output(ep).relative_to(self.tmp).parts[0], "Outra")
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("custom"))
        self.assertEqual(ws.out_dir.text(), "")                              # cada modo lembra a sua
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library"))
        self.assertEqual(ws.out_dir.text(), str(self.tmp / "Outra"))

    def test_pasta_do_jellyfin_da_versao_antiga_continua(self):
        self.s.setValue("saida/out_mode", "library")
        self.s.setValue("saida/out_dir", "/j/Séries")
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        self.assertEqual(ws.out_dir.text(), "/j/Séries")
        ws.save_settings()
        self.assertEqual(self.s.value("saida/out_dir_jellyfin"), "/j/Séries")

    def test_padroes_das_abas_novas(self):
        self.s.setValue("saida/container", "mkv")
        d = self.dialog("abas")
        d.always.setChecked(True)
        d.defaults["container"].setCurrentIndex(d.defaults["container"].findData("mp4"))
        d.default_checks["trash_subs"].setChecked(True)
        d.save()
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        self.assertEqual(ws.container.currentData(), "mp4")
        self.assertTrue(ws.trash_subs.isChecked())
        ws.container.setCurrentIndex(ws.container.findData("mkv"))
        ws.save_settings()                                                   # usar outra coisa não muda o padrão
        again = self.A.Workspace(self.s)
        self.addCleanup(again.deleteLater)
        self.assertEqual(again.container.currentData(), "mp4")

    # ------------------------------------------------ manter idiomas

    def test_manter_idiomas_meus(self):
        from apposoflix.match import Pair
        v = self.tmp / "a.mkv"
        ep = self.A.Episode(Pair(v, None), tracks=[Track("audio", stream=0, language="eng")] + [
            Track("subtitle", stream=i, language=k) for i, k in enumerate(("ara", "eng", "por", "jpn"), 1)])
        d = self.A.KeepDialog(None, [ep], ep)
        self.addCleanup(d.deleteLater)
        self.assertEqual(list(d.boxes["subtitle"])[:2], ["por", "eng"])      # os meus primeiro
        from PySide6.QtWidgets import QToolButton
        next(b for b in d.findChildren(QToolButton) if b.text() == "Meus idiomas").click()
        self.assertEqual(d.chosen("subtitle"), {"por", "eng"})


    def test_personalizado_igual_a_um_pronto_mostra_o_pronto(self):
        self.s.setValue("saida/name_mode", "None")
        for tpl, want in (("{jellyfin}", "{jellyfin}"), ("{serie} - {ep}", None)):
            self.s.setValue("saida/name_tpl", tpl)
            ws = self.A.Workspace(self.s)
            self.addCleanup(ws.deleteLater)
            self.assertEqual((ws.name_mode.currentData(), ws.name_tpl.text()), (want, tpl))

    # ------------------------------------------------ aplicar e fechar

    def test_aplicar_grava_e_deixa_a_janela_aberta(self):
        w = self.window()
        seen = []

        def use(d):
            self.addCleanup(d.deleteLater)
            self.wait(d.check_btn.isEnabled)
            d.show()
            d.shelves.add_all([Shelf(Path("/j/Séries"), "serie")])
            d.keys["traduzir"].setKeySequence("Ctrl+Alt+T")
            d.apply_btn.click()
            seen.append((d.isVisible(), d.saved_note.text(), [x.name for x in config.libraries(self.s)],
                         w.actions_by_name["traduzir"].shortcut().toString()))
            d.keys["traduzir"].setKeySequence("Ctrl+Alt+Y")
            d.reject()                                     # Cancelar: só perde o que veio depois do Aplicar
            return d.result()
        with mock.patch.object(self.U.SettingsDialog, "exec", use):
            w.open_settings("pastas")
        self.assertEqual(seen, [(True, "✔ Alterações aplicadas", ["Séries"], "Ctrl+Alt+T")])
        self.assertEqual(w.actions_by_name["traduzir"].shortcut().toString(), "Ctrl+Alt+T")

    def test_aplicar_com_atalho_repetido_nao_grava(self):
        d = self.dialog("pastas")
        d.shelves.add_all([Shelf(Path("/j/Séries"), "serie")])
        d.keys["traduzir"].setKeySequence(d.keys["buscar_legendas"].keySequence())
        d.apply_btn.click()
        self.assertEqual((config.libraries(self.s), d.saved_note.text()), ([], ""))

    def test_fechar_avisa_do_que_nao_foi_processado(self):
        from apposoflix.dialogos import MessageBox as QMessageBox
        from apposoflix.match import Pair
        from apposoflix.probe import MediaInfo
        w = self.window()
        asked, answer = [], ["Cancelar"]

        def ask(box):
            asked.append(box.text())
            self.assertTrue(box.testOption(QMessageBox.Option.DontUseNativeDialog))      # a do KDE perde o vermelho
            next(b for b in box.buttons() if b.text() == answer[0]).click()
            return 0
        p = mock.patch.object(QMessageBox, "exec", ask)
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(w._may_quit())                     # aba vazia: sai direto
        self.assertEqual(asked, [])
        ws = w.ws
        for n in (1, 2):
            v = self.tmp / f"Série S01E0{n}.mkv"
            ws.episodes.append(self.A.Episode(Pair(v, None), MediaInfo(v), tracks=[], status="pronto"))
        ws._render_all()
        w.show()
        self.assertFalse(w.close())                        # aberto e nada processado, mesmo sem marcar
        self.assertTrue(w.isVisible())
        self.assertIn("2 vídeos", asked[-1])
        one, two = ws.episodes
        ws._mark(one)
        ws._mark(two)
        ws._ep_done(one, "ok", "x.mkv")
        self.assertFalse(w._may_quit())
        self.assertIn("1 vídeo", asked[-1])
        two.skipped = True                                 # já existia no destino
        n = len(asked)
        self.assertTrue(w._may_quit())
        ws._mark(one)                                      # editou depois de pronto: falta processar de novo
        self.assertFalse(w._may_quit())
        self.assertEqual(len(asked), n + 1)
        w.actions_by_name["limpar"].trigger()              # Limpar e fechar a aba avisam do mesmo jeito
        self.assertEqual((len(asked), len(ws.episodes)), (n + 2, 2))
        w.close_tab(0)
        self.assertEqual((len(asked), w.ws), (n + 3, ws))
        answer[0] = "Sair sem processar"
        self.assertTrue(w.close())
        answer[0] = "Limpar sem processar"
        w.actions_by_name["limpar"].trigger()
        self.assertEqual(ws.episodes, [])
        n = len(asked)
        w.actions_by_name["limpar"].trigger()              # já vazia: nada a perguntar
        w.close_tab(0)
        self.assertEqual(len(asked), n)
        self.assertIsNot(w.ws, ws)
        new = w.ws
        new.episodes.append(two)
        two.skipped = False
        answer[0] = "Fechar sem processar"
        w.close_tab(0)
        self.assertEqual(len(asked), n + 1)
        self.assertIsNot(w.ws, new)




class CotaTest(unittest.TestCase):
    def test_limite_velho_nao_da_numero_negativo(self):
        """Captura do usuário: “Downloads hoje: -77 de 20 usados, restam 97” (limite de uma conferência antiga)."""
        from PySide6.QtCore import QSettings
        import tempfile
        from apposoflix.config import quota_text, remember_quota
        with tempfile.TemporaryDirectory() as d:
            s = QSettings(d + "/c.ini", QSettings.IniFormat)
            s.setValue("opensubtitles/permitidos", 20)
            s.setValue("opensubtitles/restantes", 97)
            self.assertNotIn("-", quota_text(s).split("restam")[0])
            self.assertIn("restam 97", quota_text(s))
            client = type("C", (), {"remaining": 97, "allowed": None, "reset_time": ""})()
            remember_quota(s, client)
            self.assertIsNone(s.value("opensubtitles/permitidos"))
            s.setValue("opensubtitles/permitidos", 100)
            self.assertIn("3 de 100 usados", quota_text(s))


if __name__ == "__main__":
    unittest.main()
