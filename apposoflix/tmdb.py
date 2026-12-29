"""Metadados e pôsteres do TMDB (themoviedb.org, API v3). É o que o Jellyfin usa por padrão.

A chave é do usuário (grátis em themoviedb.org/settings/api): serve a "Chave da API" (v3, 32
caracteres, vai na URL) ou o "Token de leitura" (v4, começa com "eyJ", vai no cabeçalho).
Respostas e imagens ficam no cache em disco (uma semana) para não repetir pedidos.
Exigência do TMDB: mostrar "Este produto usa a API do TMDB, mas não é endossado nem certificado pelo TMDB".
"""
from __future__ import annotations

import hashlib
import http.client
import math
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr
from . import __version__

API = "https://api.themoviedb.org/3/"
IMAGES = "https://image.tmdb.org/t/p/"
TIMEOUT = 20
RETRIES = (0.7, 2.0)          # espera antes da 2ª e da 3ª tentativa
CACHE_DAYS = 7
KEEP_DAYS = 150                    # os termos do TMDB não deixam guardar nada por mais de 6 meses
NOTICE = tr("Este produto usa o TMDB e as APIs do TMDB, mas não é endossado, certificado nem aprovado de outra forma pelo TMDB.")
LOGO = Path(__file__).with_name("tmdb.svg")       # oficial, sem alterações: themoviedb.org/about/logos-attribution
SITE = "https://www.themoviedb.org/"


class TMDBError(RuntimeError):
    pass


@dataclass
class Work:
    """Uma série ou um filme."""
    kind: str                    # "serie" | "filme"
    id: int
    title: str                   # no idioma pedido (pt-BR)
    original_title: str = ""
    year: int | None = None
    overview: str = ""
    poster: str = ""             # caminho do TMDB ("/abc.jpg")
    rating: float = 0.0
    votes: int = 0
    genres: list[str] = field(default_factory=list)
    seasons: int = 0
    runtime: int = 0             # minutos (filmes)
    imdb_id: str = ""
    tvdb_id: int | None = None
    countries: list[str] = field(default_factory=list)      # "JP", "KR"… (com animation, diz se é anime ou dorama)
    animation: bool = False
    season_list: list = field(default_factory=list)          # [(número, nome, episódios)], sem os especiais (0)

    @property
    def url(self) -> str:
        return f"{SITE}{'tv' if self.kind == 'serie' else 'movie'}/{self.id}"


@dataclass
class EpisodeInfo:
    season: int
    episode: int
    name: str = ""
    overview: str = ""
    air_date: str = ""
    still: str = ""
    rating: float = 0.0


_OTHER_LETTERS = {"ja", "zh", "ko", "ru", "uk", "bg", "sr", "el", "ar", "fa", "he", "hi", "th"}      # idiomas que não usam o nosso alfabeto


