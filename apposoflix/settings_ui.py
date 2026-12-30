"""Janela de Configurações: seções à esquerda, opções à direita. Nada é gravado antes de OK ou Aplicar
(menos a conta do OpenSubtitles, gravada quando "Conectar" dá certo)."""
from __future__ import annotations

import html
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QThread, QTime, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QTableWidget,
    QMessageBox, QProgressBar, QStyle, QStyledItemDelegate, QTableWidgetItem, QTimeEdit, QToolButton, QVBoxLayout, QWidget,
)
from .i18n import decimal, stamp, tr
from .dialogos import MessageBox as QMessageBox, fit   # janelas de aviso centralizadas

from . import choices, config, i18n, logbook, storage, tema
from .cartao import Card, Flow, Pages
from .config import CONSUMERS_URL, SESSION, online_config, quota_text, remember_quota, tmdb_key, translate_config
from .galeria import SchemeGallery
from .mediaserver import PROGRAMS
from .models import installer
from .naming import flag
from .shelves import TYPES, Shelf, find, suggest
from .plan import language_name

# cores do tema (tema.py): legíveis no claro e no escuro e trocadas junto com o tema
GREEN, RED, GREY = "positive", "negative", "muted"
class StateDelegate(QStyledItemDelegate):
    """Coluna "Instalado": "✔ …" em verde e negrito; na linha escolhida, a cor de texto da seleção do tema
    (verde em cima do azul da seleção ficava ilegível)."""
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if str(index.data() or "").startswith("✔"):
            option.font.setBold(True)
            if not option.state & QStyle.State_Selected:
                option.palette.setColor(option.palette.ColorRole.Text, tema.color(GREEN))


MARKS = {"ok": ("✔", GREEN), "erro": ("✘", RED), "falta": ("○", GREY), "conferindo": ("…", GREY)}


def size_text(n: int) -> str:
    return decimal(f"{n / 1e9:.1f} GB")


def small_size(n: int) -> str:
    return size_text(n) if n >= 1e9 else decimal(f"{n / 1e6:.1f} MB") if n >= 1e5 else f"{max(1, round(n / 1e3))} KB"


def lang_text(key: str) -> str:
    name = language_name(key) or key
    return f"{flag(key)}  {name}" if flag(key) not in ("?", key) else name


