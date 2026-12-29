"""Bibliotecas do programa de mídia (Jellyfin, Plex…): cada pessoa divide de um jeito (Séries, Filmes, Animes, Doramas…).

Acha as pastas a partir da pasta dos vídeos, sugere o tipo de cada uma e escolhe para onde vai cada vídeo."""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr
from .library import Identity, guess_year, strip_year
from .naming import VIDEO_EXTS, episode_key, is_season_dir

TYPES = (("serie", tr("Séries")), ("filme", tr("Filmes")), ("anime", tr("Animes")), ("dorama", tr("Doramas")),
         ("filme_anime", tr("Filmes de anime")), ("manual", tr("Só quando eu escolher")))
FILMS = {"filme", "filme_anime"}
_NAMES = {"anime": {"anime", "animes"},
          "dorama": {"dorama", "doramas", "kdrama", "kdramas", "jdrama", "jdramas", "cdrama", "cdramas"},
          "filme": {"filme", "filmes", "movie", "movies", "film", "films", "cinema", "pelicula", "peliculas"},
          "serie": {"serie", "series", "seriado", "seriados", "show", "shows", "tv", "novela", "novelas", "tvshows"}}
# Nome de biblioteca que não diz se é série ou filme: o conteúdo decide ("Desenhos", "Documentários", "Kids")
_BY_CONTENT = {"animacao", "animacoes", "desenho", "desenhos", "animado", "animados", "cartoon", "cartoons", "animation",
               "documentario", "documentarios", "documentary", "documentaries", "docs", "infantil", "infantis",
               "kids", "criancas", "familia", "family"}
_EXTRA = {"meus", "minhas", "my", "os", "as", "de", "do", "da", "dos", "das", "e", "jellyfin", "4k", "hd", "fullhd", "uhd",
          "1080p", "720p", "dublados", "dubladas", "legendados", "legendadas", "dual", "novos", "novas", "antigos", "antigas",
          "classicos", "classicas", "nacionais", "estrangeiros", "brasileiros", "brasileiras", "coreanos", "coreanas",
          "japoneses", "japonesas", "chineses", "chinesas", "asiaticos", "asiaticas", "tailandeses", "lancamentos",
          "colecao", "favoritos", "favoritas", "old", "new", "classic", "classics", "hdr"}        # "Meus filmes 4K", "Doramas Coreanos"
CONTENT = "conteudo"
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


def _library_words(name: str) -> set[str]:
    text = re.sub(r"\b(?:[kjc]|asian|asiaticos?|asiaticas?|korean)[- ]?dramas?\b", "kdrama", _plain(name))
    text = re.sub(r"\btv[- ]shows?\b", "tvshows", text)
    return set(text.split()) - _EXTRA


def kind_by_name(name: str) -> str:
    """Só vale se o nome inteiro é de biblioteca ("TV Shows", "Meus filmes", "Doramas Coreanos"), não "The Truman Show".
    "Filmes de Anime" = filme_anime; "Filmes e Séries" não diz o tipo."""
    words = _library_words(name)
    core = words - _BY_CONTENT                      # "Filmes Infantis" é filme; "Infantil" sozinho, o conteúdo diz
    if not core or any(not any(w in known for known in _NAMES.values()) for w in core):
        return ""
    kinds = {k for w in core for k, known in _NAMES.items() if w in known}
    if kinds == {"filme", "anime"}:
        return "filme_anime"
    return kinds.pop() if len(kinds) == 1 else ""


def library_name(name: str) -> str:
    """Tipo pelo nome, ou CONTENT quando o nome é de biblioteca mas não diz série/filme ("Desenhos", "Kids")."""
    words = _library_words(name)
    return kind_by_name(name) or (CONTENT if words and words <= _BY_CONTENT else "")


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
    if library_name(root.name) == CONTENT and _kind_by_content(root):
        return [Shelf(root, _kind_by_content(root))]
    folders = [Path(e.path) for e in _entries(root) if _is_dir(e)]
    named = [Shelf(d, kind_by_name(d.name)) for d in folders]
    if not any(s.kind or library_name(s.name) for s in named):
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
    # "~/Jellyfin Server Media", "~/Plex Media", "~/Mídia": pasta pessoal com nome de servidor de mídia
    out += [Path(e.path) for e in _entries(Path.home()) if _is_dir(e) and re.search(r"jellyfin|plex|emby|kodi|\bmidias?\b|\bmedia\b", _plain(e.name))]
    return list(dict.fromkeys(out))


