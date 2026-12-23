"""Nome de faixa que só diz o grupo, o site ou os dados técnicos ("[Grupo]_CR_AVC", "DTS 1509 Kbps") → o que sobra de útil.

Só mexe quando há sinal claro de lixo: "BR Completa", "Comentários do diretor", "Original" ficam como estão."""
from __future__ import annotations

import re

_SITE = re.compile(r"https?://|\bwww\.|\b[\w-]{3,}\.(?:com|net|org|info|tv|io|me|to|cc|site|xyz)\b", re.I)
_TECH = re.compile(
    r"\b(?:\d{3,4}[pi]|[xh][ .]?26[45]|hevc|avc|av1|xvid|web-?(?:dl|rip)|blu-?ray|b[dr]-?rip|dvd-?rip|hdtv|remux|hdr10\+?|\d+ ?bits?"
    r"|\d+(?:[.,]\d+)? ?[kKmM](?:bps|b/s)|\d+(?:[.,]\d+)? ?kHz|\d+ ?[MG]B|e?-?ac-?3|(?:he-?)?aac|dts(?:-?(?:hd|x|es))?(?: ?ma| core)?|true-?hd|flac|opus"
    r"|dolby(?: digital| atmos)?(?: plus)?|dd[p+]?(?= ?\d)|untouched)(?:\b|(?=\d\.\d))", re.I)
_CHANNELS = re.compile(r"(?<![\d.])[1257]\.[01](?![\d.])|\b\d ?ch\b", re.I)
_SOURCE = re.compile(r"^(?:CR|NF|AMZN|DSNP|HMAX|MAX|HULU|ATVP|PCOK|PMTP|HIDI?VE|B-?Global)_", re.I)       # "CR_Portuguese(Brazil)"
_GROUP = re.compile(r"^\s*(?:\[[^\]]*\][\s_-]*)+")
_RELEASE = re.compile(r"\w+(?:\.\w+){3,}")                    # "Nome.Do.Filme.2020.1080p…"
_BY = re.compile(r"\bby\s+[\w.-]+\s*$", re.I)                 # "… By Fulano"
_KEEP = re.compile(r"coment|comment|sign|song|can[cç]|original|director|diretor|descri|forced|for[cç]ad|\bsdh\b", re.I)
_WORDS = re.compile(r"[^\W\d_]+")
# palavras que só repetem o idioma ou o formato: o app já escreve o idioma em português
_PLAIN = set("""portuguese portugues português brazil brazilian brasil brasileiro portugal european europeu english ingles inglês
japanese japones japonês korean coreano chinese chines chinês mandarin cantonese spanish espanhol español castellano latin american
latino america french frances francês français german alemao alemão deutsch italian italiano russian russo arabic hindi simplified
traditional united states jp jpn ja en eng pt br por ptbr es spa fr fre ger ita kor zh chi stereo estéreo estereo mono surround
forced forçada forcada sdh cc audio áudio subtitle subtitles legenda legendas sub subs track by the of""".split())


def dirty(title: str) -> bool:
    """Tem nome de grupo, de site ou dado técnico?"""
    return bool(title) and any(rx.search(title) for rx in (_SITE, _TECH, _SOURCE, _GROUP))


def clean(title: str) -> str:
    """O nome sem o lixo; "" quando não sobra nada além do idioma (o app escreve o idioma). Nome limpo volta igual."""
    if not dirty(title):
        return title
    if _SITE.search(title) or _RELEASE.search(title):
        return ""
    text = _GROUP.sub("", title)
    text = re.sub(r"\[[^\]]*\]", lambda m: m[0] if _KEEP.search(m[0]) else " ", _BY.sub("", text))
    text = _SOURCE.sub("", text)
    text = _CHANNELS.sub(" ", _TECH.sub(" ", text))
    text = re.sub(r"[(\[][\W_]*[)\]]", " ", text.replace("_", " "))        # parênteses que ficaram vazios
    text = re.sub(r"\s+", " ", re.sub(r"\s*[-/|+,;:]+\s*(?=[-/|+,;:]|$)|^\s*[-/|+,;:]+", " ", text)).strip(" -/|+,;:.")
    words = [w.lower() for w in _WORDS.findall(text)]
    return "" if all(w in _PLAIN for w in words) else text
