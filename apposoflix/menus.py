"""Menus da barra que abrem ao passar o mouse (o clique continua valendo).

Abre depois de uma pausa curta, para não piscar quando o mouse só atravessa a barra; com um menu aberto, passar para o
botão vizinho troca de menu; saindo do botão e do menu, fecha sozinho. Menu aberto por clique só fecha como antes."""
from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import QApplication, QToolButton

OPEN = 130            # ms parado no botão até abrir
SWITCH = 60           # ms até trocar para o menu vizinho
CLOSE = 350           # ms fora do botão e do menu até fechar
QUIET = 250           # ms depois de fechar em que o mesmo botão não reabre (o Qt avisa "entrou" de novo ao fechar um menu)
ARROW = 20            # largura da seta do botão Abrir
MARGIN = 6            # folga entre o botão e o menu


class HoverMenus(QObject):
    def __init__(self, buttons: list[QToolButton]):
        super().__init__(buttons[0].window())
        self.buttons = buttons
        self.target: QToolButton | None = None       # onde o mouse está, esperando para abrir
        self.shown: QToolButton | None = None        # com o menu aberto por aqui (sem clique)
        self.pinned = False                          # e depois clicado: fecha só com outro clique ou escolhendo
        self.on_button = False                       # com o menu aberto, o mouse está parado no botão dele
        self.surface = None
        self.closed: QToolButton | None = None
        self.since = QElapsedTimer()
        self.since.start()
        self.opening = QTimer(self, singleShot=True)
        self.opening.timeout.connect(self._open)
        self.closing = QTimer(self, singleShot=True, interval=CLOSE)
        self.closing.timeout.connect(self._close)
        for b in buttons:
            b.installEventFilter(self)
            b.menu().installEventFilter(self)
            b.menu().aboutToHide.connect(self._hidden)

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.surface:
            if kind == QEvent.Leave and self.shown is not None and not self.pinned:
                self.on_button = False                # saiu da janela do app (para o menu, ele avisa com "entrou")
                self.closing.start()
            elif kind == QEvent.Enter and self.shown is not None:
                self._moved(self.shown.menu(), event.globalPosition().toPoint())      # voltou do menu para a barra
        elif obj in self.buttons:
            if kind == QEvent.Enter:
                if not (obj is self.closed and self.since.elapsed() < QUIET):
                    self._aim(obj, OPEN)
            elif kind in (QEvent.Leave, QEvent.MouseButtonPress, QEvent.Hide):
                self.opening.stop()
        elif kind == QEvent.MouseMove:                # com o menu aberto, é ele quem recebe o mouse, mesmo fora dele
            self._moved(obj, event.globalPosition().toPoint())
        elif kind == QEvent.Enter:
            self.closing.stop()
        elif kind == QEvent.Leave and self.shown is not None and not self.pinned and obj is self.shown.menu():
            self.closing.start()                      # voltando para o botão, _close vê que é para continuar
        elif kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            self.opening.stop()
            if self._clicked(obj, event.globalPosition().toPoint(), kind == QEvent.MouseButtonPress):
                return True
        return super().eventFilter(obj, event)

    def _aim(self, button: QToolButton, delay: int):
        if self.target is not button or not self.opening.isActive():
            self.target = button
            self.opening.start(delay)

    @staticmethod
    def _area(widget) -> QRect:
        return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())

    def _moved(self, menu, pos: QPoint):
        over = next((b for b in self.buttons if b.isVisible() and b.isEnabled() and self._area(b).contains(pos)), None)
        if over is not None and over.menu() is not menu:
            self.on_button = False
            self.closing.stop()
            self._aim(over, SWITCH)
            return
        self.opening.stop()
        self.on_button = over is not None
        m = MARGIN
        if over is not None or self._area(menu).adjusted(-m, -m, m, m).contains(pos):
            self.closing.stop()
        elif self.shown is not None and not self.pinned and not self.closing.isActive():
            self.closing.start()

    def _clicked(self, menu, pos: QPoint, press: bool) -> bool:
        """Clique no botão com o menu já aberto pelo mouse. Sem isto o clique fecharia o menu que a pessoa quis abrir."""
        button = self.shown
        if button is None or menu is not button.menu() or not self._area(button).contains(pos):
            return False
        if press and button.popupMode() == QToolButton.MenuButtonPopup and button.mapFromGlobal(pos).x() < button.width() - ARROW:
            menu.close()
            QTimer.singleShot(0, button.click)        # Abrir: o clique abre a pasta; a seta é que mostra o menu
        elif press:
            self.closing.stop()
            self.pinned = not self.pinned             # 1º clique: fica aberto, sem fechar sozinho; 2º: fecha
            if not self.pinned:
                menu.close()
        return True

    def _open(self):
        button = self.target
        popup = QApplication.activePopupWidget()
        ours = next((b for b in self.buttons if b.menu() is popup), None) if popup is not None else None
        if button is None or not button.isEnabled() or button is ours or (popup is not None and ours is None) \
                or QApplication.activeModalWidget() is not None or QApplication.mouseButtons() != Qt.NoButton \
                or (popup is None and not button.window().isActiveWindow()):
            return
        if ours is not None:
            popup.close()
        menu = button.menu()
        self.shown, self.pinned, self.on_button = button, False, True
        surface = button.window().windowHandle()
        if surface is not self.surface and surface is not None:
            self.surface = surface                    # só existe depois de a janela aparecer
            surface.installEventFilter(self)
        button.setDown(True)                          # destacado enquanto o menu está aberto, como no clique
        corner = button.rect().bottomRight() if button.isRightToLeft() else button.rect().bottomLeft()
        at = button.mapToGlobal(corner)
        if button.isRightToLeft():
            at.setX(at.x() - menu.sizeHint().width())
        menu.popup(at + QPoint(0, 1))

    def _close(self):
        if self.shown is not None and not self.on_button and not self.pinned:
            self.shown.menu().close()

    def _hidden(self):
        self.closing.stop()
        button = next((b for b in self.buttons if b.menu() is self.sender()), None)
        self.closed = button
        self.since.restart()
        if button is not None and button is self.shown:
            button.setDown(False)
            self.shown = None