def suggest(where: list[Path] | None = None) -> list[Shelf]:
    """Procura sozinho: o lugar com mais pastas de nome conhecido (pelo menos duas)."""
    best: list[Shelf] = []
    for root in places() if where is None else where:
        for folder in [root, *(root / n for n in ("Jellyfin", "jellyfin", "Media", "media"))]:
            named = _named(folder)
            if len(named) >= 2 and len(named) > len(best):
                best = named
    return best


# ------------------------------------------------------------------ para onde vai cada vídeo

_LISTED: dict[Path, tuple[float, dict]] = {}


def _title_key(text: str) -> str:
    """"Obra: Subtítulo" e a pasta "Obra - Subtítulo" (o ":" não vale no NTFS) são o mesmo nome."""
    return " ".join(_plain(text).replace("-", " ").split())


def _works(folder: Path) -> dict[str, set]:
    """{nome da obra: anos} que já estão na biblioteca. Guardado por 30 s: a janela pergunta a toda hora."""
    when, names = _LISTED.get(folder, (0.0, {}))
    if not when or time.monotonic() - when > 30:
        names = {}
        for e in _entries(folder):
            names.setdefault(_title_key(strip_year(e.name)), set()).add(guess_year(e.name))
        _LISTED[folder] = (time.monotonic(), names)
    return names


def _has(shelf: Shelf, ident: Identity, work) -> bool:
    from .library import existing_folder
    if existing_folder(shelf.folder, ident):         # a pasta com o código do TMDB, em qualquer idioma
        return True
    names = _works(shelf.folder)
    for title in {ident.title, getattr(work, "title", ""), getattr(work, "original_title", "")} - {""}:
        years = names.get(_title_key(title))
        if years and (not ident.year or None in years or ident.year in years):
            return True
    return False


def kind_of(ident: Identity, work=None) -> str:
    if work is None:
        return ident.kind
    # série animada do Japão, da China, da Coreia… é anime (pedido do usuário: um desenho chinês ia para Séries); filme animado
    # desses países vai para Filmes (pedido dele); só o japonês vai para "Filmes de anime", e só se existir essa biblioteca
    if ident.kind == "filme":
        return "filme_anime" if work.animation and "JP" in set(work.countries) else "filme"
    countries = set(work.countries)
    if work.animation:
        return "anime" if countries & ASIA else "serie"
    return "dorama" if countries & ASIA else "serie"


def route(shelves: list[Shelf], ident: Identity, work=None) -> Path | None:
    """A biblioteca deste vídeo: onde a obra já está; senão a do tipo dela (anime e dorama sem biblioteca
    própria vão para Séries)."""
    same = [s for s in shelves if fits(s.kind, ident)]
    for s in same:
        if _has(s, ident, work):
            return s.folder
    for kind in dict.fromkeys((kind_of(ident, work), ident.kind)):
        for s in shelves:
            if s.kind == kind:
                return s.folder
    return None


def fits(kind: str, ident: Identity) -> bool:
    """Uma biblioteca deste tipo aceita esta obra? (anime e dorama são séries; filme de anime é filme)"""
    return kind == "manual" or (kind in FILMS) == (ident.kind == "filme")


_NAMED: dict[Path, tuple[float, list]] = {}


def _named(folder: Path) -> list[Shelf]:
    """Bibliotecas pelo NOME das subpastas; "Desenhos", "Kids" etc. pelo que já têm dentro. Guardado por 30 s."""
    when, out = _NAMED.get(folder, (0.0, []))
    if not when or time.monotonic() - when > 30:
        out = []
        for e in _entries(folder):
            if _is_dir(e):
                kind = library_name(e.name)
                kind = _kind_by_content(Path(e.path)) if kind == CONTENT else kind
                if kind:
                    out.append(Shelf(Path(e.path), kind))
        _NAMED[folder] = (time.monotonic(), out)
    return out


def refine(folder: Path, ident: Identity, work=None) -> Path:
    """A pasta escolhida tem bibliotecas dentro ("Jellyfin/SÉRIE", "Jellyfin/FILMES"): vai para a do tipo certo.
    Escolheu FILMES e é série: a irmã SÉRIE, se existir. Senão, a própria pasta."""
    shelves = _named(folder)
    own = kind_by_name(folder.name)
    if not shelves and own and not fits(own, ident):
        shelves = [s for s in _named(folder.parent) if s.folder != folder]
    return (route(shelves, ident, work) if shelves else None) or folder
