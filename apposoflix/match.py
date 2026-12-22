"""Pareia vídeos e legendas (pelo episódio) e monta a lista de trabalhos."""
from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .naming import SUB_EXTS, VIDEO_EXTS, EpisodeKey, SubTags, clean_release_name, episode_key, subtitle_tags


@dataclass
class SubtitleFile:
    path: Path
    tags: SubTags
    key: EpisodeKey | None


@dataclass
class Pair:
    video: Path
    key: EpisodeKey | None
    subtitles: list[SubtitleFile] = field(default_factory=list)


# Pastas que nunca têm mídia do usuário (lixeira do Windows, extras do Jellyfin/Plex não entram)
SKIP_DIRS = {"$recycle.bin", "system volume information", ".trash", ".trash-1000", "@eadir"}
TEMP_MARK = ".apposoflix-tmp"


def _walk(root: Path):
    """Arquivos de uma pasta e de todas as subpastas, sem seguir links e ignorando o que não abre."""
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        # pula também as pastas de saída do próprio app ("S1-apposoflix", "Filme-apposoflix")
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in SKIP_DIRS
                             and "apposoflix" not in d.lower())
        for name in sorted(filenames):
            if not name.startswith("."):
                yield Path(dirpath) / name


def scan(paths: list[str | Path]) -> tuple[list[Path], list[Path]]:
    """Vídeos e legendas a partir de arquivos e/ou pastas (pastas: com todas as subpastas)."""
    videos, subs, seen = [], [], set()
    for p in map(Path, paths):
        for f in (_walk(p) if p.is_dir() else [p]):
            if f in seen or TEMP_MARK in f.name or " [ApposoFlix]" in f.stem:
                continue
            seen.add(f)
            ext = f.suffix.lower()
            if ext in VIDEO_EXTS and f.is_file():
                videos.append(f)
            elif ext in SUB_EXTS and ext != ".idx" and f.is_file():
                subs.append(f)
    return videos, subs


def stale_temps(paths: list[str | Path], older_than: float = 600) -> list[Path]:
    """Temporários de um processamento que não terminou (o app fechou ou caiu no meio). Só os parados há um tempo:
    os de agora podem ser de outra aba trabalhando."""
    import time
    out, now = [], time.time()
    for p in map(Path, paths):
        for f in (_walk(p) if p.is_dir() else []):
            if TEMP_MARK in f.name and f.suffix.lower() in VIDEO_EXTS:
                try:
                    if now - f.stat().st_mtime > older_than:
                        out.append(f)
                except OSError:
                    pass
    return out


def _match_key(a: EpisodeKey | None, b: EpisodeKey | None, use_season: bool) -> bool:
    if a is None or b is None:
        return False
    if a.part and b.part and a.part != b.part:
        return False                 # legenda sem parte e vídeo em partes: casa com as duas e fica sem dono (ambígua)
    if use_season and a.season is not None and b.season is not None:
        return (a.season, a.episode) == (b.season, b.episode)
    return a.episode == b.episode


def settle_parts(pairs: list[Pair]) -> None:
    """A parte ("Part 2") só vale se outro vídeo da mesma pasta é outra parte do mesmo episódio; senão é só
    palavra do título ("… S01E03 - Part of the Plan")."""
    groups = defaultdict(list)
    for p in pairs:
        if p.key is not None and p.key.part:
            groups[(p.video.parent, p.key.season, p.key.episode)].append(p)
    for group in groups.values():
        if len({p.key.part for p in group}) < 2:
            for p in group:
                p.key = p.key.whole()


def pair(videos: list[Path], subs: list[Path]) -> tuple[list[Pair], list[SubtitleFile]]:
    """Devolve (pares, legendas que sobraram).

    Regras:
    - A legenda só vai para vídeo da MESMA pasta; se a pasta dela não tem vídeo (ex.: "Subs/"),
      usa a pasta acima mais próxima que tenha. Nunca pula para outra pasta (outro filme/temporada).
    - Pasta com um vídeo só (filme, OVA) recebe todas as legendas dela, salvo se os números de
      episódio dos dois lados forem diferentes.
    - Senão, casa pelo (temporada, episódio); se um lado não tem temporada, só pelo episódio
      (desde que os números dos vídeos da pasta não se repitam).
    Várias legendas podem ir para o mesmo vídeo.
    """
    vids = sorted(videos, key=lambda p: (str(p.parent), episode_key(p) and episode_key(p).episode or 0, p.name))
    pairs = [Pair(v, episode_key(v)) for v in vids]
    settle_parts(pairs)
    sub_files = [SubtitleFile(s, subtitle_tags(s), episode_key(s)) for s in sorted(subs)]

    by_folder = defaultdict(list)
    for p in pairs:
        by_folder[p.video.parent].append(p)

    def home(folder: Path):
        """A pasta com vídeos da legenda: a dela ou a mais próxima acima (ex.: Filme/Subs/x.srt)."""
        for f in (folder, *folder.parents):
            if f in by_folder:
                return by_folder[f]
        return []

    left = []
    for s in sub_files:
        target = None
        folder = home(s.path.parent)
        eps = [p.key.episode for p in folder if p.key]
        use_season = len(eps) != len(set(eps))  # episódios repetidos na pasta: exige a temporada
        if len(folder) == 1 and (s.key is None or folder[0].key is None
                                 or _match_key(folder[0].key, s.key, use_season)):
            target = folder[0]
        else:
            candidates = [p for p in folder if _match_key(p.key, s.key, use_season)]
            if len(candidates) == 1:
                target = candidates[0]
        if target is None and s.key is None:
            target = _same_name(s.path, [p for p in folder if p.key is None])
        if target:
            target.subtitles.append(s)
        else:
            left.append(s)
    return pairs, left


