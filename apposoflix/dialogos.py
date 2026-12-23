"""Janelas de aviso e pergunta do app, com o conteúdo centralizado (ícone em cima, título, texto e botões no meio),
no jeito dos diálogos novos do KDE/GNOME. Mesma interface da QMessageBox: os módulos importam
`from .dialogos import MessageBox as QMessageBox` e nada mais muda."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QLabel, QMessageBox, QVBoxLayout

ICON = 48            # ícone de cima (o estilo costuma dar 32 ao lado do texto)
WIDTH = 420          # texto quebra nesta largura: janela estreita e alta lê melhor centralizada


class MessageBox(QMessageBox):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # a do KDE (pela integração do Plasma) é outra janela: ignora este arranjo e as cores dos botões
        self.setOption(QMessageBox.Option.DontUseNativeDialog)

    def showEvent(self, event):
        self._center()
        super().showEvent(event)      # a QMessageBox calcula o tamanho aqui, já com o novo arranjo

    def _center(self):
        grid = self.layout()
        if not isinstance(grid, QGridLayout):
            return
        icon = self.findChild(QLabel, "qt_msgboxex_icon_label")
        text = self.findChild(QLabel, "qt_msgbox_label")
        info = self.findChild(QLabel, "qt_msgbox_informativelabel")
        buttons = self.findChild(QDialogButtonBox, "qt_msgbox_buttonbox")
        check = self.findChild(QCheckBox)
        while grid.count():          # tira tudo (os espaçadores da QMessageBox somem; os widgets voltam abaixo)
            grid.takeAt(0)
        row = 0
        if icon is not None and (self.icon() != QMessageBox.NoIcon or not self.iconPixmap().isNull()):
            if self.icon() != QMessageBox.NoIcon:
                icon.setPixmap(self._standard_icon().pixmap(ICON, ICON))
            grid.addWidget(icon, row, 0, Qt.AlignHCenter)
            row += 1
        elif icon is not None:
            icon.hide()
        for label in (text, info):
            if label is None or not label.text():
                continue
            label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            label.setWordWrap(True)
            # A QMessageBox desliga a quebra de linha do texto de cima e só a liga de volta se ele passar de uns 500 px. Uma largura
            # mínima menor que o texto fazia ela achar que cabia, e a frase saía cortada: nele, só alarga os curtos.
            longest = max(label.fontMetrics().horizontalAdvance(line) for line in label.text().split("\n"))
            if longest < 240:
                label.setMinimumWidth(240)
            elif label is info:
                label.setMinimumWidth(min(WIDTH, longest))
            grid.addWidget(label, row, 0)
            row += 1
        if text is not None and info is not None and info.text() and "<" not in text.text():
            f = QFont(text.font())          # com texto de baixo, o de cima vira título
            f.setBold(True)
            f.setPointSizeF(f.pointSizeF() * 1.12)
            text.setFont(f)
        if check is not None:
            grid.addWidget(check, row, 0, Qt.AlignHCenter)
            row += 1
        if buttons is not None:
            buttons.setCenterButtons(True)
            grid.addWidget(buttons, row, 0)
        grid.setVerticalSpacing(12)
        grid.setContentsMargins(24, 20, 24, 16)

    def _standard_icon(self):
        from PySide6.QtWidgets import QStyle
        names = {QMessageBox.Warning: ("dialog-warning", QStyle.SP_MessageBoxWarning),
                 QMessageBox.Critical: ("dialog-error", QStyle.SP_MessageBoxCritical),
                 QMessageBox.Question: ("dialog-question", QStyle.SP_MessageBoxQuestion),
                 QMessageBox.Information: ("dialog-information", QStyle.SP_MessageBoxInformation)}
        from PySide6.QtGui import QIcon
        name, standard = names.get(self.icon(), ("dialog-information", QStyle.SP_MessageBoxInformation))
        return QIcon.fromTheme(name, self.style().standardIcon(standard, None, self))

    # as funções prontas da QMessageBox criam a janela delas (em C++), sem passar por aqui: refeitas com a nossa
    @classmethod
    def _ask(cls, kind, parent, title, text, buttons, default):
        box = cls(kind, title, text, buttons, parent)
        if default != QMessageBox.NoButton:
            box.setDefaultButton(default)
        box.exec()
        clicked = box.clickedButton()
        if clicked is None:             # fechou pelo × ou Esc: vale o botão de “cancelar” da janela, como na QMessageBox
            clicked = box.escapeButton() or box.button(QMessageBox.Cancel) or box.button(QMessageBox.No)
        return box.standardButton(clicked) if clicked else QMessageBox.NoButton

    @classmethod
    def question(cls, parent, title, text, buttons=QMessageBox.Yes | QMessageBox.No, defaultButton=QMessageBox.NoButton):
        return cls._ask(QMessageBox.Question, parent, title, text, buttons, defaultButton)

    @classmethod
    def information(cls, parent, title, text, buttons=QMessageBox.Ok, defaultButton=QMessageBox.NoButton):
        return cls._ask(QMessageBox.Information, parent, title, text, buttons, defaultButton)

    @classmethod
    def warning(cls, parent, title, text, buttons=QMessageBox.Ok, defaultButton=QMessageBox.NoButton):
        return cls._ask(QMessageBox.Warning, parent, title, text, buttons, defaultButton)

    @classmethod
    def critical(cls, parent, title, text, buttons=QMessageBox.Ok, defaultButton=QMessageBox.NoButton):
        return cls._ask(QMessageBox.Critical, parent, title, text, buttons, defaultButton)


def header(lay: QVBoxLayout, icon: str, title: str, text: str = "") -> tuple[QLabel, QLabel]:
    """Topo das outras janelas no mesmo padrão: ícone, título em negrito e a explicação, tudo no meio."""
    picture = QLabel()
    picture.setPixmap(QIcon.fromTheme(icon, QIcon.fromTheme("dialog-information")).pixmap(ICON, ICON))
    lay.addWidget(picture, 0, Qt.AlignHCenter)
    head = QLabel(title)
    f = head.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() * 1.2)
    head.setFont(f)
    note = QLabel(text)
    for label in (head, note):
        label.setAlignment(Qt.AlignHCenter)
        label.setWordWrap(True)
        lay.addWidget(label)
    note.setVisible(bool(text))
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(10)
    return head, note


def fit(dialog: QDialog, width: int, height: int):
    """Tamanho inicial, sem passar da tela (notebook pequeno)."""
    screen = dialog.screen() or QGuiApplication.primaryScreen()
    room = screen.availableGeometry()
    dialog.resize(min(width, room.width() - 40), min(height, room.height() - 60))
