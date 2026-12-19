import unittest
from pathlib import Path

from apposoflix.library import Identity, guess_year, identify, jellyfin_stem, library_path, movie_title, safe
from apposoflix.naming import EpisodeKey


class LibraryTest(unittest.TestCase):
    def test_ano(self):
        self.assertEqual(guess_year("Harbor Godmothers (2003)"), 2003)
        self.assertEqual(guess_year("Memories.1995.1080p.BluRay.x264"), 1995)
        self.assertIsNone(guess_year("Show 1080p x265"))

    def test_filme(self):
        p = Path("/f/Kaze no Umi (2013)/The.Sea.Wind.2013.1080p.BluRay.x264.mkv")
        self.assertEqual(movie_title(p), "The Sea Wind")
        i = identify(p, None)
        self.assertEqual((i.kind, i.year), ("filme", 2013))
        self.assertEqual(str(library_path(Path("/J/Filmes"), i, None, "mkv")),
                         "/J/Filmes/The Sea Wind (2013)/The Sea Wind (2013).mkv")

    def test_serie(self):
        p = Path("/d/Nora Vidal and the Lanterns (2023)/S3/Nora.Vidal.S03E05.1080p.mkv")
        i = identify(p, EpisodeKey(3, 5))
        self.assertEqual((i.kind, i.title, i.year), ("serie", "Nora Vidal and the Lanterns", 2023))
        i.tmdb_id = 112
        self.assertEqual(str(library_path(Path("/J/Séries"), i, EpisodeKey(3, 5), "mkv")),
                         "/J/Séries/Nora Vidal and the Lanterns (2023) [tmdbid-112]/Season 03/"
                         "Nora Vidal and the Lanterns S03E05.mkv")

    def test_ntfs(self):
        self.assertEqual(safe("Orla: The Last Ferry?"), "Orla - The Last Ferry")
        self.assertEqual(jellyfin_stem(Identity("filme", "Viagem: Improvável", 1996), None), "Viagem - Improvável (1996)")

    def test_pasta_completa_junto_do_video(self):
        from apposoflix.library import library_root_here
        show = Identity("serie", "Nora Vidal", 2023, 7)
        base = Path("/d")
        # temporadas de uma série caem na mesma pasta principal
        self.assertEqual(library_root_here(base / "Nora/S1/a.mkv", show), base / "Nora")
        self.assertEqual(library_root_here(base / "Nora/Season 02/a.mkv", show), base / "Nora")
        self.assertEqual(library_root_here(base / "Nora.S03.WEB/a.mkv", show), base / "Nora.S03.WEB")
        # já é a pasta da obra: não cria outra dentro
        self.assertEqual(library_root_here(base / "Nora Vidal (2023) [tmdbid-7]/Season 01/a.mkv", show), base)
