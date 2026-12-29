"""Conferir biblioteca: olha os vídeos que já existem e separa o que falta em cada um. Só lê; quem corrige é uma aba.

O modelo do que está certo: "Série (2023) [tmdbid-1]/Season 03/Série S03E05.mkv", com o idioma marcado nas faixas e a
legenda no idioma principal dentro do vídeo."""
from __future__ import annotations

import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .i18n import decimal, tr
from . import mkvindex
from .library import guess_year, show_year
from .logbook import hide_files, problem
from .match import Pair, pair, scan
from .literal import looks_bad
from .naming import PREFERRED, guess_language, in_text, is_main, is_season_dir
from .plan import TEXT_SUB_CODECS, Track, best_main, clean_name, language_key, language_name, tracks_from
from .probe import MediaInfo, ProbeError, probe

AT_ONCE = 4
FULL = 3.5           # falas por minuto: forçadas de verdade ficam abaixo de 1,5; completas, acima de 5 (medido em 93 vídeos)
SMALL = 0.5          # segundos: menos que isso não incomoda
# Legenda feita por máquina e com defeito. Medido em 30 vídeos: as boas repetem no máximo 3 falas seguidas e têm até 20% das
# falas com duração redonda (1 s, 2 s…); a ruim (The Lighthouse Band 07), 171 falas e 88%.
LOOP = 8
ROUND = 0.6

# tipos de problema: sincronia, maquina (legenda automática com defeito), outro (só em outro idioma), sem, solta (arquivo à parte),
# literal (tradução automática malfeita), duvida (sincronia que não deu para confirmar), semidioma, dados, nomes, erro; "ok" = nada a corrigir


@dataclass
class Found:
    video: Path
    kind: str
    reason: str
    subtitles: list[Path] = field(default_factory=list)
    fix: Track | None = None                                # sincronia: a legenda já com o ajuste achado; maquina: a defeituosa
    changes: dict[int, dict] = field(default_factory=dict)  # faixa do vídeo → o que mudar nela ({2: {"language": "pt-br"}})


@dataclass
class What:
    """O que conferir. O básico (legenda e idioma) é sempre."""
    deep: bool = False            # sincronia e texto da legenda: lê o vídeo inteiro
    names: bool = False           # nomes, pastas e dados do arquivo


def classify(tracks: list[Track]) -> tuple[str, str]:
    """(tipo, explicação) pelas faixas, sem conferir a sincronia."""
    main = in_text(PREFERRED[0])
    subs = [t for t in tracks if t.kind == "subtitle" and not t.forced]
    mine = [t for t in subs if is_main(t.language)]
    if any(not t.external for t in mine):
        return "ok", tr("legenda em {0} no vídeo", main)
    if mine:
        return "solta", mine[0].path.name
    if any(t.kind == "audio" and is_main(t.language) for t in tracks):
        return "ok", tr("áudio em {0}", main)
    known = list(dict.fromkeys(in_text(t.language) or language_name(t.language) or t.language for t in subs if t.language != "und"))
    if known:
        return "outro", ", ".join(known[:4]) + ("…" if len(known) > 4 else "")
    if subs:
        return "semidioma", tr("{0} legenda{1} sem idioma", len(subs), 's' if len(subs) > 1 else '')
    forced = any(t.kind == "subtitle" for t in tracks)
    return "sem", tr("só legenda forçada (placas)") if forced else tr("nenhuma legenda")


def unmask_full(info, tracks: list[Track]) -> bool:
    """Muita legenda completa vem marcada como forçada: conta as falas em vez de acreditar na marca.
    Só muda estas faixas, que são da conferência. True se a do idioma principal era assim."""
    found = False
    counts = {s.index: s.count for s in info.subtitles}
    for t in tracks:
        if t.kind != "subtitle" or not t.forced or not info.duration:
            continue
        n = counts.get(t.stream, 0) or mkvindex.lines(info, t.stream)
        if not n and not t.image and is_main(t.language):       # o arquivo não diz: conta lendo
            from .autosync import SyncError, track_cues
            try:
                n = len(track_cues(info, t))
            except (SyncError, RuntimeError, OSError, ValueError) as e:
                problem("contar as falas", e)
        if n / (info.duration / 60) >= FULL:
            t.forced = False
            found = found or is_main(t.language)
    return found


