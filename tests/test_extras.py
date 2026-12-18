import tempfile
import unittest
from pathlib import Path

from apposoflix.naming import EpisodeKey, guess_language, series_name
from apposoflix.plan import Options, Plan, _fill, output_path, space_problems
from apposoflix.probe import MediaInfo

PT = "Não sei o que você está fazendo aqui. Então tá, muito obrigado. Ele já foi embora, né? " * 6
EN = "I don't know what you are doing here. Yes, we can go there and they will know it's fine. " * 6
ES = "No sé qué está haciendo usted aquí. Pero gracias, muy bueno, vamos ahora. ¿Dónde está todo? " * 6


def srt(text):
    return "".join(f"{i}\n00:00:0{i % 10},000 --> 00:00:0{i % 10},900\n{line.strip()}\n\n"
                   for i, line in enumerate(text.split(". "), 1))


class LanguageTest(unittest.TestCase):
    def test_pelo_texto(self):
        with tempfile.TemporaryDirectory() as d:
            for name, text, enc, want in (("a.srt", PT, "cp1252", "pt-br"), ("b.srt", EN, "utf-8", "eng"),
                                          ("c.srt", ES, "utf-8", "spa"), ("d.srt", "Oi. Tchau.", "utf-8", None)):
                p = Path(d) / name
                p.write_bytes(srt(text).encode(enc))
                self.assertEqual(guess_language(p), want, name)


class NamesTest(unittest.TestCase):
    def test_serie_pela_pasta(self):
        self.assertEqual(series_name("/m/Ripper Street (2012)/Season 3 (AAC 5.1)/x.mkv"), "Ripper Street (2012)")
        self.assertEqual(series_name("/m/Animes/CyberSix (1999)/S1/x.mkv"), "CyberSix (1999)")
        self.assertEqual(series_name("/m/Animes/Claymore/x.mkv"), "Claymore")

    def test_padrao_jellyfin(self):
        f = lambda p, k: _fill("{serie} {ep}", Path(p), k)
        self.assertEqual(f("/m/CyberSix (1999)/S1/CyberSix S1 - 01.mkv", EpisodeKey(1, 1)), "CyberSix (1999) S01E01")
        self.assertEqual(f("/m/Claymore/Claymore - 05.mkv", EpisodeKey(None, 5)), "Claymore S01E05")
        self.assertEqual(f("/m/Filmes/Alien (1979)/Alien (1979).mkv", None), "Alien (1979)")

    def test_caracteres_proibidos_no_ntfs(self):
        self.assertEqual(_fill("{name}", Path("/m/a/Avatar: O Último?.mkv"), None), "Avatar O Último")


class OutputTest(unittest.TestCase):
    info = MediaInfo(Path("/m/Filmes/The Hunger Games (2012)/The Hunger Games (2012).mkv"))

    def test_pasta_nova_ao_lado(self):
        out = output_path(self.info, Options(output_mode="subfolder", subfolder_template="{name}-apposoflix"))
        self.assertEqual(out, Path("/m/Filmes/The Hunger Games (2012)/The Hunger Games (2012)-apposoflix/"
                                   "The Hunger Games (2012).mkv"))

    def test_outra_pasta_mantendo_subpastas(self):
        out = output_path(self.info, Options(output_mode="custom", output_dir=Path("/x"), source_root=Path("/m")))
        self.assertEqual(out, Path("/x/Filmes/The Hunger Games (2012)/The Hunger Games (2012).mkv"))

    def test_mesma_pasta_nao_sobrescreve(self):
        self.assertIn("[ApposoFlix]", output_path(self.info, Options()).name)


class SpaceTest(unittest.TestCase):
    def test_avisa_quando_nao_cabe(self):
        with tempfile.TemporaryDirectory() as d:
            info = MediaInfo(Path(d) / "a.mkv", size=10 * 1024**5)   # 10 PB: não cabe em lugar nenhum
            plan = Plan(info, Path(d) / "out" / "a.mkv", Path(d) / "t.mkv", [])
            self.assertEqual(len(space_problems([plan], Options())), 1)
            info.size = 1024
            self.assertEqual(space_problems([plan], Options(), margin=0), [])


if __name__ == "__main__":
    unittest.main()


class ReleaseNameTest(unittest.TestCase):
    def test_limpa_pasta_de_download(self):
        from apposoflix.naming import clean_release_name as c
        self.assertEqual(c("Percy Jackson and the Olympians S03E01-02.1080p.WEB-DL.DUAL.5.1"), "Percy Jackson and the Olympians")
        self.assertEqual(c("Percy.Jackson.and.the.Olympians.S03E03-04.1080p.WEB-DL.x264.DUAL.5.1"), "Percy Jackson and the Olympians")
        self.assertEqual(c("Percy Jackson e os Olimpianos S03E05-06 WEB-DL 1080p x264 DUAL 5.1"), "Percy Jackson e os Olimpianos")

    def test_nao_mexe_em_nome_normal(self):
        from apposoflix.naming import clean_release_name as c
        for n in ("Ripper Street (2012)", "CyberSix (1999)", "JoJo's Bizarre Adventure", "Mr. Robot", "S.W.A.T. (2017)",
                  "Kaze Tachinu (2013)", "cyber"):
            self.assertEqual(c(n), n)
