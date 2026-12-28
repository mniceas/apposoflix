"""Verificar legendas na própria aba, depois de abrir uma pasta normalmente. Vídeos sintéticos."""
import unittest
from pathlib import Path
from unittest import mock

from tests.harness import Bench, sub, video

from apposoflix import check, fixes
from apposoflix.check import Found
from apposoflix.plan import Track


class VerificarNaAbaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()

    def folder(self, count=3, audio=("eng", "por")):
        d = self.b.root / "Mirante" / "Season 01"
        for n in range(1, count + 1):
            video(d / f"Mirante S01E0{n}.mkv", audio=audio)
        self.ws.add_paths([str(d)])
        self.b.idle(self.ws)
        return self.ws.episodes

    def look(self, answers, listen=None):
        """check.look de mentira: o que cada episódio responde."""
        def fake(pair, what, roots=()):
            self.assertTrue(what.deep)
            self.assertFalse(what.names, "nomes e pastas são do menu Verificar")
            n = pair.key.episodes[0] if hasattr(pair.key, "episodes") else pair.key.episode
            return [Found(pair.video, *answers[n][:2], **(answers[n][2] if len(answers[n]) > 2 else {}))], (listen or {}).get(n)
        p = mock.patch.object(check, "look", fake)
        p.start()
        self.addCleanup(p.stop)

    def status(self, ep):
        return self.ws._info_cell(ep)[0]

    def test_de_verdade_mostra_o_que_falta_sem_mudar_a_saida(self):
        eps = self.folder(2, audio=("eng",))                   # só legenda inglesa
        before = (self.ws.out_mode.currentData(), self.ws.name_mode.currentData(), self.ws.replace.isChecked())
        self.assertTrue(self.ws.check_btn.isEnabled())
        self.ws.check_btn.click()
        self.b.idle(self.ws, 60)
        self.ws._refresh_fix_bar()
        self.assertFalse(self.ws.fix_bar.isHidden())
        self.assertTrue(all("só em outro idioma" in self.status(ep) for ep in eps), [self.status(e) for e in eps])
        self.assertIn("2 vídeos verificados", self.ws.fix_bar.head.text())
        self.assertIn("Traduzir", str(self.ws.fix_bar.state))
        self.assertEqual(before, (self.ws.out_mode.currentData(), self.ws.name_mode.currentData(), self.ws.replace.isChecked()))
        self.assertIn("Processar", self.ws.go.text(), "o botão não vira Reprocessar")
        self.assertFalse(any(ep.checked for ep in eps), "nada mudou: nada marcado")
        pt = sub(self.b.root / "baixada" / "Mirante S01E01.pt-BR.srt")          # chega a legenda que faltava
        self.ws.attach_subtitles([pt])
        self.b.idle(self.ws)
        self.ws._refresh_fix_bar()
        self.assertTrue(eps[0].checked)
        self.assertIn("✔ legenda em português", self.status(eps[0]))
        self.ws.fix_bar.close_btn.click()
        self.assertTrue(self.ws.fix_bar.isHidden())
        self.assertNotIn("⚠", self.status(eps[1]))

    def test_certo_ajustado_e_com_problema(self):
        eps = self.folder(3)
        stream = next(t.stream for t in eps[1].tracks if t.kind == "subtitle")
        fixed = Track("subtitle", stream=stream, language="eng", offset=-3.5)
        self.look({1: ("ok", "legenda em português no vídeo (completa, mas marcada como forçada), no tempo certo"),
                   2: ("sincronia", "atrasada 3,5 s", {"fix": fixed}), 3: ("sem", "nenhuma legenda")})
        self.ws.check_btn.click()
        self.b.idle(self.ws)
        self.ws._refresh_fix_bar()
        self.assertEqual(self.status(eps[0]), "✔ completa e no tempo")
        self.assertIn("completa, mas marcada como forçada", self.ws._info_cell(eps[0])[1])
        self.assertEqual(self.status(eps[1]), "✔ sincronia acertada")
        self.assertEqual(self.status(eps[2]), "⚠ falta legenda")
        self.assertEqual([ep.checked for ep in eps], [False, True, False], "só o que ganhou ajuste é marcado")
        self.assertEqual(next(t for t in eps[1].tracks if t.kind == "subtitle").offset, -3.5)
        self.assertIn("2 sem problema. O que falta:", self.ws.fix_bar.head.text())
        self.ws.save_settings()
        self.assertEqual(self.ws._names([eps[2]]), "S01E03")

    def test_ajuste_feito_a_mao_nao_e_trocado(self):
        eps = self.folder(1)
        t = next(t for t in eps[0].tracks if t.kind == "subtitle")
        t.offset = 1.25
        self.look({1: ("sincronia", "adiantada 9,0 s", {"fix": Track("subtitle", stream=t.stream, language="eng", offset=9.0)})})
        self.ws.check_btn.click()
        self.b.idle(self.ws)
        self.assertEqual(t.offset, 1.25)

    def test_parar_mantem_o_que_ja_foi_visto(self):
        eps = self.folder(2)

        def listen():
            self.b_worker = self.ws.main.worker
            self.b_worker.stop = True
            raise RuntimeError("parou")
        self.look({1: ("ok", "legenda em português no vídeo"), 2: ("ok", "legenda em português no vídeo")}, {2: listen})
        self.ws.check_btn.click()
        self.assertFalse(self.ws.cancel.isHidden(), "dá para parar")
        self.b.idle(self.ws)
        self.ws._refresh_fix_bar()
        self.assertEqual(self.status(eps[0]), "✔ tem legenda")
        self.assertIn("sincronia não conferida", self.status(eps[1]))
        self.assertIn("Sincronia não conferida em 1 vídeo", self.ws.fix_bar.head.text())

    def test_um_com_erro_nao_para_os_outros(self):
        eps = self.folder(2)
        real = {1: ("ok", "legenda em português no vídeo")}
        self.look(real)                                        # o 2 dá KeyError
        self.ws.check_btn.click()
        self.b.idle(self.ws)
        self.ws._refresh_fix_bar()
        self.assertIn("não deu para verificar", self.status(eps[1]))
        self.assertIn("Não deu para verificar: S01E02", self.ws.fix_bar.head.text())

    def test_so_os_selecionados(self):
        eps = self.folder(3)
        self.look({n: ("ok", "legenda em português no vídeo") for n in (1, 2, 3)})
        self.ws._select_eps(eps[:2])
        self.ws.check_btn.click()
        self.b.idle(self.ws)
        self.assertEqual(set(self.ws.findings), {ep.pair.video for ep in eps[:2]})

    def test_forcada_completa_conta_como_legenda(self):
        ep = self.folder(1)[0]
        s = ep.info.subtitles[0]
        for t in ep.tracks:
            if t.kind == "subtitle":
                t.language, t.forced = "pt-br", True
        s.count, ep.info.duration = 540, 1500.0
        self.assertEqual(self.ws._what_is_missing(ep), "já tem legenda em português")
        s.count = 20
        self.assertEqual(self.ws._what_is_missing(ep), "sem legenda em português", "forçada de verdade: só placas")
        self.assertTrue(fixes.complete(Track("subtitle", stream=2, forced=True), 1500, {2: 540}))

    def test_traducao_ruim_avisa_e_aceita_outra(self):
        eps = self.folder(2)
        old = {ep: next(t for t in ep.tracks if t.kind == "subtitle") for ep in eps}
        for t in old.values():
            t.language, t.default = "pt-br", True
        self.look({n: ("literal", "“Vamos apenas cantar”", {"fix": Track("subtitle", stream=old[eps[n - 1]].stream, language="pt-br")})
                   for n in (1, 2)})
        self.ws.check_btn.click()
        self.b.idle(self.ws)
        self.assertEqual(self.status(eps[0]), "⚠ tradução ruim?")
        self.assertIn("Vamos apenas cantar", self.ws._info_cell(eps[0])[1])
        self.assertTrue(old[eps[0]].keep, "só avisa: quem decide é a pessoa")
        self.assertTrue(eps[0].poor)
        self.ws.attach_subtitles([sub(self.b.root / "baixada" / "Mirante S01E01.pt-BR.srt")])
        self.b.idle(self.ws)
        self.assertEqual(self.status(eps[0]), "✔ legenda com tradução ruim trocada")
        new = next(t for t in eps[0].tracks if t.external)
        eps[0].poor.add((new.path, new.stream))                      # a que chegou também é ruim
        self.assertEqual(self.status(eps[0]), "⚠ tradução ruim?")
        self.ws._fix_action("aceitar", [eps[1]])
        self.assertEqual(self.status(eps[1]), "✔ tradução aceita por você")


