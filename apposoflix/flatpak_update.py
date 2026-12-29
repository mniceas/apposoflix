"""Atualiza o Flatpak de dentro dele, pelo portal do Flatpak (org.freedesktop.portal.Flatpak): o app só pede, quem baixa, confere a
assinatura e instala é o sistema. Não precisa de permissão nova; precisa que o app tenha vindo de um pacote ligado ao repositório
(flatpak build-bundle --repo-url, ver tools/empacotar.sh). A cópia que está aberta continua a antiga até o app ser reaberto."""
from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import SLOT, QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

from .i18n import clean_env, tr

APP_ID = "io.github.mniceas.ApposoFlix"
NAME, PATH = "org.freedesktop.portal.Flatpak", "/org/freedesktop/portal/Flatpak"
MONITOR = NAME + ".UpdateMonitor"
RUNNING, EMPTY, DONE, FAILED = range(4)              # status do sinal Progress
ASK = 10 * 60 * 1000                                 # o sistema pode perguntar à pessoa se o app pode se atualizar


class PortalUpdate(QObject):
    progress = Signal(float)
    done = Signal(str)                               # "" = instalado; senão o motivo

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bus = QDBusConnection.sessionBus()
        self.monitor = ""
        self.over = False

    def _call(self, path: str, interface: str, method: str, *args) -> QDBusMessage:
        m = QDBusMessage.createMethodCall(NAME, path, interface, method)
        m.setArguments(list(args))
        return m

    def start(self):
        reply = self.bus.call(self._call(PATH, NAME, "CreateUpdateMonitor", {"handle_token": f"apposoflix{os.getpid()}"}))
        if reply.type() != QDBusMessage.ReplyMessage or not reply.arguments():
            self._finish(reply.errorMessage() or tr("o portal do Flatpak não respondeu"))
            return
        handle = reply.arguments()[0]
        self.monitor = handle.path() if hasattr(handle, "path") else str(handle)
        self.bus.connect(NAME, self.monitor, MONITOR, "Progress", self, SLOT("_moved(QVariantMap)"))
        self.watcher = QDBusPendingCallWatcher(self.bus.asyncCall(self._call(self.monitor, MONITOR, "Update", "", {}), ASK), self)
        self.watcher.finished.connect(self._asked)

    @Slot(QDBusPendingCallWatcher)
    def _asked(self, watcher):
        if watcher.isError():
            self._finish(watcher.error().message() or tr("o sistema recusou a atualização"))

    @Slot("QVariantMap")                               # como QDBusMessage, o PySide entrega um QDBusArgument que não se lê
    def _moved(self, info):
        status = int(info.get("status", RUNNING))
        if status == RUNNING:
            n = max(1, int(info.get("n_ops", 1)))
            self.progress.emit(min(1.0, (int(info.get("op", 0)) + int(info.get("progress", 0)) / 100) / n))
        elif status == DONE:
            self._finish("")
        elif status == EMPTY:
            self._finish(tr("o repositório não tem versão nova"))
        else:
            self._finish(str(info.get("error_message") or info.get("error") or tr("o Flatpak não conseguiu atualizar")))

    def _finish(self, error: str):
        if self.over:
            return
        self.over = True
        self.close()
        self.done.emit(error)

    def close(self):
        if self.monitor:
            self.bus.disconnect(NAME, self.monitor, MONITOR, "Progress", self, SLOT("_moved(QVariantMap)"))
            self.bus.asyncCall(self._call(self.monitor, MONITOR, "Close"))
            self.monitor = ""


def per_user(info: str = "/.flatpak-info") -> bool:
    """Instalado só para este usuário? (O Discover instala para o sistema todo, e a cópia do usuário continuaria abrindo.)"""
    try:
        with open(info, encoding="utf-8") as f:
            path = next((line.split("=", 1)[1].strip() for line in f if line.startswith("app-path=")), "")
    except OSError:
        return False
    return bool(path) and not path.startswith("/var/lib/flatpak/")


def reopen() -> None:
    """Abre a versão que acabou de ser instalada; quem chama fecha esta."""
    subprocess.Popen(["flatpak-spawn", "--latest-version", "apposoflix"], start_new_session=True, env=clean_env(),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
