"""Sincronia automática, pergunta quando há um jogo aberto, avisos, modelos e backup das configurações."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import autosync, config, models, naming, notify, opensubs, plan, priority, translate  # noqa: E402
from apposoflix.autosync import SyncResult  # noqa: E402
from apposoflix.naming import SubTags  # noqa: E402
from apposoflix.plan import Track  # noqa: E402

SRT = "1\n00:00:01,000 --> 00:00:02,000\nOlá, tudo bem com você?\n"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        from apposoflix import app as A
        self.A = A
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.s = QSettings(str(self.tmp / "t.conf"), QSettings.IniFormat)
        self.addCleanup(naming.set_preferred, ["pt-br", "eng"])

    def patch(self, *a, **k):
        p = mock.patch.object(*a, **k)
        self.addCleanup(p.stop)
        return p.start()

    def wait(self, ok, ms=8000):
        from PySide6.QtTest import QTest
        for _ in range(ms // 10):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def workspace(self, n=2):
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.probe import MediaInfo
        ws = self.A.Workspace(self.s)
        self.addCleanup(ws.deleteLater)
        self.addCleanup(ws.shutdown)
        for i in range(1, n + 1):
            v = self.tmp / f"Série S01E0{i}.mkv"
            v.touch()
            ep = self.A.Episode(Pair(v, episode_key(v.name)), MediaInfo(path=v, duration=100.0, size=10, streams=[]),
                                status="pronto", ident=self.A.identify(v, episode_key(v.name)))
            ep.tracks = [Track("audio", stream=0, language="eng", default=True)]
            ws.episodes.append(ep)
        ws._render_all()
        ws.table.selectRow(0)
        return ws

    def sub(self, name="a.pt-BR.srt"):
        p = self.tmp / name
        p.write_text(SRT, encoding="utf-8")
        return p


class CompararTest(Base):
    """“Comparar com a transcrição”: sempre transcreve, e a resposta de cada vídeo aparece no painel."""

    def open(self, answers):
        from apposoflix.check import Found
        ws = self.workspace()
        ws.in_place = True                     # aba aberta pelo menu Verificar
        for ep in ws.episodes:
            ep.tracks.append(Track("subtitle", path=self.sub(), language="pt-br"))
            ws.findings[ep.pair.video] = [Found(ep.pair.video, "duvida", "o áudio não deu certeza")]
        got = iter(answers)
        self.patch(autosync, "sync", side_effect=AssertionError("não era para tentar pelo áudio"))
        self.patch(autosync, "sync_with_transcript", lambda *_: next(got))
        self.patch(self.A.SyncWorker, "AT_ONCE", 1)
        for name, fake in (("find_whisper", lambda: Path("w")), ("find_model", lambda: Path("m")),
                           ("transcribe", lambda info, audio, path, *_, **__: (path.parent.mkdir(parents=True, exist_ok=True),
                                                                         path.write_text(SRT)))):
            p = mock.patch(f"apposoflix.transcribe.{name}", fake)
            p.start()
            self.addCleanup(p.stop)
        self.patch(self.A, "subtitles_dir", lambda *_: self.tmp / "geradas")
        return ws

    def test_resposta_de_cada_video(self):
        ws = self.open([SyncResult(0.2, 1.0, 4.5, "transcrição", 5.5), SyncResult(80.0, 1.0, 5.0, "transcrição", 5.5)])  # 5,0: sem certeza (abaixo de 4,5 seria outro episódio)
        first, second = ws.episodes[:2]
        ws._fix_action("comparar", [first, second])
        self.wait(lambda: not ws.busy())
        self.assertEqual((first.tracks[-1].offset, ws.fix_state(first)[1]), (0.0, []))        # já estava no lugar
        kind, text = ws.fix_state(second)[1][0]
        self.assertEqual(kind, "incerta")
        self.assertIn("+80,00 s, sem certeza", text)
        self.assertIn("+80,00 s", ws._info_cell(second)[0])
        ws.in_place = False                    # verificada na própria aba: Status curto, a resposta inteira na dica
        short, tip = ws._info_cell(second)
        self.assertEqual(short, "⚠ conferir sincronia")
        self.assertIn("+80,00 s", tip)
        ws.in_place = True
        self.assertFalse(second.tracks[-1].retimed)
        self.assertIn("1 já no tempo certo, 1 incerta", ws.hint.text())
        ws._fix_action("confirmar", [second])
        self.assertEqual(ws.fix_state(second)[1], [])
        self.assertTrue(second.checked)


class ReferenciaTest(unittest.TestCase):
    def test_legenda_de_placas_sem_a_marca_nao_serve_de_regua(self):
        from apposoflix.probe import MediaInfo
        audio, signs, full = (Track("audio", stream=1, language="jpn"), Track("subtitle", stream=2, language="pt-br", codec="ass"),
                              Track("subtitle", stream=3, language="pt-br", codec="ass"))
        cues = {2: [(i * 90.0, i * 90.0 + 2) for i in range(6)], 3: [(i * 3.0, i * 3.0 + 2) for i in range(200)]}
        import numpy as np
        with mock.patch.object(autosync, "track_cues", lambda _i, t, *_: cues[t.stream]), \
                mock.patch.object(autosync, "speech_signal", lambda *_: np.zeros(60000)):
            r = autosync.sync(MediaInfo(Path("/x/a.mkv"), duration=600.0, streams=[]), [audio, signs, full], full)
        self.assertTrue(r.reference.startswith("áudio"))


class SincroniaSozinhaTest(Base):
    def sync_with(self, result):
        def fake(info, tracks, t):
            if isinstance(result, Exception):
                raise result
            return result
        self.patch(autosync, "sync", fake)
        self.patch(autosync, "longer_than_video", lambda *_: False)

    def add(self, ws):
        ep = ws.episodes[0]
        ws._add_track(ep, self.sub())
        self.wait(lambda: not ws.auto_queue and not ws.auto.running())
        return ep, ep.tracks[-1]

    def test_ajusta_so_com_certeza(self):
        ws = self.workspace()
        self.sync_with(SyncResult(3.2, 1.0, 12.0, "legenda do vídeo (eng)"))
        ep, t = self.add(ws)
        self.assertEqual(t.offset, 3.2)
        self.assertEqual(ep.status, "sincronia: +3,20 s")
        self.assertFalse(ws.busy())

    def test_na_duvida_nao_mexe_nem_transcreve(self):
        ws = self.workspace()
        self.sync_with(SyncResult(50.0, 1.0, 3.0, "áudio eng"))
        with mock.patch("apposoflix.transcribe.transcribe", side_effect=AssertionError("não devia transcrever")):
            ep, t = self.add(ws)
        self.assertFalse(t.retimed)
        self.assertEqual(ep.status, "confira a sincronia da legenda")

    def test_ja_sincronizada_fica_como_esta(self):
        ws = self.workspace()
        self.sync_with(SyncResult(0.04, 1.0, 12.0, "áudio eng"))
        ep, t = self.add(ws)
        self.assertEqual((t.offset, ep.status), (0.0, "pronto"))

    def test_desligada(self):
        self.s.setValue("legendas/sincronizar", False)
        ws = self.workspace()
        ws._add_track(ws.episodes[0], self.sub())
        self.assertEqual(ws.auto_queue, [])

    def test_ajuste_feito_a_mao_vence(self):
        ws = self.workspace()
        self.sync_with(SyncResult(3.2, 1.0, 12.0, "x"))
        ep = ws.episodes[0]
        ws._add_track(ep, self.sub())
        ep.tracks[-1].offset = -1.0
        self.wait(lambda: not ws.auto_queue and not ws.auto.running())
        self.assertEqual(ep.tracks[-1].offset, -1.0)

    def test_processar_espera_a_sincronia(self):
        ws = self.workspace()
        go = threading.Event()
        self.addCleanup(go.set)
        self.patch(autosync, "sync",
                   lambda *_: go.wait(5) and SyncResult(3.2, 1.0, 12.0, "x"))
        ep = ws.episodes[0]
        ws._add_track(ep, self.sub())
        ws._mark(ep)
        started = self.patch(self.A, "build", side_effect=RuntimeError("chegou"))
        ws.start()
        self.assertTrue(ws.go_after_sync)
        started.assert_not_called()
        again = self.patch(ws, "start")
        go.set()
        self.wait(lambda: again.called)
        self.assertEqual(ep.tracks[-1].offset, 3.2)


class PrioridadeTest(Base):
    def job(self, why):
        """Um trabalho pesado de mentira, com a placa no estado que why() disser."""
        self.patch(priority, "crowded", lambda *_: why())
        done = []

        class Heavy(self.A.TranscribeWorker):
            POLL = 0.02

            def work(w):
                for ep, _ in w.jobs:
                    if w.clear_to_go(ep):
                        done.append(ep)
                w.finished.emit()
        ws = self.workspace()
        ws.ai_finished = set()
        ws._spawn(Heavy([(ep, None) for ep in ws.episodes], self.tmp))
        return ws, done

    def click(self, ws, text):
        box = next(iter(ws.priority_boxes.values()))
        next(b for b in box.buttons() if b.text() == text).click()

    def test_continuar_pergunta_uma_vez_so(self):
        ws, done = self.job(lambda: "a placa de vídeo está 94% ocupada")
        said = []
        ws.work_done.connect(lambda *x: said.append(x))
        self.wait(lambda: ws.priority_boxes)
        self.assertIn("94%", next(iter(ws.priority_boxes.values())).text())
        self.assertEqual(done, [])
        self.click(ws, "Continuar mesmo assim")
        self.wait(lambda: not ws.ai.running())
        self.assertEqual(len(done), 2)
        self.assertEqual(ws.priority_boxes, {})
        self.assertEqual(len(said), 1)

    def test_parar(self):
        ws, done = self.job(lambda: "ocupada")
        self.wait(lambda: ws.priority_boxes)
        self.click(ws, "Parar")
        self.wait(lambda: not ws.ai.running())
        self.assertEqual(done, [])

    def test_continua_sozinho_quando_o_jogo_fecha(self):
        busy = ["ocupada"]
        ws, done = self.job(lambda: busy[0])
        self.wait(lambda: ws.priority_boxes)
        self.click(ws, "Esperar liberar")
        self.assertTrue(ws.ai.running())
        busy[0] = ""
        self.wait(lambda: not ws.ai.running())
        self.assertEqual(len(done), 2)

    def test_desligado_nas_configuracoes(self):
        self.s.setValue("avisos/ocupado", False)
        ws, done = self.job(lambda: "ocupada")
        self.wait(lambda: not ws.ai.running())
        self.assertEqual(len(done), 2)

    def test_medida(self):
        gb = 1_000_000_000
        self.patch(priority, "_ollama_memory", lambda: 0)
        for now, need, expected in (
                ({"gpu": 94.0, "free": 6 * gb, "total": 8 * gb}, 3 * gb, "a placa de vídeo está 94% ocupada"),
                ({"gpu": 3.0, "free": 1.8 * gb, "total": 8 * gb}, 3 * gb,
                 "a placa de vídeo só tem 1,8 GB de memória livre (de 8,0 GB)"),
                ({"gpu": 3.0, "free": 7 * gb, "total": 8 * gb}, 9 * gb, ""),      # 12b não cabe inteiro nem com a placa livre
                ({"gpu": 94.0, "free": 1.8 * gb, "total": 8 * gb}, 3 * gb,
                 "a placa de vídeo está 94% ocupada e só tem 1,8 GB de memória livre (de 8,0 GB)"),
                ({}, 3 * gb, "")):                                                 # placa sem contadores
            self.patch(priority, "measure", lambda now=now: now)
            self.assertEqual(priority._crowded("gpu", need), expected)
        self.patch(priority, "measure", lambda: {"cpu": 80.0, "gpu": 99.0})
        self.assertEqual(priority._crowded("cpu", 0), "o processador está 80% ocupado")

    def test_placa_pelos_arquivos_do_sistema(self):
        for n, total in (("card0", 500), ("card1", 8000)):
            d = self.tmp / n / "device"
            d.mkdir(parents=True)
            for f, v in (("mem_info_vram_total", total), ("mem_info_vram_used", 300), ("gpu_busy_percent", 40)):
                (d / f).write_text(f"{v}\n")
        self.patch(priority, "CARDS", self.tmp)
        got = priority.measure(0.01)
        self.assertEqual((got["gpu"], got["total"], got["free"]), (40, 8000, 7700))


class AvisoTest(Base):
    def test_comandos(self):
        title, body = 'Série "A": pronta', "4 de 4 <b>"
        box = notify.command(title, body, sandbox=True)
        self.assertIn("org.freedesktop.portal.Notification.AddNotification", box)
        self.assertIn(r'\"A\"', box[-1])
        self.assertIn('"4 de 4 &lt;b&gt;"', notify.command(title, body, sandbox=False))

    def test_quando_avisar(self):
        with mock.patch.object(self.A, "QSettings", lambda *_: self.s):
            w = self.A.MainWindow()
        self.addCleanup(w.deleteLater)
        sent = self.patch(notify, "send")
        for when, front, n in (("fundo", w, 0), ("fundo", None, 1), ("sempre", w, 1), ("nunca", None, 0)):
            sent.reset_mock()
            self.s.setValue("avisos/fim", when)
            with mock.patch.object(self.A.QApplication, "activeWindow", lambda front=front: front):
                w.ws.work_done.emit("a", "b")
            self.assertEqual(sent.call_count, n, (when, front))


class SdhTest(Base):
    def test_sdh_so_se_preferir(self):
        comum, sdh = (Track("subtitle", stream=i, language="pt-br", sdh=x) for i, x in ((1, False), (2, True)))
        self.assertIs(plan.best_main([sdh, comum]), comum)
        self.assertIs(plan.best_main([sdh]), sdh)                    # só tem SDH: serve
        self.assertFalse(plan.takes_over(sdh, [comum]))
        naming.set_preferred(["pt-br"], sdh=True)
        self.assertIs(plan.best_main([comum, sdh]), sdh)
        self.assertTrue(plan.takes_over(sdh, [comum]))

    def test_arquivos_comum_e_sdh(self):
        files = [(self.sub("x.srt"), SubTags("pt-br", False, True)), (self.sub("y.srt"), SubTags("pt-br", False, False))]
        info = mock.Mock(audios=[], subtitles=[])
        self.assertEqual([t.default for t in plan.tracks_from(info, files)], [False, True])
        naming.set_preferred(["pt-br"], sdh=True)
        self.assertEqual([t.default for t in plan.tracks_from(info, files)], [True, False])

    def test_busca(self):
        def results():
            return [opensubs.Result(file_id=i, language="pt-br", release="", downloads=100, hash_match=False, hearing_impaired=x,
                                    foreign_parts_only=False, machine_translated=False, fps=0, file_name="") for i, x in ((1, True), (2, False))]
        self.assertEqual(opensubs.rank(results(), "a.mkv", ["pt-br"])[0].file_id, 2)
        naming.set_preferred(["pt-br"], sdh=True)
        self.assertEqual(opensubs.rank(results(), "a.mkv", ["pt-br"])[0].file_id, 1)


class SoMeusIdiomasTest(Base):
    def tracks(self, *langs):
        return [Track("audio", stream=0, language="jpn", default=True)] + [
            Track("subtitle", stream=i, language=k) for i, k in enumerate(langs, 1)]

    def test_so_legendas_de_dentro_do_video(self):
        ts = self.tracks("ara", "por", "eng", "und") + [Track("subtitle", path=self.sub("f.srt"), language="fre")]
        ts[1].default = True                                          # a padrão era a árabe
        self.assertEqual(plan.keep_only_mine(ts), 1)
        self.assertEqual([t.keep for t in ts], [True, False, True, True, True, True])
        self.assertEqual([t.language for t in ts if t.kind == "subtitle" and t.default], ["por"])

    def test_sem_nenhuma_dos_meus_ficam_todas(self):
        ts = self.tracks("ara", "fre")
        self.assertEqual(plan.keep_only_mine(ts), 0)
        self.assertTrue(all(t.keep for t in ts))

    def test_ao_abrir_so_se_ligado(self):
        ws = self.workspace(1)
        ep = ws.episodes[0]
        for on in (False, True):
            self.s.setValue("legendas/so_meus_idiomas", on)
            with mock.patch.object(self.A, "tracks_from", lambda *_: self.tracks("ara", "por")):
                ws._probed(ep, ep.info, "")
            self.assertEqual(ep.tracks[1].keep, not on)
            self.assertFalse(ep.checked)                              # tirar legendas não marca o vídeo sozinho


class EspacoTest(Base):
    def test_limpa_so_o_que_e_do_app_e_nao_esta_em_uso(self):
        from apposoflix import settings_ui as U
        self.patch(config, "cache_dir", lambda: self.tmp / "cache")
        self.patch(translate, "model_sizes", lambda *_: {})
        self.s.setValue("pastas/legendas", str(self.tmp / "minhas"))
        d = self.tmp / "minhas" / "baixadas"
        (d / "pasta").mkdir(parents=True)
        (self.tmp / "cache" / "legendas-geradas").mkdir(parents=True)
        (self.tmp / "cache" / "tmdb").mkdir()
        mine = d / "A [OpenSubtitles 12].pt-BR.srt"
        used = d / "B [OpenSubtitles 13].pt-BR.srt"
        old = self.tmp / "cache" / "legendas-geradas" / "A [transcrição].en.srt"
        other = d / "legenda da pessoa.srt"
        poster = self.tmp / "cache" / "tmdb" / "p.jpg"
        for f in (mine, used, old, other, poster):
            f.write_text("x" * 2000)
        w = U.QDialog()
        self.addCleanup(w.deleteLater)
        w.subtitles_in_use = lambda: {used}
        dlg = U.SettingsDialog(w, self.s, "pastas")
        self.wait(dlg.check_btn.isEnabled)
        size, button = dlg.space["legendas"]
        self.assertEqual(size.text(), "6 KB · 3 arquivos")
        with mock.patch.object(U.QMessageBox, "question", lambda *_: U.QMessageBox.No):
            button.click()
        self.assertTrue(mine.exists())
        with mock.patch.object(U.QMessageBox, "question", lambda *_: U.QMessageBox.Yes):
            button.click()
        self.assertEqual([f.exists() for f in (mine, used, old, other, poster)], [False, True, False, True, True])
        self.assertEqual(size.text(), "2 KB · 1 arquivo")
        dlg.space["tmdb"][1].click()
        self.assertFalse(poster.exists())
        self.assertFalse(dlg.space["tmdb"][1].isEnabled())


class BackupTest(Base):
    def test_vai_e_volta_sem_chaves(self):
        from PySide6.QtCore import QSettings
        for k, v in {"idiomas/legendas": "spa, eng", "idiomas/sdh": True, "atalhos/traduzir": "", "pastas/series": "/j/S",
                     "opensubtitles/chave": "SEGREDO", "opensubtitles/usuario": "SEGREDO", "opensubtitles/senha": "SEGREDO",
                     "tmdb/chave": "SEGREDO", "last_dir": "/x"}.items():
            self.s.setValue(k, v)
        text = json.dumps(config.export_settings(self.s))
        self.assertNotIn("SEGREDO", text)
        self.assertNotIn("last_dir", text)
        other = QSettings(str(self.tmp / "o.conf"), QSettings.IniFormat)
        other.setValue("tmdb/chave", "minha")
        other.setValue("pastas/filmes", "/velha")
        config.import_settings(other, json.loads(text))
        self.assertEqual(config.subtitle_languages(other), ["spa", "eng"])
        self.assertTrue(config.prefer_sdh(other))
        self.assertEqual(config.shortcut(other, "traduzir"), "")
        self.assertEqual([s.folder for s in config.libraries(other)], [Path("/j/S")])    # fica igual ao arquivo
        self.assertEqual(config.tmdb_key(other), "minha")

    def test_arquivo_errado_nao_estraga_nada(self):
        self.s.setValue("idiomas/legendas", "spa")
        for bad in ([], {}, {"apposoflix": 1}, {"apposoflix": 1, "configuracoes": {"tmdb/chave": "x", "atalhos/nada": "x"}}):
            with self.assertRaises(ValueError):
                config.import_settings(self.s, bad)
        self.assertEqual(config.subtitle_languages(self.s), ["spa"])

    def test_botoes(self):
        from apposoflix import settings_ui as U
        self.patch(translate, "model_sizes", lambda *_: {})
        d = U.SettingsDialog(None, self.s, "geral")
        self.addCleanup(d.deleteLater)
        self.wait(d.check_btn.isEnabled)
        d.notify.setCurrentIndex(d.notify.findData("nunca"))
        d.busy_check.setChecked(False)
        d.sdh.setChecked(True)
        d.sync_new.setChecked(False)
        d.save()
        self.assertEqual((config.notify_when(self.s), config.warn_crowded(self.s), config.prefer_sdh(self.s),
                          config.auto_sync(self.s)), ("nunca", False, True, False))
        f = self.tmp / "b.json"
        self.patch(U.QFileDialog, "getSaveFileName", lambda *_: (str(f), ""))
        self.patch(U.QFileDialog, "getOpenFileName", lambda *_: (str(f), ""))
        self.patch(U.QMessageBox, "information")
        self.patch(U.QMessageBox, "question", lambda *_: U.QMessageBox.Yes)
        d.export_file()
        self.s.setValue("avisos/fim", "sempre")
        d.import_file()
        self.assertEqual(config.notify_when(self.s), "nunca")


class ModelosTest(Base):
    """Contra um Ollama de mentira."""

    def setUp(self):
        super().setUp()
        test = self
        self.have, self.reply = {"velho:1b": 10}, [{"status": "pulling", "digest": "a", "total": 100, "completed": 50},
                                                   {"status": "success"}]
        self.hold = threading.Event()
        self.hold.set()

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _body(self):
                return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            def do_POST(self):
                name = self._body()["model"]
                self.send_response(200)
                self.end_headers()
                for i, line in enumerate(test.reply):
                    if i:
                        test.hold.wait(5)
                    self.wfile.write(json.dumps(line).encode() + b"\n")
                    self.wfile.flush()
                if test.reply[-1].get("status") == "success":
                    test.have[name] = 100

            def do_DELETE(self):
                test.have.pop(self._body()["model"])
                self.send_response(200)
                self.end_headers()
        server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"
        pull, delete = translate.pull_model, translate.delete_model
        self.patch(translate, "pull_model", lambda *a: pull(*a, base=self.base))
        self.patch(translate, "delete_model", lambda *a: delete(*a, base=self.base))
        self.patch(translate, "model_sizes", lambda *_: dict(self.have))

    def dialog(self):
        from apposoflix import settings_ui as U
        d = U.SettingsDialog(None, self.s, "traducao")
        self.addCleanup(d.deleteLater)
        self.wait(d.check_btn.isEnabled)
        return U, d

    def test_instala_pelo_botao(self):
        self.hold.clear()
        _, d = self.dialog()
        self.assertEqual(d.model_table.currentRow(), 0)              # o recomendado
        d.install_btn.click()
        self.wait(lambda: d.install_bar.value() == 50)
        self.assertFalse(d.stop_install.isHidden())
        _, again = self.dialog()                                     # fechou e abriu: continua mostrando
        self.assertEqual(again.install_bar.value(), 50)
        self.hold.set()
        self.wait(lambda: not models.installer().running())
        self.wait(d.check_btn.isEnabled)
        self.assertFalse(d.remove_btn.isHidden())
        self.assertEqual(d.marks["modelo"].text(), "✔")

    def test_erro_do_ollama_aparece(self):
        self.reply = [{"error": "no space left on device"}]
        _, d = self.dialog()
        d.install_btn.click()
        self.wait(lambda: not models.installer().running())
        self.assertIn("no space left", d.model_error.text())
        self.wait(d.check_btn.isEnabled)

    def test_remover_pede_confirmacao(self):
        U, d = self.dialog()
        row = next(r for r in range(d.model_table.rowCount()) if "velho" in d.model_table.item(r, 0).text())
        d.model_table.selectRow(row)
        with mock.patch.object(U.QMessageBox, "question", lambda *_: U.QMessageBox.No):
            d.remove_btn.click()
        self.assertIn("velho:1b", self.have)
        with mock.patch.object(U.QMessageBox, "question", lambda *_: U.QMessageBox.Yes):
            d.remove_btn.click()
        self.wait(lambda: not models.installer().running())
        self.assertNotIn("velho:1b", self.have)
        self.wait(d.check_btn.isEnabled)


class LeituraTest(unittest.TestCase):
    def test_audio_em_pedacos_da_o_mesmo_sinal(self):
        import subprocess
        import numpy as np
        from apposoflix.probe import probe
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.mkv"                                    # 17 min: "fala" de 1 s com pausas irregulares
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "aevalsrc='0.5*sin(2*PI*700*t)*lt(mod(t+3*sin(t/40),4.3),1)':s=16000:d=1020", "-c:a", "ac3", str(f)],
                           check=True, stdin=subprocess.DEVNULL)
            info = probe(f)
            t = plan.tracks_from(info, [])[0]
            with mock.patch.object(autosync, "PART", 10_000):
                whole = autosync._read_speech(info, t, "ffmpeg")
            parts = autosync._read_speech(info, t, "ffmpeg")
            self.assertLessEqual(abs(len(whole) - len(parts)), 5)
            n = min(len(whole), len(parts))
            self.assertLess(float(np.abs(whole[:n] - parts[:n]).mean()), 0.01)
            self.assertGreater(float(whole.std()), 0.2)

    def test_memoria_por_arquivo(self):
        from apposoflix.memo import Memo
        with tempfile.TemporaryDirectory() as d:
            f, calls, memo = Path(d) / "a", [], Memo(2)
            f.write_text("1")

            def read():
                calls.append(1)
                return f.read_text()
            self.assertEqual([memo.get(f, 0, read), memo.get(f, 0, read)], ["1", "1"])
            self.assertEqual(len(calls), 1)
            f.write_text("22")                                       # o arquivo mudou: lê de novo
            self.assertEqual(memo.get(f, 0, read), "22")


if __name__ == "__main__":
    unittest.main()
