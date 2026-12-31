"""Sincronia automática de legendas.

Monta um sinal "tem fala agora?" a cada 10 ms e procura o deslocamento (e, se precisar, a
correção de taxa de quadros 23,976↔25) que melhor alinha a legenda com uma referência:
- outra legenda de texto que já está no vídeo (o mais preciso), ou
- o áudio: energia na faixa de voz; em 5.1/7.1 só o canal central, onde ficam os diálogos.

Corrige atraso constante e diferença de fps. Legenda de outra edição (cenas a mais ou a menos) não
tem deslocamento único: find_pieces acha um para cada trecho e tira as falas das cenas que faltam.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .i18n import tr
from . import mkvindex
from .cognates import EN_PT
from .memo import Memo
from .plan import TEXT_SUB_CODECS, Track
from .probe import MediaInfo
from .subshift import piece_offset, read_cues, retime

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
    threshold: float = 8.0   # áudio: 8 · transcrição: 5,5 (medido no NeonSete: certo 6,2–6,8 × errado 3,4–3,9)
    segments: tuple = ()     # cenas cortadas: um deslocamento por trecho (offset fica 0)
    dropped: int = 0         # falas de cenas que este vídeo não tem
    total: int = 0

    @property
    def reliable(self) -> bool:
        return self.confidence >= self.threshold


# Pela transcrição, abaixo disto a legenda não bate com o áudio em ponto nenhum: é de outro episódio.
# Medido numa série animada real (12 pares legenda × episódio errado: 2,8–3,7; certos: 5,8–6,3). Entre isto e 5,5: sem certeza.
OTHER_EPISODE = 4.5


def other_episode(r: "SyncResult") -> bool:
    if r.reference.startswith(BY_TEXT):
        return r.confidence < TEXT_OTHER
    if r.reference == CLIPS_REFERENCE:         # outra medida, e só existe quando deu certeza
        return False
    return (not r.segments and r.reference.startswith(tr("transcrição")) and r.confidence < OTHER_EPISODE)


class SyncError(RuntimeError):
    pass


_SIGNALS, _CUES, HEARD = Memo(12), Memo(60), Memo(8)      # HEARD: falas ouvidas em trechos (sync_with_clips)
_DECODERS = threading.BoundedSemaphore(max(2, (os.cpu_count() or 4) // 2))     # ffmpeg ao mesmo tempo, no app todo
PART = 480          # o áudio é lido em pedaços de pelo menos 8 min, ao mesmo tempo (o decodificador usa um núcleo só)


def cue_signal(cues: list[tuple[float, float]], length: int, scale: float = 1.0) -> np.ndarray:
    sig = np.zeros(length, dtype=np.float32)
    for a, b in cues:
        i, j = int(a * scale * RATE), int(b * scale * RATE)
        if j > 0 and i < length:
            sig[max(i, 0):min(j, length)] = 1.0
    return sig


def track_cues(info: MediaInfo, track: Track, ffmpeg: str = "ffmpeg") -> list[tuple[float, float]]:
    """Falas (início, fim) de uma legenda de texto, de arquivo ou de dentro do vídeo (sem ajuste de tempo)."""
    return _CUES.get(track.path if track.external else info.path, track.stream,
                     lambda: _read_track_cues(info, track, ffmpeg))


def _read_track_cues(info: MediaInfo, track: Track, ffmpeg: str) -> list[tuple[float, float]]:
    from .ocr import is_pgs, pgs_pictures
    if track.external and not is_pgs(track):
        return read_cues(track.path)
    if is_pgs(track):              # legenda de imagem do Blu-ray: os tempos dá para ler sem OCR
        return [(p.start, p.end) for p in pgs_pictures(info, track, ffmpeg)]
    if track.codec not in TEXT_SUB_CODECS:
        raise SyncError(tr("legenda de imagem não dá para ler como texto"))
    with tempfile.TemporaryDirectory(prefix="apposoflix-sync-") as d:
        dst = Path(d) / f"faixa{TEXT_SUB_CODECS[track.codec]}"
        src, stream = mkvindex.source(info, track.stream, d)
        r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", f"0:{stream}",
                            str(dst)], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise SyncError(r.stderr.strip()[-200:] or tr("não deu para ler a legenda do vídeo"))
        return read_cues(dst)


def speech_signal(info: MediaInfo, audio: Track, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Quanto de voz há a cada 10 ms no áudio (0–1), pelo canal central quando existe."""
    return _SIGNALS.get(info.path, audio.stream, lambda: _read_speech(info, audio, ffmpeg))


