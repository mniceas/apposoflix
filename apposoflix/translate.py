"""Tradução de legendas com um modelo local (Ollama), com contexto.

O que ajuda o modelo (medido no Harbor Street S03E08, ver CLAUDE.md):
- frases inteiras: a frase cortada em duas ou três legendas é traduzida de uma vez e depois repartida;
- quem fala ("ANNA:" das legendas SDH) e, se informado, o elenco com o gênero de cada personagem (nunca do TMDB: os
  termos dele proíbem o uso com IA);
- as falas anteriores já traduzidas.

As falas vão em lotes numerados ("12: texto"), junto com as falas anteriores já traduzidas (para
manter nomes, tratamento e tom). O modelo devolve o lote numerado; se faltar ou sobrar linha, o lote
é repetido em pedaços menores, e no limite fala por fala. Nunca troca a ordem nem os tempos.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .i18n import tr

OLLAMA = "http://127.0.0.1:11434"
TIMEOUT = 600
FAST, BEST = "translategemma:4b", "translategemma:12b"      # ~2 e ~12 min por episódio numa RX 7600 (8 GB)

LANG_NAMES = {"eng": ("English", "en"), "jpn": ("Japanese", "ja"), "spa": ("Spanish", "es"), "es-419": ("Spanish", "es"),
              "fre": ("French", "fr"), "ger": ("German", "de"), "ita": ("Italian", "it"), "kor": ("Korean", "ko"),
              "chi": ("Chinese", "zh"), "rus": ("Russian", "ru"), "pt-pt": ("Portuguese", "pt-PT"), "hin": ("Hindi", "hi"),
              "ara": ("Arabic", "ar"), "tur": ("Turkish", "tr"), "pol": ("Polish", "pl"), "dut": ("Dutch", "nl"),
              "swe": ("Swedish", "sv"), "ukr": ("Ukrainian", "uk"), "tha": ("Thai", "th"), "vie": ("Vietnamese", "vi"),
              "ind": ("Indonesian", "id"), "heb": ("Hebrew", "he"), "gre": ("Greek", "el"), "cze": ("Czech", "cs"),
              "hun": ("Hungarian", "hu"), "rum": ("Romanian", "ro"), "dan": ("Danish", "da"), "nor": ("Norwegian", "no"),
              "fin": ("Finnish", "fi"), "per": ("Persian", "fa"), "may": ("Malay", "ms"), "fil": ("Filipino", "fil"),
              "cat": ("Catalan", "ca"), "und": ("", "")}
# Línguas próximas do português: a tradução vai direto. As outras passam pelo inglês antes. Medido (transcrição do áudio ×
# legenda brasileira oficial, chrF por minuto): japonês 34,5 → 35,6 e 32,6 → 37,8; chinês 28,8 → 35,1. Direto, o modelo
# repartia mal a frase entre as falas (o japonês quase não tem pontuação) e trocava o sentido.
DIRECT = {"eng", "spa", "es-419", "fre", "ita", "cat", "glg", "rum", "pt-pt", "por", "pt-br", "und", ""}


def via_english(src_lang: str) -> bool:
    return src_lang not in DIRECT


PORTUGUESE = ("pt-br", "por")


def goal() -> str:
    """Idioma em que as traduções saem: "pt-br" ou "eng", os dois medidos. É o principal da pessoa; se for outro (espanhol, por
    exemplo), o primeiro dos dois que estiver na lista dela, senão inglês."""
    from .naming import PREFERRED
    return next(("eng" if k == "eng" else "pt-br" for k in PREFERRED if k in ("eng", *PORTUGUESE, "pt-pt")), "eng")


def serves_main() -> bool:
    """A tradução sai no idioma principal da pessoa?"""
    from .naming import is_main
    return is_main(goal())


def in_goal(language: str, target: str = "") -> bool:
    """Esta legenda já está no idioma para o qual se traduz?"""
    return language in (PORTUGUESE if (target or goal()) == "pt-br" else ("eng",))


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
            raise TranslateError(tr("o modelo não está instalado no Ollama ({0})", detail)) from e
        raise TranslateError(tr("Ollama respondeu com erro {0}: {1}", e.code, detail)) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TranslateError(tr("o Ollama não está rodando (no Konsole: sudo systemctl enable --now ollama)")) from e


# Modelos testados (medidas no CLAUDE.md): nome, tamanho em bytes, para que serve. O primeiro é o recomendado.
KNOWN_MODELS = ((FAST, 3_298_875_707, tr("Rápido: ~2 min/episódio")),
                (BEST, 8_109_827_612, tr("Melhor: ~12 min/episódio")),
                ("qwen3:8b", 5_225_388_164, tr("Opcional, só para revisar")))


def model_sizes(base: str = OLLAMA) -> dict[str, int] | None:
    """Modelos instalados e o tamanho de cada um; None = o Ollama não responde."""
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/api/tags"), timeout=5) as r:
            return {m["name"]: int(m.get("size") or 0) for m in json.loads(r.read()).get("models", [])}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def pull_model(name: str, progress=None, should_stop=lambda: False, base: str = OLLAMA) -> None:
    """Baixa um modelo pelo Ollama. Parado no meio, a próxima vez continua de onde estava."""
    req = urllib.request.Request(base + "/api/pull", data=json.dumps({"model": name, "stream": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    parts: dict[str, tuple[int, int]] = {}            # o modelo vem em vários arquivos
    ok = False
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            for line in r:
                if should_stop():
                    raise TranslateError("parado")
                d = json.loads(line or b"{}")
                if d.get("error"):
                    raise TranslateError(tr("o Ollama não conseguiu baixar: {0}", d['error']))
                if d.get("total") and d.get("digest"):
                    parts[d["digest"]] = (int(d.get("completed") or 0), int(d["total"]))
                    if progress:
                        # o primeiro arquivo é o modelo em si; os outros são pequenos
                        progress(sum(a for a, _ in parts.values()) / sum(b for _, b in parts.values()))
                ok = d.get("status") == "success"
    except urllib.error.HTTPError as e:
        raise TranslateError(tr("o Ollama respondeu com erro {0}: {1}", e.code, e.read().decode(errors='replace')[:200])) from e
    except (OSError, ValueError) as e:
        raise TranslateError(tr("a conexão com o Ollama caiu; instale de novo para continuar de onde parou")) from e
    if not ok:
        raise TranslateError(tr("o download não terminou; instale de novo para continuar de onde parou"))


def delete_model(name: str, base: str = OLLAMA) -> None:
    req = urllib.request.Request(base + "/api/delete", data=json.dumps({"model": name}).encode(),
                                 headers={"Content-Type": "application/json"}, method="DELETE")
    try:
        urllib.request.urlopen(req, timeout=60).close()
    except urllib.error.HTTPError as e:
        raise TranslateError(tr("o Ollama respondeu com erro {0}", e.code)) from e
    except OSError as e:
        raise TranslateError(tr("o Ollama não está respondendo")) from e


def usable_model(want: str, installed) -> str:
    """O modelo escolhido; se ele não está instalado e o leve está, o leve (que basta para traduzir)."""
    return FAST if want not in installed and FAST in installed else want


def installed_models(base: str = OLLAMA) -> list[str]:
    return list(model_sizes(base) or {})


def chat(model: Model, system: str, user: str, base: str = OLLAMA, think: bool = False) -> str:
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    body = {"model": model.name, "messages": messages, "stream": False,
            "options": {"temperature": 0.2, "num_ctx": 4096 if model.family == "translategemma" else 8192}, "keep_alive": "2m"}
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


# ---------------------------------------------------------------- contexto da obra

@dataclass
class Character:
    name: str
    gender: str = ""             # "f" | "m" | ""


@dataclass
class Scene:
    """O que se sabe da obra e do episódio, para o modelo acertar gênero, nomes e tom."""
    title: str = ""
    year: int | None = None
    overview: str = ""           # sinopse do episódio (ou do filme)
    characters: list[Character] = field(default_factory=list)
    glossary: list[str] = field(default_factory=list)    # nomes da série, das legendas pt de outros episódios (glossary.py)

    def known(self, name: str) -> Character | None:
        """"REID", "Tall Sarah", "Constable Grace" → personagem (só se não houver dúvida)."""
        words = _name_words(name)
        hits = [c for c in self.characters if words & _name_words(c.name)]
        if len(hits) > 1:       # Edgar Reed × Matilda Reed: o mais parecido; empate = o primeiro (mais importante)
            hits.sort(key=lambda c: -len(words & _name_words(c.name)) / len(words | _name_words(c.name)))
        return hits[0] if hits else None

    def mentioned(self, text: str) -> list[Character]:
        words = {w.lower() for w in re.findall(r"[A-Z][\w'’-]+|[A-Z]{2,}", text)}
        return [c for c in self.characters if words & _name_words(c.name)]

    def describe(self, text: str) -> str:
        head = []
        if self.title:
            head.append(f"Title: {self.title}" + (f" ({self.year})" if self.year else "") + ".")
        if self.overview:
            head.append(f"Story: {self.overview[:400]}")
        people = self.mentioned(text)[:12]
        who = [f"{c.name} ({'woman' if c.gender == 'f' else 'man'})" for c in people if c.gender]
        if who:
            head.append("Characters: " + ", ".join(who) + ".")
        return "\n".join(head)


_RANKS = {"mr", "mrs", "miss", "ms", "dr", "sir", "lady", "lord", "inspector", "detective", "sergeant", "constable",
          "captain", "the", "of", "asst", "commissioner", "det", "sgt", "insp", "jr", "voice", "self", "man", "woman"}


def _name_words(name: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{3,}", name.lower()) if w not in _RANKS}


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
                 context: list[tuple[str, str]], scene: Scene | None = None,
                 speakers: list[str] | None = None, target: str = "pt") -> tuple[str, str]:
    """(system, user). context = falas anteriores (original, tradução); speakers = quem diz cada fala.
    target "en": a primeira etapa das línguas distantes (japonês → inglês → português)."""
    name, code = LANG_NAMES.get(src_lang, ("", ""))
    if target == "en":
        return "", _english_prompt(name, code, lines, start, context, scene.glossary if scene else ())
    ctx = ""
    if scene is not None and scene.glossary:
        ctx += ("Names and terms used in this series (keep exactly these spellings, they are from the official Brazilian "
                "subtitles): " + "; ".join(scene.glossary) + ".\n\n")
    if scene is not None:
        about = scene.describe(" ".join([*lines, *(o for o, _ in context), *(speakers or [])]))
        if about:
            ctx += ("Background (do not translate; use it for names, gender agreement and tone):\n" + about + "\n")
    said = [(start + i, w) for i, w in enumerate(speakers or []) if w]
    if said:
        ctx += "Who speaks: " + "; ".join(f"{n} = {_who(w, scene)}" for n, w in said) + "\n"
    if ctx:
        ctx += "\n"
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


def _english_prompt(name: str, code: str, lines: list[str], start: int, context: list[tuple[str, str]],
                    glossary=()) -> str:
    from .glossary import romanized
    src = f"{name} ({code})" if name else "the source language"
    known = romanized(list(glossary))
    ctx = ("Names in this series (romanized): " + "; ".join(known) + ".\n\n") if known else ""
    ctx += ("Previous lines (context only, do not translate again):\n" + "\n".join(f"- {o}  →  {t}" for o, t in context)
           + "\n\n") if context else ""
    return (f"You are a professional {src} to English (en) translator. Your goal is to accurately convey the meaning and "
            f"nuances of the original text while adhering to English grammar, vocabulary, and cultural sensitivities. These "
            f"are subtitle lines; keep each numbered line as one numbered line with the same number.\nProduce only the "
            f"English translation, without any additional explanations or commentary. Please translate the following text "
            f"into English:\n\n\n" + ctx + _numbered(lines, start))


def _who(speaker: str, scene: Scene | None) -> str:
    c = scene.known(speaker) if scene else None
    if c is None:
        return speaker
    return c.name + (f" ({'woman' if c.gender == 'f' else 'man'})" if c.gender else "")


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
                    progress=None, should_stop=lambda: False, base: str = OLLAMA, scene: Scene | None = None,
                    speakers: list[str] | None = None, target: str = "pt") -> list[str]:
    out: list[str] = []
    i, size, calm = 0, batch, 0
    while i < len(lines):
        if should_stop():
            raise TranslateError("cancelado")
        chunk = lines[i:i + size]
        ctx = list(zip(lines[max(0, i - context):i], out[max(0, i - context):i]))
        who = speakers[i:i + size] if speakers else [""] * len(chunk)
        trouble: list = []                    # tamanhos dos lotes: negativo = errou a numeração, positivo = acertou
        out.extend(_translate_chunk(chunk, who, i + 1, src_lang, model, ctx, base, scene, target, trouble))
        i += len(chunk)
        # o modelo errou a numeração: os próximos lotes vão do tamanho que deu certo (senão cada um é refeito pela metade,
        # e um episódio difícil chegou a 600 chamadas); depois de 3 lotes sem erro, voltam a crescer
        if any(n < 0 for n in trouble):
            size, calm = max(2, max((n for n in trouble if n > 0), default=2)), 0
        else:
            calm += 1
            if calm >= 3:
                size, calm = min(batch, size * 2), 0
        if progress:
            progress(i / len(lines))
    return out


def _translate_chunk(chunk, who, start, src_lang, model, ctx, base, scene=None, target="pt", trouble=None) -> list[str]:
    system, user = build_prompt(model, src_lang, chunk, start, ctx, scene, who, target)
    parsed = parse_numbered(chat(model, system, user, base), start, len(chunk))
    if parsed is not None:
        if trouble is not None:
            trouble.append(len(chunk))
        return parsed
    if len(chunk) == 1:
        # uma fala só e o modelo não numerou: usa a resposta inteira, numa linha
        raw = chat(model, system, user, base)
        text = " ".join(_LINE.sub(r"\2", l).strip() for l in raw.splitlines() if l.strip())
        return [text or chunk[0]]
    if trouble is not None:
        trouble.append(-len(chunk))
    half = len(chunk) // 2
    first = _translate_chunk(chunk[:half], who[:half], start, src_lang, model, ctx, base, scene, target, trouble)
    ctx2 = (ctx + list(zip(chunk[:half], first)))[-4:]
    return first + _translate_chunk(chunk[half:], who[half:], start + half, src_lang, model, ctx2, base, scene, target, trouble)


# ---------------------------------------------------------------- revisão de contexto

REVIEW_SYSTEM = (
    "Você revisa legendas traduzidas para o português do Brasil. Recebe falas numeradas no formato "
    "\"N: original ⇒ tradução\". Corrija SÓ o que estiver errado considerando o contexto das falas vizinhas: "
    "gênero e número (quem fala com quem, personagem mulher/homem), pronome ambíguo (\"sua\" quando é "
    "\"dele/dela\"), nomes e lugares na forma usada no Brasil, sentido trocado, frase sem sentido, "
    "tradução literal que soa estranha. Não reescreva o que já está bom. Responda só com as linhas "
    "corrigidas, no formato \"N: tradução corrigida\". Se nada precisar mudar, responda OK."
)


def review(lines: list[str], draft: list[str], model: Model, window: int = 30, scene: Scene | None = None,
           progress=None, should_stop=lambda: False, base: str = OLLAMA, think: bool = False) -> tuple[list[str], int]:
    """Segunda passada: o modelo relê blocos (original ⇒ tradução) e devolve só as linhas a corrigir."""
    out = list(draft)
    changed = 0
    for i in range(0, len(lines), window):
        if should_stop():
            raise TranslateError("cancelado")
        block = "\n".join(f"{n + 1}: {lines[n]} ⇒ {out[n]}" for n in range(i, min(i + window, len(lines))))
        about = scene.describe(" ".join(lines[i:i + window])) if scene else ""
        head = about + "\n\n" if about else ""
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

_SDH = re.compile(r"\[[^\]]*\]|\([^)]*\)|（[^）]*）|［[^］]*］|♪+|<[^>]+>|\{[^}]*\}")
_SPEAKER = re.compile(r"^\s*-?\s*([A-Z][A-Z0-9 .'\-]{1,30}):\s*")
_DASH = re.compile(r"(?:^|\s)[-–—]\s*(?=\S)")
MAX_UNIT = 220           # letras: frase maior que isso não é emendada
MAX_LINE = 42            # letras por linha na tela


def strip_for_translation(text: str) -> str:
    """Tira marcas de SDH ([música], (risos)), nomes de quem fala em maiúsculas e tags de estilo."""
    return split_speaker(text)[1]


def split_speaker(text: str) -> tuple[str, str]:
    """(quem fala, fala limpa): "REID: Follow me." → ("Reed", "Follow me.")."""
    text = _SDH.sub(" ", text)
    m = _SPEAKER.match(text)
    if m:
        text = text[m.end():]
    return (m.group(1).strip().title() if m else ""), re.sub(r"\s+", " ", text).strip(" -")


def fix_known_slips(original: str, text: str) -> str:
    """Erros que o modelo repete e dá para corrigir com certeza olhando o original."""
    for name in re.findall(r"\bMiss ([A-Z][\w'-]+)", original):        # solteira: "Sra./senhora Hart" → "Srta. Hart"
        text = re.sub(rf"\b(?:[Ss]ra\.|[Ss]enhora|[Mm]iss) {re.escape(name)}\b", f"Srta. {name}", text)
        text = re.sub(rf"\b[Ss]enhorita {re.escape(name)}\b", f"Srta. {name}", text)
    return re.sub(r"(?<=\w)\([ao]s?\)", "", text)                     # "querido(a)" não existe em fala


@dataclass
class Piece:
    cue: int                 # legenda a que pertence
    text: str
    speaker: str = ""


def pieces_of(cues) -> list[Piece]:
    """Uma peça por fala; legenda com dois falantes ("- Oi. - Olá.") vira duas."""
    out = []
    for n, c in enumerate(cues):
        raw = _SDH.sub(" ", c.text).strip()
        parts = [raw]
        if re.match(r"[-–—]", raw):
            split = [p for p in re.split(r"(?:^|\n|(?<=[.!?…\"'])\s)\s*[-–—]\s*(?=\S)", raw) if p.strip()]
            parts = split or [raw]
        elif "\n" in raw and re.search(r"\n\s*[-–—]\s*\S", raw):       # "Fala um.\n- Fala dois."
            parts = [p for p in re.split(r"\n\s*[-–—]\s*(?=\S)", raw) if p.strip()]
        for p in parts:
            who, text = split_speaker(p)
            if re.search(r"\w", text):
                out.append(Piece(n, text, who))
    return out


_ENDS = re.compile(r"[.!?…:;][\"'”’)]*$")


def join_sentences(pieces: list[Piece], cues) -> list[list[Piece]]:
    """Agrupa as peças que são a mesma frase cortada em várias legendas."""
    units: list[list[Piece]] = []
    for p in pieces:
        last = units[-1][-1] if units else None
        if (last is not None and not p.speaker and p.cue == last.cue + 1
                and cues[p.cue].start - cues[last.cue].end < 1.5
                and (not _ENDS.search(last.text) or (last.text.endswith(("...", "…")) and p.text.startswith(("...", "…"))))
                and sum(len(q.text) for q in units[-1]) + len(p.text) <= MAX_UNIT and len(units[-1]) < 4):
            units[-1].append(p)
        else:
            units.append([p])
    return units


def share_out(text: str, weights: list[int]) -> list[str]:
    """Reparte a frase traduzida entre as legendas dela, na proporção do original, sem partir palavra."""
    words = text.split()
    if len(weights) == 1:
        return [text]
    if len(words) < len(weights):
        return [text] + [""] * (len(weights) - 1)
    total, out, at, done = sum(weights), [], 0, 0
    length = len(text)
    for k, w in enumerate(weights[:-1]):
        done += w
        goal = length * done / total
        best = None
        for cut in range(at + 1, len(words) - (len(weights) - k - 1) + 1):
            pos = len(" ".join(words[:cut]))
            bonus = 8 if words[cut - 1][-1] in ",;:.!?…" else 0          # de preferência depois da vírgula
            weak = 8 if words[cut - 1].lower() in _WEAK else 0           # e não depois de "de", "que", "o"
            cost = abs(pos - goal) - bonus + weak
            if best is None or cost < best[0]:
                best = (cost, cut)
        out.append(" ".join(words[at:best[1]]))
        at = best[1]
    return out + [" ".join(words[at:])]


_WEAK = set("a o as os um uma de da do das dos em no na nos nas e que com por para se ao à seu sua meu minha não "
            "the an of and to in on at for with that is are my your his her our their not i you we he she".split())


def wrap(text: str) -> str:
    """Até duas linhas equilibradas na tela."""
    if len(text) <= MAX_LINE or "\n" in text:
        return text
    words = text.split()
    cuts = range(1, len(words))
    if not cuts:
        return text
    best = min(cuts, key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:])))
               - (6 if words[k - 1][-1] in ",;:.!?…" else 0) + (6 if words[k - 1].lower() in _WEAK else 0))
    return " ".join(words[:best]) + "\n" + " ".join(words[best:])


def translate_cues(cues, src_lang: str, model: Model, scene: Scene | None = None, reviewer: Model | None = None,
                   progress=None, should_stop=lambda: False, base: str = OLLAMA, target: str = "pt"):
    """Traduz uma legenda (lista de Cue de transcribe.py) mantendo os tempos. Falas só de efeito somem. target: "pt" ou "en"."""
    from .transcribe import Cue
    if target == "en":
        reviewer = None                      # a revisão é feita em português
    elif via_english(src_lang):
        first = 0.45 if not reviewer else 0.35
        try:
            cues = to_english(cues, src_lang, model, should_stop=should_stop, base=base, scene=scene,
                              progress=(lambda f: progress(f * first)) if progress else None)
        except BaseException:
            unload(model, base)
            raise
        src_lang = "eng"
        if progress:
            outer = progress
            progress = lambda f: outer(first + f * (1 - first))      # noqa: E731
    pieces = pieces_of(cues)
    # para o inglês, fala por fala: a nota empata com a das frases inteiras (medido em 4 idiomas), e letra de música não se embaralha
    units = [[p] for p in pieces] if target == "en" else join_sentences(pieces, cues)
    lines = [re.sub(r"(?:\.\.\.|…)\s+(?:\.\.\.|…)\s*", " ", " ".join(p.text for p in u)) for u in units]
    who = [u[0].speaker for u in units]
    share = 0.6 if reviewer else 1.0
    try:
        out = translate_lines(lines, src_lang, model, scene=scene, speakers=who, should_stop=should_stop, base=base,
                              progress=(lambda f: progress(f * share)) if progress else None, target=target)
    finally:
        unload(model, base)
    if reviewer is not None:
        try:
            out, _ = review(lines, out, reviewer, scene=scene, should_stop=should_stop, base=base,
                            progress=(lambda f: progress(share + f * (1 - share))) if progress else None)
        finally:
            unload(reviewer, base)
    if target == "pt":
        out = [fix_known_slips(line, text) for line, text in zip(lines, out)]
    spoken: dict[int, list[str]] = {}
    for u, text in zip(units, out):
        for p, part in zip(u, share_out(text, [len(q.text) for q in u])):
            if part:
                spoken.setdefault(p.cue, []).append(part)
    return [Cue(cues[n].start, cues[n].end, wrap(parts[0]) if len(parts) == 1 else "\n".join(f"- {x}" for x in parts))
            for n, parts in sorted(spoken.items())]


def to_english(cues, src_lang: str, model: Model, progress=None, should_stop=lambda: False, base: str = OLLAMA,
               scene: Scene | None = None):
    """Primeira etapa das línguas distantes: fala por fala para o inglês (sem emendar: em japonês e chinês não dá para
    saber pela pontuação onde a frase termina). Mantém os tempos e quem fala."""
    from .transcribe import Cue
    pieces = pieces_of(cues)
    out = translate_lines([p.text for p in pieces], src_lang, model, target="en", should_stop=should_stop, base=base,
                          progress=progress, scene=scene)
    spoken: dict[int, list[str]] = {}
    for p, text in zip(pieces, out):
        spoken.setdefault(p.cue, []).append((f"{p.speaker.upper()}: " if p.speaker else "") + text)
    return [Cue(cues[n].start, cues[n].end, parts[0] if len(parts) == 1 else "\n".join(f"- {x}" for x in parts))
            for n, parts in sorted(spoken.items())]
