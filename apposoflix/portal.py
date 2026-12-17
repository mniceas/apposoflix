"""Caminhos do portal de documentos (Flatpak) → caminho real no computador.

No Flatpak, um arquivo arrastado do Dolphin chega como /run/user/1000/doc/<id>/nome. Esse caminho
serve para ler, mas não para procurar legendas na mesma pasta nem para salvar ao lado. Como o
ApposoFlix já tem acesso à pasta pessoal e aos discos (/mnt, /media), basta descobrir o caminho real.
"""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

_DOC = re.compile(r"^/run/user/\d+/doc/(?:by-app/[^/]+/)?([^/]+)(/.*)?$")


def _host_paths(doc_ids: list[str]) -> dict[str, str]:
    cmd = ["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Documents",
           "--object-path", "/org/freedesktop/portal/documents",
           "--method", "org.freedesktop.portal.Documents.GetHostPaths", str(doc_ids)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return {}
    # Saída do gdbus: ({'a1b2c3': b'/home/x/Vídeos/arquivo.mkv'},)  — às vezes com @a{say}
    out = re.sub(r"@a\{say\}\s*", "", out)
    try:
        result = ast.literal_eval(out)[0]
    except (ValueError, SyntaxError, IndexError):
        return {}
    return {k: (v.rstrip(b"\0").decode("utf-8", "replace") if isinstance(v, bytes) else str(v))
            for k, v in result.items()}


def host_path(path: str) -> str:
    """Caminho real de um arquivo/pasta do portal; qualquer outro caminho volta igual."""
    m = _DOC.match(path)
    if not m:
        return path
    doc_id, rest = m.group(1), m.group(2) or ""
    host = _host_paths([doc_id]).get(doc_id)
    if not host:
        return path
    # O documento é o próprio arquivo (/doc/<id>/nome) ou uma pasta exportada com subcaminho
    host_p = Path(host)
    parts = Path(rest.lstrip("/")).parts
    if parts and parts[0] == host_p.name:
        parts = parts[1:]
    real = host_p.joinpath(*parts)
    return str(real) if real.exists() else path
