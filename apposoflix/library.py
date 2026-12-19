"""Nomes e pastas no padrão do Jellyfin.

Séries:  "Série (Ano) [tmdbid-123]/Season 03/Série S03E05.mkv"
Filmes:  "Filme (Ano) [tmdbid-456]/Filme (Ano).mkv"

O "[tmdbid-…]" no nome da pasta faz o Jellyfin identificar a obra certa sem adivinhar
(documentação do Jellyfin: "Movies" e "Shows"). Sem TMDB, o nome e o ano vêm dos arquivos/pastas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .naming import EpisodeKey, clean_release_name, is_season_dir, series_name

_YEAR = re.compile(r"(?<![0-9])(19[2-9]\d|20[0-4]\d)(?![0-9])")
_PAREN_YEAR = re.compile(r"\s*[\(\[]\s*(19[2-9]\d|20[0-4]\d)\s*[\)\]]")
_BAD = re.compile(r'[/\\:*?"<>|]+')


def safe(text: str) -> str:
    """Tira caracteres que NTFS/Windows não aceitam (o SSD do Jellyfin costuma ser NTFS)."""
    text = _BAD.sub(lambda m: " - " if ":" in m.group(0) else " ", text)
    return re.sub(r"\s+", " ", text).strip(" .")


def guess_year(*names: str) -> int | None:
    """Ano entre parênteses vence; senão um ano solto que não seja resolução/codec."""
    for n in names:
        m = _PAREN_YEAR.search(n or "")
        if m:
            return int(m.group(1))
    for n in names:
        m = _YEAR.search(re.sub(r"\d{3,4}p|[xh]\.?26[45]", " ", n or "", flags=re.I))
        if m:
            return int(m.group(1))
    return None


def strip_year(name: str) -> str:
    name = _PAREN_YEAR.sub("", name)
    return re.sub(r"\s*\[tmdbid-\d+\]|\s*\[tvdbid-\d+\]|\s*\[imdbid-tt\d+\]", "", name).strip(" -.")


def movie_title(path: Path) -> str:
    """Nome do filme pelo arquivo (ou pela pasta, se o arquivo tiver cara de release ruim)."""
    stem = path.stem.replace("[ApposoFlix]", "")
    title = clean_release_name(stem)
    # "Filme.2001.1080p" → corta no ano
    m = _YEAR.search(title)
    if m and m.start() > 2:
        title = title[:m.start()]
    title = strip_year(title).strip(" -.([")
    if len(title) < 2:
        title = strip_year(clean_release_name(path.parent.name))
    return title


def show_title(path: Path) -> str:
    return strip_year(series_name(path))


def show_year(path: Path) -> int | None:
    parent = path.parent
    top = parent.parent if is_season_dir(parent.name) else parent
    return guess_year(top.name, parent.name, path.stem)


@dataclass
class Identity:
    """O que o arquivo é, para nomes e metadados."""
    kind: str                    # "serie" | "filme"
    title: str
    year: int | None = None
    tmdb_id: int | None = None

    def folder(self, with_id: bool = True) -> str:
        name = self.title + (f" ({self.year})" if self.year else "")
        if with_id and self.tmdb_id:
            name += f" [tmdbid-{self.tmdb_id}]"
        return safe(name)


def identify(path: Path, key: EpisodeKey | None) -> Identity:
    if key is not None:
        return Identity("serie", show_title(path), show_year(path))
    return Identity("filme", movie_title(path), guess_year(path.stem, path.parent.name))


def jellyfin_stem(ident: Identity, key: EpisodeKey | None) -> str:
    """Nome do arquivo (sem extensão)."""
    if ident.kind == "serie" and key is not None:
        return safe(f"{ident.title} S{(key.season if key.season is not None else 1):02d}E{key.episode:02d}")
    return safe(ident.title + (f" ({ident.year})" if ident.year else ""))


def library_path(root: Path, ident: Identity, key: EpisodeKey | None, ext: str, with_id: bool = True) -> Path:
    """Caminho completo dentro da biblioteca (pasta raiz escolhida pelo usuário)."""
    stem = jellyfin_stem(ident, key)
    if ident.kind == "serie" and key is not None:
        return root / ident.folder(with_id) / f"Season {(key.season if key.season is not None else 1):02d}" / f"{stem}.{ext}"
    return root / ident.folder(with_id) / f"{stem}.{ext}"


def library_root_here(video: Path, ident: Identity) -> Path:
    """Onde criar a pasta completa "junto do vídeo": na pasta dele (ou na da série, se ele está em Season N),
    para as temporadas abertas juntas caírem na mesma pasta principal."""
    folder = video.parent
    if is_season_dir(folder.name):
        folder = folder.parent
    if folder.name in (ident.folder(), ident.folder(False)):     # já é a pasta da obra: não cria outra dentro
        folder = folder.parent
    return folder
