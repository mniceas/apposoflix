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


def percy(subs):
    """Temporada com faixas diferentes por episódio (como Percy Jackson S03: 33 legendas nos 1–4, 3 nos 5–8)."""
    streams = [Stream(0, "video", "h264"), Stream(1, "audio", "eac3", "por", "Portuguese (Brazil)", default=True),
               Stream(2, "audio", "eac3", "eng", "English")]
    streams += [Stream(3 + i, "subtitle", "subrip", lang, title) for i, (lang, title) in enumerate(subs)]
    return tracks_from(MediaInfo(Path("/x/p.mkv"), streams=streams))


class ApplyTest(unittest.TestCase):
    def test_casa_legendas_pelo_idioma_e_forcada_nao_pela_posicao(self):
        modelo = percy([("por", "Portuguese (Brazil) [Forced]"), ("por", "Portuguese (Brazil)"),
                        ("eng", "English [SDH]"), ("ara", "Arabic"), ("por", "Portuguese (Portugal)")])
        alvo = percy([("por", "Portuguese (Brazil)"), ("por", "pt-BR--forced--"), ("eng", "English [CC]")])
        for t in modelo:
            if t.kind == "subtitle":
                t.keep = t.language == "pt-br" and not t.forced     # só a pt-BR completa
        apply_to(modelo, alvo)
        subs = [(t.orig_title, t.keep) for t in alvo if t.kind == "subtitle"]
        self.assertIn(("Portuguese (Brazil)", True), subs)
        self.assertIn(("pt-BR--forced--", False), subs)
        self.assertIn(("English [CC]", False), subs)

    def test_variante_e_marcacoes_pelo_nome_da_faixa(self):
        t = percy([("por", "Brazilian (Forced)"), ("por", "European"), ("spa", "Latin American"), ("eng", "SDH")])
        subs = [(x.language, x.forced, x.sdh) for x in t if x.kind == "subtitle"]
        self.assertEqual(subs, [("pt-br", True, False), ("pt-pt", False, False), ("es-419", False, False),
                                ("eng", False, True)])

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


class KeepLanguagesTest(unittest.TestCase):
    def test_so_portugues_e_ingles(self):
        from apposoflix.plan import keep_languages
        t = percy([("por", "Portuguese (Brazil) [Forced]"), ("por", "Portuguese (Brazil)"), ("eng", "English [SDH]"),
                   ("ara", "Arabic"), ("jpn", "Japanese")])
        keep_languages(t, {"pt-br", "eng"}, {"pt-br", "eng"})
        self.assertEqual([x.language for x in t if x.keep and x.kind == "subtitle"], ["pt-br", "pt-br", "eng"])
        padrao = [x for x in t if x.kind == "subtitle" and x.default]
        self.assertEqual([(x.language, x.forced) for x in padrao], [("pt-br", False)])

    def test_nunca_fica_mudo(self):
        from apposoflix.plan import keep_languages
        t = percy([])
        notes = keep_languages(t, {"jpn"}, set())
        self.assertEqual([x.language for x in t if x.kind == "audio" and x.keep], ["pt-br"])
        self.assertTrue(notes)
