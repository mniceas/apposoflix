"""Janela do editor de falas (subedit.py): texto e tempo de cada fala, com a imagem e o som do vídeo naquele ponto."""
from __future__ import annotations

import html
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QTableView, QVBoxLayout, QWidget)

from .i18n import decimal, tr
from . import dialogos, subedit, tema
from .cartao import Splitter
from .chapters import seconds
from .dialogos import MessageBox as QMessageBox
from .preview import WAVE_STEP, frame_at, wave_near
from .settings_ui import Check
from .subedit import Document, Line

AROUND = 2.0                # segundos à mostra na onda, antes e depois da fala
UNDO = 200


def clock(t: float) -> str:
    ms = max(0, round(t * 1000))
    return f"{ms // 3_600_000}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def many(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


class LinesModel(QAbstractTableModel):
    HEAD = (tr("Nº"), tr("Começa"), tr("Termina"), tr("Fala"), tr("Conferir"))

    def __init__(self, lines: list[Line]):
        super().__init__()
        self.lines, self.bad = lines, subedit.problems(lines)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.lines)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEAD)

    def headerData(self, n, way, role=Qt.DisplayRole):
        return self.HEAD[n] if way == Qt.Horizontal and role == Qt.DisplayRole else None

    def data(self, i, role=Qt.DisplayRole):
        x, c = self.lines[i.row()], i.column()
        if role == Qt.DisplayRole:
            return (str(i.row() + 1), clock(x.start), clock(x.end), x.plain.replace("\n", " / "), self.bad.get(i.row(), ""))[c]
        if role == Qt.ToolTipRole:
            return self.bad.get(i.row()) if c == 4 else x.plain if c == 3 else None
        if role == Qt.DecorationRole and c == 4 and i.row() in self.bad:
            return QIcon.fromTheme("dialog-warning")
        if role == Qt.TextAlignmentRole and c < 3:
            return int(Qt.AlignRight | Qt.AlignVCenter) if c == 0 else int(Qt.AlignCenter)
        return None

    def put(self, lines: list[Line]):
        """Troca as falas. Com a mesma quantidade, a seleção e a rolagem ficam."""
        same = len(lines) == len(self.lines)
        if not same:
            self.beginResetModel()
        self.lines, self.bad = lines, subedit.problems(lines)
        if not same:
            self.endResetModel()
        elif lines:
            self.dataChanged.emit(self.index(0, 0), self.index(len(lines) - 1, len(self.HEAD) - 1))


class Screen(QLabel):
    """O quadro do vídeo no começo da fala, com a fala escrita por cima."""

    def __init__(self):
        super().__init__()
        self.picture, self.words = QPixmap(), ""
        self.setMinimumSize(240, 135)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def show_line(self, words: str):
        self.words = words
        self.update()

    def show_picture(self, data: bytes):
        self.picture = QPixmap()
        self.picture.loadFromData(data)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), Qt.black)
        box = QRectF(self.rect())
        if not self.picture.isNull():
            size = self.picture.size().scaled(self.size(), Qt.KeepAspectRatio)
            box = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height())
            p.drawPixmap(box.toRect(), self.picture)
        f = self.font()
        f.setPixelSize(max(11, int(box.height() * 0.075)))
        f.setBold(True)
        p.setFont(f)
        box.adjust(8, 8, -8, -box.height() * 0.05)
        for dx, dy, color in ((-1, 0, Qt.black), (1, 0, Qt.black), (0, -1, Qt.black), (0, 1, Qt.black), (0, 0, Qt.white)):
            p.setPen(color)
            p.drawText(box.translated(dx, dy), int(Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap), self.words)


