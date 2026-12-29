"""Idioma falado num áudio, pelo whisper.cpp: 6 trechos de 30 s espalhados pelo vídeo, conferidos pelo texto.

O palpite do whisper sozinho não basta: num anime antigo ele disse "coreano, 99%" e transcreveu o mesmo trecho em
japonês. Por isso cada trecho vale pelo TEXTO que saiu (a escrita: kana = japonês, hangul = coreano, só ideogramas =
chinês, devanágari = hindi…; nas línguas de letras latinas, as palavras mais comuns de cada uma) e só na falta dele
pelo palpite do whisper com probabilidade alta. Trecho só com música não vota. ~5 s por vídeo na RX 7600.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr
from .naming import portuguese_variant
from .plan import Track
from .probe import MediaInfo

SAMPLES = 6
SPAN = 30.0              # segundos por trecho (o que o whisper olha para dizer o idioma)
SURE_P = 0.8             # palpite do whisper que vale sem texto que confirme

# código do whisper → chave do app (ISO 639-2/B, como o MKV grava)
FROM_WHISPER = {
    "en": "eng", "ja": "jpn", "zh": "chi", "yue": "chi", "ko": "kor", "pt": "por", "es": "spa", "fr": "fre", "de": "ger",
    "it": "ita", "ru": "rus", "hi": "hin", "ar": "ara", "th": "tha", "vi": "vie", "id": "ind", "ms": "may", "tl": "fil",
    "pl": "pol", "tr": "tur", "nl": "dut", "sv": "swe", "no": "nor", "nn": "nor", "da": "dan", "fi": "fin", "uk": "ukr",
    "cs": "cze", "el": "gre", "he": "heb", "hu": "hun", "ro": "rum", "fa": "per", "ur": "urd", "bn": "ben", "ta": "tam",
    "te": "tel", "ca": "cat", "hr": "hrv", "sr": "srp", "bg": "bul", "sk": "slo", "sl": "slv", "et": "est", "lv": "lav",
    "lt": "lit", "is": "ice", "gl": "glg", "eu": "baq",
}
TO_WHISPER = {v: k for k, v in FROM_WHISPER.items() if k not in ("yue", "nn")}
TO_WHISPER.update({"pt-br": "pt", "pt-pt": "pt", "es-419": "es", "zho": "zh", "fra": "fr", "deu": "de", "tgl": "tl",
                   "nld": "nl", "ces": "cs", "ell": "el", "ron": "ro", "slk": "sk", "isl": "is", "fas": "fa", "msa": "ms",
                   "nob": "no", "eus": "eu"})

# escrita → idioma (o palpite do whisper desempata dentro da mesma escrita: russo × ucraniano, árabe × persa)
_SCRIPTS = (("kana", r"[\u3040-\u30ff]", "jpn"), ("hangul", r"[\uac00-\ud7af\u1100-\u11ff]", "kor"),
            ("han", r"[\u4e00-\u9fff]", "chi"), ("devanagari", r"[\u0900-\u097f]", "hin"),
            ("arabic", r"[\u0600-\u06ff]", "ara"), ("thai", r"[\u0e00-\u0e7f]", "tha"),
            ("hebrew", r"[\u0590-\u05ff]", "heb"), ("greek", r"[\u0370-\u03ff]", "gre"),
            ("cyrillic", r"[\u0400-\u04ff]", "rus"))
_SAME_SCRIPT = {"cyrillic": {"rus", "ukr", "bul", "srp"}, "arabic": {"ara", "per", "urd"}, "devanagari": {"hin"}}

# palavras curtas e muito frequentes (fala transcrita: poucas palavras por trecho, então listas pequenas e certeiras)
_COMMON = {
    "por": "não você está isso então também muito obrigado ele ela já aqui agora nós vocês pra tá né mas uma com que "
           "porque estou tudo nada sim meu minha onde quem vou vai é eu",
    "eng": "the you and what this that with have not your are was for just don't know it's i'm we they there here yes "
           "all can will is of to",
    "spa": "que usted está esto pero muy gracias aquí ahora nosotros también sí bueno ella él tengo vamos hay qué cómo "
           "dónde nada todo es yo la el los",
    "fre": "les vous est pas c'est je suis une avec mais oui très merci ici maintenant nous aussi bien tout rien le la "
           "et un il elle",
    "ita": "che non sono è questo grazie anche molto qui adesso cosa perché sì io tu lui lei bene tutto niente il di "
           "un una",
    "ger": "nicht ist und ich das die der sie wir ja nein danke hier jetzt auch sehr was warum gut alles nichts ein "
           "eine du er",
    "dut": "het een niet ik je dat wat is van en maar hij zij we zijn hier nu ook goed alles niets",
    "pol": "nie jest to że się co jak tak ale mnie ja ty on ona my tu teraz już dobrze wszystko nic",
    "tur": "bir bu ne ve için ama çok ben sen o biz evet hayır şimdi burada değil var yok mi",
    "ind": "yang tidak ini itu dan aku kamu dia kita apa ada saya akan sudah di ke dari bisa",
    "vie": "không là của tôi bạn này có một và được anh em đã cái gì",
    "swe": "det är inte jag du och att som en på har vad här nu också bra allt inget",
}
_WORDS = {lang: set(w.split()) for lang, w in _COMMON.items()}


@dataclass
class Guess:
    language: str            # chave do app ("jpn", "kor"…)
    sure: bool               # a maioria clara dos trechos com fala concorda
    votes: int               # trechos que concordam
    heard: int               # trechos em que deu para saber
    detail: str = ""         # para o registro: "jpn×5 kor×1"
    variant: str = ""        # português: "pt-br" ou "pt-pt", se as falas provam


def language_of_text(text: str, whisper_code: str = "") -> str:
    """Idioma pelo texto transcrito; "" se não der para saber."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 6:
        return ""
    hint = FROM_WHISPER.get(whisper_code, "")
    counts = {name: len(re.findall(pat, text)) for name, pat, _ in _SCRIPTS}
    if counts["kana"] >= 2:
        return "jpn"
    if counts["hangul"] >= 3:
        return "kor"
    if counts["han"] >= 4:
        return "jpn" if hint == "jpn" and counts["kana"] else "chi"
    for name, _, lang in _SCRIPTS[3:]:
        if counts[name] >= len(letters) * 0.5:
            return hint if hint in _SAME_SCRIPT.get(name, ()) else lang
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", text.lower())
    if len(words) < 5:
        return ""
    score = {lang: sum(w in common for w in words) for lang, common in _WORDS.items()}
    best = max(score, key=score.get)
    ranked = sorted(score.values(), reverse=True)
    if ranked[0] >= 3 and ranked[0] >= 1.5 * ranked[1]:
        return best
    if hint and hint not in _WORDS and hint not in {lang for _, _, lang in _SCRIPTS}:
        return hint                    # língua latina que as listas não cobrem (romeno, finlandês…): o whisper diz
    return ""