_LANG_TAIL = re.compile(r"(?:[._ -](?:pt-?br|pt-?pt|por|pt|br|eng?|en-?us|spa?|es|jpn?|ja|forced|forcada|for[cç]ada|sdh|cc|hi|und|"
                        r"brazilian|portuguese|english))+$", re.I)


def _title(path: Path) -> str:
    """Nome para comparar filme e legenda: sem idioma no fim, sem as marcas de release e só letras e números."""
    stem = _LANG_TAIL.sub("", path.stem)
    return re.sub(r"[^a-z0-9]", "", clean_release_name(stem).lower())


def _same_name(sub: Path, videos: list[Pair]) -> Pair | None:
    """Filme na pasta de downloads, com outros vídeos ao lado: a legenda de mesmo nome é dele
    ("Filme.2019.1080p.WEB-DL.TV.mkv" e "Filme.2019.1080p.WEB-DL.srt"). Só quando não há dúvida."""
    title = _title(sub)
    same = [p for p in videos if title and _title(p.video) == title]
    if len(same) == 1:
        return same[0]
    if len(same) > 1:                          # mesmo filme em duas qualidades: o de nome mais parecido, se houver um só
        def common(p):
            return len(os.path.commonprefix([p.video.stem.lower(), _LANG_TAIL.sub("", sub.stem).lower()]))
        best = max(map(common, same))
        top = [p for p in same if common(p) == best]
        return top[0] if len(top) == 1 else None
    return None


_SUB_DIRS = {"subs", "sub", "subtitles", "legendas", "legenda", "legendas pt-br"}


def neighbor_subs(paths: list[str | Path], known: list[Path]) -> list[Path]:
    """Abriu um VÍDEO avulso (sem a pasta): as legendas que estão ao lado dele, e numa subpasta "Subs"/"Legendas"."""
    out, seen = [], set(known)
    for p in map(Path, paths):
        if not (p.is_file() and p.suffix.lower() in VIDEO_EXTS):
            continue
        folders = [p.parent]
        try:
            folders += [Path(e.path) for e in os.scandir(p.parent) if e.is_dir() and e.name.lower() in _SUB_DIRS]
        except OSError:
            pass
        for folder in folders:
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for n in names:
                f = folder / n
                if f.suffix.lower() in SUB_EXTS and f.suffix.lower() != ".idx" and f not in seen and TEMP_MARK not in n:
                    seen.add(f)
                    out.append(f)
    return out


def adopt(pairs: list[Pair], subs: list[Path]) -> None:
    """Legendas vizinhas de um vídeo aberto avulso: entram só as que são dele com certeza (mesmo episódio, ou mesmo nome
    no caso de filme; "Subs/English.srt" quando a pasta só tem esse vídeo). As outras ficam de fora, sem aviso: são de
    vídeos que a pessoa não abriu."""
    for path in subs:
        folder = path.parent.parent if path.parent.name.lower() in _SUB_DIRS else path.parent
        here = [p for p in pairs if p.video.parent == folder]
        if not here:
            continue
        sf = SubtitleFile(path, subtitle_tags(path), episode_key(path))
        target = None
        if sf.key is not None:
            same = [p for p in here if p.key is not None and _match_key(p.key, sf.key,
                                                                         p.key.season is not None and sf.key.season is not None)]
            target = same[0] if len(same) == 1 else None
        else:
            target = _same_name(path, [p for p in here if p.key is None])
            if target is None and folder != path.parent and len(here) == 1 and _videos_in(folder) == 1:
                target = here[0]               # "Filme/Subs/English.srt", e o filme é o único vídeo da pasta
        if target is not None and all(x.path != path for x in target.subtitles):
            target.subtitles.append(sf)


def _videos_in(folder: Path) -> int:
    try:
        return sum(1 for n in os.listdir(folder) if Path(n).suffix.lower() in VIDEO_EXTS and TEMP_MARK not in n)
    except OSError:
        return 0


def assign(pairs: list[Pair], subs: list[Path]) -> list[SubtitleFile]:
    """Legendas que a pessoa trouxe de propósito (arrastou) para os vídeos já abertos: a pasta não importa
    (é comum baixar a legenda em Downloads com o vídeo na biblioteca). Casa pelo episódio (e pela temporada,
    quando os dois dizem) ou, em filme, pelo nome; com um vídeo só aberto, vai para ele.
    Põe em pair.subtitles e devolve as que não acharam vídeo com certeza."""
    left = []
    for path in subs:
        sf = SubtitleFile(Path(path), subtitle_tags(Path(path)), episode_key(Path(path)))
        target = None
        if sf.key is not None:
            same = [p for p in pairs if _match_key(p.key, sf.key, True)]
            if len(same) > 1:              # mesmo episódio em pastas diferentes: a da legenda, se for uma delas
                same = [p for p in same if p.video.parent == sf.path.parent] or same
            target = same[0] if len(same) == 1 else None
        else:
            target = _same_name(sf.path, [p for p in pairs if p.key is None])
        if target is None and len(pairs) == 1 and (sf.key is None or pairs[0].key is None
                                                  or _match_key(pairs[0].key, sf.key, True)):
            target = pairs[0]
        if target is None:
            left.append(sf)
        else:
            target.subtitles.append(sf)
    return left
