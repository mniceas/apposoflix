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


if __name__ == "__main__":
    unittest.main()