def _read_speech(info: MediaInfo, audio: Track, ffmpeg: str) -> np.ndarray:
    rate = 8000
    step = rate // RATE
    af = ("pan=mono|c0=FC," if audio.channels >= 6 else "") + "highpass=f=250,lowpass=f=3000"
    parts = min(4, max(1, int(info.duration // PART)))
    size = int(info.duration / parts) if parts > 1 else 0         # segundos inteiros: os pedaços emendam exatos

    def read(i: int) -> np.ndarray:
        """Energia a cada 10 ms do pedaço i (o último vai até o fim do arquivo)."""
        last = i == parts - 1
        cmd = [ffmpeg, "-v", "error", "-nostdin"] + (["-ss", str(i * size)] if i else []) + \
              ([] if last else ["-t", str(size)]) + \
              ["-i", str(info.path), "-map", f"0:{audio.stream}", "-af", af, "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
        with _DECODERS:
            r = subprocess.run(cmd, capture_output=True, timeout=1800)
        if r.returncode != 0 or (not r.stdout and parts == 1):
            raise SyncError(r.stderr.decode(errors="replace").strip()[-200:] or tr("não deu para ler o áudio"))
        x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
        n = len(x) // step
        e = np.log10((x[: n * step].reshape(n, step) ** 2).mean(axis=1) + 1.0) if n else np.zeros(0, dtype=np.float32)
        if not last:                       # o pedaço seguinte começa no lugar certo, mesmo faltando som neste
            e = np.pad(e[: size * RATE], (0, max(0, size * RATE - len(e))))
        return e
    if parts == 1:
        energy = read(0)
    else:
        with ThreadPoolExecutor(parts) as pool:
            energy = np.concatenate(list(pool.map(read, range(parts))))
    if not len(energy):
        raise SyncError(tr("não deu para ler o áudio"))
    # Voz = acima de um limiar entre o "silêncio" e o "alto" deste áudio; suaviza 100 ms
    low, high = np.percentile(energy, 20), np.percentile(energy, 97)
    sig = np.clip((energy - (low + 0.35 * (high - low))) / max(high - low, 1e-6) * 4, 0, 1)
    kernel = np.ones(10, dtype=np.float32) / 10
    return np.convolve(sig, kernel, mode="same").astype(np.float32)


def voice_energy(info: MediaInfo, stream: int, seconds: int = 600, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Energia na faixa da voz a cada 10 ms, dos primeiros `seconds` segundos (para comparar faixas de áudio entre si)."""
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-t", str(seconds), "-i", str(info.path), "-map", f"0:{stream}",
           "-af", "highpass=f=250,lowpass=f=3000", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    with _DECODERS:
        r = subprocess.run(cmd, capture_output=True, timeout=600)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
    n = len(x) // 80
    if r.returncode != 0 or n < RATE * 30:
        raise SyncError(tr("não deu para ler o áudio"))
    return np.log10((x[: n * 80].reshape(n, 80) ** 2).mean(axis=1) + 1.0)


def _fft_size(n: int) -> int:
    """Menor tamanho ≥ n só com fatores 2, 3 e 5 (a FFT é rápida neles)."""
    best = 1 << (n - 1).bit_length()
    for five in (1, 5, 25, 125):
        for three in (1, 3, 9, 27):
            k = five * three
            best = min(best, k << max(0, (-(-n // k) - 1).bit_length()))
    return best


def _best_lag(spectrum: np.ndarray, size: int, sub: np.ndarray, max_shift: int) -> tuple[int, float]:
    """Deslocamento (em amostras; + = atrasar a legenda) com maior correlação e a sua força.
    spectrum: FFT da referência sem a média; size precisa de folga de max_shift para um lado não dar a volta."""
    corr = np.fft.irfft(spectrum * np.conj(np.fft.rfft(sub - sub.mean(), size)), size)
    # corr[k] = soma a[i+k]·b[i]  → k > 0: a fala aparece depois na referência → atrasar a legenda
    lags = np.concatenate([np.arange(0, max_shift + 1), np.arange(-max_shift, 0)])
    values = np.concatenate([corr[: max_shift + 1], corr[size - max_shift:]])
    i = int(np.argmax(values))
    spread = values.std() or 1.0
    return int(lags[i]), float((values[i] - values.mean()) / spread)


def find_offset(ref: np.ndarray, cues: list[tuple[float, float]], max_shift: float = MAX_SHIFT) -> tuple[float, float, float]:
    """(offset, scale, confiança) que melhor alinham as falas com o sinal de referência."""
    if len(cues) < 10:
        raise SyncError(tr("legenda com poucas falas para sincronizar"))
    best = None
    shift = int(max_shift * RATE)
    size = _fft_size(len(ref) + shift + 1)
    spectrum = np.fft.rfft(ref - ref.mean(), size)
    for scale in SCALES:
        lag, score = _best_lag(spectrum, size, cue_signal(cues, len(ref), scale), shift)
        if scale != 1.0:
            score *= 0.95       # só troca a taxa de quadros se ficar claramente melhor
        if best is None or score > best[2]:
            best = (lag / RATE, scale, score)
    offset, scale, score = best
    return round(offset, 2), scale, (score / 0.95 if scale != 1.0 else score)


FEW = 0.4            # referência com menos falas que esta parte da legenda: é de placas, ou está incompleta


def pick_reference(tracks: list[Track], target: Track) -> Track | None:
    """Melhor referência: legenda de texto do vídeo (completa, não forçada), senão um áudio.

    O áudio preferido é o de outro idioma que não o da legenda (legendas são feitas no tempo do
    áudio original; a dublagem às vezes tem outro ritmo).
    """
    from .ocr import is_pgs
    subs = [t for t in tracks if t is not target and t.kind == "subtitle" and not t.external
            and (t.codec in TEXT_SUB_CODECS or is_pgs(t)) and not t.forced]
    if subs:
        # a legenda do vídeo no mesmo idioma tende a ter as falas cortadas igual; senão a original/inglês
        subs.sort(key=lambda t: (t.language != target.language, t.language != "eng", t.image, t.sdh))
        return subs[0]
    audios = [t for t in tracks if t.kind == "audio" and t.donor is None]
    if not audios:
        return None
    other = [t for t in audios if t.language[:2] != target.language[:2]]
    return (other or audios)[0]


def sync(info: MediaInfo, tracks: list[Track], target: Track, reference: Track | None = None,
         ffmpeg: str = "ffmpeg") -> SyncResult:
    by_sound = None
    if target.kind == "audio" or target.donor is not None:       # veio de outro vídeo: compara o som dos dois
        from .dubsync import sync_audio
        try:
            by_sound = sync_audio(info, tracks, target.donor or info, target if target.kind == "audio" else None)
        except SyncError:
            if target.kind == "audio":
                raise
        if target.kind == "audio" or (by_sound is not None and by_sound.reliable):
            return by_sound
    cues = track_cues(info, target, ffmpeg)
    if reference is None:
        left = list(tracks)
        while (reference := pick_reference(left, target)) is not None and reference.kind == "subtitle" \
                and len(track_cues(info, reference, ffmpeg)) < len(cues) * FEW:
            left = [t for t in left if t is not reference]       # só placas, mesmo sem a marca de forçada: não serve de régua
    if reference is None:
        raise SyncError(tr("o vídeo não tem áudio nem outra legenda para comparar"))
    length = int(max(info.duration, max(b for _, b in cues) if cues else 0) * RATE) + 1
    ref_cues = None
    if reference.kind == "subtitle":
        ref_cues = track_cues(info, reference, ffmpeg)
        ref = cue_signal(ref_cues, length)
        desc = tr("legenda do vídeo ({0}{1})", reference.language, ', ' + reference.orig_title if reference.orig_title else '')
    else:
        ref = speech_signal(info, reference, ffmpeg)
        if len(ref) < length:
            ref = np.pad(ref, (0, length - len(ref)))
        ref = ref[:length]
        desc = tr("áudio {0} {1}", reference.language, reference.describe_format())
    offset, scale, conf = find_offset(ref, cues)
    plain = SyncResult(offset, scale, conf, desc)
    if ref_cues is None:
        return plain
    return _with_pieces(info, target, plain, ref_cues, reference, 0.5, ffmpeg)


def longer_than_video(info: MediaInfo, target: Track, ffmpeg: str = "ffmpeg") -> bool:
    """A legenda vai bem além do fim do vídeo: com certeza é de uma versão mais longa."""
    cues = track_cues(info, target, ffmpeg)
    return bool(info.duration and cues and cues[-1][0] > info.duration * 1.06 + 20)


MOVED = 0.1          # parte das falas que os trechos precisam mudar de lugar para valer mais que o ajuste único, já seguro


def _moved(p: Pieces, cues, plain: SyncResult) -> float:
    """Que parte das falas sairia, ou ficaria a mais de 1 s de onde o ajuste único põe."""
    far = 0
    for a, b in cues:
        t = retime(a, b, 0.0, p.scale, p.segments)
        far += t is None or abs(t[0] - (a * plain.scale + plain.offset)) > 1
    return far / max(len(cues), 1)


def _with_pieces(info, target, plain: SyncResult, ref_cues, reference: Track, width: float, ffmpeg) -> SyncResult:
    """Troca o deslocamento único pela sincronia por trechos quando ela encaixa claramente melhor."""
    from .transcribe import TranscribeError, subtitle_cues
    from .translate import strip_for_translation
    cues = sorted(track_cues(info, target, ffmpeg))     # um ASS pode trazer a abertura e as placas fora de ordem no arquivo
    ref_cues = sorted(ref_cues)

    def fit(segments, scale, offset, only=None) -> float:
        starts = np.sort(np.array([a for a, _ in ref_cues]))
        value = kept = 0
        for i, (a, b) in enumerate(cues):
            if only is not None and i not in only:
                continue
            t = retime(a, b, offset, scale, segments)
            if t is not None:
                k = int(np.searchsorted(starts, t[0]))
                d = min(abs(starts[x] - t[0]) for x in (k - 1, k) if 0 <= x < len(starts))
                value += np.exp(-(d / width) ** 2)
                kept += 1
        return float(value / max(kept, 1))

    def local_gain(p: Pieces) -> bool:
        """Os trechos mudam de verdade uma parte contínua do vídeo (o atraso muda depois de um intervalo, de uma cena a
        mais…) e ali encaixam claramente melhor que o ajuste único, mesmo que na média do episódio todo a diferença
        seja pequena (NeonSete 26: −3,0 s até os 16 min e −2,0 s depois)."""
        moved = {i for i, (a, b) in enumerate(cues) if (t := retime(a, b, 0.0, p.scale, p.segments)) is not None
                 and abs(t[0] - (a * plain.scale + plain.offset)) >= 0.5}
        if len(moved) < max(LOCAL_MIN, 0.1 * len(cues)) or len(p.segments) > LOCAL_PIECES or p.dropped:
            return False
        return fit(p.segments, p.scale, 0.0, moved) >= fit((), plain.scale, plain.offset, moved) + LOCAL_GAIN

    base = fit((), plain.scale, plain.offset)
    if plain.reliable and base >= 0.6:
        return plain                         # já encaixa no vídeo todo: nada a fazer
    ref_text = text = None
    try:                                     # com os textos acerta melhor onde cada cena foi cortada
        got = subtitle_cues(info, reference)
        mine = subtitle_cues(info, target)
        # legenda SDH: "(multidão aplaude)" não é fala e só atrapalha
        got = [(c.start, c.end, said) for c in got if (said := strip_for_translation(c.text))]
        if len(mine) == len(cues) and len(got) >= 10:
            mine, got = sorted(mine, key=lambda c: (c.start, c.end)), sorted(got, key=lambda g: g[:2])
            cues = [(c.start, c.end) for c in mine]
            ref_cues, ref_text = [(a, b) for a, b, _ in got], [t for _, _, t in got]
            text = [c.text for c in mine]
    except (TranscribeError, RuntimeError, ValueError, OSError):
        pass
    try:
        p = tidy(find_pieces(ref_cues, cues, width, ref_text=ref_text, text=text), cues)
    except SyncError:
        return plain
    need = PIECES_THRESHOLD
    if len(p.segments) < 2 or p.dropped >= p.total * 0.5 or p.score < need:
        return plain
    local = local_gain(p)
    if p.score < base + 0.1 and not local:
        return plain
    if plain.reliable and _moved(p, cues, plain) < MOVED and not local:
        return plain                         # um ajuste só já serve para quase tudo: os trechos seriam só ruído
    return SyncResult(0.0, p.scale, p.score, plain.reference, need, p.segments, p.dropped, p.total)


LOCAL_MIN = 15         # falas que os trechos precisam mudar de lugar (≥ 0,5 s) para valer pela melhora local
LOCAL_GAIN = 0.15      # e quanto o encaixe precisa melhorar ali
LOCAL_PIECES = 6       # trechos demais é sinal de ruído, não de um corte ou intervalo
FEW_CUES = 6           # trecho com menos falas que isto não se sustenta: fica com o deslocamento do vizinho
FEW_EDGE = 20          # no começo e no fim (abertura cantada, créditos: a transcrição ali é ruim), precisa de mais


def _merge(segs: list) -> list:
    """Vizinhos com o mesmo deslocamento viram um trecho; um "corte" entre dois trechos iguais não corta nada
    (cena que o vídeo não tem muda o deslocamento dali em diante) e sai."""
    out = list(segs)
    changed = True
    while changed:
        changed = False
        for k in range(1, len(out)):
            if out[k][1] == out[k - 1][1]:
                del out[k]
                changed = True
                break
            if out[k][1] is None and k + 1 < len(out) and out[k + 1][1] == out[k - 1][1]:
                del out[k:k + 2]
                changed = True
                break
    return out


def tidy(p: Pieces, cues) -> Pieces:
    """Trecho com poucas falas (a abertura cantada, uma placa) fica com o deslocamento do trecho vizinho maior; trechos
    vizinhos iguais viram um só. Cenas cortadas (None) ficam como estão."""
    segs = list(p.segments)
    if len(segs) < 2:
        return p
    def count(k):
        a = segs[k][0]
        b = segs[k + 1][0] if k + 1 < len(segs) else float("inf")
        return sum(1 for x, _ in cues if a <= x * p.scale < b)
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for k, (start, off) in enumerate(segs):
            edge = all(o is None for _, o in segs[:k]) or all(o is None for _, o in segs[k + 1:])
            if off is None or count(k) >= (FEW_EDGE if edge else FEW_CUES):
                continue
            # o vizinho com deslocamento; se do lado houver um corte, o trecho depois dele
            near = []
            for step in (-1, 1):
                j = k + step
                if 0 <= j < len(segs) and segs[j][1] is None:
                    j += step
                if 0 <= j < len(segs) and segs[j][1] is not None:
                    near.append(j)
            if not near:
                continue
            j = max(near, key=count)
            segs[k] = (start, segs[j][1])
            segs = _merge(segs)
            segs[0] = (0.0, segs[0][1])
            changed = True
            break
    return Pieces(tuple(segs), p.scale, p.score, p.dropped, p.total)


TRANSCRIPT_THRESHOLD = 5.5


def sync_with_transcript(info: MediaInfo, target: Track, transcript: Track,
                         ffmpeg: str = "ffmpeg") -> SyncResult:
    """Sincronia comparando com as falas de uma transcrição do áudio (whisper).

    Para desenhos e vídeos com música o tempo todo, onde a "energia de voz" do áudio não separa fala
    de trilha: o whisper acha as falas mesmo assim (NeonSete: áudio dava confiança 2,6–3,9 e errava por
    minutos; pela transcrição acertou com 6,2–6,8)."""
    cues = track_cues(info, target, ffmpeg)
    length = int(max(info.duration, max((b for _, b in cues), default=0)) * RATE) + 1
    ref_cues = track_cues(info, transcript, ffmpeg)
    offset, scale, conf = find_offset(cue_signal(ref_cues, length), cues)
    plain = SyncResult(offset, scale, conf, tr("transcrição do áudio (falas achadas pelo whisper)"), TRANSCRIPT_THRESHOLD)
    return _with_pieces(info, target, plain, ref_cues, transcript, 0.5, ffmpeg)


# ---------------------------------------------------------------- só uns trechos do áudio (filme longo)

# Ouvir 64 trechos de 30 s basta para achar o ajuste de um filme (28 vídeos reais, build/estudos/amostra). O encaixe
# (correlação das falas ouvidas com as da legenda, 0 a 1) separa bem a legenda certa (≥ 0,28) da de outro vídeo (≤ 0,14).
CLIPS, CLIP_SPAN = 64, 30.0
CLIPS_FROM = 75 * 60      # vídeo mais curto que isto: a transcrição inteira leva quase o mesmo tempo
CLIPS_THRESHOLD = 0.3
CLIPS_ODD = 1.0           # quanto um começo, meio ou fim do vídeo pode preferir outro lugar: acima disto, há cena a mais ou a menos
_ODD_REACH = 100          # segundos em volta do ajuste onde essa parte é procurada
_ODD_CUES = 15            # falas ouvidas que uma parte precisa ter para opinar
_ODD_STEP = 5             # centésimos de segundo
CLIPS_REFERENCE = tr("transcrição de trechos do áudio")


def clip_starts(duration: float) -> list[float]:
    """Onde começa cada trecho: espalhados por igual, sem a abertura e os créditos."""
    a, b = 0.06 * duration, 0.90 * duration
    step = (b - a) / CLIPS
    return [a + k * step + (step - CLIP_SPAN) / 2 for k in range(CLIPS)]


def sync_with_clips(info: MediaInfo, target: Track, starts: list[float], heard: list[list[tuple[float, float]]],
                    ffmpeg: str = "ffmpeg") -> SyncResult | None:
    """Ajuste único pelas falas ouvidas só em alguns trechos. None = não dá para ter certeza (poucas falas, legenda de outro
    vídeo, ou uma parte do vídeo que encaixa em outro ponto: cena cortada) e é preciso ouvir tudo."""
    cues = track_cues(info, target, ffmpeg)
    length = int(max(info.duration, max((b for _, b in cues), default=0)) * RATE) + 1
    ref, listened = cue_signal([c for clip in heard for c in clip], length), np.zeros(length, dtype=bool)
    for at in starts:
        listened[int(at * RATE):int((at + CLIP_SPAN) * RATE)] = True
    if not ref[listened].any():
        return None
    ref[listened] -= ref[listened].mean()          # fora dos trechos não se sabe: zero, nem fala nem silêncio
    ref[~listened] = 0.0
    offset, scale, _ = find_offset(ref, cues)
    if 0 < abs(scale - 1) < 0.002:                 # 24 × 23,976: 7 s em 2 h, igual a uma cena de 6 s a mais espalhada pelo filme
        return None
    curves = [c for at, clip in zip(starts, heard) if (c := _clip_curve(at, clip, cues, offset, scale)) is not None]
    if len(curves) < 8 or curves[0][0] > 0.2 * info.duration or curves[-1][0] < 0.75 * info.duration:
        return None
    near = _ODD_REACH * RATE // _ODD_STEP          # posição do ajuste nas curvas
    corr, power = np.cumsum([c[1] for c in curves], axis=0), np.cumsum([c[3] for c in curves], axis=0)
    energy, said = np.cumsum([c[2] for c in curves]), np.concatenate([[0], np.cumsum([c[4] for c in curves])])

    def match(i: int, j: int) -> tuple[int, float, float]:
        """Trechos i a j−1 juntos: (melhor lugar, encaixe ali, encaixe no ajuste)."""
        c, e, v = (x[j - 1] - (x[i - 1] if i else 0) for x in (corr, energy, power))
        r = c / np.sqrt(e * np.maximum(v, e * 0.3))
        k = int(np.argmax(r))
        return k - near, float(r[k]), float(r[near - 16:near + 17].max())

    n = len(curves)
    _, _, fit = match(0, n)
    parts = [(0, j) for j in range(2, n) if said[j] >= _ODD_CUES] + \
            [(i, n) for i in range(1, n - 1) if said[n] - said[i] >= _ODD_CUES] + \
            [(i, j) for i in range(1, n - 1)
             for j in [next((j for j in range(i + 2, n) if said[j] - said[i] >= 2 * _ODD_CUES), 0)] if j]
    for i, j in parts:
        lag, best, here = match(i, j)
        if abs(lag) > 16 and (best - here) * np.sqrt(said[j] - said[i]) > CLIPS_ODD:
            return None
    return SyncResult(offset, scale, fit, CLIPS_REFERENCE, CLIPS_THRESHOLD) if fit >= CLIPS_THRESHOLD else None


def _clip_curve(at: float, clip, cues, offset: float, scale: float):
    """(começo, correlação a cada deslocamento, energia do que se ouviu, energia da legenda, falas) de um trecho;
    None = quase sem fala. Fala de 20 s é invenção do whisper, e uma só num trecho costuma ser também."""
    clip = [(a - at, min(b, a + 7) - at) for a, b in clip]
    if len(clip) < 2:
        return None
    n, reach = int(CLIP_SPAN * RATE), _ODD_REACH * RATE
    x = cue_signal(clip, n)
    x -= x.mean()
    energy = float((x * x).sum())
    if energy < 100:
        return None
    y = cue_signal([(a * scale + offset - at + _ODD_REACH, b * scale + offset - at + _ODD_REACH) for a, b in cues], n + 2 * reach)
    size = _fft_size(2 * n + 2 * reach)
    corr = np.fft.irfft(np.conj(np.fft.rfft(x, size)) * np.fft.rfft(y, size), size)[:2 * reach + 1]
    total = np.concatenate([[0], np.cumsum(y, dtype=np.float64)])
    share = (total[n:n + 2 * reach + 1] - total[:2 * reach + 1]) / n
    return at, corr[::_ODD_STEP], energy, (n * share * (1 - share))[::_ODD_STEP], len(clip)


# ---------------------------------------------------------------- cenas cortadas (sincronia por trechos)

LAG_STEP = 0.1          # segundos entre os deslocamentos testados
MAX_CUT = 900           # versão estendida × da TV: até 15 min de diferença acumulada
SWITCH = 2.5            # custo de mudar de deslocamento
ANCHOR_WEIGHT = 5.0     # peso do texto em comum (nomes, números, palavras parecidas)
CUT_SIGHT = 14          # falas vizinhas que opinam sobre onde fica o corte
ANCHOR_REACH = 12       # ±1,2 s: a tradução divide as falas em outro ponto
BASELINE = 0.20         # encaixe que o acaso costuma dar (falas a cada 4–5 s)
PIECES_THRESHOLD = 0.48         # nota média por fala (Harbor Street S03E08: certa 0,57–0,59 × outros episódios 0,34–0,37)


@dataclass
class Pieces:
    """Mapa de tempos por trecho: a partir de `start` (tempo da legenda × scale), soma `offset`
    segundos; offset None = cena que não existe neste vídeo (as falas saem)."""
    segments: tuple
    scale: float
    score: float         # 0–1: quanto as falas mantidas casam com a referência
    dropped: int         # falas em cenas que o vídeo não tem
    total: int



def _closeness(ref: np.ndarray, width: float, size: int, shift: float) -> np.ndarray:
    """Curva "quão perto de um início de fala da referência" a cada LAG_STEP; índice 0 = −shift segundos."""
    grid = np.zeros(size, dtype=np.float32)
    reach = int(3 * width / LAG_STEP)
    for t in ref:
        c = (t + shift) / LAG_STEP
        i0 = max(0, int(c) - reach)
        i = np.arange(i0, min(size, int(c) + reach + 1))
        if len(i):
            np.maximum.at(grid, i, np.exp(-(((i - c) * LAG_STEP) / width) ** 2).astype(np.float32))
    return grid


def _running_max(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Maior valor até cada posição, e onde ele está."""
    top = np.maximum.accumulate(values)
    new = np.r_[True, values[1:] > top[:-1]]
    return top, np.maximum.accumulate(np.where(new, np.arange(len(values)), 0))


NOISE = set("the and you that this was for are have not with his her him but they what que com por uma para nao voce "
            "ele ela seu sua como mais foi ser esta isso dos das nos meu minha".split())


def _words(text: str) -> set[str]:
    """Começo das palavras sem acento: "inspetor" e "inspector", nomes e números batem entre línguas."""
    text = re.sub(r"<[^>]*>|\{[^}]*\}|\[[^\]]*\]|^[ \-]*[A-Z][A-Z .']+:", " ", text, flags=re.M)
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]{2,}", plain)
    found = {w[:4] for w in words if len(w) > 2 and w not in NOISE}
    for w in words:
        found |= EN_PT.get(w, set())          # legenda em inglês: junta as palavras em português
    return found


def text_anchors(ref: list[str], cues: list[str]) -> list[list[tuple[int, float]]]:
    """Para cada fala, as falas da referência com palavras raras em comum e a força (0–1)."""
    a, b = [_words(t) for t in cues], [_words(t) for t in ref]
    where: dict[str, list[int]] = {}
    for j, words in enumerate(b):
        for w in words:
            where.setdefault(w, []).append(j)
    count: dict[str, int] = {}
    for words in a:
        for w in words:
            count[w] = count.get(w, 0) + 1
    out = []
    for words in a:
        points: dict[int, float] = {}
        for w in words:
            hits = where.get(w, ())
            if hits:
                rarity = 1.0 / (len(hits) * count[w]) ** 0.5      # palavra única nas duas: 1,0
                if rarity >= 0.08:
                    for j in hits:
                        points[j] = points.get(j, 0.0) + rarity
        out.append([(j, min(1.0, v)) for j, v in points.items() if v >= 0.15])
    return out


def _align(ref, cues, scale: float, width: float, max_cut: float, anchors=None, switch: float = SWITCH,
           anchor_weight: float = ANCHOR_WEIGHT):
    """Viterbi: para cada fala, o deslocamento (ou "fora") que maximiza o encaixe, pagando por mudança.

    O tempo no vídeo só anda para a frente: adiantar 30 s de uma vez exige ter largado 30 s de falas.
    Por isso "fora" guarda, em vez do deslocamento, o menor deslocamento com que ainda dá para voltar."""
    lags = np.arange(-round(max_cut / LAG_STEP), round(max_cut / LAG_STEP) + 1)
    start = np.array([a for a, _ in cues]) * scale
    end = np.array([b for _, b in cues]) * scale
    pad = max_cut + 10
    size = int((max(end.max(), max(b for _, b in ref)) + 2 * pad + max_cut) / LAG_STEP) + 2
    near_start = _closeness(np.array([a for a, _ in ref]), width, size, pad)
    near_end = _closeness(np.array([b for _, b in ref]), width, size, pad)
    n, m = len(cues), len(lags)
    here = np.arange(m)
    back_in = np.zeros((n, m), dtype=np.int32)     # estado anterior: 0..m-1 = dentro; m..2m-1 = fora
    back_out = np.zeros((n, m), dtype=np.int32)
    inside = outside = None
    for i in range(n):
        s = np.clip(round((start[i] + pad) / LAG_STEP) + lags, 0, size - 1)
        e = np.clip(round((end[i] + pad) / LAG_STEP) + lags, 0, size - 1)
        emit = 0.65 * near_start[s] + 0.35 * near_end[e] - BASELINE
        for j, strength in (anchors[i] if anchors else ()):
            c = int(round((ref[j][0] - start[i] + max_cut) / LAG_STEP))
            lo, hi = max(0, c - ANCHOR_REACH), min(m, c + ANCHOR_REACH + 1)
            if lo < hi:
                emit[lo:hi] += anchor_weight * strength
        if i == 0:
            inside, outside = emit, np.full(m, -1e9, dtype=np.float32)
            outside[0] = 0.0
            continue
        gap = int(round((start[i] - end[i - 1] + 0.3) / LAG_STEP))        # 0,3 s de tolerância
        step = max(0, int(round((start[i] - start[i - 1]) / LAG_STEP)))
        in_top, in_at = _running_max(inside)
        out_top, out_at = _running_max(outside)
        from_in, from_out = np.clip(here + gap, 0, m - 1), np.clip(here + step, 0, m - 1)
        moved, back_from = in_top[from_in] - switch, out_top[from_out] - switch / 2
        new = np.where(inside >= moved, inside, moved)
        at = np.where(inside >= moved, here, in_at[from_in])
        back_in[i] = np.where(new >= back_from, at, m + out_at[from_out])
        new = np.maximum(new, back_from) + emit
        # fora: continua fora (o limite anda junto com o tempo da legenda) ou sai agora
        leave = in_top[from_in] - switch / 2
        keep_out = out_top[from_out]
        back_out[i] = np.where(keep_out >= leave, m + out_at[from_out], in_at[from_in])
        outside = np.maximum(keep_out, leave).astype(np.float32)
        inside = new.astype(np.float32)
    path = np.zeros(n, dtype=np.int64)
    total = float(max(inside.max(), outside.max()))
    state = int(np.argmax(inside)) if inside.max() >= outside.max() else m + int(np.argmax(outside))
    for i in range(n - 1, -1, -1):
        path[i] = min(state, m)                    # m = fora
        if i:
            state = int(back_in[i][state] if state < m else back_out[i][state - m])
    return path, lags, m, total


def _cut_point(cues, scale: float, value_at, a: float, b: float, first: int, last: int) -> tuple[float, float]:
    """Entre as falas first..last o deslocamento passa de a para b: onde fica o corte?

    Se b < a, o vídeo não tem (a − b) segundos que a legenda tem: procura a posição do corte em que as
    falas que sobram mais casam. Devolve (começo, fim) do pedaço cortado, no tempo da legenda."""
    cut = max(0.0, a - b)
    spots = [cues[first][0] * scale - 0.05] + [cues[k][1] * scale + 0.05 for k in range(first, last + 1)]
    best = None
    for spot in spots:
        value = 0.0
        for k in range(first, last + 1):
            x, y = cues[k][0] * scale, cues[k][1] * scale
            if y <= spot + 0.3:
                value += value_at(k, x + a)
            elif x >= spot + cut - 0.3:
                value += value_at(k, x + b)
        if best is None or value > best[0]:
            best = (value, spot)
    return best[1], best[1] + cut


def find_pieces(ref: list[tuple[float, float]], cues: list[tuple[float, float]], width: float = 0.3,
                max_cut: float = MAX_CUT, scales=SCALES, ref_text: list[str] | None = None,
                text: list[str] | None = None, switch: float = SWITCH, anchor_weight: float = ANCHOR_WEIGHT) -> Pieces:
    """Sincroniza uma legenda de outra versão do vídeo (cenas a mais ou a menos) com falas de referência.

    Com os textos (podem ser de línguas diferentes), nomes e palavras parecidas ajudam a decidir."""
    if len(cues) < 10 or len(ref) < 10:
        raise SyncError(tr("poucas falas para sincronizar"))
    anchors = text_anchors(ref_text, text) if ref_text and text else None
    best = None
    for scale in scales:
        path, lags, out, total = _align(ref, cues, scale, width, max_cut, anchors, switch, anchor_weight)
        if best is None or total > best[0] * 1.05:
            best = (total, scale, path, lags, out)
    _, scale, path, lags, out = best
    starts = np.sort(np.array([a for a, _ in ref]))

    def gap(t: float) -> float:
        k = int(np.searchsorted(starts, t))
        return min((starts[x] - t for x in (k - 1, k) if 0 <= x < len(starts)), key=abs)

    def near(t: float) -> float:
        return float(np.exp(-(gap(t) / width) ** 2))

    def value_at(k: int, t: float) -> float:
        """Encaixe da fala k no tempo t: perto de um começo de fala e, se houver textos, palavras em comum."""
        said = max((v for j, v in anchors[k] if abs(ref[j][0] - t) <= ANCHOR_REACH * LAG_STEP), default=0.0) if anchors else 0.0
        return near(t) + anchor_weight * said

    # trechos seguros: (primeira fala, última fala, deslocamento com acerto fino)
    runs, i, n = [], 0, len(cues)
    while i < n:
        j = i
        while j < n and path[j] == path[i]:
            j += 1
        if path[i] != out:
            lag = float(lags[path[i]] * LAG_STEP)
            close = [d for d in (gap(a * scale + lag) for a, _ in cues[i:j]) if abs(d) <= 2 * width]
            lag += float(np.median(close)) if close else 0.0
            if runs and abs(runs[-1][2] - lag) < 0.25:
                runs[-1][1] = j - 1                     # mesmo trecho: só algumas falas não casavam
            else:
                runs.append([i, j - 1, lag])
        i = j
    if not runs:
        return Pieces(((0.0, None),), scale, 0.0, n, n)
    segments = [(0.0, round(runs[0][2], 2))]
    for (start_a, end_a, a), (start_b, end_b, b) in zip(runs, runs[1:]):
        # decide com as falas sem dono e as vizinhas: um corte mal posto descartaria falas dos trechos seguros
        first, last = max(start_a, end_a - CUT_SIGHT), min(end_b, start_b + CUT_SIGHT)
        cut0, cut1 = _cut_point(cues, scale, value_at, a, b, first, last)
        if cut1 > cut0 + 0.3:
            segments.append((round(cut0, 3), None))
        segments.append((round(cut1, 3), round(b, 2)))
    result = Pieces(tuple(segments), scale, 0.0, 0, n)
    good = kept = 0
    for a, _ in cues:
        offset = piece_offset(segments, a * scale)
        if offset is None:
            result.dropped += 1
        else:
            kept += 1
            good += near(a * scale + offset)
    result.score = good / max(kept, 1)
    return result


# ---------------------------------------------------------------- sincronia pelo texto

# Quando o tempo das falas não dá certeza (fala rápida e emendada, música: numa série chinesa real até o episódio certo dava
# confiança 0,6), a transcrição TRADUZIDA para o idioma da legenda diz pelo conteúdo onde cada fala está. Medido em 8 episódios
# dessa série (transcrição traduzida × legenda pt embutida): das palavras raras em comum, a sincronia por trechos põe no lugar
# 46–66% na legenda do próprio episódio e no máximo 15% na de outro episódio. Achou também legenda feita para 25 fps.
BY_TEXT = tr("texto da transcrição")
TEXT_SWITCH = 12.0      # mudar de deslocamento custa mais que pelo tempo: o texto tem falsos encontros ("Eu sei.")
TEXT_ANCHOR = 5.0
TEXT_STRONG = 0.9       # encontro de palavras que conta para a nota
TEXT_REACH = 2.5        # segundos: a fala da legenda caiu perto da fala da transcrição com as mesmas palavras
TEXT_THRESHOLD = 0.3    # parte dos encontros fortes no lugar: certos 0,46–0,66 × outro episódio ≤ 0,15
TEXT_OTHER = 0.2
TEXT_MIN = 20           # encontros fortes: com menos que isto o texto não diz nada
TEXT_NOISE = 2.0        # o texto não acerta menos que isto (o whisper emenda o começo de uma fala no fim da anterior):
#                         ajuste menor = a legenda já está no tempo (lido nos episódios: certos com 0, o texto dava −1,5 a +1,3 s)
TEXT_SMALL = 5.0        # trechos que diferem menos que isto entre si viram um ajuste único


def _agreement(ref, mine, anchors, segments, scale) -> tuple[float, int]:
    ok = total = 0
    for j, found in enumerate(anchors):
        for i, v in found:
            if v >= TEXT_STRONG:
                t = retime(mine[j][0], mine[j][1], 0.0, scale, segments)
                total += 1
                ok += t is not None and abs(t[0] - ref[i][0]) < TEXT_REACH
    return ok / max(total, 1), total


def sync_by_text(ref: list[tuple[float, float, str]], mine: list[tuple[float, float, str]]) -> SyncResult:
    """ref: falas da transcrição já traduzida (tempo do áudio); mine: falas da legenda a sincronizar, com texto."""
    from .translate import strip_for_translation
    ref = sorted((a, b, said) for a, b, t in ref if (said := strip_for_translation(t)))
    mine = sorted((a, b, t) for a, b, t in mine)
    if len(ref) < 10 or len(mine) < 10:
        raise SyncError(tr("poucas falas para comparar pelo texto"))
    ref_t, mine_t = [r[2] for r in ref], [m[2] for m in mine]
    ref_c, mine_c = [(a, b) for a, b, _ in ref], [(a, b) for a, b, _ in mine]
    p = tidy(find_pieces(ref_c, mine_c, 0.5, ref_text=ref_t, text=mine_t, switch=TEXT_SWITCH, anchor_weight=TEXT_ANCHOR),
             mine_c)
    anchors = text_anchors(ref_t, mine_t)
    agree, strong = _agreement(ref_c, mine_c, anchors, p.segments, p.scale)
    if strong < TEXT_MIN:
        raise SyncError(tr("a legenda e a transcrição têm poucas palavras em comum"))
    desc = tr("{0} (falas com as mesmas palavras)", BY_TEXT)
    # trechos que mudam só um pouco são ruído do texto (lido: legenda certa, e o texto punha trechos de −3,6 a −0,6 s): um ajuste só
    offsets = [o for _, o in p.segments if o is not None]
    if len(p.segments) > 1 and max(offsets) - min(offsets) <= TEXT_SMALL:
        one = float(np.median(offsets)) if abs(float(np.median(offsets))) >= TEXT_NOISE else 0.0
        single, _ = _agreement(ref_c, mine_c, anchors, ((0.0, one),), p.scale)
        return SyncResult(round(one, 2), p.scale, round(single, 2), desc, TEXT_THRESHOLD, total=p.total)
    if len(p.segments) == 1 and p.segments[0][1] is not None:
        one = p.segments[0][1] if abs(p.segments[0][1]) >= TEXT_NOISE or p.scale != 1 else 0.0
        return SyncResult(one, p.scale, round(agree, 2), desc, TEXT_THRESHOLD, total=p.total)
    return SyncResult(0.0, p.scale, round(agree, 2), desc, TEXT_THRESHOLD, p.segments, p.dropped, p.total)
