"""Etapas demoradas: quanto já andou, há quanto tempo e quanto falta. O texto muda a cada segundo, para dar para ver que não travou."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .i18n import tr


def duration(seconds: float) -> str:
    """"40 s", "1 min 20 s", "12 min", "5 h 10 min"."""
    s = max(0, round(seconds))
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m >= 60:
        return f"{m // 60} h" + (f" {m % 60:02d} min" if m % 60 else "")
    return f"{m} min" + (f" {s:02d} s" if s and m < 5 else "")


def about(seconds: float) -> str:
    """Para estimativas: acima de uma hora, de 5 em 5 minutos (mais que isso seria falsa precisão)."""
    return duration(round(seconds / 300) * 300 if seconds >= 3600 else round(seconds / 60) * 60 if seconds >= 300 else seconds)


@dataclass
class Step:
    doing: str                            # "transcrevendo", "traduzindo"…
    fraction: float = -1.0                # menor que 0: esta etapa não tem porcentagem
    started: float = field(default_factory=time.monotonic)
    measured: float = 0.0                 # quando a porcentagem mudou pela última vez
    long: bool = False                    # leva horas: o ritmo já vale com 1% e 1 minuto
    guess: float = 0.0                    # segundos que deve levar ao todo, enquanto o ritmo ainda não diz nada

    def advance(self, fraction: float, now: float | None = None) -> None:
        if fraction != self.fraction:
            self.fraction, self.measured = fraction, time.monotonic() if now is None else now

    def left(self, now: float | None = None) -> float | None:
        """Segundos que faltam, pelo ritmo até a última medida; None se ainda não dá para dizer."""
        now = time.monotonic() if now is None else now
        spent = self.measured - self.started
        if (self.fraction < 0.1 or spent < 2) and not (self.long and self.fraction >= 0.01 and spent >= 60):
            rest = self.guess - (now - self.started)
            return rest if rest >= 3 else None
        return max(0.0, spent / self.fraction - (now - self.started))

    def time_text(self, now: float | None = None) -> str:
        now = time.monotonic() if now is None else now
        left = self.left(now)
        if left is None:
            return tr("há {0}", duration(now - self.started))
        return tr("faltam cerca de {0}", about(left)) if left >= 3 else tr("quase no fim, há {0}", duration(now - self.started))

    def text(self, now: float | None = None) -> str:
        percent = f" {self.fraction * 100:.0f}%" if self.fraction >= 0 else ""
        return f"{self.doing}…{percent} · {self.time_text(now)}"
