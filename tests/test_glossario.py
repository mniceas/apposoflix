"""Glossário da série (nomes das legendas pt de outros episódios) e sincronia pelo texto (transcrição traduzida)."""
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apposoflix import autosync, translate  # noqa: E402
from apposoflix.autosync import other_episode, sync_by_text  # noqa: E402
from apposoflix.glossary import names, romanized  # noqa: E402
from apposoflix.transcribe import Cue, write_srt  # noqa: E402
from apposoflix.translate import Scene, build_prompt, model_for  # noqa: E402

SYLLABLES = "ka ze mo ri ta lu ven dra pi so qui nel bar to fe ga mi ro sa du".split()


def lines(n, seed):
    """n falas com palavras inventadas (cada fala com duas palavras raras e algumas comuns), sempre as mesmas para a semente."""
    rnd = random.Random(seed)
    word = lambda: "".join(rnd.choice(SYLLABLES) for _ in range(3))  # noqa: E731
    return [f"Você viu {word()} perto do {word()} ontem?" for _ in range(n)]


def timed(texts, step=5.0, seed=1):
    rnd = random.Random(seed)
    out, t = [], 3.0
    for text in texts:
        d = rnd.uniform(1.0, 2.5)
        out.append((t, t + d, text))
        t += d + rnd.uniform(1.0, 4.0)
    return out


class GlossarioTest(unittest.TestCase):
    def subtitle(self, extra=()):
        base = ["Tao Wen chegou ao Pavilhão Nebulin.", "Eu sei.", "Onde está Tao Wen?", "O Pavilhão Nebulin caiu.",
                "Vamos, Tao Wen!", "Pare com isso.", "A Seita do Vento Quieto voltou.", "Pavilhão Nebulin é nosso.",
                "A Seita do Vento Quieto mente.", "Fale com a Seita do Vento Quieto.", "Seguiremos amanhã.", *extra]
        return base * 2

    def test_nomes_que_se_repetem(self):
        got = names([self.subtitle(), self.subtitle()])
        for name in ("Tao Wen", "Pavilhão Nebulin", "Seita do Vento Quieto"):
            self.assertIn(name, got)
        for word in ("Eu", "Pare", "Vamos", "Seguiremos", "Onde"):
            self.assertNotIn(word, got)

    def test_creditos_e_sons_ficam_de_fora(self):
        extra = ["Legendas: Equipe Lumen", "BoBoBoBo", "Revisado por Lumen"] * 3
        got = names([self.subtitle(extra)])
        self.assertFalse([g for g in got if "Equipe" in g or "Bo" in g or "Revisado" in g], got)

    def test_so_os_nomes_vao_para_a_etapa_em_ingles(self):
        self.assertEqual(romanized(["Tao Wen", "Pavilhão Nebulin", "Seita do Vento Quieto", "Liu"]), ["Tao Wen", "Liu"])

    def test_vai_no_pedido_ao_tradutor(self):
        scene = Scene(glossary=["Tao Wen", "Pavilhão Nebulin"])
        _, user = build_prompt(model_for(translate.FAST), "eng", ["Tao Wen is here."], 1, [], scene)
        self.assertIn("Tao Wen; Pavilhão Nebulin", user)
        _, english = build_prompt(model_for(translate.FAST), "chi", ["陶文来了"], 1, [], scene, target="en")
        self.assertIn("Names in this series (romanized): Tao Wen.", english)
        self.assertNotIn("Pavilhão", english)
        _, plain = build_prompt(model_for(translate.FAST), "eng", ["Hi."], 1, [], Scene())
        self.assertNotIn("Names and terms", plain)


class TradutorUsaOGlossarioTest(unittest.TestCase):
    """O TranslateWorker tira os nomes das legendas pt dos OUTROS vídeos da mesma pasta, nunca do próprio nem das geradas."""

    def test_de_onde_vem(self):
        from apposoflix import app as A
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.plan import Track
        from apposoflix.probe import MediaInfo
        tmp = Path(tempfile.mkdtemp())
        def ep(n, *subs):
            v = tmp / f"Mirante S01E0{n}.mkv"
            e = A.Episode(Pair(v, episode_key(v.name)), MediaInfo(path=v, duration=100.0, size=1, streams=[]), status="pronto")
            e.tracks = [Track("audio", stream=0, language="chi")]
            for name, lang, said in subs:
                p = tmp / name
                p.write_text(write_srt([Cue(i * 4.0, i * 4.0 + 1.37 + i % 5 * 0.21, said[i % len(said)]) for i in range(120)]))  # tempos quebrados: redondos têm cara de transcrição
                e.tracks.append(Track("subtitle", path=p, language=lang))
            return e
        names_pt = ["Onde está Tao Wen?", "Tao Wen voltou.", "O Pavilhão Nebulin caiu."]
        me = ep(1, ("Mirante S01E01.pt-BR.srt", "pt-br", ["Kiro Vash fala.", "Kiro Vash voltou.", "Kiro Vash!"]))
        other = ep(2, ("Mirante S01E02.pt-BR.srt", "pt-br", names_pt))
        made = ep(3, ("Mirante S01E03 [tradução].pt-BR.srt", "pt-br", ["Zed Orrin chegou.", "Zed Orrin!", "Zed Orrin?"]))
        english = ep(4, ("Mirante S01E04.en.srt", "eng", ["Mak Pell is here.", "Mak Pell!", "Mak Pell?"]))
        w = A.TranslateWorker([], tmp, translate.FAST, None, siblings=[me, other, made, english])
        got = w.scene(me).glossary
        self.assertIn("Tao Wen", got)
        self.assertIn("Pavilhão Nebulin", got)
        self.assertFalse({"Kiro Vash", "Zed Orrin", "Mak Pell"} & set(got), got)
        self.assertEqual(A.TranslateWorker([], tmp, translate.FAST, None).scene(me).glossary, [], "sem outros vídeos, nada")


