"""Desloca os tempos de uma legenda de texto (SRT, VTT, ASS/SSA).

Mais confiável que o -itsoffset do ffmpeg: com deslocamento negativo o ffmpeg empurraria o
arquivo inteiro para frente. Aqui as falas que terminariam antes do zero somem e as que
começariam antes do zero começam no zero.
"""
from __future__ import annotations

import re
from pathlib import Path

from .i18n import tr
from .naming import read_text

_SRT_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")
_SRT_LINE = re.compile(r"^\s*(\S+)\s*-->\s*(\S+)(.*)$")
_ASS_TIME = re.compile(r"^(\d+):(\d{2}):(\d{2})\.(\d{2})$")


def piece_offset(segments, t: float) -> float | None:
    """Deslocamento que vale no tempo t (da legenda × scale); None = cena que o vídeo não tem."""
    offset = segments[0][1] if segments else 0.0
    for start, o in segments:
        if t + 0.3 < start:
            break
        offset = o
    return offset


def retime(start: float, end: float, offset: float, scale: float = 1.0, segments=()) -> tuple[float, float] | None:
    """Tempos novos (segundos) de uma fala; None = a fala sai (cena cortada ou antes do começo)."""
    extra = piece_offset(segments, start * scale)
    if extra is None:
        return None
    a, b = start * scale + offset + extra, end * scale + offset + extra
    return (max(0.0, a), b) if b > 0 else None


def _srt_ms(text: str) -> int:
    h, m, s, ms = map(int, _SRT_TIME.fullmatch(text.strip()).groups())
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def _srt_fmt(ms: int, sep: str) -> str:
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _shift_srt(text: str, offset: float, vtt: bool, scale: float = 1.0, segments=()) -> str:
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
            times = retime(_srt_ms(m.group(1)) / 1000, _srt_ms(m.group(2)) / 1000, offset, scale, segments)
        except (AttributeError, ValueError):
            out_blocks.append(block)
            continue
        if times is None:
            continue           # fala de cena cortada, ou inteira antes do começo: some
        start, end = round(times[0] * 1000), round(times[1] * 1000)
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


def _shift_ass(text: str, offset: float, scale: float = 1.0, segments=()) -> str:
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(("Dialogue:", "Comment:")):
            kind, rest = line.split(":", 1)
            fields = rest.split(",", 9)
            try:
                times = retime(_ass_cs(fields[1]) / 100, _ass_cs(fields[2]) / 100, offset, scale, segments)
            except (AttributeError, IndexError, ValueError):
                out.append(line)
                continue
            if times is None:
                continue
            fields[1], fields[2] = _ass_fmt(round(times[0] * 100)), _ass_fmt(round(times[1] * 100))
            line = f"{kind}:" + ",".join(fields)
        out.append(line)
    return "\n".join(out)


def shift_file(src: Path, dst: Path, offset: float, scale: float = 1.0, segments=()) -> None:
    """Grava em dst a legenda src com os tempos ajustados, em UTF-8: novo = antigo × scale + offset.

    offset em segundos (+ atrasa, − adianta); scale ≠ 1 corrige legenda feita para outra taxa de
    quadros (ex.: 25 fps num vídeo 23,976 fps, que vai saindo de sincronia aos poucos); segments:
    ajuste por trechos para legenda de outra versão do vídeo (cenas cortadas), ver autosync.Pieces.
    """
    text = read_text(src, limit=50_000_000)
    ext = src.suffix.lower()
    if ext in (".ass", ".ssa"):
        result = _shift_ass(text, offset, scale, segments)
    elif ext in (".srt", ".vtt"):
        result = _shift_srt(text, offset, vtt=ext == ".vtt", scale=scale, segments=segments)
    else:
        raise ValueError(tr("não sei ajustar o tempo de legendas {0}", ext))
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


def retimed_cues(cues: list, track) -> list:
    """As falas com a sincronia da faixa (offset, scale, segments); as de cenas que o vídeo não tem saem."""
    if not track.retimed:
        return cues
    kept = []
    for c in cues:
        t = retime(c.start, c.end, track.offset, track.scale, track.segments)
        if t is not None:
            c.start, c.end = t
            kept.append(c)
    return kept
