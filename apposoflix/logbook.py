"""Registro do que aconteceu no app (para achar erros) e relatório de erro para o GitHub.

As issues são públicas. Por isso o registro já é gravado sem nomes de vídeos, legendas e pastas, sem
chaves, usuário e senha: clean() troca tudo isso antes de escrever. Nada é enviado sozinho.
"""
from __future__ import annotations

import faulthandler
import fcntl
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote

from .i18n import tr
from . import __version__
from .naming import SUB_EXTS, VIDEO_EXTS

ISSUES_URL = "https://github.com/mniceas/apposoflix/issues/new"
URL_LIMIT = 6000          # o GitHub recusa endereço grande demais (e o desvio pelo login aumenta ele)
log = logging.getLogger("apposoflix")
log.addHandler(logging.NullHandler())
log.propagate = False

# ------------------------------------------------------------------ o que não pode ir para o registro

_names: dict[str, str] = {}        # nome ou caminho → apelido
_secrets: set[str] = set()
_count = {"arquivo": 0, "pasta": 0}
_lock = threading.Lock()
_ROOT = r"(?:~|/home|/mnt|/media|/run/media|/run/user|/var/home)"
_EXTS = "|".join(sorted({e.lstrip(".") for e in VIDEO_EXTS | SUB_EXTS} | {"sup", "wav", "mka", "json", "nfo"}))
_CODE = re.compile(r'(File "[^"\n]+\.py")')
_RULES = (
    (re.compile(r"(api_key=|Bearer\s+|Api-Key\W+|password\W+|token\W+)[^\s&'\",}]+", re.I), r"\1<oculto>"),
    (re.compile(r"\beyJ[\w.-]{20,}"), "<oculto>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<e-mail>"),
    (re.compile(rf"(['\"“]){_ROOT}/[^\n]*?\.({_EXTS})(['\"”])", re.I), r"\1<arquivo>.\2\3"),
    (re.compile(rf"(['\"]){_ROOT}/[^\n]*?\1"), r"\1<pasta>\1"),
    (re.compile(rf"{_ROOT}/[^\n]*?\.({_EXTS})\b", re.I), r"<arquivo>.\1"),
    (re.compile(rf"{_ROOT}/[^\s'\":]+"), "<pasta>"),
)


def hide_secret(*values: str) -> None:
    with _lock:
        _secrets.update(v for v in values if v and len(v) >= 3)


def hide_files(paths) -> None:
    """Estes arquivos (e as pastas deles) aparecem no registro como “arquivo 3.mkv” e “pasta 2”."""
    home = Path.home()
    with _lock:
        for p in paths:
            p = Path(p)
            if str(p) in _names:
                continue
            _count["arquivo"] += 1
            n = _count["arquivo"]
            _names[str(p)] = _names[p.name] = f"arquivo {n}{p.suffix}"
            if len(p.stem) >= 5:
                _names[p.stem] = f"arquivo {n}"
            for d in list(p.parents)[:3]:
                if d in (home, Path("/")) or d.name in ("home", "media", "mnt", "run") or str(d) in _names:
                    continue
                _count["pasta"] += 1
                alias = f"pasta {_count['pasta']}"
                _names[str(d)] = alias
                if len(d.name) >= 5:
                    _names.setdefault(d.name, alias)


def _clean_piece(text: str) -> str:
    with _lock:
        names = sorted(_names.items(), key=lambda x: -len(x[0]))
    for name, alias in names:
        if name in text:
            text = text.replace(name, alias)
    for rule, new in _RULES:
        text = rule.sub(new, text)
    return text


def clean(text: str) -> str:
    """Tira chaves, nomes de arquivos, pastas, e-mails e a pasta pessoal. Caminhos do código ficam."""
    with _lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for s in secrets:
        text = text.replace(s, "<oculto>")
    pieces = _CODE.split(text)
    home = str(Path.home())
    return "".join(p.replace(home, "~") if i % 2 else _clean_piece(p) for i, p in enumerate(pieces))


class _Formatter(logging.Formatter):
    def format(self, record):
        return clean(super().format(record))


# ------------------------------------------------------------------ gravação

folder: Path | None = None
previous_crash = ""            # o que o Python escreveu quando o app caiu da última vez
previous_log = ""              # fim do registro daquela vez
on_error = None                # chamado (em qualquer thread) com o texto do erro não tratado
_crash_file = None


