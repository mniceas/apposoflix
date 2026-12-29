"""Capítulos editados: tempos escritos à mão, nomes em português e o texto que o ffmpeg lê."""
from __future__ import annotations

import re

from .i18n import tr

Mark = tuple[float, str]              # (segundos, nome ou "")

_WORDS = ((tr("Abertura"), r"intro(?:duction)?|opening(?: credits| theme)?|op|main titles?"), (tr("Encerramento"), r"ending(?: theme)?|outro|ed"),
          (tr("Créditos"), r"(?:end |closing |ending )?credits"), (tr("Recapitulação"), r"recap|previously(?: on)?"), (tr("Prólogo"), r"prologue|cold open"),
          (tr("Epílogo"), r"epilogue"), (tr("Prévia"), r"(?:next(?: episode)? )?preview|next(?: episode)?"), (tr("Vinheta"), r"eye-?catch"),
          (tr("Episódio"), r"episode|main"), (tr("Cena pós-créditos"), r"post[- ]credits?(?: scene)?"))
_NUMBERED = {"part": tr("Parte"), "chapter": tr("Capítulo"), "scene": tr("Cena"), "act": tr("Ato")}


def portuguese(name: str) -> str:
    """"Intro" → "Abertura", "Part 01" → "Parte 1". O que não é um nome de costume fica como está."""
    text = " ".join(name.split())
    for new, old in _WORDS:
        if re.fullmatch(old, text, re.I):
            return new
    m = re.fullmatch(r"(part|chapter|scene|act)[ .#-]*(\d+|[a-d])", text, re.I)
    if m:
        return f"{_NUMBERED[m[1].lower()]} {int(m[2]) if m[2].isdigit() else m[2].upper()}"
    return name


def clock(t: float) -> str:
    """3725.5 → "1:02:05,500"; os milésimos só quando há."""
    ms = max(0, round(t * 1000))
    text = f"{ms // 3_600_000}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d}"
    return text + (f",{ms % 1000:03d}" if ms % 1000 else "")


def seconds(text: str) -> float | None:
    """"1:02:05,5", "22:18" ou "90" → segundos; None se não é um tempo."""
    m = re.fullmatch(r"\s*(?:(?:(\d+):)?(\d+):)?(\d+)(?:[.,](\d{1,3}))?\s*", text)
    if not m or m[2] is not None and int(m[3]) > 59 or m[1] is not None and int(m[2]) > 59:
        return None
    return int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + int(m[3]) + int((m[4] or "0").ljust(3, "0")) / 1000


def renamed(marks: list[Mark], names: dict[str, str], translate: bool = False) -> list[Mark]:
    """Leva os nomes trocados num vídeo para os capítulos de outro; os tempos ficam."""
    return [(at, names[n] if n in names else portuguese(n) if translate else n) for at, n in marks]


def metadata(marks: list[Mark], duration: float) -> str:
    """No formato FFMETADATA. Cada capítulo vai até o próximo; o último, até o fim do vídeo."""
    safe = lambda s: re.sub(r"([=;#\\])", r"\\\1", " ".join(s.split()))  # noqa: E731
    out = [";FFMETADATA1"]
    marks = sorted(marks)
    for (at, name), after in zip(marks, [m[0] for m in marks[1:]] + [max(duration, marks[-1][0] + 0.001) if marks else 0]):
        out += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(at * 1000)}", f"END={round(after * 1000)}"] + ([f"title={safe(name)}"] if name else [])
    return "\n".join(out) + "\n"
