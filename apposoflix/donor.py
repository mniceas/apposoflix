"""Faixas de outro vídeo (ou de um arquivo de áudio) da mesma obra: a dublagem do 720p no arquivo 4K.

O áudio é copiado direto do outro arquivo; a legenda é extraída para um arquivo pequeno e vira uma legenda comum.
A sincronia das duas sai da comparação do som dos dois vídeos (dubsync.py)."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from .i18n import tr
from . import mkvindex
from .match import TEMP_MARK, Pair, _match_key, _same_name, _walk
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
        extra = [", ".join(self.formats)] + ([tr("forçada")] if t.forced else []) + (["SDH"] if t.sdh else [])
        name = f" “{t.orig_title}”" if t.orig_title else ""
        return f"{language_name(t.language) or t.language} · {' · '.join(extra)}{name}"


def match_files(pairs: list[Pair], files: list[Path], current: Pair) -> tuple[list[tuple[Pair, Path]], list[Path]]:
    """Cada arquivo escolhido com o vídeo aberto do mesmo episódio. Um arquivo só, sem outro par, é do vídeo selecionado.
    Sem temporada no nome, vale a do vídeo selecionado, também na numeração corrida (“- 13” com o S02E01)."""
    out, left, used = [], [], set()
    shift = _running_numbers(pairs, files, current)
    for f in files:
        key, target = episode_key(f), None
        if key is not None and shift:
            key = replace(key, season=current.key.season, episode=key.episode - shift)
        if key is not None:
            same = [p for p in pairs if p.key is not None and _match_key(p.key, key, True)]
            if len(same) > 1 and key.season is None and current.key is not None:      # duas temporadas abertas
                same = [p for p in same if p.key.season == current.key.season]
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


def _running_numbers(pairs: list[Pair], files: list[Path], current: Pair) -> int:
    """Quanto tirar do número dos arquivos que continuam a contagem da temporada anterior (13, 14, 15 → 1, 2, 3); 0 = nada.
    Só quando nenhum deles diz a temporada, nenhum número bate com os abertos e as duas contagens são seguidas e do mesmo tamanho."""
    if current.key is None or current.key.season is None or current.key.season < 2:
        return 0
    keys = [episode_key(f) for f in files]
    if len(files) < 2 or any(k is None or k.season is not None for k in keys):
        return 0
    mine = sorted({p.key.episode for p in pairs if p.key is not None and p.key.season == current.key.season})
    theirs = sorted({k.episode for k in keys})
    shift = theirs[0] - mine[0]
    return shift if shift > 0 and not set(mine) & set(theirs) and [n - shift for n in theirs] == mine else 0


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


def bring(info: MediaInfo, keys: set[tuple] | None, folder: Path) -> list[Track]:
    """As faixas escolhidas (None = todas), prontas para entrar em outro vídeo. As legendas são extraídas para `folder`."""
    picked = [t for key, t in tracks_of(info) if keys is None or key in keys]
    files = extract(info, [t for t in picked if t.kind == "subtitle"], folder)
    for t in picked:
        move_out(t, info, files.get(t.stream))
        t.keep, t.default = True, False
    return picked


def move_out(t: Track, info: MediaInfo, file: Path | None) -> None:
    """Uma faixa de dentro de `info` passa a ser "de outro vídeo". file: a legenda já extraída."""
    t.origin = (tr("outro vídeo"), *next((key for key, x in tracks_of(info) if x.stream == t.stream), (t.kind, t.language, t.forced, t.sdh, 1)))
    t.donor, t.slot, t.offset, t.scale, t.segments = info, (), 0.0, 1.0, ()
    t.unsure = True                 # até a comparação do som dar certeza
    if t.kind == "audio":
        t.path = info.path
    else:
        t.path, t.inner, t.stream, t.codec = file, t.stream, None, file.suffix.lstrip(".")


def move_in(t: Track) -> None:
    """O contrário: a imagem agora é a do vídeo de onde a faixa veio. Ela volta a ser de dentro dele, no tempo original."""
    stream = t.stream if t.kind == "audio" else t.inner
    inside = next(x for x in tracks_from(t.donor) if x.stream == stream)
    t.donor, t.path, t.inner, t.offset, t.scale, t.segments, t.unsure = None, None, None, 0.0, 1.0, (), False
    t.stream, t.codec, t.origin, t.slot = stream, inside.codec, inside.origin, inside.slot


def movable(t: Track) -> bool:
    return t.kind == "audio" or t.codec in SUBTITLES


def extract(info: MediaInfo, subs: list[Track], folder: Path) -> dict[int, Path]:
    """{posição no vídeo: arquivo} das legendas. Sem o índice do MKV o vídeo inteiro é lido, mas uma vez só para todas."""
    out: dict[int, Path] = {}
    if not subs:
        return out
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="apposoflix-faixa-") as d:
        small, slow = {}, []
        for t in subs:
            small[t.stream] = mkvindex.extract(info, t.stream, d)
            if small[t.stream] is None:
                small[t.stream] = Path(d) / f"faixa{t.stream}{SUBTITLES[t.codec]}"
                slow += ["-map", f"0:{t.stream}", *(["-c", "copy"] if small[t.stream].suffix == ".sup" else []), str(small[t.stream])]
        if slow:
            r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(info.path), *slow],
                               capture_output=True, text=True, timeout=1800)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip()[-200:] or tr("não deu para tirar a legenda do outro vídeo"))
        for t in subs:
            dst = folder / f"{info.path.stem} [faixa {t.stream}].{t.language}{small[t.stream].suffix}"
            shutil.copyfile(small[t.stream], dst)
            out[t.stream] = dst
    return out


def is_media(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS | AUDIO_EXTS


_SAMPLE = re.compile(r"(?i)(^|[\W_])(sample|amostra|trailer)([\W_]|$)")


def media_in(paths: list[Path]) -> list[Path]:
    """Os vídeos e áudios soltos nas faixas; de uma pasta, os de dentro dela e das subpastas, em ordem (menos amostras,
    trailers e o que o próprio app gerou)."""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            inside = [f for f in _walk(p) if is_media(f) and f.is_file() and TEMP_MARK not in f.name
                      and " [ApposoFlix]" not in f.stem and not _SAMPLE.search(f.stem)]
            out += sorted(inside, key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"([0-9]+)", str(f).lower())])
        elif p.is_file() and is_media(p):
            out.append(p)
    return list(dict.fromkeys(out))


def better_picture(info: MediaInfo, other: MediaInfo) -> bool:
    size = lambda i: max((v.width * v.height for v in i.videos), default=0)      # noqa: E731
    return size(other) > size(info) * 1.2