def install(where: Path) -> None:
    """Liga o registro em where/apposoflix.log e a captura de erros não tratados."""
    global folder, previous_crash, previous_log, _crash_file
    folder = Path(where)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    previous_crash = _collect_crashes()
    previous_log = tail() if previous_crash else ""
    h = RotatingFileHandler(folder / "apposoflix.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(_Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    # queda do próprio programa (falha de segmentação): o Python anota aqui onde estava
    _crash_file = open(folder / f"queda-{time.time_ns()}.txt", "w", encoding="utf-8")
    fcntl.flock(_crash_file, fcntl.LOCK_EX)
    faulthandler.enable(_crash_file, all_threads=True)
    sys.excepthook = _hook
    threading.excepthook = lambda a: _hook(a.exc_type, a.exc_value, a.exc_traceback)
    log.info("==== ApposoFlix %s aberto · %s", __version__, " · ".join(system_info(quick=True)))


def close() -> None:
    """Saída normal: não sobra arquivo de queda."""
    global _crash_file
    if _crash_file is not None:
        log.info("fechado")
        faulthandler.disable()
        Path(_crash_file.name).unlink(missing_ok=True)
        _crash_file.close()
        _crash_file = None


def _collect_crashes() -> str:
    """Junta as quedas anteriores. Arquivo ainda travado é de outra janela aberta: deixa quieto."""
    found = ""
    for f in sorted(folder.glob("queda-*.txt")):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                found = fh.read().strip() or found
                f.unlink()
        except OSError:
            continue
    return clean(found)


def tail(lines: int = 60) -> str:
    """Fim do registro, só da última vez que o app foi aberto."""
    try:
        text = (folder / "apposoflix.log").read_text(encoding="utf-8", errors="replace")
    except (OSError, TypeError):
        return ""
    rows = text.splitlines()
    start = max((i for i, r in enumerate(rows) if " ==== ApposoFlix" in r), default=0)
    return "\n".join(rows[start:][-lines:])


def captured(kind, value, tb) -> None:
    """Erro que ninguém tratou: anota e avisa a janela."""
    text = clean("".join(traceback.format_exception(kind, value, tb)).strip())
    log.error("erro não tratado\n%s", text)
    if on_error is not None:
        on_error(text)


def _hook(kind, value, tb):
    if not issubclass(kind, Exception):            # Ctrl+C no terminal, sys.exit
        sys.__excepthook__(kind, value, tb)
        return
    if sys.stderr is not None:
        traceback.print_exception(kind, value, tb)
    captured(kind, value, tb)


def problem(what: str, error: BaseException) -> None:
    """Erro tratado (o app já mostrou a mensagem). Erros do próprio app dispensam o rastro do código."""
    expected = type(error).__module__.startswith("apposoflix")
    log.warning("%s: %s: %s", what, type(error).__name__, error, exc_info=None if expected else error)


# ------------------------------------------------------------------ relatório

def _os_name() -> str:
    for f in ("/run/host/os-release", "/etc/os-release"):
        try:
            m = re.search(r'^PRETTY_NAME="?([^"\n]+)', Path(f).read_text(encoding="utf-8"), re.M)
        except OSError:
            continue
        if m:
            return m.group(1)
    return platform.system()


def system_info(quick: bool = False) -> list[str]:
    import PySide6
    origin = "Flatpak" if Path("/.flatpak-info").exists() else \
        "pacote do sistema" if str(Path(__file__)).startswith("/usr") else "código-fonte"
    info = [f"ApposoFlix {__version__} ({origin})", _os_name(),
            f"{os.environ.get('XDG_CURRENT_DESKTOP', '?')} / {os.environ.get('XDG_SESSION_TYPE', '?')}",
            f"Python {platform.python_version()}, PySide6 {PySide6.__version__}"]
    if not quick and shutil.which("ffmpeg"):
        try:
            out = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=5).stdout
            info.append(" ".join(out.split()[:3]))
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def default_title(error: str) -> str:
    """Última linha do erro: “TypeError: …”."""
    return error.strip().splitlines()[-1][:120] if error.strip() else ""


def report(title: str, story: str, error: str = "", logtext: str = "", info: list[str] = ()) -> tuple[str, str]:
    """(texto da issue, endereço que abre a issue já preenchida).
    Se não couber no endereço, tira as linhas mais antigas do registro, depois o começo do erro."""
    story = story.strip()
    rows, error_rows = logtext.splitlines(), error.strip().splitlines()
    cut_log = cut_error = False
    while True:
        body = tr("### O que aconteceu\n\n") + (story or tr("(conte aqui o que você estava fazendo)")) + "\n"
        if info:
            body += "\n### Sistema\n\n" + "\n".join(f"- {i}" for i in info) + "\n"
        if error_rows:
            body += "\n### Erro\n\n```\n" + ("…\n" if cut_error else "") + "\n".join(error_rows) + "\n```\n"
        if rows:
            body += "\n### Registro\n\n```\n" + ("…\n" if cut_log else "") + "\n".join(rows) + "\n```\n"
        url = f"{ISSUES_URL}?labels=bug&title={quote(title.strip(), safe='')}&body={quote(body, safe='')}"
        if len(url) <= URL_LIMIT:
            return body, url
        if rows:
            rows, cut_log = rows[1:], True
        elif len(error_rows) > 1:
            error_rows, cut_error = error_rows[1:], True
        elif error_rows:
            error_rows = [] if len(error_rows[0]) <= 200 else [error_rows[0][:200]]
        elif len(story) > 100:
            story = story[:int(len(story) * .9)] + "…"
        else:
            return body, url
