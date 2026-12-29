"""Sincronia entre os áudios de dois vídeos da mesma obra: a dublagem de um (720p) no tempo da imagem do outro (4K).

As falas são outras, mas a música e os efeitos são os mesmos. O que se compara são os "ataques" do som (subidas de energia em 8 faixas de
frequência, a cada 10 ms), na soma dos canais e na diferença entre esquerda e direita, onde quase não há diálogo.

Medido (2026-12-22) em 17 pares dublagem × original de verdade, 20 min cada: certo, confiança 26 a 88 e erro de até 0,03 s; áudio de outra
obra, 3,4 a 5. Janelas de 30 s mostram onde uma versão tem cenas a mais ou a menos.
"""
from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import numpy as np

from .i18n import tr
from .autosync import _DECODERS, RATE, SCALES, SyncError, SyncResult, _fft_size
from .memo import Memo
from .plan import Track
from .probe import MediaInfo

BASIS = tr("som dos dois vídeos")
THRESHOLD = 8.0
_HZ, _HOP, _WIN = 8000, 8000 // RATE, 512
_BANDS = ((50, 150), (150, 300), (300, 600), (600, 1000), (1000, 1600), (1600, 2400), (2400, 3200), (3200, 3900))
_FOUND, _FEATURES = Memo(60), Memo(3)
MAX_SHIFT = 300 * RATE             # até 5 min de diferença no vídeo todo (abertura, resumo, vinheta)
WINDOW, STEP, NEAR = 30 * RATE, 15 * RATE, 120 * RATE
SURE = 8.0                         # janela de 30 s que vale
NUDGE = 0.12 * RATE                # entre trechos, menos que isto é ruído: não vale um corte
ENOUGH = 0.2                       # parte das janelas que tem de achar o seu lugar
SAME = 0.05 * RATE                 # janelas com até 0,05 s de diferença são do mesmo trecho