def language_inside(info: MediaInfo, t: Track) -> str | None:
    """Idioma de uma legenda do vídeo pelo texto dos primeiros 15 minutos."""
    if t.external or t.codec not in TEXT_SUB_CODECS:
        return None
    with tempfile.TemporaryDirectory(prefix="apposoflix-conf-") as d:
        out = Path(d) / "a.srt"
        src, stream = mkvindex.source(info, t.stream, d)
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-t", "900", "-i", str(src), "-map", f"0:{stream}",
                            str(out)], capture_output=True, timeout=300, check=True)
            return guess_language(out)
        except (OSError, subprocess.SubprocessError) as e:
            problem("idioma da legenda", e)
            return None


def machine_made(cues: list) -> str:
    """Sinais de transcrição automática com defeito: a mesma fala em laço, ou tempos todos redondos. "" = parece normal."""
    if len(cues) < 60:
        return ""
    said = [re.sub(r"\W+", " ", re.sub(r"<[^>]*>|\{[^}]*\}", "", c.text)).strip().lower() for c in cues]
    longest = run = 1
    for a, b in zip(said, said[1:]):
        run = run + 1 if a == b and len(b.split()) >= 3 else 1
        longest = max(longest, run)
    if longest >= LOOP:
        return tr("a mesma fala {0} vezes seguidas", longest)
    whole = sum(abs((c.end - c.start) - round(c.end - c.start)) < 0.011 for c in cues)
    return tr("tempos redondos, sem acompanhar a fala") if whole / len(cues) >= ROUND else ""


TWINS = 0.45        # duas faixas do mesmo áudio (outra mixagem, 5.1 × 2.0) andam juntas: 0,84–0,99; dublagem × original: 0,72;
#                     comentários × filme (série animada real): 0,09–0,31
LEADS = 1.8         # com legenda: a faixa do filme acompanha as falas pelo menos isto mais que a de comentários (medido: 2–6×)
_COMMENT = re.compile(r"comment|coment|diretor|director|cast", re.I)


def commentary(info: MediaInfo, tracks: list[Track]) -> tuple[Track, bool] | None:
    """Duas faixas de áudio no mesmo idioma com conteúdo diferente: uma é de comentários (ou de outra versão).
    Devolve (a que parece ser de comentários, certeza). Certeza = a legenda do vídeo mostra qual acompanha as falas."""
    import numpy as np
    from .autosync import SyncError, cue_signal, track_cues, voice_energy
    audio = [t for t in tracks if t.kind == "audio" and t.keep]
    pairs = [(a, b) for i, a in enumerate(audio) for b in audio[i + 1:] if a.language == b.language]
    if not pairs:
        return None
    try:
        energy = {s_: voice_energy(info, s_) for s_ in {x.stream for pair in pairs for x in pair}}
    except (SyncError, OSError, subprocess.SubprocessError) as e:
        problem("comparar os áudios", e)
        return None

    def corr(x, y) -> float:
        n = min(len(x), len(y))
        return float(np.corrcoef(x[:n], y[:n])[0, 1]) if n else 1.0
    a, b = min(pairs, key=lambda ab: corr(energy[ab[0].stream], energy[ab[1].stream]))
    if corr(energy[a.stream], energy[b.stream]) >= TWINS:
        return None
    for t, other in ((a, b), (b, a)):
        if _COMMENT.search(t.title) and not _COMMENT.search(other.title):
            return t, True
    subs = [t for t in tracks if t.kind == "subtitle" and not t.image and not t.forced]
    for sub in subs:
        try:
            cues = [c for c in track_cues(info, sub) if c[0] < 600]
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
            continue
        if len(cues) < 20:
            continue
        follow = {t.stream: corr(energy[t.stream], cue_signal(cues, len(energy[t.stream]))) for t in (a, b)}
        low, high = sorted((a, b), key=lambda t: follow[t.stream])
        if follow[high.stream] >= 0.05 and follow[high.stream] >= LEADS * max(follow[low.stream], 0.01):
            return low, True
        break
    return b, False                       # sem como saber: a de comentários costuma ser a última


