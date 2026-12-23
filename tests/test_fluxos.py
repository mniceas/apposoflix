"""Fluxos completos na aba, com vídeos sintéticos de verdade: abrir → ajustar → processar → conferir o arquivo gerado.

Um teste por jeito de salvar, formato, troca do original, arquivo que já existe, etc. Nomes inventados."""
import unittest
from pathlib import Path

from tests.harness import Bench, sub, video

from apposoflix.probe import probe


def tracks_of(path: Path):
    info = probe(path)
    return [(s.kind, s.language, s.default, s.forced) for s in info.streams if s.kind in ("audio", "subtitle")]


class FluxosTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()
        r = self.b.root
        self.season = r / "Downloads" / "Mirante" / "Season 01"
        for n in (1, 2):
            video(self.season / f"Mirante S01E0{n}.mkv")
            sub(self.season / f"Mirante - 1x0{n} [WEB].pt-BR.srt")

    def open(self, *paths):
        self.ws.add_paths([str(p) for p in paths])
        self.b.idle(self.ws)
        return self.ws.episodes

    def process(self):
        self.ws.start()
        self.b.idle(self.ws, 60)

    def set_mode(self, mode, folder=None):
        ws = self.ws
        ws.out_mode.setCurrentIndex(ws.out_mode.findData(mode))
        if folder is not None:
            ws.mode_dirs[mode] = str(folder)
            ws.out_dir.setText(str(folder))
        ws._refresh_output_rows()

    # ------------------------------------------------------------------ o básico

    def test_temporada_na_mesma_pasta(self):
        eps = self.open(self.season.parent)
        self.assertEqual(len(eps), 2)
        self.assertTrue(all(ep.checked for ep in eps), "ganharam legenda: marcados")
        self.set_mode("same")
        self.process()
        for ep in eps:
            out = Path(ep.done_output)
            self.assertTrue(out.is_file(), ep.status)
            got = tracks_of(out)
            self.assertEqual([t[:2] for t in got], [("audio", "eng"), ("audio", "por"), ("subtitle", "eng"), ("subtitle", "por")])
            self.assertTrue(ep.pair.video.exists(), "original fica")
        self.assertEqual(self.b.trashed, [])

    # ------------------------------------------------------------------ jeitos de salvar

    def test_pasta_nova_junto_do_video(self):
        eps = self.open(self.season)
        self.set_mode("subfolder")
        self.process()
        for ep in eps:
            out = Path(ep.done_output)
            self.assertTrue(out.is_file(), ep.status)
            self.assertNotEqual(out.parent, self.season)
            self.assertEqual(out.parent.parent, self.season)

    def test_outra_pasta_recria_as_subpastas(self):
        target = self.b.root / "Saída"
        eps = self.open(self.season.parent)
        self.set_mode("custom", target)
        self.process()
        for ep in eps:
            out = Path(ep.done_output)
            self.assertTrue(out.is_file(), ep.status)
            self.assertTrue(out.is_relative_to(target), out)

    def test_pastas_do_jellyfin_junto_do_video(self):
        eps = self.open(self.season.parent)
        self.set_mode("library_here")
        self.process()
        outs = sorted(Path(ep.done_output) for ep in eps)
        self.assertEqual([o.name for o in outs], ["Mirante S01E01.mkv", "Mirante S01E02.mkv"])
        self.assertEqual(outs[0].parent.name, "Season 01")
        self.assertEqual(outs[0].parent.parent.name, "Mirante (2024) [tmdbid-9001]")

    def libraries(self):
        from apposoflix.config import save_libraries
        from apposoflix.shelves import Shelf
        lib = self.b.root / "JELLY"
        for n in ("Séries", "Filmes", "Animes"):
            (lib / n).mkdir(parents=True, exist_ok=True)
        save_libraries(self.ws.settings, [Shelf(lib / "Séries", "serie"), Shelf(lib / "Filmes", "filme"),
                                          Shelf(lib / "Animes", "anime")])
        return lib

    def test_biblioteca_automatica_manda_cada_um_para_a_sua(self):
        lib = self.libraries()
        movie = video(self.b.root / "Downloads" / "Nora.Vidal.2001.1080p.WEB-DL.mkv")
        sub(movie.with_suffix(".srt"))
        eps = self.open(self.season.parent, movie)
        self.set_mode("library")
        self.assertEqual(self.ws.shelf.currentText(), "Automática")
        self.process()
        outs = {Path(ep.done_output).relative_to(lib).as_posix() for ep in eps}
        self.assertEqual(outs, {"Séries/Mirante (2024) [tmdbid-9001]/Season 01/Mirante S01E01.mkv",
                                "Séries/Mirante (2024) [tmdbid-9001]/Season 01/Mirante S01E02.mkv",
                                "Filmes/Nora Vidal (2001) [tmdbid-9003]/Nora Vidal (2001).mkv"})

    def test_biblioteca_errada_escolhida_a_mao(self):
        lib = self.libraries()
        movie = video(self.b.root / "Downloads" / "Nora.Vidal.2001.1080p.WEB-DL.mkv")
        eps = self.open(movie)
        self.set_mode("library")
        self.ws.shelf.setCurrentIndex(self.ws.shelf.findData(str(lib / "Séries")))
        self.ws._shelf_picked(0)
        self.ws.table.selectRow(0)
        self.b.app.processEvents()
        self.assertIn("vai para “Filmes”", self.ws.shelf_note.text())
        eps[0].checked = True
        self.process()
        self.assertTrue(Path(eps[0].done_output).is_relative_to(lib / "Filmes"), eps[0].done_output)

    # ------------------------------------------------------------------ formato, original, legendas usadas

    def test_mp4(self):
        eps = self.open(self.season)
        self.ws.container.setCurrentIndex(self.ws.container.findData("mp4"))
        self.set_mode("same")
        self.process()
        out = Path(eps[0].done_output)
        self.assertEqual(out.suffix, ".mp4")
        info = probe(out)
        self.assertEqual([s.codec for s in info.streams if s.kind == "subtitle"], ["mov_text", "mov_text"])

    def test_trocar_o_original_e_mandar_legendas_para_a_lixeira(self):
        eps = self.open(self.season)
        originals = [ep.pair.video for ep in eps]
        subs = [s.path for ep in eps for s in ep.pair.subtitles]
        self.set_mode("same")
        self.ws.replace.setChecked(True)
        self.ws.trash_subs.setChecked(True)
        statuses = [ep.status for ep in eps]
        self.process()                                     # a pergunta da lixeira fecha sem resposta = Não
        self.assertEqual([ep.status for ep in eps], statuses, "cancelou: nada fica “na fila”")
        self.assertEqual(self.b.trashed, [])
        self.b.answer(lambda box: box.button(box.StandardButton.Yes).click())
        self.process()
        for ep, orig in zip(eps, originals):
            out = Path(ep.done_output)
            self.assertTrue(out.is_file())
            self.assertEqual(out.parent, orig.parent)
            self.assertEqual(len(tracks_of(out)), 4)
        self.assertEqual(sorted(self.b.trashed), sorted(originals + subs))
        self.assertFalse(list(self.season.glob("*apposoflix-tmp*")))

    def test_arquivo_ja_existe_pular_e_substituir(self):
        eps = self.open(self.season)
        self.set_mode("library_here")
        self.process()
        first = {Path(ep.done_output): Path(ep.done_output).stat().st_mtime_ns for ep in eps}
        for ep in eps:
            ep.checked = True
        self.b.answer(self.b.button("Pular esses"))
        self.process()
        self.assertTrue(all(ep.skipped for ep in eps))
        self.assertEqual({p: p.stat().st_mtime_ns for p in first}, first)
        for ep in eps:
            ep.checked, ep.skipped = True, False
        self.b.answer(self.b.button("Substituir"))
        self.process()
        self.assertTrue(all(p.stat().st_mtime_ns != t for p, t in first.items()))

    # ------------------------------------------------------------------ mexer nas faixas

    def cell(self, row, col, cls):
        w = self.ws.tracks.cellWidget(row, col)
        return w if isinstance(w, cls) else w.findChild(cls)

    def row_of(self, kind, lang):
        ep = self.ws.current
        return self.ws._first_track() + next(i for i, t in enumerate(ep.tracks) if t.kind == kind and t.language == lang)

    def test_editar_faixas_e_aplicar_a_todos(self):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit
        from apposoflix import app as A
        eps = self.open(self.season)
        self.ws.table.selectRow(0)
        self.b.app.processEvents()
        r = self.row_of("audio", "eng")
        self.cell(r, A.T_KEEP, QCheckBox).setChecked(False)                  # tira o áudio inglês
        r = self.row_of("audio", "pt-br")
        self.cell(r, A.T_DEFAULT, QCheckBox).setChecked(True)                # português padrão
        r = self.row_of("subtitle", "eng")
        lang = self.cell(r, A.T_LANG, QComboBox)
        lang.setCurrentIndex(lang.findData("spa"))                            # a "inglesa" era espanhol
        r = self.row_of("subtitle", "spa")
        title = self.cell(r, A.T_TITLE, QLineEdit)
        title.setText("Espanhol")
        title.editingFinished.emit()
        self.b.answer(lambda box: box.button(box.StandardButton.Yes).click())
        self.ws.apply_to_all()
        self.set_mode("same")
        self.process()
        for ep in eps:
            info = probe(Path(ep.done_output))
            audio = [(s.language, s.default) for s in info.streams if s.kind == "audio"]
            subs = [(s.language, s.title) for s in info.streams if s.kind == "subtitle"]
            self.assertEqual(audio, [("por", True)], ep.pair.video.name)
            self.assertIn(("spa", "Espanhol"), subs, ep.pair.video.name)

    def test_manter_so_alguns_idiomas_em_todos(self):
        from apposoflix.app import KeepDialog
        eps = self.open(self.season)
        self.ws.table.selectRow(0)

        def choose(dlg):
            self.assertIsInstance(dlg, KeepDialog)
            for kind in ("audio", "subtitle"):
                dlg.boxes[kind]["eng"].setChecked(False)
            dlg.all.setChecked(True)
            dlg.accept()
        self.b.answer(choose)
        self.ws.keep_languages_dialog()
        self.set_mode("same")
        self.process()
        for ep in eps:
            langs = {s.language for s in probe(Path(ep.done_output)).streams if s.kind in ("audio", "subtitle")}
            self.assertNotIn("eng", langs, ep.pair.video.name)
            self.assertIn("por", langs)

    def test_remover_legenda_de_todos(self):
        eps = self.open(self.season)
        self.ws.table.selectRow(0)
        t = next(t for t in self.ws.current.tracks if t.kind == "subtitle" and not t.external)
        self.b.answer(lambda box: box.accept())
        self.ws.remove_track_all(t)
        self.set_mode("same")
        self.process()
        for ep in eps:
            subs = [s.language for s in probe(Path(ep.done_output)).streams if s.kind == "subtitle"]
            self.assertEqual(subs, ["por"], ep.pair.video.name)

    def test_nome_editado_a_mao(self):
        eps = self.open(self.season)
        self.ws.table.selectRow(0)
        self.ws.t_name.setText("Meu nome")
        self.ws.t_name.editingFinished.emit()
        self.set_mode("same")
        self.process()
        self.assertEqual(Path(eps[0].done_output).name, "Meu nome.mkv")
        self.assertNotEqual(Path(eps[1].done_output).name, "Meu nome.mkv")

    # ------------------------------------------------------------------ legendas chegando depois

    def test_arrastar_so_legendas_para_os_videos_abertos(self):
        w = self.b.window()
        folder = self.b.root / "Outra"
        for n in (1, 2):
            video(folder / f"Mirante S01E0{n}.mkv")
        w.ws.add_paths([str(folder)])
        self.b.idle(w.ws)
        self.assertTrue(all(len(ep.pair.subtitles) == 0 for ep in w.ws.episodes))
        extra = [sub(self.b.root / "soltas" / f"mirante.s01e0{n}.eng.srt", "1\n00:00:00,500 --> 00:00:01,000\nHi\n") for n in (1, 2)]
        from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
        from PySide6.QtGui import QDropEvent
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(p)) for p in extra])
        w.dropEvent(QDropEvent(QPointF(10, 10), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
        self.b.idle(w.ws)
        self.assertEqual(len(w.ws.episodes), 2, "não abre vídeo novo nem duplica")
        for ep in w.ws.episodes:
            self.assertEqual(sum(1 for t in ep.tracks if t.external), 1, ep.pair.video.name)

    def test_fechar_avisa_so_o_que_falta(self):
        w = self.b.window()
        w.ws.add_paths([str(self.season)])
        self.b.idle(w.ws)
        self.b.answer(lambda box: box.reject())
        self.assertFalse(w._may_quit(), "pergunta e Cancelar segura")
        w.ws.out_mode.setCurrentIndex(w.ws.out_mode.findData("same"))
        w.ws.start()
        self.b.idle(w.ws, 60)
        n = len(self.b.dialogs)
        self.assertTrue(w._may_quit())
        self.assertEqual(len(self.b.dialogs), n, "tudo processado: fecha sem perguntar")
