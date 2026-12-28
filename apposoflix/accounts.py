"""Conferência das contas (OpenSubtitles, TMDB, SubDL) sozinha, ao abrir o app.

Roda em segundo plano depois que a janela já abriu, e só se a última conferência automática foi há mais de EVERY horas:
abrir o app várias vezes no dia não faz pedido nenhum. Sem internet não apaga nada; chave RECUSADA desmarca a conta,
e o Status das Configurações mostra o problema."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QSettings

from . import logbook
from .config import SESSION, dub_list, find_dubs, remember_quota, store_dubs_check, tmdb_key

EVERY = timedelta(hours=6)
WHEN = "contas/conferidas_auto"


def due(settings: QSettings, now: datetime | None = None) -> bool:
    now = now or datetime.now()
    try:
        last = datetime.fromisoformat(str(settings.value(WHEN, "") or ""))
    except ValueError:
        return True
    return not (timedelta(0) <= now - last < EVERY)


def filled(settings: QSettings) -> bool:
    return any(str(settings.value(k, "") or "").strip() for k in ("opensubtitles/chave", "subdl/chave")) or bool(tmdb_key(settings)) \
        or bool(settings.value("dublagem/conferida", ""))


def gather(settings: QSettings) -> dict:
    """O que conferir, lido na thread da janela (QSettings não é para usar em duas threads ao mesmo tempo)."""
    return {"os_key": str(settings.value("opensubtitles/chave", "") or "").strip(),
            "os_user": str(settings.value("opensubtitles/usuario", "") or "").strip(),
            "os_password": SESSION["password"] or str(settings.value("opensubtitles/senha", "") or ""),
            "tmdb": tmdb_key(settings),
            "subdl": str(settings.value("subdl/chave", "") or "").strip(),
            # só para quem já usou a lista; dentro do prazo dela (dubs.LIST_DAYS) não baixa nada
            "dubs": dub_list(settings) if find_dubs(settings) and settings.value("dublagem/conferida", "") else None}


def check_online(values: dict) -> dict:
    """Roda fora da janela: {conta: cliente/True ou a exceção}."""
    out: dict = {}
    logbook.hide_secret(values["os_key"], values["os_user"], values["os_password"], values["tmdb"], values["subdl"])
    if values["os_key"]:
        from .opensubs import OpenSubtitles
        try:
            client = OpenSubtitles(values["os_key"])
            if values["os_user"] and values["os_password"]:
                client.login(values["os_user"], values["os_password"])
                client.user_info()
            else:
                client.check_key()
            out["opensubtitles"] = client
        except Exception as e:  # noqa: BLE001
            out["opensubtitles"] = e
    if values["tmdb"]:
        from .tmdb import TMDB
        try:
            TMDB(values["tmdb"]).check_key()
            out["tmdb"] = True
        except Exception as e:  # noqa: BLE001
            out["tmdb"] = e
    if values["subdl"]:
        from .subdl import SubDL
        try:
            SubDL(values["subdl"]).check_key()
            out["subdl"] = True
        except Exception as e:  # noqa: BLE001
            out["subdl"] = e
    if values.get("dubs"):
        try:
            values["dubs"].counts()
            out["dubs"] = True
        except Exception as e:  # noqa: BLE001
            out["dubs"] = e
    return out


def store(settings: QSettings, values: dict, out: dict, now: datetime | None = None) -> list[str]:
    """Grava o resultado (na thread da janela). Devolve as contas cuja chave foi recusada."""
    stamp = (now or datetime.now()).strftime("%d/%m %H:%M")
    refused = []
    r = out.get("opensubtitles")
    if isinstance(r, Exception):
        logbook.problem("conferir o OpenSubtitles ao abrir", r)
        if getattr(r, "refused", False):
            settings.setValue("opensubtitles/conectado", "")
            refused.append("OpenSubtitles")
    elif r is not None:
        settings.setValue("opensubtitles/conectado", values["os_user"] if r.token else "-")
        remember_quota(settings, r)
    for name, label in (("tmdb", "TMDB"), ("subdl", "SubDL")):
        r = out.get(name)
        if isinstance(r, Exception):
            logbook.problem(f"conferir o {label} ao abrir", r)
            if getattr(r, "refused", False):
                settings.setValue(f"{name}/conferido", "")
                settings.setValue(f"{name}/erro", str(r))
                refused.append(label)
        elif r:
            settings.setValue(f"{name}/conferido", stamp)
            settings.setValue(f"{name}/erro", "")
    if "dubs" in out:
        store_dubs_check(settings, str(out["dubs"]) if isinstance(out["dubs"], Exception) else "")
    settings.setValue(WHEN, (now or datetime.now()).isoformat(timespec="seconds"))
    return refused
