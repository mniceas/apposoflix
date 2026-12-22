"""Cartão: painel arredondado com título à esquerda, igual em todos os estilos (no lugar da QGroupBox, que cada estilo
desenha de um jeito: título no meio, no alto, com ou sem moldura). Pintado com as cores da paleta, sem folha de estilo:
acompanha a troca de tema sozinho e não pesa."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QLayout, QSplitter, QSplitterHandle, QStackedWidget, QStyle, QWidget

from . import tema

PAD = 12             # do canto até o título e o conteúdo
INNER = 6            # soma-se à margem que o layout de dentro já tem
RADIUS = {"darkly": 9, "breeze": 5, "union": 8, "fusion": 4, "windows": 0}      # o canto dos botões e quadros de cada estilo


def radius(widget: QWidget) -> int:
    return RADIUS.get(widget.style().name().lower(), 6)


def paint(widget: QWidget, painter: QPainter):
    """Fundo e contorno do cartão. A cor fica entre a da janela e a das listas: os textos do tema valem nas duas."""
    pal = widget.palette()
    window, base = pal.color(QPalette.Window), pal.color(QPalette.Base)
    line = QColor(pal.color(QPalette.WindowText))
    line.setAlpha(28)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(line, 1))
    painter.setBrush(tema.mix(window, base, 0.5))
    r = radius(widget)
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r)


class Card(QWidget):
    """Mesmo uso da QGroupBox: Card("Título") e um layout dentro."""

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._title = ""
        self.setContentsMargins(INNER, 0, INNER, INNER // 2)
        self.setTitle(title)

    def title(self) -> str:
        return self._title

    def setTitle(self, title: str):
        self._title = title
        self.setAccessibleName(title)          # leitor de tela: o título é pintado, não é um rótulo
        self._room()
        self.update()

    def _title_font(self):
        f = self.font()
        f.setBold(True)
        return f

    def _room(self):
        top = QFontMetrics(self._title_font()).height() + 10 if self._title else 0
        if self.contentsMargins().top() != top:
            self.setContentsMargins(INNER, top, INNER, INNER // 2)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._room()

    def paintEvent(self, _event):
        p = QPainter(self)
        paint(self, p)
        if self._title:
            f = self._title_font()
            fm = QFontMetrics(f)
            p.setFont(f)
            p.setPen(self.palette().color(QPalette.WindowText))
            p.drawText(PAD, 9 + fm.ascent(), fm.elidedText(self._title, Qt.ElideRight, self.width() - 2 * PAD))


class _Gap(QSplitterHandle):
    def paintEvent(self, _event):
        pass                                   # só o espaço entre os cartões (alguns estilos pintam uma tarja)


class Splitter(QSplitter):
    """Divisão que dá para arrastar, sem desenho: o cursor muda ao passar por cima."""

    def createHandle(self):
        return _Gap(self.orientation(), self)


class _Fading(QWidget):
    """A seção anterior por cima da nova, sumindo aos poucos (só uma foto: nada é redesenhado por baixo)."""

    def __init__(self, parent: QWidget, picture: QPixmap, ms: int):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.picture, self.opacity = picture, 1.0
        self.setGeometry(parent.rect())
        self.anim = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=ms)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self.close)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.show()
        self.raise_()
        self.anim.start()

    def _step(self, value):
        self.opacity = value
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setOpacity(self.opacity)
        p.drawPixmap(0, 0, self.picture)


class Pages(QStackedWidget):
    """Seções que trocam com uma transição curta, na velocidade de animação do sistema (desligada lá = sem transição)."""
    MAX = 180

    def setCurrentIndex(self, i: int):
        ms = min(self.style().styleHint(QStyle.SH_Widget_Animation_Duration, None, self), self.MAX)
        if i == self.currentIndex() or not self.isVisible() or ms <= 0:
            super().setCurrentIndex(i)
            return
        for old in self.findChildren(_Fading, options=Qt.FindDirectChildrenOnly):
            old.close()                        # clicou depressa em outra seção
        picture = QPixmap(self.size() * self.devicePixelRatioF())
        picture.setDevicePixelRatio(self.devicePixelRatioF())
        picture.fill(self.palette().color(QPalette.Window))
        self.render(picture)
        super().setCurrentIndex(i)
        _Fading(self, picture, ms)


class Flow(QLayout):
    """Itens lado a lado que passam para a linha de baixo quando não cabem (janela estreita)."""

    def __init__(self, spacing: int = 6):
        super().__init__()
        self._items: list = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect: QRect):
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect: QRect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        row: list = []

        def flush():                       # centraliza na altura da linha: bolinhas e botões têm alturas diferentes
            for item, at, size in row:
                item.setGeometry(QRect(QPoint(at, y + (line - size.height()) // 2), size))

        for item in self._items:
            size = item.sizeHint()
            if row and x + size.width() > rect.right() + 1:
                if move:
                    flush()
                x, y, line, row = rect.x(), y + line + self.spacing(), 0, []
            row.append((item, x, size))
            x += size.width() + self.spacing()
            line = max(line, size.height())
        if move:
            flush()
        return y + line - rect.y()
