"""Sincronia automática de legendas.

Monta um sinal "tem fala agora?" a cada 10 ms e procura o deslocamento (e, se precisar, a
correção de taxa de quadros 23,976↔25) que melhor alinha a legenda com uma referência:
- outra legenda de texto que já está no vídeo (o mais preciso), ou
- o áudio: energia na faixa de voz; em 5.1/7.1 só o canal central, onde ficam os diálogos.

Corrige atraso constante e diferença de fps. Legenda de outra edição (cenas cortadas) não tem
deslocamento único: a confiança sai baixa e a interface avisa.
"""
from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .plan import TEXT_SUB_CODECS, Track
from .probe import MediaInfo
from .subshift import read_cues

RATE = 100          # amostras do sinal por segundo (10 ms)
MAX_SHIFT = 240     # procura até 4 min para cada lado
# fps comuns: 23,976 · 24 · 25 (PAL) · 29,97. Razão = quanto multiplicar os tempos da legenda.
SCALES = (1.0, 25 / 23.976, 23.976 / 25, 24 / 23.976, 23.976 / 24, 25 / 24, 24 / 25)


@dataclass
class SyncResult:
    offset: float        # segundos (+ atrasa)
    scale: float         # 1.0 = mesma taxa de quadros
    confidence: float    # pico da correlação em desvios-padrão (≥ 10 costuma ser certeiro)
    reference: str       # descrição da referência usada
    threshold: float = 8.0   # áudio: 8 · transcrição: 5,5 (medido no CyberSix: certo 6,2–6,8 × errado 3,4–3,9)

    @property
    def reliable(self) -> bool:
        return self.confidence >= self.threshold


class SyncError(RuntimeError):
    pass


def cue_signal(cues: list[tuple[float, float]], length: int, scale: float = 1.0) -> np.ndarray:
    sig = np.zeros(length, dtype=np.float32)
    for a, b in cues:
        i, j = int(a * scale * RATE), int(b * scale * RATE)
        if j > 0 and i < length:
            sig[max(i, 0):min(j, length)] = 1.0
    return sig


def track_cues(info: MediaInfo, track: Track, ffmpeg: str = "ffmpeg") -> list[tuple[float, float]]:
    """Falas (início, fim) de uma legenda de texto, de arquivo ou de dentro do vídeo (sem ajuste de tempo)."""
    if track.external:
        return read_cues(track.path)
    if track.codec not in TEXT_SUB_CODECS:
        raise SyncError("legenda de imagem não dá para ler como texto")
    with tempfile.TemporaryDirectory(prefix="apposoflix-sync-") as d:
        dst = Path(d) / f"faixa{TEXT_SUB_CODECS[track.codec]}"
        r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(info.path), "-map", f"0:{track.stream}",
                            str(dst)], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise SyncError(r.stderr.strip()[-200:] or "não deu para ler a legenda do vídeo")
        return read_cues(dst)


