"""Corrigir o que a verificação achou: o que a aba já resolve sozinha e o que ainda depende da pessoa, vídeo a vídeo."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .check import FULL, JUNK_NAMES, Found
from .naming import PREFERRED, in_text, is_main
from .plan import Track

# o que falta → botões do painel: (texto, ícone, ação da aba)
SEARCH = ("Buscar legendas", "edit-find", "buscar")
MAKE = ("Gerar pelo áudio", "audio-input-microphone", "gerar")
RIGHT = ("Já conferi: está certa", "dialog-ok-apply", "confirmar")
BUTTONS = {"legenda": (SEARCH, MAKE), "literal": (SEARCH, ("Está boa: manter", "dialog-ok-apply", "aceitar")),
           "traduzir": (("Traduzir", "translate", "traduzir"), SEARCH),
           "duvida": (("Comparar com a transcrição", "audio-input-microphone", "comparar"), RIGHT),
           "incerta": (("Testar um trecho", "media-playback-start", "testar"), RIGHT),
           "idioma_legenda": (("Dizer o idioma…", "preferences-desktop-locale", "idioma_legenda"),),
           "idioma_audio": (("Descobrir pelo som", "audio-input-microphone", "ouvir_idioma"),
                            ("Dizer o idioma…", "preferences-desktop-locale", "idioma_audio")),
           "obra": (("Identificar a obra…", "edit-find", "identificar"),),
           "episodio": (("Testar um trecho", "media-playback-start", "testar"), SEARCH, MAKE, RIGHT),
           "comentario": (("Ouvir 20 s", "media-playback-start", "ouvir"), ("Tirar este áudio", "list-remove", "tirar_audio"),
                          ("Já ouvi: pode manter", "dialog-ok-apply", "manter_audio"))}
OTHER_EPISODE = "a legenda parece ser de outro episódio (as falas não batem com o áudio em nenhum ponto)"


def buttons(need: str) -> tuple:
    if is_main("pt-br"):
        return BUTTONS[need]
    return tuple(b for b in BUTTONS[need] if b[2] not in ("traduzir", "gerar"))    # só para português (Brasil)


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
            done.append(f"sincronia acertada ({f.reason})")
        elif f.kind == "solta":
            done.append("legenda solta entra no vídeo")
        elif f.kind == "maquina":
            if good:
                done.append("legenda com defeito trocada")
            else:
                todo.append(("legenda", f"trocar a legenda automática com defeito ({f.reason})"))
        elif f.kind == "literal":
            other = any(t.kind == "subtitle" and t.keep and complete(t, duration, counts) and is_main(t.language)
                        and t.default and (t.path, t.stream) not in poor | {(f.fix.path, f.fix.stream)} for t in tracks)
            if other:
                done.append("legenda com tradução ruim trocada")
            elif accepted:
                done.append("tradução aceita por você")
            else:
                todo.append(("literal", f"uma tradução melhor (parece automática e malfeita: {f.reason})"))
        elif f.kind in ("outro", "sem"):
            if good:
                done.append(f"legenda em {main}")
            elif f.kind == "outro":
                todo.append(("traduzir", f"legenda em {main} (só tem em {f.reason})"))
            else:
                todo.append(("legenda", f"legenda em {main}"))
        elif f.kind == "duvida":
            if confirmed:
                done.append("sincronia conferida")
            elif compared == OTHER_EPISODE:
                todo.append(("episodio", "trocar a legenda: " + OTHER_EPISODE))
            elif compared:
                todo.append(("incerta", f"você confirmar a sincronia: {compared}"))
            else:
                todo.append(("duvida", "confirmar a sincronia da legenda"))
        elif f.kind == "semidioma":
            if any(t.kind == "subtitle" and t.keep and t.language == "und" for t in tracks):
                todo.append(("idioma_legenda", "dizer o idioma da legenda"))
            else:
                done.append("idioma da legenda marcado")
        elif f.kind == "dados":
            if any("language" in c for c in f.changes.values()):
                done.append("idioma da legenda marcado")
            if any(t.kind == "audio" and t.keep and t.language == "und" for t in tracks):
                todo.append(("idioma_audio", "dizer o idioma do áudio"))
            elif "áudio sem idioma" in f.reason:
                done.append("idioma do áudio marcado")
            if JUNK_NAMES in f.reason:
                done.append("nomes das faixas limpos")
            if "título" in f.reason:
                done.append("título interno")
        elif f.kind == "comentario":
            t = next((t for t in tracks if t.kind == "audio" and f.fix is not None and t.stream == f.fix.stream), None)
            if t is None or not t.keep:
                done.append("áudio de comentários fica de fora")
            elif audio_ok or f.changes:
                done.append("áudio de comentários mantido (você escolheu)" if f.changes else "áudios conferidos")
            else:
                todo.append(("comentario", f.reason))
        elif f.kind == "nomes":
            if identified:
                done.append("nome e pasta no padrão")
            else:
                todo.append(("obra", "identificar a obra, para montar o nome e a pasta"))
    return list(dict.fromkeys(done)), todo


SHORT = {"legenda": "falta legenda", "traduzir": "só em outro idioma", "duvida": "conferir sincronia", "incerta": "conferir sincronia",
         "episodio": "de outro episódio?", "idioma_legenda": "legenda sem idioma", "idioma_audio": "áudio sem idioma",
         "comentario": "ouvir os áudios", "literal": "tradução ruim?", "obra": "identificar a obra"}


def brief(found: list[Found], done: list[str], todo: list[tuple[str, str]]) -> str:
    """O Status quando a verificação é feita na própria aba: curto, para caber na coluna. O detalhe fica na dica."""
    if todo:
        return "⚠ " + "; ".join(dict.fromkeys(SHORT[kind] for kind, _ in todo))
    if done:
        return "✔ " + done[0].split(" (")[0]
    reason = found[0].reason
    if "na imagem" in reason:
        return "✔ legenda na imagem"
    if reason.startswith("áudio"):
        return "✔ " + reason.split(",")[0]
    return "✔ completa e no tempo" if "no tempo certo" in reason else "✔ tem legenda"


def status(done: list[str], todo: list[tuple[str, str]]) -> str:
    """O texto da coluna Status: o que falta ou, se nada falta, o que já foi resolvido. Os detalhes ficam na dica."""
    short = lambda text: text.split(" (")[0]   # noqa: E731
    if todo:
        return "⚠ falta " + "; ".join(short(text) for _, text in todo)
    return "Pronto: " + ", ".join(short(x) for x in done)