def timing(info: MediaInfo, tracks: list[Track], t: Track) -> tuple[str, str]:
    """("ok" | "fora" | "duvida", explicação). Em "fora", t sai com o ajuste achado."""
    from .autosync import longer_than_video, sync
    try:
        r = sync(info, tracks, t)
        sure = r.reliable and not (r.reference.startswith(tr("áudio")) and longer_than_video(info, t))
        # sem certeza, mas o melhor encaixe entre ±4 min caiu em cima do zero: por acaso, 1 chance em 400
        if not sure and not r.segments and r.scale == 1 and abs(r.offset) < SMALL and r.confidence >= 4:
            return "ok", ""
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        problem("conferir a sincronia", e)
        return "duvida", tr("não deu para comparar com o vídeo")
    if not sure:
        return "duvida", tr("o áudio não deu certeza")
    if not r.segments and r.scale == 1 and abs(r.offset) < SMALL:
        return "ok", ""
    t.offset, t.scale, t.segments = r.offset, r.scale, r.segments
    if r.segments:
        return "fora", tr("de outra versão do vídeo: ajuste por trechos, {0} falas saem", r.dropped)
    if r.scale != 1:
        return "fora", tr("feita para outra taxa de quadros")
    return "fora", decimal(f"{tr('atrasada') if r.offset < 0 else tr('adiantada')} {abs(r.offset):.1f} s")


_SXXEYY = re.compile(r"S\d{1,3}E\d{1,4}", re.I)
_SEASON = re.compile(r"(?:season|temporada) ?\d+|specials|especiais", re.I)
_JUNK_TITLE = re.compile(r"\b(?:\d{3,4}p|[xh]\.?26[45]|hevc|web-?dl|web-?rip|blu-?ray|bd-?rip|www\.)|\.(?:mkv|mp4|com|org)\b|^\[", re.I)


def name_problems(video: Path, series: bool, roots: list[Path]) -> list[str]:
    """O que falta para o nome e a pasta ficarem no padrão dos programas de mídia. Lista vazia = está no padrão."""
    out, parent = [], video.parent
    if series:
        season = is_season_dir(parent.name) or bool(_SEASON.fullmatch(parent.name))
        if not season:
            out.append(tr("sem pasta da temporada"))
        elif not _SEASON.fullmatch(parent.name):
            out.append(tr("pasta “{0}” em vez de “Season {1:02d}”", parent.name, int(re.search(r"[0-9]+", parent.name).group())))
        if not _SXXEYY.search(video.stem):
            out.append(tr("sem S01E01 no nome"))
        if show_year(video) is None:
            out.append(tr("sem o ano"))
    else:
        if parent in roots:
            out.append(tr("sem pasta própria"))
        if guess_year(video.stem, "" if parent in roots else parent.name) is None:
            out.append(tr("sem o ano"))
    return out


JUNK_NAMES = tr("nome de grupo ou de site nas faixas")


def data_problems(info: MediaInfo) -> list[str]:
    """Pelo que está escrito no arquivo: um idioma que só o nome da faixa diz também precisa ser marcado."""
    out = []
    if any(language_key(s.language) == "und" for s in info.audios):
        out.append(tr("áudio sem idioma"))
    if _JUNK_TITLE.search(info.title):
        out.append(tr("título interno de download"))
    if any(clean_name(s.title) != s.title for s in info.videos + info.audios + info.subtitles):
        out.append(JUNK_NAMES)
    return out