def decide(windows: list[tuple[str, float, str]], expect: str = "") -> Guess | None:
    """windows = [(código do whisper, probabilidade, texto)] → o idioma, se der para dizer.

    Texto numa escrita própria (kana, hangul, árabe…) é prova forte. Texto em letras latinas, não: quando não entende
    a fala, o whisper às vezes escreve uma "tradução" em inglês ("I'll see you next time." sobre uma fala em árabe), e
    por isso esse voto só vale com o palpite dele, para o mesmo idioma, com probabilidade boa."""
    votes, strong = [], Counter()
    for code, p, text in windows:
        text = without_inventions(text)
        lang = language_of_text(text, code)
        own_script = bool(lang) and _script(text) != "latin"
        if not lang and p >= SURE_P and code in FROM_WHISPER and len(text.strip()) >= 4:
            lang = FROM_WHISPER[code]
        if not lang:
            continue
        votes.append(lang)
        if own_script or _strong(lang, code, p, text):
            strong[lang] += 1
    if not votes:
        return None
    (best, n), = Counter(votes).most_common(1)
    detail = " ".join(f"{k}×{v}" for k, v in Counter(votes).most_common())
    variant = (portuguese_variant(" ".join(text for _, _, text in windows)) or "") if "por" in (best, expect) else ""
    if expect and strong[expect] and not (set(strong) - {expect}):
        # a pasta é deste idioma, um trecho prova isso e os votos contrários são fracos (o inglês que o whisper escreve
        # quando não entende a fala): vale o da pasta
        return Guess(expect, True, Counter(votes)[expect], len(votes), detail, variant)
    if n < 2 and len(windows) > 1 and expect != best:
        # um trecho só com fala (episódio quase todo música): palpite, se nada diz outra coisa
        return Guess(best, False, n, len(votes), detail, variant) if strong[best] and len(votes) == 1 else None
    need = 3 if len(windows) >= 4 else min(2, len(windows))
    if expect == best and not (set(strong) - {best}):
        need = 1                       # a pasta toda é deste idioma e nada aqui diz outra coisa (episódio com muita música)
    return Guess(best, strong[best] >= need and n >= 0.75 * len(votes), n, len(votes), detail, variant)


