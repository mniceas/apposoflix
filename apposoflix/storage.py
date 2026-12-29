"""Quanto ocupa o que o app guarda, e limpar. Só apaga o que o próprio app criou nas pastas dele."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QSettings

from .i18n import tr
from . import config

# a pasta das legendas pode ser uma escolhida pela pessoa, com outros arquivos: lá só valem os nomes que o app dá
_OURS = re.compile(r" \[((OpenSubtitles|SubDL) \d+|transcrição|transcrição em inglês|transcrição traduzida|tradução|lida da imagem|editada( \d+)?|faixa \d+)\]\.[\w-]+\.(srt|ass|ssa|vtt|sup)$")
KINDS = (("legendas", tr("Legendas baixadas, traduzidas, transcritas, lidas e editadas")),
         ("tmdb", tr("Pôsteres e informações do TMDB")),
         ("buscas", tr("Buscas de legendas")),
         ("amostras", tr("Trechos do “Testar um trecho”")))


def files(settings: QSettings, kind: str) -> list[Path]:
    subs = kind == "legendas"
    # as da pasta interna entram mesmo depois de escolher outra pasta
    folders = {d for k in ("baixadas", "geradas", "traduzidas")
               for d in (config.subtitles_dir(settings, k), config.cache_dir() / f"legendas-{k}")} if subs \
        else {config.cache_dir() / kind}
    out = []
    for d in folders:
        try:
            out += [p for p in d.iterdir() if p.is_file() and not p.is_symlink() and (not subs or _OURS.search(p.name))]
        except OSError:                 # ainda não existe, ou o disco não está montado
            pass
    return out


def usage(settings: QSettings, kind: str) -> tuple[int, int]:
    """(arquivos, bytes)"""
    sizes = []
    for p in files(settings, kind):
        try:
            sizes.append(p.stat().st_size)
        except OSError:
            pass
    return len(sizes), sum(sizes)


def clear(settings: QSettings, kind: str, keep: set[Path] = frozenset()) -> int:
    """Apaga, menos as que estão em uso (keep). Devolve quantas em uso ficaram."""
    kept = 0
    for p in files(settings, kind):
        if p in keep:
            kept += 1
            continue
        try:
            p.unlink()
        except OSError:
            pass
    return kept
