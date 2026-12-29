"""Programas de mídia (Jellyfin, Plex, Emby, Kodi): como cada um lê o código do TMDB na pasta e qual está neste computador.

Série/Season 01/Série S01E01 e Filme (Ano)/Filme (Ano) servem para todos; só muda o código da pasta:
- Jellyfin e Emby: [tmdbid-123] (documentação dos dois);
- Plex: {tmdb-123};
- Kodi: {tmdb=123}, a partir do 21 e só em filmes (nas séries há relato de que o leitor de informações falha com ele)."""
from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr

TIMEOUT = 1.5


@dataclass(frozen=True)
class Program:
    key: str
    name: str              # "Biblioteca do Jellyfin…"
    of: str                # nas opções: "Na biblioteca do Jellyfin"
    show_id: str           # como o código do TMDB entra na pasta da série ("" = não entra)
    movie_id: str


PROGRAMS = {p.key: p for p in (
    Program("jellyfin", "Jellyfin", tr("do Jellyfin"), "[tmdbid-%d]", "[tmdbid-%d]"),
    Program("plex", "Plex", tr("do Plex"), "{tmdb-%d}", "{tmdb-%d}"),
    Program("emby", "Emby", tr("do Emby"), "[tmdbid-%d]", "[tmdbid-%d]"),
    Program("kodi", "Kodi", tr("do Kodi"), "", "{tmdb=%d}"),
    Program("outro", tr("Biblioteca"), tr("de biblioteca"), "", ""),
)}


def _ask(url: str) -> bytes | None:
    """Pergunta a um programa deste computador (127.0.0.1; nada sai para a rede)."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=TIMEOUT) as r:
            return r.read(20_000)
    except (OSError, ValueError):
        return None


def _on_8096() -> str:
    """Jellyfin e Emby usam a mesma porta; a resposta diz qual é."""
    try:
        data = json.loads(_ask("http://127.0.0.1:8096/System/Info/Public") or b"")
    except ValueError:
        return ""
    if not isinstance(data, dict) or "Version" not in data:
        return ""
    return "jellyfin" if "jellyfin" in str(data.get("ProductName", "")).lower() else "emby"


def detect(home: Path | None = None, root: Path = Path("/")) -> list[str]:
    """Os programas achados, do mais certo (respondendo agora) ao instalado. No Flatpak só os que respondem e o Kodi
    aparecem: as pastas do sistema não são visíveis."""
    home = home or Path.home()
    found = [_on_8096()]
    if b"MediaContainer" in (_ask("http://127.0.0.1:32400/identity") or b""):
        found.append("plex")
    for key, folders in (("jellyfin", (root / "var/lib/jellyfin", root / "etc/jellyfin", home / ".local/share/jellyfin")),
                         ("plex", (root / "var/lib/plexmediaserver",)), ("emby", (root / "var/lib/emby",)),
                         ("kodi", (home / ".kodi", home / ".var/app/tv.kodi.Kodi"))):
        if any(_exists(f) for f in folders):
            found.append(key)
    return [k for k in dict.fromkeys(found) if k]


def _exists(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False
