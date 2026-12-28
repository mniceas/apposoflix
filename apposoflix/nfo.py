"""Arquivo .nfo só com o código da obra: o programa de mídia acha a obra certa e baixa ele mesmo pôster e sinopse.

Nada do TMDB além do número entra aqui: os termos deles não deixam guardar o resto por mais de 6 meses. Sem título no
arquivo, o Jellyfin usa o que ele baixar. O link depois do XML é o jeito que o Kodi pede para procurar o resto na internet.
"""
from __future__ import annotations

from pathlib import Path

from .library import Identity
from .naming import clean_release_name, is_season_dir

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def work_text(ident: Identity) -> str:
    root, page = ("tvshow", "tv") if ident.kind == "serie" else ("movie", "movie")
    return (f'{_HEAD}<{root}>\n  <uniqueid type="tmdb" default="true">{int(ident.tmdb_id)}</uniqueid>\n</{root}>\n'
            f"https://www.themoviedb.org/{page}/{int(ident.tmdb_id)}\n")


def show_folder(video: Path, names: list[str]) -> Path | None:
    """A pasta da série. None se a pasta não tem o nome dela: um tvshow.nfo em Downloads faria tudo ali virar uma série só."""
    from .tmdb import _words
    folder = video.parent.parent if is_season_dir(video.parent.name) else video.parent
    here = _words(clean_release_name(folder.name))
    for name in names:
        words = _words(name)
        if words and len(words & here) >= max(1, len(words) / 2):
            return folder
    return None


def files(video: Path, ident: Identity | None, names: list[str] = ()) -> list[tuple[Path, str]]:
    """(arquivo, conteúdo) que este vídeo precisa; vazio se a obra não foi identificada no TMDB.
    Episódio não ganha o dele: testado no Jellyfin 12.4, não acrescenta nada ao número que já está no nome."""
    if ident is None or not ident.tmdb_id:
        return []
    if ident.kind != "serie":
        return [] if (video.parent / "movie.nfo").exists() else [(video.with_suffix(".nfo"), work_text(ident))]
    folder = video.parent if ident.owns(video.parent.name) else video.parent.parent if ident.owns(video.parent.parent.name) \
        else show_folder(video, [ident.title, *names])
    return [] if folder is None else [(folder / "tvshow.nfo", work_text(ident))]


def write(wanted: list[tuple[Path, str]]) -> list[tuple[Path, str]]:
    """Grava os que ainda não existem e diz quais foram. Nunca troca um .nfo que já está lá (pode ser do programa de mídia)."""
    done = []
    for path, text in wanted:
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(text)
            done.append((path, text))
        except FileExistsError:
            pass
    return done
