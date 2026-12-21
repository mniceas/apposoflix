"""Casos de borda nos fluxos: nomes estranhos, arquivo estragado, pasta sem permissão, parar no meio, MP4 com legenda
que não cabe nele, várias temporadas, abrir enquanto processa. Vídeos sintéticos, nomes inventados."""
import os
import unittest
from pathlib import Path

from tests.harness import Bench, ffmpeg, sub, video

from apposoflix.probe import probe

ASS = """[Script Info]
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.20,0:00:01.00,Default,,0,0,0,,{\\i1}Olá{\\i0}
"""


class BordaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()

    def open(self, *paths):
        self.ws.add_paths([str(p) for p in paths])
        self.b.idle(self.ws)
        return self.ws.episodes

    def process(self, mode="same"):
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData(mode))
        self.ws._refresh_output_rows()
        self.ws.start()
        self.b.idle(self.ws, 90)

    def test_nomes_com_colchetes_apostrofo_e_acentos(self):
        folder = self.b.root / "Animes" / "Kazemori's Árvore [BD 1080p] (2020) {x}" / "S1"
        names = ["Kazemori's Árvore - 01 [BD-1080p] [Dual].mkv", "Kazemori's Árvore - 02 [BD-1080p] [Dual].mkv"]
        for n, name in enumerate(names, 1):
            video(folder / name)
            sub(folder / f"[Grupo] Kazemori's Árvore - 0{n} (1080p) [ABCD{n}].pt-BR.ass", ASS)
        eps = self.open(folder.parent)
        self.assertEqual(len(eps), 2)
        self.assertTrue(all(len(ep.pair.subtitles) == 1 for ep in eps), [ep.pair.subtitles for ep in eps])
        for mode in ("same", "library_here"):
            for ep in eps:
                ep.checked = True
            self.process(mode)
            for ep in eps:
                out = Path(ep.done_output)
                self.assertTrue(out.is_file(), f"{mode}: {ep.status}")
                self.assertIn("ass", [s.codec for s in probe(out).streams if s.kind == "subtitle"])

    def test_arquivo_estragado_no_meio_da_temporada(self):
        folder = self.b.root / "Mirante" / "Season 01"
        video(folder / "Mirante S01E01.mkv")
        (folder / "Mirante S01E02.mkv").write_bytes(b"isto nao e um video" * 100)
        video(folder / "Mirante S01E03.mkv")
        for n in (1, 2, 3):
            sub(folder / f"Mirante S01E0{n}.pt-BR.srt")
        eps = self.open(folder)
        bad = next(ep for ep in eps if ep.pair.video.name.endswith("E02.mkv"))
        self.assertTrue(bad.error, "o estragado mostra o erro")
        self.process()
        good = [ep for ep in eps if ep is not bad]
        self.assertTrue(all(Path(ep.done_output).is_file() for ep in good), [ep.status for ep in eps])

    def test_pasta_de_saida_sem_permissao(self):
        if os.geteuid() == 0:
            self.skipTest("como root tudo pode ser gravado")
        folder = self.b.root / "Filmes"
        v = video(folder / "Nora.Vidal.2001.1080p.WEB-DL.mkv")
        sub(v.with_suffix(".srt"))
        locked = self.b.root / "Trancada"
        locked.mkdir()
        locked.chmod(0o500)
        self.addCleanup(locked.chmod, 0o700)
        eps = self.open(v)
        self.ws.mode_dirs["custom"] = str(locked)
        self.ws.out_dir.setText(str(locked))
        self.process("custom")
        self.assertFalse(eps[0].done_output, "não deu: nada gerado")
        self.assertTrue(eps[0].status, eps[0].status)
        self.assertNotIn(eps[0].status, ("pronto", "na fila"), "o status diz que deu errado")
        self.assertTrue(v.exists())

    def test_parar_no_meio_nao_deixa_temporario(self):
        folder = self.b.root / "Mirante" / "Season 01"
        for n in range(1, 7):
            video(folder / f"Mirante S01E0{n}.mkv")
            sub(folder / f"Mirante S01E0{n}.pt-BR.srt")
        eps = self.open(folder)
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("same"))
        self.ws._refresh_output_rows()
        self.ws.start()
        self.b.wait(lambda: any(ep.done_output for ep in eps), 30, "o primeiro vídeo")
        self.ws.stop()
        self.b.idle(self.ws, 30)
        self.assertFalse(list(folder.rglob("*apposoflix-tmp*")), "nenhum temporário largado")
        self.assertTrue(all(ep.pair.video.exists() for ep in eps))
        self.assertFalse(self.ws.busy())
        done = [ep for ep in eps if ep.done_output]
        self.assertLess(len(done), 6, "parou antes do fim")
        for ep in done:
            self.assertTrue(Path(ep.done_output).is_file())

    def test_mp4_com_legenda_ass(self):
        """MP4 só leva legenda de texto simples: a ASS entra convertida (perde o estilo) e o status avisa."""
        folder = self.b.root / "Filmes"
        v = video(folder / "Nora.Vidal.2001.mkv", subs=False)
        sub(folder / "Nora.Vidal.2001.pt-BR.ass", ASS)
        eps = self.open(v)
        self.ws.container.setCurrentIndex(self.ws.container.findData("mp4"))
        self.process()
        out = Path(eps[0].done_output)
        self.assertEqual(out.suffix, ".mp4", eps[0].status)
        self.assertEqual([s.codec for s in probe(out).streams if s.kind == "subtitle"], ["mov_text"])

    def test_duas_temporadas_na_mesma_pasta_de_serie(self):
        show = self.b.root / "Mirante"
        for season in (1, 2):
            for n in (1, 2):
                video(show / f"Season 0{season}" / f"Mirante S0{season}E0{n}.mkv")
                sub(show / f"Season 0{season}" / f"Mirante S0{season}E0{n}.pt-BR.srt")
        eps = self.open(show)
        self.assertEqual(len(eps), 4)
        pairs = {(ep.pair.key.season, ep.pair.key.episode): [s.path.parent.name for s in ep.pair.subtitles] for ep in eps}
        self.assertEqual(pairs, {(1, 1): ["Season 01"], (1, 2): ["Season 01"], (2, 1): ["Season 02"], (2, 2): ["Season 02"]})
        self.process("library_here")
        outs = sorted(Path(ep.done_output).relative_to(show).as_posix() for ep in eps)
        self.assertEqual(outs, [f"Mirante (2024) [tmdbid-9001]/Season 0{s}/Mirante S0{s}E0{n}.mkv"
                                for s in (1, 2) for n in (1, 2)])

    def test_abrir_outra_pasta_enquanto_processa(self):
        folder = self.b.root / "Mirante" / "Season 01"
        for n in range(1, 5):
            video(folder / f"Mirante S01E0{n}.mkv")
            sub(folder / f"Mirante S01E0{n}.pt-BR.srt")
        other = video(self.b.root / "Filmes" / "Nora.Vidal.2001.mkv")
        eps = self.open(folder)
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("same"))
        self.ws.start()
        self.ws.add_paths([str(other)])
        self.assertEqual(len(self.ws.episodes), 4, "a lista não muda no meio do processamento")
        self.assertIn("Espere", self.ws.hint.text())
        self.b.idle(self.ws, 60)
        self.assertTrue(all(Path(ep.done_output).is_file() for ep in eps))

    def test_legenda_com_codificacao_antiga(self):
        """Legenda em Windows-1252 (comum em sites brasileiros antigos): acentos certos no vídeo novo."""
        folder = self.b.root / "Filmes"
        v = video(folder / "Nora.Vidal.2001.mkv", subs=False)
        (folder / "Nora.Vidal.2001.srt").write_bytes("1\n00:00:00,200 --> 00:00:01,000\nAção, coração e pão.\n".encode("cp1252"))
        eps = self.open(v)
        self.process()
        out = Path(eps[0].done_output)
        txt = self.b.root / "lida.srt"
        ffmpeg("-i", out, "-map", "0:s:0", txt)
        self.assertIn("Ação, coração e pão.", txt.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
