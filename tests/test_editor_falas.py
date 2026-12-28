"""Editor de falas: o arquivo não perde nada, as mudanças e o que chama a atenção. Textos inventados."""
import tempfile
import unittest
from pathlib import Path

from apposoflix import subedit as E
from apposoflix.plan import Track
from apposoflix.subshift import read_cues

SRT = "1\n00:00:01,000 --> 00:00:02,500\n<i>Bom dia.</i>\n\n2\n00:00:03,000 --> 00:00:05,000 X1:10\nO farol apagou.\nQuem viu?\n\n3\n00:00:06,000 --> 00:00:07,000\nEu.\n"
ASS = """[Script Info]
Title: Mirante

[V4+ Styles]
Format: Name, Fontname
Style: Default,Arial

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Comment: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,nota
Dialogue: 0,0:00:01.00,0:00:02.50,Default,Ana,0,0,0,,{\\i1}Bom dia,{\\i0} farol.\\NTudo bem?
Dialogue: 1,0:00:01.00,0:00:04.00,Placa,,10,0,5,fx,{\\pos(10,20)}FAROL
Dialogue: 0,0:00:02.00,0:00:02.20,Default,,0,0,0,,{\\p1}m 0 0 l 1 1

[Fonts]
fontname: a.ttf
ABC
"""
VTT = "WEBVTT\n\nNOTE oi\n\nabertura\n00:01.000 --> 00:02.000 line:10%\nOi.\n\n01:00:03.000 --> 01:00:04.000\nTchau.\n"


class ArquivoTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def load(self, text, ext, **k):
        p = self.dir / f"a{ext}"
        p.write_text(text, **({"encoding": "utf-8"} | k))
        return E.load(p)

    def test_sem_mudar_nada_o_arquivo_sai_igual(self):
        for text, ext in ((SRT, ".srt"), (ASS.replace("\n\n[Fonts]", "\n[Fonts]"), ".ass")):
            self.assertEqual(self.load(text, ext).text(), text)
        vtt = self.load(VTT, ".vtt").text()
        for part in ("WEBVTT\n\nNOTE oi\n\nabertura\n00:00:01.000 --> 00:00:02.000 line:10%\nOi.", "01:00:03.000 --> 01:00:04.000\nTchau."):
            self.assertIn(part, vtt)

    def test_ass(self):
        d = self.load(ASS, ".ass")
        self.assertEqual([x.plain for x in d.lines], ["Bom dia, farol.\nTudo bem?", "FAROL", "(desenho)"])
        self.assertEqual(E.problems(d.lines), {}, "placa e desenho não contam")
        lines, r = E.insert_after(d.lines, 0)
        self.assertEqual(lines[r].extra[1], "Default")

    def test_codificacao_antiga_e_linha_vazia_no_meio(self):
        d = self.load("1\r\n00:00:01,000 --> 00:00:02,000\r\nCoração\r\n\r\naberto\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nFim\r\n", ".srt",
                      encoding="cp1252", newline="")
        self.assertEqual([x.text for x in d.lines], ["Coração\naberto", "Fim"])
        d.lines[0] = E.Line(1, 2, "a\n\nb")
        self.assertEqual(E._blocks(d.text(), "srt").lines[0].text, "a\nb")

    def test_vazio_ou_desconhecido(self):
        for text, ext in (("nada", ".srt"), ("x", ".sub")):
            with self.assertRaises(ValueError):
                self.load(text, ext)

    def test_salva_e_o_resto_do_app_le(self):
        d = self.load(SRT, ".srt")
        d.lines = E.shift(d.lines, [0, 1, 2], 1.5)
        out = self.dir / "nova" / "b.srt"
        d.save(out)
        self.assertEqual(read_cues(out)[0], (2.5, 4.0))
        self.assertEqual([p.name for p in out.parent.iterdir()], ["b.srt"])


