import unittest
from pathlib import Path

from apposoflix.naming import subtitle_tags
from apposoflix.plan import apply_to, tracks_from
from apposoflix.probe import MediaInfo, Stream


def episode(n, subs=()):
    """Um episódio como o CyberSix: 2 áudios 'eng' iguais + legenda pt embutida."""
    info = MediaInfo(Path(f"/x/CyberSix - {n:02d}.mkv"), streams=[
        Stream(0, "video", "h264"),
        Stream(1, "audio", "ac3", "eng", "Stereo", default=True, channels=2),
        Stream(2, "audio", "ac3", "eng", "Stereo", default=True, channels=2),
        Stream(3, "subtitle", "subrip", "por", default=True),
    ])
    files = [(Path(f"/x/{s.format(n=n)}"), subtitle_tags(s.format(n=n))) for s in subs]
    return tracks_from(info, files)


class ApplyTest(unittest.TestCase):
    def test_copia_correcao_do_audio_para_a_temporada(self):
        modelo = episode(1)
        modelo[1].language, modelo[1].title, modelo[1].default = "pt-br", "Dublado", True
        modelo[0].default = False
        modelo[0].title = "Original"
        outros = [episode(n) for n in range(2, 5)]
        for ep in outros:
            done, missing = apply_to(modelo, ep)
            self.assertEqual((done, missing), (3, 0))
            self.assertEqual([(t.language, t.title, t.default) for t in ep if t.kind == "audio"],
                             [("eng", "Original", False), ("pt-br", "Dublado", True)])

    def test_nome_do_arquivo_fica_se_nao_foi_mudado(self):
        modelo = episode(1)
        alvo = episode(2)
        alvo[0].title = alvo[0].orig_title = "Stereo (ep 2)"
        apply_to(modelo, alvo)
        self.assertEqual(alvo[0].title, "Stereo (ep 2)")

    def test_legendas_externas_casam_pelo_idioma(self):
        modelo = episode(1, ["cyber.s01e{n:02d}.pt-BR.srt", "cyber.s01e{n:02d}.en.srt"])
        en = next(t for t in modelo if t.external and t.language == "eng")
        en.keep = False
        alvo = episode(2, ["cyber.s01e{n:02d}.en.srt", "cyber.s01e{n:02d}.pt-BR.srt"])
        apply_to(modelo, alvo)
        self.assertFalse(next(t for t in alvo if t.external and t.language == "eng").keep)
        self.assertTrue(next(t for t in alvo if t.external and t.language == "pt-br").keep)

    def test_copia_ordem_e_sincronia(self):
        modelo = episode(1, ["cyber.s01e{n:02d}.pt-BR.srt"])
        modelo[2], modelo[3] = modelo[3], modelo[2]       # legenda nova antes da embutida
        modelo[2].offset = -0.8
        modelo[0], modelo[1] = modelo[1], modelo[0]       # 2º áudio primeiro
        alvo = episode(2, ["cyber.s01e{n:02d}.pt-BR.srt"])
        apply_to(modelo, alvo)
        self.assertEqual([(t.stream, t.external) for t in alvo], [(2, False), (1, False), (None, True), (3, False)])
        self.assertEqual(alvo[2].offset, -0.8)

    def test_so_um_padrao(self):
        modelo = episode(1, ["cyber.s01e{n:02d}.pt-BR.srt"])
        alvo = episode(2)  # sem a legenda externa: a embutida continua padrão
        apply_to(modelo, alvo)
        self.assertEqual(sum(t.default for t in alvo if t.kind == "subtitle"), 1)
        self.assertEqual(sum(t.default for t in alvo if t.kind == "audio"), 1)

    def test_legenda_nova_vira_padrao_no_lugar_da_embutida(self):
        ep = episode(1, ["cyber.s01e{n:02d}.pt-BR.srt"])
        self.assertEqual([(t.external, t.default) for t in ep if t.kind == "subtitle"], [(False, False), (True, True)])


if __name__ == "__main__":
    unittest.main()
