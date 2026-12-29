"""Bancada para testar a janela inteira como uma pessoa usaria, sem tocar em nada de verdade.

- vídeos sintéticos de verdade (ffmpeg lavfi, 2 s, 2 áudios e 1 legenda embutida) em pastas parecidas com as reais;
- TMDB de mentira (obras inventadas), sem internet: qualquer pedido que não seja para 127.0.0.1 falha, e o Ollama também;
- programas externos: só ffmpeg, ffprobe e gdbus rodam; o resto (whisper, xdg-open…) é anotado e falha como se não existisse;
- lixeira de mentira (os arquivos vão para uma pasta da bancada), navegador e player de mentira (só anotam);
- toda janela que abrir (pergunta, escolha de pasta, menu) fecha sozinha, a não ser que o teste responda;
- todo erro não tratado (num botão ou num trabalho em segundo plano) é guardado em `errors`.
"""
import os
import re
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

import shiboken6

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

    def _by_season_title(self, title, year):
        from apposoflix.tmdb import TMDB
        return TMDB._by_season_title(self, title, year)

    def season_names(self, show_id):
        return {}

    def episode_groups(self, show_id):
        return []

    def season_translations(self, show_id, seasons):
        return {}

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

PORTUGUESE = re.compile(r"\b\w*(?:ção|ções|ão|ões|ê|ç|ã|õ)\w*\b|\b(?:não|da|dos|nas|uma?|que|para|por|sem|já|é|só|você|"
                        r"vídeos?|legendas?|faixas?|áudios?|pastas?|arquivos?|abrir|fechar|idiomas?|pronto|falta|erro|nenhuma?|mais|"
                        r"original d|forçada|padrão|inglês|japonês|português|brasil|episódios?|biblioteca|lixeira|temporadas?|filmes?|séries?)\b", re.I)
# o que é português de propósito: a escolha do idioma, dados de mentira do TMDB e nomes de arquivos dos testes
ON_PURPOSE = re.compile(r"Episódio \d+|Uma série inventada|Um filme inventado|Animação|Français|Türkçe|vídeo Matroska|legendas SubRip|OpenSubtitles\.com|Vídeos|Português \((?:Brasil|Portugal)\)|Matheus Nicéas|/\S+|\S+\.(?:mkv|mp4|srt|ass|nfo)\b")


def portuguese(text: str) -> str:
    found = PORTUGUESE.search(ON_PURPOSE.sub(" ", re.sub(r"<[^>]*>", " ", text)))
    return found[0] if found else ""


