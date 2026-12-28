"""Nomes e pastas no padrão do Jellyfin e dos outros programas de mídia (ver mediaserver.py).

Séries:  "Série (Ano) [tmdbid-123]/Season 03/Série S03E05.mkv"
Filmes:  "Filme (Ano) [tmdbid-456]/Filme (Ano).mkv"

O "[tmdbid-…]" no nome da pasta faz o programa identificar a obra certa sem adivinhar; cada um escreve
esse código de um jeito. Sem TMDB, o nome e o ano vêm dos arquivos/pastas.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .mediaserver import PROGRAMS, Program
from .naming import EpisodeKey, clean_release_name, is_season_dir, series_name

_YEAR = re.compile(r"(?<![0-9])(19[2-9]\d|20[0-4]\d)(?![0-9])")
_PAREN_YEAR = re.compile(r"\s*[\(\[]\s*(19[2-9]\d|20[0-4]\d)\s*[\)\]]")
_BAD = re.compile(r'[/\\:*?"<>|]+')


# [tmdbid-1], [tmdbid=1], {tmdb-1}, {tmdb=1}, (tmdb-1)… e os mesmos com tvdb e imdb
_ANY_ID = re.compile(r"\s*[\[({](?:tmdb|tvdb|imdb)(?:id)?[-=](?:tt)?\d+[\])}]", re.I)
_TMDB_ID = re.compile(r"[\[({]tmdb(?:id)?[-=](\d+)[\])}]", re.I)
_program = PROGRAMS["jellyfin"]


def set_program(key: str) -> None:
    """Para qual programa de mídia as pastas são feitas (Configurações → Pastas). Vale no app todo."""
    global _program
    _program = PROGRAMS.get(key, PROGRAMS["jellyfin"])


def program() -> Program:
    return _program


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
        m = _YEAR.search(re.sub(r"\d{3,4}\s?[x×]\s?\d{3,4}|\d{3,4}p|[xh]\.?26[45]", " ", n or "", flags=re.I))
        if m:
            return int(m.group(1))
    return None


def strip_year(name: str) -> str:
    name = _PAREN_YEAR.sub("", name)
    return _ANY_ID.sub("", name).strip(" -.")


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
        tag = _program.show_id if self.kind == "serie" else _program.movie_id
        if with_id and self.tmdb_id and tag:
            name += " " + tag % self.tmdb_id
        return safe(name)

    def owns(self, folder: str) -> bool:
        """Esta pasta já é desta obra? Pelo código do TMDB, escrito no jeito de qualquer programa."""
        m = _TMDB_ID.search(folder)
        year = guess_year(folder)
        return bool(m and self.tmdb_id and int(m.group(1)) == self.tmdb_id and (not year or not self.year or year == self.year))


def identify(path: Path, key: EpisodeKey | None) -> Identity:
    if key is not None:
        return Identity("serie", show_title(path), show_year(path))
    return Identity("filme", movie_title(path), guess_year(path.stem, path.parent.name))


def jellyfin_stem(ident: Identity, key: EpisodeKey | None) -> str:
    """Nome do arquivo (sem extensão)."""
    if ident.kind == "serie" and key is not None:
        # episódio dividido em arquivos: "… S04E01 - pt1", "… - pt2" (Jellyfin e Plex juntam as partes num item só)
        return safe(f"{ident.title} S{(key.season if key.season is not None else 1):02d}E{key.episode:02d}"
                    + (f" - pt{key.part}" if key.part else ""))
    return safe(ident.title + (f" ({ident.year})" if ident.year else ""))


_LISTED: dict[Path, tuple[float, list[str]]] = {}


def existing_folder(root: Path, ident: Identity) -> str | None:
    """A pasta que a obra já tem ali, mesmo feita com o código de outro programa ou o título em outro idioma:
    os episódios novos vão para ela em vez de criar outra. A lista vale 30 s (a janela pergunta a toda hora)."""
    if not ident.tmdb_id:
        return None
    when, names = _LISTED.get(root, (0.0, []))
    if not when or time.monotonic() - when > 30:
        try:
            names = sorted(e.name for e in os.scandir(root) if _TMDB_ID.search(e.name))
        except OSError:
            names = []
        _LISTED[root] = (time.monotonic(), names)
    return next((n for n in names if ident.owns(n)), None)


def library_path(root: Path, ident: Identity, key: EpisodeKey | None, ext: str, with_id: bool = True) -> Path:
    """Caminho completo dentro da biblioteca (pasta raiz escolhida pelo usuário)."""
    stem = jellyfin_stem(ident, key)
    folder = existing_folder(root, ident) or ident.folder(with_id)
    if ident.kind == "serie" and key is not None:
        return root / folder / f"Season {(key.season if key.season is not None else 1):02d}" / f"{stem}.{ext}"
    return root / folder / f"{stem}.{ext}"


def library_root_here(video: Path, ident: Identity) -> Path:
    """Onde criar a pasta completa "junto do vídeo": na pasta dele (ou na da série, se ele está em Season N),
    para as temporadas abertas juntas caírem na mesma pasta principal."""
    folder = video.parent
    if is_season_dir(folder.name):
        folder = folder.parent
    if folder.name in (ident.folder(), ident.folder(False)) or ident.owns(folder.name):     # já é a pasta da obra: não cria outra dentro
        folder = folder.parent
    return folder
