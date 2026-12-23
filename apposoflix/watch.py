"""Pasta vigiada: quais vídeos novos chegaram inteiros. Só lê nomes, tamanhos e datas; quem abre é a pessoa.

"Chegou" = o arquivo está igual em duas olhadas seguidas, sem sinal de download em andamento. O que já estava na pasta
quando a vigia foi ligada não conta. O que já foi visto fica guardado como resumo (hash), sem os nomes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from .match import SKIP_DIRS, TEMP_MARK
from .naming import VIDEO_EXTS

EVERY = 30                 # segundos entre uma olhada e outra
CALM = 20                  # segundos sem ninguém escrever no arquivo
DEEP = 4                   # subpastas: "Downloads/Série/Season 01/Subs"
# o navegador ou o programa de torrent põe isto depois do nome enquanto baixa ("Filme.mkv.part")
_PARTIAL = (".part", ".crdownload", ".!qb", ".!ut", ".aria2", ".download", ".partial", ".opdownload")
_SAMPLE = re.compile(r"(?:^|[ ._-])(?:sample|amostra|trailer)(?:$|[ ._-])", re.I)


def _mark(path: Path) -> str:
    return hashlib.blake2b(str(path).encode("utf-8", "surrogateescape"), digest_size=8).hexdigest()


def _videos(root: Path) -> dict[Path, tuple]:
    """Vídeo → (tamanho, data, inteiro?). OSError se a pasta não abre (disco desligado)."""
    out: dict[Path, tuple] = {}
    todo = [(root, 0)]
    while todo:
        folder, depth = todo.pop()
        try:
            with os.scandir(folder) as it:
                entries = [e for e in it if not e.name.startswith(".")]
        except OSError:
            if folder == root:
                raise
            continue                                        # subpasta sem permissão: só ela fica de fora
        names = {e.name.lower() for e in entries}
        for e in entries:
            low = e.name.lower()
            try:
                if e.is_dir(follow_symlinks=False):
                    if depth < DEEP and low not in SKIP_DIRS and "apposoflix" not in low:
                        todo.append((folder / e.name, depth + 1))
                    continue
                stem, ext = os.path.splitext(e.name)
                if ext.lower() not in VIDEO_EXTS or TEMP_MARK in e.name or " [ApposoFlix]" in stem or _SAMPLE.search(stem) \
                        or not e.is_file():
                    continue
                st = e.stat()
            except OSError:
                continue
            # torrent: o arquivo já nasce do tamanho final, mas com buracos onde falta baixar
            whole = st.st_size > 0 and st.st_blocks * 512 >= st.st_size * 0.98 and not any(low + x in names for x in _PARTIAL)
            out[folder / e.name] = (st.st_size, st.st_mtime_ns, whole)
    return out


class Watch:
    """O estado da vigia de uma pasta, guardado em `store` para lembrar entre uma abertura e outra do app."""

    def __init__(self, folder: Path, store: Path):
        self.folder, self.store = folder, store
        self.last: dict[Path, tuple] = {}
        self.seen: set[str] | None = None       # None = primeira vez: o que está lá não é novidade
        try:
            data = json.loads(store.read_text(encoding="utf-8"))
            if data.get("pasta") == _mark(folder):
                self.seen = set(data["vistos"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def look(self, now: float | None = None) -> list[Path]:
        """Os vídeos que acabaram de chegar, em ordem. Lista vazia se a pasta não está disponível agora."""
        now = time.time() if now is None else now
        try:
            found = _videos(self.folder)
        except OSError:
            return []
        ready = {p for p, (_, when, whole) in found.items() if whole and now - when / 1e9 >= CALM}
        if self.seen is None:
            self.seen = {_mark(p) for p in ready}          # os que ainda estão baixando avisam quando terminarem
            self._save()
            self.last = found
            return []
        new = sorted(p for p in ready if _mark(p) not in self.seen and self.last.get(p) == found[p])
        self.last = found
        marks = {_mark(p) for p in found}
        after = (self.seen & marks) | {_mark(p) for p in new}
        if after != self.seen:
            self.seen = after
            self._save()
        return new

    def _save(self):
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.store.with_suffix(".tmp")
            tmp.write_text(json.dumps({"pasta": _mark(self.folder), "vistos": sorted(self.seen)}), encoding="utf-8")
            os.replace(tmp, self.store)
        except OSError:
            pass                                            # na próxima abertura, avisa de novo: melhor que não avisar