def note(text: str, links: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setOpenExternalLinks(links)
    if not links:
        tema.style(label, "color: palette(placeholder-text);")
    return label


# ------------------------------------------------------------------ conferências (fora da janela)

def check_local(settings_values: dict) -> dict[str, tuple[str, str]]:
    """O que dá para conferir sem internet. {linha: (estado, texto)}"""
    from .ocr import available
    from .transcribe import MODEL_SIZE, find_model, find_whisper
    from .translate import model_sizes, usable_model
    out = {}
    models = model_sizes()
    want = usable_model(settings_values["model"], models or {})
    out["_models"] = models
    if models is None:
        out["ollama"] = ("erro", tr("não está respondendo. No Konsole: sudo systemctl enable --now ollama"))
        out["modelo"] = ("falta", tr("{0}: não dá para conferir com o Ollama parado", want))
    else:
        out["ollama"] = ("ok", tr("funcionando"))
        out["modelo"] = ("ok", tr("{0} instalado ({1})", want, size_text(models[want]))) if want in models else \
            ("erro", tr("{0} não está instalado: clique em Abrir e em Instalar", want))
    if find_whisper() is None:
        out["whisper"] = ("falta", tr("falta o whisper.cpp (vem junto no Flatpak)"))
    elif find_model() is None:
        out["whisper"] = ("falta", tr("o modelo ({0}) é baixado na primeira transcrição", size_text(MODEL_SIZE)))
    else:
        out["whisper"] = ("ok", tr("whisper.cpp e modelo large-v3-turbo instalados ({0})", size_text(MODEL_SIZE)))
    out["ocr"] = ("ok", tr("Tesseract pronto para o inglês")) if available("eng") else \
        ("falta", tr("falta o Tesseract com o idioma inglês"))
    found = [p for p in ("ffmpeg", "ffprobe") if shutil.which(p)]
    out["ffmpeg"] = ("ok", tr("instalado")) if len(found) == 2 else ("erro", tr("falta o ffmpeg: o app não funciona sem ele"))
    return out


_CHECKS: list[QThread] = []


def checks_running() -> bool:
    _CHECKS[:] = [t for t in _CHECKS if not t.isFinished()]
    return bool(_CHECKS)


class Check(QThread):
    """Roda uma conferência sem prender a janela."""
    result = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        checks_running()
        _CHECKS.append(self)

    def run(self):
        try:
            self.result.emit(self.fn())
        except Exception as e:  # noqa: BLE001
            logbook.problem("conferir configurações", e)
            self.result.emit(e)


# ------------------------------------------------------------------ peças

class LanguageList(QWidget):
    """Idiomas em ordem de preferência."""

    def __init__(self, languages: list[str]):
        super().__init__()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setMaximumHeight(130)
        lay.addWidget(self.list, 0, 0, 4, 1)
        for row, (icon, tip, fn) in enumerate((("go-up", tr("Subir (mais preferido)"), lambda: self._move(-1)),
                                               ("go-down", tr("Descer"), lambda: self._move(1)),
                                               ("list-remove", tr("Tirar da lista"), self._remove))):
            b = QToolButton()
            b.setIcon(QIcon.fromTheme(icon))
            b.setToolTip(tip)
            b.clicked.connect(fn)
            lay.addWidget(b, row, 1)
        self.add = QComboBox()
        self.add.addItem(tr("Adicionar idioma…"), "")
        for k in config.SUBTITLE_CHOICES:
            self.add.addItem(lang_text(k), k)
        self.add.activated.connect(self._added)
        lay.addWidget(self.add, 4, 0)
        for k in languages:
            self._append(k)
        self.list.setCurrentRow(0)

    def languages(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def _append(self, key: str):
        item = QListWidgetItem()
        item.setData(Qt.UserRole, key)
        self.list.addItem(item)
        self._number()

    def _number(self):
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setText(f"{i + 1}.  {lang_text(item.data(Qt.UserRole))}" + (tr("   (principal)") if i == 0 else ""))

    def _added(self, index: int):
        key = self.add.itemData(index)
        if key and key not in self.languages():
            self._append(key)
            self.list.setCurrentRow(self.list.count() - 1)
        self.add.setCurrentIndex(0)

    def _move(self, step: int):
        r = self.list.currentRow()
        if 0 <= r and 0 <= r + step < self.list.count():
            self.list.insertItem(r + step, self.list.takeItem(r))
            self.list.setCurrentRow(r + step)
            self._number()

    def _remove(self):
        if self.list.count() > 1 and self.list.currentRow() >= 0:      # sempre sobra o principal
            self.list.takeItem(self.list.currentRow())
            self._number()


class ShelfList(QWidget):
    """As bibliotecas do programa de mídia: pasta + o que vai para ela. Procura e sugere; nada entra sem a pessoa pedir."""

    def __init__(self, items: list[Shelf]):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.rows: list[tuple[Path, QComboBox, QWidget]] = []
        self.box = QVBoxLayout()
        self.box.setSpacing(6)
        lay.addLayout(self.box)
        self.empty = note(tr("Nenhuma biblioteca ainda."))
        lay.addWidget(self.empty)
        self.tip = QWidget()
        t = QHBoxLayout(self.tip)
        t.setContentsMargins(0, 0, 0, 0)
        self.tip_text = QLabel()
        self.tip_text.setWordWrap(True)
        use = QPushButton(QIcon.fromTheme("dialog-ok-apply"), tr("Usar estas"))
        use.clicked.connect(self._use_suggestion)
        t.addWidget(self.tip_text, 1)
        t.addWidget(use)
        self.tip.hide()
        lay.addWidget(self.tip)
        row = QHBoxLayout()
        for icon, text, tip, fn in (
                ("edit-find", tr("Procurar na pasta dos vídeos…"), tr("Escolha a pasta onde ficam as bibliotecas (ex.: o disco do "
                 "Jellyfin):\no app lista as que achar e sugere o tipo. Só lê os nomes."), self._scan),
                ("list-add", tr("Adicionar uma pasta…"), tr("Uma biblioteca de cada vez"), self._add)):
            b = QPushButton(QIcon.fromTheme(icon), text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.suggestion: list[Shelf] = []
        self.add_all(items)
        if not items:
            self.search = Check(suggest)          # um disco parado pode demorar a responder
            self.search.result.connect(self._suggested)
            self.search.start()

    def shelves(self) -> list[Shelf]:
        return [Shelf(p, combo.currentData()) for p, combo, _ in self.rows]

    def add_all(self, items: list[Shelf]):
        for s in items:
            if any(p == s.folder for p, _, _ in self.rows):
                continue
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            label = QLabel(f"<b>{html.escape(s.name)}</b><br><small>{html.escape(str(s.folder))}</small>")
            label.setToolTip(str(s.folder))
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            combo = QComboBox()
            for key, text in TYPES:
                combo.addItem(text, key)
            combo.setCurrentIndex(max(combo.findData(s.kind), 0))
            combo.setToolTip(tr("O que vai para esta biblioteca sozinho"))
            drop = QToolButton()
            drop.setIcon(QIcon.fromTheme("list-remove"))
            drop.setToolTip(tr("Tirar da lista (a pasta e os vídeos continuam no disco)"))
            entry = (s.folder, combo, w)
            drop.clicked.connect(lambda _=False, entry=entry: self._drop(entry))
            h.addWidget(label, 1)
            h.addWidget(combo)
            h.addWidget(drop)
            self.box.addWidget(w)
            self.rows.append(entry)
        self.empty.setVisible(not self.rows)

    def _drop(self, entry):
        self.rows.remove(entry)
        entry[2].hide()
        entry[2].deleteLater()
        self.empty.setVisible(not self.rows)

    def _suggested(self, found):
        if isinstance(found, list) and found and not self.rows:
            self._offer(found)

    def _offer(self, found: list[Shelf]):
        self.suggestion = found
        self.tip_text.setText(tr("Sugestão, em <b>{0}</b>: ", html.escape(str(found[0].folder.parent)))
                              + ", ".join(html.escape(s.name) for s in found) + ".")
        self.tip.show()

    def _use_suggestion(self):
        self.add_all(self.suggestion)
        self.tip.hide()

    def _scan(self):
        start = self.rows[0][0].parent if self.rows else self.suggestion[0].folder.parent if self.suggestion else Path.home()
        d = QFileDialog.getExistingDirectory(self, tr("Pasta onde ficam os vídeos da biblioteca"), str(start))
        if not d:
            return
        have = {p for p, _, _ in self.rows}
        found = find(Path(d))
        new = [s for s in found if s.folder not in have]
        if new:
            self._offer(new)
        else:
            QMessageBox.information(self, "ApposoFlix", tr("As bibliotecas dessa pasta já estão na lista.") if found else
                                    tr("Não achei pastas com séries ou filmes aí dentro. Use “Adicionar uma pasta…”."))

    def _add(self):
        d = QFileDialog.getExistingDirectory(self, tr("Pasta da biblioteca"), str(self.rows[0][0].parent if self.rows else Path.home()))
        if d:
            self.add_all([Shelf(Path(d), next((s.kind for s in find(Path(d)) if s.folder == Path(d)), "manual"))])


class FolderField(QWidget):
    def __init__(self, value: str, placeholder: str, title: str):
        super().__init__()
        self.title = title
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        pick = QPushButton(QIcon.fromTheme("folder"), "")
        pick.setToolTip(tr("Escolher a pasta"))
        pick.clicked.connect(self._pick)
        lay.addWidget(self.edit)
        lay.addWidget(pick)

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, self.title, self.edit.text() or str(Path.home()))
        if d:
            self.edit.setText(d)

    def text(self) -> str:
        return self.edit.text().strip()


# ------------------------------------------------------------------ a janela

class SettingsDialog(QDialog):
    previewed = Signal(object, str, str)      # Aparência: (modo, destaque, esquema) escolhidos, ainda sem gravar
    applied = Signal()               # botão Aplicar: gravado, com a janela ainda aberta
    PAGES = (("status", "Status", "dialog-ok-apply"), ("geral", tr("Geral"), "configure"),
             ("aparencia", tr("Aparência"), "preferences-desktop-color"),
             ("idiomas", tr("Idiomas e legendas"), "preferences-desktop-locale"),
             ("pastas", tr("Pastas"), "folder"), ("abas", tr("Novas abas"), "tab-new"),
             ("contas", tr("Contas e chaves (API)"), "dialog-password"),
             ("traducao", tr("Tradução e transcrição"), "translate"), ("atalhos", tr("Atalhos de teclado"), "input-keyboard"))

    def __init__(self, parent, settings: QSettings, page: str = "status"):
        super().__init__(parent)
        tema.links(self)
        self.settings = settings
        self.setWindowTitle(tr("ApposoFlix — Configurações"))
        self.nav = QListWidget()
        self.nav.setProperty("_kde_side_panel_view", True)     # o estilo do KDE desenha como a lista das Configurações do Sistema
        self.nav.setFrameShape(QFrame.NoFrame)
        self.nav.setIconSize(QSize(22, 22))
        self.nav.setSpacing(2)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = Pages()
        for name, title, icon in self.PAGES:
            item = QListWidgetItem(QIcon.fromTheme(icon, QIcon.fromTheme("configure")), title)
            item.setSizeHint(QSize(0, 36))
            self.nav.addItem(item)
            body = QWidget()
            lay = QVBoxLayout(body)
            lay.setContentsMargins(16, 8, 16, 8)
            lay.setSpacing(12)
            getattr(self, f"_page_{name}")(lay)
            lay.addStretch(1)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(body)
            self.stack.addWidget(scroll)
        self.page_title = QLabel()             # fixo em cima da seção: não rola com ela
        f = self.page_title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setBold(True)
        self.page_title.setFont(f)
        self.page_title.setContentsMargins(16, 12, 16, 4)
        self.nav.currentRowChanged.connect(self._show_page)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        self.apply_btn = bb.button(QDialogButtonBox.Apply)
        self.apply_btn.setText(tr("Aplicar"))
        self.apply_btn.setToolTip(tr("Grava e já passa a valer, sem fechar esta janela"))
        self.apply_btn.clicked.connect(self.apply)
        self.saved_note = QLabel()
        tema.style(self.saved_note, lambda: f"color: {tema.css(GREEN)}; font-weight: bold;")
        self.saved_timer = QTimer(self)
        self.saved_timer.setSingleShot(True)
        self.saved_timer.timeout.connect(self.saved_note.clear)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        # como nas Configurações do Sistema: a lista encosta na borda e vai de cima a baixo; o resto fica à direita
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.page_title)
        right.addWidget(self.stack, 1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(16, 8, 12, 12)
        bottom.addWidget(self.saved_note)
        bottom.addWidget(bb, 1)
        right.addLayout(bottom)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.nav)
        lay.addWidget(line)
        lay.addLayout(right, 1)
        self.compact = None
        self._adapt(940)
        self.setMinimumWidth(min(680, self.screen().availableGeometry().width() - 40))     # cabe tudo sem rolar para o lado
        fit(self, 940, 680)
        self.go(page)
        self.check(online=False)

    NAV, NAV_SLIM, NARROW = 230, 54, 860        # largura da lista de seções: com nome, só ícone, e onde ela encolhe

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt(self.width())

    def _adapt(self, width: int):
        """Janela estreita: a lista de seções fica só com os ícones (nome na dica) para as opções caberem sem corte."""
        compact = width < self.NARROW
        if compact == self.compact:
            return
        self.compact = compact
        self.nav.setFixedWidth(self.NAV_SLIM if compact else self.NAV)
        for i, (_, title, _) in enumerate(self.PAGES):
            item = self.nav.item(i)
            item.setText("" if compact else title)
            item.setToolTip(title if compact else "")
            item.setData(Qt.AccessibleTextRole, title)

    def _show_page(self, i: int):
        self.stack.setCurrentIndex(i)
        self.page_title.setText(self.PAGES[i][1])

    def go(self, page: str):
        self.nav.setCurrentRow([p[0] for p in self.PAGES].index(page))

    # ---------------------------------------------------------------- status

    ROWS = (("opensubtitles", tr("OpenSubtitles (legendas na internet)"), "contas"),
            ("tmdb", tr("TMDB (pôster e informações)"), "contas"),
            ("subdl", tr("SubDL (mais legendas na internet)"), "contas"),
            ("dublagens", tr("MyDubList (animes com dublagem)"), "idiomas"),
            ("ollama", tr("Ollama (tradução no computador)"), "traducao"),
            ("modelo", tr("Modelo de tradução"), "traducao"),
            ("whisper", tr("Transcrição do áudio"), "traducao"),
            ("ocr", tr("Leitura de legenda de imagem"), None),
            ("ffmpeg", tr("ffmpeg (gera os vídeos)"), None),
            ("atualizacoes", tr("GitHub (versões novas do app)"), "geral"))

    def _page_status(self, lay):
        lay.addWidget(note(tr("O que está pronto para usar. Só o ffmpeg é obrigatório; o resto liga recursos extras.")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(2, 1)
        self.marks: dict[str, QLabel] = {}
        self.texts: dict[str, QLabel] = {}
        for r, (key, title, page) in enumerate(self.ROWS):
            mark = QLabel()
            mark.setFixedWidth(22)
            mark.setAlignment(Qt.AlignCenter)
            text = QLabel()
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            name = QLabel(f"<b>{title}</b>")
            grid.addWidget(mark, r, 0)
            grid.addWidget(name, r, 1)
            grid.addWidget(text, r, 2)
            if page:
                b = QToolButton()
                b.setText(tr("Abrir"))
                b.setToolTip(tr("Ir para a seção que ajusta isto"))
                b.clicked.connect(lambda _=False, page=page: self.go(page))
                grid.addWidget(b, r, 3)
            self.marks[key], self.texts[key] = mark, text
            self.set_status(key, "conferindo", tr("conferindo…"))
        lay.addLayout(grid)
        self.check_btn = QPushButton(QIcon.fromTheme("view-refresh"), tr("Conferir tudo agora"))
        self.check_btn.setToolTip(tr("Testa também as contas pela internet (não gasta downloads)"))
        self.check_btn.clicked.connect(lambda: self.check(online=True))
        lay.addWidget(self.check_btn, 0, Qt.AlignLeft)

    def set_status(self, key: str, state: str, text: str):
        mark, color = MARKS[state]
        self.marks[key].setText(mark)
        tema.style(self.marks[key], lambda: f"color: {tema.css(color)}; font-size: 16pt; font-weight: bold;")
        self.marks[key].setAccessibleName({"ok": tr("pronto"), "erro": tr("com problema"), "falta": tr("não configurado")}.get(state, state))
        self.texts[key].setText(text)

    def _stored_accounts(self):
        """Última conferência das contas, sem usar a internet."""
        s = self.settings
        who, key = str(s.value("opensubtitles/conectado", "") or ""), self.key.text().strip()
        if not key:
            self.set_status("opensubtitles", "falta", tr("sem chave"))
        elif who:
            quota = quota_text(s)
            self.set_status("opensubtitles", "ok", (tr("conectado") + (tr(" como {0}", who) if who != "-" else tr(", sem login")))
                            + (f"\n{quota}" if quota else ""))
        else:
            self.set_status("opensubtitles", "falta", tr("chave ainda não conferida"))
        tmdb, when = self.tmdb.text().strip(), str(s.value("tmdb/conferido", "") or "")
        if not tmdb:
            self.set_status("tmdb", "falta", tr("sem chave"))
        elif when and tmdb == tmdb_key(s):
            self.set_status("tmdb", "ok", tr("chave válida · conferida {0}", when))
        else:
            self.set_status("tmdb", "falta", tr("chave ainda não conferida"))
        subdl, when = self.subdl.text().strip(), str(s.value("subdl/conferido", "") or "")
        error = str(s.value("subdl/erro", "") or "")
        same = subdl == str(s.value("subdl/chave", "") or "").strip()
        if not subdl:
            self.set_status("subdl", "falta", tr("sem chave"))
        elif same and error:
            self.set_status("subdl", "erro", error)
        elif same and when:
            self.set_status("subdl", "ok", tr("chave válida · conferida {0}", when))
        else:
            self.set_status("subdl", "falta", tr("chave ainda não conferida"))
        if hasattr(self, "subdl_status"):
            self._show_subdl(error if same else "", bool(subdl and same and when and not error))
        self.set_status("atualizacoes", *config.update_status(s))
        self.set_status("dublagens", *config.dubs_status(s))

    def check(self, online: bool, only: str = ""):
        """only: confere só essa conta ("tmdb"), sem mexer na outra."""
        values = {"model": self.in_use}
        key, user, password, tmdb = (self.key.text().strip(), self.user.text().strip(), self.password.text(),
                                     self.tmdb.text().strip())
        subdl = self.subdl.text().strip()
        logbook.hide_secret(key, user, password, tmdb, subdl)
        self._stored_accounts()
        self.check_btn.setEnabled(False)
        self.tmdb_btn.setEnabled(False)
        self.subdl_btn.setEnabled(False)

        dubs = config.dub_list(self.settings) if online and not only and config.find_dubs(self.settings) else None
        if dubs is not None and not dubs.name:
            dubs = None

        def work():
            out = check_local(values)
            if online and key and not only:
                from .opensubs import OpenSubtitles
                try:
                    client = OpenSubtitles(key)
                    if user and password:
                        client.login(user, password)
                        client.user_info()
                    else:
                        client.check_key()
                    out["_opensubtitles"] = (client, user if client.token else "-")
                except Exception as e:  # noqa: BLE001
                    logbook.problem("conectar ao OpenSubtitles", e)
                    out["_opensubtitles"] = e
            if online and subdl and only in ("", "subdl"):
                from .subdl import SubDL
                try:
                    SubDL(subdl).check_key()
                    out["_subdl"] = subdl
                except Exception as e:  # noqa: BLE001
                    logbook.problem("conferir a chave do SubDL", e)
                    out["_subdl"] = e
            if online and not only:
                from .updates import UpdateError, latest
                try:
                    out["_atualizacoes"] = latest()
                except UpdateError as e:
                    out["_atualizacoes"] = e
            if dubs is not None:
                try:
                    dubs.counts(force=True)
                    out["_dublagens"] = ""
                except Exception as e:  # noqa: BLE001
                    out["_dublagens"] = str(e)
            if online and tmdb and only in ("", "tmdb"):
                from .tmdb import TMDB
                try:
                    TMDB(tmdb).check_key()
                    out["_tmdb"] = tmdb
                except Exception as e:  # noqa: BLE001
                    logbook.problem("conferir a chave do TMDB", e)
                    out["_tmdb"] = e
            return out
        if online:
            if not only:
                self.set_status("atualizacoes", "conferindo", tr("conferindo…"))
            for k, filled in (("opensubtitles", key and not only), ("tmdb", tmdb and only in ("", "tmdb")),
                              ("subdl", subdl and only in ("", "subdl"))):
                if filled:
                    self.set_status(k, "conferindo", tr("conferindo…"))
        self.checking = Check(work)
        self.checking.result.connect(self._checked)
        self.checking.start()

    def _checked(self, out):
        self.check_btn.setEnabled(True)
        self.tmdb_btn.setEnabled(True)
        self.subdl_btn.setEnabled(True)
        if isinstance(out, Exception):
            return
        self._stored_accounts()
        for name, (state, text) in ((k, v) for k, v in out.items() if not k.startswith("_")):
            self.set_status(name, state, text)
        self._show_models(out["_models"])
        r = out.get("_opensubtitles")
        if isinstance(r, Exception):
            self.set_status("opensubtitles", "erro", str(r))
        elif r is not None:
            self._connected(*r)
            self._stored_accounts()
        r = out.get("_tmdb")
        if isinstance(r, Exception):
            self.settings.setValue("tmdb/conferido", "")
            self.set_status("tmdb", "erro", str(r))
            self._show_tmdb(str(r))
        elif r is not None:
            self.settings.setValue("tmdb/chave", r)
            self.settings.setValue("tmdb/conferido", stamp())
            self._show_tmdb()
            self._stored_accounts()
        r = out.get("_atualizacoes")
        if r is not None:
            config.store_update_check(self.settings, r, str(r) if isinstance(r, Exception) else "")
            self.set_status("atualizacoes", *config.update_status(self.settings))
        if "_dublagens" in out:
            config.store_dubs_check(self.settings, out["_dublagens"])
            self.set_status("dublagens", *config.dubs_status(self.settings))
        r = out.get("_subdl")
        if isinstance(r, Exception):
            self.settings.setValue("subdl/conferido", "")
            self.settings.setValue("subdl/chave", self.subdl.text().strip())
            self.settings.setValue("subdl/erro", str(r))
            self._stored_accounts()
        elif r is not None:
            self.settings.setValue("subdl/chave", r)
            self.settings.setValue("subdl/conferido", stamp())
            self.settings.setValue("subdl/erro", "")
            self._stored_accounts()

    # ---------------------------------------------------------------- geral

    def _page_aparencia(self, lay):
        mode, light, dark = config.appearance(self.settings)
        box = Card(tr("Modo de cor"))
        f = QFormLayout(box)
        self.look = QComboBox()
        for data, text in tema.APPEARANCES:
            self.look.addItem(text, data)
        self.look.setCurrentIndex(max(self.look.findData(mode), 0))
        self.look.setToolTip(tr("Igual ao sistema: o app usa as cores do KDE e troca junto com ele, na hora.\n"
                             "Claro ou Escuro: só este app; se o sistema já estiver nesse modo, fica o tema do sistema."))
        f.addRow(tr("Modo de cor:"), self.look)
        times = QHBoxLayout()
        self.light_at, self.dark_at = QTimeEdit(), QTimeEdit()
        for edit, value, default in ((self.light_at, light, "06:00"), (self.dark_at, dark, "18:00")):
            edit.setDisplayFormat("HH:mm")
            t = QTime.fromString(value, "HH:mm")
            edit.setTime(t if t.isValid() else QTime.fromString(default, "HH:mm"))
        times.addWidget(QLabel(tr("claro a partir das")))
        times.addWidget(self.light_at)
        times.addWidget(QLabel(tr("e escuro a partir das")))
        times.addWidget(self.dark_at)
        times.addStretch(1)
        self.times_row = QWidget()
        self.times_row.setLayout(times)
        times.setContentsMargins(0, 0, 0, 0)
        f.addRow("", self.times_row)
        self.look_note = note("")
        f.addRow(self.look_note)
        self.look.currentIndexChanged.connect(self._show_look)
        self._show_look()
        lay.addWidget(box)
        box = Card(tr("Esquema de cores"))
        v = QVBoxLayout(box)
        self.scheme_box = SchemeGallery(config.color_scheme(self.settings))
        self.scheme_note = note("")
        self.scheme_box.picked.connect(self._show_scheme)
        v.addWidget(note(tr("Clique para ver no app. Só fica assim com OK ou Aplicar; Cancelar volta ao que era.")))
        v.addWidget(self.scheme_box)
        v.addWidget(self.scheme_note)
        lay.addWidget(box)
        box = Card(tr("Cor de destaque"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("A cor da seleção nas listas, do botão Processar e das bordas em foco.")))
        row = Flow()
        self.accent_group = QButtonGroup(self)
        self.accent_value = config.accent(self.settings)
        system = QToolButton()
        system.setText(tr("Do esquema"))
        system.setToolTip(tr("A cor de destaque do esquema escolhido acima (ou a do sistema)"))
        system.setCheckable(True)
        system.setProperty("cor", "")
        row.addWidget(system)
        self.accent_group.addButton(system)
        for value, name in tema.ACCENTS:
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(self._swatch(value))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(name)
            b.setAccessibleName(tr("Cor de destaque {0}", name.lower()))
            b.setProperty("cor", value)
            b.setAutoRaise(True)
            row.addWidget(b)
            self.accent_group.addButton(b)
        self.accent_other = QToolButton()
        self.accent_other.setText(tr("Outra…"))
        self.accent_other.setCheckable(True)
        self.accent_other.setToolTip(tr("Escolher qualquer cor"))
        self.accent_other.setProperty("cor", "?")
        row.addWidget(self.accent_other)
        self.accent_group.addButton(self.accent_other)
        v.addLayout(row)
        lay.addWidget(box)
        self._mark_accent()
        self._show_scheme()
        self.accent_group.buttonClicked.connect(self._pick_accent)
        self.preview_timer = QTimer(self, singleShot=True, interval=60)        # setas do teclado na galeria: só a última
        self.preview_timer.timeout.connect(self._preview)
        self.scheme_box.picked.connect(lambda _k: self.preview_timer.start())
        self.look.currentIndexChanged.connect(lambda _i: self.preview_timer.start())
        for edit in (self.light_at, self.dark_at):
            edit.timeChanged.connect(lambda _t: self.preview_timer.start())
        box = Card(tr("Estilo dos controles"))
        f = QFormLayout(box)
        self.style_box = QComboBox()
        have = tema.available_styles()
        system = tema.system_style()
        for data, text in tema.STYLES:
            if data and data not in have:
                continue
            self.style_box.addItem(text + (f" ({system})" if not data and system else ""), data)
        self.style_box.setCurrentIndex(max(self.style_box.findData(config.widget_style(self.settings)), 0))
        self.style_box.setToolTip(tr("O formato de botões, caixas, abas e listas. As cores continuam as do modo de cor."))
        f.addRow(tr("Estilo:"), self.style_box)
        f.addRow(note(tr("Muda na hora, ao clicar em Aplicar. Só aparecem os estilos que existem neste computador.")))
        lay.addWidget(box)

    @staticmethod
    def _swatch(value: str) -> QIcon:
        from PySide6.QtGui import QPainter, QPixmap
        pix = QPixmap(44, 44)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(0, 0, 0, 60))
        p.setBrush(QColor(value))
        p.drawEllipse(3, 3, 38, 38)
        p.end()
        return QIcon(pix)

    def _mark_accent(self):
        known = {b.property("cor"): b for b in self.accent_group.buttons()}
        b = known.get(self.accent_value.lower() if self.accent_value else "") or self.accent_other
        b.setChecked(True)
        if b is self.accent_other:
            self.accent_other.setIcon(self._swatch(self.accent_value))
            self.accent_other.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)

    def _pick_accent(self, button):
        value = button.property("cor")
        if value == "?":
            from PySide6.QtWidgets import QColorDialog
            start = QColor(self.accent_value) if self.accent_value else self.palette().color(self.palette().ColorRole.Highlight)
            color = QColorDialog.getColor(start, self, tr("Cor de destaque"))
            if not color.isValid():
                self._mark_accent()                 # desistiu: volta a marcar a de antes
                return
            value = color.name()
        self.accent_value = value
        self._mark_accent()
        self._preview()

    def _look_choice(self) -> tuple:
        return ((self.look.currentData(), self.light_at.time().toString("HH:mm"), self.dark_at.time().toString("HH:mm")),
                self.accent_value, self.scheme_box.currentData() or "")

    def _preview(self):
        """O app já aparece com as cores escolhidas; só fica assim com OK ou Aplicar."""
        self.previewed.emit(*self._look_choice())

    def _show_scheme(self, *_):
        text = f"{self.scheme_box.about()}. "
        text += (tr("Na miniatura, a versão clara e a escura: vale a do modo de cor escolhido acima.") if self.scheme_box.currentData() else
                 tr("O app muda junto com o tema do KDE."))
        self.scheme_note.setText(text)

    def _show_look(self):
        mode = self.look.currentData()
        self.times_row.setVisible(mode == "horario")
        self.look_note.setText(
            tr("O Plasma também troca entre claro e escuro sozinho pelo horário, para todos os programas (Configurações do "
            "Sistema → Cores e temas → Tema global). Com “Igual ao sistema”, o app acompanha.")
            if mode in ("sistema", "horario") else
            tr("Vale só para este app. Os botões coloridos e os avisos acompanham o tema escolhido."))


    def _page_geral(self, lay):
        s = self.settings
        box = Card(tr("Idioma do aplicativo"))
        f = QFormLayout(box)
        self.app_language = QComboBox()
        for data, text in i18n.CHOICES:
            self.app_language.addItem(tr("Igual ao sistema") if not data else text, data)
        self.app_language.setCurrentIndex(max(self.app_language.findData(str(s.value(i18n.KEY, "") or "")), 0))
        self.app_language.setToolTip(tr("Vale para as janelas, os avisos e a ajuda. Muda quando o aplicativo é reaberto.\n"
                                     "Os idiomas das legendas ficam em Idiomas e legendas."))
        f.addRow(tr("Idioma:"), self.app_language)
        lay.addWidget(box)
        box = Card(tr("Avisos"))
        f = QFormLayout(box)
        self.notify = QComboBox()
        for text, data in config.NOTIFY_CHOICES:
            self.notify.addItem(text, data)
        self.notify.setCurrentIndex(max(self.notify.findData(config.notify_when(s)), 0))
        self.notify.setToolTip(tr("Notificação do sistema quando terminam os vídeos, a tradução, a transcrição\n"
                               "ou a instalação de um modelo."))
        f.addRow(tr("Avisar quando terminar:"), self.notify)
        self.busy_check = QCheckBox(tr("Perguntar antes de continuar se um jogo ou outro programa pesado estiver aberto"))
        self.busy_check.setChecked(config.warn_crowded(s))
        self.busy_check.setToolTip(tr("Antes de cada vídeo, o app mede o uso da placa de vídeo (tradução, transcrição e compressão\n"
                                   "pela placa) ou do processador (compressão pelo processador) e espera a sua resposta.\n"
                                   "Funciona com placas AMD; nas outras, só o processador é medido."))
        f.addRow(self.busy_check)
        self.updates_check = QCheckBox(tr("Procurar uma versão nova do app toda vez que ele abre"))
        self.updates_check.setChecked(config.check_updates(s))
        self.updates_check.setToolTip(tr("Uma pergunta ao GitHub, sem nada seu. Achando uma versão nova, o botão de atualização\n"
                                      "(no canto direito da barra de cima) avisa; nada é instalado sem você pedir. Clicado, ele confere na hora."))
        f.addRow(self.updates_check)
        lay.addWidget(box)
        box = Card(tr("Levar as configurações para outro computador"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("O arquivo leva idiomas, pastas, opções de saída, modelo, avisos, aparência e atalhos. Contas, senhas e chaves "
                         "não entram. Exporta o que está gravado: clique em Aplicar antes, se mudou algo agora.")))
        row = QHBoxLayout()
        for icon, text, fn in (("document-export", tr("Exportar…"), self.export_file), ("document-import", tr("Importar…"), self.import_file)):
            b = QPushButton(QIcon.fromTheme(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(box)

    def export_file(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Exportar configurações"), str(Path.home() / "apposoflix-configuracoes.json"),
                                              tr("Configurações do ApposoFlix (*.json)"))
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(config.export_settings(self.settings), ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, self.windowTitle(), tr("Não deu para gravar o arquivo:\n{0}", e))
            return
        QMessageBox.information(self, self.windowTitle(), tr("Configurações exportadas, sem contas nem chaves."))

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Importar configurações"), str(Path.home()),
                                              tr("Configurações do ApposoFlix (*.json)"))
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if QMessageBox.question(self, self.windowTitle(), tr("Trocar as suas configurações pelas do arquivo?\n\n"
                                    "Contas e chaves continuam como estão. O que você mudou nesta janela e ainda não "
                                    "gravou se perde.")) != QMessageBox.Yes:
                return
            config.import_settings(self.settings, data)
        except (OSError, ValueError) as e:
            reason = tr("o arquivo está danificado") if isinstance(e, json.JSONDecodeError) else e
            QMessageBox.warning(self, self.windowTitle(), tr("Não deu para importar: {0}.", reason))
            return
        self.accept()                       # já está gravado: a janela principal aplica

    # ---------------------------------------------------------------- idiomas

    def _page_idiomas(self, lay):
        s = self.settings
        box = Card(tr("Legendas"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("O primeiro é o principal: a legenda nele vira a padrão do vídeo, e a busca na internet e a coluna "
                         "Status se guiam por ele. A busca segue a ordem da lista.")))
        self.langs = LanguageList(config.subtitle_languages(s))
        v.addWidget(self.langs)
        self.sdh = QCheckBox(tr("Preferir legendas SDH (para surdos: descrevem os sons e dizem quem fala)"))
        self.sdh.setChecked(config.prefer_sdh(s))
        self.sdh.setToolTip(tr("Vale para a legenda padrão dos vídeos abertos a partir de agora e para a recomendada na busca.\n"
                            "Desmarcado: a SDH só é usada quando não há a comum no idioma."))
        v.addWidget(self.sdh)
        self.sync_new = QCheckBox(tr("Sincronizar sozinho as legendas que entram nos vídeos"))
        self.sync_new.setChecked(config.auto_sync(s))
        self.sync_new.setToolTip(tr("Compara cada legenda de arquivo com o vídeo, em segundo plano, e acerta o tempo só quando tem\n"
                                 "certeza. Na dúvida não mexe e avisa na coluna Status."))
        v.addWidget(self.sync_new)
        self.only_mine = QCheckBox(tr("Abrir os vídeos só com as legendas dos meus idiomas marcadas"))
        self.only_mine.setChecked(config.only_my_languages(s))
        self.only_mine.setToolTip(tr("As legendas de dentro do vídeo em outros idiomas abrem desmarcadas (nada é apagado do original;\n"
                                  "dá para marcar de novo). Áudios e legendas de arquivo não mudam. Se o vídeo não tem legenda\n"
                                  "nos seus idiomas, ficam todas. Vale para os vídeos abertos a partir de agora."))
        v.addWidget(self.only_mine)
        lay.addWidget(box)
        box = Card(tr("Áudio e metadados"))
        f = QFormLayout(box)
        self.audio = QComboBox()
        self.audio.addItem(tr("O que já é padrão em cada vídeo"), "")
        for k in config.SUBTITLE_CHOICES:
            self.audio.addItem(lang_text(k), k)
        self.audio.setCurrentIndex(max(self.audio.findData(config.audio_language(s)), 0))
        self.audio.setToolTip(tr("Nos vídeos com mais de um áudio, qual começa tocando. Vale para os vídeos abertos a partir "
                              "de agora;\nsem áudio nesse idioma, fica o que já era padrão."))
        f.addRow(tr("Áudio padrão:"), self.audio)
        self.hear = QCheckBox(tr("Descobrir pelo som o idioma dos áudios sem idioma marcado"))
        self.hear.setChecked(config.detect_language(s))
        self.hear.setToolTip(tr("Ao abrir os vídeos, ouve 6 trechos de cada áudio sem idioma (uns 6 s por vídeo na placa de vídeo,\n"
                             "em segundo plano) e marca o idioma quando tem certeza. Precisa do modelo de transcrição.\n"
                             "Com um jogo aberto, pula. Dá para pedir de novo com o botão direito no áudio."))
        f.addRow("", self.hear)
        self.dubs = QCheckBox(tr("Procurar a dublagem no meu idioma"))
        self.dubs.setChecked(config.find_dubs(s))
        self.dubs.setToolTip(tr("Só para vídeos sem áudio no seu idioma. Diz se a dublagem existe (lista só de animes) e onde assistir, e procura\n"
                             "nas suas bibliotecas e em Downloads outra cópia do mesmo episódio que já tenha esse áudio.\n"
                             "Precisa da chave do TMDB. Nada sobre os seus arquivos é enviado, e o app não baixa áudio."))
        f.addRow("", self.dubs)
        self.clean = QCheckBox(tr("Tirar nomes de grupo e de site do nome das faixas"))
        self.clean.setChecked(config.clean_names(s))
        self.clean.setToolTip(tr("“[Grupo]_CR_AAC” ou “DTS 1509 Kbps” viram o nome do idioma (“Japonês”). Nomes úteis, como “Comentários\n"
                              "do diretor” e “BR Completa”, ficam. Só muda o vídeo que você processar. Vale para os abertos a partir\n"
                              "de agora; a verificação da biblioteca também passa a apontar esses vídeos."))
        f.addRow("", self.clean)
        self.in_place = QCheckBox(tr("Se só mudam as etiquetas, alterar o próprio arquivo (instantâneo)"))
        self.in_place.setChecked(config.tags_in_place(s))
        self.in_place.setToolTip(tr("Vale para MKV, com “Mandar o original para a lixeira” marcado ou no Verificar, quando só mudam idioma,\n"
                                 "nome, padrão ou forçada. Vídeo, áudio e legendas não são tocados, e por isso não vai cópia para a\n"
                                 "lixeira. O app confere o arquivo depois e, se algo não bater, desfaz. Desmarcado: sempre copia."))
        f.addRow("", self.in_place)
        self.series = QCheckBox(tr("Lembrar as escolhas de faixas de cada série"))
        self.series.setChecked(config.remember_choices(s))
        self.series.setToolTip(tr("Quando um episódio fica pronto, o app guarda quais faixas ficaram, os idiomas, os nomes e a padrão. Ao abrir\n"
                               "outros episódios da série, oferece repetir; nada muda sem você clicar. A sincronia não entra."))
        row = QHBoxLayout()
        row.addWidget(self.series)
        row.addStretch(1)
        self.forget_series = QPushButton(tr("Esquecer"))
        self.forget_series.clicked.connect(self._forget_series)
        row.addWidget(self.forget_series)
        f.addRow("", row)
        self._count_series()
        self.meta = QComboBox()
        self.meta.addItem(tr("O mesmo do aplicativo (Português do Brasil)"), "")
        for code, name in config.METADATA_CHOICES:
            self.meta.addItem(name, code)
        self.meta.setCurrentIndex(max(self.meta.findData(str(s.value("idiomas/metadados", "") or "")), 0))
        self.meta.setToolTip(tr("Títulos, sinopses e nomes de episódio do TMDB.\nTambém muda o nome das pastas e arquivos da biblioteca."))
        f.addRow(tr("Metadados (TMDB):"), self.meta)
        lay.addWidget(box)
        lay.addWidget(note(tr("A tradução automática sai no seu idioma principal, se ele for português (Brasil) ou inglês, os dois em que ela foi testada.")))

    def _count_series(self):
        n = choices.count(choices.store_path(self.settings))
        self.forget_series.setText(tr("Esquecer {0} série{1}", n, 's' if n > 1 else '') if n else tr("Nenhuma guardada"))
        self.forget_series.setEnabled(n > 0)

    def _forget_series(self):
        if QMessageBox.question(self, self.windowTitle(), tr("Esquecer as escolhas de faixas guardadas de todas as séries?\n\n"
                                "Os vídeos não mudam.")) == QMessageBox.Yes:
            choices.forget(choices.store_path(self.settings))
            self._count_series()

    # ---------------------------------------------------------------- pastas

    def _page_pastas(self, lay):
        s = self.settings
        self.folders: dict[str, FolderField] = {}

        def field(form, key, label, placeholder):
            w = FolderField(str(s.value(f"pastas/{key}", "") or ""), placeholder, label.rstrip(":"))
            self.folders[key] = w
            form.addRow(label, w)
        box = Card(tr("Programa de mídia"))
        f = QFormLayout(box)
        found = PROGRAMS.get(str(s.value("janela/programa_achado", "") or ""))
        self.media = QComboBox()
        self.media.addItem(tr("Automático ({0} encontrado)", found.name) if found else tr("Automático (nenhum encontrado: Jellyfin)"), "")
        for p in PROGRAMS.values():
            self.media.addItem(tr("Outro ou nenhum") if p.key == "outro" else p.name, p.key)
        self.media.setCurrentIndex(max(self.media.findData(config.media_choice(s)), 0))
        self.media.setToolTip(tr("O programa que mostra os seus vídeos na TV. As pastas são iguais em todos; muda o código do TMDB,\n"
                              "que ajuda o programa a reconhecer a obra. Pastas que já existem não são renomeadas."))
        self.media.currentIndexChanged.connect(self._media_example)
        f.addRow(tr("Organizar para:"), self.media)
        self.media_note = note("")
        f.addRow(self.media_note)
        self._media_example()
        self.nfo = QCheckBox(tr("Gravar junto do vídeo um arquivo .nfo com o código da obra"))
        self.nfo.setChecked(config.write_nfo(s))
        self.nfo.setToolTip(tr("Com o código, o programa de mídia acha a obra certa e baixa ele mesmo pôster e sinopse, mesmo que o nome da\n"
                            "pasta não ajude. Vale para os vídeos processados com a obra identificada no TMDB. Um .nfo que já existe nunca\n"
                            "é trocado. Pôster e sinopse não são gravados: os termos do TMDB não permitem guardá-los."))
        f.addRow("", self.nfo)
        lay.addWidget(box)
        box = Card(tr("Bibliotecas"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("Ao salvar na biblioteca, cada vídeo vai para a biblioteca onde a obra já está ou, se é nova, para "
                         "a do tipo dela. Anime e dorama são reconhecidos pelo TMDB.")))
        self.shelves = ShelfList(config.libraries(s))
        v.addWidget(self.shelves)
        lay.addWidget(box)
        box = Card(tr("Vídeos novos"))
        f = QFormLayout(box)
        self.watch = QCheckBox(tr("Avisar quando chegar um vídeo novo na pasta de downloads"))
        self.watch.setChecked(config.watch_folder(s) is not None)
        self.watch.setToolTip(tr("Com o app aberto, olha a pasta a cada 30 segundos e avisa quando um vídeo termina de baixar, com um botão\n"
                              "para abrir. Ao abrir o app, avisa dos que chegaram enquanto ele estava fechado. Só lê nomes, tamanhos e datas."))
        f.addRow(self.watch)
        field(f, "vigiada", tr("Pasta:"), "Downloads")
        self.folders["vigiada"].setEnabled(self.watch.isChecked())
        self.watch.toggled.connect(self.folders["vigiada"].setEnabled)
        lay.addWidget(box)
        box = Card(tr("Outras pastas"))
        f = QFormLayout(box)
        field(f, "abrir", tr("Começar a abrir em:"), tr("a última pasta usada"))
        field(f, "legendas", tr("Legendas do app:"), tr("pasta interna do app"))
        self.folders["legendas"].edit.setToolTip(tr("Legendas baixadas, traduzidas e geradas pelo áudio, separadas em subpastas.\n"
                                                 "Mudar aqui não move as que já existem."))
        lay.addWidget(box)
        box = Card(tr("Espaço usado pelo app"))
        grid = QGridLayout(box)
        grid.setColumnStretch(0, 1)
        grid.setHorizontalSpacing(16)
        self.space: dict[str, tuple[QLabel, QPushButton]] = {}
        for r, (kind, label) in enumerate(storage.KINDS):
            size, clean = QLabel(), QPushButton(QIcon.fromTheme("edit-clear-all"), tr("Limpar"))
            clean.clicked.connect(lambda _=False, kind=kind: self._clear_space(kind))
            for c, w in enumerate((QLabel(label), size, clean)):
                grid.addWidget(w, r, c)
            self.space[kind] = size, clean
        lay.addWidget(box)
        self._show_space()

    def _media_example(self, *_):
        p = PROGRAMS[self.media.currentData() or config.media_program_auto(self.settings)]
        show, movie = (" " + t % 123 if t else "" for t in (p.show_id, p.movie_id))
        self.media_note.setText(tr("Série (2023){0}/Season 01/Série S01E01.mkv<br>Filme (2011){1}/Filme (2011).mkv", show, movie)
                                + (tr("<br>No Kodi, o código vale a partir da versão 21 e só nos filmes.") if p.key == "kodi" else ""))

    def _show_space(self):
        for kind, (label, button) in self.space.items():
            n, size = storage.usage(self.settings, kind)
            label.setText(tr("{0} · {1} arquivo{2}", small_size(size), n, '' if n == 1 else 's') if n else tr("vazio"))
            button.setEnabled(n > 0)

    def _clear_space(self, kind: str):
        in_use = set()
        if kind == "legendas":
            if getattr(self.parent(), "ai_busy", lambda: False)():
                QMessageBox.information(self, self.windowTitle(), tr("Espere a tradução ou a transcrição terminar."))
                return
            if QMessageBox.question(self, self.windowTitle(), tr("Apagar as legendas guardadas pelo app?\n\nAs que já estão dentro "
                                    "dos vídeos prontos continuam lá, e as dos vídeos abertos agora não são apagadas. Para usar "
                                    "as outras de novo, é preciso baixar (gasta a cota do dia), traduzir ou transcrever "
                                    "outra vez.")) != QMessageBox.Yes:
                return
            in_use = getattr(self.parent(), "subtitles_in_use", set)()
        storage.clear(self.settings, kind, in_use)
        self._show_space()

    # ---------------------------------------------------------------- novas abas

    def _page_abas(self, lay):
        s = self.settings
        lay.addWidget(note(tr("Com que opções de saída uma aba nova começa. As abas com vídeos abertos não mudam.")))
        self.last_used = QRadioButton(tr("As últimas opções que usei"))
        self.always = QRadioButton(tr("Sempre estas:"))
        group = QButtonGroup(self)
        for b in (self.last_used, self.always):
            group.addButton(b)
            lay.addWidget(b)
        box = Card()
        f = QFormLayout(box)
        self.defaults: dict[str, QComboBox] = {}
        for key, label in (("container", tr("Formato:")), ("compress", tr("Comprimir vídeo:")), ("out_mode", tr("Salvar:")),
                           ("name_mode", tr("Nome do arquivo:")), ("title_mode", tr("Título interno:"))):
            combo = QComboBox()
            for text, data in config.output_choices(key):
                if key != "name_mode" or data is not None:         # "Personalizado" precisa de um modelo: só na aba
                    combo.addItem(text, data)
            now = s.value(f"padrao/{key}", s.value(f"saida/{key}"))
            combo.setCurrentIndex(max(next((i for i in range(combo.count()) if str(combo.itemData(i)) == now), 0), 0))
            self.defaults[key] = combo
            f.addRow(label, combo)
        self.default_checks: dict[str, QCheckBox] = {}
        for key, label in (("replace", tr("Mandar o original para a lixeira")),
                           ("trash_subs", tr("Mandar as legendas usadas para a lixeira"))):
            cb = QCheckBox(label)
            cb.setChecked(s.value(f"padrao/{key}", False, type=bool))
            self.default_checks[key] = cb
            f.addRow(cb)
        lay.addWidget(box)
        fixed = s.value("padrao/usar", False, type=bool)
        (self.always if fixed else self.last_used).setChecked(True)
        box.setEnabled(fixed)
        self.always.toggled.connect(box.setEnabled)

    # ---------------------------------------------------------------- contas

    def _page_contas(self, lay):
        s, cfg = self.settings, online_config(self.settings)
        box = Card(tr("OpenSubtitles.com (legendas na internet)"))
        outer = QVBoxLayout(box)
        self._intro = note(tr("Acha legendas prontas, de preferência as feitas para o seu arquivo exato. Precisa de uma <b>chave da API</b>, "
                              "grátis em <a href='{0}'>opensubtitles.com/consumers</a>. Usuário e senha são opcionais: com login a cota diária "
                              "de downloads é maior.",
                              CONSUMERS_URL), links=True)
        outer.addWidget(self._intro)
        self._fields = QWidget()
        f = QFormLayout(self._fields)
        f.setContentsMargins(0, 0, 0, 0)
        self.key = QLineEdit(cfg["api_key"])
        self.key.setPlaceholderText(tr("cole aqui a chave da API"))
        self.key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        f.addRow(tr("Chave da API:"), self.key)
        self.user = QLineEdit(cfg["user"])
        self.user.setPlaceholderText(tr("nome de usuário do site (não o e-mail)"))
        f.addRow(tr("Usuário:"), self.user)
        self.password = QLineEdit(cfg["password"])
        self.password.setEchoMode(QLineEdit.Password)
        f.addRow(tr("Senha:"), self.password)
        self.remember = QCheckBox(tr("Lembrar a senha neste computador"))
        self.remember.setChecked(bool(s.value("opensubtitles/senha", "")))
        self.remember.setToolTip(tr("Fica no arquivo de configurações do ApposoFlix, legível só pela sua conta\n"
                                 "(não é criptografada). Desmarcado: o app pede de novo quando abrir."))
        f.addRow(self.remember)
        outer.addWidget(self._fields)
        self.os_status = QLabel()
        tema.follow_html(self.os_status)
        self.os_status.setWordWrap(True)
        outer.addWidget(self.os_status)
        row = QHBoxLayout()
        self.test_btn = QPushButton(QIcon.fromTheme("network-connect"), tr("Conectar"))
        self.test_btn.setToolTip(tr("Confere a chave e o login agora e mostra a cota de downloads de hoje"))
        self.test_btn.clicked.connect(self.test_login)
        self.change_btn = QPushButton(tr("Trocar chave ou conta…"))
        self.change_btn.clicked.connect(lambda: self._show_fields(True))
        row.addWidget(self.test_btn)
        row.addWidget(self.change_btn)
        row.addStretch()
        outer.addLayout(row)
        lay.addWidget(box)
        self._show_account()

        box = Card(tr("SubDL (mais legendas na internet)"))
        outer_subdl = QVBoxLayout(box)
        self._subdl_intro = QWidget()
        v = QVBoxLayout(self._subdl_intro)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(note(tr("Opcional: “Buscar legendas” procura também no SubDL, que tem legendas que o OpenSubtitles não tem "
                         "(e pacotes da temporada inteira). Chave grátis com uma conta em <a href='https://subdl.com'>subdl.com</a> "
                         "(a senha do site nunca é pedida)."), links=True))
        self.subdl = QLineEdit(str(s.value("subdl/chave", "") or ""))
        self.subdl.setPlaceholderText(tr("cole aqui a chave da API do SubDL"))
        self.subdl.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        f = QFormLayout()
        f.addRow(tr("Chave da API:"), self.subdl)
        v.addLayout(f)
        outer_subdl.addWidget(self._subdl_intro)
        self.subdl_status = QLabel()
        tema.follow_html(self.subdl_status)
        self.subdl_status.setWordWrap(True)
        outer_subdl.addWidget(self.subdl_status)
        row = QHBoxLayout()
        self.subdl_btn = QPushButton(QIcon.fromTheme("network-connect"), tr("Conectar"))
        self.subdl_btn.setToolTip(tr("Confere a chave agora"))
        self.subdl_btn.clicked.connect(self._test_subdl)
        self.subdl_change = QPushButton(tr("Trocar chave…"))
        self.subdl_change.clicked.connect(lambda: self._show_subdl_fields(True))
        row.addWidget(self.subdl_btn)
        row.addWidget(self.subdl_change)
        row.addStretch()
        outer_subdl.addLayout(row)
        lay.addWidget(box)

        from .tmdb import NOTICE
        box = Card(tr("TMDB (pôster e informações, o mesmo que o Jellyfin e outros usam)"))
        v = QVBoxLayout(box)
        self._tmdb_intro = QWidget()
        outer_tmdb, v = v, QVBoxLayout(self._tmdb_intro)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(note(tr("Mostra pôster, sinopse e nome dos episódios, e acerta os nomes das pastas da biblioteca. Chave "
                         "grátis em <a href='https://www.themoviedb.org/settings/api'>themoviedb.org/settings/api</a> "
                         "(serve a “Chave da API” ou o “Token de leitura”)."), links=True))
        self.tmdb = QLineEdit(tmdb_key(s))
        self.tmdb.setPlaceholderText(tr("cole aqui a chave ou o token do TMDB"))
        self.tmdb.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        f = QFormLayout()
        f.addRow(tr("Chave da API:"), self.tmdb)
        v.addLayout(f)
        outer_tmdb.addWidget(self._tmdb_intro)
        self.tmdb_status = QLabel()
        tema.follow_html(self.tmdb_status)
        self.tmdb_status.setWordWrap(True)
        outer_tmdb.addWidget(self.tmdb_status)
        row = QHBoxLayout()
        self.tmdb_btn = QPushButton(QIcon.fromTheme("network-connect"), tr("Conectar"))
        self.tmdb_btn.setToolTip(tr("Confere a chave agora"))
        self.tmdb_btn.clicked.connect(self._test_tmdb)
        self.tmdb_change = QPushButton(tr("Trocar chave…"))
        self.tmdb_change.clicked.connect(lambda: self._show_tmdb_fields(True))
        row.addWidget(self.tmdb_btn)
        row.addWidget(self.tmdb_change)
        row.addStretch()
        outer_tmdb.addLayout(row)
        outer_tmdb.addWidget(note(f"<small>{NOTICE}</small>"))
        lay.addWidget(box)
        self._show_tmdb()

    def _test_subdl(self):
        if not self.subdl.text().strip():
            self._stored_accounts()
            return
        self.subdl_status.setText(tr("Conferindo…"))
        self.check(online=True, only="subdl")

    def _show_subdl_fields(self, on: bool):
        self._subdl_intro.setVisible(on)
        self.subdl_change.setVisible(not on)
        self.subdl_btn.setText(tr("Conectar") if on else tr("Conferir de novo"))

    def _show_subdl(self, error: str, ok: bool):
        when = str(self.settings.value("subdl/conferido", "") or "")
        self.subdl_status.setText(
            tr("<b>{0} Não conectou:</b> {1}", tema.span(RED, '✘'), html.escape(error)) if error else
            tr("<b>{0} Conectado</b><br>Chave válida · conferida {1}", tema.span(GREEN, '✔'), when) if ok else
            tr("Ainda não conferido. Clique em Conectar.") if self.subdl.text().strip() else
            tr("Não conectado. Cole a chave e clique em Conectar."))
        self._show_subdl_fields(not ok)

    def _show_tmdb_fields(self, on: bool):
        self._tmdb_intro.setVisible(on)
        self.tmdb_change.setVisible(not on)
        self.tmdb_btn.setText(tr("Conectar") if on else tr("Conferir de novo"))

    def _show_tmdb(self, error: str = ""):
        key, when = self.tmdb.text().strip(), str(self.settings.value("tmdb/conferido", "") or "")
        ok = bool(key and when and key == tmdb_key(self.settings) and not error)
        self.tmdb_status.setText(
            tr("<b>{0} Não conectou:</b> {1}", tema.span(RED, '✘'), html.escape(error)) if error else
            tr("<b>{0} Conectado</b><br>Chave válida · conferida {1}", tema.span(GREEN, '✔'), when) if ok else
            tr("Ainda não conferido. Clique em Conectar.") if key else tr("Não conectado. Cole a chave e clique em Conectar."))
        self._show_tmdb_fields(not ok)

    def _test_tmdb(self):
        if not self.tmdb.text().strip():
            self._show_tmdb()
            return
        self.tmdb_status.setText(tr("Conferindo…"))
        self.check(online=True, only="tmdb")

    def _show_fields(self, on: bool):
        self._fields.setVisible(on)
        self._intro.setVisible(on)
        self.change_btn.setVisible(not on)
        self.test_btn.setText(tr("Conectar") if on else tr("Conferir de novo"))

    def _show_account(self):
        s = self.settings
        who, quota = str(s.value("opensubtitles/conectado", "") or ""), quota_text(s)
        if who and self.key.text().strip():
            self.os_status.setText(tr("<b>{0} Conectado</b>", tema.span(GREEN, '✔'))
                                   + (tr(" como {0}", who) if who != "-" else tr(" (sem login)")) + (f"<br>{quota}" if quota else ""))
            self._show_fields(False)
        else:
            self.os_status.setText(tr("Não conectado. Preencha e clique em Conectar.") if not self.key.text().strip()
                                   else tr("Ainda não conferido. Clique em Conectar."))
            self._show_fields(True)

    def _connected(self, client, who: str):
        s = self.settings
        s.setValue("opensubtitles/conectado", who)
        remember_quota(s, client)
        SESSION["password"] = self.password.text()
        s.setValue("opensubtitles/chave", self.key.text().strip())
        s.setValue("opensubtitles/usuario", self.user.text().strip())
        self._show_account()

    def test_login(self):
        from .opensubs import OpenSubtitles, OSError_
        key, user = self.key.text().strip(), self.user.text().strip()
        logbook.hide_secret(key, user, self.password.text())
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            client = OpenSubtitles(key)
            if user and self.password.text():
                client.login(user, self.password.text())
                client.user_info()
            else:
                client.check_key()
            self._connected(client, user if client.token else "-")
            self._stored_accounts()
        except OSError_ as e:
            logbook.problem("conectar ao OpenSubtitles", e)
            self.settings.setValue("opensubtitles/conectado", "")
            self.os_status.setText(tr("<b>{0} Não conectou:</b> {1}", tema.span(RED, '✘'), e))
            self.set_status("opensubtitles", "erro", str(e))
            self._show_fields(True)
        finally:
            QApplication.restoreOverrideCursor()

    # ---------------------------------------------------------------- tradução

    def _page_traducao(self, lay):
        self.cfg_t = translate_config(self.settings)
        self.in_use = self.cfg_t["model"]        # só muda em “Usar este”: clicar na linha é só para ver, instalar ou remover
        self.models: dict[str, int] | None = None
        box = Card(tr("Modelo de tradução (Ollama, no seu computador)"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("Basta o recomendado, o mais leve e mais rápido. Nenhum modelo é instalado sem você pedir.")))
        self.model_table = QTableWidget(0, 4)
        self.model_table.setHorizontalHeaderLabels([tr("Modelo"), tr("Tamanho"), tr("Instalado"), tr("Para que serve")])
        self.model_table.verticalHeader().hide()
        self.model_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.model_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.model_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        h = self.model_table.horizontalHeader()
        for c in range(3):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        self.model_table.setWordWrap(True)
        self.model_table.setItemDelegateForColumn(2, StateDelegate(self.model_table))
        self.model_table.setFixedHeight(140)
        self.model_table.currentCellChanged.connect(lambda *_: self._model_hint())
        v.addWidget(self.model_table)
        row = QHBoxLayout()
        self.model_hint = QLabel()
        self.model_hint.setWordWrap(True)
        self.use_btn = QPushButton(QIcon.fromTheme("dialog-ok-apply"), tr("Usar este"))
        self.use_btn.setToolTip(tr("Traduzir com o modelo selecionado"))
        self.use_btn.clicked.connect(self._use_model)
        row.addWidget(self.use_btn)
        self.install_btn = QPushButton(QIcon.fromTheme("download"), tr("Instalar"))
        self.install_btn.clicked.connect(self._install)
        self.remove_btn = QPushButton(QIcon.fromTheme("edit-delete"), tr("Remover…"))
        self.remove_btn.clicked.connect(self._remove_model)
        self.stop_install = QPushButton(QIcon.fromTheme("process-stop"), tr("Parar"))
        self.stop_install.setToolTip(tr("Instalar de novo continua de onde parou"))
        self.stop_install.clicked.connect(lambda: (installer().stop(), self.stop_install.setEnabled(False)))
        row.insertWidget(0, self.model_hint, 1)
        for b in (self.install_btn, self.remove_btn, self.stop_install):
            row.addWidget(b)
        v.addLayout(row)
        self.install_bar = QProgressBar()
        v.addWidget(self.install_bar)
        self.model_error = QLabel()
        self.model_error.setWordWrap(True)
        tema.style(self.model_error, lambda: f"color: {tema.css(RED)};")
        self.model_error.hide()
        v.addWidget(self.model_error)
        installer().progress.connect(self._install_step)
        installer().ended.connect(self._install_ended)
        f = QFormLayout()
        self.tr_review = QComboBox()
        self.tr_review.setToolTip(tr("Segunda passada que relê a tradução com o contexto e corrige gênero, pronomes e\n"
                                  "nomes. No teste com modelos que cabem em 8 GB mudou pouco e demorou bem mais."))
        self.more_models = QCheckBox(tr("Mostrar outros modelos (maiores e mais lentos; não são necessários)"))
        self.more_models.toggled.connect(lambda: self._show_models(self.models))
        v.addWidget(self.more_models)
        self.review_label = QLabel(tr("Revisão:"))
        f.addRow(self.review_label, self.tr_review)
        v.addLayout(f)
        lay.addWidget(box)
        lay.addWidget(self._extras_box())
        self._show_models(None)

    def _extras_box(self) -> Card:
        box = Card(tr("Extras opcionais"))
        v = QVBoxLayout(box)
        v.addWidget(note(tr("Baixados só quando você pede (o modelo de transcrição, na primeira transcrição). Todos podem ser "
                         "removidos aqui, e instalados de novo depois.")))
        t = self.extra_table = QTableWidget(0, 4)
        t.setHorizontalHeaderLabels(["Extra", tr("Tamanho"), tr("Instalado"), tr("Para que serve")])
        t.verticalHeader().hide()
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        h = t.horizontalHeader()
        for c in range(3):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        t.setWordWrap(True)
        t.horizontalHeader().sectionResized.connect(self._fit_extras)
        t.setItemDelegateForColumn(2, StateDelegate(t))
        t.currentCellChanged.connect(lambda *_: self._extra_hint())
        v.addWidget(t)
        row = QHBoxLayout()
        self.extra_hint = QLabel()
        self.extra_hint.setWordWrap(True)
        row.addWidget(self.extra_hint, 1)
        self.extra_install = QPushButton(QIcon.fromTheme("download"), tr("Instalar"))
        self.extra_install.clicked.connect(self._install_extra)
        self.extra_remove = QPushButton(QIcon.fromTheme("edit-delete"), tr("Remover…"))
        self.extra_remove.clicked.connect(self._remove_extra)
        row.addWidget(self.extra_install)
        row.addWidget(self.extra_remove)
        v.addLayout(row)
        self._show_extras()
        return box

    def selected_extra(self) -> str:
        item = self.extra_table.item(self.extra_table.currentRow(), 0)
        return item.data(Qt.UserRole) if item is not None else ""

    def _show_extras(self):
        from . import extras
        picked = self.selected_extra()
        t = self.extra_table
        blocked = t.blockSignals(True)
        t.setRowCount(len(extras.EXTRAS))
        for r, e in enumerate(extras.EXTRAS.values()):
            has = extras.installed(e.key) is not None
            state = ("✔ " + tr("sim") if extras.removable(e.key) else tr("✔ pelo sistema")) if has else tr("não")
            for c, text in enumerate((e.title, small_size(extras.used(e.key) or e.size), state, e.what)):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, e.key)
                t.setItem(r, c, item)
            if e.key == picked or (not picked and r == 0):
                t.selectRow(r)
        t.blockSignals(blocked)
        self._fit_extras()
        self._extra_hint()

    def _fit_extras(self, *_):
        """Altura das linhas pela largura de agora: calculada antes de a janela aparecer, cortava o texto."""
        t = self.extra_table
        t.resizeRowsToContents()
        t.setFixedHeight(t.horizontalHeader().height() + sum(t.rowHeight(r) for r in range(t.rowCount())) + 4)

    def _extra_hint(self):
        from . import extras
        from .models import EXTRA
        key, job = self.selected_extra(), installer().job
        mine = job is not None and job.name.startswith(EXTRA)
        has = bool(key) and extras.installed(key) is not None
        self.extra_install.setVisible(bool(key) and not has and job is None)
        self.extra_remove.setVisible(has and extras.removable(key) and job is None)
        if mine:
            what = extras.EXTRAS[job.name[len(EXTRA):]].title
            self.extra_hint.setText(tr("Removendo {0}…", what) if job.remove else
                                    tr("Baixando <b>{0}</b> ({1}%). Pode fechar esta janela.", what, round(installer().fraction * 100)))
        elif has and not extras.removable(key):
            self.extra_hint.setText(tr("Instalado por fora do app (sistema ou pip): remova pelo programa que instalou."))
        else:
            self.extra_hint.setText("")

    def _install_extra(self):
        from .models import EXTRA
        self.model_error.hide()
        installer().start(EXTRA + self.selected_extra())
        self._extra_hint()
        self._model_hint()

    def _remove_extra(self):
        from . import extras
        from .models import EXTRA
        key = self.selected_extra()
        if getattr(self.parent(), "ai_busy", lambda: False)():
            QMessageBox.information(self, self.windowTitle(), tr("Espere a tradução ou a transcrição terminar."))
            return
        e = extras.EXTRAS[key]
        if QMessageBox.question(self, self.windowTitle(), tr("Remover “{0}” e liberar {1}?\n\nDá para instalar de novo aqui quando quiser.",
                                                             e.title, small_size(extras.used(key)))) != QMessageBox.Yes:
            return
        installer().start(EXTRA + key, remove=True)
        self._extra_hint()

    def _show_models(self, models: dict[str, int] | None):
        from .translate import KNOWN_MODELS, usable_model
        self.in_use = usable_model(self.in_use, models or {})
        picked = self.selected_model()
        review = self.tr_review.currentData() if self.tr_review.count() else self.cfg_t["reviewer"]
        self.models = models
        installed = models or {}
        rows = [(n, size, what) for i, (n, size, what) in enumerate(KNOWN_MODELS)
                if i == 0 or n in installed or n == self.in_use or self.more_models.isChecked()]
        known = {r[0] for r in rows}
        rows += [(n, size, tr("Outro modelo do seu Ollama (não testado aqui)")) for n, size in sorted(installed.items())
                 if n not in known]
        if self.in_use not in {r[0] for r in rows}:
            rows.append((self.in_use, 0, tr("Escolhido antes; não está instalado")))
        if picked not in {r[0] for r in rows}:
            picked = self.in_use
        blocked = self.model_table.blockSignals(True)
        self.model_table.setRowCount(len(rows))
        for r, (name, size, what) in enumerate(rows):
            has = name in installed
            yes = tr("em uso") if name == self.in_use else tr("sim")
            state = tr("não sei") if models is None else f"✔ {yes}" if has else tr("não")
            for c, text in enumerate((name + (tr("  ★ recomendado") if r == 0 else ""),
                                      size_text(installed.get(name) or size) if installed.get(name) or size else "?",
                                      state, what)):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, name)
                self.model_table.setItem(r, c, item)
            if name == picked:
                self.model_table.selectRow(r)
        self.model_table.blockSignals(blocked)
        self.model_table.resizeRowsToContents()
        self.tr_review.clear()
        self.tr_review.addItem(tr("Não revisar"), "")
        # a revisão precisa de um modelo que converse; os translategemma só traduzem
        for name in dict.fromkeys([n for n in installed if not n.startswith("translategemma")]
                                  + ([review] if review and (models is None or review in installed) else [])):
            self.tr_review.addItem(tr("Revisar com {0} (mais lento)", name), name)
        self.tr_review.setCurrentIndex(max(self.tr_review.findData(review or ""), 0))
        for w in (self.review_label, self.tr_review):
            w.setVisible(self.tr_review.count() > 1)
        self._model_hint()

    def selected_model(self) -> str:
        """A linha clicada na tabela (não é o modelo em uso)."""
        item = self.model_table.item(self.model_table.currentRow(), 0)
        return item.data(Qt.UserRole) if item is not None else self.in_use

    def _use_model(self):
        self.in_use = self.selected_model()
        self._show_models(self.models)
        self.check(online=False)

    def _model_hint(self):
        from .models import EXTRA
        name, job = self.selected_model(), installer().job
        if job is not None and job.name.startswith(EXTRA):
            for b in (self.use_btn, self.install_btn, self.remove_btn, self.stop_install, self.install_bar):
                b.setVisible(False)
            self.model_hint.setText(tr("Em uso: <b>{0}</b>.", self.in_use))
            return
        missing = self.models is not None and name not in self.models
        self.use_btn.setVisible(self.models is not None and not missing and job is None and name != self.in_use)
        self.install_btn.setVisible(missing and job is None)
        self.remove_btn.setVisible(self.models is not None and not missing and job is None)
        self.stop_install.setVisible(job is not None and not job.remove)
        self.stop_install.setEnabled(job is not None and not job.stop)
        self.install_bar.setVisible(job is not None and not job.remove)
        if job is not None:
            self.install_bar.setValue(round(installer().fraction * 100))
            self.model_hint.setText(tr("Removendo {0}…", job.name) if job.remove else
                                    tr("Instalando <b>{0}</b>. Pode fechar esta janela: continua em segundo plano.", job.name))
            return
        self.model_hint.setText(tr("Em uso: <b>{0}</b>. ", self.in_use) + (
            tr("O Ollama não respondeu: não dá para saber o que está instalado.") if self.models is None else
            tr("Falta instalar.") if self.in_use not in self.models else ""))

    def _install(self):
        self.model_error.hide()
        installer().start(self.selected_model())
        self._model_hint()

    def _remove_model(self):
        name = self.selected_model()
        if getattr(self.parent(), "ai_busy", lambda: False)():
            QMessageBox.information(self, self.windowTitle(), tr("Espere a tradução terminar para remover um modelo."))
            return
        size = (self.models or {}).get(name, 0)
        if QMessageBox.question(self, self.windowTitle(), tr("Remover o modelo {0} do Ollama e liberar {1}?\n\nOutros programas que usam esse "
                                                             "modelo também ficam sem ele. Para usar de novo, é preciso baixar outra vez.",
                                                             name, size_text(size))) != QMessageBox.Yes:
            return
        self.model_error.hide()
        installer().start(name, remove=True)
        self._model_hint()

    def _install_step(self, name: str, f: float):
        from .models import EXTRA
        if name.startswith(EXTRA):
            self._extra_hint()
        else:
            self.install_bar.setValue(round(f * 100))

    def _install_ended(self, name: str, removed: bool, error: str):
        from .models import EXTRA
        if error and error != "parado":
            self.model_error.setText(f"{name.removeprefix(EXTRA)}: {error}")
            self.model_error.show()
        self._model_hint()
        self._show_extras()
        self.check(online=False)            # a lista e o Status passam a mostrar o que mudou

    # ---------------------------------------------------------------- atalhos

    def _page_atalhos(self, lay):
        lay.addWidget(note(tr("Clique num atalho e aperte as teclas novas. O × deixa a ação sem atalho.")))
        self.keys: dict[str, QKeySequenceEdit] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setColumnStretch(0, 1)
        r, last = 0, ""
        for name, group, label, _default in config.SHORTCUTS:
            if group != last:
                grid.addWidget(QLabel(f"<b>{group}</b>"), r, 0)
                r, last = r + 1, group
            edit = QKeySequenceEdit(QKeySequence(config.shortcut(self.settings, name)))
            edit.setMaximumSequenceLength(1)
            edit.setClearButtonEnabled(True)
            edit.setMinimumWidth(190)
            edit.keySequenceChanged.connect(lambda *_: self._key_conflicts())
            self.keys[name] = edit
            grid.addWidget(QLabel("    " + label), r, 0)
            grid.addWidget(edit, r, 1)
            r += 1
        self.key_warning = QLabel()
        self.key_warning.setWordWrap(True)
        tema.style(self.key_warning, lambda: f"color: {tema.css(RED)};")
        self.key_warning.hide()
        reset = QPushButton(QIcon.fromTheme("edit-undo"), tr("Voltar aos atalhos de fábrica"))
        reset.clicked.connect(lambda: [self.keys[n].setKeySequence(QKeySequence(d)) for n, _, _, d in config.SHORTCUTS])
        lay.addWidget(reset, 0, Qt.AlignLeft)
        lay.addWidget(self.key_warning)
        lay.addLayout(grid)

    def _key_conflicts(self) -> list[str]:
        used: dict[str, list[str]] = {}
        for name, _, label, _ in config.SHORTCUTS:
            text = self.keys[name].keySequence().toString()
            if text:
                used.setdefault(text, []).append(label)
        out = [f"{k}: {tr(' e ').join(f'“{x}”' for x in v)}" for k, v in used.items() if len(v) > 1]
        self.key_warning.setText(tr("Atalho repetido. ") + "; ".join(out))
        self.key_warning.setVisible(bool(out))
        return out

    # ---------------------------------------------------------------- gravar

    def save(self):
        if self._store():
            self.accept()

    def apply(self):
        self.saved_note.clear()
        if not self._store():
            return
        self._stored_accounts()
        self._show_space()                 # a pasta das legendas pode ter mudado
        self.applied.emit()
        self.saved_note.setText(tr("✔ Alterações aplicadas"))
        self.saved_timer.start(4000)

    def _store(self) -> bool:
        """Grava tudo. False: há atalho repetido, nada foi gravado."""
        if self._key_conflicts():
            self.go("atalhos")
            self.stack.currentWidget().ensureWidgetVisible(self.key_warning)
            return False
        s = self.settings
        s.setValue("idiomas/legendas", ", ".join(self.langs.languages()))
        s.setValue(i18n.KEY, self.app_language.currentData())
        s.setValue("idiomas/audio", self.audio.currentData())
        s.setValue("idiomas/sdh", self.sdh.isChecked())
        s.setValue("idiomas/descobrir_audio", self.hear.isChecked())
        s.setValue("idiomas/dublagem", self.dubs.isChecked())
        s.setValue("idiomas/limpar_nomes", self.clean.isChecked())
        s.setValue("saida/so_etiquetas", self.in_place.isChecked())
        s.setValue("legendas/sincronizar", self.sync_new.isChecked())
        s.setValue("legendas/so_meus_idiomas", self.only_mine.isChecked())
        s.setValue("avisos/fim", self.notify.currentData())
        s.setValue("avisos/ocupado", self.busy_check.isChecked())
        s.setValue("avisos/atualizacoes", self.updates_check.isChecked())
        s.setValue("aparencia/modo", self.look.currentData())
        s.setValue("aparencia/estilo", self.style_box.currentData() or "")
        s.setValue("aparencia/destaque", self.accent_value)
        s.setValue("aparencia/esquema", self.scheme_box.currentData() or "")
        s.setValue("aparencia/claro", self.light_at.time().toString("HH:mm"))
        s.setValue("aparencia/escuro", self.dark_at.time().toString("HH:mm"))
        s.setValue("idiomas/metadados", self.meta.currentData())
        s.setValue("pastas/programa", self.media.currentData())
        s.setValue("pastas/nfo", self.nfo.isChecked())
        s.setValue("pastas/vigiar", self.watch.isChecked())
        s.setValue("idiomas/lembrar_series", self.series.isChecked())
        config.save_libraries(s, self.shelves.shelves())
        for key, w in self.folders.items():
            s.setValue(f"pastas/{key}", w.text())
        s.setValue("padrao/usar", self.always.isChecked())
        if self.always.isChecked():
            for key, combo in self.defaults.items():
                s.setValue(f"padrao/{key}", str(combo.currentData()))
            for key, cb in self.default_checks.items():
                s.setValue(f"padrao/{key}", cb.isChecked())
        if self.key.text().strip() != str(s.value("opensubtitles/chave", "") or "") or \
                self.user.text().strip() != str(s.value("opensubtitles/usuario", "") or ""):
            s.setValue("opensubtitles/conectado", "")     # mudou a conta: conferir de novo
        if self.tmdb.text().strip() != tmdb_key(s):
            s.setValue("tmdb/conferido", "")
        s.setValue("tmdb/chave", self.tmdb.text().strip())
        if self.subdl.text().strip() != str(s.value("subdl/chave", "") or "").strip():
            s.setValue("subdl/conferido", "")     # chave nova: conferir de novo
            s.setValue("subdl/erro", "")
        s.setValue("subdl/chave", self.subdl.text().strip())
        s.setValue("opensubtitles/chave", self.key.text().strip())
        s.setValue("opensubtitles/usuario", self.user.text().strip())
        SESSION["password"] = self.password.text()
        s.setValue("opensubtitles/senha", self.password.text() if self.remember.isChecked() else "")
        s.setValue("traducao/modelo", self.in_use)
        s.setValue("traducao/revisao", self.tr_review.currentData() or "")
        for name, _, _, default in config.SHORTCUTS:
            text = self.keys[name].keySequence().toString()
            if text == QKeySequence(default).toString():
                s.remove(f"atalhos/{name}")               # igual ao de fábrica: segue o de fábrica
            else:
                s.setValue(f"atalhos/{name}", text)
        s.sync()
        try:
            os.chmod(s.fileName(), 0o600)
        except OSError:
            pass
        return True