class MudancasTest(unittest.TestCase):
    def setUp(self):
        self.lines = E._blocks(SRT, "srt").lines

    def test_no_tempo_do_video(self):
        t = Track("subtitle", offset=1.0, segments=((0.0, 0.0), (2.9, None), (5.5, -2.0)))
        self.assertEqual([(x.start, x.plain) for x in E.on_video(self.lines, t)], [(2.0, "Bom dia."), (5.0, "Eu.")])

    def test_deslocar_para_no_zero(self):
        got = E.shift(self.lines, [0, 1], -5)
        self.assertEqual([x.start for x in got], [0, 2, 6])

    def test_dividir_juntar_adicionar(self):
        two = E.split(self.lines, 1, len("O farol apagou."))
        self.assertEqual([x.text for x in two], ["<i>Bom dia.</i>", "O farol apagou.", "Quem viu?", "Eu."])
        self.assertTrue(3 < two[1].end == two[2].start < 5)
        self.assertEqual(E.split(self.lines, 1, 0), self.lines)
        back = E.join(two, [1, 2])
        self.assertEqual(back, self.lines)
        new, r = E.insert_after(self.lines, 0)
        self.assertEqual((r, new[1].text), (1, ""))
        self.assertTrue(2.5 < new[1].start < new[1].end < 3)
        self.assertEqual(E.insert_after([], -1)[0][0].start, 0)

    def test_trocar_texto_sem_mexer_nas_marcas(self):
        lines = [E.Line(0, 1, "{\\i1}Ana i{\\i0} e <i>Mariana</i>")]
        got, n = E.replace_all(lines, E.pattern("i"), "X")
        self.assertEqual((got[0].text, n), ("{\\i1}Ana X{\\i0} e <i>MarXana</i>", 2))
        self.assertEqual(E.replace_all(lines, E.pattern("ana", word=True), "Bia")[1], 1)
        self.assertEqual(E.replace_all(lines, E.pattern("ana", case=True, word=True), "Bia")[1], 0)
        self.assertEqual(E.swap("a", E.pattern("a"), r"\1\g<0>")[0], r"\1\g<0>")

    def test_o_que_chama_a_atencao(self):
        L = E.Line
        got = E.problems([L(0, 2, "certa"), L(1, 3, "junto"), L(4, 4.2, "ui"), L(5, 6, "x" * 60), L(7, 20, "parada"), L(22, 21, "a"), L(30, 31, " ")])
        self.assertEqual(sorted(got), [1, 2, 3, 4, 5, 6])
        self.assertIn("fala 1", got[1])


def subtitles(path):
    import subprocess
    return "".join(subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:s:{n}?", "-f", "srt", "-"], capture_output=True, text=True).stdout
                   for n in range(4))


class EscolhasTest(unittest.TestCase):
    """A cópia corrigida é só deste vídeo: nos outros vale a original."""

    def two(self):
        from tests.test_apply import episode
        a, b = episode(1), episode(2)
        old = a[2]
        old.title = "Minha"
        new = Track("subtitle", path=Path("/x/a [editada].pt.srt"), language=old.language, title=old.title, default=True, edited=old)
        old.keep = old.default = False
        a.insert(3, new)
        return a, b

    def test_aplicar_a_todos_nao_tira_a_legenda_dos_outros(self):
        from apposoflix.plan import apply_to
        a, b = self.two()
        apply_to(a, b)
        self.assertEqual([(t.keep, t.default, t.title) for t in b if t.kind == "subtitle"], [(True, True, "Minha")])
        self.assertFalse(a[2].keep, "o modelo não muda")

    def test_aplicar_em_quem_tem_a_editada(self):
        from apposoflix.plan import apply_to
        a, b = self.two()
        b[2].language = "pt-pt"
        apply_to(b, a)
        self.assertEqual([(t.keep, t.language, t.path is not None) for t in a if t.kind == "subtitle"], [(False, "pt-pt", False), (True, "pt-pt", True)])

    def test_escolhas_da_serie(self):
        from apposoflix import choices
        a, _ = self.two()
        subs = [t for t in choices.pack(a)["faixas"] if t["kind"] == "subtitle"]
        self.assertEqual([(t["keep"], t["default"], t["title"]) for t in subs], [(True, True, "Minha")])


