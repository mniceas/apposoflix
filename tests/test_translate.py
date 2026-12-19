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
        cues = [Cue(1, 2, "BEST: Where, oh, where"), Cue(2.1, 4, "- might he find safe haven? - LONG SUSAN: But of course.")]
        units = join_sentences(pieces_of(cues), cues)
        self.assertEqual([[(p.cue, p.speaker) for p in u] for u in units], [[(0, "Best"), (1, "")], [(1, "Long Susan")]])

    def test_efeito_sonoro_sai(self):
        self.assertEqual(pieces_of([Cue(1, 2, "(CROWD CHEERS)"), Cue(2, 3, "♪ [music] ♪")]), [])
        self.assertEqual(split_speaker("REID: Follow me."), ("Reid", "Follow me."))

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
    scene = Scene("Ripper Street", 2012, "Um jornalista morre.",
                  [Character("Edmund Reid", "m"), Character("Long Susan Hart", "f"), Character("Mathilda Reid", "f"),
                   Character("Dr. Amelia Frayn", "f")])

    def test_acha_personagem(self):
        self.assertEqual(self.scene.known("Long Susan").gender, "f")
        self.assertEqual(self.scene.known("Reid").name, "Edmund Reid")       # empate: o mais importante
        self.assertEqual(self.scene.known("Mathilda").name, "Mathilda Reid")
        self.assertIsNone(self.scene.known("Inspector"))

    def test_prompt_leva_genero_de_quem_aparece(self):
        _, user = build_prompt(model_for("translategemma:4b"), "eng", ["You send for me, Amelia?"], 7, [], self.scene,
                               ["Long Susan"])
        self.assertIn("Dr. Amelia Frayn (woman)", user)
        self.assertIn("7 = Long Susan Hart (woman)", user)
        self.assertNotIn("Mathilda", user)
        self.assertTrue(user.endswith("7: You send for me, Amelia?"))


if __name__ == "__main__":
    unittest.main()
