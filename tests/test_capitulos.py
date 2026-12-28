"""Capítulos do vídeo: aparecem nas faixas e dá para levar ou tirar."""
import unittest
import unittest.mock
from pathlib import Path

from tests.harness import Bench, ffmpeg, video

from apposoflix.probe import probe


def with_chapters(path: Path, names=("", "")) -> Path:
    plain = video(path.with_name("sem-capitulos.mkv"))
    meta = path.with_suffix(".txt")
    meta.write_text(";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={i * 1000}\nEND={(i + 1) * 1000}\n" + (f"title={n}\n" if n else "") for i, n in enumerate(names)))
    ffmpeg("-i", plain, "-i", meta, "-map", "0", "-map_chapters", "1", "-c", "copy", path)
    plain.unlink()
    meta.unlink()
    return path


class CapitulosTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()
        self.dir = self.b.root / "Downloads" / "Mirante" / "Season 01"

    def open(self):
        self.ws.add_paths([str(self.dir)])
        self.b.idle(self.ws)
        self.ws.table.selectRow(0)
        self.b.idle(self.ws)
        return self.ws.episodes

    def last_row(self):
        from apposoflix import app as A
        t = self.ws.tracks
        r = t.rowCount() - 1
        return t.item(r, A.T_KIND).text(), t.cellWidget(r, A.T_TITLE)

    def box(self):
        from PySide6.QtWidgets import QCheckBox
        from apposoflix import app as A
        t = self.ws.tracks
        return t.cellWidget(t.rowCount() - 1, A.T_KEEP).findChild(QCheckBox)

    def process(self, ep):
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("same"))
        ep.checked = True
        self.ws.start()
        self.b.idle(self.ws, 60)
        self.assertTrue(ep.done_output, ep.status)
        return probe(ep.done_output)

    def test_aparecem_e_vao_junto(self):
        with_chapters(self.dir / "Mirante S01E01.mkv")
        ep = self.open()[0]
        kind, name = self.last_row()
        self.assertEqual(kind, "Capítulos")
        self.assertIn("2 capítulos, sem nome", name.toolTip() + self.ws.tracks.cellWidget(self.ws.tracks.rowCount() - 1, 3).text())
        self.assertEqual(self.process(ep).chapters, [(0.0, ""), (1.0, "")])

    def test_desmarcar_tira(self):
        with_chapters(self.dir / "Mirante S01E01.mkv", ("Abertura", "Final"))
        ep = self.open()[0]
        self.assertIn("0:00:01 Final", self.last_row()[1].toolTip())
        self.box().click()
        self.b.idle(self.ws)
        self.assertFalse(self.box().isChecked())
        self.assertTrue(ep.checked, "mexeu: entra no processamento")
        self.assertEqual(self.process(ep).chapters, [])

    def test_video_sem_capitulos_nao_tem_a_linha(self):
        video(self.dir / "Mirante S01E01.mkv")
        self.open()
        self.assertNotEqual(self.last_row()[0], "Capítulos")

    def test_tirar_capitulos_nao_e_so_etiqueta(self):
        from apposoflix.plan import Options, build, tracks_from
        info = probe(with_chapters(self.dir / "Mirante S01E01.mkv"))
        opt = Options(replace_original=True, tags_in_place=True)
        self.assertIsNotNone(build(info, tracks_from(info), opt).tags)
        self.assertIsNone(build(info, tracks_from(info), opt, chapters=False).tags)

    def test_botao_direito_em_todos(self):
        from PySide6.QtCore import QPoint
        from apposoflix import app as A
        for n in (1, 2):
            with_chapters(self.dir / f"Mirante S01E0{n}.mkv")
        video(self.dir / "Mirante S01E03.mkv")
        eps = self.open()

        class Menu(A.QMenu):
            def exec(self, *_):
                next(a for a in self.actions() if a.text() == "Remover os capítulos de todos os vídeos da aba").trigger()
        t = self.ws.tracks
        with unittest.mock.patch.object(A, "QMenu", Menu), \
                unittest.mock.patch.object(t, "rowAt", lambda _y: t.rowCount() - 1):
            self.ws._track_menu(QPoint(5, 5))
        self.b.idle(self.ws)
        self.assertEqual([ep.chapters for ep in eps], [False, False, True])
        self.assertIn("removidos de 2 vídeos", self.ws.hint.text())

    def test_aplicar_a_todos_leva_a_escolha(self):
        for n in (1, 2):
            with_chapters(self.dir / f"Mirante S01E0{n}.mkv")
        eps = self.open()
        self.ws.keep_chapters([eps[0]], False)
        from apposoflix import app as A
        with unittest.mock.patch.object(A.QMessageBox, "question", lambda *a, **k: A.QMessageBox.Yes):
            self.ws.apply_to_all()
        self.assertFalse(eps[1].chapters)

    # ---------------------------------------------------------------- editar

    def edit(self, ep, use):
        """Abre a janela, usa e confirma."""
        from PySide6.QtWidgets import QDialog
        from apposoflix import app as A

        def run(dlg):
            use(dlg)
            dlg.accept()
            return QDialog.Accepted
        with unittest.mock.patch.object(A.ChaptersDialog, "exec", run):
            self.ws.edit_chapters(ep)

    def test_editar_nomes_e_tempos(self):
        with_chapters(self.dir / "Mirante S01E01.mkv", ("Intro", "Part 01"))
        ep = self.open()[0]

        def use(d):
            d.pt.click()
            d.table.item(1, 0).setText("0:00:01,25")
            d.table.item(1, 1).setText("Farol; a = b # c")
        self.edit(ep, use)
        self.assertIn("editados", self.ws.tracks.cellWidget(self.ws.tracks.rowCount() - 1, 3).full)
        self.assertTrue(ep.checked)
        self.assertEqual(self.process(ep).chapters, [(0.0, "Abertura"), (1.25, "Farol; a = b # c")])

    def test_criar_num_video_sem_capitulos(self):
        video(self.dir / "Mirante S01E01.mkv")
        ep = self.open()[0]

        def use(d):
            d._add()
            d.table.item(0, 1).setText("Começo")
            d._add()
            d.table.item(1, 1).setText("Fim")
        self.edit(ep, use)
        self.assertEqual(self.last_row()[0], "Capítulos")
        self.assertEqual(self.process(ep).chapters, [(0.0, "Começo"), (1.0, "Fim")])

    def test_editar_em_mp4(self):
        with_chapters(self.dir / "Mirante S01E01.mkv", ("Intro", "Credits"))
        ep = self.open()[0]
        self.ws.container.setCurrentIndex(self.ws.container.findData("mp4"))
        self.edit(ep, lambda d: d.pt.click())
        self.assertEqual([n for _, n in self.process(ep).chapters], ["Abertura", "Créditos"])

    def test_nomes_nos_outros_videos(self):
        with_chapters(self.dir / "Mirante S01E01.mkv", ("Intro", "Farol"))
        with_chapters(self.dir / "Mirante S01E02.mkv", ("Recap", "Farol"))
        video(self.dir / "Mirante S01E03.mkv")
        a, b, c = self.open()

        def use(d):
            d.pt.click()
            d.table.item(1, 1).setText("O farol")
            d.all.setChecked(True)
        self.edit(a, use)
        self.assertEqual(b.marks, [(0.0, "Recapitulação"), (1.0, "O farol")])
        self.assertEqual((c.marks, c.edited_marks), ([], None))
        self.assertIn("mais 1 vídeo", self.ws.hint.text())

    def test_tempo_errado_nao_deixa_confirmar_e_voltar_ao_arquivo(self):
        from PySide6.QtWidgets import QDialogButtonBox
        with_chapters(self.dir / "Mirante S01E01.mkv", ("Intro", "Credits"))
        ep = self.open()[0]

        def use(d):
            ok = d.box.button(QDialogButtonBox.Ok)
            for bad, why in (("abc", "não é um tempo"), ("0:10:00", "passa do fim"), ("0:00:00", "dois capítulos")):
                d.table.item(1, 0).setText(bad)
                self.assertFalse(ok.isEnabled(), bad)
                self.assertIn(why, d.note.text())
            d.back.click()
            self.assertTrue(ok.isEnabled())
        self.edit(ep, use)
        self.assertIsNone(ep.edited_marks)

    def test_tempos_e_nomes(self):
        from apposoflix import chapters as C
        for text, want in (("1:02:05,5", 3725.5), ("22:18", 1338), ("90", 90), ("0:22:18.450", 1338.45), ("1:75", None), ("x", None), ("", None)):
            self.assertEqual(C.seconds(text), want, text)
        self.assertEqual((C.clock(1338.45), C.clock(0), C.clock(59.9996)), ("0:22:18,450", "0:00:00", "0:01:00"))
        for old, new in (("Intro", "Abertura"), ("OP", "Abertura"), ("Credits", "Créditos"), ("Part 01", "Parte 1"), ("part b", "Parte B"),
                         ("Recap", "Recapitulação"), ("The Intro of Fear", "The Intro of Fear"), ("Parte 1", "Parte 1")):
            self.assertEqual(C.portuguese(old), new)


if __name__ == "__main__":
    unittest.main()