def check_video(p: Pair, what: What = What(), roots: list[Path] = ()) -> list[Found]:
    """Tudo o que foi achado num vídeo (um item por problema; sem nenhum, um "ok")."""
    found, listen = look(p, what, roots)
    return listen() if listen else found


def look(p: Pair, what: What = What(), roots: list[Path] = ()) -> tuple[list[Found], Callable[[], list[Found]] | None]:
    """A parte rápida: (achados, o que falta). O que falta é a sincronia quando ela depende do áudio, que obriga a ler o vídeo
    inteiro: uma função que confere e devolve todos os achados, já com ela."""
    subs = [s.path for s in p.subtitles]
    try:
        info = probe(p.video)
    except (ProbeError, subprocess.SubprocessError, ValueError) as e:
        return [Found(p.video, "erro", str(e), subs)], None
    tracks = tracks_from(info, [(s.path, s.tags) for s in p.subtitles])
    masked = unmask_full(info, tracks)
    changes: dict[int, dict] = {}
    data = data_problems(info) if what.names else []
    if not any(t.kind == "subtitle" and not t.forced and is_main(t.language) for t in tracks):
        for t in tracks:                                    # uma sem idioma pode ser a que procuramos: vê pelo texto
            if t.kind == "subtitle" and not t.external and t.language == "und":
                lang = language_inside(info, t)
                if lang:
                    t.language = language_key(lang)
                    changes[t.stream] = {"language": t.language}
                    if is_main(t.language):
                        data.insert(0, tr("legenda em {0} sem idioma marcado", in_text(PREFERRED[0])))
    raw = {s.index: language_key(s.language) for s in info.subtitles}
    for t in tracks:                                        # idioma que só o nome da faixa diz ("BR Completa")
        if t.kind == "subtitle" and not t.external and raw.get(t.stream) == "und" and t.language != "und" and t.stream not in changes:
            changes[t.stream] = {"language": t.language}
            note = tr("legenda em {0} sem idioma marcado", in_text(t.language))
            if what.names and note not in data:
                data.insert(0, note)
    masked = unmask_full(info, tracks) or masked            # as que ganharam idioma agora
    kind, reason = classify(tracks)
    if kind in ("sem", "outro"):
        from . import burned
        try:
            shown = burned.cached(info)
        except Exception as e:  # noqa: BLE001 — OCR não é essencial aqui
            problem("ver se a legenda está na imagem", e)
            shown = None
        if shown is not None and is_main(shown.language):
            kind, reason = "ok", tr("legenda em {0} já na imagem (queimada)", in_text(PREFERRED[0]))
        elif shown is not None:
            reason += tr("; na imagem, legenda em {0}", in_text(shown.language) or tr('outro idioma'))
    out: list[Found] = []
    main, listen = best_main(tracks), None
    if what.deep and main is not None and not main.image and kind in ("ok", "solta"):
        from .transcribe import subtitle_cues
        poor = ""
        try:
            cues = subtitle_cues(info, main)
            bad = machine_made(cues)
            if main.language in ("pt-br", "por"):
                poor = looks_bad([c.text for c in cues])
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
            problem("ler a legenda", e)
            bad = ""
        if bad:
            out.append(Found(p.video, "maquina", bad, subs, main, changes))
            if main.external:
                kind = "ok"                                 # solta e com defeito: não é para juntar, é para trocar
        else:
            if poor:
                out.append(Found(p.video, "literal", poor, subs, main, changes))

            def in_time() -> list[Found]:
                nonlocal reason
                state, why = timing(info, tracks, main)
                if state == "ok":
                    reason += tr(", no tempo certo")
                    for f in out:                           # ouvida depois: o resultado já estava montado
                        if f.kind == "ok":
                            f.reason += tr(", no tempo certo")
                if state == "fora":
                    return [Found(p.video, "sincronia", why, subs, main, changes)]
                return [Found(p.video, "duvida", why, subs, changes=changes)] if state == "duvida" else []
            from .autosync import pick_reference
            reference = pick_reference(tracks, main)
            if reference is not None and reference.kind == "subtitle" and not reference.image:
                out += in_time()                            # compara com outra legenda do vídeo: instantâneo
            else:
                def listen():
                    return in_time() + [f for f in out if f.kind != "ok"] or out
    audio = [t for t in tracks if t.kind == "audio"]
    if what.deep and len({t.language for t in audio}) < len(audio):
        heard = listen                                      # dois áudios no mesmo idioma: ouvir os dois (lê ~10 min de cada)

        def listen():
            base = heard() if heard else out
            twin = commentary(info, tracks)
            if twin is None:
                return base
            t, sure = twin
            n = audio.index(t) + 1
            if sure:
                note = (tr("a faixa de áudio {0} ({1}) é de comentários: desmarcada (se quiser manter, marque de volta)",
                           n, in_text(t.language)))
                change = {t.stream: {"keep": False, "default": False, "title": tr("Comentários")}}
            else:
                note = (tr("os áudios em {0} têm conteúdo diferente: um pode ser de comentários (provavelmente a faixa {1}); ouça antes de "
                           "processar",
                           in_text(t.language), n))
                change = {}
            return [f for f in base if f.kind != "ok"] + [Found(p.video, "comentario", note, subs, t, change)]
    if kind != "ok":
        out.append(Found(p.video, kind, reason, subs, changes=changes))
    if data:
        out.append(Found(p.video, "dados", ", ".join(data), subs, changes=changes))
    if what.names:
        names = name_problems(p.video, p.key is not None, list(roots))
        if names:
            out.append(Found(p.video, "nomes", ", ".join(names), subs, changes=changes))
    if not out:
        if masked:
            reason += tr(" (completa, mas marcada como forçada)")
        out.append(Found(p.video, "ok", reason, subs))
    return out, listen


