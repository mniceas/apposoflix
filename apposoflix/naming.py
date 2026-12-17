"""Reconhece episódio, idioma e marcações (forçada, SDH) pelo nome do arquivo.

Os nomes de vídeo e de legenda quase nunca batem ("Show - 05 [BD-1080p].mkv" e
"Show.S01E05.pt-BR.srt"), então o pareamento é pelo número do episódio (e da temporada, se houver).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTS = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".webm", ".ts", ".m2ts", ".wmv", ".flv", ".mpg", ".mpeg"}
SUB_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".sup", ".idx"}


@dataclass(frozen=True)
class EpisodeKey:
    season: int | None
    episode: int

    def label(self) -> str:
        return f"S{self.season:02d}E{self.episode:02d}" if self.season is not None else f"E{self.episode:02d}"


# Ordem importa: o primeiro padrão que casar vence.
_PATTERNS = [
    # S01E05, S01 E05, s1e5, S01.E05, S01E05E06 (pega o primeiro)
    re.compile(r"(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,4})(?!\d)", re.I),
    # 1x05
    re.compile(r"(?<![a-z0-9])(\d{1,2})x(\d{2,4})(?![a-z0-9])", re.I),
    # Episode 5, Ep 05, Ep.05, E05, Episódio 5, Capítulo 5
    re.compile(r"(?<![a-z0-9])(?:episode|episodio|episódio|epis|ep|e|cap[ií]tulo|cap)[ ._-]*(\d{1,4})(?!\d)", re.I),
    # "Show - 05 [BD]", "Show - 05v2", "Show_-_05"
    re.compile(r"(?:^|[ _])-[ _]+(\d{1,4})(?:v\d)?(?=$|[ ._\[\(-])", re.I),
]
# Números que nunca são episódio: resolução, codecs, anos, áudio 5.1 etc.
_NOISE = re.compile(
    r"\[[^\]]*\]|\((?:19|20)\d\d\)|\b(?:2160|1080|720|576|480|360)[pi]\b|\b[xh]\.?26[45]\b|\bhevc\b|\bav1\b"
    r"|\b\d\.\d\b|\b(?:19|20)\d\d\b|\b10bit\b|\b8bit\b|\bddp?\d\.\d\b|\baac\d?\.?\d?\b",
    re.I,
)
_SEASON_DIR = re.compile(r"^(?:s|season|temporada|temp)[ ._-]*(\d{1,2})$", re.I)


def episode_key(path: str | Path) -> EpisodeKey | None:
    """Temporada/episódio pelo nome do arquivo; a temporada também pode vir da pasta (ex.: "S4")."""
    p = Path(path)
    name = p.stem
    season = None
    ep = None
    for i, pat in enumerate(_PATTERNS):
        target = name if i < 2 else _NOISE.sub(" ", name)
        m = pat.search(target)
        if m:
            if i < 2:
                season, ep = int(m.group(1)), int(m.group(2))
            else:
                ep = int(m.group(1))
            break
    if ep is None:
        # Último recurso: um número solto (sem resolução, ano, codecs) — o último do nome.
        nums = re.findall(r"(?<![a-z0-9])(\d{1,3})(?![0-9])", _NOISE.sub(" ", name), re.I)
        if not nums:
            return None
        ep = int(nums[-1])
    if season is None:
        m = _SEASON_DIR.match(p.parent.name.strip())
        if m:
            season = int(m.group(1))
    return EpisodeKey(season, ep)


# --- idioma -------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Language:
    code: str   # ISO 639-2 (o que MKV/MP4 e o Jellyfin entendem): por, eng…
    name: str   # nome para o título da faixa


LANGUAGES = {
    "pt-br": Language("por", "Português (Brasil)"),
    "pt-pt": Language("por", "Português (Portugal)"),
    "por": Language("por", "Português"),
    "eng": Language("eng", "English"),
    "spa": Language("spa", "Español"),
    "es-419": Language("spa", "Español (Latinoamérica)"),
    "jpn": Language("jpn", "日本語"),
    "fre": Language("fre", "Français"),
    "ger": Language("ger", "Deutsch"),
    "ita": Language("ita", "Italiano"),
    "kor": Language("kor", "한국어"),
    "chi": Language("chi", "中文"),
    "rus": Language("rus", "Русский"),
    "und": Language("und", ""),
}
# Palavras no nome do arquivo → chave em LANGUAGES
_LANG_TOKENS = {
    "brazilian": "pt-br", "brasil": "pt-br", "brazil": "pt-br",
    "pt": "por", "por": "por", "portuguese": "por", "portugues": "por", "português": "por",
    "en": "eng", "eng": "eng", "english": "eng", "ingles": "eng", "inglês": "eng",
    "es": "spa", "spa": "spa", "esp": "spa", "spanish": "spa", "espanol": "spa", "español": "spa",
    "lat": "es-419", "latino": "es-419",
    "ja": "jpn", "jp": "jpn", "jpn": "jpn", "japanese": "jpn", "japones": "jpn", "japonês": "jpn",
    "fr": "fre", "fre": "fre", "fra": "fre", "french": "fre",
    "de": "ger", "ger": "ger", "deu": "ger", "german": "ger",
    "it": "ita", "ita": "ita", "italian": "ita",
    "ko": "kor", "kor": "kor", "korean": "kor",
    "zh": "chi", "chi": "chi", "zho": "chi", "chinese": "chi",
    "ru": "rus", "rus": "rus", "russian": "rus",
}
_FORCED = {"forced", "forcada", "forçada", "forcado", "forçado", "signs", "foreign"}
_SDH = {"sdh", "cc", "hi"}


@dataclass(frozen=True)
class SubTags:
    language: str        # chave em LANGUAGES
    forced: bool
    sdh: bool


def subtitle_tags(path: str | Path) -> SubTags:
    """Idioma e marcações pelo nome da legenda (ex.: "Show.S01E05.pt-BR.forced.srt")."""
    name = Path(path).stem.lower()
    lang = None
    # pt-BR, pt_br, pt.br, ptbr, pt-PT, es-419 inteiros primeiro (antes de quebrar em pedaços)
    for rx, key in ((r"pt[ ._-]?br", "pt-br"), (r"pt[ ._-]?pt", "pt-pt"), (r"es[ ._-]?419", "es-419")):
        if re.search(rf"(?<![a-z0-9]){rx}(?![a-z0-9])", name):
            lang = key
            break
    tokens = [t for t in re.split(r"[ ._\-\[\]()]+", name) if t]
    if lang is None:
        # De trás para frente: o idioma costuma vir no fim ("…S01E05.en.srt")
        for t in reversed(tokens):
            if t in _LANG_TOKENS:
                lang = _LANG_TOKENS[t]
                break
    return SubTags(lang or "und", any(t in _FORCED for t in tokens), any(t in _SDH for t in tokens))
