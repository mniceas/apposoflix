"""Legenda marcada só "por": o texto diz se é português do Brasil ou de Portugal (série coreana real tinha as duas)."""
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from apposoflix import naming
from apposoflix.naming import SubTags, flag, portuguese_variant
from apposoflix.plan import external_track, find_variants, tracks_from
from apposoflix.probe import MediaInfo, Stream, probe

BR = ["Você está fazendo o quê aqui?", "Eu tô esperando o rei.", "Pra onde você vai?", "Estamos chegando no portão.",
      "Ele está dormindo agora.", "Vocês estão mentindo pra mim.", "Quando eu cheguei, ele estava olhando o mar.",
      "Eu entendo, mas está chovendo.", "Ninguém está comendo nada."]
PT = ["O que estás a fazer aqui?", "Estou a esperar o rei.", "Para onde vais?", "Estamos a chegar ao portão.",
      "Ele está a dormir agora.", "Estão a mentir-me.", "Quando cheguei, ele estava a olhar o mar.",
      "Tens razão, mas está a chover.", "Queres vir connosco?"]


def srt(lines):
    return "".join(f"{i + 1}\n00:00:{i:02},100 --> 00:00:{i:02},900\n{t}\n\n" for i, t in enumerate(lines))


class VarianteTest(unittest.TestCase):
    def test_pelo_texto(self):
        self.assertEqual(portuguese_variant(" ".join(BR * 2)), "pt-br")
        self.assertEqual(portuguese_variant(" ".join(PT * 2)), "pt-pt")
        self.assertIsNone(portuguese_variant("Sim. Não. Quando? Vossa Majestade."), "pouco texto")
        self.assertIsNone(portuguese_variant(" ".join((BR + PT) * 2)), "sem vantagem clara")

    def test_sem_provas_o_nome_vai_completo(self):
        """Relato do usuário: bandeira do Brasil com "Português" só."""
        def tracks(*langs):
            streams = [Stream(i, kind, "x", code, title) for i, (kind, code, title) in enumerate(langs)]
            return [(t.language, t.final_title()) for t in tracks_from(MediaInfo(Path("a.mkv"), 10, 10, streams=streams))]
        br = ("pt-br", "Português Brasileiro")
        self.assertEqual(tracks(("audio", "por", ""), ("subtitle", "por", "")), [br, br])
        # ao lado de uma que diz ser do Brasil, a outra pode ser a de Portugal: fica sem variante e sem bandeira
        self.assertEqual([k for k, _ in tracks(("subtitle", "por", ""), ("subtitle", "por", "Brazilian"))], ["por", "pt-br"])
        self.assertEqual(flag("por"), "por")
        with mock.patch.object(naming, "PREFERRED", ["pt-pt"]):
            self.assertEqual(tracks(("audio", "por", "")), [("pt-pt", "Português de Portugal")])

    def test_arquivo_e_faixas_do_video(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        (d / "br.srt").write_text(srt(BR * 2))
        (d / "pt.srt").write_text(srt(PT * 2))
        self.assertEqual(external_track(d / "pt.srt", SubTags("por", False, False)).language, "pt-pt")
        v = d / "v.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=1:d=20", "-i", d / "pt.srt", "-i", d / "br.srt",
                        "-map", "0", "-map", "1", "-map", "2", "-c:v", "mpeg4", "-c:s", "srt",
                        "-metadata:s:s:0", "language=por", "-metadata:s:s:1", "language=por", v], check=True)
        info = probe(v)
        find_variants(info)
        subs = [(t.language, t.final_title()) for t in tracks_from(info) if t.kind == "subtitle"]
        self.assertEqual(subs, [("pt-pt", "Português de Portugal"), ("pt-br", "Português Brasileiro")])


if __name__ == "__main__":
    unittest.main()
