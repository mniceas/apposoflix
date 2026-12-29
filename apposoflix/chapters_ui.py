"""Janela para editar os capítulos de um vídeo."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout

from .i18n import tr
from . import dialogos, tema
from .chapters import Mark, clock, portuguese, seconds


class ChaptersDialog(QDialog):
    """marks: como estão; original: os do arquivo; others: quantos outros vídeos da aba têm capítulos; look(segundos): abre um trecho."""

    def __init__(self, parent, name: str, marks: list[Mark], original: list[Mark], duration: float, others: int, look):
        super().__init__(parent)
        tema.links(self)
        self.original, self.duration, self.look = list(original), duration, look
        self.translated = False               # usou “Nomes em português”: vale para os outros vídeos também
        self.names: dict[str, str] = {}       # nome de antes → nome novo
        self.setWindowTitle(tr("ApposoFlix — Capítulos"))
        lay = QVBoxLayout(self)
        dialogos.header(lay, "view-list-details", tr("Capítulos"), tr("{0}\nClique duas vezes num tempo ou num nome para mudar.", name))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("Começa em"), tr("Nome")])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 130)
        self.table.itemChanged.connect(self._check)
        self.table.itemSelectionChanged.connect(self._refresh)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()

        def button(icon, text, tip, slot):
            b = QPushButton(QIcon.fromTheme(icon), text)
            b.setToolTip(tip)
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            row.addWidget(b)
            return b
        self.add = button("list-add", tr("Adicionar"), tr("Um capítulo depois do selecionado"), self._add)
        self.drop = button("list-remove", tr("Tirar"), tr("Tira os selecionados"), self._drop)
        self.peek = button("media-playback-start", tr("Ver este ponto"), tr("Abre no seu player um trecho a partir dele"), self._peek)
        row.addStretch(1)
        self.pt = button("preferences-desktop-locale", tr("Nomes em português"),
                         tr("Intro → Abertura, Credits → Créditos, Part 01 → Parte 1… Os sem nome viram Capítulo 1, 2, 3.\n"
                         "Se o seu player pula a abertura sozinho, ele pode depender dos nomes em inglês."), self._portuguese)
        self.back = button("edit-undo", tr("Como no arquivo"), tr("Desfaz tudo o que foi mudado aqui"), lambda: self._fill(self.original))
        lay.addLayout(row)
        self.all = QCheckBox(tr("Trocar os mesmos nomes nos outros vídeos desta aba") if others != 1 else tr("Trocar os mesmos nomes no outro vídeo desta aba"))
        self.all.setToolTip(tr("Só os nomes: os tempos dos outros vídeos não mudam"))
        self.all.setVisible(others > 0)
        lay.addWidget(self.all)
        self.note = QLabel()
        self.note.setWordWrap(True)
        tema.style(self.note, lambda: f"color: {tema.css('negative')};")
        lay.addWidget(self.note)
        self.box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.box.accepted.connect(self.accept)
        self.box.rejected.connect(self.reject)
        lay.addWidget(self.box)
        self._fill(marks)
        dialogos.fit(self, 720, 560)

    def _row(self, r: int, at: float, name: str, before: str | None):
        self.table.insertRow(r)
        for c, text in enumerate((clock(at), name)):
            it = QTableWidgetItem(text)
            it.setData(Qt.UserRole, (at, clock(at)) if c == 0 else before)
            self.table.setItem(r, c, it)

    def _fill(self, marks: list[Mark]):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.translated = False
        for r, (at, name) in enumerate(marks):
            self._row(r, at, name, name)
        self.table.blockSignals(False)
        self._check()

    def _time(self, r: int) -> float | None:
        it = self.table.item(r, 0)
        at, shown = it.data(Qt.UserRole)
        return at if it.text() == shown else seconds(it.text())      # sem mexer, vale o tempo exato do arquivo

    def marks(self) -> list[Mark]:
        return sorted(((self._time(r) or 0.0), " ".join(self.table.item(r, 1).text().split())) for r in range(self.table.rowCount()))

    def changes(self) -> dict[str, str]:
        """Nomes trocados: antes → agora (para os outros vídeos)."""
        out = {}
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 1)
            before, now = it.data(Qt.UserRole), " ".join(it.text().split())
            if before and now and now != before:
                out[before] = now
        return out

    def _problem(self) -> str:
        seen = set()
        for r in range(self.table.rowCount()):
            at, text = self._time(r), self.table.item(r, 0).text()
            if at is None:
                return tr("“{0}” não é um tempo. Use horas:minutos:segundos, como 0:22:18.", text)
            if self.duration and at >= self.duration:
                return tr("{0} passa do fim do vídeo ({1}).", text, clock(int(self.duration)))
            if round(at * 1000) in seen:
                return tr("Há dois capítulos em {0}.", text)
            seen.add(round(at * 1000))
        return ""

    def _check(self, *_):
        text = self._problem()
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.box.button(QDialogButtonBox.Ok).setEnabled(not text)
        self._refresh()

    def _rows(self) -> list[int]:
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _refresh(self):
        rows = self._rows()
        self.drop.setEnabled(bool(rows))
        self.peek.setEnabled(len(rows) == 1 and self._time(rows[0]) is not None)
        self.pt.setEnabled(self.table.rowCount() > 0)

    def _add(self):
        rows = self._rows()
        r = rows[-1] if rows else self.table.rowCount() - 1
        here = (self._time(r) or 0.0) if r >= 0 else 0.0
        after = self._time(r + 1) if 0 <= r < self.table.rowCount() - 1 else None
        end = after or self.duration or here + 120
        at = 0.0 if r < 0 else float(round((here + end) / 2))        # no meio do espaço livre: a pessoa acerta o tempo
        if r >= 0 and not here < at < end:
            at = (here + end) / 2
        self.table.blockSignals(True)
        self._row(r + 1, at, "", None)
        self.table.blockSignals(False)
        self._check()
        self.table.selectRow(r + 1)
        self.table.editItem(self.table.item(r + 1, 0))

    def _drop(self):
        for r in reversed(self._rows()):
            self.table.removeRow(r)
        self._check()

    def _peek(self):
        self.look(self._time(self._rows()[0]))

    def _portuguese(self):
        self.translated = True
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 1)
            it.setText(portuguese(it.text()) if it.text().strip() else tr("Capítulo {0}", r + 1))
