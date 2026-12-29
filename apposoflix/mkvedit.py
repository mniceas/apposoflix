"""Muda idioma, nome e marcações das faixas (e o título) dentro do próprio MKV, sem copiar o vídeo.

Só o cabeçalho é reescrito, e só se couber no lugar do antigo: os quadros do vídeo não saem do lugar. Antes de gravar, os bytes
originais vão para um arquivo de recuperação; depois o vídeo é relido e, se algo não bate, tudo volta como era. Quando o
arquivo foge do esperado ou falta espaço, a resposta é Unfit e quem chamou copia as faixas do jeito normal."""
from __future__ import annotations

import base64
import fcntl
import json
import os
import uuid
import zlib
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr
from .mkvindex import _int, _items, _Odd, _vint
from .probe import MediaInfo, probe

SEEK, INFO, TRACKS, CLUSTER, VOID, CRC = 0x114D9B74, 0x1549A966, 0x1654AE6B, 0x1F43B675, 0xEC, 0xBF
NAME, LANGUAGE, BCP47, TITLE = 0x536E, 0x22B59C, 0x22B59D, 0x7BA9
FLAGS = {"default": 0x88, "forced": 0x55AA, "sdh": 0x55AB}
KINDS = {1: "video", 2: "audio", 17: "subtitle"}
MAX_HEAD = 32 << 20           # com anexos grandes antes do vídeo, não vale a pena


class Unfit(ValueError):
    """Não dá para alterar no lugar (sem espaço ou arquivo diferente do esperado): copie as faixas."""


@dataclass
class Patch:
    path: Path
    at: int                   # onde começa o trecho reescrito
    old: bytes
    new: bytes
    size: int                 # do arquivo, na hora em que foi lido
    mtime: int


def _size(n: int, width: int = 0) -> bytes:
    width = max(width, next(w for w in range(1, 9) if n < (1 << 7 * w) - 1))
    return ((1 << 7 * width) | n).to_bytes(width, "big")


