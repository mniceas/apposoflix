"""Painel da versão nova, embaixo do botão de atualizar: as novidades, e atualizar sem sair do app (ver updates.py)."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser, QToolButton, QVBoxLayout, QWidget

from .i18n import clean_env, tr
from . import __version__, flatpak_update, logbook, tema, updates


class Getter(QThread):
    """Baixa (e, no RPM, instala) fora da janela."""
    progress = Signal(float)
    done = Signal(object, str)            # Path|None, erro

    def __init__(self, asset: updates.Asset, folder: Path, kind: str):
        super().__init__()
        self.asset, self.folder, self.kind = asset, folder, kind
        self.stop = False

    def run(self):
        try:
            path = updates.download(self.asset, self.folder, self.progress.emit, lambda: self.stop)
        except updates.UpdateError as e:
            self.done.emit(None, str(e))
            return
        except Exception as e:  # noqa: BLE001
            logbook.problem("baixar a versão nova", e)
            self.done.emit(None, str(e))
            return
        if self.kind == "rpm":
            try:
                r = subprocess.run(updates.install_command(path), capture_output=True, text=True, timeout=900)
            except (OSError, subprocess.TimeoutExpired) as e:
                self.done.emit(path, tr("não deu para instalar: {0}", e))
                return
            if r.returncode != 0:
                why = tr("a senha não foi dada") if r.returncode in (126, 127) else (r.stderr.strip().splitlines() or ["erro"])[-1]
                self.done.emit(path, tr("não instalou ({0})", why))
                return
        self.done.emit(path, "")


def downloads_folder() -> Path:
    where = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    return Path(where) if where else Path.home() / "Downloads"


def clean_notes(text: str) -> str:
    """As novidades da release para o painel: sem a abertura (imagem, lema, avisos para quem vem de versões antigas), que só interessa
    no GitHub, nem as instruções de instalar e os SHA-256 do fim."""
    text = re.split(r"(?m)^## (?:Instalar|Install|SHA-256)\b", text)[0]
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\A\s*\*[^*\n]+\*\s*\n", "", text)
    first = re.search(r"(?m)^## ", text)
    if first:
        text = text[first.start():]
    return re.sub(r"(?m)^## ", "### ", text).strip()


class UpdatePanel(QWidget):
    """Painel que desce do botão de atualizar, dentro da janela. Clicar fora, × ou Esc fecha; o download continua, com o andamento
    no botão. O próprio widget cobre a janela inteira, transparente, só para receber o clique de fora."""
    WIDTH, HEIGHT = 480, 560
    reopen = Signal()                     # instalada: fechar esta e abrir a nova
    moved = Signal()                      # o andamento mudou, ou a versão foi pulada: o botão da barra se redesenha

    def __init__(self, parent, release: updates.Release, settings, kind: str | None = None, button=None):
        super().__init__(parent)
        self.release, self.settings, self.button = release, settings, button
        self.kind = kind or updates.how_installed()
        self.asset = updates.pick(release, self.kind) if self.kind != "source" else None
        self.getter: Getter | None = None
        self.portal: flatpak_update.PortalUpdate | None = None
        self.path: Path | None = None     # plano B do Flatpak: pacote já baixado e conferido
        self.installed = False
        self.fraction = 0.0
        self.box = QFrame(self)
        self.box.setObjectName("atualizar")
        tema.style(self.box, lambda: f"#atualizar {{ background: palette(window); border: 1px solid {tema.css('positive')}; border-radius: 8px; }}")
        lay = QVBoxLayout(self.box)
        lay.setContentsMargins(16, 12, 12, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.title = title = QLabel(tr("Versão {0} disponível", release.version))
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        title.setFont(font)
        close = QToolButton()
        close.setIcon(QIcon.fromTheme("window-close"))
        close.setAutoRaise(True)
        close.setToolTip(tr("Fechar"))
        close.setAccessibleName(tr("Fechar"))
        close.clicked.connect(self.hide)
        top.addWidget(title, 1)
        top.addWidget(close)
        lay.addLayout(top)
        self.have = QLabel(tr("Você tem a {0}.", __version__))
        lay.addWidget(self.have)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notes.setMarkdown(clean_notes(release.notes) or tr("A release não tem notas."))
        lay.addWidget(self.notes, 1)
        self.how = QLabel(self._how_text())
        self.how.setWordWrap(True)
        lay.addWidget(self.how)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.go = QPushButton(tr("Atualizar agora"))
        self.go.setMinimumHeight(38)
        self.go.setEnabled(self.asset is not None)
        self.go.clicked.connect(self.start)
        tema.style(self.go, lambda: tema.button("positive"))
        lay.addWidget(self.go)
        row = QHBoxLayout()
        self.web = QPushButton(tr("Ver no GitHub"))
        self.web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(release.url)))
        self.pass_btn = QPushButton(tr("Pular esta versão"))
        self.pass_btn.setToolTip(tr("O botão deixa de chamar a atenção para esta versão; a próxima avisa de novo"))
        self.pass_btn.clicked.connect(self.skip)
        row.addWidget(self.web, 1)
        row.addWidget(self.pass_btn, 1)
        lay.addLayout(row)
        tema.links(self.box)
        self.hide()

    # lugar na janela

    def open(self):
        self.place()
        self.show()
        self.raise_()
        self.go.setFocus()

    def place(self):
        """Embaixo do botão, encostado na direita dele, sem sair da janela."""
        area = self.parentWidget().rect()
        self.setGeometry(area)
        right, top = area.right() - 6, 6
        if self.button is not None and self.button.isVisible():
            corner = self.button.mapTo(self.parentWidget(), self.button.rect().bottomRight())
            right, top = min(right, corner.x()), corner.y() + 6
        w = min(self.WIDTH, area.width() - 12)
        h = min(self.HEIGHT, area.height() - top - 8)
        self.box.setGeometry(max(6, right - w), top, w, h)

    def mousePressEvent(self, e):
        self.hide()                       # clicou fora do quadro
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)

    # atualizar

    def _how_text(self) -> str:
        if self.kind == "source":
            return tr("Você está rodando pelo código-fonte: atualize com git pull (ou baixe a release pelo GitHub).")
        if self.asset is None:
            return tr("Esta release não tem o pacote para o seu jeito de instalar: veja no GitHub.")
        size = f"{self.asset.size / 1e6:.0f} MB" if self.asset.size else tr("alguns MB")
        if self.kind == "flatpak":
            return tr("Baixa e instala aqui mesmo. Na primeira vez, o sistema pode perguntar se o app pode se atualizar.")
        return tr("Baixa o pacote ({0}), confere e instala. O sistema pede a senha de administrador.", size)

    def running(self) -> bool:
        return self.getter is not None or self.portal is not None

    def label(self) -> str:
        """O que o botão da barra mostra."""
        if self.installed:
            return tr("Reiniciar o aplicativo")
        if self.running():
            return tr("Instalando…") if (self.kind == "rpm" or self.portal) and self.fraction >= 1 else tr("Baixando… {0:.0f}%", self.fraction * 100)
        return tr("Instalar a {0}", self.release.version) if self.path else tr("Atualizar para a {0}", self.release.version)

    def skip(self):
        self.settings.setValue("atualizacoes/pular", self.release.version)
        self.hide()
        self.moved.emit()

    def start(self):
        if self.installed:
            self.reopen.emit()
            return
        if self.path is not None and self.path.exists():
            self._hand_over()
            return
        if self.asset is None or self.running():
            return
        self.path, self.fraction = None, 0.0
        self.notes.setFocus()             # senão o foco pula para "Ver no GitHub", que acende como se fosse a ação principal
        self.go.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        self.how.setText(tr("Baixando… Pode fechar este painel e continuar usando o app."))
        if self.kind == "flatpak":
            self.portal = flatpak_update.PortalUpdate(self)
            self.portal.progress.connect(self._progress)
            self.portal.done.connect(self._portal_done)
            self.portal.start()
        else:
            self._download()
        self.moved.emit()

    def _download(self):
        self.getter = Getter(self.asset, downloads_folder(), self.kind)
        self.getter.progress.connect(self._progress)
        self.getter.done.connect(self._done)
        self.getter.start()

    def _portal_done(self, error: str):
        if self.portal is None:
            return
        self.portal.deleteLater()
        self.portal = None
        if error:                         # cópia ainda sem o repositório, permissão nova, resposta "não"…: baixa o pacote
            logbook.log.warning("atualizar pelo portal: %s", error)
            self.fraction = 0.0
            self.bar.setValue(0)
            self._download()
        else:
            self._ready()
        self.moved.emit()

    def _ready(self):
        self.installed = True
        self.bar.hide()
        self.how.setText(tr("A {0} está instalada. Reinicie o aplicativo para usá-la.", self.release.version))
        self.go.setText(tr("Reiniciar o aplicativo"))
        self.title.setText(tr("Versão {0} instalada", self.release.version))
        self.have.setText(tr("Esta janela ainda é a {0}.", __version__))
        self.go.setEnabled(True)
        self.pass_btn.hide()

    def _progress(self, f: float):
        whole = int(f * 100)
        if whole != self.bar.value():     # o download avisa a cada 64 KB
            self.fraction = f
            self.bar.setValue(whole)
            if f >= 1 and self.kind == "rpm":
                self.how.setText(tr("Instalando… O sistema pede a senha de administrador."))
            self.moved.emit()

    def _done(self, path, error: str):
        if self.getter is None:
            return
        self.getter.wait()
        self.getter = None
        self.bar.hide()
        self.go.setEnabled(self.asset is not None)
        if error:
            self.how.setText(tr("Não deu: {0}.", error) + (tr("\nO pacote ficou em {0}.", path) if path else ""))
        elif self.kind == "flatpak":
            self.path = path
            self._hand_over()
        else:
            self._ready()
        self.moved.emit()
        if error and self.isHidden():
            self.open()                   # fechou o painel durante o download: o erro não pode passar em branco

    def _hand_over(self):
        """Plano B do Flatpak: um comando para colar. O Discover não serve: ele não atualiza um app já instalado por pacote, e, se a
        cópia é só do usuário, instala outra para o sistema todo e a antiga continua abrindo. A cópia do sistema vira do usuário:
        essa se atualiza daqui, sem senha."""
        command = f'flatpak install --user -y "{self.path}"'
        if not flatpak_update.per_user():
            command += f" && flatpak uninstall --system -y {flatpak_update.APP_ID}"
        QGuiApplication.clipboard().setText(command)
        self.how.setText(tr("Desta vez não deu para instalar daqui. O pacote já foi baixado e conferido: abra o terminal, cole o comando (já "
                            "está copiado) e depois feche e abra o ApposoFlix. As configurações ficam.\n{0}",
                            command))
        self.go.setText(tr("Copiar o comando de novo"))

    def shutdown(self):
        """O app vai fechar: para o download (o pedaço baixado não fica)."""
        if self.getter is not None:
            self.getter.stop = True
            self.getter.wait(3000)
        if self.portal is not None:
            self.portal.close()


def reopen(kind: str) -> None:
    """Abre a versão instalada (ou esta mesma, do código-fonte); quem chama já está fechando a atual."""
    if kind == "flatpak":
        flatpak_update.reopen()
    else:
        command = [sys.executable, "-m", "apposoflix"] if kind == "source" else ["apposoflix"]
        subprocess.Popen(command, start_new_session=True, env=clean_env(), cwd=Path(__file__).parents[1] if kind == "source" else None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
