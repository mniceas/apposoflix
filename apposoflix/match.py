"""Pareia vídeos e legendas (pelo episódio) e monta a lista de trabalhos."""
from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .naming import SUB_EXTS, VIDEO_EXTS, EpisodeKey, SubTags, episode_key, subtitle_tags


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


def _match_key(a: EpisodeKey | None, b: EpisodeKey | None, use_season: bool) -> bool:
    if a is None or b is None:
        return False
    if use_season and a.season is not None and b.season is not None:
        return a == b
    return a.episode == b.episode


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
        if target:
            target.subtitles.append(s)
        else:
            left.append(s)
    return pairs, left
