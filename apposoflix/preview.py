"""Amostras para conferir uma faixa antes de decidir: 20 s de um áudio, as primeiras falas de uma legenda."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .i18n import tr
from .naming import read_text
from .plan import TEXT_SUB_CODECS, Track
from .probe import MediaInfo

_BLOCK_TIME = re.compile(r"(\d{1,2}:\d{2}:\d{2})[,.]\d{3}\s*-->")
_TAGS = re.compile(r"\{[^}]*\}|<[^>]*>")


def audio_clip(info: MediaInfo, track: Track, folder: Path, seconds: int = 20) -> Path:
    """Recorta um trecho do áudio (sem recomprimir) a ~1/3 do vídeo, onde quase sempre tem fala."""
    folder.mkdir(parents=True, exist_ok=True)
    info = track.donor or info
    start = max(0, int(info.duration * 0.33)) if info.duration > 120 else 0
    dst = folder / tr("{0} - faixa {1} ({2}).mka", info.path.stem[:60], track.stream, track.language)
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", str(start), "-i", str(info.path),
                        "-map", f"0:{track.stream}", "-t", str(seconds), "-c", "copy", str(dst)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or tr("o ffmpeg não conseguiu recortar o áudio"))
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
    from .ocr import is_pgs, ocr_track
    if is_pgs(track):
        return [f"{int(c.start) // 3600}:{int(c.start) // 60 % 60:02d}:{int(c.start) % 60:02d}  "
                + c.text.replace("\n", " / ") for c in ocr_track(info, track, limit=limit)]
    if track.image:
        raise ValueError(tr("legenda de imagem (PGS/VobSub): não tem texto para mostrar"))
    if track.external:
        text, ass = read_text(track.path), track.path.suffix.lower() in (".ass", ".ssa")
    else:
        if track.codec not in TEXT_SUB_CODECS:
            raise ValueError(tr("não sei mostrar legendas {0}", track.codec))
        ass = TEXT_SUB_CODECS[track.codec] == ".ass"
        # só os primeiros 15 minutos: não precisa ler o arquivo inteiro
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-t", "900", "-i", str(info.path),
                            "-map", f"0:{track.stream}", "-f", "ass" if ass else "srt", "-"],
                           capture_output=True, timeout=180)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-300:])
        text = r.stdout.decode("utf-8", "replace")
    return _ass_lines(text, limit) if ass else _srt_lines(text, limit)


# ---------------------------------------------------------------- vídeo + legenda (conferir a sincronia)

# O ffmpeg recua ~0,13 s no -ss (quadros B): pedindo o corte exatamente no quadro-chave ele começa no anterior
# e a legenda sairia adiantada em ~2 s
SEEK_SLACK = 0.2


def keyframe_before(video: Path, start: float) -> float:
    """Quadro-chave em que o corte sem recompressão realmente começa."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries",
                        "frame=pts_time", "-of", "csv=p=0", "-read_intervals", f"{max(0.0, start - 20):.3f}%{start + 0.5:.3f}",
                        str(video)], capture_output=True, text=True, timeout=120)
    times = []
    for line in r.stdout.splitlines():
        try:
            times.append(float(line.strip().strip(",")))
        except ValueError:
            pass
    before = [t for t in times if t <= start + 0.01]
    return max(before) if before else max(0.0, start)


