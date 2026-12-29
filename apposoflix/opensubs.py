"""Busca e download de legendas no OpenSubtitles.com (API REST v1).

- Cabeçalhos: Api-Key (chave do aplicativo ApposoFlix) e User-Agent "ApposoFlix v<versão>".
- Login com usuário e senha do OpenSubtitles (o nome de usuário, não o e-mail): dá um token que
  aumenta a cota diária de downloads da conta.
- Busca pelo "hash" do arquivo (acha a legenda feita para aquele vídeo exato, já sincronizada) e
  por nome + temporada/episódio.
- Erros que importam ao usuário: 401 (senha), 400 no login (e-mail no lugar do usuário),
  406 (cota diária esgotada), 429 (muitas requisições; respeita Retry-After).
"""
from __future__ import annotations

import json
import math
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import decimal, tr
from . import __version__, naming

API_URL = "https://api.opensubtitles.com/api/v1/"
USER_AGENT = f"ApposoFlix v{__version__}"
TIMEOUT = 30

# chave da interface → código de idioma do OpenSubtitles
OS_LANG = {"pt-br": "pt-br", "por": "pt-br", "pt-pt": "pt-pt", "eng": "en", "spa": "es", "es-419": "es",
           "jpn": "ja", "fre": "fr", "ger": "de", "ita": "it", "kor": "ko", "chi": "zh-cn", "rus": "ru"}
# código do OpenSubtitles → chave da interface
FROM_OS = {"pt-br": "pt-br", "pb": "pt-br", "pt-pt": "pt-pt", "pt": "pt-pt", "en": "eng", "es": "spa", "ja": "jpn",
           "fr": "fre", "de": "ger", "it": "ita", "ko": "kor", "zh-cn": "chi", "zh-tw": "chi", "ru": "rus",
           "ea": "es-419", "ze": "chi", "ar": "ara", "tr": "tur", "pl": "pol", "nl": "dut", "sv": "swe", "uk": "ukr",
           "th": "tha", "vi": "vie", "id": "ind", "hi": "hin"}


class OSError_(RuntimeError):
    """Erro com mensagem pronta para mostrar."""


class QuotaExceeded(OSError_):
    pass


@dataclass
class Result:
    file_id: int
    language: str           # chave da interface (pt-br, eng…)
    release: str
    hash_match: bool        # feita para este arquivo exato
    hearing_impaired: bool
    foreign_parts_only: bool
    machine_translated: bool
    downloads: int
    fps: float
    file_name: str
    score: float = 0.0
    upload_date: str = ""
    trusted: bool = False
    fits: bool = False      # combina com o vídeo: feita para o arquivo, ou mesma qualidade e mesmo fps
    why: str = ""           # por que combina ("mesma release 1080p WEB", "23,976 fps"…)
    tmdb_id: int = 0        # obra da legenda (na série, o número da série), segundo o OpenSubtitles
    year: int = 0
    source: str = "OpenSubtitles"   # de que site veio ("SubDL")
    url: str = ""           # SubDL: o link (sem a chave) do arquivo

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict) -> "Result":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def moviehash(path: str | Path) -> str | None:
    """Hash do OpenSubtitles: tamanho + soma (64 bits) dos primeiros e últimos 64 KiB."""
    path = Path(path)
    size = path.stat().st_size
    if size < 65536 * 2:
        return None
    with path.open("rb") as f:
        head = f.read(65536)
        f.seek(size - 65536)
        tail = f.read(65536)
    h = size
    for chunk in (head, tail):
        for (value,) in struct.iter_unpack("<Q", chunk):
            h = (h + value) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(name: str) -> set[str]:
    return {t for t in _TOKEN.findall(name.lower()) if len(t) > 1}


_QUALITY = [("2160p", re.compile(r"2160p|\b4k\b|\buhd\b", re.I)), ("1080p", re.compile(r"1080[pi]", re.I)),
            ("720p", re.compile(r"720p", re.I)), ("480p", re.compile(r"480p|\bsd\b|dvdrip|xvid", re.I))]
