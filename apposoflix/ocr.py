"""Lê legendas de imagem (PGS, as de Blu-ray) como texto: OCR com o Tesseract, no próprio computador.

O ffmpeg copia a faixa para um .sup; aqui o .sup é aberto (tempos exatos + imagens) e cada imagem vai
para a libtesseract por ctypes (não precisa do programa "tesseract", só da biblioteca e dos dados do
idioma). Os tempos servem mesmo sem OCR: são a melhor referência para sincronizar outra legenda.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import struct
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from .i18n import tr
from . import mkvindex
from .memo import Memo
from .plan import Track
from .probe import MediaInfo
from .transcribe import Cue, data_dir

PGS_CODECS = {"hdmv_pgs_subtitle", "pgssub"}
# chave da interface → dados do Tesseract
TESS_LANG = {"eng": "eng", "pt-br": "por", "por": "por", "pt-pt": "por", "spa": "spa", "es-419": "spa", "fre": "fra",
             "ger": "deu", "ita": "ita", "und": "eng"}


class OcrError(RuntimeError):
    pass


def is_pgs(track: Track) -> bool:
    return track.kind == "subtitle" and (track.codec in PGS_CODECS
                                         or bool(track.external and track.path.suffix.lower() == ".sup"))


# ---------------------------------------------------------------- Tesseract

_OPENING = threading.Lock()
_OPENED: list = []


def _library():
    """A biblioteca, com um núcleo por leitor: são vários leitores ao mesmo tempo (ver ocr_track).
    Aberta uma vez, com trava: duas threads abrindo juntas mexiam na mesma variável de ambiente e a segunda caía
    (KeyError)."""
    with _OPENING:
        if not _OPENED:
            _OPENED.append(_open_with_one_core())
        return _OPENED[0]


def _forget_library():
    with _OPENING:
        _OPENED.clear()


def _open_with_one_core():
    before = os.environ.get("OMP_THREAD_LIMIT")
    os.environ["OMP_THREAD_LIMIT"] = "1"            # só vale na hora de abrir a biblioteca
    try:
        return _open_library()
    finally:
        os.environ.pop("OMP_THREAD_LIMIT", None)
        if before is not None:
            os.environ["OMP_THREAD_LIMIT"] = before


def _open_library():
    for name in ("libtesseract.so.5.5", "libtesseract.so.5", "libtesseract.so", ctypes.util.find_library("tesseract")):
        if not name:
            continue
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


def find_tessdata(lang: str) -> Path | None:
    for d in (data_dir() / "tessdata", Path("/app/share/tessdata"), Path("/usr/share/tesseract/tessdata"),
              Path("/usr/share/tessdata"), Path("/usr/share/tesseract-ocr/5/tessdata")):
        if (d / f"{lang}.traineddata").is_file():
            return d
    return None


def readable(language: str) -> bool:
    """Idioma que dá para ler (com ou sem os dados dele neste computador)."""
    return language in TESS_LANG


def available(language: str) -> bool:
    lang = TESS_LANG.get(language)
    return bool(lang and find_tessdata(lang) and _library())


class Tesseract:
    def __init__(self, language: str):
        lang = TESS_LANG.get(language)
        folder = find_tessdata(lang) if lang else None
        lib = _library()
        if lib is None:
            raise OcrError(tr("falta a biblioteca do Tesseract (no Fedora: sudo dnf install tesseract)"))
        if folder is None:
            raise OcrError(tr("faltam os dados do Tesseract para o idioma “{0}”", language)
                           + (tr(" (no Fedora: sudo dnf install tesseract-langpack-{0})", lang) if lang else ""))
        lib.TessBaseAPICreate.restype = ctypes.c_void_p
        lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPISetVariable.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.TessBaseAPISetImage.argtypes = [ctypes.c_void_p, ctypes.c_char_p] + [ctypes.c_int] * 4
        lib.TessBaseAPISetSourceResolution.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
        lib.TessDeleteText.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIEnd.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIDelete.argtypes = [ctypes.c_void_p]
        self.lib, self.api = lib, lib.TessBaseAPICreate()
        if lib.TessBaseAPIInit3(self.api, str(folder).encode(), lang.encode()) != 0:
            lib.TessBaseAPIDelete(self.api)
            raise OcrError(tr("o Tesseract não abriu os dados do idioma"))
        lib.TessBaseAPISetVariable(self.api, b"debug_file", b"/dev/null")
        lib.TessBaseAPISetPageSegMode(self.api, 6)        # um bloco de texto

    def read(self, gray: np.ndarray) -> str:
        h, w = gray.shape
        self.lib.TessBaseAPISetImage(self.api, gray.astype(np.uint8).tobytes(), w, h, 1, w)
        self.lib.TessBaseAPISetSourceResolution(self.api, 150)
        p = self.lib.TessBaseAPIGetUTF8Text(self.api)
        if not p:
            return ""
        text = ctypes.string_at(p).decode("utf-8", "replace")
        self.lib.TessDeleteText(p)
        return text

    def close(self):
        if self.api:
            self.lib.TessBaseAPIEnd(self.api)
            self.lib.TessBaseAPIDelete(self.api)
            self.api = None


# ---------------------------------------------------------------- PGS (.sup)

@dataclass
class Picture:
    start: float
    end: float
    parts: list[tuple[int, int, int, int, bytes]] = field(default_factory=list)   # x, y, larg., alt., RLE
    palette: dict[int, tuple[int, int]] = field(default_factory=dict)             # cor → (brilho, opacidade)


def read_sup(data: bytes) -> list[Picture]:
    """Imagens com início e fim. Uma composição vazia (ou a seguinte) encerra a anterior."""
    out: list[Picture] = []
    objects: dict[int, tuple[int, int, bytes]] = {}
    palettes: dict[int, dict[int, tuple[int, int]]] = {}
    comp: list[tuple[int, int, int]] = []
    pal_id = 0
    pts = 0.0
    pos = 0
    current: Picture | None = None
    while pos + 13 <= len(data):
        if data[pos:pos + 2] != b"PG":
            raise OcrError(tr("a legenda de imagem está em um formato que não sei ler"))
        stamp, kind, size = struct.unpack(">I4xBH", data[pos + 2:pos + 13])
        body = data[pos + 13:pos + 13 + size]
        pos += 13 + size
        if kind == 0x16 and len(body) >= 11:              # composição: o que aparece na tela
            pts, state, pal_id, n = stamp / 90000, body[7], body[9], body[10]
            if state == 0x80:                             # começo de época: esquece os objetos
                objects.clear()
                palettes.clear()
            comp, q = [], 11
            for _ in range(n):
                if q + 8 > len(body):
                    break
                oid, _win, flags, x, y = struct.unpack(">HBBHH", body[q:q + 8])
                q += 16 if flags & 0x80 else 8
                comp.append((oid, x, y))
        elif kind == 0x14 and len(body) >= 2:             # paleta
            pal = palettes.setdefault(body[0], {})
            for i in range(2, len(body) - 4, 5):
                pal[body[i]] = (body[i + 1], body[i + 4])
        elif kind == 0x15 and len(body) >= 4:             # objeto (imagem), às vezes em pedaços
            oid, seq = struct.unpack(">H", body[:2])[0], body[3]
            if seq & 0x80 and len(body) >= 11:
                w, h = struct.unpack(">HH", body[7:11])
                objects[oid] = (w, h, body[11:])
            elif oid in objects:
                w, h, old = objects[oid]
                objects[oid] = (w, h, old + body[4:])
        elif kind == 0x80:                                # fim da composição
            parts = [(x, y, *objects[o]) for o, x, y in comp if o in objects]
            if current is not None:
                if parts and parts == current.parts:      # repetição (retomada): a mesma imagem continua
                    continue
                current.end = pts
                if current.end > current.start:
                    out.append(current)
            current = Picture(pts, pts, parts, dict(palettes.get(pal_id, {}))) if parts else None
    if current is not None:
        current.end = current.start + 3
        out.append(current)
    return out


# cor solta(s) | fim da linha | N transparentes (curto, longo) | N da cor (curto, longo)
_RLE = re.compile(rb"([^\0]+)|\0(?:(\0)|([\x01-\x3f])|([\x40-\x7f].)|([\x80-\xbf].)|([\xc0-\xff]..))", re.S)


def _decode(w: int, h: int, rle: bytes) -> np.ndarray:
    out, line = bytearray(), w
    for m in _RLE.finditer(rle):
        kind, v = m.lastindex, m.group(m.lastindex)
        if kind == 1:
            out += v
        elif kind == 2:                                   # completa (ou corta) a linha
            if len(out) < line:
                out += bytes(line - len(out))
            else:
                del out[line:]
            line += w
            if line > w * h:
                break
        elif kind == 3:
            out += bytes(v[0])
        elif kind == 4:
            out += bytes((v[0] & 0x3F) << 8 | v[1])
        elif kind == 5:
            out += v[1:] * (v[0] & 0x3F)
        else:
            out += v[2:] * ((v[0] & 0x3F) << 8 | v[1])
    del out[w * h:]
    return np.frombuffer(bytes(out).ljust(w * h, b"\0"), dtype=np.uint8).reshape(h, w)


def render(pic: Picture) -> np.ndarray | None:
    """Texto preto em fundo branco (o que o Tesseract lê melhor): só o miolo claro das letras."""
    x0, y0 = min(p[0] for p in pic.parts), min(p[1] for p in pic.parts)
    x1, y1 = max(p[0] + p[2] for p in pic.parts), max(p[1] + p[3] for p in pic.parts)
    if not (0 < x1 - x0 <= 4096 and 0 < y1 - y0 <= 2304):
        return None
    ink = np.zeros(256, dtype=np.float32)
    top = max((lum for lum, alpha in pic.palette.values() if alpha > 128), default=0)
    for c, (lum, alpha) in pic.palette.items():
        ink[c] = min(1.0, lum / max(top, 1)) * alpha / 255   # contorno preto e fundo transparente → 0
    page = np.zeros((y1 - y0 + 40, x1 - x0 + 40), dtype=np.float32)
    for x, y, w, h, rle in pic.parts:
        view = page[y - y0 + 20:y - y0 + 20 + h, x - x0 + 20:x - x0 + 20 + w]
        np.maximum(view, ink[_decode(w, h, rle)], out=view)
    return (255 * (1 - page)).astype(np.uint8)


_PICTURES, _TEXTS = Memo(2), Memo(30)       # as imagens ocupam dezenas de MB; os textos, quase nada


def pgs_pictures(info: MediaInfo, track: Track, ffmpeg: str = "ffmpeg") -> list[Picture]:
    return _PICTURES.get(track.path if track.external else info.path, track.stream,
                         lambda: _read_pictures(info, track, ffmpeg))


def _read_pictures(info: MediaInfo, track: Track, ffmpeg: str) -> list[Picture]:
    if not is_pgs(track):
        raise OcrError(tr("só sei ler legenda de imagem do tipo PGS (Blu-ray)"))
    if track.external:
        return read_sup(track.path.read_bytes())
    with tempfile.TemporaryDirectory(prefix="apposoflix-pgs-") as d:
        small = mkvindex.extract(info, track.stream, d)
        if small:
            return read_sup(small.read_bytes())
        dst = Path(d) / "faixa.sup"
        r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(info.path), "-map", f"0:{track.stream}",
                            "-c", "copy", "-f", "sup", str(dst)], capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise OcrError(r.stderr.strip()[-200:] or tr("não deu para ler a legenda de imagem"))
        return read_sup(dst.read_bytes())


# ---------------------------------------------------------------- texto

def tidy(text: str, english: bool = True) -> str:
    """Trocas típicas do OCR: "|" no lugar de "I", aspas, notas musicais lidas como letras."""
    lines = []
    for line in text.replace("\r", "").split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if not re.search(r"\w", line.replace("|", "I")):
            continue
        line = line.replace("|", "I").replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
        line = re.sub(r"^[—–_~]+\s*", "- ", line)
        if english:
            line = re.sub(r"\bl(?='(?:m|ll|ve|d)\b)", "I", line)
            line = re.sub(r"(?<![\w'])l(?![\w'])", "I", line)
            # o "i" inicial das letras sem serifa vira "I" no meio da frase ("What Is this?")
            line = re.sub(r"(?<=[a-z,] )(Is|If|In|It|Into|Its|Sir)\b", lambda m: m.group(1).lower(), line)
            line = re.sub(r"^\.\. ?(?=\w)", "...", line)
        else:                                       # o "e" e o "o" inclinados viram "€" e "O"
            line = re.sub(r"€(?= ?[^\W\d])", "e", line)
            line = re.sub(r"(?<=[A-Za-zÀ-ÿ])O(?=[a-zà-ÿ])", "o", line)
            line = re.sub(r"(?<=[a-zà-ÿ] )O(?= [a-zà-ÿ])", "o", line)
        lines.append(line)
    return "\n".join(lines)


def find_language(info: MediaInfo, track: Track) -> str:
    """Idioma de uma legenda de imagem que não diz qual é: lê umas falas com os dados de inglês (servem para qualquer
    língua de letras latinas, só perdem acentos) e olha as palavras. "" se não der para saber."""
    from .burned import language_of
    return language_of([c.text for c in ocr_track(info, track, limit=60)])


def ocr_track(info: MediaInfo, track: Track, progress=None, should_stop=lambda: False, limit: int = 0) -> list[Cue]:
    """Falas (tempo + texto) de uma legenda de imagem."""
    found = _TEXTS.get(track.path if track.external else info.path, (track.stream, track.language, limit),
                       lambda: _ocr_track(info, track, progress, should_stop, limit))
    return [replace(c) for c in found]          # quem chamou pode mexer nos tempos


def _ocr_track(info: MediaInfo, track: Track, progress, should_stop, limit: int) -> list[Cue]:
    pics = pgs_pictures(info, track)
    workers = 1 if limit or len(pics) < 40 else min(6, max(1, (os.cpu_count() or 4) // 2))
    readers = [Tesseract(track.language)]
    todo, done, lock = iter(enumerate(pics)), 0, threading.Lock()
    texts: list[str] = [""] * len(pics)
    failed = threading.Event()

    def read(tess, stop_at: int = 0):
        """Cada leitor pega a próxima imagem livre, até acabar."""
        nonlocal done
        hits = 0
        try:
            while not failed.is_set() and not should_stop() and not (stop_at and hits >= stop_at):
                with lock:
                    i, pic = next(todo, (None, None))
                if pic is None:
                    return
                page = render(pic)
                texts[i] = tidy(tess.read(page), track.language in ("eng", "und")) if page is not None else ""
                if texts[i] and texts[i] != texts[i - 1]:
                    hits += 1
                with lock:
                    done += 1
                    if progress and done % 10 == 0:
                        progress(done / len(pics))
        except BaseException:
            failed.set()                   # os outros leitores param
            raise
    try:
        if workers == 1:
            read(readers[0], limit)
        else:
            readers += [Tesseract(track.language) for _ in range(workers - 1)]
            with ThreadPoolExecutor(workers) as pool:
                for f in [pool.submit(read, t) for t in readers]:
                    f.result()
    finally:
        for t in readers:
            t.close()
    if should_stop():
        raise OcrError("cancelado")
    out: list[Cue] = []
    for pic, text in zip(pics, texts):
        if text:
            if out and out[-1].text == text and pic.start - out[-1].end < 0.1:
                out[-1].end = pic.end
            else:
                out.append(Cue(pic.start, pic.end, text))
    if not out:
        raise OcrError(tr("não reconheci texto nessa legenda de imagem"))
    return out
