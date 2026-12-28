"""Pasta vigiada (watch.py) e escolhas de faixas por série (choices.py)."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from apposoflix import choices, watch
from apposoflix.library import Identity
from apposoflix.plan import Track
from tests.harness import Bench, video


def put(path: Path, size=200_000, age=100, hole=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        if hole:
            f.truncate(size)
        f.write(os.urandom(size // 10 if hole else size))
        os.fsync(f.fileno())                   # os blocos só aparecem no disco depois disto
    t = time.time() - age
    os.utime(path, (t, t))
    return path


class VigiaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.home() / ".cache" if (Path.home() / ".cache").is_dir() else None)
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "Downloads"
        self.d.mkdir()
        self.store = Path(tmp.name) / "estado.json"

    def watch(self):
        return watch.Watch(self.d, self.store)

    def test_so_o_que_chega_depois(self):
        put(self.d / "Antigo.mkv")
        w = self.watch()
        self.assertEqual(w.look(), [])
        new = put(self.d / "Kazemori/Season 01/Kazemori S01E05.mkv")
        self.assertEqual(w.look(), [])                       # primeira olhada nele: pode estar crescendo
        self.assertEqual(w.look(), [new])
        self.assertEqual(w.look(), [])                       # uma vez só
        self.assertNotIn("Kazemori", self.store.read_text())  # nomes não ficam guardados

    def test_baixando_nao_conta(self):
        w = self.watch()
        w.look()
        part = put(self.d / "Filme.mkv.part")
        put(self.d / "Outro.mkv")
        put(self.d / "Outro.mkv.part")                       # o Firefox cria os dois
        put(self.d / "Torrent.mkv", size=4_000_000, hole=True)
        put(self.d / "Recente.mkv", age=1)
        put(self.d / "Filme.sample.mkv")
        put(self.d / "x [ApposoFlix].mkv")
        put(self.d / "x.apposoflix-tmp.mkv")
        for _ in range(3):
            self.assertEqual(w.look(), [])
        part.rename(self.d / "Filme.mkv")                    # terminou
        w.look()
        self.assertEqual(w.look(), [self.d / "Filme.mkv"])

    def test_crescendo_entre_duas_olhadas(self):
        w = self.watch()
        w.look()
        p = put(self.d / "Filme.mkv")
        w.look()
        put(p, size=300_000)
        self.assertEqual(w.look(), [])
        self.assertEqual(w.look(), [p])

    def test_lembra_entre_aberturas_e_disco_desligado(self):
        put(self.d / "Antigo.mkv")
        self.watch().look()
        new = put(self.d / "Novo.mkv")                       # chegou com o app fechado
        w = self.watch()
        w.look()
        self.assertEqual(w.look(), [new])
        away = self.d.rename(self.d.with_name("fora"))
        self.assertEqual(w.look(), [])
        away.rename(self.d)
        w.look()
        self.assertEqual(w.look(), [])                       # voltou: nada disso é novo

    def test_estava_baixando_quando_ligou(self):
        p = put(self.d / "Filme.mkv", age=1)
        w = self.watch()
        w.look()
        os.utime(p, (time.time() - 100,) * 2)
        w.look()
        self.assertEqual(w.look(), [p])


def track(kind, lang, n=1, slot=0, **k):
    return Track(kind, stream=n, codec="ac3" if kind == "audio" else "subrip", language=lang,
                 origin=("in", kind, lang, False, False, 1), slot=(kind, slot), **k)


class NomeTest(unittest.TestCase):
    def test_solto_em_downloads(self):
        from apposoflix import naming
        for name, want in (("Kazemori.S01E05.1080p.WEB-DL.mkv", "Kazemori"), ("[Grupo] Kazemori - 05 [1080p].mkv", "Kazemori"),
                           ("Nora Vidal 1x05.mkv", "Nora Vidal"), ("05.mkv", "Downloads")):
            self.assertEqual(naming.series_name(f"/a/Downloads/{name}"), want)
        self.assertEqual(naming.series_name("/a/Nora Vidal (2020)/NV S01E05.mkv"), "Nora Vidal (2020)")
        self.assertEqual(naming.series_name("/a/Séries/Nora Vidal/Season 01/NV S01E05.mkv"), "Nora Vidal")


class EscolhasTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "series.json"
        self.show = Identity("serie", "Kazemori", 2020, 9001)

    def episode(self):
        return [track("audio", "eng", 1, 0, default=True), track("audio", "jpn", 2, 1), track("subtitle", "eng", 3, 0),
                track("subtitle", "pt-br", 4, 1)]

    def chosen(self):
        ts = self.episode()
        ts[0].keep = ts[0].default = False
        ts[1].default, ts[1].title = True, "Original"
        ts[2].keep = False
        return ts

    def test_repete_na_proxima_temporada(self):
        choices.remember(self.p, [(self.show, choices.pack(self.chosen()))])
        [new] = choices.propose(self.p, [(Identity("serie", "Outro título", 2020, 9001), self.episode())])      # mesmo código
        by = {(t.kind, t.language): t for t in new}
        self.assertEqual([k for k, t in by.items() if t.keep], [("audio", "jpn"), ("subtitle", "pt-br")])
        self.assertTrue(by["audio", "jpn"].default)
        self.assertEqual(by["audio", "jpn"].title, "Original")
        self.assertEqual([t.stream for t in new if t.kind == "audio"], [1, 2])

    def test_nada_a_oferecer(self):
        choices.remember(self.p, [(self.show, choices.pack(self.chosen()))])
        self.assertEqual(choices.propose(self.p, [(self.show, self.chosen()), (Identity("serie", "Outra", None, 9002), self.episode()),
                                                  (Identity("filme", "Kazemori", None, 9001), self.episode()), (None, self.episode())]),
                         [None] * 4)

    def test_pelo_nome_sem_codigo(self):
        choices.remember(self.p, [(Identity("serie", "Kazemori"), choices.pack(self.chosen()))])
        self.assertIsNotNone(choices.propose(self.p, [(self.show, self.episode())])[0])
        choices.remember(self.p, [(self.show, choices.pack(self.chosen()))])
        self.assertEqual(choices.count(self.p), 1)                                                   # ganhou o código, não outra
        self.assertIsNone(choices.propose(self.p, [(Identity("serie", "Kazemori", 1980, 9009), self.episode())])[0])   # refilmagem

    def test_cada_arranjo_com_o_seu_modelo(self):
        other = [track("audio", "jpn", 1, 0, default=True), track("subtitle", "pt-br", 2, 0), track("subtitle", "eng", 3, 1)]
        kept = [Track(**vars(t)) for t in other]
        choices.remember(self.p, [(self.show, choices.pack(self.chosen())), (self.show, choices.pack(kept))])
        self.assertIsNone(choices.propose(self.p, [(self.show, other)])[0])
        self.assertIsNotNone(choices.propose(self.p, [(self.show, self.episode())])[0])

    def test_legenda_trazida_a_mao_nao_deixa_os_outros_sem_nenhuma(self):
        ts = [track("audio", "eng", 1, 0, default=True), track("subtitle", "eng", 2, 0, keep=False),
              Track("subtitle", path=Path("/x/baixada.srt"), language="pt-br")]
        choices.remember(self.p, [(self.show, choices.pack(ts))])
        self.assertIsNone(choices.propose(self.p, [(self.show, [track("audio", "eng", 1, 0, default=True), track("subtitle", "eng", 2, 0)])])[0])

    def test_por_guarda_os_mesmos_objetos_e_a_sincronia(self):
        choices.remember(self.p, [(self.show, choices.pack(self.chosen()))])
        mine = self.episode()
        [new] = choices.propose(self.p, [(self.show, mine)])
        same = {id(t) for t in mine}
        mine[3].offset = 2.5                                         # a sincronia terminou depois da proposta
        choices.put(mine, new)
        self.assertEqual({id(t) for t in mine}, same)
        self.assertEqual([t.keep for t in mine], [t.keep for t in new])
        self.assertEqual(next(t for t in mine if t.stream == 4).offset, 2.5)

    def test_sincronia_nao_entra_e_arquivo_estragado(self):
        ts = self.chosen()
        ts[3].offset = 4.0
        choices.remember(self.p, [(self.show, choices.pack(ts))])
        self.assertTrue(all(t.offset == 0 for t in choices.propose(self.p, [(self.show, self.episode())])[0]))
        for bad in ("{", '{"series": [{"nome": "kazemori", "modelos": [{"arranjo": "x"}]}]}', '{"series": [{"nome": "kazemori", "modelos": [3]}]}'):
            self.p.write_text(bad)
            self.assertEqual(choices.propose(self.p, [(Identity("serie", "Kazemori"), self.episode())]), [None])


class AbaTest(unittest.TestCase):
    def test_processar_guarda_e_a_proxima_temporada_oferece(self):
        b = Bench(self)
        for s in (1, 2):
            video_path = b.root / f"Mirante/Season 0{s}/Mirante S0{s}E01.mkv"
            video_path.parent.mkdir(parents=True)
            video(video_path)
        ws = b.workspace()
        ws.load([str(b.root / "Mirante/Season 01")])
        b.idle(ws)
        self.assertTrue(ws.message.isHidden())                       # série nova: nada a oferecer
        for t in ws.episodes[0].tracks:
            if t.kind == "audio":
                t.keep = t.default = t.language != "eng"
        ws.out_mode.setCurrentIndex(ws.out_mode.findData("subfolder"))
        ws.replace.setChecked(False)
        ws._mark(ws.episodes[0], True)
        ws.start()
        b.idle(ws)
        self.assertTrue(ws.episodes[0].done_output, ws.episodes[0].status)
        ws.load([str(b.root / "Mirante/Season 02")])
        b.idle(ws)
        self.assertIn("Repetir em 1 vídeo?", ws.message.full)
        audio = lambda: [t.keep for t in ws.episodes[0].tracks if t.kind == "audio"]   # noqa: E731
        self.assertEqual(audio(), [True, True])                      # nada muda sem clicar
        self.press(ws, "Repetir as escolhas")
        self.assertEqual((audio(), ws.episodes[0].checked), ([False, True], True))
        self.press(ws, "Desfazer")
        self.assertEqual((audio(), ws.episodes[0].checked), ([True, True], False))
        b.idle(ws)

    def press(self, ws, text):
        from PySide6.QtWidgets import QPushButton
        next(x for x in ws.message.findChildren(QPushButton) if x.text() == text).click()

    def test_janela_avisa_e_abre(self):
        b = Bench(self)
        down = b.root / "Chegando"
        down.mkdir()
        w = b.window()
        a = w.actions_by_name["chegaram"]
        self.assertFalse(a.isVisible() or w.watch_timer.isActive())  # desligado de fábrica
        w.settings.setValue("pastas/vigiar", True)
        w.settings.setValue("pastas/vigiada", str(down))
        w.apply_watch()

        def look():
            b.wait(lambda: w.watch_check is None)        # com uma olhada em andamento, a nova não começa
            w._look_watched()
            b.wait(lambda: w.watch_check is None)
        b.wait(lambda: w.watch.seen is not None)
        for n in (5, 6):
            p = down / f"Kazemori S01E0{n}.mkv"
            video(p)
            os.utime(p, (time.time() - 100,) * 2)
        os.sync()
        look(), look()
        self.assertEqual(w.ws.message.full, "Chegou em Chegando: Kazemori S01E05, S01E06.")
        self.assertEqual((a.isVisible(), a.text()), (True, "Abrir os 2 vídeos que chegaram"))
        self.press(w.ws, "Abrir")
        b.idle(w.ws)
        self.assertEqual([ep.pair.video.name for ep in w.ws.episodes], ["Kazemori S01E05.mkv", "Kazemori S01E06.mkv"])
        self.assertFalse(a.isVisible())
        look()
        self.assertFalse(a.isVisible())
        w.settings.setValue("pastas/vigiar", False)
        w.apply_watch()                                              # e a pasta deixa de ser especial para os nomes
        self.assertFalse(w.watch_timer.isActive())
        w.ws.clear()


if __name__ == "__main__":
    unittest.main()
