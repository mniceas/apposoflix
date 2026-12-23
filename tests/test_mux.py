"""Teste de ponta a ponta com mídia sintética (gerada pelo ffmpeg; não usa arquivos do usuário)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from apposoflix.match import pair, scan
from apposoflix.plan import Options, build, tracks_from
from apposoflix.probe import probe
from apposoflix.runner import run

SRT_PT = "1\n00:00:00,500 --> 00:00:01,500\nAção! Você está aí?\n"
SRT_FORCED = "1\n00:00:00,200 --> 00:00:00,900\n[Placa: Farmácia]\n"
ASS_EN = """[Script Info]
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.50,0:00:01.50,Default,,0,0,0,,Hello there
"""


def ffprobe_streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"]


@unittest.skipUnless(shutil.which("ffmpeg"), "precisa do ffmpeg")
class MuxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="apposoflix-test-"))
        cls.video = cls.tmp / "Show - 05 [BD-1080p].mkv"
        eng = cls.tmp / "emb.srt"
        eng.write_text("1\n00:00:00,000 --> 00:00:01,000\nEmbedded\n", encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=2",
            "-i", str(eng),
            "-map", "0", "-map", "1", "-map", "2", "-map", "3",
            "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "srt",
            "-metadata:s:a:0", "language=por", "-metadata:s:a:1", "language=jpn",
            "-metadata:s:s:0", "language=eng", "-disposition:s:0", "default",
            str(cls.video)], check=True)
        eng.unlink()
        (cls.tmp / "Show.S01E05.pt-BR.srt").write_bytes(SRT_PT.encode("cp1252"))   # acentos em Windows-1252
        (cls.tmp / "Show.S01E05.pt-BR.forced.srt").write_text(SRT_FORCED, encoding="utf-8")
        (cls.tmp / "Show.S01E05.en.ass").write_text(ASS_EN, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def tracks(self):
        videos, subs = scan([f for f in self.tmp.iterdir() if f.is_file()])
        pairs, left = pair(videos, subs)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(left, [])
        self.assertEqual(len(pairs[0].subtitles), 3)
        return probe(self.video), tracks_from(probe(self.video), [(s.path, s.tags) for s in pairs[0].subtitles])

    @staticmethod
    def sub_text(path, n):
        return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:s:{n}", "-f", "srt", "-"],
                              capture_output=True, check=True).stdout.decode("utf-8")

    def test_faixas_iniciais(self):
        info, tracks = self.tracks()
        desc = [(t.kind, t.external, t.language, t.default, t.forced) for t in tracks]
        self.assertEqual(desc, [
            ("audio", False, "pt-br", False, False),
            ("audio", False, "jpn", False, False),
            ("subtitle", False, "eng", False, False),     # estava padrão; a pt-BR nova assume
            ("subtitle", True, "eng", False, False),
            ("subtitle", True, "pt-br", False, True),
            ("subtitle", True, "pt-br", True, False),
        ])

    def test_mkv(self):
        info, tracks = self.tracks()
        tracks[1].keep = False            # tira o áudio japonês
        tracks[0].default = True          # português padrão
        tracks[2].title = "Inglês (original)"  # renomeia a legenda que já estava no vídeo
        plan = build(info, tracks, Options(container="mkv", output_mode="custom", output_dir=self.tmp / "out"))
        self.assertTrue(plan.ok, plan.errors)
        final = run(plan)
        self.assertEqual(final.name, "Show - 05 [BD-1080p].mkv")
        streams = ffprobe_streams(final)
        self.assertEqual([s["codec_type"] for s in streams], ["video", "audio"] + ["subtitle"] * 4)
        audio = streams[1]
        self.assertEqual((audio["tags"]["language"], audio["disposition"]["default"]), ("por", 1))
        subs = streams[2:]
        titles = [s["tags"].get("title") for s in subs]
        self.assertEqual(titles, ["Inglês (original)", "Inglês", "Português Brasileiro (forçada)", "Português Brasileiro"])
        pt = subs[3]
        self.assertEqual((pt["tags"]["language"], pt["disposition"]["default"], pt["disposition"]["forced"]), ("por", 1, 0))
        self.assertEqual((subs[2]["disposition"]["default"], subs[2]["disposition"]["forced"]), (0, 1))
        self.assertEqual(subs[1]["codec_name"], "ass")
        self.assertEqual(subs[0]["disposition"]["default"], 0, "a nova legenda padrão tira o padrão da antiga")
        # acentos da legenda em Windows-1252 chegaram certos (UTF-8)
        self.assertIn("Ação! Você está aí?", self.sub_text(final, 3))

    def test_tirar_legenda_que_ja_estava_no_video(self):
        info, tracks = self.tracks()
        tracks[2].keep = False
        final = run(build(info, tracks, Options(container="mkv", output_mode="custom", output_dir=self.tmp / "out-sem")))
        subs = [s for s in ffprobe_streams(final) if s["codec_type"] == "subtitle"]
        self.assertEqual(len(subs), 3)
        self.assertNotIn("Embedded", "".join(self.sub_text(final, n) for n in range(3)))

    def test_mp4(self):
        info, tracks = self.tracks()
        plan = build(info, tracks, Options(container="mp4", output_mode="custom", output_dir=self.tmp / "out-mp4"))
        self.assertTrue(plan.ok, plan.errors)
        self.assertTrue(any("ASS perde" in w for w in plan.warnings))
        final = run(plan)
        self.assertEqual(final.suffix, ".mp4")
        streams = ffprobe_streams(final)
        self.assertEqual([s["codec_type"] for s in streams].count("audio"), 2)  # manteve os dois áudios
        subs = [s for s in streams if s["codec_type"] == "subtitle"]
        self.assertEqual(len(subs), 4)
        self.assertTrue(all(s["codec_name"] == "mov_text" for s in subs))
        pt = subs[3]
        self.assertEqual((pt["tags"]["language"], pt["disposition"]["default"]), ("por", 1))
        self.assertEqual(pt["tags"].get("handler_name"), "Português Brasileiro")
        self.assertIn("Ação! Você está aí?", self.sub_text(final, 3))

    def test_atrasar_legenda(self):
        info, tracks = self.tracks()
        pt = next(t for t in tracks if t.external and t.language == "pt-br" and not t.forced)
        emb = tracks[2]
        pt.offset, emb.offset = 1.5, -0.25
        final = run(build(info, tracks, Options(container="mkv", output_mode="custom", output_dir=self.tmp / "out-sync")))
        self.assertIn("00:00:02,000 --> 00:00:03,000", self.sub_text(final, 3))   # 0,5 → 2,0
        self.assertIn("00:00:00,000 --> 00:00:00,750", self.sub_text(final, 0))   # 0–1 → 0–0,75
        streams = ffprobe_streams(final)
        self.assertLess(float(streams[0].get("start_time", 0)), 0.05, "o vídeo não pode ser empurrado")

    def test_sem_audio_nao_deixa(self):
        info, tracks = self.tracks()
        for t in tracks:
            if t.kind == "audio":
                t.keep = False
        self.assertFalse(build(info, tracks, Options()).ok)

    def test_legendas_usadas_vao_para_lixeira(self):
        import apposoflix.runner as runner
        lixeira = []
        original = runner.trash
        runner.trash = lixeira.append
        try:
            info, tracks = self.tracks()
            subs = [t for t in tracks if t.external]
            plan = build(info, tracks,
                         Options(container="mp4", output_mode="custom", output_dir=self.tmp / "out-lixo", trash_subtitles=True))
            run(plan)
        finally:
            runner.trash = original
        self.assertEqual(sorted(lixeira), sorted(s.path for s in subs))
        self.assertTrue(self.video.exists(), "o vídeo original não vai para a lixeira sem pedir")

    def test_legendas_ficam_se_o_video_falhar(self):
        import apposoflix.runner as runner
        lixeira = []
        original = runner.trash
        runner.trash = lixeira.append
        try:
            plan = build(*self.tracks(),
                         Options(container="mkv", output_mode="custom", output_dir=self.tmp / "out-falha", trash_subtitles=True))
            plan.args[plan.args.index("-c:a") + 1] = "codec_que_nao_existe"
            with self.assertRaises(RuntimeError):
                run(plan)
        finally:
            runner.trash = original
        self.assertEqual(lixeira, [])

    def _copy_video(self, name):
        work = self.tmp / name
        work.mkdir()
        video = work / self.video.name
        shutil.copy(self.video, video)
        return video

    def _failing_trash(self, *_):
        raise subprocess.CalledProcessError(1, ["gio"], stderr=b"gio: Unable to find or create trash directory")

    def test_lixeira_falha_mas_o_video_novo_fica_pronto(self):
        """O novo vai para o lugar ANTES do original sair: falha da lixeira vira aviso, nunca um ".apposoflix-tmp" largado."""
        import apposoflix.runner as runner
        video = self._copy_video("lixeira-falha")
        original, runner.trash = runner.trash, self._failing_trash
        try:
            i = probe(video); plan = build(i, tracks_from(i), Options(container="mkv", output_mode="custom",
                                                   output_dir=video.parent / "saida", replace_original=True))
            final = run(plan)
        finally:
            runner.trash = original
        self.assertTrue(final.exists())
        self.assertFalse(plan.temp_output.exists())
        self.assertTrue(video.exists(), "o original continua, já que a lixeira falhou")
        self.assertIn("não foi para a lixeira", plan.warnings[0])
        self.assertIn("Unable to find or create trash", plan.warnings[0])

    def test_lixeira_falha_com_o_mesmo_nome(self):
        import apposoflix.runner as runner
        video = self._copy_video("mesmo-nome")
        original, runner.trash = runner.trash, self._failing_trash
        try:
            i = probe(video); plan = build(i, tracks_from(i), Options(container="mkv", output_mode="same", name_template="{name}",
                                                   replace_original=True))
            self.assertEqual(plan.output, video)
            with self.assertRaisesRegex(RuntimeError, r"ficou ao lado: .* \(novo\)\.mkv"):
                run(plan)
        finally:
            runner.trash = original
        self.assertTrue(video.exists())
        self.assertTrue(video.with_name(f"{video.stem} (novo).mkv").exists())
        self.assertFalse(plan.temp_output.exists())

    def test_temporario_largado_e_achado(self):
        import os
        import time
        from apposoflix.match import stale_temps
        work = self.tmp / "largado"
        work.mkdir()
        old = work / "Filme (2019).apposoflix-tmp.mkv"
        new = work / "Outro (2020).apposoflix-tmp.mkv"
        old.write_bytes(b"x")
        new.write_bytes(b"x")
        os.utime(old, (time.time() - 3600, time.time() - 3600))
        self.assertEqual(stale_temps([work]), [old], "o recente pode ser de outra aba trabalhando")

    def test_pasta_antiga_so_com_sobras_vai_para_a_lixeira(self):
        """Relatório da 0.6.3: a pasta antiga com pôster e legenda ficava e o Jellyfin mostrava a obra duas vezes."""
        import apposoflix.runner as runner
        lib = self.tmp / "biblio"
        old = lib / "Kazemori 2017 (1080p)"
        old.mkdir(parents=True)
        video = old / "Kazemori.2017.1080p.mkv"
        shutil.copy(self.video, video)
        (old / "poster.jpg").write_bytes(b"x")
        (old / "Kazemori.pt-BR.srt").write_text("1\n", encoding="utf-8")
        trick = old / "trickplay"                          # prévias da barra de tempo que o servidor de mídia cria
        trick.mkdir()
        for name in ("Kazemori.2017.1080p-320.bif", "Kazemori.2017.1080p-manifest.json", ".ignore"):
            (trick / name).write_bytes(b"x")
        keep = lib / "Outro (2020)"
        keep.mkdir()
        (keep / "Outro (2020).mkv").write_bytes(b"x")
        lixeira = []
        original, runner.trash = runner.trash, lambda p: (lixeira.append(Path(p)), Path(p).unlink() if Path(p).is_file() else None)
        try:
            i = probe(video)
            plan = build(i, tracks_from(i), Options(container="mkv", replace_original=True),
                         output=lib / "Kazemori (2016) [tmdbid-1]" / "Kazemori (2016).mkv")
            plan.tidy_root = lib
            run(plan)
        finally:
            runner.trash = original
        self.assertEqual(lixeira, [video, old])
        self.assertIn("pasta antiga", plan.warnings[0])
        self.assertTrue(keep.exists())

    def test_pasta_antiga_com_outro_video_fica(self):
        import apposoflix.runner as runner
        lib = self.tmp / "biblio2"
        old = lib / "Kazemori"
        old.mkdir(parents=True)
        video = old / "Kazemori 1.mkv"
        shutil.copy(self.video, video)
        (old / "Kazemori 2.mkv").write_bytes(b"x")
        lixeira = []
        original, runner.trash = runner.trash, lambda p: (lixeira.append(Path(p)), Path(p).unlink())
        try:
            i = probe(video)
            plan = build(i, tracks_from(i), Options(container="mkv", replace_original=True),
                         output=lib / "Kazemori (2016) [tmdbid-1]" / "Kazemori (2016).mkv")
            plan.tidy_root = lib
            run(plan)
        finally:
            runner.trash = original
        self.assertEqual(lixeira, [video])
        self.assertTrue(old.exists())

    def test_original_nao_e_sobrescrito_sem_pedir(self):
        info = probe(self.video)
        plan = build(info, [], Options(container="mkv"))
        self.assertNotEqual(plan.output, self.video)
        self.assertIn("[ApposoFlix]", plan.output.name)


class NomeDaFaixaTest(unittest.TestCase):
    """Faixa sem nome vai com o nome do idioma em português (pedido do usuário)."""

    def test_nome_pelo_idioma(self):
        from apposoflix.plan import Track
        self.assertEqual(Track("audio", stream=1, language="kor").final_title(), "Coreano")
        self.assertEqual(Track("subtitle", stream=2, language="pt-br").final_title(), "Português Brasileiro")
        self.assertEqual(Track("subtitle", stream=3, language="swe", forced=True).final_title(), "Sueco (forçada)")
        self.assertEqual(Track("audio", stream=1, language="eng", forced=True).final_title(), "Inglês", "áudio não leva (forçada)")
        self.assertEqual(Track("audio", stream=1, language="und").final_title(), "", "sem idioma, sem nome")
        self.assertEqual(Track("audio", stream=1, language="kor", title="Original").final_title(), "Original", "nome que já tem fica")


if __name__ == "__main__":
    unittest.main()
