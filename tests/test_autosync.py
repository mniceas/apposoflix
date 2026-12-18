import random
import unittest

from apposoflix.autosync import RATE, cue_signal, find_offset


def falas(n=300, seed=1):
    rnd = random.Random(seed)
    t, out = 5.0, []
    for _ in range(n):
        t += rnd.uniform(0.5, 6)
        d = rnd.uniform(0.8, 4)
        out.append((t, t + d))
        t += d
    return out


class AutoSyncTest(unittest.TestCase):
    def setUp(self):
        self.cues = falas()
        self.ref = cue_signal(self.cues, int((self.cues[-1][1] + 60) * RATE))

    def test_acha_atraso(self):
        errada = [(a - 2.5, b - 2.5) for a, b in self.cues]   # legenda adiantada 2,5 s
        offset, scale, conf = find_offset(self.ref, errada)
        self.assertAlmostEqual(offset, 2.5, delta=0.02)
        self.assertEqual(scale, 1.0)
        self.assertGreater(conf, 8)

    def test_acha_taxa_de_quadros(self):
        errada = [(a * 23.976 / 25, b * 23.976 / 25) for a, b in self.cues]   # feita para 25 fps
        offset, scale, conf = find_offset(self.ref, errada)
        self.assertAlmostEqual(scale, 25 / 23.976, places=4)
        self.assertAlmostEqual(offset, 0, delta=0.05)

    def test_legenda_de_outro_episodio_tem_confianca_baixa(self):
        _, _, conf = find_offset(self.ref, falas(seed=2))
        self.assertLess(conf, 8)