class Wave(QWidget):
    """A onda do som em volta da fala. Arrastar uma borda muda o começo ou o fim."""
    moved = Signal(float, float)          # enquanto arrasta
    dropped = Signal(float, float)        # soltou

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(64)
        self.setMouseTracking(True)
        self.setToolTip(tr("O som em volta da fala. Arraste as bordas para mudar quando ela aparece e some."))
        self.near: list[tuple[float, float]] = []
        self.start = self.end = self.at = 0.0
        self.span, self.sound, self.drag = 1.0, [], ""

    def show_line(self, start: float, end: float, near: list[tuple[float, float]], window: tuple[float, float]):
        if (self.at, self.span) != (window[0], window[1] - window[0]):
            self.at, self.span, self.sound = window[0], max(window[1] - window[0], 0.1), []
        self.start, self.end, self.near = start, end, near
        self.update()

    def show_sound(self, sound: list[float]):
        top = max(sound, default=0)
        self.sound = [v / top for v in sound] if top > 0.002 else []
        self.update()

    def _x(self, t: float) -> float:
        return (t - self.at) / self.span * self.width()

    def paintEvent(self, _event):
        p, pal = QPainter(self), self.palette()
        p.fillRect(self.rect(), pal.color(QPalette.Base))
        soft, strong = QColor(pal.color(QPalette.Highlight)), pal.color(QPalette.Highlight)
        soft.setAlpha(70)
        gray = QColor(pal.color(QPalette.Text))
        gray.setAlpha(28)
        for a, b in self.near:
            p.fillRect(QRectF(self._x(a), 0, self._x(b) - self._x(a), self.height()), gray)
        p.fillRect(QRectF(self._x(self.start), 0, self._x(self.end) - self._x(self.start), self.height()), soft)
        p.setPen(pal.color(QPalette.Text))
        h, w = self.height() / 2, self.width()
        for x in range(w if self.sound else 0):
            a = int(x / w * self.span / WAVE_STEP)
            b = max(a + 1, int((x + 1) / w * self.span / WAVE_STEP))
            v = max(self.sound[a:b], default=0)
            p.drawLine(QPointF(x, h - v * h * 0.9), QPointF(x, h + v * h * 0.9))
        for t in (self.start, self.end):
            p.fillRect(QRectF(self._x(t) - 1.5, 0, 3, self.height()), strong)

    def _edge(self, x: float) -> str:
        a, b = abs(x - self._x(self.start)), abs(x - self._x(self.end))
        return "" if min(a, b) > 8 else "start" if a < b else "end"

    def mousePressEvent(self, e):
        self.drag = self._edge(e.position().x()) if e.button() == Qt.LeftButton and self.isEnabled() else ""

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if not self.drag:
            self.setCursor(Qt.SizeHorCursor if self._edge(x) else Qt.ArrowCursor)
            return
        t = round(max(0.0, self.at + min(max(x / max(self.width(), 1), 0), 1) * self.span), 2)
        if self.drag == "start":
            self.start = min(t, self.end - 0.1)
        else:
            self.end = max(t, self.start + 0.1)
        self.update()
        self.moved.emit(self.start, self.end)

    def mouseReleaseEvent(self, _e):
        if self.drag:
            self.drag = ""
            self.dropped.emit(self.start, self.end)


class ShiftDialog(QDialog):
    """Quanto e quais falas mudar de lugar."""

    def __init__(self, parent, picked: int, first: int, total: int):
        super().__init__(parent)
        self.setWindowTitle(tr("ApposoFlix — Mudar o tempo"))
        lay = QVBoxLayout(self)
        dialogos.header(lay, "chronometer", tr("Mudar o tempo"), tr("Valor positivo: as falas aparecem depois. Negativo: antes."))
        self.by = QDoubleSpinBox()
        self.by.setRange(-3600, 3600)
        self.by.setDecimals(2)
        self.by.setSingleStep(0.1)
        self.by.setSuffix(tr(" s"))
        lay.addWidget(self.by)
        self.which = QComboBox()
        self.which.addItem(tr("Só a selecionada") if picked == 1 else tr("Só as {0} selecionadas", picked), "picked")
        self.which.addItem(tr("Da fala {0} em diante", first), "after")
        self.which.addItem(tr("Todas as {0} falas", total), "all")
        self.which.setCurrentIndex(0 if picked > 1 else 1)
        lay.addWidget(self.which)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)


