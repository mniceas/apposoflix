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
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

API_URL = "https://api.opensubtitles.com/api/v1/"
USER_AGENT = f"ApposoFlix v{__version__}"
TIMEOUT = 30

# chave da interface → código de idioma do OpenSubtitles
OS_LANG = {"pt-br": "pt-br", "por": "pt-br", "pt-pt": "pt-pt", "eng": "en", "spa": "es", "es-419": "es",
           "jpn": "ja", "fre": "fr", "ger": "de", "ita": "it", "kor": "ko", "chi": "zh-cn", "rus": "ru"}
# código do OpenSubtitles → chave da interface
FROM_OS = {"pt-br": "pt-br", "pb": "pt-br", "pt-pt": "pt-pt", "pt": "pt-pt", "en": "eng", "es": "spa", "ja": "jpn",
           "fr": "fre", "de": "ger", "it": "ita", "ko": "kor", "zh-cn": "chi", "zh-tw": "chi", "ru": "rus"}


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


def rank(results: list[Result], video_name: str, languages: list[str]) -> list[Result]:
    """Ordena do melhor para o pior: idioma preferido, feita para o arquivo, mesma release, sem
    "só partes estrangeiras", não traduzida por máquina, mais baixada."""
    mine = _tokens(Path(video_name).stem)
    for r in results:
        lang_pos = languages.index(r.language) if r.language in languages else len(languages)
        overlap = len(mine & _tokens(r.release)) / max(len(mine), 1)
        r.score = (-lang_pos * 1000 + (500 if r.hash_match else 0) + overlap * 200
                   - (300 if r.foreign_parts_only else 0) - (150 if r.machine_translated else 0)
                   - (20 if r.hearing_impaired else 0) + min(r.downloads, 100_000) / 1000)
    return sorted(results, key=lambda r: r.score, reverse=True)


class OpenSubtitles:
    def __init__(self, api_key: str, base_url: str = API_URL, user_agent: str = USER_AGENT):
        if not api_key:
            raise OSError_("Falta a chave da API do OpenSubtitles (Configurações).")
        self.api_key = api_key
        self.base = base_url if base_url.endswith("/") else base_url + "/"
        self.user_agent = user_agent
        self.token: str | None = None
        self.remaining: int | None = None
        self._next_request = 0.0

    # ------------------------------------------------------------ HTTP

    def _request(self, method: str, path: str, params: dict | None = None, body: dict | None = None) -> dict:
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
                raise OSError_("OpenSubtitles recusou o login (usuário ou senha errados, ou chave da API inválida).") from e
            if code == 400 and path == "login":
                raise OSError_("Login recusado: use o NOME DE USUÁRIO do OpenSubtitles, não o e-mail.") from e
            if code == 406:
                raise QuotaExceeded("A cota diária de downloads do OpenSubtitles acabou. Ela volta amanhã "
                                    "(com login a cota é maior).") from e
            if code == 429:
                after = e.headers.get("Retry-After", "10") if e.headers else "10"
                raise OSError_(f"Muitas buscas seguidas no OpenSubtitles: espere {after} s e tente de novo.") from e
            if code == 403:
                raise OSError_("OpenSubtitles recusou a chave da API (403).") from e
            if 500 <= code < 600:
                raise OSError_(f"OpenSubtitles fora do ar no momento (erro {code}).") from e
            raise OSError_(f"OpenSubtitles respondeu com erro {code}.") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OSError_(f"Sem conexão com o OpenSubtitles ({getattr(e, 'reason', e)}).") from e

    # ------------------------------------------------------------ API

    def login(self, username: str, password: str) -> None:
        if not username or not password:
            return
        if "@" in username:
            raise OSError_("Use o NOME DE USUÁRIO do OpenSubtitles, não o e-mail.")
        r = self._request("POST", "login", body={"username": username, "password": password})
        self.token = r.get("token")
        base = r.get("base_url")        # contas VIP usam outro servidor
        if base:
            self.base = (base if base.startswith("http") else "https://" + base).rstrip("/") + "/api/v1/"
        user = r.get("user") or {}
        if "allowed_downloads" in user:
            self.remaining = user.get("allowed_downloads")

    def search(self, video: Path, languages: list[str], query: str = "", season: int | None = None,
               episode: int | None = None) -> list[Result]:
        """Legendas para um vídeo. languages = chaves da interface em ordem de preferência."""
        codes = sorted({OS_LANG.get(k, k) for k in languages})
        params = {"languages": ",".join(codes)}
        try:
            h = moviehash(video)
        except OSError:
            h = None
        if h:
            params["moviehash"] = h
        if query:
            params["query"] = query
        if season is not None:
            params["season_number"] = season
        if episode is not None:
            params["episode_number"] = episode
            params["type"] = "episode"
        data = self._request("GET", "subtitles", params=params).get("data") or []
        out = []
        for item in data:
            a = item.get("attributes") or {}
            files = a.get("files") or []
            if not files or not files[0].get("file_id"):
                continue
            lang = FROM_OS.get(str(a.get("language", "")).lower(), str(a.get("language", "")).lower())
            out.append(Result(
                file_id=int(files[0]["file_id"]), language=lang, release=a.get("release") or "",
                hash_match=bool(a.get("moviehash_match")), hearing_impaired=bool(a.get("hearing_impaired")),
                foreign_parts_only=bool(a.get("foreign_parts_only")),
                machine_translated=bool(a.get("machine_translated") or a.get("ai_translated")),
                downloads=int(a.get("download_count") or 0), fps=float(a.get("fps") or 0),
                file_name=files[0].get("file_name") or ""))
        return rank(out, video.name, [k if k != "por" else "pt-br" for k in languages])

    def download(self, result: Result, dest: Path) -> Path:
        """Baixa a legenda (SRT) para dest. Atualiza self.remaining."""
        r = self._request("POST", "download", body={"file_id": result.file_id, "sub_format": "srt"})
        link = r.get("link")
        if not isinstance(link, str) or not link.startswith(("http://", "https://")):
            raise OSError_("OpenSubtitles não devolveu o link da legenda.")
        if "remaining" in r:
            self.remaining = r.get("remaining")
        req = urllib.request.Request(link, headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as f:
                content = f.read()
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OSError_(f"Não deu para baixar a legenda ({getattr(e, 'reason', e)}).") from e
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return dest
