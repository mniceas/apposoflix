"""Tamanho do vídeo comprimido, antes de comprimir: comprime trechos curtos do próprio arquivo, com as opções escolhidas.

O peso varia muito de cena para cena: poucos trechos erram até 50%. Por isso são muitos trechos curtos, e:
- MKV: o índice do arquivo diz onde o original pesa mais. Essas cenas são mais sorteadas (e descontadas na conta), porque
  são elas que decidem o tamanho final.
- Sem índice (MP4…): trechos por igual, comparando cada um com o quanto ele pesa no original.
- Acima de Full HD, no processador, um trecho leva uns 8 s: a maioria é medida em meia resolução (uns 2 s), e alguns, medidos
  dos dois jeitos, dizem quanto isso vale na resolução de verdade.
Medido contra vídeos comprimidos inteiros: com 40 trechos, erro de até ~12% em 9 de cada 10 contas."""
from __future__ import annotations

import functools
import re
import subprocess
import time
from bisect import bisect_left
from itertools import accumulate
from dataclasses import dataclass, field, replace
from pathlib import Path
from statistics import fmean

from .i18n import tr
from .mkvindex import weight_curve
from .plan import AV1_PRESETS, Options, video_codec
from .probe import MediaInfo

CLIPS, SECONDS = 40, 3.0        # trechos por conta (um vídeo, ou divididos entre os da temporada)
SHOW_AT = 6                     # com menos que isso o número ainda pula demais para mostrar
ENOUGH_AT, ENOUGH = 16, 0.12    # a partir de tantos trechos, para quando a margem já é pequena
BUDGET = 120                    # segundos de medida por conta: em 4K, no processador, cada trecho leva uns 8 (fica a margem maior)
VIDEOS = 8                      # de quantos vídeos parecidos da aba saem os trechos; os outros seguem a mesma conta
GOLDEN = 0.6180339887           # espalha os trechos por igual, qualquer que seja a quantidade já feita
MIN_GPU_HEIGHT = 480            # imagem minúscula já travou o codificador da placa: nela não há o que estimar
# O trecho curto demora mais por segundo do que o vídeo inteiro (abrir o arquivo, encher os núcleos). Medido no processador: 0,58 em
# 1080p e 0,70 em 4K. Depois do primeiro vídeo comprimido no PC, vale o que ele levou de verdade (config.encode_pace).
PACE = {"libsvtav1": 0.65, "av1_vaapi": 0.55}
_KBPS = {"truehd": 4000, "flac": 1500, "dts": 1509, "pcm_s16le": 1536, "pcm_s24le": 2304}      # sem a taxa no arquivo


@dataclass
class Sample:
    source: float               # bytes por segundo do trecho no original
    output: float               # e comprimido (0 = só medido em meia resolução)
    seconds: float = field(default=0.0, kw_only=True)      # quanto demorou para medir
    share: float = 0.0          # parte do original que o vídeo inteiro ocuparia, por este trecho sorteado pelo peso (0 = por igual)
    quick: float = 0.0          # comprimido em meia resolução
    weight: float = 0.0         # share = output × weight
    encode: float = field(default=0.0, kw_only=True)       # segundos só da compressão com as opções de verdade


@dataclass
class Size:
    """O que se sabe do tamanho de um vídeo."""
    video: float                # bytes da imagem comprimida
    error: float                # margem (0,1 = 10% para cima ou para baixo, em 9 de cada 10)


def audio_rate(info: MediaInfo, index: int) -> float:
    """Bytes por segundo de uma faixa de áudio."""
    s = next((s for s in info.streams if s.index == index), None)
    if s is None:
        return 0.0
    kbps = s.bit_rate / 1000 or _KBPS.get(s.codec) or 64 * max(1, s.channels)
    return kbps * 125


def video_rate(info: MediaInfo) -> float:
    """Bytes por segundo da imagem no original: o arquivo menos os áudios."""
    if not info.duration:
        return 0.0
    whole = info.size / info.duration
    return max(whole * 0.2, whole - sum(audio_rate(info, a.index) for a in info.audios))


