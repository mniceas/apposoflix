"""Janela “Relatar problema” e aviso de erro inesperado."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QtMsgType, QUrl, Signal, qInstallMessageHandler
from PySide6.QtGui import QDesktopServices, QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout,
)
from .i18n import tr
from .dialogos import MessageBox as QMessageBox, fit, header   # janelas de aviso centralizadas

from . import logbook

APP = "ApposoFlix"


class ReportDialog(QDialog):
    """Mostra exatamente o texto que vai para a issue; quem envia é o usuário, na página do GitHub."""

    def __init__(self, parent=None, error: str = "", logtext: str | None = None):
        super().__init__(parent)
        self.error = error
        self.logtext = logbook.tail() if logtext is None else logtext
        self.info = logbook.system_info()
        self.url = ""
        self.setWindowTitle(tr("{0} — Relatar problema", APP))
        fit(self, 760, 720)
        lay = QVBoxLayout(self)
        header(lay, "tools-report-bug", tr("Relatar um erro"),
                       tr("Abre uma <b>issue</b> no GitHub do ApposoFlix, já preenchida, no seu navegador. Lá você confere e "
                       "envia (precisa de uma conta grátis do GitHub). <b>Issues são públicas</b>: nomes de vídeos e pastas, "
                       "chaves e senhas são trocados no registro, mas dê uma olhada antes de enviar."))
        form = QFormLayout()
        self.title = QLineEdit(logbook.default_title(error))
        self.title.setPlaceholderText(tr("o problema em uma frase"))
        form.addRow(tr("Título:"), self.title)
        self.story = QPlainTextEdit()
        self.story.setPlaceholderText(tr("O que você estava fazendo, o que esperava e o que aconteceu?"))
        self.story.setTabChangesFocus(True)
        self.story.setMaximumHeight(110)
        form.addRow(tr("O que aconteceu:"), self.story)
        lay.addLayout(form)
        self.with_log = QCheckBox(tr("Incluir o erro e o fim do registro (ajuda muito a achar a causa)"))
        self.with_log.setChecked(True)
        lay.addWidget(self.with_log)
        lay.addWidget(QLabel(tr("Texto que vai para o GitHub:")))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        lay.addWidget(self.preview, 1)
        row = QHBoxLayout()
        folder = QPushButton(QIcon.fromTheme("document-open-folder"), tr("Abrir pasta do registro"))
        folder.setEnabled(logbook.folder is not None)
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(logbook.folder))))
        self.copy = QPushButton(QIcon.fromTheme("edit-copy"), tr("Copiar texto"))
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.preview.toPlainText()))
        self.send = QPushButton(QIcon.fromTheme("internet-web-browser"), tr("Continuar no GitHub"))
        self.send.setDefault(True)
        self.send.clicked.connect(self.open_issue)
        close = QPushButton(tr("Cancelar"))
        close.clicked.connect(self.reject)
        row.addStretch()
        for b in (folder, self.copy, self.send, close):
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.title.textChanged.connect(self._refresh)
        self.story.textChanged.connect(self._refresh)
        self.with_log.toggled.connect(self._refresh)
        self._refresh()
        (self.story if error else self.title).setFocus()

    def _refresh(self):
        on = self.with_log.isChecked()
        body, self.url = logbook.report(self.title.text(), self.story.toPlainText(), self.error if on else "",
                                        self.logtext if on else "", self.info)
        self.preview.setPlainText(body)
        self.send.setEnabled(bool(self.title.text().strip()))

    def open_issue(self):
        if QDesktopServices.openUrl(QUrl.fromEncoded(self.url.encode())):
            self.accept()
        else:
            QApplication.clipboard().setText(self.preview.toPlainText())
            QMessageBox.warning(self, APP, tr("Não deu para abrir o navegador. O texto foi copiado: cole em\n")
                                           + logbook.ISSUES_URL)


class ErrorWatcher(QObject):
    """Recebe erros não tratados de qualquer thread e mostra um aviso na janela (um por tipo de erro)."""
    caught = Signal(str)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.seen: set[str] = set()
        self.box: QMessageBox | None = None
        self.caught.connect(self._show, Qt.QueuedConnection)
        logbook.on_error = self.caught.emit

    def _show(self, error: str):
        rows = error.splitlines()
        where = next((r for r in reversed(rows) if r.startswith("  File ")), "")
        key = where + rows[-1].split(":")[0]
        if key in self.seen or self.box is not None:      # o mesmo erro repetido não enche a tela
            return
        self.seen.add(key)
        self._ask(tr("Algo deu errado"), tr("O ApposoFlix encontrou um erro inesperado."),
                  tr("Dá para continuar usando, mas o que você acabou de pedir pode não ter sido feito.\n\n")
                  + logbook.default_title(error), error, None)

    def check_last_time(self):
        """O app caiu da última vez?"""
        if logbook.previous_crash:
            self._ask(tr("O app fechou sozinho"), tr("Da última vez, o ApposoFlix fechou sozinho por causa de um erro."),
                      tr("Quer relatar? O registro daquela hora ajuda a achar a causa."),
                      logbook.previous_crash, logbook.previous_log)

    def _ask(self, title, text, detail, error, logtext):
        parent = QApplication.activeModalWidget() or self.window     # por cima de uma janela já aberta
        box = QMessageBox(QMessageBox.Warning, f"{APP} — {title}", text, QMessageBox.NoButton, parent)
        box.setInformativeText(detail)
        tell = box.addButton(tr("Relatar problema…"), QMessageBox.AcceptRole)
        box.addButton(tr("Agora não"), QMessageBox.RejectRole)
        box.setAttribute(Qt.WA_DeleteOnClose)
        self.box = box

        def done(_result):
            report = box.clickedButton() is tell
            self.box = None
            if report:
                ReportDialog(parent, error, logtext).open()

        box.finished.connect(done)
        box.open()


def watch_qt() -> None:
    """Avisos do Qt também vão para o registro (e continuam no terminal)."""
    import sys
    levels = {QtMsgType.QtWarningMsg: logbook.log.warning, QtMsgType.QtCriticalMsg: logbook.log.error,
              QtMsgType.QtFatalMsg: logbook.log.critical}

    def handler(kind, _context, message):
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        if kind in levels:
            levels[kind]("Qt: %s", message)

    qInstallMessageHandler(handler)
    QApplication.instance().aboutToQuit.connect(lambda: qInstallMessageHandler(None))
