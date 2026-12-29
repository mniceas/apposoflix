"""Janela do histórico: o que já foi processado e desfazer (history.py)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from .i18n import tr
from . import config, dialogos, history, tema
from .dialogos import MessageBox as QMessageBox
from .probe import ProbeError, probe
from .settings_ui import Check

SHOWN = 8                 # linhas de cada parte da explicação


def _many(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


def _when(text: str) -> str:
    try:
        d = datetime.fromisoformat(text)
    except ValueError:
        return text
    day = {0: tr("Hoje"), 1: tr("Ontem")}.get((datetime.now().date() - d.date()).days, f"{d:%d/%m/%Y}")
    return f"{day}, {d:%H:%M}"


def what_happened(entry: dict) -> str:
    kinds = {(s["kind"], s.get("role")) for s in entry["steps"]}
    if any(k == "tags" for k, _ in kinds):
        return tr("etiquetas no próprio arquivo")
    return tr("arquivo novo") + (tr(", original na lixeira") if ("trashed", "original") in kinds else "")


class HistoryDialog(QDialog):
    undone = Signal(list)        # [(registro, MediaInfo do original relido ou None)]

    def __init__(self, parent, settings: QSettings, select: list[str] = (), busy=lambda: False):
        super().__init__(parent)
        tema.links(self)
        self.folder = history.store_path(settings)
        self.busy = busy
        self.running: Check | None = None
        self.setWindowTitle(tr("ApposoFlix — Histórico"))
        lay = QVBoxLayout(self)
        dialogos.header(lay, "view-history", tr("Histórico"),
                        tr("O que o ApposoFlix já processou. Desfazer devolve o vídeo original e manda o arquivo novo para a lixeira."))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Vídeo"), tr("Arquivo gerado"), tr("O que foi feito")])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.header().setStretchLastSection(False)
        for c, mode in enumerate((QHeaderView.Stretch, QHeaderView.Stretch, QHeaderView.ResizeToContents)):
            self.tree.header().setSectionResizeMode(c, mode)
        self.tree.itemSelectionChanged.connect(self._explain)
        lay.addWidget(self.tree, 1)
        self.note = QLabel()
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.clear = QPushButton(QIcon.fromTheme("edit-clear-history"), tr("Limpar o histórico"))
        self.clear.setToolTip(tr("Esquece a lista; nenhum vídeo é tocado. O que sair daqui não dá mais para desfazer pelo app."))
        self.clear.clicked.connect(self._clear)
        self.place = QPushButton(QIcon.fromTheme("document-open-folder"), tr("Abrir a pasta"))
        self.place.clicked.connect(self._open_folder)
        self.go = QPushButton(QIcon.fromTheme("edit-undo"), tr("Desfazer"))
        self.go.clicked.connect(self._undo)
        close = QPushButton(tr("Fechar"))
        close.clicked.connect(self.reject)
        for b in (self.clear, self.place, self.go, close):
            b.setAutoDefault(False)
        row.addWidget(self.clear)
        row.addStretch(1)
        for b in (self.place, self.go, close):
            row.addWidget(b)
        lay.addLayout(row)
        self._fill(set(select))
        dialogos.fit(self, 900, 600)

    def _fill(self, select: set[str] = frozenset()):
        self.tree.clear()
        self.entries = history.load(self.folder)
        batches: dict[str, QTreeWidgetItem] = {}
        first = None
        for e in self.entries:
            top = batches.get(e["batch"])
            if top is None:
                top = batches[e["batch"]] = QTreeWidgetItem(self.tree)
                top.setExpanded(len(batches) <= 3)
            item = QTreeWidgetItem(top, [Path(e["source"]).name, Path(e["output"]).name,
                                         tr("desfeito") if e["undone"] else what_happened(e)])
            item.setData(0, Qt.UserRole, e)
            item.setToolTip(0, e["source"])
            item.setToolTip(1, e["output"])
            if e["undone"]:
                for c in range(3):
                    item.setForeground(c, self.palette().placeholderText())
            if e["id"] in select:
                top.setExpanded(True)
                item.setSelected(True)
                first = first or item
        for when, top in batches.items():
            top.setText(0, f"{_when(when)} — {_many(top.childCount(), tr('vídeo'), tr('vídeos'))}")
            top.setFirstColumnSpanned(True)
        if first is not None:
            self.tree.scrollToItem(first)
        self.clear.setEnabled(bool(self.entries))
        self._explain()

    def chosen(self) -> list[dict]:
        """Os vídeos selecionados que ainda não foram desfeitos, do mais novo para o mais antigo (a ordem de desfazer)."""
        ids = set()
        for item in self.tree.selectedItems():
            for x in [item] + [item.child(i) for i in range(item.childCount())]:
                e = x.data(0, Qt.UserRole)
                if e:
                    ids.add(e["id"])
        return [e for e in self.entries if e["id"] in ids and not e["undone"]]

    def _explain(self):
        """Embaixo da lista: o que desfazer faria com os selecionados, ou por que não dá."""
        self.able, will, lost, no = [], [], [], []
        chosen = self.chosen()
        newer: set[str] = set()         # o mesmo arquivo mudado duas vezes: desfeita a mais nova, a antiga pode voltar a valer
        for e in chosen:
            try:
                a, b = history.check(e)
            except history.Blocked as why:
                if e["output"] in newer:
                    self.able.append(e)
                else:
                    no.append(f"{Path(e['source']).name}: {why}.")
                continue
            self.able.append(e)
            newer.add(e["source"])
            will += a
            lost += b
        lines = []
        for title, part in ((tr("Desfazer:"), will), (tr("Não volta:"), lost), (tr("Não dá para desfazer:"), no)):
            if part:
                lines += [title] + [f"  • {x}" for x in part[:SHOWN]] + ([tr("  … e mais {0}", len(part) - SHOWN)] if len(part) > SHOWN else [])
        self.summary = "\n".join(lines)
        if not self.entries:
            text = tr("Nada aqui ainda: entram os vídeos processados a partir da versão 0.6.13.")
        elif not self.tree.selectedItems():
            text = tr("Escolha um vídeo, ou a linha da data para todos daquela vez.")
        elif not chosen:
            text = tr("Já foi desfeito.")
        else:
            text = self.summary
        blocked = self.busy()
        if self.able and blocked:
            text += tr("\nEspere terminar o que está sendo processado para desfazer.")
        self.note.setText(text)
        self.go.setText(tr("Desfazer") if len(self.able) < 2 else tr("Desfazer {0} vídeos", len(self.able)))
        self.go.setEnabled(bool(self.able) and not blocked and self.running is None)
        self.place.setEnabled(bool(self.tree.selectedItems()))

    def _open_folder(self):
        for item in self.tree.selectedItems()[:1]:
            e = item.data(0, Qt.UserRole) or item.child(0).data(0, Qt.UserRole)
            folder = Path(e["source"] if e["undone"] else e["output"]).parent
            if folder.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            else:
                self.note.setText(tr("A pasta não existe mais (ou o disco não está ligado)."))

    def _clear(self):
        if QMessageBox.question(self, "ApposoFlix", tr("Esquecer o histórico?\n\nNenhum vídeo é tocado, mas o que já foi processado "
                                "não dará mais para desfazer pelo app.")) == QMessageBox.Yes:
            history.forget(self.folder)
            self._fill()

    def _undo(self):
        self._explain()                       # o disco pode ter mudado desde que a pessoa escolheu
        jobs = list(self.able)
        if not jobs or not self.go.isEnabled():
            return
        box = QMessageBox(QMessageBox.Question, "ApposoFlix", tr("Desfazer este vídeo?") if len(jobs) == 1 else tr("Desfazer {0} vídeos?", len(jobs)), parent=self)
        box.setInformativeText(self.summary)
        yes = box.addButton(tr("Desfazer"), QMessageBox.AcceptRole)
        box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return
        folder, recovery = self.folder, config.cache_dir() / "etiquetas"

        def work():
            done, bad = [], []
            for e in jobs:
                try:
                    history.undo(folder, e, recovery)
                except Exception as why:  # noqa: BLE001 — um vídeo com problema não impede os outros
                    bad.append(f"{Path(e['source']).name}: {why}")
                    continue
                info = None
                if any(s["kind"] == "tags" for s in e["steps"]):
                    try:
                        info = probe(e["source"])
                    except ProbeError:
                        pass
                done.append((e, info))
            return done, bad
        self.running = Check(work)
        self.running.result.connect(self._finished)
        self.tree.setEnabled(False)
        self.clear.setEnabled(False)
        self.go.setEnabled(False)
        self.note.setText(tr("Desfazendo…"))
        self.running.start()

    def _finished(self, result):
        self.running = None
        self.tree.setEnabled(True)
        done, bad = result if isinstance(result, tuple) else ([], [str(result)])
        self._fill({e["id"] for e, _ in done})
        text = (tr("Desfeito: {0} ao que era.", _many(len(done), tr('vídeo voltou'), tr('vídeos voltaram'))) if done else "")
        if bad:
            text += ("\n" if text else "") + tr("Não deu:\n") + "\n".join(f"  • {x}" for x in bad[:SHOWN])
        self.note.setText(text)
        self.undone.emit(done)

    def reject(self):
        if self.running is None:              # no meio, espera terminar
            super().reject()
