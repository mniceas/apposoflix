"""Reconhece episódio, idioma e marcações (forçada, SDH) pelo nome do arquivo.

Os nomes de vídeo e de legenda quase nunca batem ("Show - 05 [BD-1080p].mkv" e
"Show.S01E05.pt-BR.srt"), então o pareamento é pelo número do episódio (e da temporada, se houver).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .i18n import LANG, tr

VIDEO_EXTS = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".webm", ".ts", ".m2ts", ".wmv", ".flv", ".mpg", ".mpeg"}
SUB_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".sup", ".idx"}


@dataclass(frozen=True)
class EpisodeKey:
    season: int | None
    episode: int
    part: int | None = None      # episódio dividido em arquivos ("… S04E01 … Part 2"): 1, 2…

    def label(self) -> str:
        base = f"S{self.season:02d}E{self.episode:02d}" if self.season is not None else f"E{self.episode:02d}"
        return base + (tr(" parte {0}", self.part) if self.part else "")

    def whole(self) -> "EpisodeKey":
        """O episódio, sem a parte."""
        return EpisodeKey(self.season, self.episode)


def ranges(keys: list[EpisodeKey], most: int = 6) -> str:
    """"S04E02–E12, S04E14": episódios seguidos juntos; mais de `most` pedaços terminam em "…"."""
    runs: list[list[EpisodeKey]] = []
    for k in sorted({k.whole() for k in keys}, key=lambda k: (k.season if k.season is not None else -1, k.episode)):
        if runs and runs[-1][-1].season == k.season and runs[-1][-1].episode + 1 == k.episode:
            runs[-1].append(k)
        else:
            runs.append([k])
    parts = []
    for r in runs:
        if len(r) < 3:
            parts += [k.label() for k in r]
        else:
            parts.append(f"{r[0].label()}–E{r[-1].episode:02d}")
    return ", ".join(parts[:most]) + ("…" if len(parts) > most else "")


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
    r"\[[^\]]*\]|\b\d{3,4}\s?[x×]\s?\d{3,4}\b|\((?:19|20)\d\d\)|\b(?:2160|1080|720|576|480|360)[pi]\b|\b[xh]\.?26[45]\b|\bhevc\b|\bav1\b"
    r"|\b\d\.\d\b|\b(?:19|20)\d\d\b|\b10bit\b|\b8bit\b|\bddp?\d\.\d\b|\baac\d?\.?\d?\b"
    r"|\b\d{1,2}ch\b|\be?ac-?3\b|\bdts(?:-?hd)?\b|\bdd\+?\d?\b|\bopus\b|\bflac\b",          # áudio: "6CH", "AC3"
    re.I,
)
_YEARISH = re.compile(r"(?<![0-9])(?:19|20)\d\d(?![0-9]|\s?[x×]\s?\d{3})")          # "1920x1080" não é ano
# Onde começa a parte "técnica" do nome de release (resolução, origem): número depois disso não é episódio.
_RELEASE_TAG = re.compile(
    r"\b(?:2160|1080|720|576|480)[pi]\b|\b\d{3,4}[x×]\d{3,4}\b|\b(?:blu-?ray|br-?rip|bd-?rip|web-?dl|web-?rip|hdtv|dvd-?rip|hd-?rip|remux|dual|dublado)\b",
    re.I,
)
# "… S04E01 - Título Part 2", "… E05 - pt1", "Parte 2", "CD2": a parte de um episódio dividido em arquivos.
# Só vale DEPOIS do número do episódio (não pega "Vento Sul Part 5 - 01") e quando outro arquivo da pasta tem outra
# parte do mesmo episódio (match.settle_parts).
_PART = re.compile(r"(?<![a-z0-9])(?:part|parte|pt|cd|disc|disk|teil)[ ._-]*(\d)(?![0-9])", re.I)
# "S1", "Season 3", "Temporada 2", "Season 3 (AAC 5.1)"
_SEASON_DIR = re.compile(r"^(?:s|season|temporada|temp)[ ._-]*(\d{1,2})(?![0-9])(?:[ ._-].*)?$", re.I)


def is_season_dir(name: str) -> bool:
    return bool(_SEASON_DIR.match(name.strip()))


_RELEASE = re.compile(r"[\s._-]*(?:\bS\d{1,2}(?:E\d+)?\b|\b\d{1,2}x\d{2}\b|\b\d{3,4}p\b|\b\d{3,4}[x×]\d{3,4}\b|\bWEB(?:-?DL|-?Rip)?\b|"
                      r"\bBlu-?Ray\b|\b(?:BD|BR|DVD|HD|WEB|TV)-?Rip\b|\bB[DR]-?Remux\b|\bHDTV\b|\bDual[ ._-]?Audio\b|\b\d{1,2}CH\b|"
                      r"\bE?AC-?3\b|\bDTS\b|\b[xh]\.?26[45]\b|\bHEVC\b|\bDUAL\b|\bDublado\b|"
                      r"\bTemporada\s*\d|\bSeason\s*\d|\bComplete\b|\[).*$", re.I)


_GROUP = re.compile(r"^\s*(?:\[[^\]]*\]\s*)+(?=\S)")


def clean_release_name(name: str) -> str:
    """"Nora.Vidal.and.the.Lanterns.S03E03-04.1080p.WEB-DL" → "Nora Vidal and the Lanterns"."""
    if name.count(".") >= 2 and " " not in name:
        name = name.replace(".", " ")
    name = name.replace("_", " ")
    name = _GROUP.sub("", name)          # "[KoreanOPPA] Série (2019) S01…": a marca do grupo na frente
    cleaned = _RELEASE.sub("", name).strip(" -.([")
    return cleaned or name.strip()


def series_name(path: str | Path) -> str:
    """Nome da série pela pasta: ".../Harbor Street (2012)/Season 3/x.mkv" → "Harbor Street (2012)".

    Pasta de download com cara de release ("Série S03E01-02 1080p WEB-DL") vira só o nome.
    """
    parent = Path(path).parent
    if is_season_dir(parent.name) and parent.parent.name:
        return clean_release_name(parent.parent.name)
    if parent in LOOSE or parent.name.strip().lower() in _MIXED or parent == Path.home():
        return _name_before_episode(Path(path).stem) or clean_release_name(parent.name)
    return clean_release_name(parent.name)


# pastas com vídeos de várias obras: o nome delas não é o da série. LOOSE: a pasta vigiada, que tem o nome que a pessoa quis
LOOSE: set[Path] = set()
_MIXED = {"downloads", "download", "baixados", "transferências", "transferencias", "torrents", "torrent", "completos", "complete", "completed",
          "vídeos", "videos", "séries", "series", "animes", "anime", "doramas", "desenhos", "tv", "tv shows", "shows",
          "área de trabalho", "desktop"}


def _name_before_episode(stem: str) -> str:
    """"[Grupo] Kazemori - 05 [1080p]" → "Kazemori"; "" se o arquivo só tem o número."""
    quiet = _NOISE.sub(lambda m: " " * len(m.group()), stem)
    for i, pat in enumerate(_PATTERNS):
        m = pat.search(stem if i < 2 else quiet)
        if m:
            name = _GROUP.sub("", stem[:m.start()].rstrip() + " ").strip(" -._([")
            name = clean_release_name(name) if name else ""
            return name if len(name) > 1 and not name.isdigit() else ""
    return ""


def episode_key(path: str | Path) -> EpisodeKey | None:
    """Temporada/episódio pelo nome do arquivo; a temporada também pode vir da pasta (ex.: "S4")."""
    p = Path(path)
    name = p.stem
    season = None
    ep = None
    quiet = _NOISE.sub(lambda m: " " * len(m.group()), name)     # mesmo tamanho: as posições continuam valendo
    tag = _RELEASE_TAG.search(name)
    part = None
    for i, pat in enumerate(_PATTERNS):
        m = pat.search(name if i < 2 else quiet)
        if m:
            after = name[m.end():tag.start() if tag and tag.start() > m.end() else len(name)]
            if pm := _PART.search(after):
                part = int(pm.group(1)) or None
            if i < 2:
                season, ep = int(m.group(1)), int(m.group(2))
            elif i == 3 and tag and m.start(1) > tag.start() and _YEARISH.search(name[:tag.start()]):
                return None          # "Filme (2001) BrRip 1080p Dual Audio - 1046": número de quem subiu, não episódio
            else:
                ep = int(m.group(1))
            break
    if ep is None:
        # Último recurso: um número solto (sem resolução, ano, codecs) — o último do nome. Não vale se vem depois
        # da parte técnica ("…1080p.x264.6CH") nem se vem antes de um ano ("Filme.2.2004.1080p": continuação de filme).
        nums = list(re.finditer(r"(?<![a-z0-9])(\d{1,3})(?![0-9])", quiet, re.I))
        if not nums:
            return None
        last = nums[-1]
        if tag and last.start() > tag.start():
            return None
        if _YEARISH.search(name[last.end():]):
            return None
        ep = int(last.group(1))
    if season is None:
        m = _SEASON_DIR.match(p.parent.name.strip())
        if m:
            season = int(m.group(1))
    return EpisodeKey(season, ep, part)


# --- idioma -------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Language:
    code: str   # ISO 639-2 (o que MKV/MP4 e o Jellyfin entendem): por, eng…
    name: str   # nome para o título da faixa


LANGUAGES = {
    "pt-br": Language("por", "Português (Brasil)"),
    "pt-pt": Language("por", "Português (Portugal)"),
    "por": Language("por", tr("Português")),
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
    "hin": Language("hin", "हिन्दी"),
    "ara": Language("ara", "العربية"),
    "tur": Language("tur", "Türkçe"),
    "pol": Language("pol", "Polski"),
    "dut": Language("dut", "Nederlands"),
    "swe": Language("swe", "Svenska"),
    "ukr": Language("ukr", "Українська"),
    "tha": Language("tha", "ไทย"),
    "vie": Language("vie", "Tiếng Việt"),
    "ind": Language("ind", "Bahasa Indonesia"),
    "und": Language("und", ""),
}
# Idiomas de legenda preferidos (Configurações → Idiomas); o primeiro é o principal
PREFERRED = ["pt-br", "eng"]
_PREFER_SDH = False
_SAME = {"pt-br": ("pt-br", "por"), "pt-pt": ("pt-pt", "por"), "es-419": ("es-419", "spa")}     # variante não escrita
_IN_TEXT = {"pt-br": tr("português"), "pt-pt": tr("português de Portugal"), "eng": tr("inglês"), "spa": tr("espanhol"),
            "es-419": tr("espanhol"), "jpn": tr("japonês"), "fre": tr("francês"), "ger": tr("alemão"), "ita": tr("italiano"),
            "kor": tr("coreano"), "chi": tr("chinês"), "rus": tr("russo"), "hin": tr("hindi"), "ara": tr("árabe"), "tur": tr("turco"),
            "pol": tr("polonês"), "dut": tr("holandês"), "swe": tr("sueco"), "ukr": tr("ucraniano"), "tha": tr("tailandês"),
            "vie": tr("vietnamita"), "ind": tr("indonésio")}


def set_preferred(languages: list[str], sdh: bool = False) -> None:
    global _PREFER_SDH
    PREFERRED[:] = languages or ["pt-br", "eng"]
    _PREFER_SDH = sdh


def prefers_sdh() -> bool:
    """Entre duas legendas do mesmo idioma, fica a SDH (para surdos: descreve sons e diz quem fala)?"""
    return _PREFER_SDH


def same_language(key: str, wanted: str) -> bool:
    return key in _SAME.get(wanted, (wanted,))


def is_main(key: str) -> bool:
    """É o idioma principal de legenda? ("por" sem variante vale como português do Brasil.)"""
    return same_language(key, PREFERRED[0])


def in_text(key: str) -> str:
    """Nome do idioma no meio de uma frase em português."""
    return _IN_TEXT.get(key) or ((OTHER_NAMES[key].lower() if LANG == "pt" else OTHER_NAMES[key]) if key in OTHER_NAMES else
                                 LANGUAGES[key].name if key in LANGUAGES else key)


_TITLE_NAMES = {"pt-br": tr("Português Brasileiro"), "pt-pt": tr("Português de Portugal"), "es-419": tr("Espanhol Latino")}


def variant_name(key: str) -> str:
    """O nome completo no meio de uma frase: "português brasileiro", "Brazilian Portuguese"."""
    name = title_name(key)
    return name[:1].lower() + name[1:].replace("Brasileiro", "brasileiro") if LANG == "pt" else name


def title_name(key: str) -> str:
    """Nome do idioma para o nome da faixa, em português ("Coreano", "Português Brasileiro"); "" sem idioma."""
    if not key or key == "und":
        return ""
    name = _TITLE_NAMES.get(key) or in_text(key)
    return name[:1].upper() + name[1:]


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
    "hin": "hin", "hindi": "hin", "ara": "ara", "arabic": "ara", "tur": "tur", "turkish": "tur", "pol": "pol",
    "polish": "pol", "dut": "dut", "nld": "dut", "dutch": "dut", "swe": "swe", "swedish": "swe", "ukr": "ukr",
    "ukrainian": "ukr", "tha": "tha", "thai": "tha", "vie": "vie", "vietnamese": "vie", "ind": "ind",
    "indonesian": "ind",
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


# --- idioma pelo conteúdo -------------------------------------------------------------------------
# Palavras curtas muito frequentes e típicas de cada língua (evitando as que se repetem entre elas)
_STOPWORDS = {
    "pt-br": "não você está isso então também muito obrigado ele ela já aqui agora nós vocês pra tá né "
             "mas uma com que porque estou tudo nada sim mim meu minha",
    "eng": "the you and what this that with have not your are was for just don't know it's i'm "
           "we they there here yes all can will",
    "spa": "que usted está esto pero muy gracias aquí ahora nosotros también sí bueno ella él tengo "
           "vamos hay qué cómo dónde nada todo",
    "fre": "les vous est pas c'est je suis une avec mais oui très merci ici maintenant nous aussi "
           "qu'est-ce bien tout rien",
    "ita": "che non sono è questo grazie anche molto qui adesso cosa perché sì io tu lui lei bene "
           "tutto niente",
    "ger": "nicht ist und ich das die der sie wir ja nein danke hier jetzt auch sehr was warum gut "
           "alles nichts",
}
_STOP = {lang: set(words.split()) for lang, words in _STOPWORDS.items()}
_TAGS = re.compile(r"\{[^}]*\}|<[^>]*>|\\N|\\n")
_TIMING = re.compile(r"^\d+$|-->|^Dialogue:|^\[|^Format:|^Style:|^Comment:")


def read_text(path: str | Path, limit: int = 300_000) -> str:
    """Texto de uma legenda (UTF-8, UTF-16 ou Windows-1252)."""
    raw = Path(path).read_bytes()[:limit]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def guess_language(path: str | Path) -> str | None:
    """Idioma provável de uma legenda de texto (chave de LANGUAGES), ou None se não der para saber."""
    if Path(path).suffix.lower() not in (".srt", ".ass", ".ssa", ".vtt"):
        return None
    lines = []
    for line in read_text(path).splitlines():
        line = line.strip()
        if line.startswith("Dialogue:"):
            line = line.split(",", 9)[-1]       # ASS: o texto é o 10º campo
        elif not line or _TIMING.search(line):
            continue
        lines.append(_TAGS.sub(" ", line))
    words = re.findall(r"[a-zà-ÿ']+", " ".join(lines).lower())
    if len(words) < 30:
        return None
    scores = {lang: sum(w in stop for w in words) for lang, stop in _STOP.items()}
    best = max(scores, key=scores.get)
    ranked = sorted(scores.values(), reverse=True)
    # precisa de vantagem clara sobre o segundo colocado
    if ranked[0] < 10 or ranked[0] < 1.5 * ranked[1]:
        return None
    return best


# Português do Brasil ou de Portugal, pelo texto (legenda marcada só "por"; numa série coreana real cada episódio tinha as duas)
_PT_PT = re.compile(r"\b(?:est(?:ou|ás|á|amos|ão|ava|avas|ávamos|avam)|and(?:o|as|a|amos|am)|fic(?:o|as|a|amos|am))\s+a\s+"
                    r"[a-zà-ú]+(?:r|-lo|-la|-me|-te|-se)\b|\b(?:estás|tens|queres|podes|sabes|vais|fazes|és|foste|consegues|connosco|"
                    r"equipa|facto|rapariga|miúdos?|telemóvel|autocarro|comboio|ecrã|vós|fixe|gajos?|pequeno-almoço|casa de banho)\b", re.I)
_PT_BR = re.compile(r"\b(?:você|vocês|ônibus|trem|garotas?|moleques?|tá|tô|pra|né|banheiro|celular|legal|cara)\b", re.I)
_GERUND = re.compile(r"\b[a-zà-ú]{2,}(?:ando|endo|indo)\b", re.I)        # "fazendo": no Brasil; em Portugal "a fazer"
_NOT_GERUND = set("""quando comando segundo mundo fundo profundo entendo arrependo pretendo defendo ofendo compreendo aprendo
surpreendo dependo estendo prendo rendo vendo lindo bando brando miserando venerando""".split())


def portuguese_variant(text: str) -> str | None:
    """"pt-br", "pt-pt" ou None (pouco texto, ou sem vantagem clara). Gerúndio e "você" × "estar a fazer", "tu" e o vocabulário."""
    pt = len(_PT_PT.findall(text))
    br = len(_PT_BR.findall(text)) + sum(w.lower() not in _NOT_GERUND for w in _GERUND.findall(text))
    if pt + br < 8:
        return None
    if br >= 3 * max(pt, 1):
        return "pt-br"
    if pt >= 2 * max(br, 1):
        return "pt-pt"
    return None


def full_portuguese(key: str, text: str = "") -> str:
    """"por" sem variante → "pt-br" ou "pt-pt": o texto decide; sem prova, a que a pessoa prefere (de fábrica, a do Brasil)."""
    if key != "por":
        return key
    return portuguese_variant(text) or next((k for k in PREFERRED if k in ("pt-br", "pt-pt")), "pt-br")


def subtitle_variant(path: str | Path) -> str | None:
    try:
        return portuguese_variant(_TAGS.sub(" ", read_text(path)))
    except OSError:
        return None


# Bandeiras para o resumo compacto da lista de vídeos (o nome completo fica na dica e no editor).
# "por" sem variante não tem bandeira: só sobra quando o vídeo já tem outra igual do Brasil (plan.tracks_from).
FLAGS = {
    "pt-br": "🇧🇷", "pt-pt": "🇵🇹", "eng": "🇺🇸", "spa": "🇪🇸", "es-419": "🇲🇽", "jpn": "🇯🇵",
    "fre": "🇫🇷", "ger": "🇩🇪", "ita": "🇮🇹", "kor": "🇰🇷", "chi": "🇨🇳", "rus": "🇷🇺", "ara": "🇸🇦",
    "cze": "🇨🇿", "dan": "🇩🇰", "gre": "🇬🇷", "fin": "🇫🇮", "heb": "🇮🇱", "hrv": "🇭🇷", "hun": "🇭🇺",
    "ind": "🇮🇩", "may": "🇲🇾", "dut": "🇳🇱", "nor": "🇳🇴", "pol": "🇵🇱", "rum": "🇷🇴", "slo": "🇸🇰",
    "swe": "🇸🇪", "tha": "🇹🇭", "tur": "🇹🇷", "ukr": "🇺🇦", "vie": "🇻🇳", "hin": "🇮🇳", "bul": "🇧🇬",
    "srp": "🇷🇸", "slv": "🇸🇮", "est": "🇪🇪", "lav": "🇱🇻", "lit": "🇱🇹", "fil": "🇵🇭", "tgl": "🇵🇭",
    "ice": "🇮🇸", "per": "🇮🇷", "fas": "🇮🇷",
}


def flag(key: str) -> str:
    """Bandeira do idioma, ou o código quando não há uma óbvia (und → ?)."""
    return FLAGS.get(key) or ("?" if key in ("und", "") else key)


# Nomes dos outros idiomas comuns em releases (códigos ISO 639-2 como vêm nas faixas)
OTHER_NAMES = {
    "ara": tr("Árabe"), "cze": tr("Tcheco"), "ces": tr("Tcheco"), "dan": tr("Dinamarquês"), "gre": tr("Grego"), "ell": tr("Grego"),
    "fin": tr("Finlandês"), "heb": tr("Hebraico"), "hrv": tr("Croata"), "hun": tr("Húngaro"), "ind": tr("Indonésio"),
    "may": tr("Malaio"), "msa": tr("Malaio"), "dut": tr("Holandês"), "nld": tr("Holandês"), "nor": tr("Norueguês"), "nob": tr("Norueguês"),
    "pol": tr("Polonês"), "rum": tr("Romeno"), "ron": tr("Romeno"), "slo": tr("Eslovaco"), "slk": tr("Eslovaco"), "swe": tr("Sueco"),
    "tha": tr("Tailandês"), "tur": tr("Turco"), "ukr": tr("Ucraniano"), "vie": tr("Vietnamita"), "hin": tr("Hindi"), "bul": tr("Búlgaro"),
    "srp": tr("Sérvio"), "slv": tr("Esloveno"), "est": tr("Estoniano"), "lav": tr("Letão"), "lit": tr("Lituano"), "fil": tr("Filipino"),
    "tgl": tr("Tagalo"), "ice": tr("Islandês"), "isl": tr("Islandês"), "per": tr("Persa"), "fas": tr("Persa"), "cat": tr("Catalão"),
    "glg": tr("Galego"), "baq": tr("Basco"), "eus": tr("Basco"), "tam": tr("Tâmil"), "tel": tr("Telugo"), "ben": tr("Bengali"),
}