class TraducaoLiteralTest(unittest.TestCase):
    GOOD = ["Pra mim, tanto faz.", "Um de nós pode ir.", "Com você quero ir longe.", "Como eu disse, está tudo certo.", "Meu irmão e eu fomos embora.",
            "Acho que não vai dar.", "Você sabe onde ela mora?", "Oh, que bonito!"]
    BAD = ["Quero dizer, foi ontem.", "eu não acho precisamos conversar.", "Você sabe, a rua é longa.", "Vamos apenas cantar.",
           "Vocês não tenho para onde ir.", "Apenas admita.", "Oh meu Deus."]

    def test_so_acusa_a_malfeita(self):
        from apposoflix.literal import looks_bad, rate
        self.assertEqual(rate(self.GOOD), (0, []))
        self.assertEqual(looks_bad(self.GOOD * 60), "")
        text = looks_bad(self.BAD + self.GOOD * 30)
        self.assertIn("eu não acho precisamos", text)
        self.assertLessEqual(len(text), 220)

    def test_poucos_casos_nao_bastam(self):
        from apposoflix.literal import looks_bad
        self.assertEqual(looks_bad(self.BAD[:3] + self.GOOD), "", "três em uma legenda curta pode ser acaso")



class TextosTest(unittest.TestCase):
    def test_todo_tipo_de_pendencia_tem_texto(self):
        """Faltavam dois: o painel dava erro ao achar legenda de outro episódio ou áudio de comentários."""
        from apposoflix import app, fixes
        self.assertEqual(set(fixes.BUTTONS), set(app.FIX_TEXT))


if __name__ == "__main__":
    unittest.main()