STRONG_P = 0.75
STRONG_EN = 0.9           # inglês é o que o whisper escreve quando não entende a fala: precisa de mais certeza


def _strong(lang: str, code: str, p: float, text: str) -> bool:
    if _script(text) != "latin":
        return True
    return FROM_WHISPER.get(code) == lang and p >= (STRONG_EN if lang == "eng" else STRONG_P)


def _script(text: str) -> str:
    for name, pat, _ in _SCRIPTS:
        if len(re.findall(pat, text)) >= 2:
            return name
    return "latin"


def _windows(duration: float, n: int = SAMPLES) -> list[float]:
    """Inícios dos trechos, entre 8% e 92% do vídeo (fora a abertura e os créditos)."""
    if duration <= SPAN * 1.5:
        return [0.0]
    lo, hi = duration * 0.08, max(duration * 0.08, duration * 0.92 - SPAN)
    if n == 1:
        return [lo]
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


_DETECTED = re.compile(r"auto-detected language: (\w+) \(p = ([\d.]+)\)")
BATCH = 16                # vídeos por chamada do whisper (o modelo carrega uma vez: ~1 s a menos por vídeo)
FIRST = (1, 3, 5)         # 1ª rodada: 3 dos 6 trechos; os outros só para quem ficou em dúvida
SECOND = (0, 2, 4)


def _extract(info: MediaInfo, audio: Track, at: float, wav: Path) -> bool:
    af = "pan=mono|c0=FC," if audio.channels >= 6 else ""
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{at:.2f}", "-t", str(SPAN), "-i", str(info.path),
                        "-map", f"0:{audio.stream}", "-af", af + "aresample=16000", "-ac", "1", "-ar", "16000",
                        "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, timeout=120)
    return r.returncode == 0 and wav.exists() and wav.stat().st_size > 32_000


CLIP = 10.0               # segundos de cada trecho que o whisper ouve
CONTEXT = 512             # contexto do modelo para 10 s de áudio (1500 = 30 s)