def tracks_size(info: MediaInfo, tracks) -> float:
    """Bytes dos áudios que ficam (os de outro vídeo também)."""
    return sum(audio_rate(t.donor or info, t.stream) * info.duration for t in tracks if t.kind == "audio" and t.keep and t.stream is not None)


def possible(info: MediaInfo | None, opt: Options) -> bool:
    if info is None or not info.videos or info.duration < 2 * SECONDS or not info.size:
        return False
    v = info.videos[0]
    return not v.dolby_only and (opt.av1_encoder != "av1_vaapi" or v.height >= MIN_GPU_HEIGHT)


def key(info: MediaInfo, opt: Options) -> tuple:
    """Trechos já feitos servem para o mesmo arquivo com as mesmas opções."""
    return str(info.path), info.size, opt.av1_encoder, opt.av1_preset


def alike(info: MediaInfo) -> tuple:
    """Vídeos que comprimem do mesmo jeito: a conta de um serve para o outro."""
    v = info.videos[0]
    return v.codec, v.height, v.bits, round(v.fps)


@functools.lru_cache(maxsize=64)
def _draw(path: Path, size: int, duration: float, audio: float) -> tuple[list[float], list[float]] | None:
    """(chance acumulada, chance de cada trecho) de SECONDS em SECONDS; None = o arquivo não diz onde pesa."""
    curve = weight_curve(path)
    if len(curve) < 8 or duration / len(curve) > 20:
        return None
    curve.append((max(duration, curve[-1][0] + 0.001), max(size, curve[-1][1])))
    heavy, k = [], 0

    def upto(t: float) -> float:
        nonlocal k
        while k < len(curve) - 2 and curve[k + 1][0] < t:
            k += 1
        (a, x), (b, y) = curve[k], curve[k + 1]
        return x + (y - x) * min(1.0, max(0.0, (t - a) / (b - a)))
    before = upto(0.0)
    for n in range(int((duration - SECONDS) / SECONDS) + 1):
        now = upto((n + 1) * SECONDS)
        heavy.append(max(1.0, now - before - audio * SECONDS) ** 2)
        before = now
    whole = sum(heavy)
    chance = [0.75 * h / whole + 0.25 / len(heavy) for h in heavy]
    return list(accumulate(chance)), chance


def clip(info: MediaInfo, n: int) -> tuple[float, float]:
    """(onde começa o trecho n, quantas vezes a taxa dele vale na média do vídeo; 0 = sorteio por igual)."""
    u = (n + 1) * GOLDEN % 1
    draw = _draw(info.path, info.size, info.duration, sum(audio_rate(info, a.index) for a in info.audios))
    if draw is None:
        return u * max(0.0, info.duration - SECONDS), 0.0
    total, chance = draw
    k = min(bisect_left(total, u), len(chance) - 1)
    return k * SECONDS, 1 / (chance[k] * len(chance))


def slow(video, opt: Options) -> bool:
    """Cada trecho demora tanto que vale medir a maioria em meia resolução?"""
    return opt.av1_encoder == "libsvtav1" and video.width * video.height > 2_600_000


def _both(n: int) -> bool:
    """Estes trechos são medidos dos dois jeitos."""
    return n < 3 or n % 6 == 0


def _quick_codec(opt: Options) -> list[str]:
    q = AV1_PRESETS[opt.av1_preset][opt.av1_encoder]
    return ["-vf", "scale=iw/2:-2", "-c:v", "libsvtav1", "-crf", str(q), "-preset", "10", "-pix_fmt", "yuv420p10le", "-svtav1-params", "tune=0"]


def complete(samples: list[Sample]) -> tuple[list[Sample], float]:
    """(trechos com o tamanho de verdade, margem que isso acrescenta): os de meia resolução passam pela reta dos medidos dos dois jeitos."""
    full = [s for s in samples if s.output or not s.quick]
    pairs = [s for s in full if s.quick]              # medidos dos dois jeitos
    if len(full) == len(samples) or len(pairs) < 3:
        return full, 0.0
    k, mx, my = len(pairs), fmean(s.quick for s in pairs), fmean(s.output for s in pairs)
    xx = sum((s.quick - mx) ** 2 for s in pairs)
    slope = sum((s.quick - mx) * (s.output - my) for s in pairs) / xx if xx else 0.0
    slope = min(max(slope, 0.5 * my / mx), 1.5 * my / mx)         # poucos pares: um trecho estranho não entorta tudo

    def real(quick: float) -> float:
        return max(my + slope * (quick - mx), 0.3 * quick * my / mx)
    out = [s if s.output or not s.quick else replace(s, output=(o := real(s.quick)), share=o * s.weight) for s in samples]
    left = sum((s.output - real(s.quick)) ** 2 for s in pairs) / (k - 2)
    return out, 1.65 * (left / k) ** 0.5 / fmean(s.output for s in out)


