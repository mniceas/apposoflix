"""Monta o comando do ffmpeg para um vídeo a partir da lista de faixas escolhida (áudios e legendas).

Cada vídeo tem a sua lista de `Track`: as faixas que já estão dentro do arquivo e as legendas de
arquivos externos. O usuário marca o que fica, idioma, nome, padrão e forçada de cada uma.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .naming import LANGUAGES, SubTags
from .probe import IMAGE_SUB_CODECS, MP4_BAD_AUDIO, MediaInfo

TEMP_TAG = ".apposoflix-tmp"

# Qualidade da compressão AV1 por codificador. Medido num trecho de Blu-ray de anime (11 Mbps):
#   CPU crf 28 → 13,6% do tamanho, VMAF 91,9; crf 34 → 9,8%, VMAF 91,7 (~0,6x o tempo real)
#   GPU (RX 7600) global_quality 90 → 11,8%, VMAF 89,8 (~16x o tempo real)
# A GPU usa -global_quality (escala 0-255 do AV1); -qp é ignorado pelo av1_vaapi.
AV1_PRESETS = {
    "high":     {"libsvtav1": 26, "av1_vaapi": 75},
    "balanced": {"libsvtav1": 32, "av1_vaapi": 95},
    "compact":  {"libsvtav1": 38, "av1_vaapi": 125},
}
# Códigos ISO 639-2 → chave em LANGUAGES (para mostrar o nome do idioma das faixas do vídeo)
_CODE_TO_KEY = {"por": "por", "pob": "pt-br", "eng": "eng", "spa": "spa", "jpn": "jpn", "fre": "fre", "fra": "fre",
                "ger": "ger", "deu": "ger", "ita": "ita", "kor": "kor", "chi": "chi", "zho": "chi", "rus": "rus"}


def language_key(code: str) -> str:
    """Código de idioma de uma faixa (por, eng, hun…) → chave usada na interface."""
    code = (code or "und").lower()
    return _CODE_TO_KEY.get(code, code)


def language_code(key: str) -> str:
    """Chave da interface (pt-br, eng, hun…) → código ISO 639-2 gravado no arquivo."""
    return LANGUAGES[key].code if key in LANGUAGES else key


def language_name(key: str) -> str:
    return LANGUAGES[key].name if key in LANGUAGES else key


@dataclass
class Track:
    kind: str                      # audio | subtitle
    stream: int | None = None      # índice no vídeo original; None = arquivo externo
    path: Path | None = None       # arquivo de legenda externo
    codec: str = ""
    channels: int = 0
    keep: bool = True
    language: str = "und"          # chave (pt-br, eng…) ou código ISO
    title: str = ""
    default: bool = False
    forced: bool = False
    sdh: bool = False
    orig_title: str = ""           # nome que a faixa tinha no arquivo
    # Como a faixa foi reconhecida (para copiar a configuração de um episódio para os outros)
    origin: tuple = ()

    @property
    def external(self) -> bool:
        return self.path is not None

    @property
    def image(self) -> bool:
        if self.external:
            return self.path.suffix.lower() == ".sup"
        return self.codec in IMAGE_SUB_CODECS

    def auto_title(self) -> str:
        """Nome sugerido para uma legenda nova: o idioma (+ forçada/SDH)."""
        t = language_name(self.language) or "Legenda"
        if self.forced:
            t += " (forçada)"
        if self.sdh:
            t += " (SDH)"
        return t

    def final_title(self) -> str:
        return self.title if (self.title or not self.external) else self.auto_title()

    def describe_format(self) -> str:
        if self.external:
            return self.path.suffix.lower().lstrip(".")
        parts = [self.codec]
        if self.channels:
            parts.append({1: "mono", 2: "estéreo", 6: "5.1", 8: "7.1"}.get(self.channels, f"{self.channels} canais"))
        return " ".join(parts)


def external_track(path: Path, tags: SubTags, origin: bool = True) -> Track:
    return Track("subtitle", path=path, codec=path.suffix.lower().lstrip("."), language=tags.language,
                 forced=tags.forced, sdh=tags.sdh,
                 origin=("file", tags.language, tags.forced, tags.sdh, path.suffix.lower()) if origin else ())


def tracks_from(info: MediaInfo, subtitle_files: list[tuple[Path, SubTags]] = ()) -> list[Track]:
    """Faixas de um vídeo: as que já estão nele + legendas externas pareadas.

    Se chega uma legenda externa em pt-BR/português (não forçada), ela vira a padrão e as
    legendas antigas deixam de ser padrão.
    """
    tracks: list[Track] = []
    n = {"audio": 0, "subtitle": 0}
    for s in info.audios + info.subtitles:
        tracks.append(Track(s.kind, stream=s.index, codec=s.codec, channels=s.channels,
                            language=language_key(s.language), title=s.title, orig_title=s.title,
                            default=s.default, forced=s.forced, origin=("in", s.kind, n[s.kind])))
        n[s.kind] += 1
    # Arquivos com mais de uma faixa padrão do mesmo tipo (acontece): fica só a primeira
    for kind in ("audio", "subtitle"):
        seen = False
        for t in tracks:
            if t.kind == kind and t.default:
                t.default = not seen
                seen = True
    new = [external_track(p, t) for p, t in subtitle_files]
    main = next((t for t in new if t.language in ("pt-br", "por") and not t.forced and not t.sdh), None)
    if main:
        for t in tracks:
            if t.kind == "subtitle":
                t.default = False
        main.default = True
    return tracks + new


@dataclass
class Options:
    container: str = "mkv"                  # mkv | mp4
    video: str = "copy"                     # copy | av1
    av1_encoder: str = "libsvtav1"          # libsvtav1 (CPU, menor e melhor) | av1_vaapi (GPU, ~10x mais rápida)
    av1_preset: str = "balanced"            # high | balanced | compact (ver AV1_PRESETS)
    output_dir: Path | None = None          # None = mesma pasta do vídeo
    name_template: str = "{name}"           # {name} = nome do vídeo sem extensão
    replace_original: bool = False          # manda o original para a lixeira no fim
    trash_subtitles: bool = False           # manda as legendas embutidas para a lixeira no fim
    vaapi_device: str = "/dev/dri/renderD128"


@dataclass
class Plan:
    source: MediaInfo
    output: Path            # caminho final
    temp_output: Path       # onde o ffmpeg escreve (renomeado no fim)
    args: list[str]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)   # impede de rodar
    used_subtitles: list[Path] = field(default_factory=list)  # arquivos de legenda que entraram no vídeo
    replace_original: bool = False
    trash_subtitles: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


def detect_charset(path: Path) -> str:
    """UTF-8 (com ou sem BOM), UTF-16 com BOM, senão Windows-1252 (o comum em legendas em português)."""
    raw = path.read_bytes()[:200_000]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "UTF-16"
    try:
        raw.decode("utf-8")
        return "UTF-8"
    except UnicodeDecodeError:
        return "CP1252"


def output_path(info: MediaInfo, opt: Options) -> Path:
    folder = opt.output_dir or info.path.parent
    name = opt.name_template.format(name=info.path.stem).strip() or info.path.stem
    out = folder / f"{name}.{opt.container}"
    if out == info.path and not opt.replace_original:
        out = folder / f"{name} [ApposoFlix].{opt.container}"
    return out


def build(info: MediaInfo, tracks: list[Track], opt: Options, ffmpeg: str = "ffmpeg") -> Plan:
    mp4 = opt.container == "mp4"
    out = output_path(info, opt)
    temp = out.with_name(out.stem + TEMP_TAG + out.suffix)
    plan = Plan(info, out, temp, [], replace_original=opt.replace_original, trash_subtitles=opt.trash_subtitles)
    w, err = plan.warnings, plan.errors

    args = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
    if opt.video == "av1" and opt.av1_encoder == "av1_vaapi":
        args += ["-vaapi_device", opt.vaapi_device]
    args += ["-i", str(info.path)]

    audios, subs = [], []   # (Track, origem para o -map)
    next_input = 1
    for t in tracks:
        if not t.keep:
            continue
        name = t.path.name if t.external else f"{language_name(t.language)} {t.describe_format()}"
        if t.kind == "subtitle" and mp4 and t.image:
            w.append(f"legenda de imagem ({name}) não cabe em MP4: ficou de fora (use MKV)")
            continue
        if t.kind == "audio" and mp4 and t.codec in MP4_BAD_AUDIO:
            err.append(f"o áudio {name} não é compatível com MP4 (use MKV para não recomprimir)")
        if t.external:
            if not t.path.exists():
                err.append(f"a legenda {t.path.name} não existe mais")
                continue
            if not t.image:
                args += ["-sub_charenc", detect_charset(t.path)]
            args += ["-i", str(t.path)]
            src = f"{next_input}:0"
            next_input += 1
            plan.used_subtitles.append(t.path)
        else:
            src = f"0:{t.stream}"
        (audios if t.kind == "audio" else subs).append((t, src))
        if t.kind == "subtitle" and mp4 and t.codec in ("ass", "ssa"):
            w.append(f"{name}: em MP4 a legenda ASS perde cores, posições e fontes")

    if info.audios and not audios:
        err.append("nenhuma faixa de áudio marcada (o vídeo ficaria mudo)")
    dropped = [t for t in tracks if t.kind == "audio" and not t.keep]
    if dropped and audios:
        w.append("áudios removidos: " + ", ".join(f"{language_name(t.language)} {t.describe_format()}" for t in dropped))

    videos = info.videos
    if not videos:
        err.append("o arquivo não tem vídeo")
    maps = ["-map", f"0:{videos[0].index}"] if opt.video == "av1" and videos else \
           [x for v in videos for x in ("-map", f"0:{v.index}")]
    for _, src in audios + subs:
        maps += ["-map", src]
    if not mp4 and info.attachments:
        maps += ["-map", "0:t?"]   # fontes das legendas ASS: só no MKV
    elif mp4 and info.attachments:
        w.append("MP4 não guarda os anexos (fontes) do vídeo")
    args += maps + ["-map_metadata", "0", "-map_chapters", "0"]

    # codecs
    if opt.video == "av1":
        q = AV1_PRESETS[opt.av1_preset][opt.av1_encoder]
        if opt.av1_encoder == "av1_vaapi":
            args += ["-vf", "format=nv12|vaapi,hwupload", "-c:v", "av1_vaapi", "-rc_mode", "CQP",
                     "-global_quality", str(q)]
        else:
            args += ["-c:v", "libsvtav1", "-crf", str(q), "-preset", "6",
                     "-pix_fmt", "yuv420p10le", "-svtav1-params", "tune=0"]
    else:
        args += ["-c:v", "copy"]
        if mp4 and videos and videos[0].codec == "hevc":
            args += ["-tag:v", "hvc1"]  # para tocar direto em players da Apple/navegadores
    args += ["-c:a", "copy"]
    if not mp4 and info.attachments:
        args += ["-c:t", "copy"]

    # idioma, nome e marcações de cada faixa (sempre explícitos: o que está na tela é o que vale)
    for letter, items in (("a", audios), ("s", subs)):
        for n, (t, _) in enumerate(items):
            if letter == "s":
                ext = t.path.suffix.lower() if t.external else ""
                codec = "mov_text" if mp4 else ("copy" if (not t.external or t.image)
                                                else "ass" if ext in (".ass", ".ssa") else "srt")
                args += [f"-c:s:{n}", codec]
            title = t.final_title()
            args += [f"-metadata:s:{letter}:{n}", f"language={language_code(t.language)}",
                     f"-metadata:s:{letter}:{n}", f"title={title}"]
            if mp4:  # no MP4 o nome da faixa fica no handler (é o que players e Jellyfin mostram)
                args += [f"-metadata:s:{letter}:{n}", f"handler_name={title}"]
            flags = [("default", t.default), ("forced", t.forced), ("hearing_impaired", t.sdh)]
            disp = "+".join(x for x, on in flags if on)
            args += [f"-disposition:{letter}:{n}", disp or "0"]

    if mp4:
        args += ["-movflags", "+faststart"]
    args += ["-f", "matroska" if not mp4 else "mp4", str(temp)]
    plan.args = args
    return plan


def apply_to(source: list[Track], target: list[Track]) -> tuple[int, int]:
    """Copia as escolhas de um episódio para outro, faixa por faixa.

    Faixas do vídeo casam pela posição (2º áudio com 2º áudio…); legendas externas pelo idioma e
    marcações reconhecidos no nome do arquivo. Legendas adicionadas à mão não são copiadas.
    Devolve (faixas ajustadas, faixas do modelo sem correspondente no outro episódio).
    """
    by_origin: dict[tuple, list[Track]] = {}
    for t in target:
        if t.origin:
            by_origin.setdefault(t.origin, []).append(t)
    done = missing = 0
    touched: set[int] = set()
    # Se a faixa padrão do modelo não existe no outro episódio, ele mantém o padrão que já tinha
    copy_default = {kind: any(s.default and s.origin in by_origin for s in source if s.kind == kind)
                    for kind in ("audio", "subtitle")}
    for s in source:
        if not s.origin:
            continue
        matches = by_origin.get(s.origin, [])
        if not matches:
            missing += 1
            continue
        for t in matches:
            touched.add(id(t))
            t.keep, t.language, t.forced, t.sdh = s.keep, s.language, s.forced, s.sdh
            if copy_default[s.kind]:
                t.default = s.default
            if s.external:
                t.title = s.title            # vazio = automático pelo idioma
            elif s.title != s.orig_title:
                t.title = s.title            # só se o nome foi mudado no episódio modelo
            done += 1
    # No máximo um áudio e uma legenda padrão: vale a escolha copiada do modelo
    for kind in ("audio", "subtitle"):
        defaults = [t for t in target if t.kind == kind and t.default]
        if len(defaults) > 1:
            keep = next((t for t in defaults if id(t) in touched), defaults[0])
            for t in defaults:
                t.default = t is keep
    return done, missing
