"""Gera legenda a partir do áudio com o whisper.cpp (whisper-cli), na placa de vídeo via Vulkan.

Medido no Nora Vidal S03E05 (44,7 min, áudio 5.1) × legenda oficial, modelo large-v3-turbo na
RX 7600: 95% das palavras, início das falas a 0,25 s (mediana), ~50 s por episódio. As opções:
- só o canal central no 5.1/7.1 (onde ficam os diálogos; a música atrapalha o reconhecimento);
- -mc 0: não reaproveita o texto anterior (é o que faz o Whisper entrar em laço repetindo a frase);
- depois, limpeza: falas repetidas seguidas, "Thank you." inventado em música/créditos, falas vazias,
  pedaços curtos ("it.") emendados na fala anterior.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .i18n import tr
from .plan import Track
from .probe import MediaInfo

MODEL_NAME = "ggml-large-v3-turbo.bin"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + MODEL_NAME
MODEL_SIZE = 1_624_555_275
# O large-v3 (o turbo não faz isso) ouve hindi e já escreve em inglês. Medido em 2 trechos de 20 min × legenda pt oficial (chrF):
# 31,1 → 47,9 e 28,0 → 43,8. Em japonês, chinês e coreano empata com o caminho comum: não compensa.
ENGLISH_MODEL = "ggml-large-v3-q5_0.bin"
HEARS_ENGLISH = {"hin"}

from .spoken import TO_WHISPER as WHISPER_LANG      # chave da interface → código de idioma do Whisper

# Código no nome do arquivo da transcrição ("… [transcrição].ja.srt"); onde o código de 2 letras do whisper confundiria
# (".hi" é SDH no nome de legenda), vai a chave do app (".hin").
_SHORT_OK = {"eng", "jpn", "pt-br", "pt-pt", "por", "spa", "es-419", "fre", "ger", "ita", "kor", "chi", "rus"}


def transcript_code(key: str) -> str:
    return WHISPER_LANG.get(key, "und") if key in _SHORT_OK or key == "und" else key


# Frases que o Whisper inventa em música, silêncio e créditos: só saem quando se repetem ou estão nos créditos
HALLUCINATIONS = {
    "thank you", "thank you very much", "thanks for watching", "thank you for watching", "please subscribe",
    "subtitles by the amara org community", "you", "bye", "obrigado", "obrigada", "legendas pela comunidade amara org",
    "ご視聴ありがとうございました", "お疲れ様でした", "次回予告", "谢谢观看", "谢谢", "감사합니다", "시청해주셔서 감사합니다",
    "gracias", "merci", "danke", "grazie", "спасибо",
}
# ... e estas nunca são fala de verdade num filme (agradecimento de canal, crédito de legendador): saem sempre
ALWAYS_FAKE = re.compile(
    r"amara\W*org|thanks? (?:you )?for watching|please subscribe|like and subscribe|ご視聴ありがとうございました|"
    r"チャンネル登録|字幕由|字幕提供|请不吝点赞|點贊|시청해\s*주셔서|"
    r"优优独播剧场|YoYo Television Series|Television Series Exclusive|"     # marca d'água de site chinês, em música e silêncio
    r"sous-titr|untertitel (?:im auftrag|der|von)|sottotitoli (?:creati|a cura)|subt[ií]tulos (?:realizados|por)|"
    r"gracias por ver|merci d.avoir regard|danke f[üu]rs zuschauen|grazie per la visione|"
    r"субтитры (?:сделал|создавал|подготовил)|редактор субтитров", re.I)


class TranscribeError(RuntimeError):
    pass


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(base) / "apposoflix"


def _dev_build() -> Path:
    return Path(__file__).resolve().parent.parent / "build" / "whisper.cpp"


def find_whisper() -> Path | None:
    """whisper-cli: variável APPOSOFLIX_WHISPER, Flatpak (/app/bin), PATH, ou a compilação do código-fonte."""
    candidates = [os.environ.get("APPOSOFLIX_WHISPER", ""), "/app/bin/whisper-cli", shutil.which("whisper-cli") or "",
                  str(data_dir() / "whisper-cli"), str(_dev_build() / "build/bin/whisper-cli")]
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return Path(c)
    return None


def find_model(name: str = MODEL_NAME) -> Path | None:
    # no Flatpak, data_dir() fica dentro de ~/.var/app; o modelo baixado fora dele também serve (mesma pasta pessoal)
    from .extras import EXTRAS
    size = next((e.size for e in EXTRAS.values() if e.file == name), MODEL_SIZE)
    for d in (data_dir() / "modelos", Path.home() / ".local/share/apposoflix/modelos", _dev_build() / "models"):
        p = d / name
        if p.is_file() and p.stat().st_size > size * 0.9:
            return p
    return None


def download_model(progress=None, should_stop=lambda: False) -> Path:
    """Baixa o modelo (1,6 GB) do repositório oficial do whisper.cpp no Hugging Face."""
    import urllib.request
    from . import __version__
    dest = data_dir() / "modelos" / MODEL_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": f"ApposoFlix v{__version__}"})
    with urllib.request.urlopen(req, timeout=60) as r, part.open("wb") as f:
        total = int(r.headers.get("Content-Length") or MODEL_SIZE)
        done = 0
        while chunk := r.read(1 << 20):
            if should_stop():
                part.unlink(missing_ok=True)
                raise TranscribeError(tr("download cancelado"))
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done / total)
    if part.stat().st_size < MODEL_SIZE * 0.9:
        part.unlink(missing_ok=True)
        raise TranscribeError(tr("o download do modelo veio incompleto"))
    part.replace(dest)
    return dest


def fix_ells(text: str) -> str:
    """O large-v3 às vezes escreve "l" no lugar do "I" ("lf", "lt", "l'd"), vício de legendas lidas por OCR."""
    return re.sub(r"(?<![\w'’])l(?=(?:[fnst]|['’](?:d|m|ll|ve))?(?![\w'’]))", "I", text)


def english_model(lang: str) -> Path | None:
    """O modelo extra que transcreve esse idioma direto em inglês (só se ajuda nele e está instalado)."""
    return find_model(ENGLISH_MODEL) if lang in HEARS_ENGLISH else None


def pick_audio(tracks: list[Track]) -> Track | None:
    """Áudio a transcrever: o original (de preferência não português, já que a ideia é traduzir), mantido."""
    audios = [t for t in tracks if t.kind == "audio" and t.donor is None]
    if not audios:
        return None
    kept = [t for t in audios if t.keep] or audios
    talk = [t for t in kept if not _COMMENTARY.search(f"{t.title} {t.orig_title}")] or kept
    original = [t for t in talk if t.language not in ("pt-br", "pt-pt", "por")]
    return (original or talk)[0]


_COMMENTARY = re.compile(r"comment|coment[aá]r|director|diretor", re.I)


# ---------------------------------------------------------------- limpeza

@dataclass
class Cue:
    start: float
    end: float
    text: str


def _ts(text: str) -> float:
    h, m, s = text.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _fmt(t: float) -> str:
    ms = int(round(t * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(text: str) -> list[Cue]:
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        a, b = lines[idx].split("-->")[:2]
        try:
            out.append(Cue(_ts(a), _ts(b.split()[0]), " ".join(l.strip() for l in lines[idx + 1:]).strip()))
        except (ValueError, IndexError):
            continue
    return out


def write_srt(cues: list[Cue]) -> str:
    return "\n".join(f"{i}\n{_fmt(c.start)} --> {_fmt(c.end)}\n{c.text}\n" for i, c in enumerate(cues, 1))


def _norm(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def _one_word(text: str) -> bool:
    words = _norm(text).split()
    if len(words) != 1:
        return False
    w = words[0]
    return len(w) <= 6 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", w) else True


def clean(cues: list[Cue], duration: float = 0.0) -> list[Cue]:
    # 1. vazias e só pontuação
    cues = [Cue(c.start, c.end, re.sub(r"^\s*-\s*", "", c.text).strip()) for c in cues]
    cues = [c for c in cues if _norm(c.text)]
    # 2. laços: a mesma fala repetida em seguida fica uma vez só
    out: list[Cue] = []
    last_end = 0.0           # fim da última repetição vista (o laço pode durar minutos)
    for c in cues:
        if out and _norm(c.text) == _norm(out[-1].text) and c.start - last_end < 10:
            last_end = c.end
            continue
        out.append(c)
        last_end = c.end
    # 3. frases inventadas: "Thank you." e afins quando aparecem soltas mais de uma vez ou nos créditos
    count: dict[str, int] = {}
    for c in out:
        count[_norm(c.text)] = count.get(_norm(c.text), 0) + 1
    end_zone = duration * 0.95 if duration else float("inf")
    out = [c for c in out if not (_norm(c.text) in HALLUCINATIONS and (count[_norm(c.text)] > 1 or c.start >= end_zone))]
    out = [c for c in out if not ALWAYS_FAKE.search(c.text)]
    # um "trecho" de 15 s ou mais com uma palavra só é o Whisper dando nome à música ("次回予告", "Music")
    out = [c for c in out if not (c.end - c.start >= 15 and _one_word(c.text))]
    # 4. pedaços curtos sem maiúscula ("it.", "with") emendados na fala anterior
    merged: list[Cue] = []
    for c in out:
        words = c.text.split()
        if (merged and len(words) <= 2 and c.text[:1].islower() and c.start - merged[-1].end < 0.6
                and len(merged[-1].text) + len(c.text) <= 90):
            merged[-1] = Cue(merged[-1].start, c.end, merged[-1].text + " " + c.text)
        else:
            merged.append(c)
    # 5. fala longa demais na tela (o Whisper às vezes estica até a próxima): no máximo 7 s
    for c in merged:
        if c.end - c.start > 7:
            c.end = c.start + max(2.0, min(7.0, 0.08 * len(c.text) + 1.0))
    return merged


# ---------------------------------------------------------------- transcrição

def spoken_language(info: MediaInfo, audio: Track, should_stop=lambda: False) -> str:
    """Idioma a pedir ao whisper: o marcado no áudio; sem marca, o que já se ouviu nele ou, se não, ouve agora (~6 s).
    O "auto" do whisper decide pelos primeiros 30 s, que costumam ser a abertura com música; "" = não deu para saber."""
    if audio.language in WHISPER_LANG:
        return audio.language
    if audio.heard:
        return audio.heard
    from .spoken import detect
    try:
        guess = detect(info, audio, should_stop=should_stop)
    except Exception:  # noqa: BLE001 — sem o idioma, o whisper tenta sozinho ("auto")
        return ""
    return guess.language if guess else ""


def transcribe(info: MediaInfo, audio: Track, dest: Path, progress=None, should_stop=lambda: False,
               whisper: Path | None = None, model: Path | None = None, language: str = "", english: bool = False) -> Path:
    """english=True: o que se fala sai já em inglês (só o modelo de english_model() sabe fazer)."""
    whisper = whisper or find_whisper()
    model = model or find_model()
    if whisper is None:
        raise TranscribeError(tr("o whisper.cpp (whisper-cli) não foi encontrado"))
    if model is None:
        raise TranscribeError(tr("falta o modelo de transcrição (large-v3-turbo)"))
    lang = WHISPER_LANG.get(language or audio.language, "auto")
    with tempfile.TemporaryDirectory(prefix="apposoflix-whisper-") as d:
        wav = Path(d) / "audio.wav"
        af = "pan=mono|c0=FC," if audio.channels >= 6 else ""
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(info.path), "-map", f"0:{audio.stream}",
                            "-af", af + "aresample=16000", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise TranscribeError(r.stderr.strip()[-300:] or tr("não deu para extrair o áudio"))
        base = Path(d) / "saida"
        cmd = [str(whisper), "-m", str(model), "-f", str(wav), "-l", lang, "-osrt", "-of", str(base),
               "-ml", "60", "-sow", "-mc", "0", "-pp", "-np"] + (["-tr"] if english else [])
        with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) as proc:
            tail = []
            for line in proc.stderr:
                tail = (tail + [line])[-20:]
                m = re.search(r"progress\s*=\s*(\d+)%", line)
                if m and progress:
                    progress(int(m.group(1)) / 100)
                if should_stop():
                    proc.terminate()
                    proc.wait(10)
                    raise TranscribeError("cancelado")
            proc.wait()
        srt = base.with_suffix(".srt")
        if proc.returncode != 0 or not srt.exists():
            raise TranscribeError(tr("o whisper.cpp falhou: ") + "".join(tail)[-300:].strip())
        cues = clean(parse_srt(srt.read_text(encoding="utf-8", errors="replace")), info.duration)
        if english:
            for c in cues:
                c.text = fix_ells(c.text)
        if not cues:
            raise TranscribeError(tr("nenhuma fala reconhecida nesse áudio"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(write_srt(cues), encoding="utf-8")
    return dest


def transcribe_clips(info: MediaInfo, audio: Track, starts: list[float], span: float, progress=None, should_stop=lambda: False,
                     whisper: Path | None = None, model: Path | None = None, language: str = "") -> list[list[tuple[float, float]]]:
    """Tempos das falas (no tempo do vídeo) em trechos curtos do áudio, sem ouvir o resto: uma lista por trecho.
    Uma chamada só do whisper, com um arquivo por trecho (o modelo carrega uma vez)."""
    from concurrent.futures import ThreadPoolExecutor
    whisper, model = whisper or find_whisper(), model or find_model()
    if whisper is None or model is None:
        raise TranscribeError(tr("o whisper.cpp ou o modelo de transcrição não está instalado"))
    lang = WHISPER_LANG.get(language or audio.language, "auto")
    af = "pan=mono|c0=FC," if audio.channels >= 6 else ""
    with tempfile.TemporaryDirectory(prefix="apposoflix-trechos-") as d:
        files = [Path(d) / f"{i:03}.wav" for i in range(len(starts))]

        def cut(i):
            if not should_stop():
                subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{starts[i]:.3f}", "-t", f"{span:g}", "-i",
                                str(info.path), "-map", f"0:{audio.stream}", "-af", af + "aresample=16000", "-ac", "1",
                                "-c:a", "pcm_s16le", str(files[i])], capture_output=True)
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(cut, range(len(starts))))
        ready = [f for f in files if f.exists() and f.stat().st_size > 1000]
        if should_stop():
            raise TranscribeError("cancelado")
        if len(ready) < len(files) / 2:
            raise TranscribeError(tr("não deu para extrair o áudio"))
        cmd = [str(whisper), "-m", str(model)] + [x for f in ready for x in ("-f", str(f))] + \
              ["-l", lang, "-osrt", "-ml", "60", "-sow", "-mc", "0", "-np"]
        with open(Path(d) / "erros.txt", "w+") as errors, subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=errors) as proc:
            while proc.poll() is None:
                try:
                    proc.wait(0.25)
                except subprocess.TimeoutExpired:
                    pass
                if should_stop():
                    proc.terminate()
                    proc.wait(10)
                    raise TranscribeError("cancelado")
                if progress:
                    progress(sum(1 for _ in Path(d).glob("*.srt")) / len(ready))
            if proc.returncode != 0:
                errors.seek(0)
                raise TranscribeError(tr("o whisper.cpp falhou: ") + errors.read()[-300:].strip())
        heard = []
        for at, f in zip(starts, files):
            srt = Path(f"{f}.srt")
            cues = clean(parse_srt(srt.read_text(encoding="utf-8", errors="replace"))) if srt.exists() else []
            heard.append([(at + c.start, at + min(c.end, span)) for c in cues if c.start < span])
        return heard


def subtitle_cues(info: MediaInfo, track: Track, progress=None, should_stop=lambda: False) -> list[Cue]:
    """Falas (com texto) de uma legenda, de arquivo ou de dentro do vídeo. A de imagem (PGS) passa por OCR."""
    from .ocr import is_pgs, ocr_track
    if is_pgs(track):
        return ocr_track(info, track, progress, should_stop)
    from .naming import read_text
    from .plan import TEXT_SUB_CODECS
    if track.external:
        if track.path.suffix.lower() in (".srt", ".vtt"):
            return parse_srt(read_text(track.path, limit=50_000_000))
        src = track.path
        stream = 0
    else:
        if track.codec not in TEXT_SUB_CODECS:
            raise TranscribeError(tr("legenda de imagem não dá para traduzir (não é texto)"))
        src, stream = info.path, track.stream
    with tempfile.TemporaryDirectory(prefix="apposoflix-leg-") as d:
        dst = Path(d) / "faixa.srt"
        if not track.external:
            from .mkvindex import source
            src, stream = source(info, stream, d)
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", f"0:{stream}", str(dst)],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise TranscribeError(r.stderr.strip()[-200:] or tr("não deu para ler a legenda"))
        return parse_srt(dst.read_text(encoding="utf-8", errors="replace"))
