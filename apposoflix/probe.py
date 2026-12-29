"""Lê as faixas de um arquivo de mídia com o ffprobe."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr

# Legendas de imagem (não viram texto: não entram em MP4)
IMAGE_SUB_CODECS = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}
# Áudios que o MP4 não aceita bem (TrueHD só com -strict, alguns DTS…): avisar e sugerir MKV
MP4_BAD_AUDIO = {"truehd", "mlp", "pcm_s16be", "pcm_s24be", "pcm_bluray", "pcm_dvd", "vorbis", "wmav2", "cook", "ra_144"}


@dataclass
class Stream:
    index: int            # índice absoluto no arquivo (para o -map 0:N)
    kind: str             # video | audio | subtitle | attachment | data
    codec: str
    language: str = "und"
    title: str = ""
    default: bool = False
    forced: bool = False
    channels: int = 0
    attached_pic: bool = False  # capa (mjpeg/png) marcada como vídeo
    sdh: bool = False           # disposição hearing_impaired
    width: int = 0
    height: int = 0
    fps: float = 0.0            # quadros por segundo (vídeo)
    bit_rate: int = 0           # bits por segundo, se o arquivo diz (0 = não diz)
    bits: int = 8               # bits por cor (vídeo)
    hdr: bool = False           # HDR (PQ ou HLG)
    dolby: int = 0              # perfil do Dolby Vision (0 = não tem)
    dolby_base: int = 0         # o que aparece sem o Dolby Vision: 1 = HDR10, 2 = SDR, 4 = HLG
    dolby_only: bool = False    # sem o Dolby Vision as cores saem erradas (perfil 5)
    count: int = 0              # legendas: quantas falas, se o arquivo diz (0 = não diz)

    def describe(self) -> str:
        parts = [self.language if self.language != "und" else "?", self.codec]
        if self.channels:
            parts.append({1: "mono", 2: tr("estéreo"), 6: "5.1", 8: "7.1"}.get(self.channels, tr("{0} canais", self.channels)))
        if self.title:
            parts.append(f"“{self.title}”")
        return " · ".join(parts)


@dataclass
class MediaInfo:
    path: Path
    duration: float = 0.0          # segundos
    size: int = 0
    format_name: str = ""
    streams: list[Stream] = field(default_factory=list)
    title: str = ""                # título interno do arquivo
    start: float = 0.0             # em que tempo o arquivo começa (o ffmpeg desconta ao extrair)
    chapters: list = field(default_factory=list)   # (segundos, nome ou "") de cada capítulo
    variants: dict = field(default_factory=dict)   # faixa → "pt-br"/"pt-pt" pelo texto (legenda marcada só "por")

    def of(self, kind: str) -> list[Stream]:
        return [s for s in self.streams if s.kind == kind]

    @property
    def videos(self):
        return [s for s in self.of("video") if not s.attached_pic]

    @property
    def audios(self):
        return self.of("audio")

    @property
    def subtitles(self):
        return self.of("subtitle")

    @property
    def attachments(self):
        return self.of("attachment")


def _rate(text: str) -> float:
    """"24000/1001" → 23.976."""
    try:
        num, _, den = text.partition("/")
        return round(float(num) / float(den or 1), 3) if float(den or 1) else 0.0
    except ValueError:
        return 0.0


def _whole(text) -> int:
    try:
        return int(text or 0)
    except ValueError:                     # "N/A"
        return 0


class ProbeError(RuntimeError):
    pass


def probe(path: str | Path, ffprobe: str = "ffprobe") -> MediaInfo:
    path = Path(path)
    cmd = [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-show_chapters", str(path)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout
    except FileNotFoundError as e:
        raise ProbeError(tr("ffprobe não encontrado (instale o ffmpeg)")) from e
    except subprocess.CalledProcessError as e:
        raise ProbeError(tr("não deu para ler {0}: {1}", path.name, e.stderr.strip()[:200])) from e
    data = json.loads(out or "{}")
    fmt = data.get("format", {})
    info = MediaInfo(path, float(fmt.get("duration") or 0), int(fmt.get("size") or 0), fmt.get("format_name", ""))
    info.title = next((str(v) for k, v in (fmt.get("tags") or {}).items() if k.lower() == "title"), "")
    try:
        info.start = float(fmt.get("start_time") or 0)
    except ValueError:                     # "N/A"
        pass
    for c in data.get("chapters", []):
        name = next((str(v) for k, v in (c.get("tags") or {}).items() if k.lower() == "title"), "")
        info.chapters.append((float(c.get("start_time") or 0), name.strip()))
    for s in data.get("streams", []):
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        disp = s.get("disposition") or {}
        dovi = next((d for d in s.get("side_data_list") or [] if "dv_profile" in d), {})
        pix = s.get("pix_fmt") or ""
        count = next((v for k, v in tags.items() if k.startswith("number_of_frames")), "")     # posto pelo mkvmerge
        info.streams.append(Stream(
            index=int(s["index"]),
            kind=s.get("codec_type", "data"),
            codec=s.get("codec_name") or tags.get("mimetype", "?"),
            language=tags.get("language", "und") or "und",
            title=tags.get("title", "") or tags.get("filename", ""),
            default=bool(disp.get("default")),
            forced=bool(disp.get("forced")),
            channels=int(s.get("channels") or 0),
            attached_pic=bool(disp.get("attached_pic")),
            sdh=bool(disp.get("hearing_impaired")),
            width=int(s.get("width") or 0),
            height=int(s.get("height") or 0),
            count=int(count) if s.get("codec_type") == "subtitle" and str(count).isdigit() else 0,
            bit_rate=_whole(s.get("bit_rate")) or _whole(next((v for k, v in tags.items() if k == "bps" or k.startswith("bps-")), 0)),
            bits=12 if "12" in pix[-4:] else 10 if "10" in pix[-4:] else 8,      # yuv420p10le, p010le, yuv420p12le…
            hdr=s.get("color_transfer") in ("smpte2084", "arib-std-b67"),
            dolby=int(dovi.get("dv_profile") or 0),
            dolby_base=int(dovi.get("dv_bl_signal_compatibility_id") or 0),
            dolby_only=bool(dovi) and not int(dovi.get("dv_bl_signal_compatibility_id") or 0),
            fps=_rate(s.get("avg_frame_rate") or s.get("r_frame_rate") or ""),
        ))
    return info