def _speech_clip(wav: Path, out: Path, seconds: float = CLIP) -> float:
    """Dos 30 s lidos, os 10 s com mais cara de fala: energia na faixa da voz (300–3400 Hz) que sobe e desce no ritmo das
    sílabas. Música contínua e silêncio dão nota baixa. Grava o recorte em out e devolve a nota (para ouvir os melhores
    trechos primeiro)."""
    import wave
    import numpy as np
    with wave.open(str(wav)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    hop, win = rate // 100, rate // 40
    n = (len(x) - win) // hop
    size = int(seconds * rate)
    if n < 100:
        start, score = 0, 0.0
    else:
        frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop][:n] * np.hanning(win)
        spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
        freqs = np.fft.rfftfreq(win, 1 / rate)
        band = spec[:, (freqs >= 300) & (freqs <= 3400)].sum(1)
        share = band / (spec.sum(1) + 1e-12)
        env = np.log(band + 1e-12)
        flux = np.abs(np.diff(env, prepend=env[0])) * share
        flux[band < band.max() * 1e-4] = 0            # silêncio: o log do quase-nada oscila e pareceria fala
        k = int(seconds * 100)
        if n <= k:
            start, score = 0, float(flux.mean())
        else:
            sums = np.convolve(flux, np.ones(k), "valid")
            best = int(np.argmax(sums))
            start, score = best * hop, float(sums[best] / k)
    clip = (x[start:start + size] * 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(clip.tobytes())
    return score


def _hear(whisper: Path, model: Path, files: list[Path], should_stop) -> list[tuple[str, float, str]] | None:
    """Uma chamada do whisper para todos os trechos: [(código, probabilidade, texto)] na ordem dos arquivos."""
    from .transcribe import TranscribeError
    # trecho de 10 s, contexto do modelo reduzido para 10 s (-ac 512) e decodificação simples: ~0,27 s por trecho em vez
    # de ~0,7 s, com o mesmo texto nas falas (medido num anime de verdade)
    cmd = [str(whisper), "-m", str(model), "-l", "auto", "-otxt", "-nt", "-mc", "0", "-bs", "1", "-bo", "1", "-ac", str(CONTEXT)]
    for f in files:
        cmd += ["-f", str(f)]
    found = []
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) as proc:
        for line in proc.stderr:
            m = _DETECTED.search(line)
            if m:
                found.append((m.group(1), float(m.group(2))))
            if should_stop():
                proc.terminate()
                proc.wait(10)
                return None
        proc.wait()
    if proc.returncode != 0 or len(found) < len(files):
        raise TranscribeError(tr("o whisper.cpp falhou ao ouvir o áudio"))
    out = []
    for f, (code, p) in zip(files, found):
        txt = Path(str(f) + ".txt")
        out.append((code, p, txt.read_text(encoding="utf-8", errors="replace") if txt.exists() else ""))
    return out


def _votes(windows) -> tuple[Counter, Counter]:
    """(todos os votos, votos fortes) dos trechos ouvidos; trecho mudo ou só com música não vota."""
    votes, strong = Counter(), Counter()
    for code, p, text in windows:
        text = without_inventions(text)
        lang = language_of_text(text, code)
        if not lang:
            continue
        votes[lang] += 1
        if _strong(lang, code, p, text):
            strong[lang] += 1
    return votes, strong


def _settled(windows, expect: str = "") -> Guess | None:
    """Dá para parar já? Nenhum voto contra e votos fortes bastantes: 2, ou 1 que confirma o idioma da pasta."""
    votes, strong = _votes(windows)
    if len(votes) != 1:
        return None
    (lang, n), = votes.items()
    if strong[lang] >= 2 or (expect == lang and strong[lang] >= 1):
        return Guess(lang, True, n, n, f"{lang}×{n}")
    return None


