"""Programa de mídia e Conferir biblioteca (com vídeos sintéticos)."""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import check as C, config, library, mediaserver as M  # noqa: E402
from apposoflix.library import Identity, library_path, library_root_here, strip_year  # noqa: E402
from apposoflix.naming import EpisodeKey  # noqa: E402
from apposoflix.plan import Track  # noqa: E402
from apposoflix.probe import probe  # noqa: E402


class ProgramaTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(library.set_program, "jellyfin")
        library._LISTED.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_codigo_de_cada_programa(self):
        show, movie = Identity("serie", "Série", 2023, 7), Identity("filme", "Filme", 2011, 8)
        for key, s, m in (("jellyfin", " [tmdbid-7]", " [tmdbid-8]"), ("emby", " [tmdbid-7]", " [tmdbid-8]"),
                          ("plex", " {tmdb-7}", " {tmdb-8}"), ("kodi", "", " {tmdb=8}"), ("outro", "", "")):
            library.set_program(key)
            self.assertEqual((show.folder(), movie.folder()), (f"Série (2023){s}", f"Filme (2011){m}"), key)
            self.assertEqual(strip_year(movie.folder()), "Filme")

    def test_episodio_novo_vai_para_a_pasta_que_a_obra_ja_tem(self):
        ident, key = Identity("serie", "Nora Vidal e os Lampiões", 2023, 9010), EpisodeKey(3, 5)
        (self.root / "Nora Vidal and the Lanterns (2023) [tmdbid-9010]").mkdir()
        library.set_program("plex")
        self.assertEqual(library_path(self.root, ident, key, "mkv").parts[-3],
                         "Nora Vidal and the Lanterns (2023) [tmdbid-9010]")
        other = Identity("serie", "Outra", 2020, 10354)
        self.assertEqual(library_path(self.root, other, key, "mkv").parts[-3], "Outra (2020) {tmdb-10354}")
        inside = self.root / "Nora Vidal and the Lanterns (2023) [tmdbid-9010]/Season 03/a.mkv"
        self.assertEqual(library_root_here(inside, ident), self.root)

    def test_detectar_pelas_pastas(self):
        (self.root / "home/.kodi").mkdir(parents=True)
        (self.root / "var/lib/plexmediaserver").mkdir(parents=True)
        with mock.patch.object(M, "_ask", lambda url: None):
            self.assertEqual(M.detect(self.root / "home", self.root), ["plex", "kodi"])
            self.assertEqual(M.detect(self.root / "nada", self.root / "nada"), [])

    def test_detectar_respondendo(self):
        for product, want in (("Jellyfin Server", ["jellyfin"]), (None, ["emby"])):
            body = {"Version": "1", **({"ProductName": product} if product else {})}
            with mock.patch.object(M, "_ask", lambda url: json.dumps(body).encode() if "8096" in url else None):
                self.assertEqual(M.detect(self.root, self.root), want)
        for junk in (b"<html>", b"[]", b'{"a": 1}'):                 # outro programa nessa porta
            with mock.patch.object(M, "_ask", lambda url: junk):
                self.assertEqual(M.detect(self.root, self.root), [])

    def test_pergunta_de_verdade_e_porta_fechada(self):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"oi")
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/"
        self.assertEqual(M._ask(url), b"oi")
        srv.shutdown()
        srv.server_close()
        self.assertIsNone(M._ask(url))

    def test_escolha_e_automatico(self):
        from PySide6.QtCore import QSettings
        s = QSettings(str(self.root / "t.conf"), QSettings.IniFormat)
        self.assertEqual(config.media_program(s), "jellyfin")
        config.remember_media(s, ["plex", "kodi"])
        self.assertEqual(config.media_program(s), "plex")
        config.remember_media(s, [])                                  # desligado agora: continua o de antes
        config.remember_media(s, ["jellyfin", "plex"])
        self.assertEqual(config.media_program(s), "plex")
        s.setValue("pastas/programa", "emby")
        self.assertEqual(config.media_program(s), "emby")
        self.assertIn("pastas/programa", json.dumps(config.export_settings(s)))
        self.assertNotIn("programa_achado", json.dumps(config.export_settings(s)))


class ClassificarTest(unittest.TestCase):
    def test_tipos(self):
        sub = lambda lang, **k: Track("subtitle", language=lang, **({"stream": 2} | k))  # noqa: E731
        eng, por = Track("audio", stream=1, language="eng"), Track("audio", stream=1, language="por")
        for tracks, want in (([eng, sub("pt-br")], "ok"), ([eng, sub("por"), sub("eng")], "ok"), ([por], "ok"),
                             ([eng, sub("pt-br", stream=None, path=Path("a.srt"))], "solta"),
                             ([eng, sub("eng"), sub("und")], "outro"), ([eng, sub("und")], "semidioma"),
                             ([eng, sub("pt-br", forced=True)], "sem"), ([eng], "sem")):
            self.assertEqual(C.classify(tracks)[0], want)


