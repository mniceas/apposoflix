"""Bancada para testar a janela inteira como uma pessoa usaria, sem tocar em nada de verdade.

- vídeos sintéticos de verdade (ffmpeg lavfi, 2 s, 2 áudios e 1 legenda embutida) em pastas parecidas com as reais;
- TMDB de mentira (obras inventadas), sem internet: qualquer pedido que não seja para 127.0.0.1 falha, e o Ollama também;
- programas externos: só ffmpeg, ffprobe e gdbus rodam; o resto (whisper, xdg-open…) é anotado e falha como se não existisse;
- lixeira de mentira (os arquivos vão para uma pasta da bancada), navegador e player de mentira (só anotam);
- toda janela que abrir (pergunta, escolha de pasta, menu) fecha sozinha, a não ser que o teste responda;
- todo erro não tratado (num botão ou num trabalho em segundo plano) é guardado em `errors`.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_REAL_POPEN = subprocess.Popen
ALLOWED = {"ffmpeg", "ffprobe", "gdbus"}


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


SRT_EN = "1\n00:00:00,200 --> 00:00:01,000\nHello there.\n\n2\n00:00:01,100 --> 00:00:01,800\nGood morning.\n"
SRT_PT = "1\n00:00:00,200 --> 00:00:01,000\nOlá.\n\n2\n00:00:01,100 --> 00:00:01,800\nBom dia, tudo bem?\n"
_CACHE = {}


def video(path: Path, subs: bool = True, audio: tuple = ("eng", "por")):
    """Vídeo de 2 s: vídeo mpeg4, áudios (eng + por), e (opcional) uma legenda inglesa embutida. Feito uma vez e copiado."""
    key = (path.suffix, subs, audio)
    if key not in _CACHE:
        d = Path(tempfile.mkdtemp(prefix="apposoflix-bancada-"))
        src = d / f"modelo{path.suffix}"
        (d / "en.srt").write_text(SRT_EN)
        args = ["-f", "lavfi", "-i", "testsrc=s=160x90:r=10:d=2"]
        for i, _ in enumerate(audio):
            args += ["-f", "lavfi", "-i", f"sine=f={440 + 220 * i}:d=2"]
        if subs:
            args += ["-i", d / "en.srt"]
        for i in range(len(audio) + 1 + bool(subs)):
            args += ["-map", str(i)]
        args += ["-c:v", "mpeg4", "-c:a", "aac", "-b:a", "32k"]
        for i, lang in enumerate(audio):
            args += [f"-metadata:s:a:{i}", f"language={lang}"]
        if subs:
            args += ["-c:s", "srt" if path.suffix == ".mkv" else "mov_text", "-metadata:s:s:0", "language=eng"]
        ffmpeg(*args, src)
        _CACHE[key] = src
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(_CACHE[key], path)
    return path


def sub(path: Path, text: str = SRT_PT):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


# ------------------------------------------------------------------ TMDB de mentira

class FakeTMDB:
    """Obras inventadas; o nome buscado decide o resultado."""
    def __init__(self):
        from apposoflix.tmdb import Work
        self.Work = Work
        self.works = {
            ("serie", "mirante"): Work("serie", 9001, "Mirante", "Mirante", 2024, "Uma série inventada.", "", 7.5, 10,
                                       ["Drama"], 2, 0, "tt0000001", None, ["BR"]),
            ("filme", "kazemori"): Work("filme", 9002, "Kazemori", "風森", 1996, "Um filme inventado.", "", 7.1, 10,
                                        ["Animação"], 0, 91, "tt0000002", None, ["JP"], True),
            ("filme", "nora vidal"): Work("filme", 9003, "Nora Vidal", "Nora Vidal", 2001, "Outro filme.", "", 6.0, 10,
                                          ["Drama"], 0, 100, "tt0000003", None, ["BR"]),
        }
        self.calls = []

    def check_key(self):
        pass

    def search(self, kind, query, year=None):
        self.calls.append(("search", kind, query))
        q = query.lower()
        return [w for (k, name), w in self.works.items() if k == kind and name in q]

    def find(self, kind, title, year=None):
        from apposoflix.tmdb import TMDB
        return TMDB.find(self, kind, title, year)

    def season_names(self, show_id):
        return {}

    def episode_groups(self, show_id):
        return []

    def details(self, kind, id_):
        return next(w for (k, _), w in self.works.items() if w.id == id_)

    def season(self, show_id, season):
        from apposoflix.tmdb import EpisodeInfo
        return [EpisodeInfo(season, n, f"Episódio {n}") for n in range(1, 11)]

    def english_names(self, show_id, season):
        return {n: f"Episode {n}" for n in range(1, 11)}

    def image(self, path, size="w342"):
        return None

    def credits(self, *a, **k):
        return []

    def __getattr__(self, name):            # qualquer outra pergunta: nada a dizer
        return lambda *a, **k: None


# ------------------------------------------------------------------ a bancada

class Bench:
    def __init__(self, test):
        from PySide6.QtCore import QSettings, QTimer
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory(prefix="apposoflix-bancada-")
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.trash_dir = self.root / "_lixeira"
        self.errors: list[str] = []
        self.problems: list[str] = []      # erros tratados (o app avisou): o teste decide se são esperados
        self.opened: list[str] = []        # links e arquivos que iriam para o navegador ou o player
        self.blocked: list[str] = []       # programas e endereços barrados
        self.trashed: list[Path] = []
        self.answers: list = []            # respostas para as próximas janelas (função que recebe a janela)
        self.dialogs: list[str] = []       # títulos/textos das janelas que abriram
        self.explore = None                # função que clica nos botões de cada janela que abrir (uma de cada vez)
        self._exploring = False
        self.tmdb = FakeTMDB()
        for scope in (QSettings.UserScope, QSettings.SystemScope):
            QSettings.setPath(QSettings.IniFormat, scope, str(self.root / "cfg"))
            QSettings.setPath(QSettings.NativeFormat, scope, str(self.root / "cfg"))
        os.environ["XDG_CACHE_HOME"] = str(self.root / "cache")
        from apposoflix import app as A, logbook, runner
        self.A = A
        self.stack = []

        def popen(cmd, *a, **k):
            name = os.path.basename(str(cmd[0] if isinstance(cmd, (list, tuple)) else str(cmd).split()[0]))
            if name not in ALLOWED:
                self.blocked.append(name)
                raise FileNotFoundError(2, "barrado na bancada", name)
            return _REAL_POPEN(cmd, *a, **k)

        real_urlopen = urllib.request.urlopen

        def urlopen(req, *a, **k):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            host = urllib.parse.urlsplit(url)
            if host.hostname != "127.0.0.1" or host.port == 11434:
                self.blocked.append(url.split("?")[0])
                raise urllib.error.URLError("sem internet na bancada")
            return real_urlopen(req, *a, **k)

        def trash(path, *a, **k):
            path = Path(path)
            self.trash_dir.mkdir(exist_ok=True)
            target = self.trash_dir / f"{len(self.trashed)}-{path.name}"
            shutil.move(str(path), target)
            self.trashed.append(path)

        def captured(kind, value, tb):
            self.errors.append("".join(traceback.format_exception(kind, value, tb)))

        def problem(what, error):
            self.problems.append(f"{what}: {type(error).__name__}: {error}")

        patches = [mock.patch("subprocess.Popen", popen), mock.patch("urllib.request.urlopen", urlopen),
                   mock.patch.object(runner, "trash", trash), mock.patch.object(A, "trash", trash),
                   mock.patch.object(logbook, "captured", captured), mock.patch.object(logbook, "problem", problem),
                   mock.patch.object(A, "tmdb_client", lambda *_: self.tmdb),
                   mock.patch.object(A.QDesktopServices, "openUrl", lambda url: self.opened.append(url.toString()) or True),
                   mock.patch("webbrowser.open", lambda url, *a, **k: self.opened.append(url) or True),
                   mock.patch.object(sys, "excepthook", captured)]
        for p in patches:
            p.start()
            test.addCleanup(p.stop)
        self.timer = QTimer()
        self.timer.timeout.connect(self._close_popups)
        self.timer.start(30)
        test.addCleanup(self.timer.stop)
        test.addCleanup(self._check, test)
        self.test = test

    # ---------------------------------------------------------- janelas que abrem sozinhas
    def _close_popups(self):
        from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox
        for w in QApplication.topLevelWidgets():
            if not w.isVisible():
                continue
            if isinstance(w, QMenu):
                w.close()
            elif isinstance(w, QDialog) and (w.isModal() or w is QApplication.activeModalWidget()):
                text = w.text() if isinstance(w, QMessageBox) else w.windowTitle()
                self.dialogs.append(text)
                if self.answers:
                    self.answers.pop(0)(w)
                    continue
                if self.explore and not self._exploring and not isinstance(w, QMessageBox):
                    self._exploring = True
                    try:
                        self.explore(w)
                    finally:
                        self._exploring = False
                if w.isVisible():
                    w.reject()
        pop = QApplication.activePopupWidget()
        if pop is not None:
            pop.close()

    def answer(self, *fns):
        """Respostas para as próximas janelas, na ordem (ex.: bench.button("Substituir"))."""
        self.answers.extend(fns)

    @staticmethod
    def button(text):
        def click(box):
            from PySide6.QtWidgets import QAbstractButton
            for b in box.findChildren(QAbstractButton):
                if b.text().replace("&", "") == text:
                    b.click()
                    return
            raise AssertionError(f"sem o botão {text!r}: {[b.text() for b in box.findChildren(QAbstractButton)]}")
        return click

    # ---------------------------------------------------------- esperar
    def wait(self, until, timeout=20.0, what="a tarefa"):
        end = time.time() + timeout
        while time.time() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.01)
        raise AssertionError(f"{what} não terminou em {timeout} s")

    def idle(self, ws, timeout=30.0):
        """Até a aba não ter nenhuma tarefa (ler, identificar, processar, sincronizar)."""
        def quiet():
            return not (ws.busy() or ws.busy_ai() or ws.auto.running() or ws.auto_queue
                        or any(ep.info is None and not ep.error for ep in ws.episodes))
        end = time.time() + timeout
        calm = None
        while True:                        # calma por 0,4 s seguidos: passos agendados (QTimer) começam nesse meio-tempo
            self.wait(quiet, max(0.1, end - time.time()), "a aba")
            calm = calm or time.time()
            self.app.processEvents()
            time.sleep(0.01)
            if not quiet():
                calm = None
            elif time.time() - calm > 0.4:
                return

    def window(self):
        w = self.A.MainWindow()
        w.resize(1400, 900)
        w.show()
        self.test.addCleanup(lambda: (w.close(), w.deleteLater()))
        self.app.processEvents()
        return w

    def workspace(self):
        from PySide6.QtCore import QSettings
        ws = self.A.Workspace(QSettings(str(self.root / "cfg" / "aba.conf"), QSettings.IniFormat))
        ws.resize(1300, 800)
        ws.show()
        self.test.addCleanup(ws.deleteLater)
        return ws

    def _check(self, test):
        self.app.processEvents()
        if self.errors:
            raise AssertionError("erro não tratado:\n" + "\n".join(self.errors))
