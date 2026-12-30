"""Fluxos completos das partes "inteligentes": Verificar, buscar legendas, sincronizar, traduzir, transcrever,
comprimir, corrigir a identificação e as configurações. Vídeos sintéticos, serviços de mentira, nomes inventados."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from tests.harness import Bench, ffmpeg, sub, video

from apposoflix.probe import probe


def srt(lines, shift=0.0, text="Fala {n}"):
    """lines falas com intervalos irregulares (como numa legenda de verdade), deslocadas de shift segundos."""
    import random
    rnd = random.Random(7)
    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    out, t = [], 1.0
    for n in range(1, lines + 1):
        dur = rnd.uniform(0.8, 2.5)
        out.append(f"{n}\n{ts(t + shift)} --> {ts(t + dur + shift)}\n{text.format(n=n)}\n\n")
        t += dur + rnd.uniform(0.3, 3.5)
    return "".join(out)


def long_video(path: Path, lines=40):
    """Vídeo de 2 min com legenda inglesa embutida de verdade (para a sincronia ter o que comparar)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ref = path.parent / "_ref.srt"
    ref.write_text(srt(lines, text="Line {n} here"))
    ffmpeg("-f", "lavfi", "-i", "color=s=64x36:r=2:d=130", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=130", "-i", ref,
           "-map", "0", "-map", "1", "-map", "2", "-c:v", "mpeg4", "-c:a", "aac", "-b:a", "16k", "-c:s", "srt",
           "-metadata:s:a:0", "language=eng", "-metadata:s:s:0", "language=eng", "-shortest", path)
    ref.unlink()
    return path


# ------------------------------------------------------------------ OpenSubtitles de mentira