def speech_signal(info: MediaInfo, audio: Track, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Quanto de voz há a cada 10 ms no áudio (0–1), pelo canal central quando existe."""
    rate = 8000
    center = audio.channels >= 6
    af = ("pan=mono|c0=FC," if center else "") + "highpass=f=250,lowpass=f=3000"
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-i", str(info.path), "-map", f"0:{audio.stream}",
           "-af", af, "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=1800)
    if r.returncode != 0 or not r.stdout:
        raise SyncError(r.stderr.decode(errors="replace").strip()[-200:] or "não deu para ler o áudio")
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
    step = rate // RATE
    n = len(x) // step
    energy = np.log10((x[: n * step].reshape(n, step) ** 2).mean(axis=1) + 1.0)
    # Voz = acima de um limiar entre o "silêncio" e o "alto" deste áudio; suaviza 100 ms
    low, high = np.percentile(energy, 20), np.percentile(energy, 97)
    sig = np.clip((energy - (low + 0.35 * (high - low))) / max(high - low, 1e-6) * 4, 0, 1)
    kernel = np.ones(10, dtype=np.float32) / 10
    return np.convolve(sig, kernel, mode="same").astype(np.float32)


def _best_lag(ref: np.ndarray, sub: np.ndarray, max_shift: int) -> tuple[int, float]:
    """Deslocamento (em amostras; + = atrasar a legenda) com maior correlação e a sua força."""
    a = ref - ref.mean()
    b = sub - sub.mean()
    n = len(a) + len(b)
    size = 1 << (n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(a, size) * np.conj(np.fft.rfft(b, size)), size)
    # corr[k] = soma a[i+k]·b[i]  → k > 0: a fala aparece depois na referência → atrasar a legenda
    lags = np.concatenate([np.arange(0, max_shift + 1), np.arange(-max_shift, 0)])
    values = np.concatenate([corr[: max_shift + 1], corr[size - max_shift:]])
    i = int(np.argmax(values))
    spread = values.std() or 1.0
    return int(lags[i]), float((values[i] - values.mean()) / spread)


def find_offset(ref: np.ndarray, cues: list[tuple[float, float]], max_shift: float = MAX_SHIFT) -> tuple[float, float, float]:
    """(offset, scale, confiança) que melhor alinham as falas com o sinal de referência."""
    if len(cues) < 10:
        raise SyncError("legenda com poucas falas para sincronizar")
    best = None
    for scale in SCALES:
        sub = cue_signal(cues, len(ref), scale)
        lag, score = _best_lag(ref, sub, int(max_shift * RATE))
        if scale != 1.0:
            score *= 0.95       # só troca a taxa de quadros se ficar claramente melhor
        if best is None or score > best[2]:
            best = (lag / RATE, scale, score)
    offset, scale, score = best
    return round(offset, 2), scale, (score / 0.95 if scale != 1.0 else score)


def pick_reference(tracks: list[Track], target: Track) -> Track | None:
    """Melhor referência: legenda de texto do vídeo (completa, não forçada), senão um áudio.

    O áudio preferido é o de outro idioma que não o da legenda (legendas são feitas no tempo do
    áudio original; a dublagem às vezes tem outro ritmo).
    """
    subs = [t for t in tracks if t is not target and t.kind == "subtitle" and not t.external
            and t.codec in TEXT_SUB_CODECS and not t.forced]
    if subs:
        # a legenda do vídeo no mesmo idioma tende a ter as falas cortadas igual; senão a original/inglês
        subs.sort(key=lambda t: (t.language != target.language, t.language != "eng", t.sdh))
        return subs[0]
    audios = [t for t in tracks if t.kind == "audio"]
    if not audios:
        return None
    other = [t for t in audios if t.language[:2] != target.language[:2]]
    return (other or audios)[0]


def sync(info: MediaInfo, tracks: list[Track], target: Track, reference: Track | None = None,
         ffmpeg: str = "ffmpeg") -> SyncResult:
    reference = reference or pick_reference(tracks, target)
    if reference is None:
        raise SyncError("o vídeo não tem áudio nem outra legenda para comparar")
    cues = track_cues(info, target, ffmpeg)
    length = int(max(info.duration, max(b for _, b in cues) if cues else 0) * RATE) + 1
    if reference.kind == "subtitle":
        ref = cue_signal(track_cues(info, reference, ffmpeg), length)
        desc = f"legenda do vídeo ({reference.language}{', ' + reference.orig_title if reference.orig_title else ''})"
    else:
        ref = speech_signal(info, reference, ffmpeg)
        if len(ref) < length:
            ref = np.pad(ref, (0, length - len(ref)))
        ref = ref[:length]
        desc = f"áudio {reference.language} {reference.describe_format()}"
    offset, scale, conf = find_offset(ref, cues)
    return SyncResult(offset, scale, conf, desc)


TRANSCRIPT_THRESHOLD = 5.5


def sync_with_transcript(info: MediaInfo, target: Track, transcript: list[tuple[float, float]],
                         ffmpeg: str = "ffmpeg") -> SyncResult:
    """Sincronia comparando com as falas de uma transcrição do áudio (whisper).

    Para desenhos e vídeos com música o tempo todo, onde a "energia de voz" do áudio não separa fala
    de trilha: o whisper acha as falas mesmo assim (CyberSix: áudio dava confiança 2,6–3,9 e errava por
    minutos; pela transcrição acertou com 6,2–6,8)."""
    cues = track_cues(info, target, ffmpeg)
    length = int(max(info.duration, max((b for _, b in cues), default=0)) * RATE) + 1
    ref = cue_signal(transcript, length)
    offset, scale, conf = find_offset(ref, cues)
    return SyncResult(offset, scale, conf, "transcrição do áudio (falas achadas pelo whisper)", TRANSCRIPT_THRESHOLD)