def latin(text: str) -> bool:
    """Tem letras, e todas são do alfabeto latino (com acentos)."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(ord(c) < 0x250 or 0x1E00 <= ord(c) < 0x1F00 for c in letters)


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


class TMDB:
    def __init__(self, key: str, language: str = "pt-BR", cache_dir: Path | None = None, base: str = API,
                 images: str = IMAGES):
        key = (key or "").strip()
        if not key:
            raise TMDBError(tr("Falta a chave do TMDB (Configurações)."))
        self.key, self.language, self.base, self.images = key, language, base, images
        self.cache = cache_dir
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)
            self._forget_old()

    # ------------------------------------------------------------ HTTP + cache

    def _forget_old(self) -> None:
        limit = time.time() - KEEP_DAYS * 86400
        for p in self.cache.iterdir():
            try:
                if p.is_file() and p.stat().st_mtime < limit:
                    p.unlink()
            except OSError:
                pass

    def _cached(self, name: str, max_age: float) -> bytes | None:
        if not self.cache:
            return None
        p = self.cache / name
        if p.exists() and time.time() - p.stat().st_mtime < max_age:
            return p.read_bytes()
        return None

    def _store(self, name: str, data: bytes) -> None:
        if self.cache:
            tmp = self.cache / (name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(self.cache / name)

    def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params.setdefault("language", self.language)
        bearer = self.key.startswith("eyJ")
        if not bearer:
            params["api_key"] = self.key
        url = self.base + path + "?" + urllib.parse.urlencode(sorted(params.items()))
        name = hashlib.sha1(url.replace(self.key, "").encode()).hexdigest() + ".json"
        hit = self._cached(name, CACHE_DAYS * 86400)
        if hit is not None:
            return json.loads(hit)
        headers = {"Accept": "application/json", "User-Agent": f"ApposoFlix/{__version__}"}
        if bearer:
            headers["Authorization"] = f"Bearer {self.key}"
        for wait in (*RETRIES, None):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as r:
                    raw = r.read()
                break
            except urllib.error.HTTPError as e:
                if wait is None or e.code not in (429, 500, 502, 503, 504):
                    self._fail(e)
                retry = e.headers.get("Retry-After") if e.headers else None
                time.sleep(min(5.0, float(retry)) if retry and retry.replace(".", "").isdigit() else wait)
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
                why = getattr(e, "reason", e)
                dropped = isinstance(why, (ConnectionResetError, ConnectionAbortedError, TimeoutError,
                                           http.client.RemoteDisconnected, http.client.IncompleteRead))
                if wait is None or not dropped:     # caiu no meio (muitos pedidos juntos): tenta de novo; sem rede, desiste já
                    self._fail(e)
                time.sleep(wait)
        self._store(name, raw)
        return json.loads(raw)

    @staticmethod
    def _fail(e: Exception):
        if isinstance(e, urllib.error.HTTPError):
            if e.code == 401:
                err = TMDBError(tr("O TMDB recusou a chave (confira em Configurações)."))
                err.refused = True
                raise err from e
            if e.code == 404:
                raise TMDBError(tr("O TMDB não achou esse título.")) from e
            if e.code == 429:
                raise TMDBError(tr("Muitos pedidos seguidos ao TMDB; tente de novo em alguns segundos.")) from e
            raise TMDBError(tr("O TMDB respondeu com erro {0}.", e.code)) from e
        raise TMDBError(tr("Sem conexão com o TMDB ({0}).", getattr(e, 'reason', e))) from e

    # ------------------------------------------------------------ API

    def check_key(self) -> None:
        """Pergunta ao TMDB se a chave vale (sem usar o cache); TMDBError se não."""
        kept, self.cache = self.cache, None
        try:
            self._get("configuration")
        finally:
            self.cache = kept

    def search(self, kind: str, query: str, year: int | None = None) -> list[Work]:
        ask = {"path": "search/tv", "first_air_date_year": year} if kind == "serie" else {"path": "search/movie", "year": year}
        out = [self._work(kind, item) for item in self._get(query=query, **ask).get("results") or []]
        if any(self._unreadable(w.title) for w in out):          # uma pergunta só serve para a lista toda
            try:
                english = {w.id: w.title for w in (self._work(kind, item) for item in self._get(query=query, language="en-US", **ask).get("results") or [])}
            except TMDBError:
                english = {}
            for w in out:
                if self._unreadable(w.title) and latin(english.get(w.id, "")):
                    w.title = english[w.id]
        if not out and year:          # ano do arquivo errado (ex.: ano da temporada, não da estreia)
            return self.search(kind, query, None)
        return out

    def find(self, kind: str, title: str, year: int | None = None) -> tuple[list[Work], str]:
        """search() que, sem resultado, tenta o nome sem "OVA"/"Especial" e sem a parte depois de " - "
        ("Obra - Parte Dourada - 05" → "Obra"). Devolve (resultados, nome que achou)."""
        tried = set()
        for name in search_names(title, kind == "serie"):
            if name.lower() in tried:
                continue
            tried.add(name.lower())
            found = self.search(kind, name, year)
            if found:
                return found, name
        return self._by_season_title(title, year) if kind == "serie" else ([], title)

    def _by_season_title(self, title: str, year: int | None) -> tuple[list[Work], str]:
        """"Obra Vento Sul" (sem traço): tira palavras do fim até achar uma obra que tenha uma temporada com esse nome."""
        words = min(search_names(title, True), key=len, default="").split()
        for cut in range(1, min(4, len(words))):
            name, rest = " ".join(words[:-cut]), _words(" ".join(words[-cut:]))
            work = best_match(self.search("serie", name, year), name, year) if rest else None
            if work is not None and looks_like(work, name) and any(rest <= _words(t) for ts in self.season_names(work.id).values() for t in ts):
                return [work], name
        return [], title

    def season_names(self, show_id: int) -> dict[int, list[str]]:
        """Nomes de cada temporada em português e em inglês ("Vento Sul", "South Wind")."""
        out: dict[int, list[str]] = {}
        for lang in (self.language, "en-US"):
            try:
                data = self._get(f"tv/{show_id}", language=lang)
            except TMDBError:
                continue
            for x in data.get("seasons") or []:
                n = int(x.get("season_number") or 0)
                if n > 0 and x.get("name"):
                    out.setdefault(n, []).append(x["name"])
        return out

    def season_translations(self, show_id: int, seasons) -> dict[int, list[str]]:
        """Nomes de cada temporada em todos os idiomas que o TMDB tem ("Vento Meridionale", "南の風", "Gió Nam"…).
        Uma pergunta por temporada (guardada no cache): só quando o nome em pt e inglês não bastou."""
        out: dict[int, list[str]] = {}
        for n in seasons:
            if n <= 0:
                continue
            try:
                data = self._get(f"tv/{show_id}/season/{n}/translations")
            except TMDBError:
                continue
            names = [((t.get("data") or {}).get("name") or "").strip() for t in data.get("translations") or []]
            out[n] = list(dict.fromkeys(x for x in names if x))
        return out

    def where_to_watch(self, work: Work, season: int | None = None, country: str = "BR") -> tuple[list[str], str]:
        """(serviços que têm a obra no país, link). Dados do JustWatch, que o TMDB pede para creditar."""
        path = f"movie/{work.id}" if work.kind == "filme" else f"tv/{work.id}" + (f"/season/{season}" if season else "")
        here = (self._get(path + "/watch/providers").get("results") or {}).get(country) or {}
        return [x["provider_name"] for k in ("flatrate", "free", "ads") for x in here.get(k) or [] if x.get("provider_name")], here.get("link") or ""

    def episode_groups(self, show_id: int) -> list[dict[int, list[tuple[int, int]]]]:
        """Outras numerações da série ("Seasons", "DVD"…): para cada uma, {temporada nela: [(temporada, episódio) do TMDB]}."""
        try:
            listed = self._get(f"tv/{show_id}/episode_groups").get("results") or []
        except TMDBError:
            return []
        out = []
        for g in sorted(listed, key=lambda g: (g.get("type") != 6, -int(g.get("group_count") or 0))):
            try:
                data = self._get(f"tv/episode_group/{g['id']}")
            except (TMDBError, KeyError):
                continue
            seasons = {}
            for grp in data.get("groups") or []:
                m = re.search(r"(\d+)\s*$", grp.get("name") or "")
                n = int(m.group(1)) if m else int(grp.get("order") or 0)
                eps = sorted(grp.get("episodes") or [], key=lambda e: int(e.get("order") or 0))
                if n > 0 and eps:
                    seasons[n] = [(int(e.get("season_number") or 0), int(e.get("episode_number") or 0)) for e in eps]
            if seasons:
                out.append(seasons)
        return out

    def details(self, kind: str, id_: int) -> Work:
        data = self._get(f"{'tv' if kind == 'serie' else 'movie'}/{id_}", append_to_response="external_ids")
        work = self._work(kind, data)
        if self._unreadable(work.title):
            work.title = self._readable_title(work) or work.title
        return work

    def _unreadable(self, title: str) -> bool:
        """Sem título no idioma pedido, o TMDB devolve o original, que pode vir só em japonês, coreano, russo…"""
        return bool(title) and not latin(title) and self.language[:2] not in _OTHER_LETTERS

    def _readable_title(self, work: Work) -> str:
        """O título em inglês; sem ele, um dos alternativos em letras latinas (os dos EUA e do Reino Unido antes)."""
        path = f"{'tv' if work.kind == 'serie' else 'movie'}/{work.id}"
        try:
            title = self._work(work.kind, self._get(path, language="en-US")).title
            if title and latin(title):
                return title
            data = self._get(f"{path}/alternative_titles")
        except TMDBError:
            return ""
        names = [(x.get("iso_3166_1") or "", x["title"]) for x in data.get("titles") or data.get("results") or [] if x.get("title") and latin(x["title"])]
        names.sort(key=lambda x: {"US": 0, "GB": 1}.get(x[0], 2))
        return names[0][1] if names else ""

    def season(self, show_id: int, season: int) -> list[EpisodeInfo]:
        try:
            data = self._get(f"tv/{show_id}/season/{season}")
        except TMDBError:
            return []
        return [EpisodeInfo(season, int(e.get("episode_number") or 0), e.get("name") or "", e.get("overview") or "",
                            e.get("air_date") or "", e.get("still_path") or "", float(e.get("vote_average") or 0))
                for e in data.get("episodes") or []]

    def english_names(self, show_id: int, season: int) -> dict[int, str]:
        """Nome em inglês de cada episódio: é como os sites de legenda os conhecem."""
        try:
            data = self._get(f"tv/{show_id}/season/{season}", language="en-US")
        except TMDBError:
            return {}
        return {int(e.get("episode_number") or 0): e.get("name") or "" for e in data.get("episodes") or []}

    def image(self, path: str, size: str = "w342") -> bytes | None:
        """Pôster/imagem (bytes JPEG), com cache de 30 dias."""
        if not path:
            return None
        name = "img-" + size + "-" + path.strip("/").replace("/", "_")
        hit = self._cached(name, 30 * 86400)
        if hit is not None:
            return hit
        try:
            req = urllib.request.Request(self.images + size + path, headers={"User-Agent": f"ApposoFlix/{__version__}"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            return None
        self._store(name, raw)
        return raw

    @staticmethod
    def _work(kind: str, d: dict) -> Work:
        ext = d.get("external_ids") or {}
        return Work(
            kind=kind, id=int(d.get("id") or 0),
            title=d.get("name") or d.get("title") or "",
            original_title=d.get("original_name") or d.get("original_title") or "",
            year=_year(d.get("first_air_date") or d.get("release_date")),
            overview=d.get("overview") or "", poster=d.get("poster_path") or "",
            rating=float(d.get("vote_average") or 0), votes=int(d.get("vote_count") or 0),
            genres=[g.get("name", "") for g in d.get("genres") or [] if g.get("name")],
            seasons=int(d.get("number_of_seasons") or 0), runtime=int(d.get("runtime") or 0),
            imdb_id=ext.get("imdb_id") or d.get("imdb_id") or "", tvdb_id=ext.get("tvdb_id"),
            countries=list(d.get("origin_country") or [c.get("iso_3166_1") for c in d.get("production_countries") or []]),
            animation=any(g.get("id") == 16 for g in d.get("genres") or []) or 16 in (d.get("genre_ids") or []),
            season_list=[(int(x.get("season_number") or 0), x.get("name") or "", int(x.get("episode_count") or 0))
                         for x in d.get("seasons") or [] if int(x.get("season_number") or 0) > 0])


def best_match(results: list[Work], title: str, year: int | None) -> Work | None:
    """O primeiro resultado do TMDB já vem por relevância; ajuda o ano e o nome exato."""
    if not results:
        return None
    norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())   # noqa: E731
    t = norm(title)

    def score(w: Work, i: int) -> float:
        s = -i * 2.0
        if t and t in (norm(w.title), norm(w.original_title)):
            s += 10
        if year and w.year:
            s += 8 if w.year == year else (3 if abs(w.year - year) <= 1 else 0)
        s += min(5.0, math.log10(w.votes + 1) * 1.5)          # 1.600 votos ≈ +4,8; nenhum = 0
        if _EXTRAS.search(f"{w.title} {w.original_title}"):
            s += 8 if _EXTRAS.search(title) else -15  # "The Making of …", bastidores: só quando o arquivo é isso
        return s
    return max(enumerate(results), key=lambda x: score(x[1], x[0]))[1]


_EXTRAS = re.compile(r"\bmaking[ -]of\b|\bbehind the scenes\b|\bbastidores\b|\bfeaturette\b|\bthe making\b", re.I)
_MARKS = re.compile(r"[\s._-]*[\[(]?\b(?:ova|oad|ona|especial|special|sp|movie|the movie|filme)\b[\])]?[\s._-]*$", re.I)


_PART_MARK = re.compile(r"[\s,:-]*\(?\b(?:part|parte|pt|cour|season|temporada)[ .]*(?:\d{1,2}|[ivx]+)\)?\s*$|\s+\d{1,3}\s*[-~–]\s*\d{1,3}$", re.I)


def search_names(title: str, series: bool = False) -> list[str]:
    """Nomes para tentar no TMDB, do mais exato ao mais solto. series: também sem "Part 6" e sem "25-38" no fim (em filme,
    "Parte 2" é outra obra)."""
    names = [title]
    bare = _MARKS.sub("", title).strip(" -")
    names.append(bare)
    for sep in (" - ", ": ", " – "):
        if sep in bare:
            names.append(bare.split(sep)[0].strip())
    if series:
        for n in list(names):
            while (less := _PART_MARK.sub("", n).strip()) and less != n:
                names.append(n := less)
    return [n for n in names if n]


def season_by_name(work: Work, names: dict[int, list[str]], text: str) -> int | None:
    """Temporada cujo nome aparece no nome do arquivo ou da pasta ("… - Vento Sul - 05" → 4). Vale em qualquer língua
    que o TMDB tenha e, no japonês, também escrito em letras latinas ("南の風" = "Minami no Kaze", se o pykakasi
    estiver instalado). Só com uma temporada que bate, e nunca pelo nome da própria obra."""
    mine = _words(text)
    flat = _flat(text)
    show = _words(work.title) | _words(work.original_title)
    hits = set()
    for n, titles in names.items():
        for t in titles:
            if re.fullmatch(r"(?:temporada|season|parte|part|staffel|saison|stagione)?\s*\d+", t.strip().lower()):
                continue
            words = _words(t) - show
            if words and words <= mine:
                hits.add(n)
                continue
            for latin in romaji(t):
                if len(latin) >= 6 and latin in flat and latin not in _flat(work.title + " " + work.original_title):
                    hits.add(n)
    return hits.pop() if len(hits) == 1 else None


def _flat(text: str) -> str:
    """Só letras e números, sem acento, sem espaço, com as vogais longas do romaji juntas ("Ōkami", "Ookami" → "okami")."""
    text = re.sub(r"[^\w]+|_", "", _plain(text))
    return re.sub(r"(?<=[aeiou])[uoh](?![aeiou])|(?<=o)u|(?<=u)u|(?<=a)a|(?<=e)e|(?<=i)i", "", text)


_KAKASI = None


def _vendored() -> None:
    """O RPM traz o pykakasi em /usr/share/apposoflix/python (o Fedora não tem pacote dele); no Flatpak ele fica junto do
    app, em /app/share/apposoflix, que já está no caminho."""
    import sys
    folder = "/usr/share/apposoflix/python"
    if Path(folder).is_dir() and folder not in sys.path:
        sys.path.append(folder)


def romaji(name: str) -> list[str]:
    """O nome japonês em letras latinas, nas grafias de costume (Hepburn e a de passaporte), já achatado por _flat.
    Precisa do pykakasi; sem ele, [] (o casamento fica com os nomes que o TMDB tem)."""
    global _KAKASI
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", name):
        return []
    if _KAKASI is None:
        try:
            _vendored()
            import pykakasi
            _KAKASI = pykakasi.kakasi()
        except Exception:  # noqa: BLE001 — não instalado (é opcional)
            _KAKASI = False
    if not _KAKASI:
        return []
    parts = _KAKASI.convert(name)
    out = {_flat(" ".join(x[k] for x in parts)) for k in ("hepburn", "passport", "kunrei")}
    out |= {o.replace("ha", "wa") for o in out}          # partícula は lida "wa" ("Daiyamondo wa Kudakenai")
    return sorted(out)


def season_by_number(work: Work, episode: int) -> tuple[int, int] | None:
    """Numeração corrida ("Obra - 118"): em que temporada cai, pelo número de episódios de cada uma."""
    seasons = sorted((n, c) for n, _, c in work.season_list if c > 0)
    if len(seasons) < 2 or episode <= seasons[0][1]:
        return None
    left = episode
    for n, count in seasons:
        if left <= count:
            return n, left
        left -= count
    return None


def renumber(groups: list[dict], keys: list[tuple[int, int]], known: set[tuple[int, int]]) -> dict | None:
    """Episódios dos arquivos (temporada, episódio) que o TMDB não tem na numeração dele: a primeira numeração alternativa
    que explica TODOS os arquivos e deixa no lugar os que ele já tem. Devolve {do arquivo: do TMDB} ou None."""
    for seasons in groups:
        table = {(n, i + 1): pair for n, eps in seasons.items() for i, pair in enumerate(eps)}
        if all(k in table for k in keys) and all(table[k] == k for k in keys if k in known) \
                and all(table[k] in known for k in keys):
            return {k: table[k] for k in keys if table[k] != k}
    return None


def _plain(text: str) -> str:
    """Minúsculas sem acento nas letras latinas; o japonês fica como está (o ゛ de ジ não é acento)."""
    import unicodedata
    out = []
    for c in unicodedata.normalize("NFD", text.lower()):
        if unicodedata.combining(c) and out and ord(out[-1]) < 0x250:
            continue
        out.append(c)
    return unicodedata.normalize("NFC", "".join(out))


def _words(text: str) -> set[str]:
    text = _plain(text)
    return set(re.findall(r"[^\W_]+", text)) - {"the", "a", "o", "as", "os", "de", "do", "da", "and", "e", "of"}


def looks_like(w: Work | None, title: str) -> bool:
    """O resultado tem o nome parecido com o do arquivo? (pelo menos metade das palavras, em pt ou no original)"""
    if w is None:
        return False
    mine = _words(title)
    if not mine:
        return True
    return any(len(mine & _words(t)) >= max(1, len(mine) / 2) for t in (w.title, w.original_title) if t)
