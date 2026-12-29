"""Monta o comando do ffmpeg para um vídeo a partir da lista de faixas escolhida (áudios e legendas).

Cada vídeo tem a sua lista de `Track`: as faixas que já estão dentro do arquivo e as legendas de
arquivos externos. O usuário marca o que fica, idioma, nome, padrão e forçada de cada uma.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path

import os
import re
import shutil
import subprocess
import tempfile
import uuid

from .i18n import tr
from .naming import LANGUAGES, OTHER_NAMES, EpisodeKey, SubTags, full_portuguese, guess_language, PREFERRED, is_main, prefers_sdh, same_language, series_name, subtitle_variant, title_name
from . import tracknames
from .probe import IMAGE_SUB_CODECS, MP4_BAD_AUDIO, MediaInfo

TEMP_TAG = ".apposoflix-tmp"
CLEAN_NAMES = False       # tirar nomes de grupo e de site das faixas (config.apply põe o que a pessoa escolheu)

# Qualidade da compressão AV1 por codificador. Medido num trecho de Blu-ray de anime (11 Mbps):
#   CPU crf 28 → 13,6% do tamanho, VMAF 91,9; crf 34 → 9,8%, VMAF 91,7 (~0,6x o tempo real)
#   GPU (RX 7600) global_quality 90 → 11,8%, VMAF 89,8 (~16x o tempo real)
# A GPU usa -global_quality (escala 0-255 do AV1); -qp é ignorado pelo av1_vaapi.
AV1_PRESETS = {
    "high":     {"libsvtav1": 26, "av1_vaapi": 75},
    "balanced": {"libsvtav1": 32, "av1_vaapi": 95},
    "compact":  {"libsvtav1": 38, "av1_vaapi": 125},
    "fast":     {"libsvtav1": 32, "av1_vaapi": 95},       # na placa de vídeo, igual ao equilibrado
}
# Medido em 7 vídeos 1080p (8 s cada), 8 × 6: 34% menos tempo, arquivo 7–28% maior e VMAF 0,3–1,2 menor → só como opção
AV1_SPEED = {"fast": "8"}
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
    if key in LANGUAGES:
        return LANGUAGES[key].name
    return OTHER_NAMES.get(key, key)


FORMAT_NAMES = {"hdmv_pgs_subtitle": tr("PGS (imagem)"), "dvd_subtitle": tr("VobSub (imagem)"), "subrip": "srt"}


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
    offset: float = 0.0            # segundos: + atrasa a legenda, − adianta
    scale: float = 1.0             # legenda feita para outra taxa de quadros (sincronia automática)
    segments: tuple = ()           # cenas cortadas: ((início, deslocamento | None = sai), …); ver autosync.Pieces
    orig_title: str = ""           # nome que a faixa tinha no arquivo
    heard: str = ""                # áudio: idioma que se ouviu nele (spoken.detect); "" = não ouvido
    heard_sure: bool = False       # e se deu para ter certeza
    # Como a faixa foi reconhecida (para copiar a configuração de um episódio para os outros):
    # faixas do vídeo por idioma/forçada/SDH + ordem entre as iguais; legendas de arquivo pelo nome
    origin: tuple = ()
    slot: tuple = ()               # faixas do vídeo: (tipo, posição) — reserva se o idioma não bater
    donor: MediaInfo | None = field(default=None, compare=False, repr=False)   # veio de outro vídeo (áudio: path é ele; legenda: já extraída)
    inner: int | None = field(default=None, compare=False)     # legenda extraída de outro vídeo: a posição dela lá dentro
    unsure: bool = field(default=False, compare=False)         # a comparação do som não deu certeza
    was_default: bool = field(default=False, compare=False)    # era a padrão antes de desmarcar todas
    edited: Track | None = field(default=None, compare=False, repr=False)      # cópia corrigida no editor de falas: a faixa que ela substitui

    @property
    def external(self) -> bool:
        return self.path is not None

    @property
    def retimed(self) -> bool:
        return bool(self.offset or self.scale != 1 or self.segments)

    @property
    def image(self) -> bool:
        if self.external:
            return self.kind == "subtitle" and self.path.suffix.lower() == ".sup"
        return self.codec in IMAGE_SUB_CODECS

    def auto_title(self) -> str:
        """Nome para a faixa sem nome: o idioma em português (+ forçada/SDH). "" = sem idioma conhecido (e não é arquivo)."""
        t = title_name(self.language)
        if not t:
            return (tr("Áudio") if self.kind == "audio" else tr("Legenda")) if self.external else ""
        if self.kind == "subtitle" and self.forced:
            t += tr(" (forçada)")
        if self.kind == "subtitle" and self.sdh:
            t += " (SDH)"
        return t

    def final_title(self) -> str:
        """Faixa sem nome, de arquivo ou do vídeo, ganha o nome do idioma (pedido do usuário: "Coreano", "Português Brasileiro")."""
        return self.title or self.auto_title()

    def describe_format(self) -> str:
        if self.external and self.kind == "subtitle":
            return self.path.suffix.lower().lstrip(".")
        parts = [FORMAT_NAMES.get(self.codec, self.codec)]
        if self.channels:
            parts.append({1: "mono", 2: tr("estéreo"), 6: "5.1", 8: "7.1"}.get(self.channels, tr("{0} canais", self.channels)))
        return " ".join(parts)


def external_track(path: Path, tags: SubTags, origin: bool = True) -> Track:
    language = tags.language
    if language == "und":   # nome não diz o idioma: tenta pelo texto
        try:
            language = guess_language(path) or "und"
        except OSError:
            pass
    if language == "por":   # sem a variante: o texto diz se é do Brasil ou de Portugal
        language = subtitle_variant(path) or full_portuguese(language)
    return Track("subtitle", path=path, codec=path.suffix.lower().lstrip("."), language=language,
                 forced=tags.forced, sdh=tags.sdh,
                 origin=("file", tags.language, tags.forced, tags.sdh, path.suffix.lower()) if origin else ())


_TITLE_LANG = [
    (re.compile(r"brazil|brasil|\bpt[-_ ]?br\b|\bpob\b", re.I), ("por", "und"), "pt-br"),
    (re.compile(r"portugal|european|europeu|\bpt[-_ ]?pt\b", re.I), ("por", "und"), "pt-pt"),
    (re.compile(r"latin|latino|\b419\b|am[eé]rica", re.I), ("spa", "und"), "es-419"),
    (re.compile(r"^\W*br\b", re.I), ("por", "und"), "pt-br"),                         # "BR Completa", "BR sem edição"
    (re.compile(r"^\W*(?:jp|jpn|jap|japan|japanese|japon[eê]s)\b", re.I), ("und",), "jpn"),
    (re.compile(r"^\W*(?:en|eng|english|ingl[eê]s)\b", re.I), ("und",), "eng"),
    (re.compile(r"spain|españa|espana|castellano|castilian|european|europeo", re.I), ("spa",), "spa"),
]
_TITLE_FORCED = re.compile(r"forced|for[cç]ad|forzad|signs", re.I)
_TITLE_SDH = re.compile(r"\bsdh\b|\bcc\b|hearing|closed.?caption", re.I)


def refine_from_title(key: str, title: str) -> str:
    """"por" + "Portuguese (Brazil)" → pt-br; "spa" + "Latin American" → es-419 (nome da faixa diz a variante)."""
    for rx, applies, result in _TITLE_LANG:
        if key in applies and rx.search(title or ""):
            return result
    return key


def clean_name(title: str) -> str:
    return tracknames.clean(title) if CLEAN_NAMES else title


def best_main(tracks: list[Track]) -> Track | None:
    """A melhor legenda no idioma principal para ser a padrão: completa e, entre duas, SDH só se for a preferência."""
    found = [t for t in tracks if t.kind == "subtitle" and t.keep and is_main(t.language) and not t.forced]
    return min(found, key=lambda t: t.sdh != prefers_sdh(), default=None)


def takes_over(new: Track, others: list[Track]) -> bool:
    """A legenda que chega deve virar a padrão? Sim, no idioma principal, se não for o tipo (SDH ou não) menos desejado."""
    if not is_main(new.language) or new.forced:
        return False
    old = best_main(others)
    return old is None or new.sdh == prefers_sdh() or old.sdh != prefers_sdh()


def tracks_from(info: MediaInfo, subtitle_files: list[tuple[Path, SubTags]] = ()) -> list[Track]:
    """Faixas de um vídeo: as que já estão nele + legendas externas pareadas.

    Se chega uma legenda externa no idioma principal (não forçada), ela vira a padrão e as
    legendas antigas deixam de ser padrão.
    """
    tracks: list[Track] = []
    n = {"audio": 0, "subtitle": 0}
    same: dict[tuple, int] = {}
    found = []
    for s in info.audios + info.subtitles:
        lang = refine_from_title(language_key(s.language), s.title)
        if lang == "por" and s.index in info.variants:
            lang = info.variants[s.index]           # "por" sem variante: o texto disse se é do Brasil ou de Portugal
        forced = s.forced or (s.kind == "subtitle" and bool(_TITLE_FORCED.search(s.title or "")))
        sdh = s.sdh or (s.kind == "subtitle" and bool(_TITLE_SDH.search(s.title or "")))
        found.append((s, lang, forced, sdh))
    brazilian = {(s.kind, forced, sdh) for s, lang, forced, sdh in found if lang == "pt-br"}
    for s, lang, forced, sdh in found:
        if (s.kind, forced, sdh) not in brazilian:      # ao lado de uma do Brasil, a outra pode ser a de Portugal: fica "por"
            lang = full_portuguese(lang)
        sig = ("in", s.kind, lang, forced, sdh)
        same[sig] = same.get(sig, 0) + 1
        tracks.append(Track(s.kind, stream=s.index, codec=s.codec, channels=s.channels,
                            language=lang, title=clean_name(s.title), orig_title=s.title,
                            default=s.default, forced=forced, sdh=sdh,
                            origin=sig + (same[sig],), slot=(s.kind, n[s.kind])))
        n[s.kind] += 1
    # Arquivos com mais de uma faixa padrão do mesmo tipo (acontece): fica só a primeira
    for kind in ("audio", "subtitle"):
        seen = False
        for t in tracks:
            if t.kind == kind and t.default:
                t.default = not seen
                seen = True
    new = [external_track(p, t) for p, t in subtitle_files]
    main = best_main(new)
    if main is not None and not takes_over(main, tracks):
        main = None
    if main is None and prefers_sdh():             # sem arquivo novo: entre as do vídeo, a SDH
        now, best = next((t for t in tracks if t.kind == "subtitle" and t.default), None), best_main(tracks)
        if best is not None and best.sdh and now is not None and is_main(now.language) and not now.forced:
            main = best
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
    av1_preset: str = "balanced"            # high | balanced | compact | fast (ver AV1_PRESETS)
    output_mode: str = "same"               # same (pasta do vídeo) | subfolder (pasta nova lá dentro) | custom
    output_dir: Path | None = None          # para custom
    source_root: Path | None = None         # custom: recria as subpastas a partir daqui (S1/, S2/…)
    subfolder_template: str = "{pasta}-apposoflix"
    name_template: str = "{name}"           # {name} vídeo sem extensão · {serie} · {ep} (S01E05)
    title_mode: str = "keep"                # título interno do arquivo: keep | name (nome do arquivo) | clear
    replace_original: bool = False          # manda o original para a lixeira no fim
    trash_subtitles: bool = False           # manda as legendas embutidas para a lixeira no fim
    vaapi_device: str = "/dev/dri/renderD128"
    tags_in_place: bool = False             # trocando o original e só mudam etiquetas: altera o próprio MKV, sem copiar


@dataclass
class Plan:
    source: MediaInfo
    output: Path            # caminho final
    temp_output: Path       # onde o ffmpeg escreve (renomeado no fim)
    args: list[str]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)   # impede de rodar
    used_subtitles: list[Path] = field(default_factory=list)  # arquivos de legenda que entraram no vídeo
    original: Path | None = None      # o vídeo que foi aberto, se a imagem vem de outro (source): é ele que é trocado
    extra_size: int = 0               # bytes dos áudios que vêm de outros vídeos
    expected: int = 0                 # bytes do arquivo comprimido, medidos por amostras (estimate.py); 0 = não medido
    replace_original: bool = False
    trash_subtitles: bool = False
    tidy_root: Path | None = None     # ao trocar o original de lugar: apaga as pastas que ficarem vazias até esta
    tags: dict[int, dict] | None = None     # só etiquetas mudam: faixa → o que mudar (mkvedit); None = copiar as faixas
    new_title: str | None = None            # com tags: o título do arquivo (None = o mesmo)
    undo_dir: Path | None = None            # onde guardar o cabeçalho antigo enquanto grava
    tagged: bool = False                    # o runner alterou o próprio arquivo
    nfo: list[tuple[Path, str]] = field(default_factory=list)     # (arquivo, texto) com o código da obra, gravados no fim (nfo.py)
    journal: object = None            # history.Journal: anota o que muda no disco, para desfazer
    # Passos antes do ffmpeg principal (legendas com tempo ajustado), numa pasta temporária
    workdir: Path | None = None
    prepare: list[tuple] = field(default_factory=list)   # ("chapters", capítulos, duração, destino) | ("extract", vídeo, índice, destino) | ("shift", origem, destino, s)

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


TEMPLATE_FIELDS = ("name", "serie", "ep", "pasta")


def fill_fields(template: str, values: dict) -> str:
    """Os campos valem em português e em inglês: {serie} = {show}, {pasta} = {folder}."""
    return template.format(**values, show=values["serie"], folder=values["pasta"])


def _fill(template: str, src: Path, key: EpisodeKey | None) -> str:
    """Preenche {name}, {serie}, {ep}, {pasta}. Sem episódio reconhecido, {ep} some (filmes)."""
    values = {"name": src.stem, "serie": series_name(src), "pasta": src.parent.name,
              "ep": f"S{key.season if key.season is not None else 1:02d}E{key.episode:02d}"
                    + (f" - pt{key.part}" if key.part else "") if key else ""}
    if not key and "{ep}" in template:
        return src.stem  # sem número de episódio o padrão "série + episódio" não faz sentido
    text = fill_fields(template, values)
    text = re.sub(r"[/\\:*?\"<>|]+", " ", text)   # caracteres que o NTFS/Windows não aceitam
    return re.sub(r"\s+", " ", text).strip(" .") or src.stem


def output_path(info: MediaInfo, opt: Options, key: EpisodeKey | None = None) -> Path:
    src = info.path
    if opt.output_mode == "subfolder":
        folder = src.parent / _fill(opt.subfolder_template, src, key)
    elif opt.output_mode == "custom" and opt.output_dir:
        folder = opt.output_dir
        if opt.source_root:
            try:
                folder = folder / src.parent.relative_to(opt.source_root)
            except ValueError:
                pass
    else:
        folder = src.parent
    name = _fill(opt.name_template, src, key)
    out = folder / f"{name}.{opt.container}"
    if out == src and not opt.replace_original:
        out = folder / f"{name} [ApposoFlix].{opt.container}"
    return out


def tag_changes(info: MediaInfo, tracks: list[Track], opt: Options, out: Path, original: Path) -> tuple[dict, str | None] | None:
    """Se só mudam idioma, nome, marcações ou título de um MKV que vai ser trocado: (faixa → mudanças, título novo ou None)."""
    if not (opt.tags_in_place and opt.replace_original and opt.video == "copy" and info.path == original
            and out.suffix.lower() == original.suffix.lower() == ".mkv" and "matroska" in info.format_name):
        return None
    if any(not t.keep or t.external or t.donor or t.retimed for t in tracks):
        return None
    for kind, streams in (("audio", info.audios), ("subtitle", info.subtitles)):
        if [t.stream for t in tracks if t.kind == kind] != [s.index for s in streams]:
            return None                                 # faixa a menos ou fora de ordem: só refazendo o arquivo
    changes: dict[int, dict] = {}
    now = {s.index: s for s in info.streams}
    for t in tracks:
        want = {"title": t.final_title(), "language": language_code(t.language), "default": t.default, "forced": t.forced, "sdh": t.sdh}
        diff = {k: v for k, v in want.items() if getattr(now[t.stream], k) != v}
        if diff:
            changes[t.stream] = diff
    for n, v in enumerate(info.videos):
        title = "" if opt.title_mode != "keep" and n == 0 else clean_name(v.title)
        if title != v.title:
            changes[v.index] = {"title": title}
    title = {"name": out.stem, "clear": ""}.get(opt.title_mode)
    return changes, None if title == info.title else title


@cache
def writes_dolby(ffmpeg: str = "ffmpeg") -> bool:
    """O codificador do processador sabe gravar o Dolby Vision? (ffmpeg 7.1 em diante)"""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-h", "encoder=libsvtav1"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return "-dolbyvision" in r.stdout


def can_keep_dolby(video) -> bool:
    """Dolby Vision de uma camada só, com o HDR10 por baixo (perfil 8.1, ou 10.1 em AV1): o único conferido."""
    return video.dolby in (8, 10) and video.dolby_base == 1 and writes_dolby()


def keeps_dolby(video, opt: Options) -> bool:
    return opt.av1_encoder == "libsvtav1" and can_keep_dolby(video)


def video_codec(video, opt: Options) -> list[str]:
    """Opções do ffmpeg que comprimem a imagem em AV1 (também usadas nas amostras: estimate.py)."""
    q = AV1_PRESETS[opt.av1_preset][opt.av1_encoder]
    if opt.av1_encoder == "av1_vaapi":
        # 10 bits continuam 10 bits: em 8, o HDR perde os degraus de cor (faixas no céu e nas sombras)
        pixels = "p010" if video.bits > 8 else "nv12"
        return ["-vf", f"format={pixels}|vaapi,hwupload", "-c:v", "av1_vaapi", "-rc_mode", "CQP", "-global_quality", str(q)]
    return ["-c:v", "libsvtav1", "-crf", str(q), "-preset", AV1_SPEED.get(opt.av1_preset, "6"),
            "-pix_fmt", "yuv420p10le", "-svtav1-params", "tune=0",
            *(("-dolbyvision", "1", "-strict", "unofficial") if keeps_dolby(video, opt) else ())]


def estimate_size(plan: "Plan", opt: Options) -> int:
    """Tamanho aproximado do arquivo novo (para checar o espaço livre antes)."""
    if plan.expected:
        return plan.expected + sum(p.stat().st_size for p in plan.used_subtitles if p.exists())
    size = plan.source.size or plan.source.path.stat().st_size
    if opt.video == "av1":
        size = int(size * 0.35)   # AV1 fica bem menor; margem folgada
    size += plan.extra_size
    size += sum(p.stat().st_size for p in plan.used_subtitles if p.exists())
    return size


def _copying(p: "Plan") -> "Plan":
    return replace(p, tags=None)


def _fits(p: "Plan") -> bool:
    from . import mkvedit
    try:
        return p.tags is not None and bool(mkvedit.prepare(p.source, p.tags, p.new_title))
    except mkvedit.Unfit:
        return False


def space_problems(plans: list["Plan"], opt: Options, margin: int = 2 * 1024**3) -> list[str]:
    """Agrupa as saídas por disco e diz onde não cabe (com 2 GB de folga)."""
    need: dict[int, list] = {}
    if any(p.tags is not None for p in plans) and space_problems([_copying(p) for p in plans], opt, margin):
        plans = [p for p in plans if not _fits(p)]      # os que só mudam de etiqueta não ocupam espaço
    for p in plans:
        folder = p.output.parent
        probe_dir = next((d for d in (folder, *folder.parents) if d.exists()), Path("/"))
        dev = os.stat(probe_dir).st_dev
        entry = need.setdefault(dev, [probe_dir, 0])
        entry[1] += estimate_size(p, opt)
    out = []
    for probe_dir, total in need.values():
        free = shutil.disk_usage(probe_dir).free
        if total + margin > free:
            out.append(tr("{0}: precisa de ~{1:.1f} GB e tem {2:.1f} GB livres", probe_dir, total / 1024**3, free / 1024**3))
    return out


TEXT_SUB_CODECS = {"subrip": ".srt", "srt": ".srt", "ass": ".ass", "ssa": ".ass", "webvtt": ".srt", "mov_text": ".srt",
                   "text": ".srt"}


def audio_shift(t: Track, duration: float) -> str:
    """Muda os tempos de um áudio sem recomprimir (filtro nos pacotes): tira as cenas a mais e o que passaria do começo ou do fim.
    Os trechos têm o mesmo sentido dos das legendas (subshift.piece_offset): no tempo do arquivo de origem × scale."""
    segments = list(t.segments) or [(0.0, 0.0)]
    shift = f"{(segments[0][1] or 0.0) + t.offset:.3f}"
    gone = [] if segments[0][1] is not None else [(0.0, segments[1][0] if len(segments) > 1 else 1e9)]
    for (start, o), after in zip(segments[1:], segments[2:] + [(1e9, 0.0)]):
        if o is None:
            gone.append((start, after[0] + 0.04))       # um pacote de folga: os dois lados não podem se sobrepor
        else:
            shift = f"if(gte(T,{start:.3f}),{o + t.offset:.3f},{shift})"
    # o último trecho é o de fora: if(t≥c, C, if(t≥b, B, A))
    drop = [f"lt(T+({shift}),0)"] + ([f"gt(T+({shift}),{duration:.3f})"] if duration else []) \
        + [f"between(T,{a:.3f},{b:.3f})" for a, b in gone]
    return f"noise=drop='{'+'.join(drop).replace('T', 'pts*tb')}',setts=ts='TS+({shift.replace('T', 'TS*TB')})/TB'"


def build(info: MediaInfo, tracks: list[Track], opt: Options, ffmpeg: str = "ffmpeg",
          key: EpisodeKey | None = None, output: Path | None = None, original: Path | None = None, chapters: bool | list = True) -> Plan:
    """output: caminho final escolhido pela interface (nome do Jellyfin, biblioteca, editado à mão).
    original: o vídeo que foi aberto, quando a imagem (info) vem de outro.
    chapters: True leva os do vídeo da imagem (são do tempo dela), False não leva; ou a lista editada à mão."""
    mp4 = opt.container == "mp4"
    out = output or output_path(info, opt, key)
    original = original or info.path
    if out == original and not opt.replace_original:
        out = out.with_name(f"{out.stem} [ApposoFlix]{out.suffix}")
    temp = out.with_name(out.stem + TEMP_TAG + out.suffix)
    plan = Plan(info, out, temp, [], replace_original=opt.replace_original, trash_subtitles=opt.trash_subtitles,
                original=original)
    w, err = plan.warnings, plan.errors
    if out == info.path != original:
        err.append(tr("o arquivo novo ficaria no lugar de {0}, de onde vem a imagem: mude o nome ou a pasta", out.name))

    args = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
    if opt.video == "av1" and opt.av1_encoder == "av1_vaapi":
        args += ["-vaapi_device", opt.vaapi_device]
    args += ["-i", str(info.path)]

    audios, subs = [], []   # (Track, origem para o -map)
    next_input = 1
    shifted_ext: dict[int, str] = {}   # id(track) → extensão do arquivo de legenda já ajustado

    def workfile(name: str) -> Path:
        if plan.workdir is None:
            plan.workdir = Path(tempfile.gettempdir()) / f"apposoflix-{uuid.uuid4().hex[:12]}"
        return plan.workdir / name
    for t in tracks:
        if not t.keep:
            continue
        name = t.path.name if t.external else f"{language_name(t.language)} {t.describe_format()}"
        if t.kind == "subtitle" and mp4 and t.image:
            w.append(tr("legenda de imagem ({0}) não cabe em MP4: ficou de fora (use MKV", name) + (tr(", ou botão direito nela → Transformar em texto)") if t.codec in ("hdmv_pgs_subtitle", "pgssub", "sup") else ")"))
            continue
        if t.kind == "audio" and mp4 and t.codec in MP4_BAD_AUDIO:
            err.append(tr("o áudio {0} não é compatível com MP4 (use MKV para não recomprimir)", name))
        if t.kind == "audio":
            src = f"0:{t.stream}"
            if t.donor is not None:
                if not t.path.exists():
                    err.append(tr("o vídeo de onde vem o áudio não existe mais: {0}", t.path.name))
                    continue
                if t.path == out != original:
                    err.append(tr("o arquivo novo ficaria no lugar de {0}, de onde vem um dos áudios: mude o nome ou a pasta", t.path.name))
                args += ["-i", str(t.path)]
                src = f"{next_input}:{t.stream}"
                next_input += 1
                plan.extra_size += int(info.duration * 80_000)       # até ~640 kbps
            if t.scale != 1:
                w.append(tr("o áudio {0} foi recomprimido (vinha de uma versão com outra velocidade)", name))
        elif t.external:
            if not t.path.exists():
                err.append(tr("a legenda {0} não existe mais", t.path.name))
                continue
            if t.retimed and not t.image:
                dst = workfile(f"{len(plan.prepare)}{t.path.suffix.lower()}")
                plan.prepare.append(("shift", t.path, dst, t.offset, t.scale, t.segments))
                shifted_ext[id(t)] = t.path.suffix.lower()
                args += ["-sub_charenc", "UTF-8", "-i", str(dst)]
            elif t.offset and t.offset < 0:
                err.append(tr("não dá para adiantar a legenda de imagem {0} (só atrasar)", t.path.name))
                continue
            else:
                if not t.image:
                    args += ["-sub_charenc", detect_charset(t.path)]
                if t.offset:
                    args += ["-itsoffset", f"{t.offset:.3f}"]
                args += ["-i", str(t.path)]
            src = f"{next_input}:0"
            next_input += 1
            plan.used_subtitles.append(t.path)
        elif t.retimed and t.kind == "subtitle":
            if t.codec in TEXT_SUB_CODECS:
                # legenda do vídeo fora de sincronia: extrai como texto, ajusta e põe de volta
                ext = TEXT_SUB_CODECS[t.codec]
                raw, dst = workfile(f"{len(plan.prepare)}-orig{ext}"), workfile(f"{len(plan.prepare)}{ext}")
                plan.prepare += [("extract", info.path, t.stream, raw), ("shift", raw, dst, t.offset, t.scale, t.segments)]
                shifted_ext[id(t)] = ext
                args += ["-sub_charenc", "UTF-8", "-i", str(dst)]
                src = f"{next_input}:0"
            elif t.offset > 0:
                args += ["-itsoffset", f"{t.offset:.3f}", "-i", str(info.path)]
                src = f"{next_input}:{t.stream}"
            else:
                err.append(tr("não dá para adiantar a legenda de imagem {0} (só atrasar)", name))
                continue
            next_input += 1
        else:
            src = f"0:{t.stream}"
        (audios if t.kind == "audio" else subs).append((t, src))
        if t.kind == "subtitle" and mp4 and t.codec in ("ass", "ssa"):
            w.append(tr("{0}: em MP4 a legenda ASS perde cores, posições e fontes", name))

    if info.audios and not audios:
        err.append(tr("nenhuma faixa de áudio marcada (o vídeo ficaria mudo)"))
    dropped = [t for t in tracks if t.kind == "audio" and not t.keep]
    if dropped and audios:
        w.append(tr("áudios removidos: ") + ", ".join(f"{language_name(t.language)} {t.describe_format()}" for t in dropped))

    videos = info.videos
    if not videos:
        err.append(tr("o arquivo não tem vídeo"))
    maps = ["-map", f"0:{videos[0].index}"] if opt.video == "av1" and videos else \
           [x for v in videos for x in ("-map", f"0:{v.index}")]
    for _, src in audios + subs:
        maps += ["-map", src]
    if not mp4 and info.attachments:
        maps += ["-map", "0:t?"]   # fontes das legendas ASS: só no MKV
    elif mp4 and info.attachments:
        w.append(tr("MP4 não guarda os anexos (fontes) do vídeo"))
    where = "0" if chapters else "-1"
    if isinstance(chapters, list) and chapters:
        dst = workfile("capitulos.txt")
        plan.prepare.append(("chapters", chapters, info.duration, dst))
        args += ["-f", "ffmetadata", "-i", str(dst)]
        where = str(next_input)
    args += maps + ["-map_metadata", "0", "-map_chapters", where]

    # codecs
    if opt.video == "av1" and videos:
        args += video_codec(videos[0], opt)
        if videos[0].dolby_only:
            err.append(tr("este Dolby Vision (perfil 5) não dá para comprimir: as cores sairiam erradas. Deixe em “Não (sem perda)”"))
        elif videos[0].dolby:
            w.append(tr("o Dolby Vision fica; o HDR10+, se houver, se perde") if keeps_dolby(videos[0], opt) else
                     tr("a compressão tira o Dolby Vision (e o HDR10+, se houver); o HDR comum fica"))
    else:
        args += ["-c:v", "copy"]
        if mp4 and videos and videos[0].codec == "hevc":
            args += ["-tag:v", "hvc1"]  # para tocar direto em players da Apple/navegadores
    args += ["-c:a", "copy"]
    for n, (t, _) in enumerate(audios):
        if t.scale != 1:                # outra velocidade (25 × 23,976 quadros): só recomprimindo
            args += [f"-filter:a:{n}", f"atempo={1 / t.scale:.6f}", f"-c:a:{n}",
                     *(("eac3", f"-b:a:{n}", "640k") if t.channels > 2 else ("aac", f"-b:a:{n}", "256k"))]
        if t.retimed:
            args += [f"-bsf:a:{n}", audio_shift(t, info.duration)]
    if not mp4 and info.attachments:
        args += ["-c:t", "copy"]

    # idioma, nome e marcações de cada faixa (sempre explícitos: o que está na tela é o que vale)
    for letter, items in (("a", audios), ("s", subs)):
        for n, (t, _) in enumerate(items):
            if letter == "s":
                ext = shifted_ext.get(id(t)) or (t.path.suffix.lower() if t.external else "")
                if mp4:
                    codec = "mov_text"
                elif t.image or not ext:
                    codec = "copy"          # imagem, ou faixa do vídeo sem ajuste de tempo
                else:
                    codec = "ass" if ext in (".ass", ".ssa") else "srt"
                args += [f"-c:s:{n}", codec]
            title = t.final_title()
            args += [f"-metadata:s:{letter}:{n}", f"language={language_code(t.language)}",
                     f"-metadata:s:{letter}:{n}", f"title={title}"]
            if mp4:  # no MP4 o nome da faixa fica no handler (é o que players e Jellyfin mostram)
                args += [f"-metadata:s:{letter}:{n}", f"handler_name={title}"]
            flags = [("default", t.default), ("forced", t.forced), ("hearing_impaired", t.sdh)]
            disp = "+".join(x for x, on in flags if on)
            args += [f"-disposition:{letter}:{n}", disp or "0"]

    if opt.title_mode == "name":
        args += ["-metadata", f"title={out.stem}"]
    elif opt.title_mode == "clear":
        args += ["-metadata", "title="]
    if opt.title_mode != "keep" and videos:
        args += ["-metadata:s:v:0", "title="]   # títulos de release no vídeo ("[Grupo] … Episode 003")
    for n, v in enumerate(videos if opt.video == "copy" else videos[:1]):
        if clean_name(v.title) != v.title and not (n == 0 and opt.title_mode != "keep"):
            args += [f"-metadata:s:v:{n}", f"title={clean_name(v.title)}"]
    if mp4:
        args += ["-movflags", "+faststart"]
    args += ["-f", "matroska" if not mp4 else "mp4", str(temp)]
    plan.args = args
    only = tag_changes(info, tracks, opt, out, original) if plan.ok and (chapters is True or not (chapters or info.chapters)) else None
    if only is not None:
        plan.tags, plan.new_title = only
    return plan


def keep_languages(tracks: list[Track], audio: set[str], subtitles: set[str]) -> list[str]:
    """Mantém só as faixas nos idiomas escolhidos. Nunca deixa o vídeo mudo; arruma as padrões."""
    notes = []
    for t in tracks:
        t.keep = t.language in (audio if t.kind == "audio" else subtitles)
    audios = [t for t in tracks if t.kind == "audio"]
    if audios and not any(t.keep for t in audios):
        keep = next((t for t in audios if t.default), audios[0])
        keep.keep = True
        notes.append(tr("sem áudio nos idiomas escolhidos: ficou o {0}", language_name(keep.language) or keep.language))
    for kind in ("audio", "subtitle"):
        for t in tracks:
            if t.kind == kind and t.default and not t.keep:
                t.default = False
        kept = [t for t in tracks if t.kind == kind and t.keep]
        if kept and not any(t.default for t in kept):
            if kind == "audio":
                kept[0].default = True
            else:
                main = best_main(kept)
                if main:
                    main.default = True
    return notes


def keep_only_mine(tracks: list[Track]) -> int:
    """Ao abrir: desmarca as legendas do vídeo fora dos idiomas preferidos. Não mexe nos áudios, nas legendas de
    arquivo nem nas sem idioma; se nenhuma do vídeo é dos preferidos, ficam todas. Devolve quantas saíram."""
    inside = [t for t in tracks if t.kind == "subtitle" and not t.external]
    mine = [t for t in inside if any(same_language(t.language, p) for p in PREFERRED)]
    if not mine:
        return 0
    out = [t for t in inside if t.keep and t.language != "und" and t not in mine]
    for t in out:
        t.keep = t.default = False
    if not any(t.kind == "subtitle" and t.default for t in tracks) and any(is_main(t.language) for t in out + mine):
        best = best_main(tracks)
        if best is not None:
            best.default = True
    return len(out)


def counterpart(source: list[Track], track: Track, target: list[Track]) -> Track | None:
    """A faixa de outro episódio que corresponde a esta (mesmo critério do “Aplicar a todos”)."""
    found = match_tracks(source, target).get(id(track), [])
    return found[0] if found else None


def match_tracks(source: list[Track], target: list[Track]) -> dict[int, list[Track]]:
    """id(faixa do modelo) → faixas correspondentes no outro episódio.

    Faixas do vídeo casam primeiro pelo nome da faixa, quando ele não se repete ("BR Completa (Canal X)"); depois
    por tipo + idioma + forçada/SDH (+ ordem entre as iguais); se não houver par
    (ex.: num episódio o áudio veio "und"), vale a posição, mas só quando os dois episódios têm o mesmo
    número de faixas daquele tipo. Legendas de arquivo casam pelo idioma e marcações do nome.
    """
    by_origin: dict[tuple, list[Track]] = {}
    for t in target:
        if t.origin:
            by_origin.setdefault(t.origin, []).append(t)
    by_slot = {t.slot: t for t in target if t.slot}
    count = lambda ts, kind: sum(1 for t in ts if t.slot and t.kind == kind)   # noqa: E731
    same_count = {k: count(source, k) == count(target, k) for k in ("audio", "subtitle")}
    pairs: dict[int, list[Track]] = {}
    def named(tracks: list[Track]) -> dict[tuple, Track]:
        seen: dict[tuple, list[Track]] = {}
        for t in tracks:
            if t.slot and t.orig_title:
                seen.setdefault((t.kind, t.orig_title.strip().lower()), []).append(t)
        return {k: ts[0] for k, ts in seen.items() if len(ts) == 1}
    theirs = named(target)
    by_name = {id(s): theirs[k] for k, s in named(source).items() if k in theirs}
    taken = {id(t) for t in by_name.values()}
    free = {o: left for o, ts in by_origin.items() if (left := [t for t in ts if id(t) not in taken])}
    claimed = taken | {id(t) for s in source if s.origin and id(s) not in by_name for t in free.get(s.origin, [])}
    for s in source:
        if not s.origin:
            continue
        found = [by_name[id(s)]] if id(s) in by_name else free.get(s.origin, [])
        if not found and s.slot and same_count[s.kind]:
            t = by_slot.get(s.slot)
            if t is not None and id(t) not in claimed:
                found = [t]
                claimed.add(id(t))
        pairs[id(s)] = found
    return pairs


def layout(tracks: list[Track]) -> tuple:
    """As faixas como vieram no arquivo. Dois episódios com o mesmo valor podem receber as mesmas escolhas sem surpresa."""
    return tuple(sorted((t.slot, t.codec, t.channels, t.orig_title.strip().lower(), *t.origin[2:5]) for t in tracks if t.slot)) \
        + tuple(sorted(t.origin[1:4] for t in tracks if t.external and t.origin))


_CHOICES = ("keep", "language", "title", "default", "forced", "sdh")


def copies(tracks: list[Track]) -> list[Track]:
    """Cópias soltas das faixas; a editada aponta para a cópia da original dela."""
    new = {id(t): replace(t) for t in tracks}
    for t in new.values():
        if t.edited is not None:
            t.edited = new.get(id(t.edited))
    return list(new.values())


def without_edited(tracks: list[Track]) -> tuple[list[Track], list[tuple[Track, Track]]]:
    """As faixas como se nada tivesse sido editado: a original, desmarcada, assume as escolhas da cópia que a substitui.

    É o que vale para outros vídeos, onde a cópia corrigida não existe. Muda as originais; devolve também os pares (cópia, original)."""
    here = {id(t) for t in tracks}
    pairs = [(t, t.edited) for t in tracks if t.edited is not None and id(t.edited) in here and not t.edited.keep]
    for new, old in pairs:
        for f in _CHOICES:
            setattr(old, f, getattr(new, f))
    gone = {id(new) for new, _ in pairs}
    return [t for t in tracks if id(t) not in gone], pairs


def apply_to(source: list[Track], target: list[Track], sync: bool = True) -> tuple[int, int]:
    """Copia as escolhas de um episódio para outro, faixa por faixa.

    Faixas do vídeo casam pela posição (2º áudio com 2º áudio…); legendas externas pelo idioma e
    marcações reconhecidos no nome do arquivo. Legendas adicionadas à mão não são copiadas.
    Quem ficaria sem nenhum áudio, ou sem a legenda que tinha no idioma principal, continua com ela.
    sync=False: a sincronia de cada episódio fica como está.
    Devolve (faixas ajustadas, faixas do modelo sem correspondente no outro episódio).
    """
    source, _ = without_edited(copies(source))
    target[:], corrected = without_edited(target)            # e a editada do outro vídeo segue no lugar da original dele
    try:
        return _apply(source, target, sync)
    finally:
        for new, old in corrected:
            for f in _CHOICES:
                setattr(new, f, getattr(old, f))
            old.keep = old.default = False
            target.insert(next(i for i, t in enumerate(target) if t is old) + 1, new)


def _apply(source: list[Track], target: list[Track], sync: bool) -> tuple[int, int]:
    pairs = match_tracks(source, target)
    had = {"audio": next((t for t in target if t.kind == "audio" and t.keep and t.default), None)
           or next((t for t in target if t.kind == "audio" and t.keep), None), "subtitle": best_main(target)
           or next((t for t in target if t.kind == "subtitle" and t.keep and is_main(t.language)), None)}     # só a forçada
    done = missing = 0
    touched: set[int] = set()
    # Se a faixa padrão do modelo não existe no outro episódio, ele mantém o padrão que já tinha
    copy_default = {kind: any(s.default and pairs.get(id(s)) for s in source if s.kind == kind)
                    for kind in ("audio", "subtitle")}
    for s in source:
        if not s.origin:
            continue
        matches = pairs[id(s)]
        if not matches:
            missing += 1
            continue
        for t in matches:
            touched.add(id(t))
            t.keep, t.language, t.forced, t.sdh = s.keep, s.language, s.forced, s.sdh
            if sync and not (s.segments or t.segments or s.donor):     # sincronia por trechos é de cada episódio: não se copia
                t.offset, t.scale = s.offset, s.scale
            if copy_default[s.kind]:
                t.default = s.default
            if s.external:
                t.title = s.title            # vazio = automático pelo idioma
            elif s.title not in (s.orig_title, clean_name(s.orig_title)):
                t.title = s.title            # só se o nome foi mudado no episódio modelo
            done += 1
    # Faixas que o modelo não tem (outra temporada com outro arranjo de legendas): seguem a escolha do modelo para o MESMO
    # idioma; legenda num idioma que o modelo nem tem sai se o modelo tirou a maioria das dele ("deixar só uma": relato do
    # usuário, a 2ª temporada ficava com 6 legendas que a 1ª não tinha)
    for kind in ("audio", "subtitle"):
        mine = [s for s in source if s.kind == kind and s.origin]
        if not mine:
            continue
        kept = {s.language for s in mine if s.keep}
        known = {s.language for s in mine}
        trimmed = kind == "subtitle" and sum(not s.keep for s in mine) > len(kept)
        for t in target:
            if t.kind != kind or id(t) in touched or not t.origin:
                continue
            if t.language in known:
                t.keep = t.language in kept
            elif trimmed:
                t.keep = False
            else:
                continue
            if not t.keep:
                t.default = False
            touched.add(id(t))
    # Mesma ordem do modelo (as faixas sem correspondente ficam depois, na ordem em que estavam)
    rank = {id(t): i for i, s in enumerate(source) for t in pairs.get(id(s), [])}
    order = {id(t): (rank.get(id(t), len(source)), i) for i, t in enumerate(target)}
    target.sort(key=lambda t: order[id(t)])
    wants_sub = best_main(source) is not None               # o modelo tem legenda no idioma principal: tirar todas não foi a escolha
    for kind, old in had.items():
        left = (best_main(target) if kind == "subtitle" and old is not None and not old.forced else
                next((t for t in target if t.kind == kind and t.keep and (kind == "audio" or is_main(t.language))), None))
        if old is not None and left is None and (kind == "audio" or wants_sub):
            old.keep = True
            if not any(t.default and t.keep for t in target if t.kind == kind):
                old.default = True
    # No máximo um áudio e uma legenda padrão: vale a escolha copiada do modelo
    for kind in ("audio", "subtitle"):
        defaults = [t for t in target if t.kind == kind and t.default]
        if len(defaults) > 1:
            keep = next((t for t in defaults if id(t) in touched), defaults[0])
            for t in defaults:
                t.default = t is keep
    return done, missing


def prefer_audio(tracks: list[Track], language: str) -> bool:
    """Deixa como padrão o primeiro áudio no idioma preferido; sem áudio nesse idioma, não muda nada."""
    audios = [t for t in tracks if t.kind == "audio" and t.keep]
    main = next((t for t in audios if same_language(t.language, language)), None) if language else None
    if main is None or main.default:
        return False
    for t in audios:
        t.default = t is main
    return True


def find_variants(info: MediaInfo) -> None:
    """Legendas de dentro do vídeo marcadas só "por": lê o texto pelo índice do MKV (milissegundos; sem índice, fica "por")
    e guarda em info.variants se é português do Brasil ou de Portugal."""
    import tempfile
    from . import mkvindex
    for s in info.subtitles:
        if language_key(s.language) != "por" or refine_from_title("por", s.title) != "por":
            continue
        with tempfile.TemporaryDirectory(prefix="apposoflix-pt-") as d:
            small = mkvindex.extract(info, s.index, d)
            if small is not None and small.suffix in (".srt", ".ass"):
                found = subtitle_variant(small)
                if found:
                    info.variants[s.index] = found
