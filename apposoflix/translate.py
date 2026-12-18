"""Tradução de legendas com um modelo local (Ollama), com contexto.

As falas vão em lotes numerados ("12: texto"), junto com as falas anteriores já traduzidas (para
manter nomes, tratamento e tom). O modelo devolve o lote numerado; se faltar ou sobrar linha, o lote
é repetido em pedaços menores, e no limite fala por fala. Nunca troca a ordem nem os tempos.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

OLLAMA = "http://127.0.0.1:11434"
TIMEOUT = 600

LANG_NAMES = {"eng": ("English", "en"), "jpn": ("Japanese", "ja"), "spa": ("Spanish", "es"), "es-419": ("Spanish", "es"),
              "fre": ("French", "fr"), "ger": ("German", "de"), "ita": ("Italian", "it"), "kor": ("Korean", "ko"),
              "chi": ("Chinese", "zh"), "rus": ("Russian", "ru"), "pt-pt": ("Portuguese", "pt-PT"), "und": ("", "")}


class TranslateError(RuntimeError):
    pass


@dataclass
class Model:
    name: str                    # tag no Ollama
    family: str                  # "translategemma" (só traduz) ou "chat" (modelo geral)


def model_for(name: str) -> Model:
    return Model(name, "translategemma" if name.startswith("translategemma") else "chat")


# ---------------------------------------------------------------- Ollama

def _post(path: str, body: dict, base: str = OLLAMA, timeout: float = TIMEOUT) -> dict:
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:200]
        if e.code == 404:
            raise TranslateError(f"o modelo não está instalado no Ollama ({detail})") from e
        raise TranslateError(f"Ollama respondeu com erro {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TranslateError("o Ollama não está rodando (no Konsole: sudo systemctl enable --now ollama)") from e


def installed_models(base: str = OLLAMA) -> list[str]:
    req = urllib.request.Request(base + "/api/tags")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return [m["name"] for m in json.loads(r.read()).get("models", [])]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []


def chat(model: Model, system: str, user: str, base: str = OLLAMA, think: bool = False) -> str:
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    body = {"model": model.name, "messages": messages, "stream": False,
            "options": {"temperature": 0.2, "num_ctx": 8192}, "keep_alive": "2m"}
    if model.family == "chat":
        body["think"] = think          # qwen3 e afins: "pensar" antes de responder (mais lento, mais cuidadoso)
        if think:
            body["options"]["num_ctx"] = 16384
    r = _post("/api/chat", body, base)
    text = (r.get("message") or {}).get("content", "")
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def unload(model: Model, base: str = OLLAMA) -> None:
    """Libera a memória da placa (o whisper e o próximo modelo agradecem)."""
    try:
        _post("/api/generate", {"model": model.name, "keep_alive": 0}, base, timeout=30)
    except TranslateError:
        pass


# ---------------------------------------------------------------- prompts

SYSTEM_PT = (
    "Você é tradutor profissional de legendas de séries e filmes para o português do Brasil. "
    "Traduza o sentido, não palavra por palavra: português natural e falado, como numa boa legenda "
    "brasileira (\"você\", contrações comuns, gírias equivalentes quando houver). Mantenha nomes próprios. "
    "Frases curtas, sem explicações. Cada linha numerada da entrada vira exatamente UMA linha numerada "
    "na saída, com o mesmo número, mesmo que a frase continue na linha seguinte. "
    "Responda só com as linhas numeradas."
)


def _numbered(lines: list[str], start: int) -> str:
    return "\n".join(f"{start + i}: {t}" for i, t in enumerate(lines))


def build_prompt(model: Model, src_lang: str, lines: list[str], start: int,
                 context: list[tuple[str, str]], title: str = "") -> tuple[str, str]:
    """(system, user). context = falas anteriores (original, tradução); title = série/filme."""
    name, code = LANG_NAMES.get(src_lang, ("", ""))
    ctx = f"Obra: {title}. Use o que sabe dela (personagens, gênero de cada um, lugares).\n\n" if title else ""
    if context:
        ctx += ("Falas anteriores (só para contexto, não traduza de novo):\n"
               + "\n".join(f"- {o}  →  {t}" for o, t in context) + "\n\n")
    if model.family == "translategemma":
        # instrução do cartão do modelo TranslateGemma
        src = f"{name} ({code})" if name else "the source language"
        user = (f"You are a professional {src} to Brazilian Portuguese (pt-BR) translator. Your goal is to accurately "
                f"convey the meaning and nuances of the original text while adhering to Brazilian Portuguese grammar, "
                f"vocabulary, and cultural sensitivities. These are subtitle lines; keep each numbered line as one "
                f"numbered line with the same number.\nProduce only the Brazilian Portuguese translation, without any "
                f"additional explanations or commentary. Please translate the following text into Brazilian "
                f"Portuguese:\n\n\n" + ctx + _numbered(lines, start))
        return "", user
    src = f" do {name}" if name else ""
    return SYSTEM_PT, f"{ctx}Traduza{src} para o português do Brasil:\n\n{_numbered(lines, start)}"


_LINE = re.compile(r"^\s*(\d+)\s*[:.)\-]\s?(.*)$")


def parse_numbered(text: str, start: int, count: int) -> list[str] | None:
    got: dict[int, str] = {}
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            n = int(m.group(1))
            if start <= n < start + count and n not in got:
                got[n] = m.group(2).strip()
    if len(got) != count or any(not got[n] for n in got):
        return None
    return [got[start + i] for i in range(count)]


# ---------------------------------------------------------------- tradução

def translate_lines(lines: list[str], src_lang: str, model: Model, batch: int = 20, context: int = 4,
                    progress=None, should_stop=lambda: False, base: str = OLLAMA, title: str = "") -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(lines):
        if should_stop():
            raise TranslateError("cancelado")
        chunk = lines[i:i + batch]
        ctx = list(zip(lines[max(0, i - context):i], out[max(0, i - context):i]))
        result = _translate_chunk(chunk, i + 1, src_lang, model, ctx, base, title=title)
        out.extend(result)
        i += len(chunk)
        if progress:
            progress(i / len(lines))
    return out


def _translate_chunk(chunk, start, src_lang, model, ctx, base, depth=0, title="") -> list[str]:
    system, user = build_prompt(model, src_lang, chunk, start, ctx, title)
    parsed = parse_numbered(chat(model, system, user, base), start, len(chunk))
    if parsed is not None:
        return parsed
    if len(chunk) == 1:
        # uma fala só e o modelo não numerou: usa a resposta inteira, numa linha
        raw = chat(model, system, user, base)
        text = " ".join(_LINE.sub(r"\2", l).strip() for l in raw.splitlines() if l.strip())
        return [text or chunk[0]]
    half = len(chunk) // 2
    first = _translate_chunk(chunk[:half], start, src_lang, model, ctx, base, depth + 1, title)
    ctx2 = (ctx + list(zip(chunk[:half], first)))[-len(ctx) or None:] if ctx else list(zip(chunk[:half], first))[-4:]
    return first + _translate_chunk(chunk[half:], start + half, src_lang, model, ctx2, base, depth + 1, title)


# ---------------------------------------------------------------- revisão de contexto

REVIEW_SYSTEM = (
    "Você revisa legendas traduzidas para o português do Brasil. Recebe falas numeradas no formato "
    "\"N: original ⇒ tradução\". Corrija SÓ o que estiver errado considerando o contexto das falas vizinhas: "
    "gênero e número (quem fala com quem, personagem mulher/homem), pronome ambíguo (\"sua\" quando é "
    "\"dele/dela\"), nomes e lugares na forma usada no Brasil, sentido trocado, frase sem sentido, "
    "tradução literal que soa estranha. Não reescreva o que já está bom. Responda só com as linhas "
    "corrigidas, no formato \"N: tradução corrigida\". Se nada precisar mudar, responda OK."
)


def review(lines: list[str], draft: list[str], model: Model, window: int = 30, title: str = "",
           progress=None, should_stop=lambda: False, base: str = OLLAMA, think: bool = False) -> tuple[list[str], int]:
    """Segunda passada: o modelo relê blocos (original ⇒ tradução) e devolve só as linhas a corrigir."""
    out = list(draft)
    changed = 0
    for i in range(0, len(lines), window):
        if should_stop():
            raise TranslateError("cancelado")
        block = "\n".join(f"{n + 1}: {lines[n]} ⇒ {out[n]}" for n in range(i, min(i + window, len(lines))))
        head = f"Obra: {title}.\n\n" if title else ""
        answer = chat(model, REVIEW_SYSTEM, head + block, base, think=think)
        for line in answer.splitlines():
            m = _LINE.match(line)
            if not m:
                continue
            n = int(m.group(1)) - 1
            text = m.group(2).strip()
            if "⇒" in text:                      # devolveu "original ⇒ tradução": fica com a tradução
                text = text.split("⇒")[-1].strip()
            if i <= n < min(i + window, len(lines)) and text and text != out[n]:
                out[n] = text
                changed += 1
        if progress:
            progress(min(1.0, (i + window) / len(lines)))
    return out, changed


# ---------------------------------------------------------------- legenda inteira

_SDH = re.compile(r"\[[^\]]*\]|\([^)]*\)|♪+|<[^>]+>|\{[^}]*\}")
_SPEAKER = re.compile(r"^\s*-?\s*[A-Z][A-Z0-9 .'\-]{1,30}:\s*")


def strip_for_translation(text: str) -> str:
    """Tira marcas de SDH ([música], (risos)), nomes de quem fala em maiúsculas e tags de estilo."""
    text = _SDH.sub(" ", text)
    text = _SPEAKER.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" -")


def translate_cues(cues, src_lang: str, model: Model, title: str = "", reviewer: Model | None = None,
                   progress=None, should_stop=lambda: False, base: str = OLLAMA):
    """Traduz uma legenda (lista de Cue de transcribe.py) mantendo os tempos. Falas só de efeito somem."""
    from .transcribe import Cue
    kept = [(c, strip_for_translation(c.text)) for c in cues]
    kept = [(c, t) for c, t in kept if t]
    lines = [t for _, t in kept]
    share = 0.6 if reviewer else 1.0
    out = translate_lines(lines, src_lang, model, title=title, should_stop=should_stop, base=base,
                          progress=(lambda f: progress(f * share)) if progress else None)
    if reviewer is not None:
        unload(model, base)
        out, _ = review(lines, out, reviewer, title=title, should_stop=should_stop, base=base,
                        progress=(lambda f: progress(share + f * (1 - share))) if progress else None)
        unload(reviewer, base)
    else:
        unload(model, base)
    return [Cue(c.start, c.end, t) for (c, _), t in zip(kept, out)]
