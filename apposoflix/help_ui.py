"""Ajuda → Documentação: as páginas da wiki dentro do app, sem precisar de internet.

As páginas ficam em apposoflix/ajuda/*.md e são a fonte da wiki do GitHub (tools/publicar_wiki.sh)."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QTextDocument, QTextFrameFormat, QTextLength, QTextTable
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSplitter, QTextBrowser, QVBoxLayout,
    QWidget,
)

from .i18n import LANG, tr
from . import tema

IMAGES_DIR = Path(__file__).parent / "ajuda"
PAGES_DIR = IMAGES_DIR if LANG == "pt" else IMAGES_DIR / LANG         # as telas são as mesmas quando não há outra no idioma
WIKI_URL = "https://github.com/mniceas/apposoflix/wiki"
ORDER = ("Home", tr("Novidades"), tr("Instalação"), tr("Primeiros passos"), tr("Faixas e idiomas"), tr("Buscar e sincronizar legendas"),
         tr("Traduzir e transcrever"), tr("Organizar a biblioteca"), tr("Verificar os vídeos"), tr("Formatos e compressão"), tr("Configurações"),
         tr("Atalhos de teclado"), tr("Dúvidas e problemas"), tr("Desenvolvimento"))
_LINK = re.compile(r"\[\[(.+?)\]\]")


def page_file(name: str) -> Path:
    return PAGES_DIR / (name.replace(" ", "-") + ".md")


def title_of(name: str) -> str:
    return tr("Início") if name == "Home" else name


def pages() -> dict[str, str]:
    """{nome: texto}; uma página que faltar no pacote não derruba a ajuda."""
    return {n: page_file(n).read_text(encoding="utf-8") for n in ORDER if page_file(n).is_file()}


def to_markdown(name: str, text: str) -> str:
    """O [[link]] da wiki vira link comum; a página ganha o título, que no GitHub vem do nome do arquivo."""
    text = _LINK.sub(lambda m: f"[{title_of(m.group(1))}](pagina:{QUrl.toPercentEncoding(m.group(1)).data().decode()})", text)
    return f"# {'ApposoFlix' if name == 'Home' else name}\n\n{text}"


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


class PageView(QTextBrowser):
    """Imagens do tamanho da coluna (o QTextBrowser não encolhe sozinho)."""

    def loadResource(self, kind, url):
        if kind == QTextDocument.ImageResource.value or kind == QTextDocument.ImageResource:
            img = QImage(str(next(f for f in (PAGES_DIR / Path(url.path()).name, IMAGES_DIR / Path(url.path()).name) if f.is_file() or f.parent == IMAGES_DIR)))
            width = max(self.viewport().width() - 40, 200)
            return img.scaledToWidth(width, Qt.SmoothTransformation) if img.width() > width else img
        return super().loadResource(kind, url)


class HelpWindow(QDialog):
    def __init__(self, parent=None, page: str = "Home"):
        super().__init__(parent)
        tema.links(self)
        self.setWindowTitle(tr("ApposoFlix — Documentação"))
        self.setWindowFlag(Qt.Window)                  # fica ao lado da janela principal, sem travar o app
        self.pages = pages()
        self.current = ""
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Procurar na documentação"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._next)
        self.nav = QListWidget()
        self.nav.setSpacing(1)
        for name in self.pages:
            item = QListWidgetItem(title_of(name))
            item.setData(Qt.UserRole, name)
            item.setSizeHint(QSize(0, 32))
            self.nav.addItem(item)
        self.nav.currentItemChanged.connect(lambda item, _old: item and self.open_page(item.data(Qt.UserRole)))
        self.nothing = QLabel(tr("Nenhuma página fala disso."))
        self.nothing.setWordWrap(True)
        self.nothing.hide()
        self.view = PageView()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._link)
        left = QWidget()
        side = QVBoxLayout(left)
        side.setContentsMargins(0, 0, 0, 0)
        side.addWidget(self.search)
        side.addWidget(self.nothing)
        side.addWidget(self.nav, 1)
        web = QPushButton(QIcon.fromTheme("internet-web-browser"), tr("Abrir na internet"))
        web.setToolTip(tr("A mesma página na wiki do GitHub, que pode estar mais atualizada"))
        web.setAutoDefault(False)
        web.clicked.connect(lambda: QDesktopServices.openUrl(self.web_url()))
        side.addWidget(web)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 760])
        lay = QHBoxLayout(self)
        lay.addWidget(split)
        self.resize(1060, 760)
        self.go(page)

    def go(self, name: str):
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == name:
                self.nav.item(i).setHidden(False)
                self.nav.setCurrentRow(i)

    def open_page(self, name: str):
        self.current = name
        self._render()
        self._highlight()

    def _render(self):
        doc = self.view.document()
        doc.clear()                                     # esquece as imagens no tamanho antigo
        self.view.setMarkdown(to_markdown(self.current, self.pages[self.current]))
        for frame in doc.rootFrame().childFrames():
            if isinstance(frame, QTextTable):           # no Markdown do Qt a tabela vem sem linhas nem espaço
                f = frame.format()
                f.setBorder(1)
                f.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)
                f.setBorderCollapse(True)
                f.setBorderBrush(self.palette().mid())
                f.setCellPadding(6)
                f.setWidth(QTextLength(QTextLength.PercentageLength, 100))
                frame.setFormat(f)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.current:
            bar = self.view.verticalScrollBar()
            at = bar.value() / max(bar.maximum(), 1)
            self._render()
            bar.setValue(round(at * bar.maximum()))

    def web_url(self) -> QUrl:
        if self.current == "Home":
            return QUrl(WIKI_URL if LANG == "pt" else f"{WIKI_URL}/English")
        return QUrl(f"{WIKI_URL}/{self.current.replace(' ', '-')}")

    def _link(self, url: QUrl):
        if url.scheme() == "pagina":
            self.search.clear()
            self.go(QUrl.fromPercentEncoding(url.path().encode()))
        else:
            QDesktopServices.openUrl(url)

    # ---------------------------------------------------------------- busca

    def _filter(self, text: str):
        want = _plain(text).split()
        first = None
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            name = item.data(Qt.UserRole)
            ok = all(w in _plain(name + " " + self.pages[name]) for w in want)
            item.setHidden(not ok)
            if ok and first is None:
                first = i
        self.nothing.setVisible(first is None)
        now = self.nav.currentItem()
        if first is not None and (now is None or now.isHidden()):
            self.nav.setCurrentRow(first)
        else:
            self._highlight()

    def _highlight(self):
        """Vai para a primeira ocorrência do que foi procurado."""
        cursor = self.view.textCursor()
        cursor.setPosition(0)
        self.view.setTextCursor(cursor)
        if self.search.text().strip():
            self.view.find(self.search.text().strip())

    def _next(self):
        text = self.search.text().strip()
        if text and not self.view.find(text):
            self._highlight()
