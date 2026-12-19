"""Bibliotecas do programa de mídia (Jellyfin, Plex…): cada pessoa divide de um jeito (Séries, Filmes, Animes, Doramas…).

Acha as pastas a partir da pasta dos vídeos, sugere o tipo de cada uma e escolhe para onde vai cada vídeo."""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .library import Identity, guess_year, strip_year
from .naming import VIDEO_EXTS, episode_key, is_season_dir

TYPES = (("serie", "Séries"), ("filme", "Filmes"), ("anime", "Animes"), ("dorama", "Doramas"),
         ("manual", "Só quando eu escolher"))
_NAMES = {"anime": {"anime", "animes"},
          "dorama": {"dorama", "doramas", "kdrama", "kdramas", "jdrama", "jdramas", "cdrama", "cdramas"},
          "filme": {"filme", "filmes", "movie", "movies", "film", "films", "cinema", "pelicula", "peliculas"},
          "serie": {"serie", "series", "seriado", "seriados", "show", "shows", "tv"}}
_EXTRA = {"meus", "minhas", "my", "os", "as", "de", "jellyfin", "4k", "hd", "fullhd", "1080p", "dublados", "dubladas",
          "legendados", "legendadas", "novos", "novas"}        # "Meus filmes 4K"
_SKIP = {"system volume information", "recovery", "lost+found", "extras"}
ASIA = {"JP", "KR", "CN", "TW", "HK", "TH"}


@dataclass(frozen=True)
class Shelf:
    folder: Path
    kind: str

    @property
    def name(self) -> str:
        return self.folder.name or str(self.folder)


def _plain(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^\w-]+|_", " ", text).strip()


def kind_by_name(name: str) -> str:
    """Só vale se o nome inteiro é de biblioteca ("TV Shows", "Meus filmes"), não "The Truman Show"."""
    words = set(re.sub(r"\b([kjc])[- ]dramas?\b", r"\1drama", _plain(name)).split()) - _EXTRA
    return next((k for k, known in _NAMES.items() if words and words <= known), "")


def _entries(folder: Path) -> list[os.DirEntry]:
    try:
        with os.scandir(folder) as it:
            return sorted((e for e in it if not e.name.startswith((".", "$")) and e.name.lower() not in _SKIP),
                          key=lambda e: e.name.lower())
    except OSError:
        return []


def _is_dir(e: os.DirEntry) -> bool:
    try:
        return e.is_dir()
    except OSError:
        return False


def _kind_by_content(folder: Path, sample: int = 12) -> str:
    """Olha só algumas obras: temporadas ou episódios = série; um vídeo por pasta = filme; sem vídeo = nada."""
    series = movies = 0
    for work in [e for e in _entries(folder) if _is_dir(e)][:sample]:
        inside = _entries(Path(work.path))
        videos = [e.name for e in inside if os.path.splitext(e.name)[1].lower() in VIDEO_EXTS]
        if any(_is_dir(e) and is_season_dir(e.name) for e in inside) or sum(episode_key(v) is not None for v in videos) > 1:
            series += 1
        elif videos:
            movies += 1
    return "" if not series + movies else "serie" if series >= movies else "filme"


def find(root: Path) -> list[Shelf]:
    """As bibliotecas dentro de uma pasta (ou a própria pasta, se ela já é uma). Só lê nomes."""
    if kind_by_name(root.name):
        return [Shelf(root, kind_by_name(root.name))]
    folders = [Path(e.path) for e in _entries(root) if _is_dir(e)]
    named = [Shelf(d, kind_by_name(d.name)) for d in folders]
    if not any(s.kind for s in named):
        own = _kind_by_content(root)             # escolheu direto a pasta que tem as séries ou os filmes
        if own:
            return [Shelf(root, own)]
    return [s for s in (Shelf(x.folder, x.kind or _kind_by_content(x.folder)) for x in named) if s.kind]


def places() -> list[Path]:
    """Onde a pasta dos vídeos costuma estar: discos montados e a pasta Vídeos."""
    out = [Path(e.path) for e in _entries(Path("/mnt")) if _is_dir(e)] + [Path("/mnt")]
    for base in ("/run/media", "/media"):
        for e in _entries(Path(base)):
            if _is_dir(e):
                out += [Path(e.path), *(Path(x.path) for x in _entries(Path(e.path)) if _is_dir(x))]
    out += [Path.home() / n for n in ("Vídeos", "Videos", "Jellyfin")]
    return out


def suggest(where: list[Path] | None = None) -> list[Shelf]:
    """Procura sozinho: o lugar com mais pastas de nome conhecido (pelo menos duas)."""
    best: list[Shelf] = []
    for root in places() if where is None else where:
        for folder in [root, *(root / n for n in ("Jellyfin", "jellyfin", "Media", "media"))]:
            named = [Shelf(Path(e.path), kind_by_name(e.name)) for e in _entries(folder) if _is_dir(e) and kind_by_name(e.name)]
            if len(named) >= 2 and len(named) > len(best):
                best = named
    return best


# ------------------------------------------------------------------ para onde vai cada vídeo

_LISTED: dict[Path, tuple[float, dict]] = {}


def _works(folder: Path) -> dict[str, set]:
    """{nome da obra: anos} que já estão na biblioteca. Guardado por 30 s: a janela pergunta a toda hora."""
    when, names = _LISTED.get(folder, (0.0, {}))
    if not when or time.monotonic() - when > 30:
        names = {}
        for e in _entries(folder):
            names.setdefault(_plain(strip_year(e.name)), set()).add(guess_year(e.name))
        _LISTED[folder] = (time.monotonic(), names)
    return names


def _has(shelf: Shelf, ident: Identity, work) -> bool:
    names = _works(shelf.folder)
    for title in {ident.title, getattr(work, "title", ""), getattr(work, "original_title", "")} - {""}:
        years = names.get(_plain(title))
        if years and (not ident.year or None in years or ident.year in years):
            return True
    return False


def kind_of(ident: Identity, work=None) -> str:
    if ident.kind != "serie" or work is None:
        return ident.kind
    countries = set(work.countries)
    if work.animation:
        return "anime" if "JP" in countries else "serie"
    return "dorama" if countries & ASIA else "serie"


def route(shelves: list[Shelf], ident: Identity, work=None) -> Path | None:
    """A biblioteca deste vídeo: onde a obra já está; senão a do tipo dela (anime e dorama sem biblioteca
    própria vão para Séries)."""
    same = [s for s in shelves if (s.kind == "filme") == (ident.kind == "filme") or s.kind == "manual"]
    for s in same:
        if _has(s, ident, work):
            return s.folder
    for kind in dict.fromkeys((kind_of(ident, work), ident.kind)):
        for s in shelves:
            if s.kind == kind:
                return s.folder
    return None
