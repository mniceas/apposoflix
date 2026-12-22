"""Episódio dividido em arquivos ("… S04E01 - Título Part 1/Part 2"): o TMDB lista um episódio só, e a saída
vira "Série S04E01 - pt1/pt2" (o Jellyfin junta as partes num item). Nomes inventados."""
import unittest
from pathlib import Path

from tests.harness import Bench, sub, video

from apposoflix.library import Identity, jellyfin_stem
from apposoflix.match import pair
from apposoflix.naming import EpisodeKey, episode_key, ranges


class NomeTest(unittest.TestCase):
    def test_parte_depois_do_episodio(self):
        cases = {
            "Mirante (2012) - S04E01 - A Casa Part 1 (1080p BluRay x265).mkv": EpisodeKey(4, 1, 1),
            "Mirante (2012) - S04E01 - A Casa Part 2 (1080p BluRay x265).mkv": EpisodeKey(4, 1, 2),
            "Mirante S02E01 pt2 720p.mkv": EpisodeKey(2, 1, 2),
            "Mirante - 05 Parte 2.mkv": EpisodeKey(None, 5, 2),
            "Mirante S01E02 CD1.avi": EpisodeKey(1, 2, 1),
        }
        for name, key in cases.items():
            self.assertEqual(episode_key(name), key, name)

    def test_o_que_nao_e_parte(self):
        for name, key in {"Aventura Part 5 - 01 [BD-1080p].mkv": EpisodeKey(None, 1),    # parte da série, antes do número
                          "Mirante S01E03 - Part of the Plan.mkv": EpisodeKey(1, 3),       # palavra do título
                          "Mirante S01E05 1080p Part 2.mkv": EpisodeKey(1, 5)}.items():    # depois da parte técnica
            self.assertEqual(episode_key(name), key, name)

    def test_parte_sozinha_na_pasta_e_titulo(self):
        d = Path("/x/Season 1")
        pairs, _ = pair([d / "Mirante S01E01 - Encontro Part 2.mkv", d / "Mirante S01E02.mkv"], [])
        self.assertEqual([p.key for p in pairs], [EpisodeKey(1, 1), EpisodeKey(1, 2)])

    def test_legendas_por_parte(self):
        d = Path("/x/Season 4")
        pairs, left = pair([d / "M S04E01 Part 1.mkv", d / "M S04E01 Part 2.mkv", d / "M S04E02.mkv"],
                           [d / "M S04E01 Part 2.pt-BR.srt", d / "M S04E01.en.srt", d / "M S04E02 x.srt"])
        got = {p.key.label(): [s.path.name for s in p.subtitles] for p in pairs}
        self.assertEqual(got, {"S04E01 parte 1": [], "S04E01 parte 2": ["M S04E01 Part 2.pt-BR.srt"],
                               "S04E02": ["M S04E02 x.srt"]})
        self.assertEqual([s.path.name for s in left], ["M S04E01.en.srt"], "sem parte: não dá para saber de qual")

    def test_nome_de_saida_e_lista(self):
        ident = Identity("serie", "Mirante", 2012, 9001)
        self.assertEqual(jellyfin_stem(ident, EpisodeKey(4, 1, 2)), "Mirante S04E01 - pt2")
        self.assertEqual(jellyfin_stem(ident, EpisodeKey(4, 1)), "Mirante S04E01")
        self.assertEqual(ranges([EpisodeKey(4, 1, 1), EpisodeKey(4, 1, 2), EpisodeKey(4, 2)]), "S04E01, S04E02")


class PartesNaAbaTest(unittest.TestCase):
    def test_processa_as_duas_partes_sem_conflito(self):
        b = Bench(self)
        ws = b.workspace()
        season = b.root / "Downloads" / "Mirante" / "Season 04"
        for n in (1, 2):
            video(season / f"Mirante (2012) - S04E01 - A Casa Part {n} (1080p BluRay x265).mkv")
            sub(season / f"Mirante (2012) - S04E01 - A Casa Part {n} (1080p BluRay x265).pt-BR.srt")
        ws.add_paths([str(season.parent)])
        b.idle(ws)
        self.assertEqual(sorted(ep.pair.key.part for ep in ws.episodes), [1, 2])
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("library_here"))
        ws.start()
        b.idle(ws, 60)
        outs = sorted(Path(ep.done_output).name for ep in ws.episodes)
        self.assertEqual(outs, ["Mirante S04E01 - pt1.mkv", "Mirante S04E01 - pt2.mkv"])


if __name__ == "__main__":
    unittest.main()
