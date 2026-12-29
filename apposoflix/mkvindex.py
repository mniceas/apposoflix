"""Lê uma legenda de dentro do MKV pelo índice do arquivo (Cues), sem percorrer o vídeo: milissegundos em vez de ler 2 GB.

Quase todo MKV traz no índice a posição de cada fala (mkvmerge e ffmpeg gravam). Quando falta algo, ou o arquivo
foge do esperado, a resposta é None e quem chamou lê com o ffmpeg, do jeito demorado."""
from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .probe import MediaInfo

EXT = {"S_TEXT/UTF8": ".srt", "S_TEXT/ASS": ".ass", "S_TEXT/SSA": ".ass", "S_HDMV/PGS": ".sup"}
HEAD = 1 << 20
MAX_INDEX = 64 << 20          # um índice maior que isso é arquivo estragado


class _Odd(ValueError):
    """Arquivo fora do esperado: fica para o ffmpeg."""


def _vint(b: bytes, p: int, marker: bool = False) -> tuple[int, int]:
    """(valor, posição seguinte) de um número do EBML; marker mantém o bit de tamanho (identificadores)."""
    if p >= len(b) or not b[p]:
        raise _Odd("número inválido")
    size = 9 - b[p].bit_length()
    if p + size > len(b):
        raise _Odd("fim inesperado")
    value = int.from_bytes(b[p:p + size], "big")
    return (value if marker else value & ((1 << 7 * size) - 1)), p + size


def _items(b: bytes, p: int = 0, end: int | None = None):
    """(identificador, conteúdo) de cada elemento."""
    end = len(b) if end is None else end
    while p < end:
        i, p = _vint(b, p, True)
        n, p = _vint(b, p)
        if p + n > end:
            raise _Odd("elemento cortado")
        yield i, b[p:p + n]
        p += n


def _int(b: bytes) -> int:
    return int.from_bytes(b, "big")


@dataclass
class _Sub:
    codec: str
    private: bytes = b""
    zipped: bool = False
    prefix: bytes = b""           # bytes iguais em todo bloco, guardados uma vez só
    where: list = field(default_factory=list)          # (posição do grupo, posição dentro dele)


@dataclass
class _Index:
    start: int                    # onde começa o conteúdo do arquivo
    scale: float                  # segundos por unidade de tempo
    keys: list = field(default_factory=list)         # (segundos, posição do grupo) dos quadros-chave da imagem
    subs: dict[int, _Sub] = field(default_factory=dict)        # faixa do ffprobe → legenda


def _sub(d: dict[int, bytes]) -> _Sub:
    s = _Sub(d.get(0x86, b"").rstrip(b"\0").decode("ascii", "replace"), d.get(0x63A2, b""))
    for i, enc in _items(d.get(0x6D80, b"")):
        e = dict(_items(enc))
        c = dict(_items(e.get(0x5034, b"")))
        if i != 0x6240 or _int(e.get(0x5033, b"")) or _int(e.get(0x5032, b"\1")) != 1 or s.zipped or s.prefix:
            raise _Odd("legenda cifrada ou guardada de um jeito raro")
        algo = _int(c.get(0x4254, b""))
        if algo == 0:
            s.zipped = True
        elif algo == 3:
            s.prefix = c.get(0x4255, b"")
        else:
            raise _Odd("compressão desconhecida")
    return s


