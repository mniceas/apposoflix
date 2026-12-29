"""Histórico do que o app mudou no disco, um arquivo por vídeo processado, e desfazer.

Cada mudança é anotada na hora em que acontece. Desfazer anda de trás para a frente e só começa se der para ir até o fim:
o arquivo novo vai para a lixeira (nunca é apagado), o original volta dela, as etiquetas antigas voltam ao próprio arquivo."""
from __future__ import annotations

import base64
import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path

from .i18n import tr
from . import mkvedit, runner, trashcan
from .logbook import log

MOST = 500                # vídeos guardados; os mais antigos saem


class Blocked(RuntimeError):
    """Não dá para desfazer; o texto diz por quê."""


def store_path(settings) -> Path:
    return Path(settings.fileName()).parent / "historico"


class Batch:
    """Os vídeos de um clique em Processar. As pastas e os .nfo criados valem para todos: sai quem for desfeito por último."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.id = datetime.now().isoformat(timespec="milliseconds")
        self.dirs: list[str] = []
        self.nfo: list[tuple[str, str]] = []

    def journal(self, source: Path) -> "Journal":
        return Journal(self, source)


class Journal:
    """As mudanças de um vídeo. Falha ao anotar não estraga o processamento: só fica sem desfazer."""

    def __init__(self, batch: Batch, source: Path):
        self.batch = batch
        self.id = f"{time.time_ns()}-{uuid.uuid4().hex[:6]}"
        self.data = {"id": self.id, "batch": batch.id, "source": str(source), "output": "", "steps": [], "dirs": [], "nfo": [], "undone": ""}

    def making(self, folder: Path) -> None:
        """Antes de criar a pasta de saída: quais ainda não existem."""
        while not folder.exists():
            if str(folder) not in self.batch.dirs:
                self.batch.dirs.append(str(folder))
            folder = folder.parent

    def add(self, kind: str, path: Path, **more) -> None:
        self.data["steps"].append({"kind": kind, "path": str(path), **more})
        self._save()

    def created(self, path: Path, replaced: bool = False) -> None:
        self.data["output"] = str(path)
        self.add("created", path, replaced=replaced, **trashcan.mark(path))

    def trashed(self, path: Path, seen: dict, role: str) -> None:
        item = trashcan.find(path, seen)
        self.add("trashed", path, role=role, item=str(item or ""), **seen)

    def tagged(self, src: Path, output: Path, patch, mtime: int) -> None:
        self.data["output"] = str(output)
        self.add("tags", output, src=str(src), at=patch.at, size=patch.size, mtime=mtime,
                 old=base64.b64encode(patch.old).decode(), new=base64.b64encode(patch.new).decode())

    def wrote_nfo(self, files: list[tuple[Path, str]]) -> None:
        self.batch.nfo += [(str(p), text) for p, text in files]

    def close(self) -> None:
        """Terminou: guarda as pastas e os .nfo do lote que valem para este vídeo."""
        if not self.data["steps"]:
            return
        above = {str(p) for p in Path(self.data["output"]).parents}
        self.data["dirs"] = [d for d in self.batch.dirs if d in above]
        self.data["nfo"] = [[p, text] for p, text in self.batch.nfo if str(Path(p).parent) in above]
        self._save()

    def _save(self) -> None:
        try:
            _write(self.batch.folder, self.data)
        except OSError as e:
            log.warning("histórico: não deu para anotar (%s)", type(e).__name__)


def _write(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{data['id']}.json"
    tmp = final.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, final)


def load(folder: Path) -> list[dict]:
    """Do mais novo para o mais antigo. Apaga o que passa do limite."""
    files = sorted(folder.glob("*.json"), key=lambda p: p.name, reverse=True) if folder.is_dir() else []
    for old in files[MOST:]:
        old.unlink(missing_ok=True)
    out = []
    for p in files[:MOST]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and all(k in d for k in ("id", "batch", "source", "output", "steps", "dirs", "nfo", "undone")):
                out.append(d)
        except (OSError, ValueError):
            continue
    return out


def forget(folder: Path) -> None:
    for p in folder.glob("*.json") if folder.is_dir() else ():
        p.unlink(missing_ok=True)


# ------------------------------------------------------------------ desfazer

def _item(step: dict) -> Path | None:
    """O arquivo na lixeira: onde ficou anotado ou, se mudou de lugar, procurando."""
    if step.get("item") and trashcan.same(Path(step["item"]), step):
        return Path(step["item"])
    try:
        return trashcan.find(Path(step["path"]), step)
    except OSError:
        return None


def _tags_intact(step: dict) -> bool:
    path, new = Path(step["path"]), base64.b64decode(step["new"])
    try:
        with open(path, "rb") as f:
            f.seek(step["at"])
            return path.stat().st_size == step["size"] and f.read(len(new)) == new
    except OSError:
        return False


def _todo(entry: dict) -> list[dict]:
    return [s for s in entry["steps"] if not s.get("done")]


def check(entry: dict) -> tuple[list[str], list[str]]:
    """(o que desfazer vai fazer, o que não volta). Blocked se não dá: nada é tocado."""
    if entry["undone"]:
        raise Blocked(tr("já foi desfeito"))
    will, lost = [], []
    steps = _todo(entry)
    created = {s["path"] for s in steps if s["kind"] == "created" and Path(s["path"]).exists()}
    back = [s for s in steps if s["kind"] == "trashed" and s["role"] == "original"]
    for s in reversed(steps):
        path = Path(s["path"])
        if s["kind"] == "created":
            if not path.exists():
                if not back:
                    raise Blocked(tr("o arquivo novo não está mais lá (ou o disco não está ligado): não há o que desfazer"))
                continue
            if not trashcan.same(path, s):
                raise Blocked(tr("o arquivo novo mudou depois disto; se foi o ApposoFlix, desfaça primeiro a mudança mais recente"))
            if not back and not Path(entry["source"]).exists():
                raise Blocked(tr("o vídeo original não existe mais: sem o arquivo novo, você ficaria sem o vídeo"))
            will.append(tr("“{0}” (o arquivo novo) vai para a lixeira", path.name))
            if s.get("replaced"):
                lost.append(tr("o arquivo que tinha esse mesmo nome antes foi substituído e não volta"))
        elif s["kind"] == "tags":
            src = Path(s["src"])
            if not _tags_intact(s):
                raise Blocked(tr("o arquivo mudou depois disto, ou não está mais lá; se foi o ApposoFlix, desfaça primeiro a mudança mais recente"))
            if src != path and src.exists():
                raise Blocked(tr("já existe outro arquivo com o nome antigo (“{0}”)", src.name))
            will.append(tr("as etiquetas antigas voltam ao próprio arquivo") + (tr(", com o nome “{0}”", src.name) if src != path else ""))
        elif s["kind"] == "trashed":
            what = {"original": tr("o original “{0}”", path.name), "subtitle": tr("a legenda “{0}”", path.name), "folder": tr("a pasta “{0}”", path.name)}[s["role"]]
            found = _item(s) is not None
            free = str(path) in created or not path.exists() or s["role"] == "folder"
            if found and free:
                will.append(tr("{0} volta da lixeira", what) + (tr(" para “{0}”", path.parent.name) if s["role"] == "original" else ""))
            elif s["role"] == "original":
                raise Blocked(tr("o vídeo original não está mais na lixeira (ou o disco não está ligado)") if not found else
                              tr("já existe outro arquivo no lugar do original (“{0}”)", path.name))
            else:
                lost.append(f"{what} " + (tr("não está mais na lixeira") if not found else tr("fica na lixeira: já existe outra no lugar")))
    if not will:
        raise Blocked(tr("não há o que desfazer"))
    return will, lost


def undo(folder: Path, entry: dict, recovery: Path) -> None:
    """Desfaz um vídeo. Se parar no meio (disco cheio, sem permissão), o que já voltou fica anotado e dá para continuar."""
    check(entry)
    for s in reversed(entry["steps"]):
        if s.get("done"):
            continue
        path = Path(s["path"])
        if s["kind"] == "created":
            if path.exists():
                runner.trash(path)
        elif s["kind"] == "tags":
            src = Path(s["src"])
            mkvedit.put_back(path, s["at"], base64.b64decode(s["old"]), base64.b64decode(s["new"]), recovery)
            os.utime(path, ns=(path.stat().st_atime_ns, s["mtime"]))       # a data também volta: é por ela que se reconhece o arquivo
            if src != path:
                src.parent.mkdir(parents=True, exist_ok=True)
                os.rename(path, src)
        else:
            item = _item(s)
            if item is not None and (s["role"] == "folder" or not path.exists()):
                trashcan.restore(item, path)
        s["done"] = True
        _write(folder, entry)
    _sweep(folder, entry)
    entry["undone"] = datetime.now().isoformat(timespec="seconds")
    _write(folder, entry)


def _sweep(folder: Path, entry: dict) -> None:
    """Tira os .nfo que o app gravou, se nenhum outro vídeo gerado por ele continua na pasta, e as pastas criadas que ficaram vazias."""
    live = [Path(e["output"]) for e in load(folder) if not e["undone"] and e["id"] != entry["id"]] if entry["nfo"] else []
    for name, text in entry["nfo"]:
        p = Path(name)
        try:
            if not any(o.is_relative_to(p.parent) for o in live) and p.read_text(encoding="utf-8") == text:
                p.unlink()
        except (OSError, UnicodeDecodeError):
            pass
    for d in sorted(entry["dirs"], key=len, reverse=True):
        try:
            Path(d).rmdir()
        except OSError:                    # tem outra coisa dentro: fica
            pass
