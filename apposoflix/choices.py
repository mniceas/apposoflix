"""Escolhas de faixas por série: o que ficou, em que idioma, com que nome e qual é a padrão, para repetir na próxima temporada.

Guardadas quando um vídeo da série fica pronto; nada é repetido sem a pessoa pedir. A sincronia não entra (é de cada episódio),
nem as faixas que vieram de fora à mão. Um modelo por arranjo de faixas: a 2ª temporada costuma vir diferente da 1ª."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .library import Identity
from .plan import Track, apply_to, copies, layout, without_edited

FIELDS = ("kind", "codec", "channels", "keep", "language", "title", "default", "forced", "sdh", "orig_title", "origin", "slot")
MOST = 6                  # arranjos por série


def store_path(settings) -> Path:
    return Path(settings.fileName()).parent / "series.json"


def _load(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [x for x in data["series"] if isinstance(x, dict) and isinstance(x.get("modelos"), list)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _save(path: Path, series: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"series": series}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _name(title: str) -> str:
    return re.sub(r"[\W_]+", "", title).lower()


def _find(series: list[dict], ident: Identity) -> dict | None:
    """Pelo código do TMDB; sem ele de um dos lados, pelo nome."""
    if ident.tmdb_id:
        same = next((x for x in series if x.get("tmdb") == ident.tmdb_id), None)
        if same is not None:
            return same
    return next((x for x in series if x.get("nome") == _name(ident.title) and not (ident.tmdb_id and x.get("tmdb"))), None)


def pack(tracks: list[Track]) -> dict | None:
    """O modelo deste vídeo; None se não há o que repetir."""
    tracks, _ = without_edited(copies(tracks))
    mine = [t for t in tracks if t.origin and t.donor is None]
    # só ficou legenda trazida à mão: repetir "nenhuma das do vídeo" deixaria os próximos sem legenda
    subs = [t for t in tracks if t.kind == "subtitle"]
    if any(t.keep for t in subs) and not any(t.keep and t.origin and t.donor is None for t in subs):
        mine = [t for t in mine if t.kind != "subtitle"]
    if not mine:
        return None
    return {"arranjo": repr(layout(tracks)),
            "faixas": [{**{f: getattr(t, f) for f in FIELDS}, "arquivo": t.path.suffix.lower() if t.external else ""} for t in mine]}


def _unpack(model: dict) -> list[Track]:
    out = []
    for x in model["faixas"]:
        values = {f: x[f] for f in FIELDS}
        values["origin"], values["slot"] = tuple(values["origin"]), tuple(values["slot"])
        out.append(Track(**values, path=Path("modelo" + x["arquivo"]) if x["arquivo"] else None))
    return out


def remember(path: Path, items: list[tuple[Identity, dict]]) -> None:
    """Guarda os modelos dos vídeos que ficaram prontos; o mais novo de cada arranjo vale."""
    if not items:
        return
    series = _load(path)
    for ident, model in items:
        entry = _find(series, ident)
        if entry is None:
            entry = {"nome": _name(ident.title), "tmdb": ident.tmdb_id, "modelos": []}
            series.append(entry)
        entry["tmdb"] = entry.get("tmdb") or ident.tmdb_id
        entry["modelos"] = [model] + [m for m in entry["modelos"] if m.get("arranjo") != model["arranjo"]][:MOST - 1]
    _save(path, series)


def count(path: Path) -> int:
    return len(_load(path))


def forget(path: Path) -> None:
    path.unlink(missing_ok=True)


def _state(tracks: list[Track]) -> list[tuple]:
    return [(t.kind, t.stream, str(t.path), t.keep, t.language, t.title, t.default, t.forced, t.sdh) for t in tracks]


def put(tracks: list[Track], new: list[Track]) -> None:
    """Passa as escolhas e a ordem de `new` (cópias) para as faixas de verdade: são os mesmos objetos que a sincronia em
    andamento conhece, e a sincronia delas não muda."""
    def key(t):
        return t.kind, t.stream, t.path, id(t.donor)
    want = {key(t): (i, t) for i, t in enumerate(new)}
    for t in tracks:
        if key(t) in want:
            n = want[key(t)][1]
            t.keep, t.language, t.title, t.default, t.forced, t.sdh = n.keep, n.language, n.title, n.default, n.forced, n.sdh
    tracks.sort(key=lambda t: want[key(t)][0] if key(t) in want else len(new))


def propose(path: Path, videos: list[tuple[Identity | None, list[Track]]]) -> list[list[Track] | None]:
    """Como as faixas de cada vídeo ficariam com as escolhas guardadas; None = série desconhecida ou já está igual."""
    series = _load(path) if any(i is not None and i.kind == "serie" for i, _ in videos) else []
    out: list[list[Track] | None] = []
    for ident, tracks in videos:
        entry = _find(series, ident) if ident is not None and ident.kind == "serie" else None
        new = None
        if entry is not None and entry["modelos"] and tracks:
            try:
                same = repr(layout(tracks))
                model = next((m for m in entry["modelos"] if m.get("arranjo") == same), entry["modelos"][0])
                new = copies(tracks)
                apply_to(_unpack(model), new, sync=False)
                if _state(new) == _state(tracks):
                    new = None
            except (KeyError, TypeError, ValueError, AttributeError):
                new = None                                  # guardado por outra versão: ignora
        out.append(new)
    return out