_SOURCE = [("WEB", re.compile(r"web[ ._-]?(dl|rip)?\b|\b(amzn|nf|dsnp|hmax|atvp|max)\b", re.I)),
           ("BluRay", re.compile(r"blu[ ._-]?ray|bdrip|brrip|\bbd\b|remux", re.I)),
           ("HDTV", re.compile(r"hdtv", re.I)), ("DVD", re.compile(r"dvd", re.I))]


def quality_of(text: str) -> str:
    return next((q for q, rx in _QUALITY if rx.search(text or "")), "")


def source_of(text: str) -> str:
    return next((q for q, rx in _SOURCE if rx.search(text or "")), "")


def quality_from_size(width: int, height: int) -> str:
    if width >= 3800 or height >= 2000:
        return "2160p"
    if width >= 1900 or height >= 1000:
        return "1080p"
    if width >= 1260 or height >= 700:
        return "720p"
    return "480p" if height else ""


def rank(results: list[Result], video_name: str, languages: list[str], quality: str = "",
         fps: float = 0.0) -> list[Result]:
    """Ordena do melhor para o pior e marca as que combinam com o vídeo (r.fits).

    Combina: feita para o arquivo (hash) ou, sem hash, mesma qualidade (1080p/2160p…) e mesmo fps.
    Ordem: idioma preferido, hash, completa e não traduzida por máquina, mesmo fps, mesma origem (WEB,
    Blu-ray: costuma ter o mesmo corte), qualidade mais próxima, nome parecido. Os downloads só desempatam:
    antes uma 720p muito baixada passava na frente da 1080p para um vídeo em 4K."""
    mine = _tokens(Path(video_name).stem)
    my_source = source_of(video_name)
    steps = {"480p": 0, "720p": 1, "1080p": 2, "2160p": 3}
    for r in results:
        lang_pos = languages.index(r.language) if r.language in languages else len(languages)
        text = f"{r.release} {r.file_name}"
        overlap = len(mine & _tokens(text)) / max(len(mine), 1)
        q, src = quality_of(text), source_of(text)
        same_fps = bool(fps and r.fps and abs(r.fps - fps) < 0.01)
        # 24 × 23,976: ~9 s de atraso no fim de um filme de 2h37, mas o site às vezes só arredondou o número
        near_fps = bool(fps and r.fps and not same_fps and abs(r.fps - fps) < 0.05)
        fps_bad = bool(fps and r.fps and not same_fps and not near_fps)
        reasons = []
        if r.hash_match:
            reasons.append(tr("feita para este arquivo"))
        if quality and q == quality:
            reasons.append(q)
        far = abs(steps[q] - steps[quality]) if q and quality else (1.5 if quality else 0)
        if my_source and src == my_source:
            reasons.append(src)
        if same_fps:
            reasons.append(decimal(f"{r.fps:g} fps"))
        r.fits = r.hash_match or (not fps_bad and (q == quality if quality else False) and (same_fps or not r.fps))
        r.why = " · ".join(reasons)
        r.score = (-lang_pos * 10_000 + (2000 if r.hash_match else 0)
                   - (3000 if r.foreign_parts_only else 0) - (1000 if r.machine_translated else 0)
                   + (250 if same_fps else -250 if fps_bad else 0 if near_fps else 150)
                   + (120 if my_source and src == my_source else 0) - 110 * far + overlap * 60
                   + (15 if r.trusted else 0) - (0 if r.hearing_impaired == naming.prefers_sdh() else 60)
                   + 6 * math.log10(1 + max(r.downloads, 0)))
    return sorted(results, key=lambda r: r.score, reverse=True)


def same_work(results: list[Result], tmdb_id: int | None = None, year: int | None = None) -> list[Result]:
    """Tira as legendas de outras obras que a busca por nome traz junto. Sem dado para comparar, fica."""
    def other(r: Result) -> bool:
        if r.hash_match:
            return False
        if tmdb_id and r.tmdb_id:
            return r.tmdb_id != tmdb_id
        return bool(year and r.year and abs(r.year - year) > 1)
    return [r for r in results if not other(r)]


