"""Cenários de uso, de ponta a ponta na aba: pastas parecidas com as de verdade, abertas de CADA jeito que a interface
permite (Abrir pasta, Adicionar arquivos com um ou vários, arrastar só legendas para vídeos já abertos).

Confere o que cada vídeo recebe (legendas), o que sobra e se vira série ou filme. Nomes inventados."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TREE = (
    # download de filme: o filme, a legenda dele e um vídeo de propaganda do site
    "Downloads/[SITE] Kazemori 1996 (1080p)/Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.mkv",
    "Downloads/[SITE] Kazemori 1996 (1080p)/Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.srt",
    "Downloads/[SITE] Kazemori 1996 (1080p)/SITE.TV - Acesse.mp4",
    # pasta de downloads com vários filmes soltos e legendas
    "Downloads/Harbor.Street.2019.1080p.WEB-DL.6CH.x264.mkv",
    "Downloads/Harbor.Street.2019.1080p.WEB-DL.6CH.x264.pt-BR.srt",
    "Downloads/Nora Vidal (2001).mkv",
    "Downloads/Nora Vidal (2001).pt-BR.forced.srt",
    "Downloads/Outro.Filme.2010.srt",
    # filme organizado, legenda em Subs/
    "Filmes/Orla (1979)/Orla (1979).mkv",
    "Filmes/Orla (1979)/Subs/English.srt",
    # temporada com legendas de nomes diferentes
    "Séries/Mirante/Season 01/Mirante S01E01.mkv",
    "Séries/Mirante/Season 01/Mirante S01E02.mkv",
    "Séries/Mirante/Season 01/Mirante - 1x01 [WEB].pt-BR.srt",
    "Séries/Mirante/Season 01/Mirante - 1x02 [WEB].pt-BR.srt",
)


class CenariosTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from apposoflix import app as A
        QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for f in TREE:
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_bytes(b"")
        self.ws = A.Workspace(QSettings(str(self.root / "t.conf"), QSettings.IniFormat))
        self.ws._spawn = lambda *a, **k: None                 # sem ler os arquivos (vazios): só a lista e os pares
        self.addCleanup(self.ws.deleteLater)

    def open(self, *names):
        self.ws.load([str(self.root / n) for n in names])
        return {ep.pair.video.name: sorted(s.path.name for s in ep.pair.subtitles) for ep in self.ws.episodes}

    def kind(self, name):
        return next(ep.ident.kind for ep in self.ws.episodes if ep.pair.video.name == name)

    # ---------------------------------------------------------------- Abrir pasta

    def test_pasta_de_download_com_video_de_propaganda(self):
        got = self.open("Downloads/[SITE] Kazemori 1996 (1080p)")
        self.assertEqual(got["Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.mkv"], ["Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.srt"])
        self.assertEqual(got["SITE.TV - Acesse.mp4"], [])
        self.assertEqual(self.kind("Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.mkv"), "filme")
        self.assertEqual(self.ws.leftover, [])

    def test_pasta_de_downloads_com_varios_filmes(self):
        got = self.open("Downloads")
        self.assertEqual(got["Harbor.Street.2019.1080p.WEB-DL.6CH.x264.mkv"], ["Harbor.Street.2019.1080p.WEB-DL.6CH.x264.pt-BR.srt"])
        self.assertEqual(got["Nora Vidal (2001).mkv"], ["Nora Vidal (2001).pt-BR.forced.srt"])
        self.assertEqual(self.kind("Harbor.Street.2019.1080p.WEB-DL.6CH.x264.mkv"), "filme", "6CH não é episódio 6")
        self.assertEqual([s.path.name for s in self.ws.leftover], ["Outro.Filme.2010.srt"])

    def test_temporada(self):
        got = self.open("Séries/Mirante")
        self.assertEqual(got["Mirante S01E01.mkv"], ["Mirante - 1x01 [WEB].pt-BR.srt"])
        self.assertEqual(got["Mirante S01E02.mkv"], ["Mirante - 1x02 [WEB].pt-BR.srt"])
        self.assertEqual(self.kind("Mirante S01E01.mkv"), "serie")

    def test_filme_com_legenda_em_subs(self):
        got = self.open("Filmes/Orla (1979)")
        self.assertEqual(got["Orla (1979).mkv"], ["English.srt"])

    # ---------------------------------------------------------------- Adicionar arquivos: um vídeo só

    def test_um_filme_sozinho_traz_a_legenda_dele(self):
        """Relatório: abrindo só o arquivo do filme, a legenda ao lado não entrava."""
        got = self.open("Downloads/[SITE] Kazemori 1996 (1080p)/Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.mkv")
        self.assertEqual(got, {"Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.mkv": ["Kazemori.1996.1080p.BluRay.x264.DUAL-WWW.SITE.TV.srt"]})
        self.assertTrue(self.ws.episodes[0].checked, "ganhou legenda: já vem marcado")

    def test_um_filme_sozinho_na_pasta_de_downloads_nao_pega_legenda_de_outro(self):
        got = self.open("Downloads/Nora Vidal (2001).mkv")
        self.assertEqual(got, {"Nora Vidal (2001).mkv": ["Nora Vidal (2001).pt-BR.forced.srt"]})
        self.assertEqual(self.ws.leftover, [], "as legendas de filmes que não abri não viram aviso")

    def test_um_episodio_sozinho_pega_so_a_legenda_dele(self):
        got = self.open("Séries/Mirante/Season 01/Mirante S01E02.mkv")
        self.assertEqual(got, {"Mirante S01E02.mkv": ["Mirante - 1x02 [WEB].pt-BR.srt"]})

    def test_filme_sozinho_com_legenda_em_subs(self):
        got = self.open("Filmes/Orla (1979)/Orla (1979).mkv")
        self.assertEqual(got, {"Orla (1979).mkv": ["English.srt"]})

    # ---------------------------------------------------------------- Adicionar arquivos: vários

    def test_varios_arquivos_de_pastas_diferentes(self):
        got = self.open("Downloads/Nora Vidal (2001).mkv", "Séries/Mirante/Season 01/Mirante S01E01.mkv")
        self.assertEqual(got["Nora Vidal (2001).mkv"], ["Nora Vidal (2001).pt-BR.forced.srt"])
        self.assertEqual(got["Mirante S01E01.mkv"], ["Mirante - 1x01 [WEB].pt-BR.srt"])

    def test_video_e_legenda_escolhidos_juntos(self):
        got = self.open("Downloads/Nora Vidal (2001).mkv", "Downloads/Outro.Filme.2010.srt")
        self.assertEqual(sorted(got["Nora Vidal (2001).mkv"]), ["Nora Vidal (2001).pt-BR.forced.srt", "Outro.Filme.2010.srt"],
                         "escolheu a legenda à mão junto de um vídeo só: ela entra")

    def test_abrir_de_novo_nao_duplica_a_legenda(self):
        self.open("Downloads/Nora Vidal (2001).mkv")
        self.ws.add_paths([str(self.root / "Downloads/Nora Vidal (2001).mkv")])
        got = {ep.pair.video.name: [s.path.name for s in ep.pair.subtitles] for ep in self.ws.episodes}
        self.assertEqual(got, {"Nora Vidal (2001).mkv": ["Nora Vidal (2001).pt-BR.forced.srt"]})


if __name__ == "__main__":
    unittest.main()