def sample(info: MediaInfo, opt: Options, n: int, stopped=lambda: False, seen: dict | None = None,
           ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> Sample | None:
    """Comprime o trecho n (nada é gravado). None = parou no meio; erro do ffmpeg = RuntimeError. seen: o que já foi feito
    com estas opções (a mesma cena pesada pode ser sorteada de novo)."""
    (at, counts), v = clip(info, n), info.videos[0]
    seen = {} if seen is None else seen

    def result(source: float, output: float, quick: float) -> Sample:
        rate = video_rate(info)
        weight = counts / rate if rate else 0.0
        return Sample(source, output, output * weight, quick, weight)

    def size(codec: list[str]) -> float | None:
        text = _run([*cmd, *codec, "-f", "null", "-"], stopped)
        if text is None:
            return None
        found = re.findall(r"video:\s*(\d+)\s*[kK]i?B", text)           # “video:123KiB audio:…”, no resumo do fim
        if not found or not int(found[-1]):
            raise RuntimeError(tr("a amostra não saiu: ") + " | ".join(text.strip().splitlines()[-3:]))
        return int(found[-1]) * 1024 / SECONDS
    if (info.path, at) in seen:
        return result(*seen[info.path, at])
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-v", "info", "-nostats"]
    if opt.av1_encoder == "av1_vaapi":
        cmd += ["-vaapi_device", opt.vaapi_device]
    cmd += ["-ss", f"{at:.3f}", "-t", str(SECONDS), "-i", str(info.path), "-map", f"0:{v.index}"]
    half = slow(v, opt)
    quick = size(_quick_codec(opt)) if half else 0.0
    began = time.monotonic()
    real = quick is not None and (not half or _both(n))
    output = size(video_codec(v, opt)) if real else 0.0
    encode = time.monotonic() - began if real else 0.0
    if quick is None or output is None:
        return None
    a, b = info.start + at, info.start + at + SECONDS
    if counts:
        seen[info.path, at] = 0.0, output, quick
        return replace(result(0.0, output, quick), encode=encode)
    packets = _run([ffprobe, "-v", "error", "-select_streams", str(v.index), "-show_entries", "packet=pts_time,size", "-of", "csv=p=0",
                    "-read_intervals", f"{a:.3f}%{b + 0.5:.3f}", str(info.path)], stopped)
    if packets is None:
        return None
    total = 0
    for line in packets.split():
        at_time, _, weight = line.partition(",")
        try:
            if a <= float(at_time) < b:
                total += int(weight.split(",")[0])
        except ValueError:                 # "N/A" ou aviso do ffprobe
            pass
    seen[info.path, at] = total / SECONDS, output, quick
    return replace(result(total / SECONDS, output, quick), encode=encode)


def pace_clips(info: MediaInfo, opt: Options) -> list[int]:
    """Os trechos que bastam para saber o ritmo: só os comprimidos com as opções de verdade."""
    half = slow(info.videos[0], opt)
    return [n for n in range(CLIPS) if not half or _both(n)][:SHOW_AT]


def _run(cmd: list[str], stopped) -> str | None:
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    while True:
        try:
            return p.communicate(timeout=0.2)[0]
        except subprocess.TimeoutExpired:
            if stopped():
                p.kill()
                p.communicate()
                return None


def predict(samples: list[Sample], rate: float, duration: float) -> Size | None:
    """O vídeo inteiro, a partir dos trechos."""
    samples, extra = complete(samples)
    size = _predict(samples, rate, duration)
    return Size(size.video, (size.error ** 2 + extra ** 2) ** 0.5) if size else None


def _predict(samples: list[Sample], rate: float, duration: float) -> Size | None:
    drawn = [s.share for s in samples if s.share]
    if 2 * len(drawn) >= len(samples) >= 3 and len(drawn) >= 3:
        n, mean = len(drawn), fmean(drawn)
        left = sum((x - mean) ** 2 for x in drawn) / (n - 1)
        return Size(mean * rate * duration, 1.65 * (left / n) ** 0.5 / mean)
    samples = [s for s in samples if not s.share]
    if len(samples) < 3:
        return None
    # reta entre o peso no original e o comprimido, na taxa média do original
    n = len(samples)
    mx, my = fmean(s.source for s in samples), fmean(s.output for s in samples)
    xx = sum((s.source - mx) ** 2 for s in samples)
    slope = max(0.0, sum((s.source - mx) * (s.output - my) for s in samples) / xx) if xx else 0.0
    guess = my + slope * (rate - mx) if rate else my
    guess = min(max(guess, my * 0.4), my * 2.5)          # taxa do original mal calculada não leva a conta para longe
    left = sum((s.output - my - slope * (s.source - mx)) ** 2 for s in samples) / max(1, n - 2)
    return Size(guess * duration, 1.65 * (left / n) ** 0.5 / guess if guess else 1.0)


@dataclass
class Book:
    """Os trechos já medidos na aba."""
    done: dict[tuple, dict[int, Sample]] = field(default_factory=dict)

    def missing(self, infos: list[MediaInfo], opt: Options) -> list[tuple[MediaInfo, int]]:
        """Trechos que ainda faltam, na ordem de fazer: um de cada vídeo por vez."""
        groups: dict[tuple, list[MediaInfo]] = {}
        for i in infos:
            if possible(i, opt):
                groups.setdefault(alike(i), []).append(i)
        jobs = []
        for group in groups.values():
            step = max(1.0, len(group) / VIDEOS)
            some = [group[int(k * step)] for k in range(min(VIDEOS, len(group)))]
            each = -(-CLIPS // len(some))
            if self._enough(some, opt):
                continue
            jobs += [(n, i) for n in range(each) for i in some if n not in self.done.get(key(i, opt), {})]
        return [(i, n) for n, i in sorted(jobs, key=lambda j: j[0])]

    def _enough(self, some: list[MediaInfo], opt: Options) -> bool:
        got = [s for i in some for s in self.done.get(key(i, opt), {}).values()]
        if len(got) >= SHOW_AT and sum(s.seconds for s in got) >= BUDGET:
            return True
        size = predict(got, video_rate(some[0]), some[0].duration) if len(got) >= ENOUGH_AT else None
        return size is not None and size.error <= ENOUGH

    def count(self, infos: list[MediaInfo], opt: Options) -> int:
        """Quantos trechos destes vídeos já foram medidos."""
        return sum(len(self.done.get(key(i, opt), {})) for i in infos)

    def add(self, info: MediaInfo, opt: Options, n: int, s: Sample) -> None:
        self.done.setdefault(key(info, opt), {})[n] = s

    def time(self, info: MediaInfo, opt: Options, others: list[MediaInfo] = ()) -> float | None:
        """Segundos para comprimir o vídeo inteiro no ritmo dos trechos, sem o desconto de PACE."""
        took = [s.encode for i in (info, *(o for o in others if o is not info and possible(o, opt) and alike(o) == alike(info)))
                for s in self.done.get(key(i, opt), {}).values() if s.encode]
        return fmean(took) / SECONDS * info.duration if len(took) >= 2 else None

    def size(self, info: MediaInfo, opt: Options, others: list[MediaInfo] = ()) -> Size | None:
        """Pelos trechos dele; se forem poucos, também pelos dos vídeos parecidos."""
        if not possible(info, opt):
            return None
        mine = list(self.done.get(key(info, opt), {}).values())
        if len(mine) < CLIPS // 2:
            mine += [s for o in others if o is not info and possible(o, opt) and alike(o) == alike(info)
                     for s in self.done.get(key(o, opt), {}).values()]
        return predict(mine, video_rate(info), info.duration) if len(mine) >= SHOW_AT else None