@dataclass
class Catalog:
    """O que o site tem de uma obra, em qualquer idioma (para dizer por que não achou nada no seu)."""
    name: str                                          # como o site chama a obra ("" = não sabe)
    total: int = 0                                     # legendas da obra no site, todas as línguas
    episodes: dict[str, set] = field(default_factory=dict)   # idioma (chave da interface) → episódios ((temporada, ep.) ou 0 no filme)

    def languages(self, season: int | None = None, episode: int | None = None) -> list[str]:
        """Idiomas que existem: da obra toda ou só deste episódio."""
        if episode is None:
            return sorted(self.episodes, key=lambda k: -len(self.episodes[k]))
        return [k for k, eps in self.episodes.items() if (season, episode) in eps]


@dataclass
class Alias:
    """A mesma obra com outro nome no site ("The Lighthouse Band" está lá como "Letters from the Lighthouse", temporada 3)."""
    feature: int
    title: str
    season: int

    def __str__(self) -> str:
        return tr("{0}, temporada {1}", self.title, self.season)


def _title_case(text: str) -> str:
    """O catálogo do site às vezes vem todo em minúsculas: "the all-x: y" → "The All-X: Y"."""
    small = {"a", "an", "and", "of", "the", "in", "on", "at", "to", "for", "de", "da", "do", "e"}
    words = text.split(" ")
    return " ".join(w if i and w in small else "-".join(p[:1].upper() + p[1:] for p in w.split("-"))
                    for i, w in enumerate(words))


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", "")))


def telling(name: str) -> bool:
    """O nome do episódio serve para reconhecer a obra? "Episode 7" e "Pilot", não."""
    plain = _plain(name)
    return len(plain) >= 6 and not re.fullmatch(r"(?:episode|chapter|part|pilot|finale|day|week)(?: \w+)?", plain)


