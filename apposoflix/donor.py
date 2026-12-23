"""Faixas de outro vídeo (ou de um arquivo de áudio) da mesma obra: a dublagem do 720p no arquivo 4K.

O áudio é copiado direto do outro arquivo; a legenda é extraída para um arquivo pequeno e vira uma legenda comum.
A sincronia das duas sai da comparação do som dos dois vídeos (dubsync.py)."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import mkvindex
from .match import Pair, _match_key, _same_name
from .naming import VIDEO_EXTS, episode_key, is_main
from .plan import TEXT_SUB_CODECS, Track, language_name, tracks_from
from .probe import MediaInfo

AUDIO_EXTS = {".mka", ".m4a", ".aac", ".ac3", ".eac3", ".dts", ".flac", ".opus", ".ogg", ".mp3", ".wav", ".thd"}
SUBTITLES = {**TEXT_SUB_CODECS, "hdmv_pgs_subtitle": ".sup"}


@dataclass
class Choice:
    """Uma faixa que aparece em um ou mais dos outros vídeos."""
    key: tuple
    track: Track
    count: int = 0
    formats: list[str] = field(default_factory=list)

    def label(self) -> str:
        t = self.track
        extra = [", ".join(self.formats)] + (["forçada"] if t.forced else []) + (["SDH"] if t.sdh else [])
        name = f" “{t.orig_title}”" if t.orig_title else ""
        return f"{language_name(t.language) or t.language} · {' · '.join(extra)}{name}"


def match_files(pairs: list[Pair], files: list[Path], current: Pair) -> tuple[list[tuple[Pair, Path]], list[Path]]:
    """Cada arquivo escolhido com o vídeo aberto do mesmo episódio. Um arquivo só, sem outro par, é do vídeo selecionado."""
    out, left, used = [], [], set()
    for f in files:
        key, target = episode_key(f), None
        if key is not None:
            same = [p for p in pairs if p.key is not None and _match_key(p.key, key, True)]
            target = current if any(p is current for p in same) else same[0] if len(same) == 1 else None
        elif len(files) > 1:
            target = _same_name(f, [p for p in pairs if p.key is None])
        if target is None and len(files) == 1:
            target = current
        if target is None or id(target) in used or f == target.video:
            left.append(f)
        else:
            used.add(id(target))
            out.append((target, f))
    return out, left


def tracks_of(info: MediaInfo) -> list[tuple[tuple, Track]]:
    """(chave, faixa) do que dá para trazer: áudios e legendas (menos VobSub). A chave reconhece a mesma faixa em outro episódio."""
    seen: dict[tuple, int] = {}
    out = []
    for t in tracks_from(info):
        if t.kind == "subtitle" and t.codec not in SUBTITLES:
            continue
        base = (t.kind, t.language, t.forced, t.sdh)
        seen[base] = seen.get(base, 0) + 1
        out.append(((*base, seen[base]), t))
    return out


def choices(infos: list[MediaInfo]) -> list[Choice]:
    found: dict[tuple, Choice] = {}
    for info in infos:
        for key, t in tracks_of(info):
            c = found.setdefault(key, Choice(key, t))
            c.count += 1
            if t.describe_format() not in c.formats:
                c.formats.append(t.describe_format())
    return sorted(found.values(), key=lambda c: (c.track.kind, not is_main(c.track.language), not c.track.language == "por"))


def suggested(choice: Choice, mine: list[list[Track]]) -> bool:
    """Já vem marcada? O áudio no idioma principal, se algum vídeo aberto não tem."""
    t = choice.track
    return t.kind == "audio" and choice.key[-1] == 1 and is_main(t.language) and any(
        not any(x.kind == "audio" and is_main(x.language) for x in tracks) for tracks in mine)


def bring(info: MediaInfo, keys: set[tuple], folder: Path) -> list[Track]:
    """As faixas escolhidas, prontas para entrar em outro vídeo. As legendas são extraídas para `folder`."""
    out = []
    for key, t in tracks_of(info):
        if key not in keys:
            continue
        t.keep, t.default, t.donor, t.slot, t.origin = True, False, info, (), ("outro vídeo", *key)
        if t.kind == "audio":
            t.path = info.path
        else:
            t.path, t.stream = _extract(info, t, folder), None
            t.codec = t.path.suffix.lstrip(".")
        out.append(t)
    return out


def _extract(info: MediaInfo, t: Track, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="apposoflix-faixa-") as d:
        small = mkvindex.extract(info, t.stream, d)
        if small is None:
            small = Path(d) / f"faixa{SUBTITLES[t.codec]}"
            r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(info.path), "-map", f"0:{t.stream}",
                                *(["-c", "copy"] if small.suffix == ".sup" else []), str(small)],
                               capture_output=True, text=True, timeout=1800)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip()[-200:] or "não deu para tirar a legenda do outro vídeo")
        dst = folder / f"{info.path.stem} [faixa {t.stream}].{t.language}{small.suffix}"
        shutil.copyfile(small, dst)
    return dst


def is_media(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS | AUDIO_EXTS


def better_picture(info: MediaInfo, other: MediaInfo) -> bool:
    size = lambda i: max((v.width * v.height for v in i.videos), default=0)      # noqa: E731
    return size(other) > size(info) * 1.2
