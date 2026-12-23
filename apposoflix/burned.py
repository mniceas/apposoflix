"""Legenda queimada na imagem: o vídeo já mostra as falas escritas (não é faixa, não dá para tirar nem trocar).

Lê a parte de baixo de alguns quadros, guarda só o que parece letra de legenda (claro, com contorno escuro, no meio da
tela) e passa pelo Tesseract (o mesmo das legendas de imagem). Várias falas diferentes que formam frases num idioma
= legenda queimada. Serve para avisar que o vídeo não precisa de outra legenda.
"""
from __future__ import annotations

import re
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from .naming import full_portuguese
from .probe import MediaInfo

WIDTH = 960               # os quadros são lidos nesta largura (letra de legenda fica com ~25 px de altura)
BAND = 0.30               # parte de baixo da tela onde fica a legenda
ROUND = 24                # quadros por rodada; até ROUNDS rodadas, enquanto não tiver certeza
ROUNDS = 3
ENOUGH = 4                # falas diferentes que bastam para parar
NEED = 3                  # mínimo de falas diferentes para dizer que é queimada
BUDGET = 25.0             # segundos: vídeo 4K pesado para de ler quadros aqui (com o que já viu)
_WORD = re.compile(r"[^\W\d_]{3,}")


@dataclass
class Burned:
    language: str                           # chave de naming.LANGUAGES ("" = não deu para saber)
    lines: list[str] = field(default_factory=list)


def _band(path, at: float) -> np.ndarray | None:
    # só o quadro-chave (não decodifica até o instante exato): metade do tempo em vídeo 4K
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-ss", f"{at:.2f}", "-i", str(path),
                        "-map", "0:v:0",
                        "-frames:v", "1", "-vf", f"scale={WIDTH}:-2,crop=iw:ih*{BAND}:0:ih*{1 - BAND},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout or len(r.stdout) % WIDTH:
        return None
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, WIDTH)


def letters(band: np.ndarray) -> np.ndarray | None:
    """Texto preto em fundo branco com só as letras de legenda (claras, com contorno escuro), ou None se não há."""
    bright, dark = band > 190, band < 70
    if bright.mean() < 0.002:               # nada claro o bastante: nem precisa procurar o contorno
        return None
    # escuro a até 3 px (o contorno das letras): primeiro na vertical, depois na horizontal. São 14 passos em vez de 49 × 2, e cada
    # um disputa a vez com a janela
    column = np.logical_or.reduce([np.roll(dark, d, 0) for d in range(-3, 4)])
    near = np.logical_or.reduce([np.roll(column, d, 1) for d in range(-3, 4)])
    ink = bright & near
    share = ink.mean()
    if not 0.002 <= share <= 0.12:
        return None
    cols = np.nonzero(ink.any(0))[0]
    middle = (cols[0] + cols[-1]) / 2 / band.shape[1]
    if not 0.3 <= middle <= 0.7:            # legenda fica centralizada; placas e logotipos, em qualquer lugar
        return None
    return np.pad(np.where(ink, 0, 255).astype(np.uint8), 20, constant_values=255)


def sentence(text: str) -> str:
    """O texto lido, se parece fala escrita (palavras de verdade, quase só letras); senão ""."""
    text = " ".join(text.split())
    words = _WORD.findall(text)
    solid = text.replace(" ", "")
    if len(words) < 2 or not solid or sum(c.isalpha() for c in solid) < 0.75 * len(solid):
        return ""
    return text


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def language_of(lines: list[str]) -> str:
    """Idioma das falas lidas. O OCR (dados em inglês) perde acentos ("Vocé", "nao"): compara sem acento."""
    from .spoken import _WORDS, language_of_text
    text = " ".join(lines)
    found = language_of_text(text)
    if found:
        return found
    words = re.findall(r"[a-z]+", _plain(text))
    score = {lang: sum(w in {_plain(c) for c in common} for w in words) for lang, common in _WORDS.items()}
    ranked = sorted(score.values(), reverse=True)
    best = max(score, key=score.get)
    return best if ranked[0] >= 3 and ranked[0] >= 1.5 * ranked[1] else ""


_SEEN: dict = {}


def cached(info: MediaInfo, should_stop=lambda: False) -> Burned | None:
    """detect() lembrado por arquivo (a aba e a verificação não leem o mesmo vídeo duas vezes)."""
    try:
        st = info.path.stat()
        key = (str(info.path), st.st_size, st.st_mtime_ns)
    except OSError:
        return None
    if key not in _SEEN:
        found = detect(info, should_stop)
        if should_stop():
            return found
        _SEEN[key] = found
    return _SEEN[key]


def needed(tracks) -> bool:
    """Vale procurar: o vídeo não tem legenda completa no idioma principal (nem de arquivo) nem áudio nele."""
    from .naming import is_main
    return not any(t.kind in ("subtitle", "audio") and not t.forced and is_main(t.language) for t in tracks)


def detect(info: MediaInfo, should_stop=lambda: False) -> Burned | None:
    """Burned se o vídeo tem legenda queimada; None se não tem ou se não há como ler (sem Tesseract)."""
    from . import ocr
    if not info.videos or not info.duration or info.duration < 60 or not ocr.available("eng"):
        return None
    reader = ocr.Tesseract("eng")          # lê bem qualquer língua de letras latinas
    end = time.monotonic() + BUDGET
    seen: list[str] = []
    keys: set[str] = set()
    try:
        with ThreadPoolExecutor(6) as pool:
            for r in range(ROUNDS):
                ats = [info.duration * (0.08 + 0.84 * (i + r / ROUNDS) / ROUND) for i in range(ROUND)]
                for band in pool.map(lambda at: _band(info.path, at), ats):
                    if should_stop():
                        return None
                    page = letters(band) if band is not None else None
                    line = sentence(reader.read(page)) if page is not None else ""
                    key = re.sub(r"\W", "", line.lower())[:30]
                    if line and key not in keys:
                        keys.add(key)
                        seen.append(line)
                if len(seen) >= ENOUGH or time.monotonic() > end:
                    break
    finally:
        reader.close()
    if len(seen) < NEED:
        return None
    language = language_of(seen)
    if not language and len(seen) < ENOUGH:
        return None                         # poucas linhas sem idioma: pode ser placa, nome, crédito
    return Burned(full_portuguese(language, " ".join(seen)), seen)
