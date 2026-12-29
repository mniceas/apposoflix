"""Acha e devolve o que o app mandou para a lixeira (padrão do freedesktop: files/ + info/*.trashinfo).

Lê a lixeira direto do disco porque o `gio trash --restore` precisa do gvfs, que não existe dentro do Flatpak."""
from __future__ import annotations

import os
import urllib.parse
from pathlib import Path

from .i18n import tr


def _top(path: Path) -> Path:
    """A raiz do disco onde o arquivo está (ou estaria: a pasta pode ter saído)."""
    p = path.parent
    while not p.exists() and p != p.parent:
        p = p.parent
    dev = p.stat().st_dev
    while p != p.parent and p.parent.stat().st_dev == dev:
        p = p.parent
    return p


def folders(path: Path) -> list[tuple[Path, Path]]:
    """(lixeira, de onde contam os caminhos relativos dela) em que este arquivo pode estar."""
    top, uid = _top(path), os.getuid()
    return [(Path.home() / ".local/share/Trash", Path("/")), (top / f".Trash-{uid}", top), (top / ".Trash" / str(uid), top)]


def mark(path: Path) -> dict:
    """Como reconhecer o arquivo depois: tamanho e data. Pasta: só o caminho."""
    st = path.stat()
    return {"folder": True} if path.is_dir() else {"size": st.st_size, "mtime": st.st_mtime_ns}


def same(path: Path, seen: dict) -> bool:
    """O arquivo ainda é aquele? exFAT e FAT arredondam a data (até 2 s, sempre em centésimos cheios)."""
    try:
        st = path.stat()
    except OSError:
        return False
    if seen.get("folder"):
        return path.is_dir()
    off = abs(st.st_mtime_ns - seen["mtime"])
    return st.st_size == seen["size"] and (off == 0 or off <= 2_000_000_000 and st.st_mtime_ns % 10_000_000 == 0)


def find(path: Path, seen: dict) -> Path | None:
    """Onde está, na lixeira, o que era `path`. O mais recente, se houver vários."""
    wanted = {str(path), str(path.parent.resolve() / path.name)}
    best: tuple[int, Path] | None = None
    for can, base in folders(path):
        try:
            notes = list((can / "info").glob("*.trashinfo"))
        except OSError:
            continue
        for note in notes:
            try:
                lines = note.read_text(encoding="utf-8", errors="replace").splitlines()
                when = note.stat().st_mtime_ns
            except OSError:
                continue
            raw = next((x[5:] for x in lines if x.startswith("Path=")), "")
            if not raw or str(base / urllib.parse.unquote(raw)) not in wanted:
                continue
            item = can / "files" / note.name.removesuffix(".trashinfo")
            if same(item, seen) and (best is None or when > best[0]):
                best = when, item
    return best[1] if best else None


def _forget(item: Path) -> None:
    (item.parent.parent / "info" / f"{item.name}.trashinfo").unlink(missing_ok=True)


def restore(item: Path, path: Path) -> None:
    """Devolve ao lugar. Nunca passa por cima de nada: numa pasta que já voltou a existir, entra só o que falta."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if item.is_dir() and path.is_dir():
        for child in list(item.iterdir()):
            if not (path / child.name).exists():
                os.rename(child, path / child.name)
        try:
            item.rmdir()
        except OSError:                       # sobrou algo que já existia lá: fica na lixeira
            return
    else:
        if path.exists():
            raise FileExistsError(17, tr("já existe um arquivo com esse nome"), str(path))
        os.rename(item, path)
    _forget(item)
