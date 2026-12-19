"""Metadados e pôsteres do TMDB (themoviedb.org, API v3). É o que o Jellyfin usa por padrão.

A chave é do usuário (grátis em themoviedb.org/settings/api): serve a "Chave da API" (v3, 32
caracteres, vai na URL) ou o "Token de leitura" (v4, começa com "eyJ", vai no cabeçalho).
Respostas e imagens ficam no cache em disco (uma semana) para não repetir pedidos.
Exigência do TMDB: mostrar "Este produto usa a API do TMDB, mas não é endossado nem certificado pelo TMDB".
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

API = "https://api.themoviedb.org/3/"
IMAGES = "https://image.tmdb.org/t/p/"
TIMEOUT = 20
CACHE_DAYS = 7
NOTICE = "Este produto usa a API do TMDB, mas não é endossado nem certificado pelo TMDB."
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


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


class TMDB:
    def __init__(self, key: str, language: str = "pt-BR", cache_dir: Path | None = None, base: str = API,
                 images: str = IMAGES):
        key = (key or "").strip()
        if not key:
            raise TMDBError("Falta a chave do TMDB (Configurações).")
        self.key, self.language, self.base, self.images = key, language, base, images
        self.cache = cache_dir
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ HTTP + cache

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
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise TMDBError("O TMDB recusou a chave (confira em Configurações).") from e
            if e.code == 404:
                raise TMDBError("O TMDB não achou esse título.") from e
            if e.code == 429:
                raise TMDBError("Muitos pedidos seguidos ao TMDB; tente de novo em alguns segundos.") from e
            raise TMDBError(f"O TMDB respondeu com erro {e.code}.") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TMDBError(f"Sem conexão com o TMDB ({getattr(e, 'reason', e)}).") from e
        self._store(name, raw)
        return json.loads(raw)

    # ------------------------------------------------------------ API

    def check_key(self) -> None:
        """Pergunta ao TMDB se a chave vale (sem usar o cache); TMDBError se não."""
        kept, self.cache = self.cache, None
        try:
            self._get("configuration")
        finally:
            self.cache = kept

    def search(self, kind: str, query: str, year: int | None = None) -> list[Work]:
        if kind == "serie":
            data = self._get("search/tv", query=query, first_air_date_year=year)
        else:
            data = self._get("search/movie", query=query, year=year)
        out = [self._work(kind, item) for item in data.get("results") or []]
        if not out and year:          # ano do arquivo errado (ex.: ano da temporada, não da estreia)
            return self.search(kind, query, None)
        return out

    def details(self, kind: str, id_: int) -> Work:
        data = self._get(f"{'tv' if kind == 'serie' else 'movie'}/{id_}", append_to_response="external_ids")
        return self._work(kind, data)

    def season(self, show_id: int, season: int) -> list[EpisodeInfo]:
        try:
            data = self._get(f"tv/{show_id}/season/{season}")
        except TMDBError:
            return []
        return [EpisodeInfo(season, int(e.get("episode_number") or 0), e.get("name") or "", e.get("overview") or "",
                            e.get("air_date") or "", e.get("still_path") or "", float(e.get("vote_average") or 0))
                for e in data.get("episodes") or []]

    def characters(self, work: Work, season: int | None = None, episode: int | None = None) -> list[tuple[str, str]]:
        """Personagens [(nome, "f"/"m"/"")], os mais importantes primeiro: os do episódio, depois os da série."""
        if work.kind == "serie":
            paths = ([f"tv/{work.id}/season/{season}/episode/{episode}/credits"] if episode is not None else []) \
                + [f"tv/{work.id}/aggregate_credits"]
        else:
            paths = [f"movie/{work.id}/credits"]
        out: dict[str, str] = {}
        for path in paths:
            try:
                data = self._get(path)
            except TMDBError:
                continue
            for p in [*(data.get("cast") or []), *(data.get("guest_stars") or [])][:60]:
                roles = [p["character"]] if p.get("character") else \
                    [r.get("character") or "" for r in (p.get("roles") or []) if (r.get("episode_count") or 0) > 1]
                for role in roles:
                    for name in role.split(" / "):
                        name = re.sub(r"\([^)]*\)", "", name).strip()
                        if name and name.lower() not in ("self", "narrator"):
                            out.setdefault(name, {1: "f", 2: "m"}.get(p.get("gender"), ""))
        return list(out.items())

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
            animation=any(g.get("id") == 16 for g in d.get("genres") or []) or 16 in (d.get("genre_ids") or []))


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
        s += min(w.votes, 5000) / 1000
        return s
    return max(enumerate(results), key=lambda x: score(x[1], x[0]))[1]
