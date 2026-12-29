"""SubDL (subdl.com): outra fonte de legendas, junto com o OpenSubtitles.

API (subdl.com/api-doc, lida em 2026-12-21): GET https://api.subdl.com/api/v1/subtitles?api_key=…&tmdb_id|film_name…
&type=movie|tv&season_number&episode_number&languages=EN,BR_PT&subs_per_page≤30&unpack=1. Chave errada → 403
{"error": "not_authorized"}. Download: https://dl.subdl.com + url (zip) ou, com unpack=1, cada arquivo do pacote.
Termos (subdl.com/terms, 06/09/2026): o app pode usar a chave de cada pessoa ("bring their own API key"), sem pedir a
senha, sem juntar chaves; grátis = 2.000 pedidos/dia por conta; downloads anônimos: 300/dia por IP.
CUIDADO: os links que a API devolve trazem a chave (?api_key=…): tirar antes de guardar (clean_url)."""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .i18n import tr
from . import __version__, naming

BASE = "https://api.subdl.com/api/v1/"
DL = "https://dl.subdl.com"
# chave da interface → código do SubDL (conferidos na API: os desconhecidos são ignorados por ela)
TO_SUBDL = {"pt-br": "BR_PT", "por": "BR_PT", "pt-pt": "PT", "eng": "EN", "spa": "ES", "es-419": "ES", "jpn": "JA",
            "chi": "ZH", "kor": "KO", "fre": "FR", "ger": "DE", "ita": "IT", "rus": "RU"}
FROM_SUBDL = {"BR_PT": "pt-br", "PT": "pt-pt", "EN": "eng", "ES": "spa", "JA": "jpn", "ZH": "chi", "ZH_BG": "chi",
              "KO": "kor", "FR": "fre", "DE": "ger", "IT": "ita", "RU": "rus", "AR": "ara", "VI": "vie", "TR": "tur",
              "PL": "pol", "NL": "dut", "SV": "swe", "UK": "ukr", "TH": "tha", "ID": "ind", "HI": "hin"}
SUBTITLE = (".srt", ".ass", ".ssa", ".vtt")
PROBE = {"tmdb_id": 27205, "type": "movie", "languages": "EN"}      # um filme qualquer, só para a chave ser testada


class SubDLError(RuntimeError):
    refused = False


