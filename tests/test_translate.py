"""Preparação da tradução: frases inteiras, quem fala, elenco. Sem modelo."""
import unittest

from apposoflix.transcribe import Cue
from apposoflix.translate import (Character, Scene, build_prompt, fix_known_slips, join_sentences, model_for, pieces_of, share_out,
                                  split_speaker, wrap)


class FrasesTest(unittest.TestCase):
    def test_frase_cortada_vira_uma_so(self):
        cues = [Cue(1, 3, "For all our days are passed away"), Cue(3.1, 5, "and we spend our years"),
                Cue(5.1, 7, "as a tale that is told."), Cue(7.1, 8, "Follow the bones.")]
        units = join_sentences(pieces_of(cues), cues)
        self.assertEqual([[p.cue for p in u] for u in units], [[0, 1, 2], [3]])

    def test_dois_falantes_nao_se_misturam(self):
        cues = [Cue(1, 2, "BEST: Where, oh, where"), Cue(2.1, 4, "- might he find safe haven? - TALL SARAH: But of course.")]
        units = join_sentences(pieces_of(cues), cues)
        self.assertEqual([[(p.cue, p.speaker) for p in u] for u in units], [[(0, "Best"), (1, "")], [(1, "Tall Sarah")]])

    def test_efeito_sonoro_sai(self):
        self.assertEqual(pieces_of([Cue(1, 2, "(CROWD CHEERS)"), Cue(2, 3, "♪ [music] ♪")]), [])
        self.assertEqual(split_speaker("REED: Follow me."), ("Reed", "Follow me."))
        self.assertEqual([p.text for p in pieces_of([Cue(1, 2, "（悲しい音楽）"), Cue(2, 3, "（翁）はい ［笑い声］")])], ["はい"])   # japonês

    def test_reparte_sem_perder_palavra(self):
        text = "Pois todos os nossos dias se passam na tua ira, e gastamos os nossos anos como um conto que se conta."
        parts = share_out(text, [32, 22, 23])
        self.assertEqual(" ".join(parts), text)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(parts))
        self.assertEqual(share_out("Sim.", [10, 12]), ["Sim.", ""])

    def test_quebra_em_duas_linhas(self):
        lines = wrap("As chances de duas impressões serem iguais são de uma em 64 bilhões.").split("\n")
        self.assertEqual(len(lines), 2)
        self.assertLessEqual(max(map(len, lines)), 42)


class DeslizesTest(unittest.TestCase):
    def test_miss_e_senhorita(self):
        self.assertEqual(fix_known_slips("If you see Miss Morton.", "Se vir a Sra. Morton."), "Se vir a Srta. Morton.")
        self.assertEqual(fix_known_slips("Mrs Hart?", "Sra. Hart?"), "Sra. Hart?")
        self.assertEqual(fix_known_slips("You see, darling?", "Você vê, querido(a)?"), "Você vê, querido?")


class ElencoTest(unittest.TestCase):
    scene = Scene("Harbor Street", 2012, "Um jornalista morre.",
                  [Character("Edgar Reed", "m"), Character("Tall Sarah Hart", "f"), Character("Matilda Reed", "f"),
                   Character("Dr. Emily Crane", "f")])

    def test_acha_personagem(self):
        self.assertEqual(self.scene.known("Tall Sarah").gender, "f")
        self.assertEqual(self.scene.known("Reed").name, "Edgar Reed")       # empate: o mais importante
        self.assertEqual(self.scene.known("Matilda").name, "Matilda Reed")
        self.assertIsNone(self.scene.known("Inspector"))

    def test_prompt_leva_genero_de_quem_aparece(self):
        _, user = build_prompt(model_for("translategemma:4b"), "eng", ["You send for me, Emily?"], 7, [], self.scene,
                               ["Tall Sarah"])
        self.assertIn("Dr. Emily Crane (woman)", user)
        self.assertIn("7 = Tall Sarah Hart (woman)", user)
        self.assertNotIn("Matilda", user)
        self.assertTrue(user.endswith("7: You send for me, Emily?"))


