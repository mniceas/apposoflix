"""Novas versões: confere a última release no GitHub, baixa o pacote do jeito que o app foi instalado e confere o SHA-256.

Instalar:
- RPM: `pkexec dnf install` (o sistema pede a senha de administrador);
- Flatpak: o arquivo baixado vai para o instalador do sistema (Discover), pelo portal. Reinstalar sozinho de dentro da caixa
  exigiria a permissão org.freedesktop.Flatpak, que deixa o app rodar qualquer comando fora dela: não vale o risco;
- código-fonte: só o link da release.
A conferência sozinha a cada abertura é uma pergunta pública à API do GitHub (limite: 60 por hora), sem nada da pessoa."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr
from . import __version__

REPO = "mniceas/apposoflix"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
AUTO = True          # procurar sozinho ao abrir (os testes desligam)


class UpdateError(RuntimeError):
    pass


@dataclass
class Asset:
    name: str
    url: str
    size: int = 0
    sha256: str = ""


@dataclass
class Release:
    version: str
    url: str
    notes: str = ""
    assets: list[Asset] = field(default_factory=list)


def version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text)[:4])


def newer(other: str, mine: str = __version__) -> bool:
    return version_tuple(other) > version_tuple(mine)


def latest(api: str = API, timeout: float = 10) -> Release:
    req = urllib.request.Request(api, headers={"User-Agent": f"ApposoFlix v{__version__}",
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise UpdateError(tr("o GitHub respondeu {0}", e.code)) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError(tr("sem conexão com o GitHub")) from e
    except ValueError as e:
        raise UpdateError(tr("resposta estranha do GitHub")) from e
    tag = str(data.get("tag_name") or "")
    if not version_tuple(tag):
        raise UpdateError(tr("o GitHub não disse a versão"))
    assets = [Asset(str(a.get("name", "")), str(a.get("browser_download_url", "")), int(a.get("size") or 0),
                    str(a.get("digest") or "").removeprefix("sha256:")) for a in data.get("assets") or []]
    return Release(tag.lstrip("v"), str(data.get("html_url") or RELEASES), str(data.get("body") or ""), assets)


def how_installed() -> str:
    """"flatpak", "rpm" ou "source"."""
    if Path("/.flatpak-info").exists():
        return "flatpak"
    here = Path(__file__).resolve()
    if str(here).startswith(("/usr/lib/", "/usr/lib64/", "/usr/share/")):
        return "rpm"
    return "source"


def pick(release: Release, kind: str) -> Asset | None:
    for a in release.assets:
        if kind == "flatpak" and a.name.endswith(".flatpak"):
            return a
        if kind == "rpm" and a.name.startswith("apposoflix-") and a.name.endswith(".noarch.rpm") \
                and not a.name.startswith("apposoflix-whisper"):
            return a
    return None


def download(asset: Asset, folder: Path, progress=None, should_stop=lambda: False, timeout: float = 30) -> Path:
    """Baixa para folder e confere o SHA-256 que o GitHub dá. Arquivo errado ou incompleto não fica."""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / asset.name
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    req = urllib.request.Request(asset.url, headers={"User-Agent": f"ApposoFlix v{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or asset.size or 0)
            got = 0
            while chunk := r.read(1 << 16):
                if should_stop():
                    raise UpdateError("cancelado")
                out.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        part.unlink(missing_ok=True)
        raise UpdateError(tr("o download falhou: {0}", e)) from e
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    if asset.sha256 and digest.hexdigest() != asset.sha256.lower():
        part.unlink(missing_ok=True)
        raise UpdateError(tr("o arquivo baixado não confere com o da release (SHA-256 diferente): não foi instalado"))
    part.replace(dest)
    return dest


def install_command(path: Path) -> list[str]:
    """RPM: o dnf instala por cima, com a senha de administrador pedida pelo sistema."""
    return ["pkexec", "dnf", "install", "-y", str(path)]