class ForcadaTest(unittest.TestCase):
    def test_completa_marcada_como_forcada(self):
        from apposoflix.probe import MediaInfo, Stream
        info = lambda n: MediaInfo(Path("a.mkv"), 1500.0, streams=[Stream(2, "subtitle", "ass", "por", count=n)])  # noqa: E731
        for n, want in ((180, "ok"), (30, "sem")):                   # 7,2 e 1,2 falas por minuto
            tracks = [Track("subtitle", stream=2, codec="ass", language="pt-br", forced=True)]
            C.unmask_full(info(n), tracks)
            self.assertEqual(C.classify(tracks)[0], want)


class DefeitosTest(unittest.TestCase):
    def cues(self, n, text, dur):
        from apposoflix.transcribe import Cue
        return [Cue(i * 5.0, i * 5.0 + dur(i), text(i)) for i in range(n)]

    def test_legenda_de_maquina(self):
        normal = self.cues(200, lambda i: f"fala número {i}", lambda i: 1.37 + i % 5 * 0.31)
        self.assertEqual(C.machine_made(normal), "")
        loop = self.cues(200, lambda i: "eu ainda queria isso" if 50 < i < 70 else f"fala número {i}", lambda i: 1.37)
        self.assertIn("19 vezes", C.machine_made(loop))
        self.assertIn("tempos redondos", C.machine_made(self.cues(200, lambda i: f"fala número {i}", lambda i: 1 + i % 3)))
        song = self.cues(200, lambda i: "Não!" if i < 30 else f"fala número {i}", lambda i: 1.37)
        self.assertEqual(C.machine_made(song), "")                    # grito repetido não é laço

    def test_nomes(self):
        root = Path("/J/Séries")
        ok = lambda p, series=True: C.name_problems(root / p, series, [root])  # noqa: E731
        self.assertEqual(ok("Nora Vidal e os Lampiões (2023) [tmdbid-9010]/Season 03/Nora Vidal e os Lampiões S03E05.mkv"), [])
        self.assertEqual(ok("The Letter (2025)/S02/The Letter S02 E01.mkv"), ["pasta “S02” em vez de “Season 02”", "sem S01E01 no nome"])
        self.assertEqual(ok("The Lighthouse Band/The Lighthouse Band 07.mkv"), ["sem pasta da temporada", "sem S01E01 no nome", "sem o ano"])
        self.assertEqual(ok("Orla (1979)/Orla (1979).mkv", False), [])
        self.assertEqual(ok("Jin-Roh.mkv", False), ["sem pasta própria", "sem o ano"])


def srt(path: Path, words: str, shift: float = 0.0):
    def clock(x):
        return f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d},{int(round(x % 1 * 1000)) % 1000:03d}"
    rnd, t, out = random.Random(4), 8.0, []
    while t < 560:
        d = rnd.uniform(0.8, 3.5)
        out.append(f"{len(out) + 1}\n{clock(t + shift)} --> {clock(t + shift + d)}\n{words} {len(out)}\n")
        t += d + rnd.uniform(0.3, 9)
    path.write_text("\n".join(out))


class ConferirTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        srt(base / "eng.srt", "hello there my friend")
        srt(base / "pt.srt", "olá meu amigo tudo bem")
        srt(base / "ptfora.srt", "olá meu amigo tudo bem", 4.0)
        cls.made = {}

        def video(name, *subs):
            out = base / name
            cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x36:r=2:d=600",
                   "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono"]
            for f, _ in subs:
                cmd += ["-i", str(base / f)]
            cmd += ["-map", "0", "-map", "1"] + [x for i in range(len(subs)) for x in ("-map", str(i + 2))]
            cmd += ["-t", "600", "-c:v", "mpeg4", "-c:a", "ac3", "-c:s", "srt", "-metadata:s:a:0", "language=eng"]
            for i, (_, lang) in enumerate(subs):
                cmd += [f"-metadata:s:s:{i}", f"language={lang}"]
            subprocess.run(cmd + [str(out)], check=True)
            cls.made[name] = out.read_bytes()
        video("S01E01.mkv", ("eng.srt", "eng"), ("pt.srt", "por"))          # certo
        video("S01E02.mkv", ("eng.srt", "eng"), ("ptfora.srt", "por"))      # 4 s atrasada
        video("S01E03.mkv", ("eng.srt", "eng"))                             # só inglês
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(base / "S01E01.mkv"), "-map", "0", "-c", "copy",
                        "-disposition:s:1", "forced", str(base / "f.mkv")], check=True)
        cls.made["S01E01.mkv"] = (base / "f.mkv").read_bytes()              # completa, mas marcada como forçada
        video("S01E04.mkv")                                                 # nada (e uma solta ao lado)
        cls.pt = (base / "pt.srt").read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        from PySide6.QtCore import QSettings
        from apposoflix import app as A
        from apposoflix.shelves import Shelf
        self.A = A
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.season = self.root / "Séries/Teste/Season 01"
        self.season.mkdir(parents=True)
        for name, data in self.made.items():
            (self.season / f"Teste {name}").write_bytes(data)
        (self.season / "Teste S01E05.mkv").write_bytes(b"isto nao e um video")
        (self.season / "Teste S01E04.pt-BR.srt").write_text(self.pt)
        self.s = QSettings(str(self.root / "t.conf"), QSettings.IniFormat)
        config.save_libraries(self.s, [Shelf(self.root / "Séries", "serie")])
        self.trash = []

        def trash(path):                                              # nunca a lixeira de verdade
            self.trash.append(path.name)
            path.unlink()
        for target, new in (("apposoflix.runner.trash", trash), ("apposoflix.app.QSettings", lambda *_: self.s)):
            p = mock.patch(target, new)
            p.start()
            self.addCleanup(p.stop)

    def wait(self, ok, ms=20000):
        from PySide6.QtTest import QTest
        for _ in range(ms // 10):
            if ok():
                return
            QTest.qWait(10)
        self.fail("demorou demais")

    def kinds(self, c):
        return {v.name[6:12]: [f.kind for f in found] for v, found in c.results.items()}

    def window(self):
        errors = []                                                      # erro dentro de um sinal do Qt não derruba o teste sozinho
        p = mock.patch.object(sys, "excepthook", lambda kind, e, tb: errors.append(repr(e)))
        p.start()
        self.addCleanup(lambda: self.assertEqual(errors, []))
        self.addCleanup(p.stop)
        w = self.A.MainWindow()
        self.addCleanup(w.deleteLater)
        self.addCleanup(lambda: [ws.shutdown() for ws in w.workspaces()])
        return w

    def settled(self, ws):
        self.wait(lambda: ws.episodes and ws.after_open is None and not ws.busy() and not ws.auto.running() and not ws.auto_queue)
        self.app.processEvents()
        ws._refresh_fix_bar()

    def bar(self, ws):
        from PySide6.QtWidgets import QLabel, QPushButton
        self.assertFalse(ws.fix_bar.isHidden())
        bar = ws.fix_bar                       # os detalhes podem estar no painel ou no quadro de “Ver o que falta”
        text = "\n".join([bar.head.text()] + [x.text() for x in bar.detail.findChildren(QLabel)])
        return text, {b.text(): b for b in bar.detail.findChildren(QPushButton)}

    def status(self, ws, name):
        return next(ws._info_cell(ep)[0] for ep in ws.episodes if name in ep.pair.video.name)

    def process(self, ws, answer=True):
        from apposoflix.dialogos import MessageBox as QMessageBox
        asked = []
        with mock.patch.object(QMessageBox, "question", lambda *a, **k: (asked.append(a[2]), QMessageBox.Yes)[1]), \
                mock.patch.object(self.A, "confirm_replace", lambda _p, title, text: (asked.append(title + "\n" + text), answer)[1]):
            ws.start()
            self.wait(lambda: not ws.busy() and not ws.go_after_sync)
        ws._refresh_fix_bar()                                            # na janela ele se atualiza em 60 ms
        return asked

    def test_pasta_abre_tudo_numa_aba_com_o_que_falta(self):
        w = self.window()
        before = {p.name: p.read_bytes() for p in self.season.iterdir()}
        w._checker().run([self.season])
        c = w.checker
        self.wait(lambda: c.scan is None)
        self.assertEqual(self.kinds(c), {"S01E01": ["nomes"], "S01E02": ["sincronia", "nomes"], "S01E03": ["outro", "nomes"],
                                         "S01E04": ["duvida", "solta", "nomes"], "S01E05": ["erro"]})      # áudio mudo no 04
        self.assertEqual({p.name: p.read_bytes() for p in self.season.iterdir()}, before)      # só leu
        self.assertTrue(c.isHidden())                                    # uma obra só: foi direto para a aba
        ws = w.ws
        self.settled(ws)
        self.assertEqual(len(ws.episodes), 4)                            # o que não abre fica de fora
        self.assertEqual([ep.checked for ep in ws.episodes], [True, True, False, False])
        sub = next(t for t in ws.episodes[1].tracks if t.language == "pt-br" and t.kind == "subtitle")
        self.assertAlmostEqual(sub.offset, -4.0, delta=0.15)
        self.assertIn("Pronto: sincronia acertada, nome e pasta no padrão", self.status(ws, "E02"))
        self.assertEqual(self.status(ws, "E03"), "⚠ falta legenda em português")
        self.assertIn("confirmar a sincronia", self.status(ws, "E04"))
        text, buttons = self.bar(ws)
        self.assertIn("2 de 4 prontos para processar. O que falta:", text)
        self.assertIn('Legenda só em outro idioma: <a href="#"><b>S01E03</b></a>', text)
        self.assertIn("O original vai para a lixeira", text)
        self.assertEqual(list(buttons), ["Traduzir", "Buscar legendas", "Comparar com a transcrição", "Já conferi: está certa"])
        with mock.patch.object(ws, "translate") as tr:
            buttons["Traduzir"].click()
        self.assertEqual([e.pair.video.name for e in tr.call_args[0][0]], ["Teste S01E03.mkv"])
        # a legenda que faltava chegou: o vídeo fica pronto e marcado sozinho
        new = self.root / "nova.pt-BR.srt"
        new.write_text(self.pt)
        ws._add_track(ws.episodes[2], new, sync=False)
        ws.confirmed.add(ws.episodes[3].pair.video)
        ws._render_all()
        ws._refresh_fix_bar()
        self.wait(lambda: all(ep.checked for ep in ws.episodes))
        self.assertIn("4 de 4 prontos. Clique em “Reprocessar", self.bar(ws)[0])
        asked = self.process(ws)
        self.assertEqual(len(asked), 1)
        self.assertIn("lixeira", asked[0])
        self.assertIn("Tudo corrigido", self.bar(ws)[0])
        again = []
        C.check([self.root / "Séries"], C.What(deep=True), lambda fs, *_: again.extend((f.video.name, f.kind) for f in fs))
        self.assertIn(("Teste S01E02.mkv", "ok"), again)                                       # agora está certa
        self.assertIn(("Teste S01E03.mkv", "ok"), again)
        self.assertFalse((self.season / "Teste S01E04.pt-BR.srt").exists())                    # a solta entrou no vídeo
        # trocar o original não vira o padrão das próximas abas
        self.assertFalse(w.new_tab().replace.isChecked())
        ws.clear()
        self.assertFalse(ws.replace.isChecked())
        self.assertTrue(ws.fix_bar.isHidden())

    def test_audio_fica_para_o_fim_e_da_para_pular(self):
        """As respostas rápidas aparecem já; a sincronia pelo áudio vem depois, com andamento e “Pular esta parte”."""
        w = self.window()
        gate, real = threading.Event(), C.timing

        def slow(info, tracks, t):
            if "E04" in info.path.name:
                gate.wait(10)
            return real(info, tracks, t)
        with mock.patch.object(C, "timing", slow):
            w._checker().run([self.season])
            c = w.checker
            self.wait(lambda: c.listening)
            self.assertEqual(self.kinds(c)["S01E04"], ["solta", "nomes"])
            self.assertEqual(c.halt.text(), "Pular esta parte")
            self.assertIn("sincronia das legendas pelo áudio", c.now.text())
            self.assertEqual((c.bar.value(), c.bar.maximum()), (0, 1))
            c._tick()
            self.assertEqual(c.tree.topLevelItem(0).text(0), "Teste (5)")           # a lista não espera o fim
            c.tree.topLevelItem(0).setExpanded(False)
            c.changed = True
            c._tick()
            self.assertFalse(c.tree.topLevelItem(0).isExpanded())                    # refazer a lista não desfaz o que a pessoa fez
            c.halt.click()
            self.assertIsNone(c.scan)                                                # não espera o vídeo que está sendo lido
            gate.set()
        self.assertIn("Sincronia não conferida em 1 vídeo.", c.note.text())
        self.assertTrue(c.now.isHidden())
        self.assertFalse(c.clock.isActive())
        self.assertTrue(c.isHidden())                                                # pular segue para a aba, como se tivesse acabado
        self.settled(w.ws)
        self.assertEqual(len(w.ws.episodes), 4)

    def test_temporadas_em_abas_e_aplicar_so_aos_iguais(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox
        from apposoflix.dialogos import MessageBox as QMessageBox
        two = self.season.parent / "Season 02"
        two.mkdir()
        (two / "Teste S02E01.mkv").write_bytes(self.made["S01E03.mkv"])
        (self.season / "Teste S01E05.mkv").write_bytes(self.made["S01E02.mkv"])      # as mesmas faixas do 02, que está fora de sincronia
        w = self.window()
        w.check_files(sorted(self.season.parent.rglob("*.mkv")))
        self.wait(lambda: w.checker.scan is None)
        tabs = [w.tabs.widget(i) for i in range(w.tabs.count())]
        self.assertEqual(len(tabs), 2)
        for ws in tabs:
            self.settled(ws)
        self.assertEqual([ws.display_name() for ws in tabs], ["Teste — T1", "Teste — T2"])
        self.assertIs(w.ws, tabs[0])
        ws = tabs[0]
        # clicar nos episódios do painel seleciona todos eles
        ws._select_eps([ws.episodes[0], ws.episodes[2]])
        self.assertEqual(ws._selected_episodes(), [ws.episodes[0], ws.episodes[2]])
        # a roda do mouse não muda o idioma nem a sincronia
        ws.table.clearSelection()
        ws.table.selectRow(0)
        before = [(t.language, t.offset) for t in ws.current.tracks]
        boxes = ws.tracks.findChildren(QComboBox) + ws.tracks.findChildren(QDoubleSpinBox) + [ws.compress]
        self.assertGreater(len(boxes), 4)
        mode = ws.compress.currentIndex()
        for b in boxes:
            self.app.sendEvent(b, QWheelEvent(QPointF(3, 3), QPointF(3, 3), QPoint(0, -120), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                                              Qt.NoScrollPhase, False))
        self.assertEqual([(t.language, t.offset) for t in ws.current.tracks], before)
        self.assertEqual(ws.compress.currentIndex(), mode)
        # faixas diferentes: oferece só os iguais; e aplicar não marca quem ainda tem algo faltando
        asked = []

        def answer(box):
            asked.append([b.text() for b in box.buttons()])
            return 0
        with mock.patch.object(QMessageBox, "exec", answer), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: next(b for b in box.buttons() if b.text().startswith("Aos 4"))):
            ws.table.selectRow(1)
            ws.apply_to_all()
        self.assertEqual(sorted(asked[0]), ["Aos 4 vídeos", "Cancelar", "Só ao que tem as mesmas faixas"])
        self.assertEqual([ep.checked for ep in ws.episodes], [True, True, False, False, True])
        shifts = [next((t.offset for t in ep.tracks if t.kind == "subtitle" and t.language == "pt-br"), None) for ep in ws.episodes]
        self.assertEqual(shifts[0], 0)                                    # estava certo: não leva o ajuste do 02
        self.assertAlmostEqual(shifts[4], -4.0, delta=0.15)
        with mock.patch.object(QMessageBox, "exec", answer), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: next(b for b in box.buttons() if b.text() == "Cancelar")):
            ws.table.selectRow(2)
            ws.apply_to_all()
        self.assertEqual(sorted(asked[1]), ["Aplicar assim mesmo", "Cancelar"])
        # marcado à força, o aviso diz quem está incompleto
        ws._mark(ws.episodes[2])
        texts = []
        with mock.patch.object(self.A, "confirm_replace", lambda _p, title, text: texts.append(text)):
            ws._ask_replace([ep for ep in ws.episodes if ep.checked], ws.options())
        self.assertIn("1 vídeo ainda tem algo faltando (S01E03)", texts[0])

    def test_idioma_pelo_nome_da_faixa(self):
        good = self.root / "Séries/Boa (2020)/Season 01/Boa S01E01.mkv"
        good.parent.mkdir(parents=True)
        src = self.root / "x.mkv"
        src.write_bytes(self.made["S01E01.mkv"])
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-map", "0:0", "-map", "0:1", "-map", "0:2", "-map", "0:3", "-c", "copy",
                        "-metadata:s:s:1", "language=und", "-metadata:s:s:1", "title=BR Completa", "-disposition:s:1", "0",
                        "-metadata:s:a:0", "language=und", "-metadata:s:a:0", "title=JP", str(good)], check=True)
        p, = C.find_videos([good])
        with mock.patch.object(C, "language_inside", side_effect=AssertionError("não precisa ler o texto")):
            found = C.check_video(p, C.What(True, True))
        self.assertEqual([(f.kind, f.reason) for f in found], [("dados", "legenda em português sem idioma marcado, áudio sem idioma")])
        w = self.window()
        w.check_files([good])
        self.wait(lambda: w.checker.scan is None and w.ws.episodes)
        self.settled(w.ws)
        self.wait(lambda: w.ws.episodes[0].checked)                                  # nada a perguntar
        self.process(w.ws)
        info = probe(good)
        self.assertEqual((info.audios[0].language, info.subtitles[1].language), ("jpn", "por"))

    def test_biblioteca_mostra_por_obra(self):
        from PySide6.QtCore import Qt
        film = self.root / "Séries/Um Filme/Um Filme.mkv"
        film.parent.mkdir()
        film.write_bytes(self.made["S01E04.mkv"])
        w = self.window()
        w.check_library()
        c = w.checker
        self.assertFalse(c.options.isHidden())
        self.assertFalse(c.deep.isChecked())
        c.go.click()
        self.wait(lambda: c.scan is None)
        self.assertEqual([c.tree.topLevelItem(i).text(0) for i in range(c.tree.topLevelItemCount())], ["Teste (5)", "Filmes (1)"])
        self.assertIn("1 legenda só em outro idioma", c.tree.topLevelItem(0).text(1))
        self.assertFalse(c.open_btn.isEnabled())
        self.assertFalse(c.isHidden())
        c.tree.topLevelItem(0).setCheckState(0, Qt.Checked)
        self.assertEqual(c.open_btn.text(), "Corrigir os marcados (4)")                        # o que não abre não conta
        c.open_btn.click()
        self.settled(w.ws)
        self.assertEqual(len(w.ws.episodes), 4)

    def test_por_problema_uma_aba_para_todos(self):
        """Duas séries com o mesmo problema: uma aba só, e só aquele problema entra nela."""
        from PySide6.QtCore import Qt
        other = self.root / "Séries/Kazemori/Season 01/Kazemori S01E01.mkv"
        other.parent.mkdir(parents=True)
        other.write_bytes(self.made["S01E03.mkv"])
        w = self.window()
        w.check_library()
        c = w.checker
        c.by.setCurrentIndex(c.by.findData("problema"))
        c.go.click()
        self.wait(lambda: c.scan is None)
        groups = {c.tree.topLevelItem(i).data(0, Qt.UserRole + 1): c.tree.topLevelItem(i) for i in range(c.tree.topLevelItemCount())}
        only = next(g for t, g in groups.items() if t and t.startswith("Legenda só em outro idioma"))
        self.assertEqual((only.childCount(), only.text(1)), (2, "Kazemori, Teste"))
        self.assertTrue(any(t and t.startswith("Nome ou pasta") for t in groups))         # sem o ano: outro grupo
        only.setCheckState(0, Qt.Checked)
        self.assertEqual(c.open_btn.text(), "Corrigir os marcados (2)")
        c.open_btn.click()
        ws = w.ws
        self.settled(ws)
        self.assertEqual((len(w.workspaces()), sorted(ep.pair.video.name for ep in ws.episodes)), (1, ["Kazemori S01E01.mkv", "Teste S01E03.mkv"]))
        text, buttons = self.bar(ws)
        self.assertIn("Legenda só em outro idioma", text)
        self.assertTrue({"Traduzir", "Buscar legendas"} <= set(buttons))
        self.assertEqual(ws.fix_roots, {})                                               # o nome não estava no pedido: ninguém muda de pasta
        self.assertEqual(ws.planned_output(ws.episodes[0]), ws.episodes[0].pair.video)
        # a escolha fica lembrada, e um vídeo marcado em dois problemas entra uma vez só
        c = w._checker()
        self.assertTrue(c.by_problem())

    def test_problemas_separados(self):
        from apposoflix.check import Found
        from apposoflix.check_ui import ORDER, SHORT, lacks
        v = Path("/x/a.mkv")
        for kind in SHORT:                                                                # todo tipo tem título e lugar na ordem
            for title in lacks([Found(v, kind, "áudio sem idioma, título interno de download")]):
                self.assertTrue(any(title.startswith(o) for o in ORDER), title)
        got = lacks([Found(v, "dados", "áudio sem idioma, título interno de download"), Found(v, "sem", "nenhuma legenda")])
        self.assertEqual([f[0].reason for f in got.values()], ["áudio sem idioma", "título interno de download", "nenhuma legenda"])

    def test_um_arquivo_certo(self):
        good = self.root / "Séries/Boa (2020)/Season 01/Boa S01E01.mkv"
        good.parent.mkdir(parents=True)
        good.write_bytes(self.made["S01E01.mkv"])
        w = self.window()
        w.check_files([good])
        c = w.checker
        self.wait(lambda: c.scan is None)
        self.assertIn("Tudo certo: 1 vídeo, nada a corrigir", c.note.text())
        self.assertFalse(c.isHidden())
        self.assertEqual(len(w.workspaces()), 1)
        p, = C.find_videos([self.season / "Teste S01E04.mkv"])        # um arquivo escolhido leva a legenda solta dele
        self.assertEqual([s.path.name for s in p.subtitles], ["Teste S01E04.pt-BR.srt"])

    def test_dados_idioma_descoberto_e_perguntado(self):
        good = self.root / "Séries/Boa (2020)/Season 01/Boa S01E01.mkv"
        good.parent.mkdir(parents=True)
        src = self.root / "x.mkv"
        src.write_bytes(self.made["S01E01.mkv"])
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-map", "0:0", "-map", "0:1", "-map", "0:3", "-c", "copy",
                        "-metadata:s:s:0", "language=und", "-metadata:s:a:0", "language=und", "-metadata", "title=Boa.1080p.WEB-DL",
                        str(good)], check=True)
        w = self.window()
        w.check_files([good])
        self.wait(lambda: w.checker.scan is None and w.ws.episodes)
        ws = w.ws
        self.settled(ws)
        self.assertIn("confirmar a sincronia", self.status(ws, "Boa"))          # áudio mudo e nenhuma outra legenda
        ws.confirmed.add(good)
        self.assertEqual(self.status(ws, "Boa"), "⚠ falta dizer o idioma do áudio")
        self.assertFalse(ws.episodes[0].checked)
        with mock.patch.object(self.A.QInputDialog, "getItem", lambda *a: (next(x for x in a[3] if "English" in x), True)):
            self.bar(ws)[1]["Dizer o idioma…"].click()
        ws._refresh_fix_bar()
        self.wait(lambda: ws.episodes[0].checked)
        self.process(ws)
        info = probe(good)
        self.assertEqual((info.title, info.audios[0].language, info.subtitles[0].language), ("Boa S01E01", "eng", "por"))

    def test_nomes_temporada_e_pasta_vazia(self):
        old = self.root / "Séries/Outra (2020)/extra"
        old.mkdir(parents=True)
        (old / "Outra 02.mkv").write_bytes(self.made["S01E01.mkv"])
        w = self.window()
        w.check_files([old / "Outra 02.mkv"])
        self.wait(lambda: w.checker.scan is None and w.ws.episodes)
        ws = w.ws
        self.settled(ws)
        ws.episodes[0].ident = Identity("serie", "Outra", 2020)
        with mock.patch.object(self.A.QInputDialog, "getInt", lambda *a: (3, True)):
            self.bar(ws)[1]["Mudar a temporada…"].click()
        ws._refresh_fix_bar()
        self.assertIn("Outra (2020)/Season 03/Outra S03E02.mkv", self.bar(ws)[0])
        self.process(ws)
        self.assertTrue((self.root / "Séries/Outra (2020)/Season 03/Outra S03E02.mkv").is_file())
        self.assertFalse(old.exists())
        self.assertTrue((self.root / "Séries").is_dir())

    def test_reprocessar_pergunta_dos_originais(self):
        from apposoflix.dialogos import MessageBox as QMessageBox
        old = self.root / "Séries/Outra (2020)/extra"
        old.mkdir(parents=True)
        video = old / "Outra S03E02.mkv"
        video.write_bytes(self.made["S01E01.mkv"])
        new = self.root / "Séries/Outra (2020)/Season 03/Outra S03E02.mkv"
        w = self.window()
        ws = w.ws
        self.assertEqual((ws.go.text(), ws.go.styleSheet()), ("Processar vídeos marcados", self.A.tema.button(self.A.BLUE)))
        w.check_files([video])
        self.wait(lambda: w.checker.scan is None and w.ws.episodes)
        ws = w.ws
        self.settled(ws)
        ws.episodes[0].ident = Identity("serie", "Outra", 2020)
        ws._mark(ws.episodes[0])
        self.assertEqual(ws.go.text(), "Reprocessar vídeo marcado")
        self.assertEqual(ws.go.styleSheet(), self.A.tema.button(self.A.GREEN))
        asked = self.process(ws, None)                                   # cancelar não faz nada
        self.assertEqual(len(asked), 1)
        self.assertIn("Outra (2020)/extra/Outra S03E02.mkv\n➜  Outra (2020)/Season 03/Outra S03E02.mkv", asked[0])
        self.assertTrue(video.exists() and not new.exists())
        self.process(ws, False)                                          # manter: os dois ficam
        self.assertTrue(video.exists() and new.exists())
        self.assertFalse(ws.replace.isChecked())
        new.unlink()
        ws._mark(ws.episodes[0])
        ws._refresh_fix_bar()
        self.process(ws, True)
        self.assertTrue(new.exists() and not old.exists())
        # a janela de verdade: cada botão dá a sua resposta
        for label, answer in (("Substituir os originais", True), ("Manter os originais", False), ("Cancelar", None)):
            def press(box, label=label):
                next(b for b in box.buttons() if b.text() == label).click()
            with mock.patch.object(QMessageBox, "exec", press):
                self.assertIs(self.A.confirm_replace(ws, "t", "x"), answer)
        ws.clear()
        self.assertEqual((ws.go.text(), ws.go.styleSheet()), ("Processar vídeos marcados", self.A.tema.button(self.A.BLUE)))

    def test_legenda_com_defeito(self):
        from apposoflix import fixes
        f = [C.Found(Path("a.mkv"), "maquina", "a mesma fala 171 vezes seguidas",
                     fix=Track("subtitle", stream=2, language="por"))]
        bad = Track("subtitle", stream=2, language="por", keep=False)
        new = Track("subtitle", path=Path("n.srt"), language="pt-br")
        self.assertEqual(fixes.state(f, [bad], True)[1][0][0], "legenda")
        bad.keep = True
        self.assertEqual(fixes.state(f, [bad], True)[1][0][0], "legenda")        # a própria ruim não conta
        self.assertEqual(fixes.state(f, [bad, new], True), (["legenda com defeito trocada"], []))
        # completa, mas marcada como forçada: vale; uma forçada de verdade, não
        new.forced, new.path = True, self.root / "cheia.srt"
        new.path.write_text("\n\n".join(f"{i}\n00:00:{i:02d},000 --> 00:00:{i:02d},900\noi {i}" for i in range(1, 11)))
        self.assertEqual(fixes.state(f, [bad, new], True, duration=60)[1], [])
        self.assertEqual(fixes.state(f, [bad, new], True, duration=1800)[1][0][0], "legenda")

    def test_legenda_solta_com_defeito_nao_e_para_juntar(self):
        video, sub = self.season / "Teste S01E04.mkv", self.season / "Teste S01E04.pt-BR.srt"
        sub.write_text(re.sub(r"(?m)^olá.*$", "eu queria que fosse outra", self.pt))
        w = self.window()
        w.check_files([video])
        self.wait(lambda: w.checker.scan is None and w.ws.episodes)
        self.settled(w.ws)
        self.assertEqual(self.kinds(w.checker), {"S01E04": ["maquina", "nomes"]})
        ep = w.ws.episodes[0]
        self.assertEqual([t.keep for t in ep.tracks if t.external], [False])
        self.assertEqual(self.status(w.ws, "E04"), "⚠ falta trocar a legenda automática com defeito")
        self.assertFalse(ep.checked)

    def test_parar(self):
        w = self.window()
        w._checker().run([self.season])
        c = w.checker
        c.stop()
        self.wait(lambda: c.scan is None)
        self.assertIn("Parado", c.note.text())
        self.assertFalse(w.ws.episodes)                                  # parado no meio não abre a aba sozinho
        c.run([self.root / "sumiu"])
        self.assertIn("Não achei", c.note.text())

    def test_nome_do_programa_nas_opcoes(self):
        self.addCleanup(library.set_program, "jellyfin")
        w = self.window()
        box = w.ws.out_mode
        self.assertIn("Pastas do Jellyfin", [box.itemText(i) for i in range(box.count())])
        w._media_found(["plex"])
        self.assertIn("Biblioteca do Plex", [box.itemText(i) for i in range(box.count())])
        self.assertIn("Padrão do Plex", w.ws.name_mode.itemText(1))

    def test_menu_abas(self):
        w = self.window()
        new, close = w.tabs_btn.menu().actions()
        self.assertEqual(w.ws.go.text(), "Processar vídeos marcados")
        self.assertEqual((new.text(), close.text()), ("Nova aba", "Fechar todas as abas"))
        new.trigger()
        w.ws.add_paths([self.season / "Teste S01E01.mkv"])
        new.trigger()
        self.wait(lambda: not any(ws.busy() for ws in w.workspaces()))
        self.assertEqual(len(w.workspaces()), 3)
        one = w.workspaces()[1]
        one._mark(one.episodes[0])
        self.assertEqual(one.go.text(), "Processar vídeo marcado")
        old = w.workspaces()
        with mock.patch.object(self.A, "confirm_loss", return_value=False) as ask:
            close.trigger()
        self.assertEqual((ask.call_count, w.workspaces()), (1, old))                  # uma pergunta só; desistiu: nada fecha
        with mock.patch.object(self.A, "confirm_loss", return_value=True):
            close.trigger()
        self.assertEqual(len(w.workspaces()), 1)
        self.assertFalse(w.ws in old or w.ws.episodes)

    def test_botao_direito_na_aba(self):
        w = self.window()
        first, second = w.ws, w.new_tab()
        seen = []

        class Menu(self.A.QMenu):
            def exec(self, *_):
                seen.append([a.text() for a in self.actions()])
                next(a for a in self.actions() if a.text() == "Fechar esta aba").trigger()
        bar = w.tabs.tabBar()
        with mock.patch.object(self.A, "QMenu", Menu):
            bar.customContextMenuRequested.emit(bar.tabRect(0).center())
        self.assertEqual(seen, [["Nova aba", "Fechar esta aba", "Fechar todas as abas"]])
        self.assertEqual(w.workspaces(), [second])                       # fechou a clicada, não a que estava aberta
        self.assertIsNot(first, second)

    def test_botao_abrir(self):
        w = self.window()
        self.assertEqual([a.text() for a in w.check_btn.menu().actions()], ["Biblioteca do Jellyfin…", "Uma pasta…", "Um ou mais arquivos…"])
        self.assertEqual([a.text() for a in w.open_btn.menu().actions() if a.isVisible()], ["Abrir pasta", "Várias pastas", "Adicionar arquivos", "", "Histórico e desfazer…"])
        with mock.patch.object(self.A.Workspace, "open_folder") as opened:
            w.open_btn.click()
        opened.assert_called_once()


if __name__ == "__main__":
    unittest.main()