class PeloInglesTest(unittest.TestCase):
    """Japonês, chinês, coreano… passam pelo inglês; espanhol e inglês vão direto."""

    def run_with(self, lang, cues, target="pt"):
        import re
        from unittest import mock
        from apposoflix import translate
        asked = []

        def fake_chat(model, system, user, base="", think=False):
            asked.append("en" if "into English" in user else "pt")
            body = user.rsplit("\n\n", 1)[-1]
            tag = "EN~" if asked[-1] == "en" else "PT~"          # sem colchetes: [isto] é tirado como efeito sonoro
            return "\n".join(re.sub(r"^(\d+): ", rf"\1: {tag} ", line) for line in body.splitlines() if re.match(r"\d+: ", line))
        with mock.patch.object(translate, "chat", fake_chat), mock.patch.object(translate, "unload", lambda *a, **k: None):
            out = translate.translate_cues(cues, lang, translate.model_for(translate.FAST), target=target)
        return asked, out

    def test_japones_vai_pelo_ingles(self):
        from apposoflix.transcribe import Cue
        cues = [Cue(1, 2, "これで二度目だ"), Cue(2.1, 3, "お前が問題を起こすのは"), Cue(5, 6, "行くぞ")]
        asked, out = self.run_with("jpn", cues)
        self.assertEqual(asked, ["en", "pt"])
        self.assertEqual([round(c.start, 1) for c in out], [1.0, 2.1, 5.0])          # os tempos ficam
        self.assertTrue(all("EN~" in c.text for c in out), [c.text for c in out])        # tudo passou pelo inglês
        self.assertTrue(out[0].text.startswith("PT~") and out[2].text.startswith("PT~"))  # e depois pelo português

    def test_espanhol_vai_direto(self):
        from apposoflix.transcribe import Cue
        asked, _ = self.run_with("spa", [Cue(1, 2, "Hola."), Cue(3, 4, "¿Cómo estás?")])
        self.assertEqual(asked, ["pt"])

    def test_para_o_ingles_numa_etapa_so(self):
        from apposoflix.transcribe import Cue
        for lang, cues in (("jpn", [Cue(1, 2, "これで二度目だ"), Cue(2.1, 3, "お前が問題を起こすのは")]),
                           ("pt-br", [Cue(1, 2, "Se você encontrar"), Cue(2.1, 3, "a senhorita, avise.")])):
            asked, out = self.run_with(lang, cues, "en")
            self.assertEqual(asked, ["en"])
            self.assertEqual([round(c.start, 1) for c in out], [1.0, 2.1])
            self.assertTrue(all(c.text.startswith("EN~") for c in out), "fala por fala")


class DestinoTest(unittest.TestCase):
    """A tradução sai no idioma principal da pessoa: português (Brasil) ou inglês."""

    def test_pelo_idioma_principal(self):
        from unittest import mock
        from apposoflix import fixes, naming, translate
        for langs, goal, main in ((["pt-br", "eng"], "pt-br", True), (["eng"], "eng", True), (["eng", "pt-br"], "eng", True),
                                  (["spa", "pt-br"], "pt-br", False), (["spa"], "eng", False), (["pt-pt"], "pt-br", False)):
            with mock.patch.object(naming, "PREFERRED", langs):
                self.assertEqual((translate.goal(), translate.serves_main()), (goal, main), langs)
                actions = [b[2] for need in ("legenda", "traduzir") for b in fixes.buttons(need)]
                self.assertEqual("gerar" in actions and "traduzir" in actions, main, langs)
        self.assertTrue(translate.in_goal("por", "pt-br") and translate.in_goal("eng", "eng"))
        self.assertFalse(translate.in_goal("eng", "pt-br") or translate.in_goal("por", "eng"))


class LotesTest(unittest.TestCase):
    def test_modelo_que_pula_numeros_nao_vira_centenas_de_chamadas(self):
        """O modelo devolve no máximo 5 linhas numeradas (junta as outras). Antes: cada lote de 20 era refeito pela metade,
        sempre; agora os lotes seguintes já vão menores."""
        import re
        from unittest import mock
        from apposoflix import translate
        calls = []

        def fake_chat(model, system, user, base=None):
            calls.append(1)
            body = [l for l in user.rsplit("\n\n", 1)[-1].splitlines() if re.match(r"\d+: ", l)]
            return "\n".join(re.sub(r"^(\d+): ", r"\1: pt ", l) for l in body[:5])
        lines = [f"fala {n}" for n in range(200)]
        with mock.patch.object(translate, "chat", fake_chat):
            out = translate.translate_lines(lines, "eng", translate.model_for(translate.FAST))
        self.assertEqual(out, [f"pt fala {n}" for n in range(200)])
        self.assertLess(len(calls), 60, "com lotes de 20 fixos eram 70 chamadas; agora 50 (o mínimo, lotes de 5, seria 40)")


if __name__ == "__main__":
    unittest.main()
