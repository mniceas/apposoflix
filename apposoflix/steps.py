"""Etapas demoradas: quanto já andou, há quanto tempo e quanto falta. O texto muda a cada segundo, para dar para ver que não travou."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


def duration(seconds: float) -> str:
    """"40 s", "1 min 20 s", "12 min"."""
    s = max(0, round(seconds))
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    return f"{m} min" + (f" {s:02d} s" if s and m < 5 else "")


@dataclass
class Step:
    doing: str                            # "transcrevendo", "traduzindo"…
    fraction: float = -1.0                # menor que 0: esta etapa não tem porcentagem
    started: float = field(default_factory=time.monotonic)
    measured: float = 0.0                 # quando a porcentagem mudou pela última vez

    def advance(self, fraction: float, now: float | None = None) -> None:
        if fraction != self.fraction:
            self.fraction, self.measured = fraction, time.monotonic() if now is None else now

    def left(self, now: float | None = None) -> float | None:
        """Segundos que faltam, pelo ritmo até a última medida; None se ainda não dá para dizer."""
        now = time.monotonic() if now is None else now
        spent = self.measured - self.started
        if self.fraction < 0.1 or spent < 2:
            return None
        return max(0.0, spent / self.fraction - (now - self.started))

    def time_text(self, now: float | None = None) -> str:
        now = time.monotonic() if now is None else now
        left = self.left(now)
        if left is None:
            return f"há {duration(now - self.started)}"
        return f"faltam cerca de {duration(left)}" if left >= 3 else f"quase no fim, há {duration(now - self.started)}"

    def text(self, now: float | None = None) -> str:
        percent = f" {self.fraction * 100:.0f}%" if self.fraction >= 0 else ""
        return f"{self.doing}…{percent} · {self.time_text(now)}"