class SincroniaPeloTextoTest(unittest.TestCase):
    def test_acha_os_trechos_e_a_taxa_de_quadros(self):
        texts = lines(240, 5)
        heard = timed(texts)
        cut = heard[120][0]
        # a legenda: até a metade 40 s atrasada, depois 15 s adiantada
        mine = [(a + 40, b + 40, t) if a < cut else (a - 15, b - 15, t) for a, b, t in heard]
        r = sync_by_text(heard, mine)
        self.assertTrue(r.reliable, r)
        self.assertEqual([round(o) for _, o in r.segments if o is not None][:1], [-40])
        self.assertEqual(round([o for _, o in r.segments if o is not None][-1]), 15)

    def test_atraso_unico(self):
        heard = timed(lines(150, 6))
        r = sync_by_text(heard, [(a - 160, b - 160, t) for a, b, t in heard if a > 170])
        self.assertTrue(r.reliable)
        self.assertEqual((round(r.offset), r.segments), (160, ()))

    def test_outro_episodio(self):
        heard = timed(lines(150, 6))
        r = sync_by_text(heard, timed(lines(150, 9), seed=2))
        self.assertFalse(r.reliable)
        self.assertTrue(other_episode(r))

    def test_poucas_palavras_em_comum(self):
        heard = timed(["Sim."] * 50)
        with self.assertRaises(autosync.SyncError):
            sync_by_text(heard, heard)


class SyncWorkerPeloTextoTest(unittest.TestCase):
    """O tempo das falas não deu certeza: a transcrição é traduzida (uma vez, fica guardada) e alinhada pelo texto."""

    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.qt = QApplication.instance() or QApplication([])

    def test_traduz_uma_vez_e_alinha(self):
        from apposoflix import app as A
        from apposoflix.match import Pair
        from apposoflix.naming import episode_key
        from apposoflix.plan import Track
        from apposoflix.probe import MediaInfo
        tmp = Path(tempfile.mkdtemp())
        texts = lines(150, 4)
        heard = timed(texts)
        transcript = tmp / "Mirante S01E01 [transcrição].zh.srt"
        transcript.write_text(write_srt([Cue(a, b, f"中文 {i}") for i, (a, b, _) in enumerate(heard)]))
        sub = tmp / "Mirante S01E01.pt-BR.srt"
        sub.write_text(write_srt([Cue(a + 30, b + 30, t) for a, b, t in heard]))
        v = tmp / "Mirante S01E01.mkv"
        ep = A.Episode(Pair(v, episode_key(v.name)), MediaInfo(path=v, duration=900.0, size=1, streams=[]), status="pronto")
        t = Track("subtitle", path=sub, language="pt-br")
        ep.tracks = [Track("audio", stream=0, language="chi"), t]
        calls = []

        def fake_translate(cues, lang, model, progress=None, **k):
            calls.append(lang)
            return [Cue(c.start, c.end, texts[int(c.text.split()[1])]) for c in cues]
        worker = A.SyncWorker([(ep, t)], tmp / "geradas")
        with mock.patch.object(translate, "installed_models", lambda *a, **k: [translate.FAST]), \
                mock.patch.object(translate, "translate_cues", fake_translate):
            r = worker._by_text(ep, t, transcript, "chi")
            again = worker._by_text(ep, t, transcript, "chi")
        self.assertTrue(r.reliable)
        self.assertEqual(round(r.offset), -30)
        self.assertEqual(round(again.offset), -30)
        self.assertEqual(calls, ["chi"], "a tradução fica guardada")
        self.assertTrue((tmp / "geradas" / "Mirante S01E01 [transcrição traduzida].pt-BR.srt").exists())

    def test_sem_o_modelo_nao_faz_nada(self):
        from apposoflix import app as A
        from apposoflix.plan import Track
        tmp = Path(tempfile.mkdtemp())
        p = tmp / "t.srt"
        p.write_text(write_srt([Cue(1, 2, "中文")]))
        sub = tmp / "s.srt"
        sub.write_text(write_srt([Cue(1, 2, "Oi")]))
        ep = mock.Mock(info=None, pair=mock.Mock(video=tmp / "v.mkv"))
        worker = A.SyncWorker([], tmp)
        with mock.patch.object(translate, "installed_models", lambda *a, **k: []):
            self.assertIsNone(worker._by_text(ep, Track("subtitle", path=sub, language="pt-br"), p, "chi"))
        self.assertIsNone(worker._by_text(ep, Track("subtitle", path=sub, language="fre"), p, "chi"), "só pt e inglês")


if __name__ == "__main__":
    unittest.main()
