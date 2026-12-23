"""Mudar só as etiquetas no próprio MKV, limpar nomes de faixa e ler vários vídeos juntos. Nomes inventados."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.harness import Bench, sub, video

from apposoflix import mkvedit, plan as P, runner, tracknames
from apposoflix.plan import Options, build, space_problems, tracks_from
from apposoflix.probe import probe


def packets(path: Path) -> str:
    """Resumo de todos os pacotes, com os tempos: igual = nem vídeo, nem áudio, nem legenda mudaram."""
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0", "-c", "copy", "-f", "framehash", "-"],
                          capture_output=True, text=True, check=True).stdout


def mkvmerge_ok(test, path: Path):
    """O mkvmerge lê o arquivo inteiro sem reclamar de nada (se ele existe aqui)."""
    if not shutil.which("mkvmerge"):
        return
    out = path.with_name("conferencia.mkv")
    r = subprocess.run(["mkvmerge", "-o", str(out), str(path)], capture_output=True, text=True)
    out.unlink(missing_ok=True)
    test.assertEqual(r.returncode, 0, r.stdout)


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="apposoflix-etiquetas-")
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)
        self.v = video(self.d / "Mirante S01E01.mkv")
        self.trashed = []

        def trash(p):
            self.trashed.append(Path(p).name)
            Path(p).unlink()
        t = mock.patch.object(runner, "trash", trash)
        t.start()
        self.addCleanup(t.stop)

    def plan(self, change=lambda ts: None, output=None, **opt):
        info = probe(self.v)
        ts = tracks_from(info)
        change(ts)
        p = build(info, ts, Options(replace_original=True, tags_in_place=True, **opt), output=output or self.v)
        p.undo_dir = self.d / "recuperar"
        return p


class NoProprioArquivoTest(Base):
    def test_muda_so_o_cabecalho(self):
        before, inode, size = packets(self.v), self.v.stat().st_ino, self.v.stat().st_size

        def change(ts):
            ts[0].language, ts[0].default, ts[1].default = "jpn", False, True
            ts[1].title = "Dublagem çã"
            ts[2].forced = True
        p = self.plan(change)
        runner.run(p)
        self.assertTrue(p.tagged)
        got = probe(self.v)
        a, b = got.audios
        self.assertEqual((a.language, a.default, a.title, b.default, b.title), ("jpn", False, "Japonês", True, "Dublagem çã"))
        self.assertTrue(got.subtitles[0].forced)
        self.assertEqual((self.v.stat().st_ino, self.v.stat().st_size), (inode, size))
        self.assertEqual(packets(self.v), before)
        self.assertEqual(self.trashed, [])
        self.assertEqual(list((self.d / "recuperar").iterdir()), [])
        mkvmerge_ok(self, self.v)
        again = self.plan(lambda ts: None)                    # e pode mudar de novo
        self.assertIsNotNone(again.tags)
        runner.run(again)
        self.assertTrue(again.tagged)

    def test_arquivo_do_mkvmerge(self):
        if not shutil.which("mkvmerge"):
            self.skipTest("sem mkvmerge")
        other = self.d / "x.mkv"
        subprocess.run(["mkvmerge", "-q", "-o", str(other), str(self.v)], check=True)
        os.replace(other, self.v)
        before = packets(self.v)

        def change(ts):
            ts[0].language = "pt-br"
            ts[1].title = "x" * 300
        p = self.plan(change, title_mode="name")
        runner.run(p)
        self.assertTrue(p.tagged)
        got = probe(self.v)
        self.assertEqual((got.audios[0].language, got.audios[1].title, got.title), ("por", "x" * 300, "Mirante S01E01"))
        self.assertEqual(packets(self.v), before)
        mkvmerge_ok(self, self.v)
        out = subprocess.run(["mkvmerge", "-J", str(self.v)], capture_output=True, text=True).stdout
        self.assertNotEqual(json.loads(out)["tracks"][1]["properties"].get("language_ietf"), "en")   # o idioma antigo não sobra

    def test_muda_o_nome_do_arquivo(self):
        out = self.d / "Season 01" / "Mirante S01E01 novo.mkv"
        inode = self.v.stat().st_ino
        p = self.plan(output=out)
        self.assertEqual(runner.run(p), out)
        self.assertTrue(p.tagged)
        self.assertEqual(out.stat().st_ino, inode)
        self.assertFalse(self.v.exists())

    def test_sem_espaco_copia_como_antes(self):
        p = self.plan(lambda ts: setattr(ts[0], "title", "y" * 5000))
        self.assertIsNotNone(p.tags)
        runner.run(p)
        self.assertFalse(p.tagged)
        self.assertEqual(probe(self.v).audios[0].title, "y" * 5000)
        self.assertEqual(self.trashed, [self.v.name])

    def test_todo_tamanho_de_nome(self):
        """O espaço que sobra passa por 0, 1, 2… bytes: em todos, ou cabe e fica certo, ou recusa sem tocar no arquivo."""
        fits = 0
        base = self.v.read_bytes()
        for n in range(0, 140, 3):
            self.v.write_bytes(base)
            info = probe(self.v)
            changes = {1: {"title": "z" * n}}
            try:
                patch = mkvedit.prepare(info, changes)
            except mkvedit.Unfit:
                self.assertTrue(self.v.read_bytes() == base)
                continue
            mkvedit.apply(info, patch, changes, None, self.d / "r")
            self.assertEqual(probe(self.v).audios[0].title, "z" * n)
            fits += 1
        self.assertGreater(fits, 10)
        mkvmerge_ok(self, self.v)

    def test_quando_nao_vale(self):
        def drop(ts):
            ts[1].keep = False

        def swap(ts):
            ts[0], ts[1] = ts[1], ts[0]
        self.assertIsNone(self.plan(drop).tags)
        self.assertIsNone(self.plan(swap).tags)
        self.assertIsNone(self.plan(lambda ts: setattr(ts[2], "offset", 1.0)).tags)
        self.assertIsNone(self.plan(output=self.d / "a.mp4", container="mp4").tags)
        self.assertIsNone(self.plan(video="av1").tags)
        info = probe(self.v)
        self.assertIsNone(build(info, tracks_from(info), Options(tags_in_place=True)).tags)              # o original fica
        self.assertIsNone(build(info, tracks_from(info), Options(replace_original=True), output=self.v).tags)   # opção desligada

    def test_arquivo_com_dois_nomes_nao_e_tocado(self):
        """Torrent semeando por link: alterar a cópia da biblioteca estragaria a outra."""
        twin = self.d / "semeando.mkv"
        os.link(self.v, twin)
        before = twin.read_bytes()
        p = self.plan(lambda ts: setattr(ts[0], "language", "jpn"))
        runner.run(p)
        self.assertFalse(p.tagged)
        self.assertTrue(twin.read_bytes() == before)
        self.assertEqual(probe(self.v).audios[0].language, "jpn")

    def test_nao_ocupa_espaco(self):
        p = self.plan(lambda ts: setattr(ts[0], "language", "jpn"))
        self.assertEqual(space_problems([p], Options(), margin=1 << 60), [])
        p.tags = None
        self.assertEqual(len(space_problems([p], Options(), margin=1 << 60)), 1)


class SegurancaTest(Base):
    def test_resultado_estranho_desfaz(self):
        before = self.v.read_bytes()
        info = probe(self.v)
        changes = {1: {"language": "jpn"}}
        patch = mkvedit.prepare(info, changes)
        with mock.patch.object(mkvedit, "_same", lambda *_: False), self.assertRaises(mkvedit.Unfit):
            mkvedit.apply(info, patch, changes, None, self.d / "r")
        self.assertTrue(self.v.read_bytes() == before)
        with mock.patch.object(mkvedit, "probe", side_effect=RuntimeError("caiu")), self.assertRaises(RuntimeError):
            mkvedit.apply(info, patch := mkvedit.prepare(info, changes), changes, None, self.d / "r")
        self.assertTrue(self.v.read_bytes() == before)
        self.assertEqual(list((self.d / "r").iterdir()), [])

    def test_queda_no_meio_recupera_ao_abrir(self):
        before = self.v.read_bytes()
        info = probe(self.v)
        changes = {1: {"language": "jpn", "title": "Outro nome"}}
        patch = mkvedit.prepare(info, changes)
        real, folder = mkvedit._write, self.d / "r"

        def dies(path, at, data):                      # grava metade e "morre": nada mais é gravado
            if data == patch.new:
                real(path, at, data[:len(data) // 2])
            raise KeyboardInterrupt
        with mock.patch.object(mkvedit, "_write", dies), self.assertRaises(KeyboardInterrupt):
            mkvedit.apply(info, patch, changes, None, folder)
        self.assertFalse(self.v.read_bytes() == before)
        self.assertEqual(len(list(folder.iterdir())), 1)
        self.assertEqual(mkvedit.recover(folder), [self.v])
        self.assertTrue(self.v.read_bytes() == before)
        self.assertEqual(list(folder.iterdir()), [])

    def test_recuperar_nao_toca_em_arquivo_trocado(self):
        info = probe(self.v)
        patch = mkvedit.prepare(info, {1: {"language": "jpn"}})
        with mock.patch.object(mkvedit, "_write", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            mkvedit.apply(info, patch, {1: {"language": "jpn"}}, None, self.d / "r")
        data = bytearray(self.v.read_bytes())
        for k in range(patch.at, patch.at + len(patch.old)):
            data[k] = 0x7F
        self.v.write_bytes(data)
        self.assertEqual(mkvedit.recover(self.d / "r"), [])
        self.assertEqual(self.v.read_bytes(), bytes(data))

    def test_arquivo_estragado_e_recusado(self):
        info = probe(self.v)
        self.v.write_bytes(b"\x1aE\xdf\xa3" + bytes(200))
        with self.assertRaises(mkvedit.Unfit):
            mkvedit.prepare(info, {1: {"language": "jpn"}})


class NomesTest(unittest.TestCase):
    CASES = {
        "[Grupo]_CR_AVC": "", "CR_Portuguese(Brazil)": "", "CR_AAC": "", "[DD5.1 - 640Kbps]": "", "x264 8bit [GrupoX]": "",
        "DTS Core 1509 Kbps 5.1 (Untouched)": "", "Dolby Digital Plus / 5.1 / 48 kHz / 640 kbps": "", "English AC-3 5.1": "",
        "GrupoX - Nora.Vidal.2023.1080p.WEBRip.x264": "", "Baixe em www.exemplo.com": "", "X265 HDR10 1080p By Fulano": "",
        "Comentários do diretor [AAC 2.0]": "Comentários do diretor", "Dublagem clássica - AC3 2.0": "Dublagem clássica",
        "[Grupo] Signs & Songs": "Signs & Songs",
        # sem lixo: ficam iguais
        "BR Completa (Plataforma)": None, "BR editado com abertura (ABC DEF)": None, "japonês [original]": None, "Stereo": None,
        "Português (Brasil) (tradução automática)": None, "PT-BR 5.1": None, "Original": None, "": None, "Max": None,
        "Comentários por Fulano": None}

    def test_limpar(self):
        for name, want in self.CASES.items():
            self.assertEqual(tracknames.clean(name), name if want is None else want, name)

    def test_aplicar_nao_copia_a_limpeza(self):
        """O modelo teve o nome limpo; no outro episódio a mesma faixa tem um nome útil, que fica."""
        with mock.patch.object(P, "CLEAN_NAMES", True):
            info = lambda title: P.MediaInfo(Path("a.mkv"), streams=[P_stream(title)])   # noqa: E731
            a, b = tracks_from(info("[Grupo] AAC")), tracks_from(info("Comentários"))
            self.assertEqual(a[0].title, "")
            P.apply_to(a, b)
            self.assertEqual(b[0].title, "Comentários")


def P_stream(title):
    from apposoflix.probe import Stream
    return Stream(0, "audio", "aac", "jpn", title=title, default=True)


class JanelaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        self.ws = self.b.workspace()
        self.v = video(self.b.root / "Mirante" / "Mirante S01E01.mkv", subs=False)
        P.CLEAN_NAMES = True
        self.addCleanup(setattr, P, "CLEAN_NAMES", False)

    def test_troca_so_a_etiqueta(self):
        dirty = self.v.with_name("x.mkv")
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.v), "-map", "0", "-c", "copy", "-metadata:s:v:0", "title=[Grupo]_AVC",
                        "-metadata:s:a:0", "title=[Grupo] AAC 2.0", str(dirty)], check=True)
        os.replace(dirty, self.v)
        inode = self.v.stat().st_ino
        self.ws.add_paths([str(self.v)])
        self.b.idle(self.ws)
        ep = self.ws.episodes[0]
        self.assertEqual(ep.tracks[0].title, "")
        self.ws.out_mode.setCurrentIndex(self.ws.out_mode.findData("same"))
        self.ws.name_mode.setCurrentIndex(self.ws.name_mode.findData("{name}"))
        self.ws.replace.setChecked(True)
        self.ws._mark(ep, True)
        self.b.answer(self.b.button("Yes"))
        self.ws.start()
        self.b.idle(self.ws)
        self.assertIn("etiquetas", self.b.dialogs[-1])
        self.assertIn("só as etiquetas mudaram", ep.status)
        self.assertEqual((self.b.trashed, self.v.stat().st_ino), ([], inode))
        got = probe(self.v)
        self.assertEqual((got.videos[0].title, got.audios[0].title), ("", "Inglês"))

    def test_verificacao_aponta_os_nomes(self):
        from apposoflix import check, fixes
        self.assertEqual(check.data_problems(probe(self.v)), [])
        info = probe(self.v)
        info.audios[0].title = "[Grupo] AAC 2.0"
        self.assertEqual(check.data_problems(info), [check.JUNK_NAMES])
        found = [check.Found(self.v, "dados", check.JUNK_NAMES)]
        self.assertEqual(fixes.state(found, tracks_from(info), True), (["nomes das faixas limpos"], []))

    def test_le_varios_juntos_e_na_ordem(self):
        folder = self.b.root / "Serie"
        for n in range(1, 13):
            video(folder / f"Kazemori S01E{n:02d}.mkv", subs=False)
        (folder / "Kazemori S01E05.mkv").write_bytes(b"estragado")
        real, order, running, most = self.b.A.probe, [], [0], [0]

        def slow(path, *a):
            running[0] += 1
            most[0] = max(most[0], running[0])
            time.sleep(0.05)
            try:
                return real(path, *a)
            finally:
                running[0] -= 1
        real_probed = self.ws._probed
        self.ws._probed = lambda ep, *a: (order.append(ep.pair.key.episode), real_probed(ep, *a))
        with mock.patch.object(self.b.A, "probe", slow):
            self.ws.add_paths([str(folder)])
            self.b.idle(self.ws)
        self.assertEqual(order, list(range(1, 13)))
        self.assertGreater(most[0], 1)
        self.assertEqual([bool(ep.error) for ep in self.ws.episodes].index(True), 4)
        self.assertEqual(sum(ep.info is not None for ep in self.ws.episodes), 11)

    def test_pasta_na_lista_so_com_mais_de_uma(self):
        def name():
            return self.ws.table.item(0, self.b.A.COL_VIDEO).text()
        self.ws.add_paths([str(self.v)])
        self.b.idle(self.ws)
        self.assertEqual(name(), self.v.name)
        other = video(self.b.root / "Outra" / "Mirante S01E02.mkv", subs=False)
        self.ws.add_paths([str(other)])
        self.b.idle(self.ws)
        self.assertIn(" / ", name())
        self.ws.remove_episodes([ep for ep in self.ws.episodes if ep.pair.video == other])
        self.assertEqual(name(), self.v.name)


if __name__ == "__main__":
    unittest.main()