def find_videos(places: list[Path]) -> list[Pair]:
    """Vídeos de pastas e de arquivos escolhidos um a um (estes com as legendas que estão ao lado)."""
    files = {p for p in places if not p.is_dir()}
    videos, subs = scan([p for p in places if p not in files])
    pairs = pair(videos, subs)[0] if videos else []
    seen = {p.video for p in pairs}
    for folder in dict.fromkeys(f.parent for f in files - seen):
        videos, subs = scan([folder])
        pairs += [p for p in pair(videos, subs)[0] if p.video in files - seen]
    hide_files([x for p in pairs for x in (p.video, *(s.path for s in p.subtitles))] + list(places))    # nomes nunca vão para o registro
    return pairs


def check(places: list[Path], what: What, step: Callable[[list[Found], int, int], None],
          should_stop: Callable[[], bool] = lambda: False, roots: list[Path] = (),
          heard: Callable[[list[Found], int, int], None] | None = None) -> int:
    """Confere os vídeos dos lugares escolhidos. Devolve o total.
    step(achados do vídeo, quantos já foram, total) a cada um. Depois vêm os que dependem do áudio (demorados), de novo
    com todos os achados do vídeo, em heard(achados, quantos, total), que começa com heard([], 0, total)."""
    pairs = find_videos(places)
    heard = heard or step
    waiting = []
    with ThreadPoolExecutor(AT_ONCE) as pool:
        def each(jobs, tell, total):
            done = 0
            for job in as_completed(jobs):
                got = job.result()
                if got is None or should_stop():
                    continue
                done += 1
                found, listen = got
                if listen:
                    waiting.append(listen)
                tell(found, done, total)
        each([pool.submit(lambda p=p: None if should_stop() else look(p, what, roots)) for p in pairs], step, len(pairs))
        late, waiting = waiting, []
        if late and not should_stop():
            heard([], 0, len(late))
            each([pool.submit(lambda f=f: None if should_stop() else (f(), None)) for f in late], heard, len(late))
    return len(pairs)
