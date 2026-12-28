"""Séries baixadas com o nome da parte ("Obra Part 6 - Vento Sul (Part 3)"). Nomes inventados."""
import unittest
from pathlib import Path

from apposoflix import library, naming
from apposoflix.tmdb import TMDB, Work, search_names


class NomeDaParteTest(unittest.TestCase):
    def test_resolucao_nao_e_ano(self):
        p = Path("/x/[Grupo] Mirante Vento Sul 25-38 (1920x1080 Blu-Ray Opus)/[Grupo] Mirante Vento Sul 31 (1920x1080 Blu-Ray Opus) v2 [AAAA1111].mkv")
        key = naming.episode_key(p)
        self.assertEqual((key.season, key.episode), (None, 31))
        ident = library.identify(p, key)
        self.assertEqual((ident.kind, ident.title, ident.year), ("serie", "Mirante Vento Sul 25-38", None))

    def test_sem_a_parte_so_em_serie(self):
        self.assertIn("Mirante", search_names("Mirante Part 6 - Vento Sul (Part 3)", True))
        self.assertIn("Mirante Vento Sul", search_names("Mirante Vento Sul 25-38", True))
        self.assertEqual(search_names("Mirante Part 2"), ["Mirante Part 2", "Mirante Part 2"])

    def test_nome_da_temporada_sem_traco(self):
        class Fake(TMDB):
            def __init__(self):
                pass

            def search(self, kind, query, year=None):
                return [Work("serie", 7, "Mirante", "Mirante", 2012)] if query == "Mirante" else []

            def season_names(self, _id):
                return {1: ["Terra Firme"], 5: ["Vento Sul"]}
        found, used = Fake().find("serie", "Mirante Vento Sul 25-38")
        self.assertEqual(([w.id for w in found], used), ([7], "Mirante"))
        self.assertEqual(Fake().find("serie", "Mirante Outra Coisa")[0], [], "nenhuma temporada com esse nome: não adivinha")
        self.assertEqual(Fake().find("filme", "Mirante Part 2")[0], [], "filme: parte 2 é outra obra")


class TituloDasFaixasTest(unittest.TestCase):
    def test_titulo_acompanha_a_temporada_achada(self):
        """Dizia "Faixas de E31" até clicar no episódio, mesmo com a lista já em S05E31."""
        from apposoflix.naming import EpisodeKey
        from .harness import Bench
        from .test_capitulos import video
        b = Bench(self)
        d = b.root / "Mirante"
        d.mkdir()
        video(d / "Mirante - 31.mkv")
        ws = b.window().ws
        ws.add_paths([str(d)])
        b.idle(ws)
        ep = ws.episodes[0]
        ws.table.selectRow(0)
        work = Work("serie", 9001, "Mirante", "Mirante", 2024, season_list=[(5, "Vento Sul", 38)])
        ws._metadata_done([ep], work, {}, None, "", {id(ep): EpisodeKey(5, 31)})
        self.assertEqual(ws.tracks_title_text, "Faixas de S05E31")


if __name__ == "__main__":
    unittest.main()
