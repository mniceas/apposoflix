"""Tem um jogo (ou outro programa pesado) usando a placa de vídeo ou o processador agora?

Lê só os contadores do sistema (/sys e /proc), que o Flatpak também enxerga. Não dá para saber qual é
o programa: de dentro do Flatpak os outros processos não aparecem. Placas sem esses contadores
(NVIDIA) ficam sem aviso. Quem chama garante que o próprio app está parado na hora da medida."""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from .i18n import decimal, tr

GPU_BUSY, CPU_BUSY = 50, 60          # % que já é "outro programa trabalhando" (vídeo no navegador: 10–30%)
CARDS = Path("/sys/class/drm")


def _number(path: Path) -> int | None:
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None


def main_card() -> Path | None:
    """A placa com mais memória (a dedicada, se houver também a do processador)."""
    cards = [(_number(c / "device/mem_info_vram_total") or 0, c / "device") for c in sorted(CARDS.glob("card[0-9]"))]
    total, card = max(cards, default=(0, None), key=lambda x: x[0])
    return card if total else None


def _cpu_times() -> tuple[int, int] | None:
    """(ocupado, total) desde que o computador ligou."""
    try:
        v = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
    except (OSError, ValueError):
        return None
    return sum(v) - v[3] - v[4], sum(v)


def measure(seconds: float = 1.2) -> dict:
    """{gpu: %, cpu: %, free/total: bytes da placa}; falta o que não deu para medir."""
    card, before, seen = main_card(), _cpu_times(), []
    for _ in range(12):
        if card is not None:
            seen.append(_number(card / "gpu_busy_percent"))
        time.sleep(seconds / 12)
    out: dict = {}
    seen = [x for x in seen if x is not None]
    if seen:
        out["gpu"] = sum(seen) / len(seen)
    after = _cpu_times()
    if before and after and after[1] > before[1]:
        out["cpu"] = 100 * (after[0] - before[0]) / (after[1] - before[1])
    if card is not None:
        total, used = _number(card / "mem_info_vram_total"), _number(card / "mem_info_vram_used")
        if total and used is not None:
            out["total"], out["free"] = total, max(0, total - used)
    return out


def _ollama_memory() -> int:
    """Memória da placa que já é do nosso tradutor."""
    from .translate import OLLAMA
    try:
        with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=3) as r:
            return sum(int(m.get("size_vram") or 0) for m in json.loads(r.read()).get("models") or [])
    except (OSError, ValueError):
        return 0


def _gb(n: float) -> str:
    return decimal(f"{n / 1e9:.1f} GB")


def crowded(what: str, need: int = 0) -> str:
    """Por que não é uma boa hora ("" = pode ir). what: "gpu" ou "cpu"; need: memória da placa que o trabalho pede."""
    reason = _crowded(what, need)
    return _crowded(what, need) if reason else ""        # confirma: um pico de um segundo não conta


def _crowded(what: str, need: int) -> str:
    now = measure()
    if what == "cpu":
        return tr("o processador está {0:.0f}% ocupado", now['cpu']) if now.get("cpu", 0) >= CPU_BUSY else ""
    reasons = []
    if now.get("gpu", 0) >= GPU_BUSY:
        reasons.append(tr("a placa de vídeo está {0:.0f}% ocupada", now['gpu']))
    if need and "free" in now:
        need = min(need, int(now["total"] * 0.6))        # modelo maior que a placa: ela nunca teria espaço para ele todo
        if now["free"] < need and now["free"] + _ollama_memory() < need:
            reasons.append(("" if reasons else tr("a placa de vídeo ")) + tr("só tem {0} de memória livre (de {1})", _gb(now['free']), _gb(now['total'])))
    return tr(" e ").join(reasons)
