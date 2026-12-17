"""Amostras para conferir uma faixa antes de decidir: 20 s de um áudio, as primeiras falas de uma legenda."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .naming import read_text
from .plan import TEXT_SUB_CODECS, Track
from .probe import MediaInfo

_BLOCK_TIME = re.compile(r"(\d{1,2}:\d{2}:\d{2})[,.]\d{3}\s*-->")
_TAGS = re.compile(r"\{[^}]*\}|<[^>]*>")


def audio_clip(info: MediaInfo, track: Track, folder: Path, seconds: int = 20) -> Path:
    """Recorta um trecho do áudio (sem recomprimir) a ~1/3 do vídeo, onde quase sempre tem fala."""
    folder.mkdir(parents=True, exist_ok=True)
    start = max(0, int(info.duration * 0.33)) if info.duration > 120 else 0
    dst = folder / f"{info.path.stem[:60]} - faixa {track.stream} ({track.language}).mka"
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", str(start), "-i", str(info.path),
                        "-map", f"0:{track.stream}", "-t", str(seconds), "-c", "copy", str(dst)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or "o ffmpeg não conseguiu recortar o áudio")
    return dst


def _srt_lines(text: str, limit: int) -> list[str]:
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        m = _BLOCK_TIME.search(block)
        if not m:
            continue
        body = block[m.end():].split("\n", 1)[1] if "\n" in block[m.end():] else ""
        body = _TAGS.sub("", body).strip().replace("\n", " / ")
        if body:
            out.append(f"{m.group(1)}  {body}")
        if len(out) >= limit:
            break
    return out


def _ass_lines(text: str, limit: int) -> list[str]:
    out = []
    for line in text.splitlines():
        if line.startswith("Dialogue:"):
            f = line.split(",", 9)
            body = _TAGS.sub("", f[9]).replace("\\N", " / ").replace("\\n", " / ").strip()
            if body:
                out.append(f"{f[1].split('.')[0]}  {body}")
            if len(out) >= limit:
                break
    return out


def subtitle_lines(info: MediaInfo, track: Track, limit: int = 40) -> list[str]:
    """Primeiras falas de uma legenda de texto (de arquivo ou de dentro do vídeo)."""
    if track.image:
        raise ValueError("legenda de imagem (PGS/VobSub): não tem texto para mostrar")
    if track.external:
        text, ass = read_text(track.path), track.path.suffix.lower() in (".ass", ".ssa")
    else:
        if track.codec not in TEXT_SUB_CODECS:
            raise ValueError(f"não sei mostrar legendas {track.codec}")
        ass = TEXT_SUB_CODECS[track.codec] == ".ass"
        # só os primeiros 15 minutos: não precisa ler o arquivo inteiro
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-t", "900", "-i", str(info.path),
                            "-map", f"0:{track.stream}", "-f", "ass" if ass else "srt", "-"],
                           capture_output=True, timeout=180)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-300:])
        text = r.stdout.decode("utf-8", "replace")
    return _ass_lines(text, limit) if ass else _srt_lines(text, limit)
