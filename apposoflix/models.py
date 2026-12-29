"""Instala e remove modelos do Ollama e os extras (extras.py) em segundo plano. Continua com a janela de Configurações fechada."""
from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from .i18n import tr
from . import logbook

EXTRA = "extra:"              # nome do trabalho para um extra (extras.EXTRAS), não um modelo do Ollama


class _Job(QThread):
    progress = Signal(str, float)

    def __init__(self, name: str, remove: bool):
        super().__init__()
        self.name, self.remove, self.stop, self.error = name, remove, False, ""

    def run(self):
        from .translate import delete_model, pull_model
        try:
            if self.name.startswith(EXTRA):              # extras.py: modelo do whisper
                from . import extras
                key = self.name[len(EXTRA):]
                if self.remove:
                    extras.remove(key)
                else:
                    extras.install(key, lambda f: self.progress.emit(self.name, f), lambda: self.stop)
            elif self.remove:
                delete_model(self.name)
            else:
                pull_model(self.name, lambda f: self.progress.emit(self.name, f), lambda: self.stop)
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            if self.stop:
                self.error = "parado"
            else:
                logbook.problem("modelos e extras", e)


class Installer(QObject):
    """Um modelo por vez."""
    progress = Signal(str, float)            # modelo, 0–1
    ended = Signal(str, bool, str)           # modelo, era para remover?, erro ("" = deu certo)

    def __init__(self):
        super().__init__()
        self.job: _Job | None = None
        self.fraction = 0.0

    def running(self) -> bool:
        return self.job is not None

    def start(self, name: str, remove: bool = False) -> None:
        if self.job is None:
            self.fraction = 0.0
            self.job = _Job(name, remove)
            self.job.progress.connect(self._step)
            self.job.finished.connect(self._ended)
            self.job.start()

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop = True

    def _step(self, name: str, f: float):
        self.fraction = f
        self.progress.emit(name, f)

    def _ended(self):
        job, self.job = self.job, None
        job.wait()
        self.ended.emit(job.name, job.remove, job.error)
        job.deleteLater()


_installer: Installer | None = None


def installer() -> Installer:
    global _installer
    if _installer is None:
        _installer = Installer()
    return _installer
