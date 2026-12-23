"""Extras opcionais, baixados só quando a pessoa pede e removíveis pelo app (Configurações → Tradução e transcrição).

- modelos do whisper.cpp (Hugging Face, repositório oficial do whisper.cpp).
Regra do projeto: um extra só entra se melhora algo, e o app sempre mostra que dá para remover.
(O pykakasi, pequeno, vem dentro dos pacotes: decisão do usuário, 2026-12-21.)"""
from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__


class ExtraError(RuntimeError):
    pass


@dataclass(frozen=True)
class Package:
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class Extra:
    key: str
    title: str
    what: str
    packages: tuple[Package, ...]
    kind: str                          # "whisper" (por enquanto o único tipo)
    file: str = ""                     # nome do modelo

    @property
    def size(self) -> int:
        return sum(p.size for p in self.packages)


_HF = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"

EXTRAS: dict[str, Extra] = {e.key: e for e in (
    Extra("whisper", "Modelo de transcrição large-v3-turbo",
          "Gera legenda pelo áudio e descobre o idioma do áudio. Baixado na primeira transcrição.",
          (Package(_HF + "ggml-large-v3-turbo.bin",
                   "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69", 1_624_555_275),), "whisper", file="ggml-large-v3-turbo.bin"),
    Extra("hindi", "Modelo de transcrição para hindi",
          "Legenda em português pelo áudio de vídeos em hindi: bem mais fiel. Nos outros idiomas o modelo comum basta.",
          (Package(_HF + "ggml-large-v3-q5_0.bin",
                   "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1", 1_081_140_203),), "whisper", file="ggml-large-v3-q5_0.bin"),
)}


def data_dir() -> Path:
    from .transcribe import data_dir as d
    return d()


def installed(key: str) -> Path | None:
    """Onde está, ou None."""
    from .transcribe import find_model
    return find_model(EXTRAS[key].file)


def removable(key: str) -> bool:
    """Só o que o app baixou (um modelo copiado para a pasta de desenvolvimento fica como está)."""
    where = installed(key)
    return where is not None and where.parent in {data_dir() / "modelos", Path.home() / ".local/share/apposoflix/modelos"}


def used(key: str) -> int:
    """Espaço que ocupa no disco."""
    where = installed(key)
    return where.stat().st_size if where is not None else 0


def _fetch(pkg: Package, dest: Path, progress, done: int, total: int, should_stop) -> int:
    req = urllib.request.Request(pkg.url, headers={"User-Agent": f"ApposoFlix v{__version__}"})
    digest = hashlib.sha256()
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(req, timeout=60) as r, part.open("wb") as f:
            while chunk := r.read(1 << 20):
                if should_stop():
                    raise ExtraError("parado")
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(min(done / total, 1.0))
    except ExtraError:
        part.unlink(missing_ok=True)
        raise
    except OSError as e:
        part.unlink(missing_ok=True)
        raise ExtraError(f"o download falhou: {e}") from e
    if pkg.sha256 and digest.hexdigest() != pkg.sha256:
        part.unlink(missing_ok=True)
        raise ExtraError("o arquivo baixado não confere (SHA-256 diferente): não foi instalado")
    if pkg.size and part.stat().st_size < pkg.size * 0.9:
        part.unlink(missing_ok=True)
        raise ExtraError("o download veio incompleto")
    part.replace(dest)
    return done


def install(key: str, progress=None, should_stop=lambda: False) -> None:
    e = EXTRAS[key]
    folder = data_dir() / "modelos"
    folder.mkdir(parents=True, exist_ok=True)
    _fetch(e.packages[0], folder / e.file, progress, 0, e.size, should_stop)


def remove(key: str) -> None:
    if not removable(key):
        raise ExtraError("não foi baixado pelo app: fica como está")
    installed(key).unlink()