class LinesEditor(QDialog):
    """doc: a legenda já no tempo do vídeo. save(doc): grava a cópia e a põe nas faixas (exceção = não deu).
    others: [(nome, função que lê as falas)] para comparar. look(segundos): abre o trecho no player com estas falas."""

    def __init__(self, parent, name: str, doc: Document, info, audio, save: Callable, others=(), look: Callable | None = None):
        super().__init__(parent)
        tema.links(self)
        self.setWindowTitle(tr("ApposoFlix — Falas de {0}", name))
        self.doc, self.info, self.audio, self.save_to, self.others, self.look = doc, info, audio, save, list(others), look
        self.model = LinesModel(doc.lines)
        self.saved = doc.lines                   # a lista como está no arquivo (as listas nunca mudam por dentro)
        self.past: list[tuple] = []
        self.future: list[tuple] = []
        self.typing = -1                         # fala em que a pessoa está escrevendo: as letras viram um passo só
        self.reference: list[Line] = []
        self.looking: Check | None = None
        self.reading: Check | None = None
        self.shown = None                        # o ponto da imagem e do som na tela
        self.loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.addLayout(self._tools())
        lay.addWidget(self._find_bar())
        split = Splitter(Qt.Vertical)
        split.addWidget(self._table())
        split.addWidget(self._detail())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        foot = QHBoxLayout()
        self.note = QLabel()
        self.note.setTextFormat(Qt.PlainText)
        foot.addWidget(self.note, 1)
        self.box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        self.box.button(QDialogButtonBox.Save).setText(tr("Salvar"))
        self.box.button(QDialogButtonBox.Save).setToolTip(tr("Grava numa cópia (Ctrl+S). O arquivo original não muda."))
        self.box.button(QDialogButtonBox.Save).clicked.connect(self.save)
        self.box.button(QDialogButtonBox.Close).setText(tr("Fechar"))
        self.box.rejected.connect(self.reject)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        foot.addWidget(self.box)
        lay.addLayout(foot)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(180)               # passando depressa pela lista, só lê o vídeo onde parar
        self.wait.timeout.connect(self._look_there)
        for keys, fn in ((QKeySequence.Save, self.save), (QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence.Find, self.find),
                         ("F3", self.find_next), ("Ctrl+Down", lambda: self.step(1)), ("Ctrl+Up", lambda: self.step(-1)), ("F8", self.next_problem)):
            QShortcut(QKeySequence(keys), self, fn)
        self.select(0)
        self._refresh()
        self.table.setFocus()
        dialogos.fit(self, 1120, 760)

    # ---------------------------------------------------------------- montagem

    def _button(self, icon: str, text: str, tip: str, slot, lay=None) -> QPushButton:
        b = QPushButton(QIcon.fromTheme(icon), text)
        b.setToolTip(tip)
        b.clicked.connect(lambda _=False: slot())
        if lay is not None:
            lay.addWidget(b)
        return b

    def _tools(self):
        row = QHBoxLayout()
        self.undo_btn = self._button("edit-undo", "", tr("Desfazer (Ctrl+Z)"), self.undo, row)
        self.redo_btn = self._button("edit-redo", "", tr("Refazer (Ctrl+Shift+Z)"), self.redo, row)
        self.add_btn = self._button("list-add", tr("Adicionar"), tr("Uma fala vazia depois da selecionada"), self.add, row)
        self.split_btn = self._button("split", tr("Dividir"), tr("Em duas, onde está o cursor no texto (sem cursor no meio, na quebra de linha)"), self.split, row)
        self.join_btn = self._button("merge", tr("Juntar"), tr("As selecionadas numa só; com uma só, junta com a seguinte"), self.join, row)
        self.drop_btn = self._button("list-remove", tr("Apagar"), tr("Apaga as selecionadas (Del)"), self.drop, row)
        self.shift_btn = self._button("chronometer", tr("Mudar o tempo…"), tr("Adianta ou atrasa várias falas de uma vez"), self.shift, row)
        row.addStretch(1)
        self.find_btn = self._button("edit-find-replace", tr("Localizar"), tr("Localizar e substituir (Ctrl+F)"), self.find, row)
        self.bad_btn = self._button("dialog-warning", "", tr("Vai para a próxima fala que vale conferir (F8)"), self.next_problem, row)
        return row

    def _find_bar(self):
        self.bar = QFrame()
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        self.what, self.new = QLineEdit(), QLineEdit()
        self.what.setPlaceholderText(tr("Localizar"))
        self.new.setPlaceholderText(tr("Trocar por"))
        self.what.returnPressed.connect(self.find_next)
        self.case, self.word = QCheckBox(tr("Maiúsculas")), QCheckBox(tr("Palavra inteira"))
        self.case.setToolTip(tr("Diferenciar maiúsculas de minúsculas"))
        for w in (self.what, self.new):
            row.addWidget(w, 1)
        row.addWidget(self.case)
        row.addWidget(self.word)
        self._button("go-down", tr("Próxima"), tr("Próxima fala com esse texto (F3)"), self.find_next, row)
        self._button("edit-find-replace", tr("Trocar nesta"), tr("Troca na fala selecionada e vai para a próxima"), self.replace_here, row)
        self._button("edit-select-all", tr("Trocar todas"), tr("Troca em todas as falas (dá para desfazer)"), self.replace_all, row)
        self._button("window-close", "", tr("Fechar (Esc)"), self.bar.hide, row)
        self.bar.hide()
        return self.bar

    def _table(self):
        t = self.table = QTableView()
        t.setModel(self.model)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setWordWrap(False)
        t.verticalHeader().hide()
        t.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        t.verticalHeader().setDefaultSectionSize(t.fontMetrics().height() + 8)
        head = t.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Interactive)
        head.setSectionResizeMode(3, QHeaderView.Stretch)
        digits = t.fontMetrics().horizontalAdvance("0:00:00,000") + 20
        for c, w in ((0, 52), (1, digits), (2, digits), (4, 250)):
            t.setColumnWidth(c, w)
        t.setMinimumHeight(110)
        t.selectionModel().selectionChanged.connect(self._picked)
        t.doubleClicked.connect(self._write)
        QShortcut(QKeySequence.Delete, t, self.drop, context=Qt.WidgetShortcut)
        return t

    def _detail(self):
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 8, 0, 0)
        self.screen_box, self.wave = Screen(), Wave()
        self.wave.moved.connect(self._wave_moving)
        self.wave.dropped.connect(self._wave_moved)
        self.screen_box.setVisible(bool(self.info.videos))
        self.wave.setVisible(self.audio is not None)
        grid.addWidget(self.screen_box, 0, 0, 2, 1)
        right = QVBoxLayout()
        times = QHBoxLayout()
        self.begin, self.finish = QLineEdit(), QLineEdit()
        for label, edit, tip in ((tr("Começa"), self.begin, tr("Quando a fala aparece: horas:minutos:segundos")),
                                 (tr("Termina"), self.finish, tr("Quando a fala some"))):
            edit.setFixedWidth(edit.fontMetrics().horizontalAdvance("0:00:00,000") + 26)
            edit.setToolTip(tip)
            edit.editingFinished.connect(self._timed)
            times.addWidget(QLabel(label))
            times.addWidget(edit)
        self.speed = QLabel()
        times.addWidget(self.speed, 1)
        self.play = self._button("media-playback-start", tr("Ver no player"), tr("Abre no seu player um trecho a partir daqui, com as falas como estão agora"),
                                 self._play, times)
        self.play.setVisible(self.look is not None)
        right.addLayout(times)
        self.edit = QPlainTextEdit()
        self.edit.setTabChangesFocus(True)
        self.edit.setMinimumHeight(56)
        self.edit.setToolTip(tr("Marcas como <i>…</i> e {\\an8} valem na legenda e não aparecem na tela.\nCtrl+↓ e Ctrl+↑ passam para a fala seguinte ou a anterior."))
        self.edit.textChanged.connect(self._typed)
        right.addWidget(self.edit, 1)
        self.compare = QComboBox()
        self.compare.addItem(tr("Comparar com outra legenda…"), None)
        for n, (label, _) in enumerate(self.others):
            self.compare.addItem(label, n)
        self.compare.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.compare.setMinimumContentsLength(18)
        self.compare.currentIndexChanged.connect(self._compare)
        self.compare.setVisible(bool(self.others))
        self.beside = QLabel()
        self.beside.setWordWrap(True)
        self.beside.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.beside.hide()
        right.addWidget(self.compare)
        right.addWidget(self.beside)
        grid.addLayout(right, 0, 1)
        grid.addWidget(self.wave, 1, 1)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 3)
        return w

    # ---------------------------------------------------------------- seleção

    @property
    def lines(self) -> list[Line]:
        return self.model.lines

    def rows(self) -> list[int]:
        return sorted(i.row() for i in self.table.selectionModel().selectedRows())

    def row(self) -> int:
        """A fala em edição: a única selecionada, ou −1."""
        rows = self.rows()
        return rows[0] if len(rows) == 1 else -1

    def select(self, *rows: int):
        rows = [r for r in rows if 0 <= r < len(self.lines)]
        if not rows:
            self._picked()
            return
        pick = QItemSelection()
        for r in rows:
            pick.select(self.model.index(r, 0), self.model.index(r, self.model.columnCount() - 1))
        self.table.selectionModel().setCurrentIndex(self.model.index(rows[0], 0), QItemSelectionModel.NoUpdate)
        self.table.selectionModel().select(pick, QItemSelectionModel.ClearAndSelect)
        self.table.scrollTo(self.model.index(rows[0], 0))

    def step(self, by: int):
        rows = self.rows()
        if self.lines:
            self.select(min(max((rows[0] if by < 0 else rows[-1]) + by, 0), len(self.lines) - 1) if rows else 0)

    def _picked(self, *_):
        self.typing = -1
        self._show_line()
        self._buttons()

    def _show_line(self, keep_text: bool = False):
        r = self.row()
        x = self.lines[r] if r >= 0 else None
        self.loading = True
        for w in (self.edit, self.begin, self.finish, self.wave, self.play):
            w.setEnabled(x is not None)
        self.begin.setText(clock(x.start) if x else "")
        self.finish.setText(clock(x.end) if x else "")
        if not keep_text and self.edit.toPlainText() != (x.text if x else ""):
            self.edit.setPlainText(x.text if x else "")
        self.loading = False
        self.screen_box.show_line(x.plain if x else "")
        self.speed.setText(decimal(tr("{0:.1f} s · {1:.0f} letras/s", x.end - x.start, x.speed)) if x else "")
        self.speed.setToolTip(tr("Até uns 17 dá para ler com calma; acima de {0:.0f} é rápido demais.", subedit.FAST))
        if x:
            window = max(0.0, x.start - AROUND), x.end + AROUND
            if self.shown and self.shown[0] == r and self.shown[1] <= x.start - 0.3 and self.shown[2] >= x.end + 0.3 or self.shown and self.wave.drag:
                window = self.shown[1:3]                  # mexendo na mesma fala, a onda não corre debaixo do mouse
            near = [(o.start, o.end) for i, o in enumerate(self.lines) if i != r and o.end > window[0] and o.start < window[1]]
            self.wave.show_line(x.start, x.end, near, window)
            if self.shown != (r, *window):
                self.shown = (r, *window)
                self.wait.start()
        self._show_beside()

    # ---------------------------------------------------------------- imagem e som

    def _look_there(self):
        r = self.row()
        if r < 0 or self.looking is not None:
            return
        x, (_, a, b) = self.lines[r], self.shown
        want, info, audio = self.shown, self.info, self.audio
        pic = bool(info.videos)

        def look():
            return want, frame_at(info, x.start + 0.05) if pic else b"", wave_near(info, audio, a, b - a) if audio is not None else []
        self.looking = Check(look)
        self.looking.result.connect(self._looked)
        self.looking.start()

    def _looked(self, out):
        self.looking = None
        if isinstance(out, Exception):
            return
        want, picture, sound = out
        if want != self.shown:
            self.wait.start()                             # já passou para outra fala
            return
        self.screen_box.show_picture(picture)
        self.wave.show_sound(sound)

    def _play(self):
        r = self.row()
        if r >= 0 and self.look is not None:
            self.look(self.lines[r].start, self._current())

    # ---------------------------------------------------------------- mudar

    def _put(self, lines: list[Line], *select: int, typing: int = -1):
        """Toda mudança passa por aqui. typing: letras seguidas na mesma fala são um passo só do desfazer."""
        if lines == self.lines:
            return
        if typing < 0 or typing != self.typing:
            self.past = (self.past + [(self.lines, self.rows())])[-UNDO:]
        self.typing = typing
        self.future = []
        rows = list(select) or self.rows()
        moved = len(lines) != len(self.lines) or rows != self.rows()
        self.model.put(lines)
        if moved:
            keep = self.typing
            self.select(*rows)
            self.typing = keep
        self._show_line(keep_text=typing >= 0)
        self._refresh()

    def _travel(self, back: list, ahead: list):
        if not back:
            return
        ahead.append((self.lines, self.rows()))
        lines, rows = back.pop()
        self.model.put(lines)
        self.select(*rows)
        self.typing = -1
        self._show_line()
        self._refresh()

    def undo(self):
        self._travel(self.past, self.future)

    def redo(self):
        self._travel(self.future, self.past)

    def _typed(self):
        r = self.row()
        if self.loading or r < 0:
            return
        x = self.lines[r]
        self._put(self.lines[:r] + [replace(x, text=self.edit.toPlainText())] + self.lines[r + 1:], typing=r)

    def _retime(self, r: int, start: float, end: float):
        x = replace(self.lines[r], start=start, end=end)
        lines = self.lines[:r] + [x] + self.lines[r + 1:]
        if self.doc.kind != "ass":                        # no ASS a ordem do arquivo pode ter sentido (o que fica por cima)
            lines = subedit.ordered(lines)
        at = next(i for i, o in enumerate(lines) if o is x)
        self._put(lines, at)

    def _timed(self):
        r = self.row()
        if self.loading or r < 0:
            return
        x = self.lines[r]
        # sem mexer no campo, vale o tempo exato do arquivo
        a = x.start if self.begin.text() == clock(x.start) else seconds(self.begin.text())
        b = x.end if self.finish.text() == clock(x.end) else seconds(self.finish.text())
        if a is None or b is None or b <= a:
            self._say(tr("Tempo inválido: use horas:minutos:segundos, com o fim depois do começo."))
            self._show_line(keep_text=True)
        else:
            self._retime(r, a, b)

    def _wave_moving(self, a: float, b: float):
        self.begin.setText(clock(a))
        self.finish.setText(clock(b))

    def _wave_moved(self, a: float, b: float):
        if self.row() >= 0:
            self._retime(self.row(), a, b)

    def _write(self, *_):
        if self.row() >= 0:
            self.edit.setFocus()
            self.edit.selectAll()

    def add(self):
        rows = self.rows()
        lines, r = subedit.insert_after(self.lines, rows[-1] if rows else len(self.lines) - 1)
        self._put(lines, r)
        self.edit.setFocus()

    def split(self):
        r = self.row()
        if r < 0:
            return
        text, at = self.lines[r].text, self.edit.textCursor().position()
        if not text[:at].strip() or not text[at:].strip():
            at = text.find("\n")
        lines = subedit.split(self.lines, r, at) if at > 0 else self.lines
        if lines is self.lines:
            self._say(tr("Ponha o cursor no texto, no ponto em que a fala deve se dividir."))
        else:
            self._put(lines, r)

    def join(self):
        rows = self.rows()
        if len(rows) == 1 and rows[0] + 1 < len(self.lines):
            rows.append(rows[0] + 1)
        if len(rows) > 1 and rows[-1] - rows[0] != len(rows) - 1:
            self._say(tr("Só dá para juntar falas seguidas."))
        elif len(rows) > 1:
            self._put(subedit.join(self.lines, rows), rows[0])

    def drop(self):
        rows = set(self.rows())
        if rows:
            left = [x for i, x in enumerate(self.lines) if i not in rows]
            self._put(left, min(min(rows), len(left) - 1))

    def shift(self):
        rows = self.rows()
        if not rows:
            return
        d = ShiftDialog(self, len(rows), rows[0] + 1, len(self.lines))
        if d.exec() == QDialog.Accepted and d.by.value():
            which = {"picked": rows, "all": range(len(self.lines)),
                     "after": [i for i, x in enumerate(self.lines) if x.start >= self.lines[rows[0]].start]}[d.which.currentData()]
            moved = subedit.shift(self.lines, which, d.by.value())
            if self.doc.kind != "ass":
                picked = [moved[r] for r in rows]
                moved = subedit.ordered(moved)
                rows = [i for i, x in enumerate(moved) if any(x is p for p in picked)]
            self._put(moved, *rows)

    # ---------------------------------------------------------------- localizar e conferir

    def find(self):
        self.bar.show()
        self.what.setFocus()
        self.what.selectAll()

    def _pattern(self):
        return subedit.pattern(self.what.text(), self.case.isChecked(), self.word.isChecked()) if self.what.text() else None

    def _go_to(self, fits: Callable[[int], bool]) -> bool:
        rows, n = self.rows(), len(self.lines)
        at = rows[-1] if rows else -1
        for k in range(1, n + 1):
            r = (at + k) % n
            if fits(r):
                self.select(r)
                return True
        return False

    def find_next(self):
        rx = self._pattern()
        if rx is None:
            self.find()
        elif not self._go_to(lambda r: rx.search(self.lines[r].plain) is not None):
            self._say(tr("Nenhuma fala com “{0}”.", self.what.text()))

    def replace_here(self):
        rx, r = self._pattern(), self.row()
        if rx is None:
            return
        if r >= 0:
            text, n = subedit.swap(self.lines[r].text, rx, self.new.text())
            if n:
                self._put(self.lines[:r] + [replace(self.lines[r], text=text)] + self.lines[r + 1:])
        self.find_next()

    def replace_all(self):
        rx = self._pattern()
        if rx is not None:
            lines, n = subedit.replace_all(self.lines, rx, self.new.text())
            self._put(lines)
            self._say(f"{many(n, tr('troca feita'), tr('trocas feitas'))}." if n else tr("Nenhuma fala com “{0}”.", self.what.text()))

    def next_problem(self):
        self._go_to(lambda r: r in self.model.bad)

    def _compare(self, *_):
        n = self.compare.currentData()
        self.reference = []
        self._show_beside()
        if n is None or self.reading is not None:
            return
        read = self.others[n][1]
        self.beside.setText(tr("Lendo…"))
        self.beside.show()
        self.reading = Check(lambda: (n, read()))
        self.reading.result.connect(self._compared)
        self.reading.start()

    def _compared(self, out):
        self.reading = None
        if isinstance(out, Exception):
            self.beside.setText(tr("Não deu para ler essa legenda."))
        elif out[0] != self.compare.currentData():
            self._compare()                               # trocou enquanto lia
        else:
            self.reference = out[1]
            self._show_beside()

    def _show_beside(self):
        """As falas da outra legenda no mesmo momento."""
        r = self.row()
        if self.reference and r >= 0:
            x = self.lines[r]
            same = [o.plain for o in self.reference if min(o.end, x.end) - max(o.start, x.start) > min(0.3, (x.end - x.start) / 2) and o.plain]
            self.beside.setText("<i>" + (html.escape(" / ".join(same)).replace("\n", " ") or tr("(nada neste momento)")) + "</i>")
        self.beside.setVisible(self.compare.currentData() is not None and r >= 0 and bool(self.reference))

    # ---------------------------------------------------------------- estado, salvar e sair

    def _say(self, text: str):
        self.note.setText(text)

    def _refresh(self):
        bad = len(self.model.bad)
        self.note.setText(many(len(self.lines), tr("fala"), tr("falas")) + ("" if self.lines is self.saved or self.lines == self.saved else tr(" · mudanças não salvas")))
        self.bad_btn.setText(tr("Conferir ({0})", bad) if bad else tr("Nada a conferir"))
        self.bad_btn.setIcon(QIcon.fromTheme("dialog-warning" if bad else "dialog-ok-apply"))
        self.bad_btn.setEnabled(bool(bad))
        self._buttons()

    def _buttons(self):
        rows = self.rows()
        self.undo_btn.setEnabled(bool(self.past))
        self.redo_btn.setEnabled(bool(self.future))
        self.split_btn.setEnabled(len(rows) == 1)
        self.join_btn.setEnabled(len(rows) > 1 or len(rows) == 1 and rows[0] + 1 < len(self.lines))
        self.drop_btn.setEnabled(bool(rows))
        self.shift_btn.setEnabled(bool(rows))
        if hasattr(self, "box"):
            self.box.button(QDialogButtonBox.Save).setEnabled(self.changed() and bool(self.lines))

    def changed(self) -> bool:
        return self.lines != self.saved

    def _current(self) -> Document:
        return replace(self.doc, lines=self.lines)

    def save(self) -> bool:
        if not self.changed() or not self.lines:
            return True
        try:
            self.save_to(self._current())
        except OSError as e:
            QMessageBox.warning(self, tr("Não deu para salvar"), tr("{0}. As mudanças continuam aqui.", e.strerror or e))
            return False
        self.saved = self.lines
        self._refresh()
        self._say(tr("Salvo. A legenda editada já está nas faixas do vídeo."))
        return True

    def reject(self):
        if self.bar.isVisible() and self.bar.isAncestorOf(self.focusWidget() or self):
            self.bar.hide()                               # Esc na busca fecha só a busca
            self.table.setFocus()
            return
        if self.changed():
            box = QMessageBox(QMessageBox.Question, tr("Salvar as mudanças?"), tr("Salvar as mudanças nesta legenda?"), QMessageBox.NoButton, self)
            keep = box.addButton(tr("Salvar"), QMessageBox.AcceptRole)
            lose = box.addButton(tr("Descartar"), QMessageBox.DestructiveRole)
            box.addButton(tr("Continuar editando"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is keep:
                if not self.lines or not self.save():
                    return
            elif box.clickedButton() is not lose:
                return
        super().reject()
