"""Extras opcionais, baixados só quando a pessoa pede e removíveis pelo app (Configurações → Tradução e transcrição).

- modelos do whisper.cpp (Hugging Face, repositório oficial do whisper.cpp);
- idiomas do Tesseract, para ler legendas de imagem (repositório oficial, tessdata_fast).
Regra do projeto: um extra só entra se melhora algo, e o app sempre mostra que dá para remover.
(O pykakasi, pequeno, vem dentro dos pacotes: decisão do usuário, 2026-12-21.)"""
from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr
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
    kind: str                          # "whisper" | "leitura"
    file: str = ""                     # nome do modelo

    @property
    def size(self) -> int:
        return sum(p.size for p in self.packages)


_TESS = "https://github.com/tesseract-ocr/tessdata_fast/raw/4.1.0/"
_HF = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"

EXTRAS: dict[str, Extra] = {e.key: e for e in (
    Extra("whisper", tr("Modelo de transcrição large-v3-turbo"),
          tr("Gera legenda pelo áudio e descobre o idioma do áudio. Baixado na primeira transcrição."),
          (Package(_HF + "ggml-large-v3-turbo.bin",
                   "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69", 1_624_555_275),), "whisper", file="ggml-large-v3-turbo.bin"),
    Extra("hindi", tr("Modelo de transcrição para hindi"),
          tr("Legenda em português ou inglês pelo áudio de vídeos em hindi: bem mais fiel. Nos outros idiomas o modelo comum basta."),
          (Package(_HF + "ggml-large-v3-q5_0.bin",
                   "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1", 1_081_140_203),), "whisper", file="ggml-large-v3-q5_0.bin"),
    Extra("leitura", tr("Leitura de legendas de imagem"),
          tr("Transforma legendas de Blu-ray em texto: português, inglês, espanhol, francês, alemão e italiano."),
          tuple(Package(f"{_TESS}{lang}.traineddata", sha, size) for lang, sha, size in (
              ("por", "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb", 1_982_756),
              ("eng", "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2", 4_113_088),
              ("spa", "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464", 2_294_433),
              ("fra", "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca", 1_130_365),
              ("deu", "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d", 1_525_436),
              ("ita", "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827", 2_701_314))), "leitura"),
)}


def data_dir() -> Path:
    from .transcribe import data_dir as d
    return d()


def installed(key: str) -> Path | None:
    """Onde está, ou None."""
    if EXTRAS[key].kind == "leitura":
        from .ocr import find_tessdata
        places = [find_tessdata(name) for name in _tess_names(key)]
        if None in places:
            return None
        return next((d for d in places if d == _tess_dir()), places[0])
    from .transcribe import find_model
    return find_model(EXTRAS[key].file)


def removable(key: str) -> bool:
    """Só o que o app baixou (um modelo copiado para a pasta de desenvolvimento fica como está)."""
    where = installed(key)
    if EXTRAS[key].kind == "leitura":
        return where == _tess_dir()
    return where is not None and where.parent in {data_dir() / "modelos", Path.home() / ".local/share/apposoflix/modelos"}


def used(key: str) -> int:
    """Espaço que ocupa no disco."""
    where = installed(key)
    if where is not None and EXTRAS[key].kind == "leitura":
        return sum(f.stat().st_size for f in _tess_files(key)) or EXTRAS[key].size
    return where.stat().st_size if where is not None else 0


def _tess_dir() -> Path:
    return data_dir() / "tessdata"


def _tess_names(key: str) -> list[str]:
    return [p.url.rsplit("/", 1)[1].removesuffix(".traineddata") for p in EXTRAS[key].packages]


def _tess_files(key: str) -> list[Path]:
    """Os que o app baixou."""
    return [f for name in _tess_names(key) if (f := _tess_dir() / f"{name}.traineddata").is_file()]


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
        raise ExtraError(tr("o download falhou: {0}", e)) from e
    if pkg.sha256 and digest.hexdigest() != pkg.sha256:
        part.unlink(missing_ok=True)
        raise ExtraError(tr("o arquivo baixado não confere (SHA-256 diferente): não foi instalado"))
    if pkg.size and part.stat().st_size < pkg.size * 0.9:
        part.unlink(missing_ok=True)
        raise ExtraError(tr("o download veio incompleto"))
    part.replace(dest)
    return done


def install(key: str, progress=None, should_stop=lambda: False) -> None:
    e = EXTRAS[key]
    if e.kind == "leitura":
        from .ocr import find_tessdata
        _tess_dir().mkdir(parents=True, exist_ok=True)
        missing = [(n, p) for n, p in zip(_tess_names(key), e.packages) if find_tessdata(n) is None]
        done, total = 0, sum(p.size for _, p in missing)
        for name, p in missing:
            done = _fetch(p, _tess_dir() / f"{name}.traineddata", progress, done, total, should_stop)
        return
    folder = data_dir() / "modelos"
    folder.mkdir(parents=True, exist_ok=True)
    _fetch(e.packages[0], folder / e.file, progress, 0, e.size, should_stop)


def remove(key: str) -> None:
    if not removable(key):
        raise ExtraError(tr("não foi baixado pelo app: fica como está"))
    if EXTRAS[key].kind == "leitura":
        for f in _tess_files(key):
            f.unlink()
        return
    installed(key).unlink()
