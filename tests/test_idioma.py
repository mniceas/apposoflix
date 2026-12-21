"""Idioma falado no áudio (spoken.py): pelo texto que o whisper escreve, conferido com o palpite dele; e na aba."""
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from tests.harness import Bench, video

from apposoflix import spoken, transcribe
from apposoflix.spoken import decide, language_of_text

JA = "今日は本当に寒いですね。また明日、港で会いましょう。"
KO = "오늘 밤 어머니 집에 갈 거예요. 하지만 무서워요."
ZH = "我们今天晚上去妈妈家吧，她一个人很孤单。"
ES = "No sé qué hacer con todo esto, pero vamos a la casa de mi madre esta noche."
EN = "I don't know what to do with all of this, but we are going to my mother's house."


class TextoTest(unittest.TestCase):
    def test_pela_escrita(self):
        self.assertEqual(language_of_text(JA, "ko"), "jpn")       # o whisper disse coreano; o texto é japonês
        self.assertEqual(language_of_text(KO), "kor")
        self.assertEqual(language_of_text(ZH), "chi")
        self.assertEqual(language_of_text("Я не знаю, что делать со всем этим.", "uk"), "ukr")
        self.assertEqual(language_of_text("Я не знаю, что делать со всем этим."), "rus")
        self.assertEqual(language_of_text("मुझे नहीं पता कि इन सब के साथ क्या करूँ"), "hin")

    def test_pelas_palavras(self):
        self.assertEqual(language_of_text(ES), "spa")
        self.assertEqual(language_of_text(EN), "eng")
        self.assertEqual(language_of_text("Não sei o que fazer com tudo isso, mas você vai comigo."), "por")
        self.assertEqual(language_of_text("Oi."), "")                  # pouco texto: não diz nada


class DecidirTest(unittest.TestCase):
    def test_texto_vence_o_palpite(self):
        g = decide([("ko", 0.99, JA), ("ja", 0.9, JA), ("ja", 0.7, JA), ("en", 0.4, "Music"), ("ja", 0.95, JA)])
        self.assertEqual((g.language, g.sure), ("jpn", True))

    def test_ingles_inventado_nao_da_certeza(self):
        # fala que o modelo não entende vira uma "tradução" em inglês, com probabilidade baixa
        g = decide([("en", 0.6, EN), ("en", 0.65, EN), ("en", 0.7, EN), ("en", 0.55, EN), ("en", 0.6, "Thank you.")])
        self.assertEqual(g.language, "eng")
        self.assertFalse(g.sure)

    def test_ingles_de_verdade(self):
        g = decide([("en", 0.99, EN)] * 5 + [("en", 0.5, "")])
        self.assertEqual((g.language, g.sure), ("eng", True))

    def test_so_musica(self):
        self.assertIsNone(decide([("en", 0.3, ""), ("ja", 0.4, "♪"), ("en", 0.2, "Music")]))

    def test_dividido(self):
        g = decide([("ja", 0.9, JA), ("ja", 0.9, JA), ("zh", 0.9, ZH), ("zh", 0.9, ZH), ("ko", 0.9, KO)])
        self.assertFalse(g.sure)

    def test_a_pasta_ajuda_o_episodio_com_pouca_fala(self):
        # um trecho só com fala: sozinho é palpite; se os outros episódios da pasta são japoneses, basta
        windows = [("ja", 0.99, JA), ("en", 0.4, ""), ("en", 0.5, "Music")]
        self.assertFalse(decide(windows).sure)
        self.assertEqual((decide(windows, "jpn").language, decide(windows, "jpn").sure), ("jpn", True))
        # mas não se outro trecho diz, com força, outra língua
        self.assertFalse(decide(windows + [("ko", 0.9, KO)], "jpn").sure)

    def test_trechos_fora_da_abertura(self):
        w = spoken._windows(1440)
        self.assertEqual(len(w), 6)
        self.assertGreaterEqual(w[0], 1440 * 0.08)
        self.assertLessEqual(w[-1] + spoken.SPAN, 1440 * 0.92 + 0.01)
        self.assertEqual(spoken._windows(20), [0.0])