class JanelaTest(unittest.TestCase):
    def setUp(self):
        from tests.harness import Bench, sub, video
        self.b = Bench(self)
        self.ws = self.b.workspace()
        self.dir = self.b.root / "Downloads" / "Mirante" / "Season 01"
        self.video = video(self.dir / "Mirante S01E01.mkv")
        self.text = "1\n00:00:00,200 --> 00:00:00,900\nO farol apagol.\n\n2\n00:00:01,000 --> 00:00:01,800\nQuem viu?\n"
        self.srt = sub(self.dir / "Mirante S01E01.pt-BR.srt", self.text)
        self.ws.add_paths([str(self.dir)])
        self.b.idle(self.ws)
        self.ws.table.selectRow(0)
        self.b.idle(self.ws)
        self.ep = self.ws.episodes[0]
        self.pt = next(t for t in self.ep.tracks if t.path == self.srt)
        self.seen = []

    def open(self, track, *answers):
        failed = []

        def safe(fn):
            def run(d):
                try:
                    fn(d)
                except BaseException as e:       # noqa: BLE001 — senão a janela fica aberta para sempre
                    failed.append(e)
                    d.saved = d.lines
                    d.done(0)
            return run
        self.b.answer(*(a if a.__qualname__.startswith("Bench") else safe(a) for a in answers))
        self.ws.edit_lines(self.ep, track)
        self.b.idle(self.ws)
        if failed:
            raise failed[0]
        self.assertFalse(self.b.answers, "a janela abriu")

    def inside(self, d, *answers):
        """Responde às janelas que o editor abre (o temporizador da bancada está ocupado com o próprio editor)."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        left, timer = list(answers), QTimer(d)

        def look():
            w = QApplication.activeModalWidget()
            if w is not None and w is not d and left:
                left.pop(0)(w)
        timer.timeout.connect(look)
        timer.start(20)

    def fix(self, old, new, save=True, then=None):
        def do(d):
            if then:
                self.inside(d, self.b.button(then))
            r = next(i for i, x in enumerate(d.lines) if old in x.text)
            d.select(r)
            d.edit.setPlainText(d.lines[r].text.replace(old, new))
            if save:
                d.save()
            self.seen.append(d.note.text())
            d.reject()
        return do

    def test_corrigir_e_processar(self):
        self.open(self.pt, self.fix("apagol", "apagou"))
        self.assertIn("Salvo", self.seen[0])
        self.assertEqual(self.srt.read_text(), self.text, "o arquivo da pessoa não muda")
        new = next(t for t in self.ep.tracks if t.edited is self.pt)
        self.assertEqual((new.keep, new.language, new.default, self.pt.keep), (True, "pt-br", True, False))
        self.assertTrue(self.ep.checked)
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("same"))
        self.ws.start()
        self.b.idle(self.ws, 60)
        out = subtitles(self.ep.done_output)
        self.assertIn("O farol apagou.", out)
        self.assertNotIn("apagol", out)

    def test_de_dentro_do_video_com_sincronia_e_voltar(self):
        eng = next(t for t in self.ep.tracks if t.kind == "subtitle" and not t.external)
        eng.offset, eng.keep = 0.5, True
        first = []

        def look(d):
            first.append(d.lines[0].start)
            d.select(0)
            d.edit.setPlainText("Changed")
            d.save()
            d.reject()
        self.open(eng, look)
        new = next(t for t in self.ep.tracks if t.edited is eng)
        self.assertAlmostEqual(read_cues(new.path)[0][0], first[0], 2)
        self.assertFalse(new.retimed, "os tempos gravados já são os do vídeo")
        self.assertGreaterEqual(first[0], 0.5)
        # editar de novo grava na mesma cópia
        self.open(new, self.fix("Changed", "Again"))
        self.assertEqual(E.load(new.path).lines[0].text, "Again")
        self.assertEqual(sum(E.is_copy(t.path) for t in self.ep.tracks), 1)
        self.ws.drop_edited(self.ep, new)
        self.assertTrue(eng.keep)
        self.assertFalse(any(E.is_copy(t.path) for t in self.ep.tracks))
        # e a cópia guardada é oferecida
        self.open(eng, self.b.button("Continuar dela"), self.fix("Again", "Third"))
        self.assertEqual(E.load(new.path).lines[0].text, "Third")
        self.ws.drop_edited(self.ep, next(t for t in self.ep.tracks if t.edited is eng))
        self.open(eng, self.b.button("Começar da original"), self.fix(E.load(self.srt).lines[0].text[:0], "X"))
        self.assertEqual(E.load(new.path).lines[0].text, "Third", "a edição anterior não é apagada por cima")

    def test_fechar_com_mudancas_pergunta(self):
        self.open(self.pt, self.fix("apagol", "apagou", save=False, then="Descartar"))
        self.assertIsNone(next((t for t in self.ep.tracks if t.edited), None))
        self.open(self.pt, self.fix("apagol", "apagou", save=False, then="Salvar"))
        self.assertIsNotNone(next((t for t in self.ep.tracks if t.edited), None))

    def test_todas_as_mudancas_e_desfazer(self):
        def do(d):
            start = d.lines
            d.select(0)
            for text in ("O", "O f", "O farol"):
                d.edit.setPlainText(text)
            d.undo()
            self.assertEqual(d.lines, start, "letras seguidas são um passo só")
            d.redo()
            self.assertEqual(d.edit.toPlainText(), "O farol")
            d.select(0)
            c = d.edit.textCursor()
            c.setPosition(2)
            d.edit.setTextCursor(c)
            d.split()
            self.assertEqual([x.text for x in d.lines], ["O", "farol", "Quem viu?"])
            d.select(0, 1)
            d.join()
            self.assertEqual(d.lines[0].text, "O\nfarol")
            d.add()
            self.assertEqual((len(d.lines), d.row(), d.edit.toPlainText()), (3, 1, ""))
            self.assertIn("sem texto", d.model.bad[1])
            d.select(0)
            d.next_problem()
            self.assertEqual(d.row(), 1)
            d.drop()
            self.assertEqual(len(d.lines), 2)
            d.select(0)
            d.begin.setText("0:00:00,100")
            d._timed()
            self.assertAlmostEqual(d.lines[0].start, 0.1)
            d.begin.setText("ontem")
            d._timed()
            self.assertAlmostEqual(d.lines[0].start, 0.1)
            self.assertIn("inválido", d.note.text())
            d.wave.dropped.emit(0.3, 0.8)
            self.assertEqual((d.lines[0].start, d.lines[0].end), (0.3, 0.8))
            d.what.setText("FAROL")
            d.new.setText("moinho")
            d.replace_all()
            self.assertIn("moinho", d.lines[0].text)
            self.assertIn("1 troca feita", d.note.text())
            while d.past:
                d.undo()
            self.assertEqual(d.lines, start)
            self.assertFalse(d.changed())
            d.reject()
            self.seen.append(d.isVisible())
        self.open(self.pt, do)
        self.assertEqual(self.seen, [False], "sem mudança, fecha sem perguntar")

    def test_mudar_o_tempo_de_varias(self):
        def amount(d):
            d.by.setValue(0.5)
            d.which.setCurrentIndex(d.which.findData("all"))
            d.accept()

        def do(d):
            self.inside(d, amount, self.b.button("Descartar"))
            d.shift()
            self.assertEqual([round(x.start, 2) for x in d.lines], [0.7, 1.5])
            d.reject()
        self.open(self.pt, do)

    def test_imagem_som_comparar_e_player(self):
        def do(d):
            self.b.wait(lambda: not d.screen_box.picture.isNull() and d.wave.sound, what="a imagem e o som")
            self.assertGreaterEqual(d.compare.count(), 2)
            d.compare.setCurrentIndex(1)
            self.b.wait(lambda: d.reference, what="a outra legenda")
            self.assertTrue(d.beside.text())
            d.play.click()
            self.assertTrue(self.b.opened and "teste" in self.b.opened[-1])
            d.grab()
            d.reject()
        self.open(self.pt, do)

    def test_pasta_sem_permissao_nao_perde_o_trabalho(self):
        from unittest import mock

        def do(d):
            d.select(0)
            d.edit.setPlainText("nova")
            self.inside(d, lambda box: self.seen.append(box.text()) or box.accept(), self.b.button("Descartar"))
            with mock.patch.object(E.Document, "save", side_effect=PermissionError(13, "Permissão negada")):
                self.assertFalse(d.save())
            self.assertTrue(d.changed())
            d.reject()
        self.open(self.pt, do)
        self.assertEqual(len(self.seen), 1)


if __name__ == "__main__":
    unittest.main()