def peek_spots(info: MediaInfo, sub: Track | None) -> list[tuple[str, float]]:
    """Trechos para conferir: pontos do vídeo e, na sincronia por trechos, logo depois de cada corte."""
    def clock(t: float) -> str:
        return f"{int(t) // 3600}:{int(t) // 60 % 60:02d}:{int(t) % 60:02d}"
    out = [(f"{name} ({clock(info.duration * f)})", info.duration * f)
           for name, f in ((tr("Começo"), 0.05), (tr("Um terço"), 0.35), (tr("Dois terços"), 0.65), (tr("Perto do fim"), 0.88))]
    cuts = [(s, o) for s, o in (sub.segments if sub else ()) if o is not None and s > 0]
    cuts = [(s, o, p) for (s, o), p in zip(cuts, [sub.segments[0][1] or 0.0] + [o for _, o in cuts])
            if abs(o - p) >= 8] if cuts else []            # só os cortes grandes
    step = max(1, len(cuts) // 8)
    return out + [(tr("Depois de uma cena cortada ({0})", clock(s + o + sub.offset)), max(0.0, s + o + sub.offset - 10))
                  for s, o, _ in cuts[::step]]


def _at(t: Track, moment: float) -> float:
    """Em que ponto do arquivo de origem está o que se ouve neste momento do vídeo."""
    pieces = [(s, o) for s, o in t.segments if o is not None] or [(0.0, 0.0)]
    offset = pieces[0][1]
    for s, o in pieces:
        if s + o + t.offset <= moment:
            offset = o
    return (moment - offset - t.offset) / t.scale


def video_clip(info: MediaInfo, tracks: list[Track], sub: Track | None, folder: Path, start: float,
               seconds: int = 90, audio: Track | None = None) -> Path:
    """Trecho do vídeo (sem recomprimir) com o áudio escolhido (ou o padrão) e a legenda já ajustada, para abrir no player."""
    from .subshift import retime
    from .transcribe import Cue, subtitle_cues, write_srt
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("teste *.mkv"):            # só o último teste fica guardado
        old.unlink(missing_ok=True)
    start = min(max(0.0, start), max(0.0, info.duration - 20))
    start = keyframe_before(info.path, start) + SEEK_SLACK if start > 0 else 0.0
    audios = [t for t in tracks if t.kind == "audio" and t.keep]
    audio = audio or next((t for t in audios if t.default), audios[0] if audios else None)
    dst = folder / f"teste {int(start) // 60:02d}m{int(start) % 60:02d} {info.path.stem[:60]}.mkv"
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}",
           "-i", str(info.path)]
    maps, moved, inputs = ["-map", "0:v:0"], [], 1
    if audio is not None and (audio.donor is not None or audio.retimed):      # de outro vídeo, ou com a sincronia mudada
        at = _at(audio, start)
        cmd += [*(["-ss", f"{at:.3f}"] if at > 0 else ["-itsoffset", f"{-at:.3f}"]), "-i", str((audio.donor or info).path)]
        maps += ["-map", f"1:{audio.stream}"]
        moved = ["-bsf:a", "noise=drop='lt(pts*tb,0)'"]
        if audio.scale != 1:
            moved += ["-filter:a", f"atempo={1 / audio.scale:.6f}", "-c:a", "aac", "-b:a", "256k"]
        inputs = 2
    elif audio is not None:
        maps += ["-map", f"0:{audio.stream}"]
    text = folder / "teste.srt"
    codec = "copy"
    if sub is not None and not sub.image:
        cues = []
        for c in subtitle_cues(info, sub):
            t = retime(c.start, c.end, sub.offset, sub.scale, sub.segments)
            if t and t[1] > start and t[0] < start + seconds:
                cues.append(Cue(max(0.0, t[0] - start), t[1] - start, c.text))
        if not cues:
            raise RuntimeError(tr("essa legenda não tem falas nesse trecho do vídeo; escolha outro trecho na seta do botão"))
        text.write_text(write_srt(cues), encoding="utf-8")
        cmd += ["-i", str(text)]
        maps += ["-map", f"{inputs}:0"]
        codec = "srt"
    elif sub is not None and not sub.external:
        maps += ["-map", f"0:{sub.stream}"]            # legenda de imagem: vai como está
    cmd += maps + ["-map_chapters", "-1", "-t", str(seconds), "-c", "copy", *moved, "-c:s", codec, "-disposition:s:0", "default", str(dst)]
    if sub is None:
        cmd.remove("-disposition:s:0")
        cmd.remove("default")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    text.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or tr("o ffmpeg não conseguiu recortar o trecho"))
    return dst


# ---------------------------------------------------------------- editor de falas: a imagem e o som de um ponto do vídeo

def frame_at(info: MediaInfo, at: float, width: int = 480) -> bytes:
    """O quadro do vídeo neste ponto (JPEG); b"" se não der."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, at):.3f}", "-i", str(info.path), "-map", "0:v:0", "-frames:v", "1",
                        "-vf", f"scale={width}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"], capture_output=True, timeout=60)
    return r.stdout if r.returncode == 0 else b""


WAVE_STEP = 0.01           # um valor da onda a cada 10 ms


def wave_near(info: MediaInfo, track: Track, start: float, seconds: float) -> list[float]:
    """Volume (0 a 1) do áudio da faixa a cada WAVE_STEP, a partir deste momento do vídeo. 5.1: o canal da fala."""
    import numpy as np
    at = _at(track, start)
    lead = max(0.0, -at)
    mix = ["-af", "pan=mono|c0=FC"] if track.channels == 6 else ["-ac", "1"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, at):.3f}", "-i", str((track.donor or info).path), "-map",
                        f"0:{track.stream}", "-t", f"{max(0.1, (seconds - lead) / track.scale):.3f}", *mix, "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True, timeout=60)
    if r.returncode != 0:
        return []
    data = np.abs(np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32)) / 32768
    size = max(1, int(8000 * WAVE_STEP / track.scale))
    n = len(data) // size
    return [0.0] * int(lead / WAVE_STEP) + (data[:n * size].reshape(n, size).max(axis=1).tolist() if n else [])