def fake_whisper(folder: Path, texts: list[tuple[str, float, str]]) -> Path:
    """whisper-cli de mentira: para cada -f, escreve o .txt e diz o idioma no stderr, como o de verdade."""
    folder.mkdir(parents=True, exist_ok=True)
    data = folder / "respostas.txt"
    data.write_text("\n".join(f"{c}\t{p}\t{t}" for c, p, t in texts), encoding="utf-8")
    exe = folder / "whisper-cli"
    exe.write_text(f"""#!/usr/bin/env python3
import sys
answers = [l.split("\\t") for l in open({str(data)!r}, encoding="utf-8").read().splitlines()]
files = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "-f"]
open({str(folder / "chamadas.txt")!r}, "a").write(f"{{len(files)}}\\n")
for k, f in enumerate(files):
    code, p, text = answers[k % len(answers)]
    sys.stderr.write(f"whisper_full_with_state: auto-detected language: {{code}} (p = {{p}})\\n")
    open(f + ".txt", "w", encoding="utf-8").write(text + "\\n")
""", encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


class AbaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)

    def use(self, texts):
        exe = fake_whisper(self.b.root / "bin", texts)
        for p in (mock.patch.object(transcribe, "find_whisper", lambda: exe),
                  mock.patch.object(transcribe, "find_model", lambda: exe)):
            p.start()
            self.addCleanup(p.stop)

    def long_video(self, path, lang="und"):
        from tests.harness import ffmpeg
        path.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg("-f", "lavfi", "-i", "color=s=64x36:r=2:d=200", "-f", "lavfi", "-i", "sine=f=300:r=16000:d=200",
               "-map", "0", "-map", "1", "-c:v", "mpeg4", "-c:a", "aac", "-b:a", "16k", "-metadata:s:a:0", f"language={lang}",
               "-shortest", path)
        return path

    def open(self, *paths, hear=True):
        ws = self.b.workspace()
        ws.settings.setValue("idiomas/descobrir_audio", hear)
        ws.add_paths([str(p) for p in paths])
        self.b.idle(ws, 60)
        return ws

    def test_ao_abrir_descobre_o_idioma(self):
        self.use([("ko", 0.99, JA), ("ja", 0.9, JA), ("ja", 0.95, JA)])
        ws = self.open(self.long_video(self.b.root / "Vento Sul" / "Vento Sul - 01.mkv"))
        audio = next(t for t in ws.episodes[0].tracks if t.kind == "audio")
        self.assertEqual((audio.language, audio.heard, audio.heard_sure), ("jpn", "jpn", True))
        self.assertIn("japonês", ws.episodes[0].status)

    def test_temporada_inteira_em_poucas_chamadas(self):
        # 1º episódio de cada pasta com 3 trechos; os outros, já sabendo o idioma da pasta, com 1; o modelo carrega 2 vezes
        self.use([("ja", 0.95, JA)])
        paths = [self.long_video(self.b.root / "Vento Sul" / f"Vento Sul - {n:02}.mkv") for n in range(1, 5)]
        paths.append(self.long_video(self.b.root / "Mirante" / "Mirante - 01.mkv"))
        from apposoflix.plan import tracks_from
        from apposoflix.probe import probe
        jobs = []
        for path in paths:
            info = probe(path)
            jobs.append((info, next(t for t in tracks_from(info, []) if t.kind == "audio")))
        got = {}
        spoken.detect_many(jobs, found=lambda i, g: got.setdefault(i, g), same=[str(p.parent) for p in paths])
        self.assertEqual(sorted(got), list(range(5)))
        self.assertTrue(all(g.language == "jpn" and g.sure for g in got.values()))
        calls = (self.b.root / "bin" / "chamadas.txt").read_text().split()
        self.assertEqual(calls, ["6", "3"])          # 3 + 3 (as duas pastas), depois 1 + 1 + 1

    def test_sem_certeza_nao_muda(self):
        self.use([("en", 0.6, EN), ("en", 0.6, EN), ("en", 0.55, EN)])
        ws = self.open(self.long_video(self.b.root / "Mirante" / "Mirante - 01.mkv"))
        ep = ws.episodes[0]
        audio = next(t for t in ep.tracks if t.kind == "audio")
        self.assertEqual((audio.language, audio.heard), ("und", "eng"))
        self.assertIn("talvez inglês", ep.status)

    def test_desligado_nas_configuracoes(self):
        self.use([("ja", 0.9, JA)])
        ws = self.open(self.long_video(self.b.root / "Mirante" / "Mirante - 02.mkv"), hear=False)
        self.assertEqual(next(t for t in ws.episodes[0].tracks if t.kind == "audio").heard, "")

    def test_audio_marcado_errado_pergunta(self):
        self.use([("ja", 0.95, JA)])
        ws = self.open(self.long_video(self.b.root / "Mirante" / "Mirante - 03.mkv", "eng"))
        ep = ws.episodes[0]
        audio = next(t for t in ep.tracks if t.kind == "audio")
        self.assertEqual(audio.heard, "")                  # marcado: sozinho não ouve
        self.b.answer(self.b.button("Marcar como japonês"))
        ws._want_language(ep, [audio], asked=True)
        self.b.idle(ws, 60)
        self.b.wait(lambda: audio.language == "jpn", 10, "a troca do idioma")
        self.assertTrue(ep.checked)

    def test_transcrever_usa_o_idioma_ouvido(self):
        self.use([("ja", 0.95, JA)])
        ws = self.open(self.long_video(self.b.root / "Mirante" / "Mirante - 04.mkv"))
        ep = ws.episodes[0]
        audio = next(t for t in ep.tracks if t.kind == "audio")
        seen = {}

        def fake_transcribe(info, a, dest, *_a, language="", **_k):
            seen["language"], seen["dest"] = language, dest
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("1\n00:00:01,000 --> 00:00:02,000\nこんにちは\n", encoding="utf-8")
            return dest
        with mock.patch.object(transcribe, "transcribe", fake_transcribe):
            self.b.answer(lambda box: box.button(box.StandardButton.Yes).click())
            ws.transcribe([ep], audio=audio)
            self.b.idle(ws, 60)
        self.assertEqual(seen.get("language"), "jpn", self.b.dialogs)
        self.assertTrue(seen["dest"].name.endswith(".ja.srt"))
        sub = next(t for t in ep.tracks if t.external)
        self.assertEqual(sub.language, "jpn")


if __name__ == "__main__":
    unittest.main()
