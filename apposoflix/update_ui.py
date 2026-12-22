"""Janela "Nova versão": as novidades da release, e atualizar sem sair do app (ver updates.py)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QTextBrowser,
                               QVBoxLayout)
from .dialogos import MessageBox as QMessageBox, fit, header   # janelas de aviso centralizadas

from . import __version__, logbook, tema, updates

APP = "ApposoFlix"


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
                self.done.emit(path, f"não deu para instalar: {e}")
                return
            if r.returncode != 0:
                why = "a senha não foi dada" if r.returncode in (126, 127) else (r.stderr.strip().splitlines() or ["erro"])[-1]
                self.done.emit(path, f"não instalou ({why})")
                return
        self.done.emit(path, "")


def downloads_folder() -> Path:
    where = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    return Path(where) if where else Path.home() / "Downloads"


class UpdateDialog(QDialog):
    def __init__(self, parent, release: updates.Release, settings, kind: str | None = None):
        super().__init__(parent)
        tema.links(self)
        self.release, self.settings = release, settings
        self.kind = kind or updates.how_installed()
        self.asset = updates.pick(release, self.kind) if self.kind != "source" else None
        self.getter: Getter | None = None
        self.setWindowTitle(f"Nova versão do {APP}")
        fit(self, 640, 620)
        lay = QVBoxLayout(self)
        header(lay, "system-software-update", f"Versão {release.version} disponível", f"Você tem a {__version__}.")
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(release.notes or "A release não tem notas.")
        lay.addWidget(notes, 1)
        self.how = QLabel(self._how_text())
        self.how.setWordWrap(True)
        lay.addWidget(self.how)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        self.go = QPushButton("Atualizar agora")
        self.go.setDefault(True)
        self.go.setEnabled(self.asset is not None)
        self.go.clicked.connect(self.start)
        web = QPushButton("Ver no GitHub")
        web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(release.url)))
        skip = QPushButton("Pular esta versão")
        skip.setToolTip("Não avisa mais desta versão; a próxima avisa de novo")
        skip.clicked.connect(self.skip)
        self.later = QPushButton("Agora não")
        self.later.clicked.connect(self.reject)
        row.addStretch(1)
        for b in (self.go, web, skip, self.later):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

    def _how_text(self) -> str:
        if self.kind == "source":
            return "Você está rodando pelo código-fonte: atualize com git pull (ou baixe a release pelo GitHub)."
        if self.asset is None:
            return "Esta release não tem o pacote para o seu jeito de instalar: veja no GitHub."
        size = f"{self.asset.size / 1e6:.0f} MB" if self.asset.size else ""
        if self.kind == "flatpak":
            return (f"Baixa o pacote Flatpak ({size}) para Downloads, confere o SHA-256 da release e abre o instalador do sistema: "
                    "lá é só clicar em Instalar. Depois feche e abra o app de novo.")
        return (f"Baixa o pacote RPM ({size}), confere o SHA-256 da release e instala com o dnf: o sistema pede a senha de "
                "administrador. Depois feche e abra o app de novo.")

    def skip(self):
        self.settings.setValue("atualizacoes/pular", self.release.version)
        self.reject()

    def start(self):
        if self.asset is None or self.getter is not None:
            return
        self.go.setEnabled(False)
        self.bar.show()
        self.how.setText("Baixando…")
        self.getter = Getter(self.asset, downloads_folder(), self.kind)
        self.getter.progress.connect(lambda f: self.bar.setValue(int(f * 100)))
        self.getter.done.connect(self._done)
        self.getter.start()

    def _done(self, path, error: str):
        self.getter.wait()
        self.getter = None
        self.bar.hide()
        if error:
            self.how.setText(f"Não deu: {error}." + (f"\nO pacote ficou em {path}." if path else ""))
            self.go.setEnabled(self.asset is not None)
            return
        if self.kind == "flatpak":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            self.how.setText(f"Pacote baixado e conferido: {path}\nNa janela do instalador, clique em Instalar. Depois feche e "
                             "abra o ApposoFlix de novo. Se o instalador não abrir, dê dois cliques no arquivo.")
        else:
            self.how.setText("Instalado. Feche e abra o ApposoFlix de novo para usar a versão nova.")
        self.later.setText("Fechar")

    def reject(self):
        if self.getter is not None:
            if QMessageBox.question(self, APP, "Parar o download?") != QMessageBox.Yes:
                return
            self.getter.stop = True
            self.getter.wait()
            self.getter = None
        super().reject()
