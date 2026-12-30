"""Reiniciar o app (trocou o idioma, instalou versão nova) sem perder o que estava aberto: as pastas e os arquivos de cada
aba ficam num arquivo do cache só até a próxima abertura, que lê, apaga e abre tudo de novo. Os ajustes feitos nas faixas
não vão junto."""
from __future__ import annotations

import json
import time
from pathlib import Path

VALID = 300          # segundos: se o app não voltou logo, a pessoa fechou de vez; não reabre nada de surpresa


def save(file: Path, tabs: list[list[str]], current: int = 0) -> None:
    if not any(tabs):
        return
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"quando": time.time(), "abas": [[str(p) for p in t] for t in tabs], "atual": current}),
                        encoding="utf-8")
    except OSError:
        pass                             # sem espaço ou sem permissão: o app só abre vazio, como antes


def take(file: Path) -> tuple[list[list[str]], int]:
    """(caminhos de cada aba, aba que estava na frente). Vale uma vez só; o que não existe mais fica de fora."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], 0
    finally:
        file.unlink(missing_ok=True)
    try:
        if not 0 <= time.time() - data["quando"] <= VALID:
            return [], 0
        tabs, current = [], 0
        for i, paths in enumerate(data["abas"]):
            paths = [p for p in paths if Path(p).exists()]
            if paths:
                if i == data["atual"]:
                    current = len(tabs)
                tabs.append(paths)
        return tabs, current
    except (KeyError, TypeError, OSError):
        return [], 0
