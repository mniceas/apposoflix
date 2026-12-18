import unittest
from pathlib import Path

from apposoflix.library import Identity, guess_year, identify, jellyfin_stem, library_path, movie_title, safe
from apposoflix.naming import EpisodeKey


class LibraryTest(unittest.TestCase):
    def test_ano(self):
        self.assertEqual(guess_year("Tokyo Godfathers (2003)"), 2003)
        self.assertEqual(guess_year("Memories.1995.1080p.BluRay.x264"), 1995)
        self.assertIsNone(guess_year("Show 1080p x265"))

    def test_filme(self):
        p = Path("/f/Kaze Tachinu (2013)/The.Wind.Rises.2013.1080p.BluRay.x264.mkv")
        self.assertEqual(movie_title(p), "The Wind Rises")
        i = identify(p, None)
        self.assertEqual((i.kind, i.year), ("filme", 2013))
        self.assertEqual(str(library_path(Path("/J/Filmes"), i, None, "mkv")),
                         "/J/Filmes/The Wind Rises (2013)/The Wind Rises (2013).mkv")

    def test_serie(self):
        p = Path("/d/Percy Jackson and the Olympians (2023)/S3/Percy.Jackson.S03E05.1080p.mkv")
        i = identify(p, EpisodeKey(3, 5))
        self.assertEqual((i.kind, i.title, i.year), ("serie", "Percy Jackson and the Olympians", 2023))
        i.tmdb_id = 112
        self.assertEqual(str(library_path(Path("/J/Séries"), i, EpisodeKey(3, 5), "mkv")),
                         "/J/Séries/Percy Jackson and the Olympians (2023) [tmdbid-112]/Season 03/"
                         "Percy Jackson and the Olympians S03E05.mkv")

    def test_ntfs(self):
        self.assertEqual(safe("Avatar: The Last Airbender?"), "Avatar - The Last Airbender")
        self.assertEqual(jellyfin_stem(Identity("filme", "Missão: Impossível", 1996), None), "Missão - Impossível (1996)")
