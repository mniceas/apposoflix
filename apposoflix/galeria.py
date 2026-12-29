"""Galeria dos esquemas de cores (Configurações → Aparência): uma miniatura do app em cada esquema, metade clara, metade
escura. As miniaturas são desenhadas na primeira vez que a galeria aparece: abrir as Configurações não lê os arquivos."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QFrame, QListView, QListWidget, QListWidgetItem

from .i18n import tr
from . import tema

THUMB = QSize(104, 58)


def _half(p: QPainter, pal: QPalette, x: float, w: float, h: float):
    """Meia janela: barra em cima, lista com uma linha escolhida e o botão Processar."""
    p.fillRect(QRectF(x, 0, w, h), pal.color(QPalette.Window))
    p.fillRect(QRectF(x + 5, 12, w - 10, h - 28), pal.color(QPalette.Base))
    p.fillRect(QRectF(x + 5, 21, w - 10, 8), pal.color(QPalette.Highlight))
    text = pal.color(QPalette.Text)
    for y, size, color in ((14.5, 0.5, text), (23.5, 0.62, pal.color(QPalette.HighlightedText)), (32.5, 0.45, text)):
        p.fillRect(QRectF(x + 8, y, (w - 16) * size, 3), color)
    p.fillRect(QRectF(x + 5, 5, (w - 10) * 0.4, 3), pal.color(QPalette.WindowText))
    p.setPen(Qt.NoPen)
    p.setBrush(pal.color(QPalette.Highlight))
    p.drawRoundedRect(QRectF(x + w - 25, h - 12, 20, 8), 2.5, 2.5)
    p.setBrush(pal.color(QPalette.Button))
    p.drawRoundedRect(QRectF(x + 5, h - 12, 14, 8), 2.5, 2.5)


def thumbnail(key: str, line, chosen, ratio: float = 1.0) -> QIcon:
    """Ícone da miniatura; escolhida, ganha um contorno grosso na cor de destaque (sem o tom da seleção por cima das cores)."""
    w, h = THUMB.width(), THUMB.height()
    pix = QPixmap(THUMB * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
    p.setClipPath(shape)
    for i, path in enumerate(tema.scheme_pair(key)):
        pal = (tema.palette_from_scheme(path) if path else None) or QPalette()
        _half(p, pal, i * w / 2, w / 2, h)
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(line, 1))
    p.drawPath(shape)
    p.end()
    icon = QIcon()
    icon.addPixmap(pix, QIcon.Normal)
    icon.addPixmap(pix, QIcon.Active)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(chosen, 3))
    p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 6, 6)
    p.end()
    icon.addPixmap(pix, QIcon.Selected)
    return icon


class SchemeGallery(QListWidget):
    """Lista em grade, com a altura do conteúdo: quem rola é a página. currentData() = chave do esquema."""
    picked = Signal(str)

    def __init__(self, current: str = ""):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setIconSize(THUMB)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.viewport().setAutoFillBackground(False)               # o fundo é o do cartão
        self.setAccessibleName(tr("Esquema de cores"))
        self.setMinimumWidth(2 * (THUMB.width() + 16))
        self.cell = QSize(THUMB.width() + 16, THUMB.height() + self.fontMetrics().height() + 18)
        self.setGridSize(self.cell)
        for key, name, about in tema.SCHEMES:
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, key)
            item.setToolTip(f"{name}: {about}")
            item.setSizeHint(self.cell - QSize(4, 4))
            self.addItem(item)
        self.setCurrentRow(max([k for k, *_ in tema.SCHEMES].index(current) if current in tema.OWN else 0, 0))
        self.currentItemChanged.connect(lambda *_: self.picked.emit(self.currentData()))
        self._drawn = False
        self._fit()

    def currentData(self) -> str:
        item = self.currentItem()
        return item.data(Qt.UserRole) if item is not None else ""

    def about(self) -> str:
        return next((about for key, _, about in tema.SCHEMES if key == self.currentData()), "")

    def showEvent(self, event):
        super().showEvent(event)
        if not self._drawn:
            self._drawn = True
            self.draw()
            tema.changed().changed.connect(self.draw)          # Aplicar troca as cores com a janela aberta

    def draw(self):
        line = self.palette().color(QPalette.WindowText)
        line.setAlpha(70)
        chosen = tema.current().accent
        for i in range(self.count()):
            item = self.item(i)
            item.setIcon(thumbnail(item.data(Qt.UserRole), line, chosen, self.devicePixelRatioF()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        columns = max(1, (self.viewport().width() - 1) // self.cell.width())
        height = -(-self.count() // columns) * self.cell.height() + 4
        if self.height() != height or self.minimumHeight() != height:
            self.setFixedHeight(height)