class OpenSubtitles:
    def __init__(self, api_key: str, base_url: str = API_URL, user_agent: str = USER_AGENT):
        if not api_key:
            raise OSError_(tr("Falta a chave da API do OpenSubtitles (Configurações)."))
        self.api_key = api_key
        self.base = base_url if base_url.endswith("/") else base_url + "/"
        self.user_agent = user_agent
        self.token: str | None = None
        self.remaining: int | None = None
        self.allowed: int | None = None
        self.reset_time: str = ""
        self._next_request = 0.0

    # ------------------------------------------------------------ HTTP

    def _request(self, method: str, path: str, params: dict | None = None, body: dict | None = None,
                 again: bool = True) -> dict:
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(sorted((k, v) for k, v in params.items() if v not in (None, "")))
        headers = {"Api-Key": self.api_key, "User-Agent": self.user_agent, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        # gentileza com a API: no máximo ~4 requisições por segundo
        wait = self._next_request - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._next_request = time.monotonic() + 0.25
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            code = e.code
            if code == 401:
                err = OSError_(tr("OpenSubtitles recusou o login (usuário ou senha errados, ou chave da API inválida)."))
                err.refused = True
                raise err from e
            if code == 400 and path == "login":
                raise OSError_(tr("Login recusado: use o NOME DE USUÁRIO do OpenSubtitles, não o e-mail.")) from e
            if code == 406:
                raise QuotaExceeded(tr("A cota diária de downloads do OpenSubtitles acabou. Ela volta amanhã "
                                    "(com login a cota é maior).")) from e
            if code == 429:
                after = e.headers.get("Retry-After", "10") if e.headers else "10"
                raise OSError_(tr("Muitas buscas seguidas no OpenSubtitles: espere {0} s e tente de novo.", after)) from e
            if code == 403:
                err = OSError_(tr("OpenSubtitles recusou a chave da API (403)."))
                err.refused = True
                raise err from e
            if 500 <= code < 600:
                raise OSError_(tr("OpenSubtitles fora do ar no momento (erro {0}).", code)) from e
            raise OSError_(tr("OpenSubtitles respondeu com erro {0}.", code)) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if method == "GET" and again and isinstance(getattr(e, "reason", e), ConnectionResetError):
                return self._request(method, path, params, body, again=False)      # o site derruba uma ou outra conexão
            raise OSError_(tr("Sem conexão com o OpenSubtitles ({0}).", getattr(e, 'reason', e))) from e

    # ------------------------------------------------------------ API

    def login(self, username: str, password: str) -> None:
        if not username or not password:
            return
        if "@" in username:
            raise OSError_(tr("Use o NOME DE USUÁRIO do OpenSubtitles, não o e-mail."))
        r = self._request("POST", "login", body={"username": username, "password": password})
        self.token = r.get("token")
        base = r.get("base_url")        # contas VIP usam outro servidor
        if base:
            self.base = (base if base.startswith("http") else "https://" + base).rstrip("/") + "/api/v1/"
        user = r.get("user") or {}
        if "allowed_downloads" in user:
            self.allowed = user.get("allowed_downloads")
            self.remaining = user.get("allowed_downloads")

    def check_key(self) -> None:
        """Confere a chave sem login (pedido leve, não gasta downloads)."""
        self._request("GET", "infos/formats")

    def user_info(self) -> dict:
        """Cota da conta logada: permitidos, usados e restantes hoje."""
        data = self._request("GET", "infos/user").get("data") or {}
        if "allowed_downloads" in data:
            self.allowed = data.get("allowed_downloads")
        if "remaining_downloads" in data:
            self.remaining = data.get("remaining_downloads")
        return data

    def find_alias(self, names: dict[int, str], episode: int) -> Alias | None:
        """Com que nome e temporada o site conhece esta obra, pelos nomes dos episódios em inglês.

        Acha quem tem este episódio com este nome e confirma com outro episódio da mesma temporada."""
        def matching(number: int, **params) -> dict[tuple, Alias]:
            data = self._request("GET", "subtitles", params={"languages": "en,pt-br", "type": "episode", "episode_number": number,
                                                             **params}).get("data") or []
            want, out = f" {_plain(names[number])} ", {}
            for item in data:
                a = item.get("attributes") or {}
                f = a.get("feature_details") or {}
                said = (a.get("release") or "", f.get("title") or "", *(x.get("file_name") or "" for x in a.get("files") or []))
                if f.get("parent_feature_id") and f.get("episode_number") == number and any(want in f" {_plain(x)} " for x in said):
                    alias = Alias(int(f["parent_feature_id"]), f.get("parent_title") or "", int(f.get("season_number") or 0))
                    out.setdefault((alias.feature, alias.season), alias)
            return out
        usable = [n for n, name in names.items() if n and telling(name)]
        tries = sorted(usable, key=lambda n: (n != episode, abs(n - episode)))[:3]
        if len(tries) < 2:
            return None                        # sem outro episódio para confirmar, seria palpite
        for first in tries[:2]:
            for alias in matching(first, query=names[first]).values():
                for other in (n for n in tries if n != first):
                    if matching(other, parent_feature_id=alias.feature, season_number=alias.season):
                        return alias
        return None

    def catalog(self, tmdb_id: int, series: bool) -> Catalog:
        """Tudo o que o site tem desta obra (todas as línguas, até 3 páginas): o nome que ele usa e quais episódios têm legenda
        em quê. Uma consulta por obra, não por episódio; não gasta download."""
        out = Catalog("")
        for page in (1, 2, 3):
            r = self._request("GET", "subtitles", params={("parent_tmdb_id" if series else "tmdb_id"): tmdb_id, "page": page})
            out.total = int(r.get("total_count") or out.total)
            for item in r.get("data") or []:
                a = item.get("attributes") or {}
                f = a.get("feature_details") or {}
                if int((f.get("parent_tmdb_id") if series else f.get("tmdb_id")) or 0) != tmdb_id:
                    continue
                out.name = out.name or (f.get("parent_title") if series else f.get("title")) or ""
                code = str(a.get("language") or "").lower()
                key = FROM_OS.get(code, code)
                where = (int(f.get("season_number") or 0), int(f.get("episode_number") or 0)) if series else 0
                out.episodes.setdefault(key, set()).add(where)
            if page >= int(r.get("total_pages") or 1):
                break
        if not out.name:                               # sem nenhuma legenda: o nome pelo catálogo de obras do site
            for item in self._request("GET", "features", params={"tmdb_id": tmdb_id}).get("data") or []:
                title = (item.get("attributes") or {}).get("title") or ""
                if title:
                    out.name = title if title != title.lower() else _title_case(title)
                    break
        return out

    def search(self, video: Path, languages: list[str], query: str = "", season: int | None = None,
               episode: int | None = None, quality: str = "", fps: float = 0.0,
               tmdb_id: int | None = None, year: int | None = None, names: tuple = (),
               alias: Alias | None = None) -> list[Result]:
        """Legendas para um vídeo. languages = chaves da interface em ordem de preferência.

        Com o número do TMDB a busca é pela obra certa; se não vier nada, busca pelo nome e pelos outros nomes (o original, o do arquivo)."""
        codes = sorted({OS_LANG.get(k, k) for k in languages})
        params = {"languages": ",".join(codes)}
        try:
            h = moviehash(video)
        except OSError:
            h = None
        if h:
            params["moviehash"] = h
        if alias:
            params["parent_feature_id"], season, tmdb_id, year, names = alias.feature, alias.season, None, None, ()
        elif tmdb_id:
            params["parent_tmdb_id" if episode is not None else "tmdb_id"] = tmdb_id
        elif query:
            params["query"] = query
        if season is not None:
            params["season_number"] = season
        if episode is not None:
            params["episode_number"] = episode
            params["type"] = "episode"
        data = self._request("GET", "subtitles", params=params).get("data") or []
        others = [n for n in dict.fromkeys((query, *names) if tmdb_id else names) if n and (tmdb_id or n.lower() != query.lower())]
        if not data and others and not alias:
            return self.search(video, languages, others[0], season, episode, quality, fps, None, year, tuple(others[1:]))
        out = []
        for item in data:
            a = item.get("attributes") or {}
            files = a.get("files") or []
            if not files or not files[0].get("file_id"):
                continue
            work = a.get("feature_details") or {}
            lang = FROM_OS.get(str(a.get("language", "")).lower(), str(a.get("language", "")).lower())
            out.append(Result(
                file_id=int(files[0]["file_id"]), language=lang, release=a.get("release") or "",
                hash_match=bool(a.get("moviehash_match")), hearing_impaired=bool(a.get("hearing_impaired")),
                foreign_parts_only=bool(a.get("foreign_parts_only")),
                machine_translated=bool(a.get("machine_translated") or a.get("ai_translated")),
                downloads=int(a.get("download_count") or 0), fps=float(a.get("fps") or 0),
                file_name=files[0].get("file_name") or "", upload_date=str(a.get("upload_date") or "")[:10],
                trusted=bool(a.get("from_trusted")),
                tmdb_id=int((work.get("parent_tmdb_id") if episode is not None else work.get("tmdb_id")) or 0),
                year=int(work.get("year") or 0)))
        # na série o ano é o do episódio: só serve para filmes
        out = same_work(out, tmdb_id, year if episode is None else None)
        return rank(out, video.name, [k if k != "por" else "pt-br" for k in languages], quality, fps)

    def download(self, result: Result, dest: Path) -> Path:
        """Baixa a legenda (SRT) para dest. Atualiza self.remaining."""
        r = self._request("POST", "download", body={"file_id": result.file_id, "sub_format": "srt"})
        link = r.get("link")
        if not isinstance(link, str) or not link.startswith(("http://", "https://")):
            raise OSError_(tr("OpenSubtitles não devolveu o link da legenda."))
        if "remaining" in r:
            self.remaining = r.get("remaining")
        if r.get("reset_time"):
            self.reset_time = tr("em {0}", "") + str(r["reset_time"]).replace("hours", "h").replace("hour", "h") \
                .replace("minutes", "min").replace("minute", "min").replace(" and ", " ")
        req = urllib.request.Request(link, headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as f:
                content = f.read()
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OSError_(tr("Não deu para baixar a legenda ({0}).", getattr(e, 'reason', e))) from e
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return dest
