"""Desloca os tempos de uma legenda de texto (SRT, VTT, ASS/SSA).

Mais confiável que o -itsoffset do ffmpeg: com deslocamento negativo o ffmpeg empurraria o
arquivo inteiro para frente. Aqui as falas que terminariam antes do zero somem e as que
começariam antes do zero começam no zero.
"""
from __future__ import annotations

import re
from pathlib import Path

from .naming import read_text

_SRT_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")
_SRT_LINE = re.compile(r"^\s*(\S+)\s*-->\s*(\S+)(.*)$")
_ASS_TIME = re.compile(r"^(\d+):(\d{2}):(\d{2})\.(\d{2})$")


def _srt_ms(text: str) -> int:
    h, m, s, ms = map(int, _SRT_TIME.fullmatch(text.strip()).groups())
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def _srt_fmt(ms: int, sep: str) -> str:
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _shift_srt(text: str, delta: int, vtt: bool, scale: float = 1.0) -> str:
    sep = "." if vtt else ","
    out_blocks = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip("\n"))
    n = 0
    for block in blocks:
        lines = block.split("\n")
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            if vtt:            # cabeçalho WEBVTT, NOTE, STYLE
                out_blocks.append(block)
            continue
        m = _SRT_LINE.match(lines[idx])
        try:
            start, end = round(_srt_ms(m.group(1)) * scale) + delta, round(_srt_ms(m.group(2)) * scale) + delta
        except (AttributeError, ValueError):
            out_blocks.append(block)
            continue
        if end <= 0:
            continue           # fala inteira antes do começo: some
        start = max(0, start)
        n += 1
        timing = f"{_srt_fmt(start, sep)} --> {_srt_fmt(end, sep)}{m.group(3)}"
        body = lines[idx + 1:]
        out_blocks.append("\n".join(([] if vtt else [str(n)]) + [timing] + body))
    return "\n\n".join(out_blocks) + "\n"


def _ass_cs(text: str) -> int:
    h, m, s, cs = map(int, _ASS_TIME.match(text.strip()).groups())
    return ((h * 60 + m) * 60 + s) * 100 + cs


def _ass_fmt(cs: int) -> str:
    h, rest = divmod(cs, 360_000)
    m, rest = divmod(rest, 6000)
    s, cs = divmod(rest, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _shift_ass(text: str, delta_ms: int, scale: float = 1.0) -> str:
    delta = round(delta_ms / 10)
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(("Dialogue:", "Comment:")):
            kind, rest = line.split(":", 1)
            fields = rest.split(",", 9)
            try:
                start, end = round(_ass_cs(fields[1]) * scale) + delta, round(_ass_cs(fields[2]) * scale) + delta
            except (AttributeError, IndexError, ValueError):
                out.append(line)
                continue
            if end <= 0:
                continue
            fields[1], fields[2] = _ass_fmt(max(0, start)), _ass_fmt(end)
            line = f"{kind}:" + ",".join(fields)
        out.append(line)
    return "\n".join(out)


def shift_file(src: Path, dst: Path, offset: float, scale: float = 1.0) -> None:
    """Grava em dst a legenda src com os tempos ajustados, em UTF-8: novo = antigo × scale + offset.

    offset em segundos (+ atrasa, − adianta); scale ≠ 1 corrige legenda feita para outra taxa de
    quadros (ex.: 25 fps num vídeo 23,976 fps, que vai saindo de sincronia aos poucos).
    """
    text = read_text(src, limit=50_000_000)
    delta = round(offset * 1000)
    ext = src.suffix.lower()
    if ext in (".ass", ".ssa"):
        result = _shift_ass(text, delta, scale)
    elif ext in (".srt", ".vtt"):
        result = _shift_srt(text, delta, vtt=ext == ".vtt", scale=scale)
    else:
        raise ValueError(f"não sei ajustar o tempo de legendas {ext}")
    dst.write_text(result, encoding="utf-8")


def read_cues(path: Path) -> list[tuple[float, float]]:
    """(início, fim) em segundos de cada fala de uma legenda SRT/VTT/ASS."""
    text = read_text(path, limit=50_000_000).replace("\r\n", "\n")
    out = []
    if path.suffix.lower() in (".ass", ".ssa"):
        for line in text.split("\n"):
            if line.startswith("Dialogue:"):
                f = line.split(":", 1)[1].split(",", 9)
                try:
                    out.append((_ass_cs(f[1]) / 100, _ass_cs(f[2]) / 100))
                except (AttributeError, IndexError, ValueError):
                    pass
    else:
        for line in text.split("\n"):
            m = _SRT_LINE.match(line) if "-->" in line else None
            if m:
                try:
                    out.append((_srt_ms(m.group(1)) / 1000, _srt_ms(m.group(2)) / 1000))
                except (AttributeError, ValueError):
                    pass
    return [(a, b) for a, b in out if b > a]
