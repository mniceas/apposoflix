"""Idioma da interface. O texto em português é a chave; idiomas/<código>.json traz a tradução (sem tradução = português).

    tr("{0} de {1} vídeos", ok, total)

O idioma é escolhido uma vez, quando o programa abre (quem troca nas Configurações reabre o app): assim as listas e
tabelas montadas ao carregar cada módulo já nascem no idioma certo, e comparar com tr("pronto") vale em qualquer um.
Na tradução, {0|vídeo|vídeos} escolhe pelo valor 0: singular para 1, "" e False; senão, plural."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLocale, QSettings

KEY = "janela/idioma"                                   # "" = o do sistema
CHOICES = (("", "Igual ao sistema"), ("pt", "Português (Brasil)"), ("en", "English"))
_FOLDER = Path(__file__).with_name("idiomas")
_PLURAL = re.compile(r"\{(\d+)\|([^|{}]*)\|([^|{}]*)\}")


def system_language() -> str:
    """Idioma do sistema com duas letras ("pt", "en", "es")."""
    names = QLocale.system().uiLanguages() or [QLocale.system().name()]
    return re.split(r"[-_]", names[0])[0].lower()


def choose() -> str:
    """Forçado pelo ambiente (testes, terminal), escolhido nas Configurações ou o do sistema; fora do português, inglês."""
    wanted = os.environ.get("APPOSOFLIX_LANG") or str(QSettings("ApposoFlix", "ApposoFlix").value(KEY, "") or "") or system_language()
    return "pt" if wanted.lower().startswith("pt") else "en"


def load(lang: str) -> dict[str, str]:
    if lang == "pt":
        return {}
    return json.loads((_FOLDER / f"{lang}.json").read_text(encoding="utf-8"))


def desktop_language() -> None:
    """Os botões e janelas que vêm do Qt e do KDE seguem a variável LANGUAGE. Chamar antes de criar o QApplication."""
    if LANG != system_language():
        os.environ["LANGUAGE"] = "pt_BR" if LANG == "pt" else "en_US"
        QLocale.setDefault(QLocale(os.environ["LANGUAGE"]))             # vírgula ou ponto nos campos de número


def clean_env() -> dict[str, str]:
    """O ambiente como estava antes de desktop_language(): quem reabre o app precisa do idioma de verdade do sistema."""
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    if _ORIGINAL is not None:
        env["LANGUAGE"] = _ORIGINAL
    return env


_ORIGINAL = os.environ.get("LANGUAGE")
LANG = choose()
_TEXTS = load(LANG)


def _one(value) -> bool:
    return value in (1, "1", "", False)


def tr(text: str, *values) -> str:
    text = _TEXTS.get(text, text)
    if not values:
        return text
    return _PLURAL.sub(lambda m: m[2] if _one(values[int(m[1])]) else m[3], text).format(*values)


def decimal(text: str) -> str:
    """Vírgula decimal, só em português."""
    return text.replace(".", ",") if LANG == "pt" else text


def thousands(n: int) -> str:
    return f"{n:,}".replace(",", ".") if LANG == "pt" else f"{n:,}"


def stamp(when: datetime | None = None) -> str:
    """Dia e hora curtos, para "conferido em…"."""
    return (when or datetime.now()).strftime("%d/%m %H:%M" if LANG == "pt" else "%b %d, %H:%M")
