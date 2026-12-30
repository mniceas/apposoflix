"""Corrigir o que a verificação achou: o que a aba já resolve sozinha e o que ainda depende da pessoa, vídeo a vídeo."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .i18n import tr
from .check import FULL, JUNK_NAMES, Found
from .naming import PREFERRED, in_text, is_main
from .plan import Track
from .translate import serves_main

# o que falta → botões do painel: (texto, ícone, ação da aba)
SEARCH = (tr("Buscar legendas"), "edit-find", "buscar")
MAKE = (tr("Gerar pelo áudio"), "audio-input-microphone", "gerar")
RIGHT = (tr("Já conferi: está certa"), "dialog-ok-apply", "confirmar")
BUTTONS = {"legenda": (SEARCH, MAKE), "literal": (SEARCH, (tr("Está boa: manter"), "dialog-ok-apply", "aceitar")),
           "traduzir": ((tr("Traduzir"), "translate", "traduzir"), SEARCH),
           "duvida": ((tr("Comparar com a transcrição"), "audio-input-microphone", "comparar"), RIGHT),
           "incerta": ((tr("Testar um trecho"), "media-playback-start", "testar"), RIGHT),
           "idioma_legenda": ((tr("Dizer o idioma…"), "preferences-desktop-locale", "idioma_legenda"),),
           "idioma_audio": ((tr("Descobrir pelo som"), "audio-input-microphone", "ouvir_idioma"),
                            (tr("Dizer o idioma…"), "preferences-desktop-locale", "idioma_audio")),
           "obra": ((tr("Identificar a obra…"), "edit-find", "identificar"),),
           "episodio": ((tr("Testar um trecho"), "media-playback-start", "testar"), SEARCH, MAKE, RIGHT),
           "comentario": ((tr("Ouvir 20 s"), "media-playback-start", "ouvir"), (tr("Tirar este áudio"), "list-remove", "tirar_audio"),
                          (tr("Já ouvi: pode manter"), "dialog-ok-apply", "manter_audio"))}
OTHER_EPISODE = tr("a legenda parece ser de outro episódio (as falas não batem com o áudio em nenhum ponto)")


def buttons(need: str) -> tuple:
    if serves_main():
        return BUTTONS[need]
    return tuple(b for b in BUTTONS[need] if b[2] not in ("traduzir", "gerar"))    # saem em português (Brasil) ou inglês


def condemned(found: list[Found], t: Track) -> bool:
    """Esta faixa é a legenda defeituosa?"""
    return any(f.kind == "maquina" and f.fix is not None and (f.fix.path, f.fix.stream) == (t.path, t.stream) for f in found)


@lru_cache(64)
def _lines(path: Path, _changed: int) -> int:
    from .transcribe import parse_srt
    return len(parse_srt(path.read_text(encoding="utf-8", errors="replace"))) if path.suffix.lower() == ".srt" else 0


def complete(t: Track, duration: float, counts: dict[int, int] | None = None) -> bool:
    """Legenda de verdade, mesmo marcada como forçada (há quem marque para o programa de mídia sempre mostrar).
    counts: faixa do vídeo → quantas falas."""
    if not t.forced:
        return True
    if not duration:
        return False
    if not t.external:
        return (counts or {}).get(t.stream, 0) / (duration / 60) >= FULL
    try:
        return _lines(t.path, t.path.stat().st_mtime_ns) / (duration / 60) >= FULL
    except OSError:
        return False


def state(found: list[Found], tracks: list[Track], identified: bool, confirmed: bool = False, duration: float = 0,
          compared: str = "", audio_ok: bool = False, counts: dict[int, int] | None = None,
          accepted: bool = False, poor: set | frozenset = frozenset()) -> tuple[list[str], list[tuple[str, str]]]:
    """(já resolvido, [(o que falta, explicação)]) deste vídeo, com as faixas como estão agora.
    compared: o que a comparação com a transcrição respondeu, quando não deu certeza.
    poor: (arquivo, faixa) das legendas com tradução malfeita."""
    main = in_text(PREFERRED[0])
    good = any(t.kind == "subtitle" and t.keep and complete(t, duration, counts) and is_main(t.language)
               and not condemned(found, t) for t in tracks)
    done, todo = [], []
    for f in found:
        if f.kind == "sincronia":
            done.append(tr("sincronia acertada ({0})", f.reason))
        elif f.kind == "solta":
            done.append(tr("legenda solta entra no vídeo"))
        elif f.kind == "maquina":
            if good:
                done.append(tr("legenda com defeito trocada"))
            else:
                todo.append(("legenda", tr("trocar a legenda automática com defeito ({0})", f.reason)))
        elif f.kind == "literal":
            other = any(t.kind == "subtitle" and t.keep and complete(t, duration, counts) and is_main(t.language)
                        and t.default and (t.path, t.stream) not in poor | {(f.fix.path, f.fix.stream)} for t in tracks)
            if other:
                done.append(tr("legenda com tradução ruim trocada"))
            elif accepted:
                done.append(tr("tradução aceita por você"))
            else:
                todo.append(("literal", tr("uma tradução melhor (parece automática e malfeita: {0})", f.reason)))
        elif f.kind in ("outro", "sem"):
            if good:
                done.append(tr("legenda em {0}", main))
            elif f.kind == "outro":
                todo.append(("traduzir", tr("legenda em {0} (só tem em {1})", main, f.reason)))
            else:
                todo.append(("legenda", tr("legenda em {0}", main)))
        elif f.kind == "duvida":
            if confirmed:
                done.append(tr("sincronia conferida"))
            elif compared == OTHER_EPISODE:
                todo.append(("episodio", tr("trocar a legenda: ") + OTHER_EPISODE))
            elif compared:
                todo.append(("incerta", tr("você confirmar a sincronia: {0}", compared)))
            else:
                todo.append(("duvida", tr("confirmar a sincronia da legenda")))
        elif f.kind == "semidioma":
            if any(t.kind == "subtitle" and t.keep and t.language == "und" for t in tracks):
                todo.append(("idioma_legenda", tr("dizer o idioma da legenda")))
            else:
                done.append(tr("idioma da legenda marcado"))
        elif f.kind == "dados":
            if any("language" in c for c in f.changes.values()):
                done.append(tr("idioma da legenda marcado"))
            if any(t.kind == "audio" and t.keep and t.language == "und" for t in tracks):
                todo.append(("idioma_audio", tr("dizer o idioma do áudio")))
            elif tr("áudio sem idioma") in f.reason:
                done.append(tr("idioma do áudio marcado"))
            if JUNK_NAMES in f.reason:
                done.append(tr("nomes das faixas limpos"))
            if tr("título") in f.reason:
                done.append(tr("título interno"))
        elif f.kind == "comentario":
            t = next((t for t in tracks if t.kind == "audio" and f.fix is not None and t.stream == f.fix.stream), None)
            if t is None or not t.keep:
                done.append(tr("áudio de comentários fica de fora"))
            elif audio_ok or f.changes:
                done.append(tr("áudio de comentários mantido (você escolheu)") if f.changes else tr("áudios conferidos"))
            else:
                todo.append(("comentario", f.reason))
        elif f.kind == "nomes":
            if identified:
                done.append(tr("nome e pasta no padrão"))
            else:
                todo.append(("obra", tr("identificar a obra, para montar o nome e a pasta")))
    return list(dict.fromkeys(done)), todo


SHORT = {"legenda": tr("falta legenda"), "traduzir": tr("só em outro idioma"), "duvida": tr("conferir sincronia"), "incerta": tr("conferir sincronia"),
         "episodio": tr("de outro episódio?"), "idioma_legenda": tr("legenda sem idioma"), "idioma_audio": tr("áudio sem idioma"),
         "comentario": tr("ouvir os áudios"), "literal": tr("tradução ruim?"), "obra": tr("identificar a obra")}


def brief(found: list[Found], done: list[str], todo: list[tuple[str, str]]) -> str:
    """O Status quando a verificação é feita na própria aba: curto, para caber na coluna. O detalhe fica na dica."""
    if todo:
        return "⚠ " + "; ".join(dict.fromkeys(SHORT[kind] for kind, _ in todo))
    if done:
        return "✔ " + done[0].split(" (")[0]
    reason = found[0].reason
    if tr("na imagem") in reason:
        return tr("✔ legenda na imagem")
    if reason.startswith(tr("áudio")):
        return "✔ " + reason.split(",")[0]
    return tr("✔ completa e no tempo") if tr("no tempo certo") in reason else tr("✔ tem legenda")


def status(done: list[str], todo: list[tuple[str, str]]) -> str:
    """O texto da coluna Status: o que falta ou, se nada falta, o que já foi resolvido. Os detalhes ficam na dica."""
    short = lambda text: text.split(" (")[0]   # noqa: E731
    if todo:
        return tr("⚠ falta ") + "; ".join(short(text) for _, text in todo)
    return tr("Pronto: ") + ", ".join(short(x) for x in done)
