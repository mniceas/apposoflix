"""Janela “Verificar”: procura problemas nos vídeos que já existem e mostra por obra (série ou filme).

Não altera nada: cada obra marcada abre numa aba, com o que dá para resolver já resolvido (ver fixes.py)."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMenu, QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from .i18n import tr
from . import config, library, tema
from .check import Found, What, check
from .library import identify
from .naming import PREFERRED, episode_key, in_text
from .settings_ui import Check
from .steps import Step

# tipo → como aparece na lista; a ordem é a da gravidade
SHORT = {"erro": tr("não abriu"), "sincronia": tr("fora de sincronia"), "maquina": tr("legenda automática com defeito"), "literal": tr("tradução parece ruim"), "outro": tr("legenda só em outro idioma"),
         "sem": tr("sem legenda"), "solta": tr("legenda solta"), "duvida": tr("sincronia sem certeza"), "semidioma": tr("legenda sem idioma marcado"),
         "dados": tr("dados incompletos"), "comentario": tr("áudio de comentários"), "nomes": tr("nome ou pasta fora do padrão")}
MOVIES = tr("Filmes")
SEASON = tr(" — temporada ")
NO_AUDIO = tr("áudio sem idioma")


def lacks(found: list[Found]) -> dict[str, list[Found]]:
    """Os problemas de um vídeo, um grupo para cada: título na lista “por problema” → o que corrigir (só daquilo)."""
    main = in_text(PREFERRED[0])
    titles = {"sem": tr("Sem legenda em {0}", main), "outro": tr("Legenda só em outro idioma, falta em {0}", main),
              "semidioma": tr("Legenda sem idioma marcado"), "sincronia": tr("Legenda fora de sincronia"), "maquina": tr("Legenda automática com defeito"),
              "literal": tr("Tradução parece ruim"), "solta": tr("Legenda em arquivo separado, fora do vídeo"), "duvida": tr("Sincronia sem certeza"),
              "comentario": tr("Áudio de comentários"), "nomes": tr("Nome ou pasta fora do padrão"), "erro": tr("Não abriu")}
    out: dict[str, list[Found]] = {}
    for f in found:
        if f.kind == "dados":                        # junta coisas diferentes num item só
            audio, rest = NO_AUDIO in f.reason, ", ".join(x for x in f.reason.split(", ") if x != NO_AUDIO)
            if audio:
                out[tr("Áudio sem idioma marcado")] = [replace(f, reason=NO_AUDIO)]
            if rest:
                out[tr("Título, nome ou idioma das faixas por arrumar")] = [replace(f, reason=rest)]
        elif f.kind != "ok":
            out[titles[f.kind]] = [f]
    return out


ORDER = (tr("Sem legenda"), tr("Legenda só"), tr("Áudio sem"), tr("Legenda sem"), tr("Legenda fora"), tr("Legenda automática"), tr("Tradução"), tr("Legenda em"), tr("Sincronia"),
         tr("Áudio de"), tr("Título"), tr("Nome"), tr("Não abriu"))


def work_of(video: Path) -> str:
    """Série pelo nome; todos os filmes juntos."""
    key = episode_key(video)
    return identify(video, key).title if key else MOVIES


class Scan(Check):
    """A verificação em segundo plano. Herda de Check para o fechamento do app saber que ela existe."""
    step = Signal(object, int, int)
    heard = Signal(object, int, int)          # segunda parte: a sincronia que depende do áudio

    def __init__(self, places: list[Path], what: What, roots: list[Path]):
        super().__init__(lambda: check(places, what, self.step.emit, lambda: self.stop, roots, self.heard.emit))
        self.stop = False


class CheckWindow(QDialog):
    fix = Signal(str, list)                   # obra, [[Found] de cada vídeo]
    opened = Signal()                         # já foram todas
    settings_wanted = Signal(str)
    working = Signal()                        # começou ou terminou de verificar

    def __init__(self, parent, settings: QSettings):
        super().__init__(parent)
        tema.links(self)
        self.settings = settings
        self.setWindowTitle(tr("ApposoFlix — Verificar"))
        self.setWindowFlag(Qt.Window)
        self.scan: Scan | None = None
        self.results: dict[Path, list[Found]] = {}
        self.step: Step | None = None         # a parte em andamento, para dizer quanto falta
        self.total = 0                        # vídeos da primeira parte
        self.listening = self.unheard = 0     # vídeos da segunda parte; destes, os que ainda faltam
        self.skip = self.changed = False      # pulou a segunda parte; a lista está atrasada
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self._tick)
        self.shown: dict[str, dict[Path, list[Found]]] = {}      # o que está na lista: grupo → vídeo → achados
        self.straight = False                 # pasta ou arquivo: uma obra só com problema já abre na aba
        lay = QVBoxLayout(self)
        self.head = QLabel()
        font = self.head.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
        self.head.setFont(font)
        lay.addWidget(self.head)
        self.options = QWidget()
        box = QVBoxLayout(self.options)
        box.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Bibliotecas:")))
        self.shelves: dict[Path, QCheckBox] = {}
        for s in config.libraries(settings):
            cb = QCheckBox(s.name)
            cb.setToolTip(str(s.folder))
            cb.setChecked(True)
            cb.toggled.connect(self._refresh)
            self.shelves[s.folder] = cb
            row.addWidget(cb)
        if not self.shelves:
            row.addWidget(QLabel(tr("nenhuma cadastrada.")))
            add = QPushButton(tr("Cadastrar em Configurações…"))
            add.clicked.connect(lambda: (self.settings_wanted.emit("pastas"), self.close()))
            row.addWidget(add)
        row.addStretch(1)
        box.addLayout(row)
        self.deep = QCheckBox(tr("Verificação completa: confere também a sincronia e o texto das legendas (pode demorar: onde só há uma legenda, ouve o vídeo inteiro)"))
        self.names = QCheckBox(tr("Nomes, pastas e dados do arquivo"))
        self.names.setChecked(True)
        self.names.setToolTip(tr("O padrão é “Série (2023)/Season 01/Série S01E01.mkv” e “Filme (2011)/Filme (2011).mkv”, com o idioma\n"
                              "marcado nas faixas."))
        box.addWidget(self.names)
        box.addWidget(self.deep)
        lay.addWidget(self.options)

        row = QHBoxLayout()
        self.go = QPushButton(QIcon.fromTheme("edit-find"), tr("Verificar"))
        self.go.clicked.connect(self._again)
        self.halt = QPushButton(QIcon.fromTheme("process-stop"), tr("Parar"))
        self.halt.clicked.connect(self._halt)
        self.bar = QProgressBar()
        self.bar.setFormat(tr("%v de %m vídeos"))
        self.now = QLabel()
        self.now.setWordWrap(True)
        self.now.hide()
        self.note = QLabel()
        self.note.setWordWrap(True)
        for w, stretch in ((self.go, 0), (self.halt, 0), (self.bar, 1), (self.note, 1)):
            row.addWidget(w, stretch)
        lay.addLayout(row)
        lay.addWidget(self.now)

        self.by = QComboBox()
        self.by.addItem(tr("Por série ou filme"), "obra")
        self.by.addItem(tr("Por problema"), "problema")
        self.by.setToolTip(tr("Por série ou filme: cada obra abre numa aba, com tudo o que ela precisa.\n"
                           "Por problema: todos os vídeos com o mesmo problema, da biblioteca inteira, abrem juntos numa aba só e são\n"
                           "resolvidos de uma vez. A correção mexe só nesse problema."))
        self.by.setCurrentIndex(max(self.by.findData(settings.value("janela/verificar_por", "obra")), 0))
        self.by.currentIndexChanged.connect(self._regroup)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Mostrar:")))
        row.addWidget(self.by)
        row.addStretch(1)
        lay.addLayout(row)

        self.tree = QTreeWidget()
        self.tree.setItemDelegateForColumn(0, tema.CheckGap(self.tree))
        self.tree.setHeaderLabels([tr("Série ou filme"), tr("O que foi encontrado")])
        self.tree.setTextElideMode(Qt.ElideMiddle)
        h = self.tree.header()
        h.setStretchLastSection(True)
        h.setSectionResizeMode(0, QHeaderView.Interactive)
        h.resizeSection(0, 430)
        self.tree.itemChanged.connect(lambda *_: self._refresh())
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        row = QHBoxLayout()
        tip = self.tip = QLabel()
        tip.setWordWrap(True)
        tema.style(tip, "color: palette(placeholder-text);")
        row.addWidget(tip, 1)
        self.open_btn = QPushButton(QIcon.fromTheme("tools-wizard", QIcon.fromTheme("document-edit")), tr("Corrigir os marcados"))
        self.open_btn.setMinimumHeight(38)
        self.open_btn.clicked.connect(self._open_checked)
        row.addWidget(self.open_btn)
        lay.addLayout(row)
        for b in (self.go, self.halt, self.open_btn):
            b.setAutoDefault(False)
        self.resize(940, 640)
        self._name_view()
        self.library()

    # ---------------------------------------------------------------- o que verificar

    def library(self):
        """Verificar → Biblioteca: escolhe quais e clica em Verificar."""
        if self.scan is not None:
            return
        self.head.setText(tr("Biblioteca") if library.program().key == "outro" else tr("Biblioteca {0}", library.program().of))
        self.options.show()
        self.straight = False
        self.places: list[Path] = []
        self._idle(tr("Escolha as bibliotecas e clique em Verificar."))

    def run(self, places: list[Path]):
        """Verificar → Pasta ou Arquivos: verificação completa, já começando."""
        if self.scan is not None:
            return
        self.options.hide()
        self.straight = True
        self.places = list(places)
        self.head.setText(places[0].name if len(places) == 1 else tr("{0} arquivos", len(places)))
        self._start(self.places, What(True, True))

    def _again(self):
        if self.straight:
            self._start(self.places, What(True, True))
        else:
            chosen = [p for p, cb in self.shelves.items() if cb.isChecked()]
            self._start(chosen, What(self.deep.isChecked(), self.names.isChecked()))

    def _start(self, places: list[Path], what: What):
        missing = [p for p in places if not p.exists()]
        if missing or not places:
            self._idle(tr("Não achei (o disco está ligado?): ") + ", ".join(map(str, missing)) if missing else "")
            return
        self.results.clear()
        self.tree.clear()
        self.bar.setRange(0, 0)
        for w, on in ((self.go, False), (self.halt, True), (self.bar, True), (self.note, False), (self.now, True)):
            w.setVisible(on)
        self.halt.setEnabled(True)
        self.halt.setText(tr("Parar"))
        self.listening = self.unheard = 0
        self.skip = self.changed = False
        self.step = Step(tr("Olhando faixas, legendas e nomes") if what.names else tr("Olhando faixas e legendas"))
        self.clock.start()
        self._tick()
        roots = [s.folder for s in config.libraries(self.settings)] or [p for p in places if p.is_dir()]
        self.scan = Scan(places, what, roots)
        self.scan.step.connect(self._found)
        self.scan.heard.connect(self._heard)
        self.scan.result.connect(self._finished)
        self._refresh()
        self.scan.start()
        self.working.emit()

    def stop(self):
        if self.scan is not None:
            self.scan.stop = True
            self.halt.setEnabled(False)

    def _halt(self):
        """O botão: na primeira parte, para; na segunda, pula o que falta e segue com o que já foi visto."""
        self.skip = self.listening > 0
        self.stop()
        if self.skip:                         # não espera os vídeos que ainda estão sendo lidos
            self._finished(self.total)

    # ---------------------------------------------------------------- resultado

    def _found(self, found: list[Found], n: int, total: int):
        self.bar.setRange(0, total)
        self.bar.setValue(n)
        if found:
            self.results[found[0].video] = found
            self.changed = True
        if self.step is not None:
            self.step.advance(n / total)
        if not self.listening:
            self.total = total

    def _heard(self, found: list[Found], n: int, total: int):
        if self.sender() not in (None, self.scan):          # resposta atrasada de uma verificação que foi pulada
            return
        if not self.listening:
            self.listening = total
            self.halt.setText(tr("Pular esta parte"))
            self.halt.setToolTip(tr("Segue com o que já foi encontrado. A sincronia dos vídeos que faltam fica sem conferir."))
            self.step = Step(tr("Conferindo a sincronia das legendas pelo áudio (lê cada vídeo inteiro)"))
        self.unheard = total - n
        self._found(found, n, total)
        if not n:
            self._tick()

    def _tick(self):
        """A cada segundo: quanto falta e a lista com o que já apareceu."""
        if self.step is not None:
            self.now.setText(self.step.text())
        if self.changed:
            self.changed = False
            self._fill(self.groups())

    def by_problem(self) -> bool:
        return self.by.currentData() == "problema"

    def _name_view(self):
        problem = self.by_problem()
        self.tree.setHeaderLabels([tr("Problema"), tr("Série ou filme")] if problem else [tr("Série ou filme"), tr("O que foi encontrado")])
        self.tip.setText((tr("Os vídeos marcados abrem juntos numa aba, e o painel dela traz o botão que resolve todos de uma vez. ") if problem else
                          tr("Cada série ou temporada abre numa aba, com o que dá para resolver já resolvido. "))
                         + tr("Nada muda nos arquivos antes de você clicar em Reprocessar."))

    def _regroup(self, *_):
        self.settings.setValue("janela/verificar_por", self.by.currentData())
        self._name_view()
        self.tree.clear()                     # o que estava marcado era de outro jeito de separar
        self._fill(self.groups())
        self._refresh()

    def groups(self) -> dict[str, list[list[Found]]]:
        return self.problems() if self.by_problem() else self.works()

    def problems(self) -> dict[str, list[list[Found]]]:
        """Problema → os vídeos da biblioteca inteira que têm ele, cada um só com esse problema."""
        out: dict[str, list[list[Found]]] = {}
        for video in sorted(self.results):
            for title, found in lacks(self.results[video]).items():
                out.setdefault(title, []).append(found)
        rank = lambda title: next(i for i, start in enumerate(ORDER) if title.startswith(start))   # noqa: E731
        return dict(sorted(out.items(), key=lambda x: rank(x[0])))

    def works(self) -> dict[str, list[list[Found]]]:
        """Obra (ou temporada, se houver mais de uma) → vídeos com problema, em ordem."""
        out: dict[str, list[list[Found]]] = {}
        seasons: dict[str, set] = {}
        for video in self.results:
            key = episode_key(video)
            seasons.setdefault(work_of(video), set()).add(key.season if key else None)
        for video in sorted(self.results):
            if self.results[video][0].kind != "ok":
                name, key = work_of(video), episode_key(video)
                if key and key.season is not None and len(seasons[name]) > 1:      # cada temporada costuma ter as faixas de um jeito
                    name += f"{SEASON}{key.season}"
                out.setdefault(name, []).append(self.results[video])
        return dict(sorted(out.items(), key=lambda x: (x[0] == MOVIES, [int(n) if n.isdigit() else n for n in re.split(r"([0-9]+)", x[0].lower())])))

    def _finished(self, out):
        if self.sender() not in (None, self.halt, self.scan):
            return
        stopped, self.scan = self.scan.stop and not self.skip, None
        self.clock.stop()
        self.step, self.changed = None, False
        self.working.emit()
        if isinstance(out, Exception):
            self._idle(tr("Não deu para terminar: {0}", out))
            return
        works = self.works()
        self._fill(self.groups())
        bad = sum(map(len, works.values()))
        if not out:
            self._idle(tr("Nenhum vídeo encontrado."))
        elif not bad:
            self._idle((tr("Parado em {0} de {1} vídeos, sem nada", len(self.results), out) if stopped else
                        tr("Tudo certo: {0} vídeo{1}, nada", out, 's' if out > 1 else '')) + tr(" a corrigir.") + self._not_heard())
        else:
            self._idle((tr("Parado em {0} de {1}. ", len(self.results), out) if stopped else "")
                       + tr("{0} de {1} vídeo{2} algo a corrigir. Marque o que quer corrigir.", bad, len(self.results), tr('s têm') if bad > 1 else tr(' tem'))
                       + self._not_heard())
            fixable = {w: v for w, v in works.items() if any(f[0].kind != "erro" for f in v)}
            if self.straight and len({w.split(SEASON)[0] for w in works}) == 1 and fixable and not stopped:
                self._open(fixable)
                self.hide()

    def _not_heard(self) -> str:
        n = self.unheard
        return tr(" Sincronia não conferida em {0} vídeo{1}.", n, 's' if n > 1 else '') if n else ""

    def _idle(self, text: str):
        for w, on in ((self.go, True), (self.halt, False), (self.bar, False), (self.note, True), (self.now, False)):
            w.setVisible(on)
        self.go.setText(tr("Verificar de novo") if self.results else tr("Verificar"))
        self.note.setText(text)
        self._refresh()

    def _fill(self, works):
        blocked = self.tree.blockSignals(True)
        groups = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        was_open = {g.data(0, Qt.UserRole + 1): g.isExpanded() for g in groups}          # a lista se refaz enquanto a pessoa mexe
        chosen = {(title, f[0].video) for title, videos in self.checked().items() for f in videos}
        scroll = self.tree.verticalScrollBar().value()
        self.tree.clear()
        self.shown = {title: {f[0].video: f for f in videos} for title, videos in works.items()}
        problem = self.by_problem()
        for title, videos in works.items():
            kinds: dict[str, int] = {}
            for found in videos:
                for f in found:
                    kinds[f.kind] = kinds.get(f.kind, 0) + 1
            text = " · ".join(f"{kinds[k]} {SHORT[k]}" for k in SHORT if k in kinds)
            if problem:
                names = list(dict.fromkeys(self._name(f[0].video) for f in videos))
                text = ", ".join(names[:4]) + (tr(" e mais {0}", len(names) - 4) if len(names) > 4 else "")
            g = QTreeWidgetItem(self.tree, [f"{title} ({len(videos)})", text])
            font = g.font(0)
            font.setBold(True)
            g.setFont(0, font)
            g.setToolTip(1, text)
            g.setData(0, Qt.UserRole + 1, title)
            g.setFlags(g.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            for found in videos:
                v = found[0].video
                it = QTreeWidgetItem(g, [v.name, f"{self._name(v)} — {found[0].reason}" if problem else
                                         " · ".join(SHORT[k] for k in SHORT if any(f.kind == k for f in found))])
                it.setData(0, Qt.UserRole, v)
                it.setToolTip(0, str(v))
                it.setToolTip(1, "\n".join(f"{SHORT[f.kind]}: {f.reason}" for f in found))
                if found[0].kind != "erro":
                    it.setCheckState(0, Qt.Checked if (title, v) in chosen else Qt.Unchecked)
            g.setExpanded(was_open.get(title, not problem and len(works) <= 2))
        right = [v for v, f in self.results.items() if f[0].kind == "ok"]
        if right:
            g = QTreeWidgetItem(self.tree, [tr("Tudo certo ({0})", len(right)), ""])
            for v in sorted(right):
                QTreeWidgetItem(g, [v.name, self.results[v][0].reason]).setData(0, Qt.UserRole, v)
            g.setExpanded(was_open.get(None, False))
        self.tree.verticalScrollBar().setValue(scroll)
        self.tree.blockSignals(blocked)

    @staticmethod
    def _name(video: Path) -> str:
        return identify(video, episode_key(video)).title

    def checked(self) -> dict[str, list[list[Found]]]:
        out = {}
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            title = g.data(0, Qt.UserRole + 1)
            if title is not None:
                chosen = [self.shown[title][g.child(j).data(0, Qt.UserRole)] for j in range(g.childCount())
                          if g.child(j).flags() & Qt.ItemIsUserCheckable and g.child(j).checkState(0) == Qt.Checked]
                if chosen:
                    out[title] = chosen
        return out

    def _refresh(self, *_):
        n = len({f[0].video for videos in self.checked().values() for f in videos}) if self.scan is None else 0
        self.open_btn.setEnabled(n > 0)
        self.open_btn.setText(tr("Corrigir os marcados") + (f" ({n})" if n else ""))
        self.go.setEnabled(self.scan is None and (self.straight or any(cb.isChecked() for cb in self.shelves.values())))

    # ---------------------------------------------------------------- abrir para corrigir

    def _open_checked(self):
        chosen = self.checked()
        if self.by_problem():                 # uma aba para tudo; quem está em dois problemas entra uma vez, com os dois
            merged: dict[Path, list[Found]] = {}
            for videos in chosen.values():
                for found in videos:
                    merged.setdefault(found[0].video, []).extend(found)
            chosen = {" + ".join(chosen): list(merged.values())} if merged else {}
        self._open(chosen)

    def _open(self, works: dict[str, list[list[Found]]]):
        for title, videos in works.items():
            self.fix.emit(title, [f for f in videos if f[0].kind != "erro"])
        self.opened.emit()

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        video = item.data(0, Qt.UserRole) if item is not None else None
        if video is not None:
            m = QMenu(self)
            m.addAction(QIcon.fromTheme("document-open-folder"), tr("Abrir a pasta do vídeo"),
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(video.parent))))
            m.exec(self.tree.viewport().mapToGlobal(pos))

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)

    def reject(self):
        self.stop()
        super().reject()