def _open(fd: int) -> _Index:
    head = os.pread(fd, HEAD, 0)
    i, p = _vint(head, 0, True)
    n, p = _vint(head, p)
    if i != 0x1A45DFA3:
        raise _Odd("não é MKV")
    i, p = _vint(head, p + n, True)
    _, p = _vint(head, p)
    if i != 0x18538067:
        raise _Odd("sem segmento")
    out, cues, numbers, picture = _Index(p, 0.001), None, {}, None

    def element(at: int) -> tuple[int, bytes]:
        b = os.pread(fd, 16, at)
        i, q = _vint(b, 0, True)
        n, q = _vint(b, q)
        if n > MAX_INDEX:
            raise _Odd("índice grande demais")
        return i, os.pread(fd, n, at + q)
    while True:
        i, q = _vint(head, p, True)
        n, q = _vint(head, q)
        if i == 0x1F43B675:                                     # começaram os vídeos
            break
        if i in (0x114D9B74, 0x1549A966, 0x1654AE6B, 0x1C53BB6B):
            body = element(p)[1]
            if i == 0x114D9B74:
                for _, seek in _items(body):
                    d = dict(_items(seek)) if _ == 0x4DBB else {}
                    if _int(d.get(0x53AB, b"")) == 0x1C53BB6B:
                        cues = out.start + _int(d[0x53AC])
            elif i == 0x1549A966:
                out.scale = _int(dict(_items(body)).get(0x2AD7B1, b"\x0f\x42\x40")) / 1e9
            elif i == 0x1654AE6B:
                for k, entry in enumerate(x for j, x in _items(body) if j == 0xAE):
                    d = dict(_items(entry))
                    if _int(d.get(0x83, b"")) == 1 and picture is None:
                        picture = _int(d.get(0xD7, b""))
                    if _int(d.get(0x83, b"")) == 17:
                        try:
                            out.subs[k] = _sub(d)
                            numbers[_int(d[0xD7])] = out.subs[k]
                        except _Odd:
                            pass                                # só esta faixa fica para o ffmpeg
            else:
                cues = p
        p = q + n
        if p >= len(head) - 16:                                 # fontes e capas grandes antes do vídeo
            break
    if cues is None:
        raise _Odd("sem índice")
    i, body = element(cues)
    if i != 0x1C53BB6B:
        raise _Odd("índice fora do lugar")
    for i, point in _items(body):
        if i != 0xBB:
            continue
        at = 0
        for j, position in _items(point):
            if j == 0xB3:
                at = _int(position)
            if j == 0xB7:
                d = dict(_items(position))
                if picture is not None and _int(d.get(0xF7, b"")) == picture:
                    out.keys.append((at * out.scale, _int(d[0xF1])))
                s = numbers.get(_int(d.get(0xF7, b"")))
                if s is not None:
                    s.where.append((_int(d[0xF1]), _int(d[0xF0]) if 0xF0 in d else None))
    return out


def _index(path: Path) -> _Index | None:
    """O índice deste arquivo, ou None. A posição das falas é a do arquivo como ele está agora: não guarda."""
    if path.suffix.lower() not in (".mkv", ".mka", ".mks"):
        return None
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        return _open(fd)
    except (_Odd, KeyError, OSError):
        return None
    finally:
        os.close(fd)


def weight_curve(path: Path) -> list[tuple[float, int]]:
    """[(segundos, bytes do arquivo até ali)] nos quadros-chave: onde o vídeo pesa mais. Vazio = não dá para saber."""
    index = _index(path)
    out: list[tuple[float, int]] = []
    for at, where in sorted(index.keys) if index else ():
        if not out or (at > out[-1][0] and where > out[-1][1]):       # vários quadros no mesmo grupo: vale o primeiro
            out.append((at, where))
    return out


def _checked(info: MediaInfo, stream: int) -> tuple[_Index, _Sub] | None:
    index = _index(info.path)
    sub = index.subs.get(stream) if index else None
    known = next((s for s in info.streams if s.index == stream), None)
    if sub is None or not sub.where or any(r is None for _, r in sub.where) or known is None or known.kind != "subtitle":
        return None
    if known.count and known.count != len(sub.where):           # o índice não tem todas
        return None
    return index, sub


def lines(info: MediaInfo, stream: int) -> int:
    """Quantas falas tem a legenda, pelo índice (0 = não dá para saber)."""
    found = _checked(info, stream)
    return len(found[1].where) if found else 0