def _attacks(x: np.ndarray) -> np.ndarray:
    """(16, tempo): subidas de energia por faixa, na soma e na diferença dos canais."""
    x = x.astype(np.float32)
    n = max(0, (len(x) - _WIN) // _HOP + 1)
    window = np.hanning(_WIN).astype(np.float32)
    freq = np.fft.rfftfreq(_WIN, 1 / _HZ)
    where = [np.flatnonzero((freq >= a) & (freq < b)) for a, b in _BANDS]
    out = np.zeros((2 * len(_BANDS), n), dtype=np.float32)
    for half, s in enumerate((x.mean(axis=1), (x[:, 0] - x[:, 1]) / 2)):
        frames = np.lib.stride_tricks.sliding_window_view(s, _WIN)[::_HOP] if n else np.zeros((0, _WIN), np.float32)
        for i in range(0, n, 8000):
            power = np.abs(np.fft.rfft(frames[i:i + 8000] * window, axis=1)) ** 2
            for b, cols in enumerate(where):
                out[half * len(_BANDS) + b, i:i + 8000] = np.log10(power[:, cols[0]:cols[-1] + 1].mean(axis=1) + 10)
    return np.maximum(np.diff(out, axis=1, prepend=out[:, :1]), 0)


def features(info: MediaInfo, audio: Track, ffmpeg: str = "ffmpeg") -> np.ndarray:
    return _FEATURES.get(info.path, audio.stream, lambda: _read(info, audio, ffmpeg))


def _read(info: MediaInfo, audio: Track, ffmpeg: str) -> np.ndarray:
    mix = "pan=stereo|FL<FL+SL+BL+0.7FC|FR<FR+SR+BR+0.7FC," if audio.channels >= 6 else ""      # e respeita os tempos do arquivo
    parts = min(6, max(1, int(info.duration // 240)))
    size = int(info.duration / parts) if parts > 1 else 0

    def read(i: int) -> np.ndarray:
        last = i == parts - 1
        cmd = [ffmpeg, "-v", "error", "-nostdin", *(["-ss", str(i * size)] if i else []), *([] if last else ["-t", str(size + 1)]),
               "-i", str(info.path), "-map", f"0:{audio.stream}", "-af", mix + "aresample=async=1:first_pts=0", "-ac", "2", "-ar", str(_HZ), "-f", "s16le", "-"]
        with _DECODERS:
            r = subprocess.run(cmd, capture_output=True, timeout=1800)
            if r.returncode != 0:
                raise SyncError(r.stderr.decode(errors="replace").strip()[-200:] or tr("não deu para ler o áudio"))
            f = _attacks(np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], dtype=np.int16).reshape(-1, 2))
        if not last:                     # o pedaço seguinte começa no lugar certo
            f = np.pad(f[:, :size * RATE], ((0, 0), (0, max(0, size * RATE - f.shape[1]))))
        return f
    with ThreadPoolExecutor(parts) as pool:
        f = np.concatenate(list(pool.map(read, range(parts))), axis=1)
    if f.shape[1] < 20 * RATE:
        raise SyncError(tr("áudio curto demais para comparar"))
    return _even(f)


def _even(f: np.ndarray) -> np.ndarray:
    f = f - f.mean(axis=1, keepdims=True)
    spread = f.std(axis=1, keepdims=True)
    return np.where(spread > 1e-3, f / np.maximum(spread, 1e-3), 0).astype(np.float32)      # canal calado (áudio mono): não conta


def _lag(a: np.ndarray, b: np.ndarray, low: int, high: int, spectrum=None) -> tuple[int, float]:
    """Atraso k (low ≤ k ≤ high) que melhor faz a[t + k] ≈ b[t], e quanto ele se destaca dos outros."""
    n = _fft_size(max(a.shape[1], b.shape[1]) + max(abs(low), abs(high)) + 1)
    fa = np.fft.rfft(a, n) if spectrum is None else spectrum
    c = np.fft.irfft((fa * np.conj(np.fft.rfft(b, n))).sum(axis=0), n)
    k = np.arange(low, high + 1)
    v = c[k % n]
    i = int(np.argmax(v))
    return int(k[i]), float((v[i] - v.mean()) / (v.std() or 1.0))


def _stretch(f: np.ndarray, scale: float) -> np.ndarray:
    if scale == 1:
        return f
    n = int(f.shape[1] * scale)
    at = np.arange(n) / scale
    return np.stack([np.interp(at, np.arange(f.shape[1]), row) for row in f]).astype(np.float32)


def align(ref: np.ndarray, dub: np.ndarray) -> SyncResult:
    """O que fazer com os tempos do segundo áudio para ele acompanhar o primeiro."""
    n = _fft_size(max(ref.shape[1], int(dub.shape[1] * max(SCALES)) + 1) + MAX_SHIFT + 1)
    spectrum = np.fft.rfft(ref, n)

    def whole(scale):
        b = _stretch(dub, scale)
        c = np.fft.irfft((spectrum * np.conj(np.fft.rfft(b, n))).sum(axis=0), n)
        v = np.concatenate([c[n - MAX_SHIFT:], c[:MAX_SHIFT + 1]])
        i = int(np.argmax(v))
        return i - MAX_SHIFT, float((v[i] - v.mean()) / (v.std() or 1.0)), scale
    first = whole(1.0)
    rest = [whole(s) for s in SCALES if s != 1]
    best = max(rest, key=lambda r: r[1])
    lag, conf, scale = best if best[1] > max(first[1] * 1.3, 6) else first
    dub = _stretch(dub, scale)

    # cada 30 s do original: onde está no outro áudio
    def look(i):
        a = ref[:, i:i + WINDOW]
        start = i - lag - NEAR                    # a[t] é ref[i + t]; procura em dub[start …]
        lo, hi = max(0, start), min(dub.shape[1], i - lag + WINDOW + NEAR)
        if hi - lo < WINDOW or not a.any():
            return None
        k, c = _lag(dub[:, lo:hi], a, 0, hi - lo - WINDOW)
        return (i, i - (lo + k), c) if c >= SURE else None
    with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
        spots = list(range(0, max(1, ref.shape[1] - WINDOW), STEP))
        seen = [x for x in pool.map(look, spots) if x]
    groups: list[list] = []
    for x in seen:
        if groups and abs(x[1] - np.median([y[1] for y in groups[-1]])) <= SAME:
            groups[-1].append(x)
        else:
            groups.append([x])
    groups = [g for g in groups if len(g) > 1 or g[0][2] >= 2 * SURE]
    merged: list[list] = []
    for g in groups:                              # uma janela enganada no meio não divide o trecho
        if merged and abs(np.median([y[1] for y in g]) - np.median([y[1] for y in merged[-1]])) <= NUDGE:
            merged[-1] += g
        else:
            merged.append(list(g))
    if sum(map(len, merged)) < max(1, ENOUGH * len(spots)):   # quase nenhum trecho concorda: não é a mesma obra
        return SyncResult(round(lag / RATE, 2), scale, min(conf, THRESHOLD - 0.1), BASIS, THRESHOLD)
    lags = [int(round(np.median([y[1] for y in g]))) for g in merged]
    strength = max(conf, float(np.median([y[2] for g in merged for y in g])))
    if len(merged) == 1:
        return SyncResult(round(lags[0] / RATE, 2), scale, strength, BASIS, THRESHOLD)
    segments, dropped = [(0.0, round(lags[0] / RATE, 2))], 0.0
    for g, h, a, b in zip(merged, merged[1:], lags, lags[1:]):
        lo = max(0, g[-1][0] - a)                 # no tempo do outro áudio: da última janela de um até a primeira do outro
        hi = min(dub.shape[1], h[0][0] - b + WINDOW)
        cut, skip = _cut(ref, dub, a, b, lo, hi)
        if skip:
            segments.append((round(cut / RATE, 2), None))
            dropped += skip / RATE
        segments.append((round((cut + skip) / RATE, 2), round(b / RATE, 2)))
    return SyncResult(0.0, scale, strength, BASIS, THRESHOLD, tuple(segments), int(dropped), int(dub.shape[1] / RATE))


def _cut(ref, dub, a: int, b: int, lo: int, hi: int) -> tuple[int, int]:
    """(onde o atraso muda de a para b, quanto do outro áudio sai), em amostras do outro áudio. Se ele tem uma cena a mais (b < a),
    ela sai inteira e o som continua sem buraco; se falta uma cena nele, fica um silêncio ali."""
    def fit(shift):
        t = np.arange(lo, hi)
        ok = (t + shift >= 0) & (t + shift < ref.shape[1])
        s = np.zeros(hi - lo)
        s[ok] = (ref[:, t[ok] + shift] * dub[:, t[ok]]).sum(axis=0)
        return np.concatenate([[0.0], np.cumsum(s)])
    before, after = fit(a), fit(b)
    skip = max(0, a - b)
    m = max(1, len(before) - skip)
    value = before[:m] + after[-1] - after[skip:skip + m]
    return lo + int(np.argmax(value)), skip


def sync_audio(info: MediaInfo, tracks: list[Track], other: MediaInfo, audio: Track | None = None) -> SyncResult:
    """Ajuste para as faixas de `other` acompanharem `info`. audio: o áudio de `other` que vai entrar (ou o primeiro).
    `other` pode ser o próprio vídeo: um áudio dele fora de tempo com os outros."""
    inside = other.path == info.path
    mine = [t for t in tracks if t.kind == "audio" and t.donor is None and not (inside and t.stream == audio.stream)]
    theirs = [Track("audio", stream=s.index, channels=s.channels, language=s.language) for s in other.audios]
    if not mine or not theirs:
        raise SyncError(tr("um dos dois não tem áudio para comparar"))
    chosen = next((t for t in theirs if audio is not None and t.stream == audio.stream), theirs[0])
    ref = next((t for t in mine if t.default), mine[0])

    def compare(a: Track, b: Track) -> SyncResult:
        extra = (a.stream, str(other.path), os.stat(other.path).st_mtime_ns, b.stream)
        return _FOUND.get(info.path, extra, partial(lambda a, b: align(features(info, a), features(other, b)), a, b))
    result = compare(ref, chosen)
    if result.reliable or inside:
        return result
    # sem certeza (dublagem com outra música…): os dois vídeos podem ter o mesmo áudio original
    for b in theirs:
        a = next((t for t in mine if t.language[:2] == b.language[:2] != "un"), None)
        if a is not None and (a.stream, b.stream) != (ref.stream, chosen.stream):
            better = compare(a, b)
            if better.confidence > result.confidence:
                result = better
    return result