class FakeOS(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        FakeOS.seen.append(self.path)
        if "/subtitles" in self.path:
            item = lambda fid, lang, rel, dl: {"attributes": {  # noqa: E731
                "language": lang, "release": rel, "moviehash_match": False, "download_count": dl, "fps": 0,
                "hearing_impaired": False, "foreign_parts_only": False, "files": [{"file_id": fid, "file_name": rel + ".srt"}]}}
            return self._send(200, {"data": [item(11, "pt-BR", "Mirante.S01E01.1080p.WEB", 500),
                                             item(12, "en", "Mirante.S01E01.1080p.WEB", 900)]})
        if "/infos/user" in self.path:
            return self._send(200, {"data": {"allowed_downloads": 20, "remaining_downloads": 19}})
        if self.path.startswith("/arquivo"):
            raw = srt(40, shift=2.5, text="Fala {n} aqui").encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
        FakeOS.seen.append(self.path)
        if self.path.endswith("/download"):
            port = self.server.server_address[1]
            return self._send(200, {"link": f"http://127.0.0.1:{port}/arquivo/{body.get('file_id')}.srt", "remaining": 18})
        self._send(200, {"token": "t", "user": {"allowed_downloads": 20}})


class FakeOSOther(FakeOS):
    """Site sem nada nos seus idiomas: a obra só tem 2 legendas, em espanhol da América Latina ("ea"), episódios 7 e 8."""
    def do_GET(self):
        FakeOS.seen.append(self.path)
        if "/subtitles" in self.path:
            if "languages=" in self.path:
                return self._send(200, {"data": [], "total_count": 0, "total_pages": 1})
            item = lambda fid, ep: {"attributes": {  # noqa: E731
                "language": "ea", "release": f"Mirante.E0{ep}", "files": [{"file_id": fid, "file_name": "x.srt"}],
                "feature_details": {"parent_tmdb_id": 9001, "parent_title": "Lighthouse Watch", "season_number": 1,
                                    "episode_number": ep}}}
            return self._send(200, {"data": [item(21, 7), item(22, 8)], "total_count": 2, "total_pages": 1})
        return super().do_GET()


class Fluxos2Test(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)

    def ws_with(self, *paths):
        ws = self.b.workspace()
        ws.add_paths([str(p) for p in paths])
        self.b.idle(ws)
        return ws

    def process(self, ws, mode="same"):
        ws.out_mode.setCurrentIndex(ws.out_mode.findData(mode))
        ws._refresh_output_rows()
        ws.start()
        self.b.idle(ws, 90)

    # ------------------------------------------------------------------ sincronia

    def test_legenda_atrasada_e_sincronizada_pela_outra(self):
        folder = self.b.root / "Mirante" / "Season 01"
        long_video(folder / "Mirante S01E01.mkv")
        sub(folder / "Mirante S01E01.pt-BR.srt", srt(40, shift=2.5, text="Fala {n} aqui"))
        ws = self.ws_with(folder)
        ep = ws.episodes[0]
        t = next(t for t in ep.tracks if t.external)
        self.assertAlmostEqual(t.offset, -2.5, delta=0.15, msg="a legenda nova é sincronizada sozinha ao entrar")
        self.process(ws)
        self.assertTrue(Path(ep.done_output).is_file(), ep.status)
        cues = [(c.start, c.text) for c in __import__("apposoflix.transcribe", fromlist=["x"]).parse_srt(
            __import__("subprocess").run(["ffmpeg", "-v", "error", "-i", ep.done_output, "-map", "0:s:1", "-f", "srt", "-"],
                                         capture_output=True, text=True).stdout)]
        first = next(c for c in cues if c[1] == "Fala 1 aqui")
        self.assertAlmostEqual(first[0], 1.0, delta=0.1, msg="no vídeo novo a legenda já sai no tempo certo")

    # ------------------------------------------------------------------ busca de legendas

    def test_buscar_baixar_e_sincronizar(self):
        from apposoflix import opensubs
        srv = HTTPServer(("127.0.0.1", 0), FakeOS)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        base = f"http://127.0.0.1:{srv.server_address[1]}/api/v1/"
        p = mock.patch.object(opensubs.OpenSubtitles.__init__, "__defaults__", (base, opensubs.USER_AGENT))
        p.start()
        self.addCleanup(p.stop)
        folder = self.b.root / "Mirante" / "Season 01"
        long_video(folder / "Mirante S01E01.mkv")
        ws = self.ws_with(folder)
        ws.settings.setValue("opensubtitles/chave", "chave-de-teste")
        ws.settings.setValue("idiomas/legendas", "pt-br")
        chosen = []

        def accept(dlg):
            chosen.append(dlg.chosen())
            dlg.accept()
        self.b.answer(accept)
        ws.search_online()
        self.b.idle(ws, 60)
        self.assertTrue(chosen and chosen[0], f"a janela da busca não veio com uma escolhida: {self.b.dialogs}")
        ep = ws.episodes[0]
        got = [t for t in ep.tracks if t.external]
        self.assertEqual(len(got), 1, ep.status)
        self.assertEqual(got[0].language, "pt-br")
        self.assertAlmostEqual(got[0].offset, -2.5, delta=0.15, msg="baixada sem hash: sincronizada")
        self.assertTrue(ep.checked)
        self.assertTrue(any(s.endswith("/download") for s in FakeOS.seen))

    def test_busca_e_download_pelo_subdl(self):
        """Só com a chave do SubDL (sem OpenSubtitles): a busca acha a legenda do episódio dentro do pacote da temporada,
        baixa, sincroniza e põe no vídeo. Com as duas chaves, os resultados vêm juntos."""
        from apposoflix import opensubs, subdl
        from tests.test_contas import GOOD, FakeSubDL
        srv = HTTPServer(("127.0.0.1", 0), FakeSubDL)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        base = f"http://127.0.0.1:{srv.server_address[1]}/"
        for p in (mock.patch.object(subdl.SubDL.__init__, "__defaults__", (base, 15)),
                  mock.patch.object(subdl, "DL", base.rstrip("/"))):
            p.start()
            self.addCleanup(p.stop)
        folder = self.b.root / "Mirante" / "Season 01"
        long_video(folder / "Mirante S01E03.mkv")
        ws = self.ws_with(folder)
        ws.settings.setValue("subdl/chave", GOOD)
        ws.settings.setValue("idiomas/legendas", "pt-br")
        seen = {}

        def accept(dlg):
            seen["title"] = dlg.windowTitle()
            seen["chosen"] = dlg.chosen()
            dlg.accept()
        self.b.answer(accept)
        ws.search_online()
        self.b.idle(ws, 60)
        self.assertEqual(seen.get("title"), "Legendas encontradas na internet")
        (ep, res), = seen["chosen"]
        self.assertEqual((res.source, res.language), ("SubDL", "pt-br"))
        got = [t for t in ep.tracks if t.external]
        self.assertEqual(len(got), 1, ep.status)
        self.assertIn("[SubDL ", got[0].path.name)
        self.assertEqual(got[0].language, "pt-br")
        self.assertTrue(any(s.startswith("/subtitle/pk/ep3") for s in FakeSubDL.seen), "baixou só o arquivo do episódio")
        from PySide6.QtCore import QStandardPaths
        cached = list((Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "buscas").glob("*.json"))
        self.assertTrue(cached)
        for f in cached:
            self.assertNotIn(GOOD, f.read_text(), "a chave do SubDL não vai para o cache")

        # com as duas chaves: OpenSubtitles e SubDL juntos na mesma janela
        os_srv = HTTPServer(("127.0.0.1", 0), FakeOS)
        threading.Thread(target=os_srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (os_srv.shutdown(), os_srv.server_close()))
        p = mock.patch.object(opensubs.OpenSubtitles.__init__, "__defaults__",
                              (f"http://127.0.0.1:{os_srv.server_address[1]}/api/v1/", opensubs.USER_AGENT))
        p.start()
        self.addCleanup(p.stop)
        ws.settings.setValue("opensubtitles/chave", "chave-de-teste")
        sources = []

        def look(dlg):
            from PySide6.QtWidgets import QTreeWidgetItemIterator
            it = QTreeWidgetItemIterator(dlg.tree)
            while it.value():
                sources.append(it.value().text(0))
                it += 1
            dlg.reject()
        self.b.answer(look)
        ws.search_online(force=True)
        self.b.idle(ws, 60)
        text = " | ".join(sources)
        self.assertIn("SubDL", text)
        self.assertIn("downloads", text, "as do OpenSubtitles também")

    def test_busca_sem_nada_diz_o_que_o_site_tem(self):
        """Série chinesa: nada em português nem inglês. A janela diz o que existe e põe no campo o nome que o site usa."""
        from PySide6.QtWidgets import QLabel
        from apposoflix import opensubs
        srv = HTTPServer(("127.0.0.1", 0), FakeOSOther)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        base = f"http://127.0.0.1:{srv.server_address[1]}/api/v1/"
        p = mock.patch.object(opensubs.OpenSubtitles.__init__, "__defaults__", (base, opensubs.USER_AGENT))
        p.start()
        self.addCleanup(p.stop)
        folder = self.b.root / "Mirante" / "Season 01"
        long_video(folder / "Mirante S01E01.mkv")
        long_video(folder / "Mirante S01E08.mkv")
        ws = self.ws_with(folder)
        ws.settings.setValue("opensubtitles/chave", "chave-de-teste")
        ws.settings.setValue("idiomas/legendas", "pt-br,eng")
        seen = {}

        def look(dlg):
            seen["name"] = dlg.name.text()
            seen["labels"] = " | ".join(l.text() for l in dlg.findChildren(QLabel))
            seen["tree"] = [dlg.tree.topLevelItem(i).child(0).text(0) for i in range(dlg.tree.topLevelItemCount())]
            dlg.reject()
        self.b.answer(look)
        ws.search_online()
        self.b.idle(ws, 60)
        self.assertEqual(seen.get("name"), "Lighthouse Watch", "o nome que o site usa, não o título em português")
        self.assertIn("só 2 legendas, em: espanhol (episódios 7 e 8)", seen["labels"])
        self.assertIn("o site não tem nenhuma legenda deste episódio", seen["tree"][0])
        self.assertIn("o site tem deste episódio em espanhol", seen["tree"][1])
        self.assertEqual(sum("parent_tmdb_id" in s and "languages=" not in s for s in FakeOS.seen), 1, "uma consulta por obra")

    # ------------------------------------------------------------------ tradução e transcrição

    def fake_ai(self):
        from apposoflix import transcribe, translate
        from apposoflix.transcribe import Cue

        def fake_translate(cues, *a, progress=None, target="pt", **k):
            return [Cue(c.start, c.end, f"[{target}] " + c.text) for c in cues]

        def fake_transcribe(info, audio, dest, *a, **k):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(srt(30, text="Heard {n}"))
            return dest
        whisper = self.b.root / "whisper-cli"
        for p in (mock.patch.object(translate, "translate_cues", fake_translate),
                  mock.patch.object(translate, "installed_models", lambda *a, **k: ["translategemma:4b"]),
                  mock.patch.object(transcribe, "transcribe", fake_transcribe),
                  mock.patch.object(transcribe, "find_whisper", lambda: whisper),
                  mock.patch.object(transcribe, "find_model", lambda: whisper)):
            p.start()
            self.addCleanup(p.stop)

    def yes(self, box):
        from apposoflix.dialogos import MessageBox as QMessageBox
        if isinstance(box, QMessageBox) and box.button(QMessageBox.Yes):
            box.button(QMessageBox.Yes).click()
        elif isinstance(box, QMessageBox) and box.defaultButton():
            box.defaultButton().click()
        else:
            box.accept()

    def test_traduzir_a_legenda_inglesa_e_processar(self):
        self.fake_ai()
        folder = self.b.root / "Mirante" / "Season 01"
        long_video(folder / "Mirante S01E01.mkv")
        ws = self.ws_with(folder)
        ep = ws.episodes[0]
        eng = next(t for t in ep.tracks if t.kind == "subtitle")
        self.b.answer(self.yes, self.yes, self.yes)
        ws.translate([ep], eng)
        self.b.idle(ws, 60)
        pt = [t for t in ep.tracks if t.external and t.language.startswith("pt")]
        self.assertEqual(len(pt), 1, f"{ep.status} {self.b.dialogs}")
        self.assertIn("[pt] Line 1 here", pt[0].path.read_text())
        self.assertTrue(ep.checked)
        self.process(ws)
        langs = [s.language for s in probe(Path(ep.done_output)).streams if s.kind == "subtitle"]
        self.assertIn("por", langs)

    def test_gerar_legenda_pelo_audio_e_traduzir(self):
        self.fake_ai()
        folder = self.b.root / "Filmes"
        v = video(folder / "Nora.Vidal.2001.1080p.WEB-DL.mkv", subs=False)
        ws = self.ws_with(v)
        ep = ws.episodes[0]
        self.b.answer(self.yes, self.yes, self.yes)
        ws.transcribe([ep], then_translate=True)
        self.b.idle(ws, 60)
        kinds = [(t.language, t.keep) for t in ep.tracks if t.external]
        self.assertTrue(any(lang.startswith("pt") and keep for lang, keep in kinds), f"{kinds} {ep.status} {self.b.dialogs}")
        self.assertTrue(any(not keep for lang, keep in kinds), "a transcrição fica, desmarcada")

    def english_person(self):
        from apposoflix import naming
        p = mock.patch.object(naming, "PREFERRED", ["eng"])
        p.start()
        self.addCleanup(p.stop)

    def test_quem_fala_ingles_traduz_para_o_ingles(self):
        self.english_person()
        self.fake_ai()
        folder = self.b.root / "Mirante" / "Season 01"
        v = video(folder / "Mirante S01E01.mkv", subs=False, audio=("kor",))
        sub(v.with_suffix(".pt-BR.srt"), srt(30, text="Linha {n} aqui"))
        ws = self.ws_with(folder)
        ep = ws.episodes[0]
        self.assertIn("só legenda em português (dá para traduzir)", ws._info_cell(ep)[0] + ws._what_is_missing(ep))
        self.b.answer(self.yes, self.yes, self.yes)
        ws.translate([ep])
        self.b.idle(ws, 60)
        eng = [t for t in ep.tracks if t.external and t.language == "eng"]
        self.assertEqual(len(eng), 1, f"{ep.status} {self.b.dialogs}")
        self.assertTrue(eng[0].path.name.endswith("[tradução].en.srt"), eng[0].path)
        self.assertIn("[en] Linha 1 aqui", eng[0].path.read_text())
        self.assertIn("para inglês", self.b.dialogs[-1])
        self.assertEqual(ws._what_is_missing(ep), "pronto")

    def test_audio_em_ingles_so_transcreve(self):
        """Idioma principal inglês e áudio em inglês: a transcrição já é a legenda, e o Ollama nem precisa existir."""
        from apposoflix import translate
        self.english_person()
        self.fake_ai()
        v = video(self.b.root / "Filmes" / "Nora.Vidal.2001.1080p.WEB-DL.mkv", subs=False, audio=("eng",))
        ws = self.ws_with(v)
        ep = ws.episodes[0]
        self.b.answer(self.yes, self.yes)
        with mock.patch.object(translate, "installed_models", lambda *a, **k: []):
            ws.transcribe([ep], then_translate=True)
            self.b.idle(ws, 60)
        self.assertEqual([(t.language, t.keep) for t in ep.tracks if t.external], [("eng", True)], f"{ep.status} {self.b.dialogs}")
        self.assertNotIn("traduzida", " ".join(self.b.dialogs))

    def test_hindi_com_o_modelo_extra(self):
        """Com o extra instalado, o áudio em hindi é transcrito já em inglês; sem ele, segue o caminho comum e a janela avisa."""
        from apposoflix import transcribe
        self.fake_ai()
        common, calls = transcribe.transcribe, []

        def spy(info, audio, dest, *a, **k):
            calls.append((dest.name, k.get("english", False)))
            return common(info, audio, dest, *a, **k)
        for has in (False, True):
            v = video(self.b.root / f"Filmes{has}" / "Nora.Vidal.2001.1080p.WEB-DL.mkv", audio=("hin",), subs=False)
            ws = self.ws_with(v)
            ep = ws.episodes[0]
            self.b.answer(self.yes)
            with mock.patch.object(transcribe, "find_model", lambda name="", has=has: self.b.root / "m" if has or not name else None), \
                    mock.patch.object(transcribe, "transcribe", spy):
                ws.transcribe([ep], then_translate=True)
                self.b.idle(ws, 60)
            self.assertEqual("modelo opcional" in self.b.dialogs[-1], not has, self.b.dialogs)
            langs = {t.language: t.keep for t in ep.tracks if t.external}
            self.assertEqual(langs, {"eng" if has else "hin": False, "pt-br": True}, f"{ep.status} {self.b.dialogs}")
        self.assertEqual([c[1] for c in calls], [False, True])
        self.assertIn("[transcrição em inglês].en.srt", calls[1][0])

    # ------------------------------------------------------------------ Verificar

    def test_verificar_pasta_corrigir_e_reprocessar(self):
        from apposoflix.app import MainWindow
        lib = self.b.root / "JELLY" / "Séries" / "Mirante (2024) [tmdbid-9001]" / "Season 01"
        for n in (1, 2):
            video(lib / f"Mirante S01E0{n}.mkv", audio=("eng",))   # só legenda inglesa: falta a em português
        w = self.b.window()
        self.assertIsInstance(w, MainWindow)
        w._checker().run([lib])
        self.b.wait(lambda: w.checker.scan is None and len(w.workspaces()) and w.ws.episodes, 60, "a verificação")
        ws = w.ws
        self.b.idle(ws, 60)
        self.assertEqual(len(ws.episodes), 2, w.checker.note.text())
        self.assertTrue(ws.findings, "a aba abre no modo de correção")
        self.assertFalse(any(ep.checked for ep in ws.episodes), "nada pronto: nada marcado")
        subs = [sub(self.b.root / "Downloads" / f"mirante.s01e0{n}.pt-br.srt", srt(1, text="Oi")) for n in (1, 2)]
        ws.add_paths([str(s) for s in subs])
        self.b.idle(ws)
        self.assertTrue(all(ep.checked for ep in ws.episodes), "ganharam a legenda que faltava: prontos")
        self.b.answer(self.b.button("Substituir os originais"))
        ws.start()
        self.b.idle(ws, 90)
        for n in (1, 2):
            f = lib / f"Mirante S01E0{n}.mkv"
            self.assertIn("por", [s.language for s in probe(f).streams if s.kind == "subtitle"], f)
        self.assertEqual(len(self.b.trashed), 2 + 0, self.b.trashed)

    # ------------------------------------------------------------------ comprimir

    def test_comprimir_av1_no_processador(self):
        v = video(self.b.root / "Filmes" / "Nora.Vidal.2001.1080p.WEB-DL.mkv")
        ws = self.ws_with(v)
        ws.compress.setCurrentIndex(ws.compress.findData("compact"))
        if hasattr(ws, "encoder"):
            ws.encoder.setCurrentIndex(ws.encoder.findData("libsvtav1"))
        ws.episodes[0].checked = True
        self.process(ws)
        out = Path(ws.episodes[0].done_output)
        self.assertEqual([s.codec for s in probe(out).streams if s.kind == "video"], ["av1"], ws.episodes[0].status)
        self.assertEqual([s.codec for s in probe(out).streams if s.kind == "audio"], ["aac", "aac"], "áudio copiado")

    # ------------------------------------------------------------------ identificação errada, corrigida à mão

    def test_corrigir_serie_para_filme(self):
        from apposoflix.app import IdentifyDialog
        v = video(self.b.root / "Downloads" / "Kazemori 2 (1996).mkv")
        ws = self.ws_with(v)
        ep = ws.episodes[0]

        def pick(dlg):
            self.assertIsInstance(dlg, IdentifyDialog)
            dlg.kind.setCurrentIndex(dlg.kind.findData("filme"))
            self.b.wait(lambda: dlg.list.count() > 0, 5, "a busca do filme")
            dlg.list.setCurrentRow(0)
            dlg.accept()
        self.b.answer(pick)
        ws.table.selectRow(0)
        ws.identify_dialog()
        self.b.idle(ws)
        self.assertEqual(ep.ident.kind, "filme")
        self.assertIsNone(ep.pair.key)
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library_here"))
        ws._refresh_output_rows()
        out = ws.planned_output(ep)
        self.assertEqual((out.parent.name, out.name), ("Kazemori (1996) [tmdbid-9002]", "Kazemori (1996).mkv"))

    # ------------------------------------------------------------------ configurações

    def test_exportar_e_importar_configuracoes(self):
        from apposoflix import config
        from PySide6.QtCore import QSettings
        s = QSettings(str(self.b.root / "cfg" / "a.conf"), QSettings.IniFormat)
        s.setValue("idiomas/legendas", "pt-br,eng")
        s.setValue("opensubtitles/chave", "segredo")
        data = config.export_settings(s)
        self.assertNotIn("segredo", json.dumps(data), "chave não sai no arquivo exportado")
        t = QSettings(str(self.b.root / "cfg" / "b.conf"), QSettings.IniFormat)
        config.import_settings(t, data)
        self.assertEqual(config.subtitle_languages(t), ["pt-br", "eng"])


if __name__ == "__main__":
    unittest.main()
