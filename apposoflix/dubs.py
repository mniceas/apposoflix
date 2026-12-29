"""Dublagem no idioma da pessoa: existe? onde passa? e há uma cópia dublada nos arquivos dela?

A lista é o MyDubList (CC BY 4.0, só animes, por código do MyAnimeList); o mapa do Fribb/anime-lists (ODbL) liga esse
código ao TMDB, por temporada. As duas são baixadas inteiras e consultadas aqui: nada sobre os vídeos sai do computador.
O app não procura nem baixa áudio na internet."""
from __future__ import annotations

import gzip
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr
from . import __version__
from .library import _TMDB_ID, guess_year, movie_title
from .match import TEMP_MARK, _walk
from .naming import VIDEO_EXTS, EpisodeKey, _name_before_episode, episode_key, is_main, series_name
from .tmdb import Work, _words, season_by_name, season_by_number

RAW = "https://raw.githubusercontent.com/"
LIST = "Joelis57/MyDubList/main/dubs/counts/dubbed_{}.json"
MAP = "Fribb/anime-lists/master/anime-list-full.json"
LIST_DAYS, MAP_DAYS = 7, 30
SITE = "https://mydublist.com"
LANGUAGES = {"pt-br": "portuguese", "pt-pt": "portuguese", "por": "portuguese", "eng": "english", "spa": "spanish", "es-419": "spanish",
             "fre": "french", "fra": "french", "ger": "german", "deu": "german", "ita": "italian", "kor": "korean", "pol": "polish",
             "ara": "arabic", "hin": "hindi", "chi": "chinese", "zho": "chinese", "rus": "russian", "tur": "turkish"}
_LOCK = threading.Lock()           # duas abas não baixam a mesma lista ao mesmo tempo


class DubError(Exception):
    pass


@dataclass
class About:
    """O que se sabe da dublagem de um vídeo."""
    sources: int | None = None      # quantas fontes dizem que existe; None = a obra não está no mapa (só há animes)
    where: list[str] = field(default_factory=list)      # serviços que têm a obra no país da pessoa
    link: str = ""
    file: Path | None = None        # cópia da própria pessoa com o áudio no idioma dela