def detect_many(jobs, whisper: Path | None = None, model: Path | None = None, should_stop=lambda _i: False,
                found=lambda _i, _g: None, same: list | None = None) -> None:
    """Idioma de vários áudios [(MediaInfo, Track)], com o mínimo de whisper:
    - trechos de vários vídeos numa chamada só (o modelo carrega uma vez: ~1 s por chamada);
    - 3 trechos primeiro; só quem fica em dúvida ouve os outros;
    - same[i] = grupo (a pasta): o primeiro vídeo de cada grupo é ouvido antes; com ele certo, os outros começam por
      1 trecho, e basta se ele confirma.
    found(i, Guess | None) é chamada para cada um assim que se sabe. Temporada de 13 episódios: ~65 s → ~14 s."""
    from concurrent.futures import ThreadPoolExecutor
    from .transcribe import TranscribeError, find_model, find_whisper
    whisper = whisper or find_whisper()
    model = model or find_model()
    if whisper is None or model is None:
        raise TranscribeError(tr("o whisper.cpp ou o modelo de transcrição não está instalado"))
    same = same or list(range(len(jobs)))
    known: dict = {}                           # grupo → idioma certo
    hint: dict = {}                            # grupo → palpite (só para começar os outros com 1 trecho)
    doubtful: list[int] = []
    heard: dict[int, list] = {i: [] for i in range(len(jobs))}
    starts = {i: _windows(info.duration or 0.0) for i, (info, _) in enumerate(jobs)}
    leaders = list({same[i]: i for i in reversed(range(len(jobs)))}.values())
    rest = [i for i in range(len(jobs)) if i not in leaders]
    batches = [leaders[k:k + BATCH] for k in range(0, len(leaders), BATCH)] + \
              [rest[k:k + BATCH] for k in range(0, len(rest), BATCH)]
    with tempfile.TemporaryDirectory(prefix="apposoflix-idioma-") as d, ThreadPoolExecutor(8) as pool:
        def prepare(w):
            i, k = w
            raw, clip = Path(d) / f"{i}_{k}.wav", Path(d) / f"{i}_{k}_fala.wav"
            if not _extract(*jobs[i], starts[i][k], raw):
                return None
            score = _speech_clip(raw, clip)
            raw.unlink(missing_ok=True)
            return score, clip
        for batch in batches:
            batch = [i for i in batch if not should_stop(i)]
            if not batch:
                continue
            ready: dict[int, list] = {i: [] for i in batch}        # (nota de fala, recorte) ainda não ouvidos
            later = {i: [k for k in SECOND if k < len(starts[i])] for i in batch}

            def read(which):                                       # lê os trechos pedidos, todos ao mesmo tempo
                wanted = [(i, k) for i in which for k in (FIRST if not ready[i] and not heard[i] else later.pop(i, []))
                          if k < len(starts[i])] if which else []
                for (i, _), got in zip(wanted, pool.map(prepare, wanted)):
                    if got is not None:
                        ready[i].append(got)
                for i in which:
                    ready[i].sort(key=lambda x: -x[0])
            read(batch)                                            # 3 trechos de cada; os outros 3 só se precisar
            order = {i: [c for _, c in ready[i]] for i in batch}
            for round_ in (1, 2, 3):
                if round_ > 1:
                    read([i for i in batch if i in later])
                    order = {i: [c for _, c in ready[i]] for i in batch}
                take = {i: (1 if same[i] in known or same[i] in hint else 3) if round_ == 1 else 2 if round_ == 2
                        else len(order[i]) for i in batch}
                files = []
                for i in batch:
                    files += [(i, f) for f in order[i][:take[i]]]
                    ready[i] = ready[i][take[i]:]
                if all(should_stop(i) for i in batch):
                    return
                result = _hear(whisper, model, [f for _, f in files], lambda: all(should_stop(i) for i in batch)) if files else []
                if result is None:
                    return
                for (i, _), r in zip(files, result):
                    heard[i].append(r)
                left = []
                for i in batch:
                    expect = known.get(same[i], "") or hint.get(same[i], "")
                    guess = _settled(heard[i], expect)
                    if guess is None and order[i] and round_ < 3:
                        left.append(i)
                        continue
                    if guess is None:
                        guess = decide(heard[i], expect)
                    if guess is not None and guess.sure:
                        known[same[i]] = guess.language
                    elif guess is not None and not (set(_votes(heard[i])[0]) - {guess.language}):
                        hint.setdefault(same[i], guess.language)       # palpite: os outros ainda confirmam cada um
                    if guess is None or not guess.sure:
                        doubtful.append(i)
                    else:
                        found(i, guess)
                batch = left
                if not batch:
                    break
        # quem ficou em dúvida: de novo, agora sabendo o idioma que a pasta confirmou
        for i in doubtful:
            found(i, decide(heard[i], known.get(same[i], "")) if heard[i] else None)


def without_inventions(text: str) -> str:
    """Tira do trecho o que o whisper inventa em música e silêncio ("ご視聴ありがとうございました" num áudio em inglês)."""
    from .transcribe import ALWAYS_FAKE, HALLUCINATIONS, _norm
    lines = [l for l in text.splitlines() if l.strip() and not ALWAYS_FAKE.search(l) and _norm(l) not in HALLUCINATIONS]
    return "\n".join(lines)


def detect(info: MediaInfo, audio: Track, whisper: Path | None = None, model: Path | None = None,
           should_stop=lambda: False) -> Guess | None:
    got = []
    detect_many([(info, audio)], whisper, model, lambda _i: should_stop(), lambda _i, g: got.append(g))
    return got[0] if got else None