class SubDL:
    def __init__(self, key: str, base: str = BASE, timeout: float = 15):
        self.key, self.base, self.timeout = key, base, timeout

    def _get(self, path: str, **params) -> dict:
        url = self.base + path + "?" + urllib.parse.urlencode({"api_key": self.key, **params})
        req = urllib.request.Request(url, headers={"User-Agent": f"ApposoFlix v{__version__}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                data = json.loads(e.read() or b"{}")
            except ValueError:
                data = {}
            if e.code in (401, 403) or data.get("error") == "not_authorized":
                err = SubDLError(tr("O SubDL recusou a chave da API."))
                err.refused = True
                raise err from e
            if e.code == 429:
                raise SubDLError(tr("Muitos pedidos seguidos ao SubDL: espere um pouco e tente de novo.")) from e
            raise SubDLError(tr("O SubDL respondeu com erro {0}.", e.code)) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SubDLError(tr("Sem conexão com o SubDL ({0}).", getattr(e, 'reason', e))) from e
        except ValueError as e:
            raise SubDLError(tr("O SubDL mandou uma resposta que não deu para ler.")) from e
        if data.get("status") is False and data.get("error") == "not_authorized":
            err = SubDLError(tr("O SubDL recusou a chave da API."))
            err.refused = True
            raise err
        return data

    def check_key(self) -> None:
        """Faz uma busca pequena: SubDLError (com .refused) se a chave não vale."""
        self._get("subtitles", **PROBE)

    def search(self, video: Path, languages: list[str], query: str = "", season: int | None = None,
               episode: int | None = None, quality: str = "", fps: float = 0.0, tmdb_id: int | None = None,
               year: int | None = None) -> list:
        """Legendas no formato do OpenSubtitles (opensubs.Result, source="SubDL"), sem ordenar."""
        from .opensubs import Result, same_work
        codes = sorted({TO_SUBDL[k] for k in languages if k in TO_SUBDL})
        params = {"type": "tv" if episode is not None else "movie", "subs_per_page": 30, "unpack": 1, "client": "other"}
        if codes:
            params["languages"] = ",".join(codes)
        if tmdb_id:
            params["tmdb_id"] = tmdb_id
        elif query:
            params["film_name"] = query
            if year and episode is None:
                params["year"] = year
        else:
            return []
        if season is not None:
            params["season_number"] = season
        if episode is not None:
            params["episode_number"] = episode
        data = self._get("subtitles", **params)
        work = (data.get("results") or [{}])[0]
        out = []
        for item in data.get("subtitles") or []:
            lang = FROM_SUBDL.get(str(item.get("language") or "").upper(), str(item.get("language") or "").lower())
            url, name = _pick(item, episode)
            if not url:
                continue
            try:
                fps_ = float(item.get("fps") or 0)
            except (TypeError, ValueError):
                fps_ = 0.0
            release = str(item.get("release_name") or "")
            out.append(Result(
                file_id=_number(url), language=lang, release=release, hash_match=False, hearing_impaired=bool(item.get("hi")),
                foreign_parts_only="forced" in release.lower(), machine_translated=False, downloads=0, fps=fps_,
                file_name=name, tmdb_id=int(work.get("tmdb_id") or 0), year=int(work.get("year") or 0),
                source="SubDL", url=url))
        return same_work(out, tmdb_id, year if episode is None else None)

    def download(self, result, dest: Path) -> Path:
        """Baixa (arquivo solto do pacote, ou o zip, de onde tira a legenda do episódio). dest ganha a extensão certa."""
        req = urllib.request.Request(DL + result.url, headers={"User-Agent": f"ApposoFlix v{__version__}", "x-api-key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise SubDLError(tr("O SubDL limitou os downloads de hoje: tente amanhã.")) from e
            raise SubDLError(tr("O SubDL respondeu com erro {0} ao baixar.", e.code)) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SubDLError(tr("Não deu para baixar a legenda do SubDL ({0}).", getattr(e, 'reason', e))) from e
        name, content = result.file_name, raw
        if raw[:2] == b"PK":
            name, content = _from_zip(raw, result.file_name)
        ext = Path(name).suffix.lower()
        dest = dest.with_suffix(ext if ext in SUBTITLE else ".srt")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return dest


def clean_url(url: str) -> str:
    """Tira a chave (api_key) que a API põe nos links."""
    return re.sub(r"[?&]api_key=[^&]*", "", str(url or ""))


def _number(url: str) -> int:
    """Número estável para o nome do arquivo baixado ("3594431-8511753" → 8511753; arquivo do pacote → hash)."""
    m = re.search(r"-(\d+)\.zip", url)
    if m:
        return int(m.group(1))
    import zlib
    return zlib.crc32(url.encode())


def _wanted(name: str, episode: int | None) -> bool:
    if episode is None:
        return True
    k = naming.episode_key(name)
    return k is not None and k.episode == episode


def _pick(item: dict, episode: int | None) -> tuple[str, str]:
    """(link sem a chave, nome) da legenda deste episódio: num pacote, o arquivo dele; senão o zip inteiro."""
    files = [f for f in item.get("unpack_files") or [] if Path(str(f.get("name") or "")).suffix.lower() in SUBTITLE]
    if episode is not None and files:
        mine = [f for f in files if f.get("episode") == episode] or [f for f in files if _wanted(str(f.get("name")), episode)]
        if len(mine) == 1 or (mine and not item.get("full_season")):
            return clean_url(mine[0].get("url")), str(mine[0].get("name") or "")
        if item.get("full_season"):
            return "", ""                              # pacote sem este episódio (ou sem como saber qual é)
    if episode is not None and item.get("full_season"):
        return "", ""
    return clean_url(item.get("url")), str((files[0].get("name") if len(files) == 1 else "") or item.get("name") or "")


def _from_zip(raw: bytes, hint: str) -> tuple[str, bytes]:
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as e:
        raise SubDLError(tr("O SubDL mandou um arquivo estragado.")) from e
    names = [n for n in z.namelist() if Path(n).suffix.lower() in SUBTITLE and not n.endswith("/")]
    if not names:
        raise SubDLError(tr("O pacote do SubDL não tem legenda que o app leia (srt, ass, vtt)."))
    k = naming.episode_key(hint) if hint else None
    best = [n for n in names if Path(n).name == Path(hint).name] or \
           ([n for n in names if _wanted(n, k.episode)] if k else []) or names
    if len(best) > 1 and k is None and len(names) > 1:
        raise SubDLError(tr("O pacote do SubDL tem várias legendas e não deu para saber qual é a do vídeo."))
    return best[0], z.read(best[0])