class DubList:
    def __init__(self, folder: Path, language: str, base: str = RAW):
        self.folder, self.name, self.base = folder, LANGUAGES.get(language, ""), base

    def _fetch(self, path: str):
        req = urllib.request.Request(self.base + path, headers={"User-Agent": f"ApposoFlix/{__version__}", "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        except (OSError, ValueError, EOFError, http.client.HTTPException) as e:
            raise DubError(tr("não deu para baixar a lista de dublagens ({0})", getattr(e, 'reason', e))) from e

    def _kept(self, name: str, days: float, path: str, small, force: bool = False):
        """O arquivo guardado; baixa de novo quando envelhece. Sem internet, serve o velho."""
        file = self.folder / name
        try:
            old = json.loads(file.read_text(encoding="utf-8"))
            age = time.time() - file.stat().st_mtime
        except (OSError, ValueError):
            old, age = None, 0.0
        if old is not None and not force and 0 <= age < days * 86400:
            return old
        try:
            new = small(self._fetch(path))
        except DubError:
            if old is None or force:
                raise
            return old
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(new), encoding="utf-8")
        tmp.replace(file)
        return new

    def counts(self, force: bool = False) -> dict[str, int]:
        """{código do MyAnimeList: quantas fontes dizem que há dublagem}"""
        with _LOCK:
            return self._kept(f"dublagens-{self.name}.json", LIST_DAYS, LIST.format(self.name), _only_counts, force)

    def works(self) -> dict[str, list]:
        """{"serie:123": [[temporada|None, episódios antes, código], …]}"""
        with _LOCK:
            return self._kept("mapa-animes.json", MAP_DAYS, MAP, _by_work)

    def sources(self, work: Work, key: EpisodeKey | None) -> int | None:
        """Quantas fontes dizem que este episódio (ou filme) tem dublagem; None = fora do mapa."""
        if not self.name or not work.animation:
            return None
        rows = self.works().get(f"{work.kind}:{work.id}") or []
        if work.kind == "serie":
            if key is None:
                return None
            rows = [(s or 1 if len(rows) == 1 else s, before, mal) for s, before, mal in rows]
            rows = [r for r in rows if r[0] == (key.season or 1) and r[1] < key.episode]
            start = max((r[1] for r in rows), default=0)         # temporada em partes: vale a parte do episódio
            rows = [r for r in rows if r[1] == start]
        if not rows:
            return None
        counts = self.counts()
        return max(counts.get(str(mal), 0) for _, _, mal in rows)


def _only_counts(data) -> dict:
    if not isinstance(data, dict):
        raise DubError(tr("a lista de dublagens mudou de formato"))
    partial = {str(x) for x in data.get("partial") or []}
    out = {k: v for k, v in data.items() if k.isdigit() and isinstance(v, int) and k not in partial}
    if not out:
        raise DubError(tr("a lista de dublagens veio vazia"))
    return out


def _by_work(data) -> dict:
    out: dict[str, list] = {}
    for x in data if isinstance(data, list) else ():
        ids, mal = x.get("themoviedb_id"), x.get("mal_id")
        if not isinstance(ids, dict) or not mal:
            continue
        for name, kind in (("tv", "serie"), ("movie", "filme")):
            for n in ids.get(name) if isinstance(ids.get(name), list) else [ids.get(name)]:
                if n:
                    out.setdefault(f"{kind}:{n}", []).append(
                        [(x.get("season") or {}).get("tmdb"), (x.get("episode_offset") or {}).get("tmdb") or 0, mal])
    if not out:
        raise DubError(tr("o mapa de animes mudou de formato"))
    return out


def services(names: list[str]) -> list[str]:
    """Sem as variantes do mesmo serviço ("Netflix Standard with Ads", "Crunchyroll Amazon Channel")."""
    bare = [re.sub(r"\s+(?:(?:basic|standard)?\s*with ads|amazon channel|apple tv channel)\s*$", "", n, flags=re.I).strip() for n in names]
    return list(dict.fromkeys(n for n in bare if n))


# ------------------------------------------------------------------ cópia dublada nos arquivos da pessoa

_FILLER = {"part", "parte", "pt", "season", "temporada", "cour", "tv", "dublado", "dub", "dual", "audio", "completo", "complete", "ep", "episode",
           "episodio", "ova", "s"}


def _extra(words: set[str]) -> set[str]:
    return {w for w in words if w not in _FILLER and not w.isdigit() and not re.fullmatch(r"s\d+|[ivx]+", w)}


def same_video(path: Path, work: Work, key: EpisodeKey | None, names: list[str]) -> bool:
    """Este arquivo é do mesmo episódio (ou filme)? names: outros nomes da obra (o do arquivo aberto). Na dúvida, não."""
    other = episode_key(path)
    code = next((int(m[1]) for p in (path, *path.parents) if (m := _TMDB_ID.search(p.name))), None)
    if code is not None and code != work.id:
        return False
    titles = [t for t in (_words(n) for n in (work.title, work.original_title, *names) if n) if t]
    if work.kind == "filme":
        if other is not None:
            return False
        year = guess_year(path.stem, path.parent.name)
        return code is not None or (_words(movie_title(path)) in titles and (not year or not work.year or abs(year - work.year) <= 1))
    if key is None or other is None or other.part != key.part:
        return False
    text = f"{path.stem} {path.parent.name} {path.parent.parent.name}"
    seasons = {n: [name] for n, name, _ in work.season_list}
    season = other.season if other.season is not None else season_by_name(work, seasons, text)
    episode = other.episode
    if season is None:
        if len(work.season_list) < 2:
            season = key.season or 1
        elif (hit := season_by_number(work, other.episode)) is not None:
            season, episode = hit
    if (season, episode) != (key.season or 1, key.episode):
        return False
    if code is not None:
        return True
    part = set().union(*(_words(n) for n in seasons.get(season, [])))      # o nome da temporada pode vir junto
    for name in (_name_before_episode(path.stem), series_name(path)):
        have = _words(name)
        if any(t <= have and not _extra(have - t - part) or have and have == t for t in titles):
            return True
    return False


def whole(path: Path) -> bool:
    """Já baixou inteiro? (torrent: o arquivo nasce do tamanho final, com buracos)"""
    try:
        st = path.stat()
    except OSError:
        return False
    return st.st_size > 0 and st.st_blocks * 512 >= st.st_size * 0.98 and not os.path.exists(f"{path}.part")


def list_videos(folders: list[Path], stop=lambda: False) -> list[Path]:
    """Os vídeos das pastas, sem repetir as que estão dentro de outra."""
    out: dict[Path, None] = {}
    folders = list(dict.fromkeys(folders))
    for f in folders:
        if any(o != f and o in f.parents for o in folders):
            continue
        for p in _walk(f):
            if stop():
                return []
            if p.suffix.lower() in VIDEO_EXTS and TEMP_MARK not in p.name and " [ApposoFlix]" not in p.stem:
                out[p] = None
    return list(out)


def has_main(tracks) -> bool:
    return any(t.kind == "audio" and is_main(t.language) for t in tracks or [])


def dubbed_copy(videos: list[Path], work: Work, key: EpisodeKey | None, names: list[str], skip: set[Path], stop=lambda: False) -> Path | None:
    """O primeiro vídeo do mesmo episódio que tem áudio no idioma principal."""
    from .plan import tracks_from
    from .probe import ProbeError, probe
    for p in videos:
        if stop():
            return None
        if p in skip or not same_video(p, work, key, names) or not whole(p):
            continue
        try:
            if has_main(tracks_from(probe(p))):
                return p
        except (ProbeError, OSError, ValueError):
            continue
    return None