def _blocks(fd: int, index: _Index, sub: _Sub) -> list[tuple[float, float | None, bytes]]:
    """(início, duração, conteúdo) de cada fala."""
    groups: dict[int, tuple[int, int]] = {}                      # grupo → (onde começa o conteúdo, tempo)
    out = []
    for cluster, inside in sub.where:
        if cluster not in groups:
            b = os.pread(fd, 256, index.start + cluster)
            i, p = _vint(b, 0, True)
            _, p = _vint(b, p)
            if i != 0x1F43B675:
                raise _Odd("posição errada")
            data = p
            while True:
                i, q = _vint(b, p, True)
                n, q = _vint(b, q)
                if i == 0xE7:
                    groups[cluster] = (index.start + cluster + data, _int(b[q:q + n]))
                    break
                p = q + n
        base, when = groups[cluster]
        b = os.pread(fd, 4096, base + inside)
        i, p = _vint(b, 0, True)
        n, p = _vint(b, p)
        if n > MAX_INDEX:
            raise _Odd("bloco grande demais")
        body = b[p:p + n] if p + n <= len(b) else os.pread(fd, n, base + inside + p)
        length = None
        if i == 0xA0:
            d = dict(_items(body))
            body = d[0xA1]
            length = _int(d[0x9B]) * index.scale if 0x9B in d else None
        elif i != 0xA3:
            raise _Odd("posição errada")
        _, p = _vint(body, 0)
        delta, flags = struct.unpack(">hB", body[p:p + 3])
        if flags & 6:
            raise _Odd("várias falas num bloco")
        raw = body[p + 3:]
        out.append(((when + delta) * index.scale, length, zlib.decompress(raw) if sub.zipped else sub.prefix + raw))
    return out


def _clock(t: float, sep: str, digits: int) -> str:
    unit = 10 ** digits
    n = max(0, round(t * unit))
    s, rest = divmod(n, unit)
    return f"{s // 3600:0{2 if digits == 3 else 1}d}:{s % 3600 // 60:02d}:{s % 60:02d}{sep}{rest:0{digits}d}"


def _srt(blocks) -> bytes:
    out = []
    for k, (start, length, raw) in enumerate(sorted(blocks, key=lambda x: x[0]), 1):
        text = "\n".join(line for line in raw.decode("utf-8", "replace").rstrip("\0").replace("\r", "").split("\n") if line.strip())
        out.append(f"{k}\n{_clock(start, ',', 3)} --> {_clock(start + length, ',', 3)}\n{text}\n")
    return "\n".join(out).encode()


def _ass(private: bytes, blocks) -> bytes:
    found = []
    for start, length, raw in blocks:
        order, layer, rest = raw.decode("utf-8", "replace").rstrip("\0").split(",", 2)
        line = f"Dialogue: {layer or 0},{_clock(start, '.', 2)},{_clock(start + length, '.', 2)},{rest}"
        found.append((int(order), line.replace("\r", "").replace("\n", "\\N")))
    head = private.decode("utf-8", "replace").rstrip("\0").replace("\r", "").rstrip("\n")
    if "[Events]" not in head:
        head += "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    return (head + "\n" + "\n".join(line for _, line in sorted(found)) + "\n").encode()


def _sup(blocks) -> bytes:
    out = []
    for start, _, raw in blocks:
        p, when = 0, struct.pack(">II", round(max(0.0, start) * 90000) & 0xFFFFFFFF, 0)
        while p + 3 <= len(raw):
            n = 3 + int.from_bytes(raw[p + 1:p + 3], "big")
            out.append(b"PG" + when + raw[p:p + n])
            p += n
    return b"".join(out)


def extract(info: MediaInfo, stream: int, folder: str | Path) -> Path | None:
    """A legenda num arquivo pequeno dentro de folder (.srt, .ass ou .sup), com os tempos como o ffmpeg daria."""
    found = _checked(info, stream)
    if not found or found[1].codec not in EXT:
        return None
    index, sub = found
    ext = EXT[sub.codec]
    try:
        fd = os.open(info.path, os.O_RDONLY)
        try:
            blocks = [(t - info.start, length, raw) for t, length, raw in _blocks(fd, index, sub)]
        finally:
            os.close(fd)
        if ext != ".sup" and any(length is None for _, length, _ in blocks):
            return None
        data = _srt(blocks) if ext == ".srt" else _ass(sub.private, blocks) if ext == ".ass" else _sup(blocks)
    except (_Odd, KeyError, ValueError, OSError, zlib.error, struct.error):
        return None
    out = Path(folder) / f"indice-{stream}{ext}"
    out.write_bytes(data)
    return out


def source(info: MediaInfo, stream: int, folder: str | Path) -> tuple[Path, int]:
    """(arquivo, faixa) para o ffmpeg ler esta legenda: o arquivo pequeno, ou o próprio vídeo quando não dá."""
    small = extract(info, stream, folder)
    return (small, 0) if small else (info.path, stream)