def screen_texts(top):
    """(onde, texto) de tudo o que uma janela mostra: rótulos, botões, dicas, listas, cabeçalhos, menus e campos."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QAbstractItemView, QComboBox, QTableView, QTabWidget, QTreeView, QWidget
    for w in [top, *top.findChildren(QWidget), *top.findChildren(QAction)]:
        if not shiboken6.isValid(w):
            continue
        name = type(w).__name__
        for get in ("windowTitle", "text", "toolTip", "placeholderText", "title", "informativeText"):
            fn = getattr(w, get, None)
            if callable(fn):
                try:
                    value = fn()
                except TypeError:
                    continue
                if isinstance(value, str) and value:
                    yield f"{name}.{get}", value
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                yield f"{name}[{i}]", w.itemText(i)
                yield f"{name}[{i}] dica", str(w.itemData(i, Qt.ToolTipRole) or "")
        if isinstance(w, QTabWidget):
            for i in range(w.count()):
                yield f"{name} aba", w.tabText(i)
                yield f"{name} dica da aba", w.tabToolTip(i)
        if isinstance(w, QAbstractItemView) and w.model() is not None:
            m = w.model()
            columns = m.columnCount() if isinstance(w, (QTableView, QTreeView)) else 1
            for c in range(columns):
                for role in (Qt.DisplayRole, Qt.ToolTipRole):
                    yield f"{name} cabeçalho", str(m.headerData(c, Qt.Horizontal, role) or "")
            stack = [m.index(-1, -1)]
            while stack:
                parent = stack.pop()
                for r in range(min(m.rowCount(parent), 60)):
                    for c in range(columns):
                        i = m.index(r, c, parent)
                        for role in (Qt.DisplayRole, Qt.ToolTipRole):
                            yield f"{name} célula", str(i.data(role) or "")
                    stack.append(m.index(r, 0, parent))


class Bench:
    def __init__(self, test):
        from PySide6.QtCore import QSettings, QTimer
        from PySide6.QtWidgets import QApplication
        self.untranslated, self._read = {}, set()
        test.addCleanup(lambda: test.assertFalse(self.untranslated, "textos em português na interface em inglês:\n"
                                                 + "\n".join(f"  {t!r} em {w}" for t, w in self.untranslated.items())))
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
        from apposoflix import app as A, logbook, runner, trashcan
        self.A = A
        self.stack = []

        def popen(cmd, *a, **k):
            name = os.path.basename(str(cmd[0] if isinstance(cmd, (list, tuple)) else str(cmd).split()[0]))
            own = str(cmd[0] if isinstance(cmd, (list, tuple)) else "").startswith(str(self.root))   # programa falso do teste
            if name not in ALLOWED and not own:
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
            for d in ("files", "info"):
                (self.trash_dir / d).mkdir(parents=True, exist_ok=True)
            target = self.trash_dir / "files" / f"{len(self.trashed)}-{path.name}"
            shutil.move(str(path), target)
            (self.trash_dir / "info" / f"{target.name}.trashinfo").write_text(
                f"[Trash Info]\nPath={urllib.parse.quote(str(path))}\nDeletionDate=2026-01-01T00:00:00\n")
            self.trashed.append(path)

        def captured(kind, value, tb):
            self.errors.append("".join(traceback.format_exception(kind, value, tb)))

        def problem(what, error):
            self.problems.append(f"{what}: {type(error).__name__}: {error}")

        real_single = QTimer.singleShot
        self.scheduled: dict[int, float] = {}       # QTimer.singleShot ainda não disparados: id → quando dispara

        def single_shot(ms, *rest):
            """Anota os passos agendados, para idle() saber que ainda vem coisa (em vez de esperar um tempo fixo)."""
            fn = rest[-1] if rest else None
            if len(rest) != 1 or not callable(fn):
                return real_single(ms, *rest)
            key = id(object())
            self.scheduled[key] = time.time() + ms / 1000

            def run():
                self.scheduled.pop(key, None)
                fn()
            owner = getattr(fn, "__self__", None)
            if owner is not None and hasattr(owner, "metaObject"):
                return real_single(ms, owner, run)          # morre junto com o dono, como o original
            return real_single(ms, run)

        patches = [mock.patch.object(trashcan, "folders", lambda _p: [(self.trash_dir, Path("/"))]),
                   mock.patch.object(QTimer, "singleShot", staticmethod(single_shot)),
                   mock.patch("subprocess.Popen", popen), mock.patch("urllib.request.urlopen", urlopen),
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
            if not shiboken6.isValid(w) or not w.isVisible():
                continue
            if isinstance(w, QMenu):
                w.close()
            elif isinstance(w, QDialog) and (w.isModal() or w is QApplication.activeModalWidget()):
                text = w.text() if isinstance(w, QMessageBox) else w.windowTitle()
                self.dialogs.append(text)
                self.read_screen()
                if self.answers:
                    self.answers.pop(0)(w)
                    continue
                inner = self._close_inner(w)
                if self.explore and not self._exploring and not isinstance(w, QMessageBox):
                    self._exploring = True
                    try:
                        self.explore(w)
                    finally:
                        self._exploring = False
                if w.isVisible():
                    w.reject()
                if shiboken6.isValid(inner):
                    inner.stop()
        pop = QApplication.activePopupWidget()
        if pop is not None:
            pop.close()

    def _close_inner(self, outer):
        """Fecha as janelas que `outer` abrir (enquanto ela está sendo atendida, o temporizador da bancada não dispara)."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
        timer = QTimer()

        def look():
            w = QApplication.activeModalWidget()
            if w is None or w is outer:
                return
            self.dialogs.append(w.text() if isinstance(w, QMessageBox) else w.windowTitle())
            lose = [b for b in w.buttons() if w.buttonRole(b) == QMessageBox.DestructiveRole] if isinstance(w, QMessageBox) else []
            lose[0].click() if lose else w.reject()           # "salvar as mudanças?": descarta, para a de fora poder fechar
        timer.timeout.connect(look)
        timer.start(30)
        return timer

    # ---------------------------------------------------------- interface em inglês: nenhum texto em português na tela
    def read_screen(self):
        """Em inglês, anota em self.untranslated todo texto em português que estiver em alguma janela aberta."""
        from apposoflix import i18n
        if i18n.LANG == "pt":
            return
        from PySide6.QtWidgets import QApplication
        for top in QApplication.topLevelWidgets():
            if shiboken6.isValid(top) and top.isVisible():
                for where, text in screen_texts(top):
                    if text in self._read:
                        continue
                    self._read.add(text)
                    bad = portuguese(text)
                    if bad:
                        self.untranslated[text[:200]] = f"{where} ({bad})"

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

    SOON = 1.0      # temporizador que dispara em até 1 s conta como tarefa por vir (os do app: 0–400 ms)
    CALM = 0.08     # e, sem nada agendado, mais este tanto de calma (o fecha-janelas roda a cada 30 ms)

    def pending(self) -> bool:
        """Algo agendado para logo: QTimer.singleShot, temporizador de disparo único ativo ou janela/menu por fechar."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QDialog, QMenu
        now = time.time()
        if any(now - 0.5 < at for at in self.scheduled.values()):
            return True
        for top in QApplication.topLevelWidgets():
            if top.isVisible() and (isinstance(top, QMenu) or isinstance(top, QDialog) and top.isModal()):
                return True
            for t in top.findChildren(QTimer):
                if t.isActive() and t.isSingleShot() and 0 <= t.remainingTime() <= self.SOON * 1000:
                    return True
        return False

    def idle(self, ws, timeout=30.0):
        """Até a aba não ter nenhuma tarefa (ler, identificar, processar, sincronizar) nem passo agendado."""
        def quiet():
            return not (ws.busy() or ws.busy_ai() or ws.opening_lines or ws.auto.running() or ws.sizing.running() or ws.auto_queue or ws.listen_queue or ws.burn_queue
                        or any(ep.info is None and not ep.error for ep in ws.episodes) or self.pending())
        end = time.time() + timeout
        calm = None
        while True:
            self.wait(quiet, max(0.1, end - time.time()), "a aba")
            calm = calm or time.time()
            self.app.processEvents()
            time.sleep(0.01)
            if not quiet():
                calm = None
            elif time.time() - calm > self.CALM:
                self.read_screen()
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