def _element(i: int, body: bytes, width: int = 0) -> bytes:
    return i.to_bytes((i.bit_length() + 7) // 8, "big") + _size(len(body), width) + body


def _body(children: list[tuple[int, bytes]], crc: bool) -> bytes:
    body = b"".join(_element(c, b) for c, b in children)
    if crc:                                             # tinha soma de conferência: continua tendo, já com a nova
        body = _element(CRC, zlib.crc32(body).to_bytes(4, "little")) + body
    return body


def _master(i: int, children: list[tuple[int, bytes]], crc: bool) -> bytes:
    return _element(i, _body(children, crc))


def _void(n: int) -> bytes:
    """n bytes de espaço vazio (n = 0 ou ≥ 2)."""
    if not n:
        return b""
    return b"\xec" + (_size(n - 2, 1) + bytes(n - 2) if n - 2 < 127 else _size(n - 9, 8) + bytes(n - 9))


def _children(body: bytes) -> tuple[list[tuple[int, bytes]], bool]:
    found = list(_items(body))
    return [(i, b) for i, b in found if i not in (CRC, VOID)], any(i == CRC for i, _ in found)


def _put(children: list, i: int, value: bytes | None) -> list:
    """Troca o elemento (ou põe no fim); None tira."""
    out, done = [], value is None
    for c, b in children:
        if c != i:
            out.append((c, b))
        elif not done:
            out.append((i, value))
            done = True
    return out if done else out + [(i, value)]


def _new_tracks(body: bytes, info: MediaInfo, changes: dict[int, dict]) -> bytes:
    children, crc = _children(body)
    entries = [n for n, (i, _) in enumerate(children) if i == 0xAE]
    kinds = [KINDS.get(_int(dict(_items(children[n][1])).get(0x83, b"")), "?") for n in entries]
    streams = [s for s in info.streams if s.kind != "attachment" and not s.attached_pic]
    # a faixa N do ffprobe tem de ser a N do arquivo; se ele pulou alguma, não dá para saber qual é qual
    if [s.kind for s in streams] != kinds or [s.index for s in streams] != list(range(len(kinds))):
        raise Unfit("as faixas do arquivo não batem com as lidas")
    for index, change in changes.items():
        at = entries[index]
        entry, had_crc = _children(children[at][1])
        for what, value in change.items():
            if what == "title":
                entry = _put(entry, NAME, value.encode() or None)
            elif what == "language":
                entry = _put(_put(entry, BCP47, None), LANGUAGE, value.encode("ascii"))
            else:
                entry = _put(entry, FLAGS[what], bytes([bool(value)]))
        children[at] = (0xAE, _body(entry, had_crc))
    return _master(TRACKS, children, crc)


def _new_info(body: bytes, title: str) -> bytes:
    children, crc = _children(body)
    return _master(INFO, _put(children, TITLE, title.encode() or None), crc)


def _new_seek(body: bytes, start: int, moved: dict[int, int]) -> bytes:
    """O índice das partes do arquivo, com as posições novas. O tamanho não depende das posições (4 bytes ou mais)."""
    children, crc = _children(body)
    out = []
    for i, b in children:
        if i == 0x4DBB:
            d = dict(_items(b))
            where, at = d.get(0x53AB, b""), d.get(0x53AC, b"")
            if _int(where) == SEEK:
                raise Unfit("o arquivo tem um segundo índice")
            pos = moved.get(start + _int(at), start + _int(at)) - start
            b = _element(0x53AB, where) + _element(0x53AC, pos.to_bytes(max(len(at), 4), "big"))
        out.append((i, b))
    return _master(SEEK, out, crc)


def _layout(items: list, end: int, begin: int, pack: bool) -> dict[int, int] | None:
    """Onde cada parte fica (posição antiga → nova) sem passar de end; None se não couber. Sem pack, cada uma só anda o necessário."""
    at, where = begin, {}
    for old, size in items:
        if not pack and (old == at or old >= at + 2):
            at = old
        where[old] = at
        at += size
    return where if at == end or at + 2 <= end else None


def prepare(info: MediaInfo, changes: dict[int, dict], title: str | None = None) -> Patch:
    """Monta o cabeçalho novo sem gravar nada. changes: faixa → {"title", "language", "default", "forced", "sdh"}; title: do arquivo."""
    try:
        with open(info.path, "rb") as f:
            st = os.fstat(f.fileno())
            head = f.read(1 << 16)
            i, p = _vint(head, 0, True)
            n, p = _vint(head, p)
            i2, p = _vint(head, p + n, True)
            if i != 0x1A45DFA3 or i2 != 0x18538067:
                raise Unfit("não é MKV")
            _, start = _vint(head, p)
            parts, at = [], start                       # (posição, identificador, tamanho total, onde começa o conteúdo)
            while True:
                f.seek(at)
                b = f.read(16)
                i, q = _vint(b, 0, True)
                if i == CLUSTER:
                    break
                n, q = _vint(b, q)
                if at + q + n - start > MAX_HEAD or at + q + n > st.st_size:
                    raise Unfit("cabeçalho grande demais")
                parts.append((at, i, q + n, q))
                at += q + n
            end = at
            f.seek(start)
            old = f.read(end - start)
    except (_Odd, OSError) as e:
        raise Unfit(str(e)) from e
    ids = [i for _, i, _, _ in parts]
    if ids.count(TRACKS) != 1 or ids.count(INFO) != 1 or ids.count(SEEK) > 1:
        raise Unfit("partes fora do lugar comum")
    try:
        blobs = {}
        for pos, i, size, q in parts:
            whole = old[pos - start:pos - start + size]
            if i == TRACKS and changes:
                whole = _new_tracks(whole[q:], info, changes)
            elif i == INFO and title is not None:
                whole = _new_info(whole[q:], title)
            elif i == SEEK:
                whole = _new_seek(whole[q:], start, {})
            if i != VOID:
                blobs[pos] = (i, whole)
        items = [(pos, len(b)) for pos, (_, b) in blobs.items()]
        where = _layout(items, end, start, False) or _layout(items, end, start, True)
        if where is None:
            raise Unfit("falta espaço no cabeçalho")
        new = bytearray()
        for pos, (i, whole) in blobs.items():
            if i == SEEK:
                source = next(x for x in parts if x[0] == pos)
                whole = _new_seek(old[pos - start + source[3]:pos - start + source[2]], start, where)
            new += _void(where[pos] - start - len(new)) + whole
        new += _void(end - start - len(new))
    except (_Odd, KeyError, UnicodeEncodeError) as e:
        raise Unfit(str(e)) from e
    if len(new) != len(old):
        raise Unfit("a conta do espaço não fechou")
    # só o trecho que muda de verdade vai para o disco
    import numpy as np
    differ = np.flatnonzero(np.frombuffer(old, np.uint8) != np.frombuffer(bytes(new), np.uint8))
    a, z = (int(differ[0]), int(differ[-1]) + 1) if len(differ) else (0, 0)
    return Patch(info.path, start + a, old[a:z], bytes(new[a:z]), st.st_size, st.st_mtime_ns)


def _write(path: Path, at: int, data: bytes) -> None:
    fd = os.open(path, os.O_RDWR)
    try:
        done = 0
        while done < len(data):
            done += os.pwrite(fd, data[done:], at + done)
        os.fsync(fd)
    finally:
        os.close(fd)


def _same(before: MediaInfo, after: MediaInfo, changes: dict[int, dict], title: str | None) -> bool:
    """O arquivo relido tem o que se pediu, e só isso mudou?"""
    if len(before.streams) != len(after.streams) or before.size != after.size or abs(before.duration - after.duration) > 0.01:
        return False
    if after.title != (before.title if title is None else title):
        return False
    for a, b in zip(before.streams, after.streams):
        want = changes.get(a.index, {})
        for what in ("index", "kind", "codec", "channels", "width", "height", "language", "title", "default", "forced", "sdh"):
            if getattr(b, what) != want.get(what, getattr(a, what)):
                return False
    return True


def apply(info: MediaInfo, patch: Patch, changes: dict[int, dict], title: str | None, folder: Path) -> None:
    """Grava, relê e confere; se algo não bate, devolve os bytes de antes e levanta Unfit. folder: dos arquivos de recuperação."""
    if not patch.new:
        return
    st = patch.path.stat()
    if (st.st_size, st.st_mtime_ns) != (patch.size, patch.mtime):
        raise Unfit("o arquivo mudou enquanto era lido")
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / f"{uuid.uuid4().hex}.json"
    with open(note, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)                   # enquanto está presa, outra janela do app não tenta recuperar
        json.dump({"path": str(patch.path), "at": patch.at, "size": patch.size,
                   "old": base64.b64encode(patch.old).decode(), "new": base64.b64encode(patch.new).decode()}, f)
        f.flush()
        os.fsync(f.fileno())
        try:
            _write(patch.path, patch.at, patch.new)
            after = probe(patch.path)
            if not _same(info, after, changes, title):
                raise Unfit(tr("o arquivo relido não ficou como o esperado; voltou ao que era"))
        except BaseException:
            _write(patch.path, patch.at, patch.old)     # se nem isso der, a recuperação fica guardada para a próxima abertura
            note.unlink(missing_ok=True)
            raise
        note.unlink(missing_ok=True)
    info.streams, info.title = after.streams, after.title       # processar de novo parte do que está no arquivo agora


def put_back(path: Path, at: int, old: bytes, new: bytes, folder: Path) -> None:
    """Desfazer: troca `new` (o que está lá) por `old`, com a mesma proteção contra queda de luz (recover volta para `new`)."""
    if not old:
        return
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / f"{uuid.uuid4().hex}.json"
    with open(note, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        json.dump({"path": str(path), "at": at, "size": path.stat().st_size,
                   "old": base64.b64encode(new).decode(), "new": base64.b64encode(old).decode()}, f)
        f.flush()
        os.fsync(f.fileno())
        try:
            _write(path, at, old)
        except BaseException:
            _write(path, at, new)
            note.unlink(missing_ok=True)
            raise
        note.unlink(missing_ok=True)


def recover(folder: Path) -> list[Path]:
    """Ao abrir o app: a luz caiu (ou o app morreu) no meio de uma gravação? Devolve o cabeçalho original. Quais foram."""
    out = []
    for note in folder.glob("*.json") if folder.is_dir() else ():
        try:
            with open(note) as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                d = json.load(f)
        except BlockingIOError:
            continue                                    # outra janela está gravando agora
        except OSError:
            continue
        except ValueError:
            note.unlink(missing_ok=True)                # nem o arquivo de recuperação ficou pronto: o vídeo não foi tocado
            continue
        try:
            path, old, new = Path(d["path"]), base64.b64decode(d["old"]), base64.b64decode(d["new"])
        except (ValueError, KeyError):
            note.unlink(missing_ok=True)
            continue
        if not path.exists():
            continue                                    # disco desligado: tenta na próxima vez
        try:
            if path.stat().st_size == d["size"]:
                with open(path, "rb") as f:
                    f.seek(d["at"])
                    now = f.read(len(old))
                # byte a byte, ou é o antigo ou é o novo: é mesmo a nossa gravação pela metade, e não outro arquivo
                if now != old and all(c in (a, b) for a, b, c in zip(old, new, now)):
                    _write(path, d["at"], old)
                    out.append(path)
            note.unlink(missing_ok=True)
        except OSError:
            continue
    return out
