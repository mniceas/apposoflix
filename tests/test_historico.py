"""Histórico: processar anota o que mudou no disco, e desfazer devolve tudo."""
import hashlib
import json
import os
import unittest
import unittest.mock
from pathlib import Path

from tests.harness import Bench, sub, video

from apposoflix import history, trashcan


class LixeiraTest(unittest.TestCase):
    """O formato de verdade da lixeira (freedesktop), sem a bancada."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        for d in ("files", "info"):
            (self.top / ".Trash-1" / d).mkdir(parents=True)
        p = unittest.mock.patch.object(trashcan, "folders", lambda _p: [(self.top / ".Trash-1", self.top)])
        p.start()
        self.addCleanup(p.stop)

    def put(self, name, original, text, when):
        item, info = self.top / ".Trash-1/files" / name, self.top / ".Trash-1/info" / f"{name}.trashinfo"
        item.write_text(text)
        os.utime(item, (1000, 1000))
        info.write_text(f"[Trash Info]\nPath={original}\nDeletionDate=2026-12-28T08:47:11\n")
        os.utime(info, (when, when))
        return item

    def test_caminho_relativo_com_acentos_e_o_mais_recente(self):
        self.put("a.mkv", "S%C3%A9ries/A%20B/a.mkv", "12345", 10)
        new = self.put("a.2.mkv", "S%C3%A9ries/A%20B/a.mkv", "12345", 20)
        self.put("a.3.mkv", "S%C3%A9ries/A%20B/a.mkv", "outro tamanho", 30)
        path = self.top / "Séries" / "A B" / "a.mkv"
        seen = {"size": 5, "mtime": 1000 * 10**9}
        self.assertEqual(trashcan.find(path, seen), new)
        trashcan.restore(new, path)
        self.assertEqual(path.read_text(), "12345")
        self.assertFalse((self.top / ".Trash-1/info/a.2.mkv.trashinfo").exists())

    def test_nunca_passa_por_cima(self):
        item = self.put("a.mkv", "a.mkv", "velho", 10)
        (self.top / "a.mkv").write_text("novo")
        with self.assertRaises(FileExistsError):
            trashcan.restore(item, self.top / "a.mkv")
        self.assertEqual((self.top / "a.mkv").read_text(), "novo")
        self.assertTrue(item.exists())


class HistoricoTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.w = self.b.window()
        self.ws = self.w.ws
        self.season = self.b.root / "Downloads" / "Mirante" / "Season 01"
        for n in (1, 2):
            video(self.season / f"Mirante S01E0{n}.mkv")

    def tree(self):
        """Tudo o que há na pasta de trabalho: caminho → conteúdo."""
        d = self.b.root / "Downloads"
        return {p.relative_to(d).as_posix(): hashlib.md5(p.read_bytes()).hexdigest() if p.is_file() else "" for p in d.rglob("*")}

    def process(self, mode="same", replace=False, subs=False, edit=None):
        ws = self.ws
        if not ws.episodes:
            ws.add_paths([str(self.season)])
            self.b.idle(ws)
        ws.out_mode.setCurrentIndex(ws.out_mode.findData(mode))
        ws.replace.setChecked(replace)
        ws.trash_subs.setChecked(subs)
        for ep in ws.episodes:
            if edit:
                edit(ep)
            ep.checked = True
        with unittest.mock.patch.object(self.b.A.QMessageBox, "question", lambda *a, **k: self.b.A.QMessageBox.Yes):
            ws.start()
            self.b.idle(ws, 60)
        self.assertTrue(all(ep.done_output for ep in ws.episodes), [ep.status for ep in ws.episodes])
        return ws.episodes

    def entries(self):
        return history.load(history.store_path(self.ws.settings))

    def undo(self, entries=None):
        for e in entries or self.entries():
            history.undo(history.store_path(self.ws.settings), e, self.b.root / "rec")

    def test_trocar_no_lugar_com_legendas(self):
        for n in (1, 2):
            sub(self.season / f"Mirante S01E0{n}.pt-BR.srt")
        before = self.tree()
        self.process(replace=True, subs=True)
        self.assertNotEqual(self.tree(), before)
        self.assertEqual(len(self.entries()), 2)
        self.undo()
        self.assertEqual(self.tree(), before)
        self.assertTrue(all(e["undone"] for e in self.entries()))
        with self.assertRaises(history.Blocked):
            history.check(self.entries()[0])

    def test_biblioteca_nova_some_em_qualquer_ordem(self):
        before = self.tree()
        self.process("library_here")
        self.assertTrue(list((self.b.root / "Downloads").rglob("tvshow.nfo")), "o teste precisa do .nfo")
        self.undo(list(reversed(self.entries())))
        self.assertEqual(self.tree(), before)

    def test_so_etiquetas(self):
        before = self.tree()
        dates = {p: p.stat().st_mtime_ns for p in self.season.iterdir()}
        self.process(replace=True, edit=lambda ep: setattr(ep.tracks[0], "title", "Original"))
        self.assertEqual(self.entries()[0]["steps"][0]["kind"], "tags")
        self.assertNotEqual(self.tree(), before)
        self.undo()
        self.assertEqual(self.tree(), before)
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.season.iterdir()}, dates)

    def test_duas_mudancas_seguidas(self):
        """Troca o arquivo e depois só a etiqueta: a mais antiga espera a mais nova."""
        for n in (1, 2):
            sub(self.season / f"Mirante S01E0{n}.pt-BR.srt")
        before = self.tree()
        self.process(replace=True)
        self.ws.clear()
        self.b.idle(self.ws)
        self.process(replace=True, edit=lambda ep: (setattr(ep.tracks[0], "title", "Original"),
                                                   setattr(ep, "tracks", [t for t in ep.tracks if not t.external])))
        entries = self.entries()
        self.assertEqual([e["steps"][0]["kind"] for e in entries], ["tags", "tags", "trashed", "trashed"])
        with self.assertRaisesRegex(history.Blocked, "mudou depois"):
            history.check(entries[-1])
        self.undo(entries)
        self.assertEqual(self.tree(), before)

    def test_original_fora_da_lixeira_nao_toca_em_nada(self):
        self.process(replace=True, edit=lambda ep: setattr(ep.tracks[0], "keep", False))
        import shutil
        shutil.rmtree(self.b.trash_dir)
        after = self.tree()
        with self.assertRaisesRegex(history.Blocked, "não está mais na lixeira"):
            self.undo()
        self.assertEqual(self.tree(), after)

    def test_original_apagado_depois_nao_leva_o_unico_video(self):
        self.process("subfolder")
        for p in self.season.glob("*.mkv"):
            p.unlink()
        with self.assertRaisesRegex(history.Blocked, "ficaria sem o vídeo"):
            history.check(self.entries()[0])

    def test_arquivo_novo_alterado_por_fora(self):
        eps = self.process("subfolder")
        out = Path(eps[1].done_output)
        out.write_bytes(out.read_bytes() + b"x")
        with self.assertRaisesRegex(history.Blocked, "mudou depois"):
            history.check(next(e for e in self.entries() if e["output"] == str(out)))

    def test_para_no_meio_e_continua(self):
        before = self.tree()
        self.process(replace=True, edit=lambda ep: setattr(ep.tracks[0], "keep", False))
        real, calls = trashcan.restore, []

        def fail_once(item, path):
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError(13, "sem permissão")
            real(item, path)
        with unittest.mock.patch.object(trashcan, "restore", fail_once):
            with self.assertRaises(PermissionError):
                self.undo()
            self.undo()
        self.assertEqual(self.tree(), before)

    def test_falha_ao_anotar_nao_estraga_o_processamento(self):
        with unittest.mock.patch.object(history, "_write", side_effect=OSError(28, "sem espaço")):
            self.process("subfolder")
        self.assertEqual(self.entries(), [])

    def test_registro_estragado_e_ignorado(self):
        self.process("subfolder")
        folder = history.store_path(self.ws.settings)
        (folder / "9.json").write_text("{pela metade")
        (folder / "8.json").write_text(json.dumps({"id": "8"}))
        self.assertEqual(len(self.entries()), 2)

    # ---------------------------------------------------------------- a janela

    def test_janela_desfaz_e_a_aba_volta(self):
        before = self.tree()
        eps = self.process(replace=True, edit=lambda ep: setattr(ep.tracks[0], "keep", False))
        seen = []

        def use(dlg):
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QApplication
            seen.append(dlg.note.text())
            QTimer.singleShot(100, lambda: self.b.button("Desfazer")(QApplication.activeModalWidget()))
            dlg.go.click()
            self.b.wait(lambda: dlg.running is None, what="desfazer")
            self.b.app.processEvents()
            seen.append(dlg.note.text())
            dlg.reject()
        self.b.answer(use)
        self.w.open_history([ep.done_id for ep in eps])
        self.assertIn("o original “Mirante S01E01.mkv” volta da lixeira", seen[0])
        self.assertIn("2 vídeos voltaram", seen[1])
        self.assertEqual(self.tree(), before)
        self.assertEqual([ep.done_output for ep in eps], ["", ""])
        self.assertIn("desfeito", eps[0].status)
        self.process(replace=True)                        # e dá para processar de novo


if __name__ == "__main__":
    unittest.main()
