import unittest

from apposoflix.naming import EpisodeKey, episode_key, subtitle_tags


class EpisodeKeyTest(unittest.TestCase):
    def check(self, name, season, ep):
        self.assertEqual(episode_key(name), EpisodeKey(season, ep), name)

    def test_padroes(self):
        self.check("Show.S01E05.1080p.WEB-DL.x264.mkv", 1, 5)
        self.check("Show S01 E05 Title.mkv", 1, 5)
        self.check("show.s1e5.srt", 1, 5)
        self.check("Show 1x05.srt", 1, 5)
        self.check("Show - Episode 7 [1080p].mkv", None, 7)
        self.check("Show Ep.12.srt", None, 12)
        self.check("Show - 05 [BD-1080p].mkv", None, 5)
        self.check("[Grupo] Show - 05v2 (1080p) [ABCD1234].mkv", None, 5)
        self.check("Show_-_23_[720p].mkv", None, 23)
        self.check("Show Capítulo 3.srt", None, 3)

    def test_ruido_nao_vira_episodio(self):
        self.check("Show (2019) - 04 [1080p x265 10bit AAC5.1].mkv", None, 4)
        self.check("Show 2160p - 08.mkv", None, 8)

    def test_filme_de_release_nao_vira_episodio(self):
        """"6CH" (áudio), número de quem subiu no fim e continuação de filme não são episódio (relatório da 0.6.3)."""
        for name in ("Harbor.Street.2017.1080p.BluRay.6CH.x264.DUAL-GRUPO.mkv",
                     "Kazemori.2019.1080p.WEB-DL.2CH.x264.DUAL-WWW.SITE.TV.mkv",
                     "Kazemori (2001) BrRip 1080p Dual Audio - 1046.mkv",
                     "NeonSete.2.2004.1080p.mkv",
                     "NeonSete 2 (2025).mkv",
                     "Nora Vidal 1080p AC3 DTS-HD.mkv"):
            self.assertIsNone(episode_key(name), name)
        self.check("[Grupo] Show - 1046 [1080p].mkv", None, 1046)     # numeração corrida de anime continua valendo

    def test_kishibe_rohan(self):
        # "Episode 5" é o título; vale o S01E01
        self.check("Thus Spoke Kishibe Rohan S01 E01 Episode 5 Millionaire Village.mkv", 1, 1)

    def test_temporada_pela_pasta(self):
        self.check("/x/Lulu/S4/Lulu - Silver Rain - 01 [BD-1080p].mkv", 4, 1)
        self.check("/x/Show/Temporada 2/Show - 03.mkv", 2, 3)

    def test_sem_numero(self):
        self.assertIsNone(episode_key("Paper Dolls - OVA (2003).mkv"))


class SubTagsTest(unittest.TestCase):
    def check(self, name, lang, forced=False, sdh=False):
        t = subtitle_tags(name)
        self.assertEqual((t.language, t.forced, t.sdh), (lang, forced, sdh), name)

    def test_idiomas(self):
        self.check("Show.S01E05.pt-BR.srt", "pt-br")
        self.check("Show.S01E05.pt_br.srt", "pt-br")
        self.check("Show.S01E05.PTBR.srt", "pt-br")
        self.check("Show S01E05 pt.br.srt", "pt-br")
        self.check("Show.S01E05.por.srt", "por")
        self.check("Show.S01E05.en.srt", "eng")
        self.check("Show.S01E05.English.srt", "eng")
        self.check("Show.S01E05.es-419.srt", "es-419")
        self.check("Show.S01E05.jpn.ass", "jpn")
        self.check("Show.S01E05.srt", "und")

    def test_marcacoes(self):
        self.check("Show.S01E05.pt-BR.forced.srt", "pt-br", forced=True)
        self.check("Show.S01E05.pt-BR.Forçada.srt", "pt-br", forced=True)
        self.check("Show.S01E05.en.sdh.srt", "eng", sdh=True)
        self.check("Show.S01E05.eng.signs.ass", "eng", forced=True)

    def test_palavras_que_nao_sao_idioma(self):
        # "Brasil" no título não deve atrapalhar uma legenda marcada como inglês no fim
        self.check("Show.S01E05.en.srt", "eng")
        self.check("The.Pt.Show.S01E05.en.srt", "eng")


class RangesTest(unittest.TestCase):
    def test_episodios_seguidos(self):
        from apposoflix.naming import EpisodeKey as K, ranges
        self.assertEqual(ranges([K(4, n) for n in (2, 3, 4, 6, 7)] + [K(5, 1), K(None, 9)]), "E09, S04E02–E04, S04E06, S04E07, S05E01")
        self.assertEqual(ranges([K(1, n) for n in range(1, 30, 2)], 2), "S01E01, S01E03…")


if __name__ == "__main__":
    unittest.main()
