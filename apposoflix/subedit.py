"""Editar as falas de uma legenda de texto (SRT, VTT, ASS/SSA) sem perder o que o arquivo tem além delas.

No ASS ficam os estilos, as fontes, os comentários e os campos de cada fala (camada, estilo, margens); no VTT, o cabeçalho e
as posições. As falas são imutáveis: cada mudança troca a lista, e desfazer é voltar à lista anterior."""
from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from .i18n import decimal, tr
from .naming import read_text
from .subshift import _SRT_LINE, _ass_cs, _ass_fmt, _srt_fmt, retime

EXTS = (".srt", ".vtt", ".ass", ".ssa")
_TAGS = re.compile(r"\{[^}]*\}|<[^>]*>")
_DRAWING = re.compile(r"\{[^}]*\\p[1-9]")
_PLACED = re.compile(r"\{[^}]*\\(?:pos|move|an[1-9]|a\d|k)")
FAST, SHORT, LONG, GAP = 25.0, 0.5, 10.0, 0.05       # letras por segundo, segundos, segundos, sobra tolerada entre falas
NEW = 2.0                                            # duração de uma fala nova


@dataclass(frozen=True)
class Line:
    start: float
    end: float
    text: str                      # quebras como "\n"; marcas (<i>, {\an8}) ficam no texto
    extra: tuple = ()              # ASS: (camada, estilo, nome, margens, efeito); SRT/VTT: (identificador, resto da linha do tempo)

    @property
    def plain(self) -> str:
        if self.drawing:
            return "(desenho)"
        return _TAGS.sub("", self.text).strip()

    @property
    def drawing(self) -> bool:
        return bool(_DRAWING.search(self.text))

    @property
    def placed(self) -> bool:
        """ASS com lugar próprio na tela (placa, letreiro, karaokê): pode aparecer junto com outra."""
        return self.drawing or bool(_PLACED.search(self.text))

    @property
    def speed(self) -> float:
        return len(re.sub(r"\s+", " ", self.plain)) / max(self.end - self.start, 0.001)


@dataclass
class Document:
    kind: str                      # "srt" | "vtt" | "ass"
    lines: list[Line]
    head: str = ""                 # tudo o que vem antes das falas
    tail: str = ""                 # e depois (fontes embutidas no ASS)
    ext: str = ""                  # a do arquivo lido (.ssa e .ass têm o mesmo jeito)

    def text(self) -> str:
        lines = sorted(self.lines, key=lambda x: (x.start, x.end)) if self.kind != "ass" else self.lines
        if self.kind == "ass":
            body = [_ass_line(x) for x in lines]
            return "\n".join(x for x in [self.head, *body, self.tail] if x) + "\n"
        blocks = [self.head] if self.head else []
        for n, x in enumerate(lines, 1):
            ident, rest = x.extra or ("", "")
            sep = "." if self.kind == "vtt" else ","
            timing = f"{_srt_fmt(round(x.start * 1000), sep)} --> {_srt_fmt(round(x.end * 1000), sep)}{rest}"
            first = [str(n)] if self.kind == "srt" else [ident] if ident else []
            body = [l for l in x.text.split("\n") if l.strip()]              # linha vazia no meio acabaria com a fala
            blocks.append("\n".join([*first, timing, *body]))
        return "\n\n".join(blocks) + "\n"

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(self.text(), encoding="utf-8")
        tmp.replace(path)


def _ass_line(x: Line) -> str:
    layer, style, name, left, right, vertical, effect = x.extra or ("0", "Default", "", "0", "0", "0", "")
    return (f"Dialogue: {layer},{_ass_fmt(round(x.start * 100))},{_ass_fmt(round(x.end * 100))},{style},{name},{left},{right},{vertical},{effect},"
            + x.text.replace("\n", "\\N"))


def _ass(text: str) -> Document:
    head, tail, lines, seen = [], [], [], False
    for raw in text.split("\n"):
        if raw.startswith("Dialogue:"):
            f = raw.split(":", 1)[1].split(",", 9)
            try:
                a, b = _ass_cs(f[1]) / 100, _ass_cs(f[2]) / 100
                lines.append(Line(a, b, re.sub(r"\\N", "\n", f[9].rstrip()), (f[0].strip(), *f[3:9])))
                seen = True
                continue
            except (AttributeError, IndexError, ValueError):
                pass                                              # linha estranha: vai como está
        (tail if seen and (tail or raw.startswith("[")) else head).append(raw)      # comentários no meio das falas sobem
    return Document("ass", lines, "\n".join(head).strip("\n"), "\n".join(tail).strip("\n"))


def _blocks(text: str, kind: str) -> Document:
    head, lines = [], []
    for block in re.split(r"\n[ \t]*\n", text.strip("\n")):
        rows = block.split("\n")
        i = next((i for i, l in enumerate(rows) if "-->" in l), None)
        m = _SRT_LINE.match(rows[i]) if i is not None else None
        times = [_seconds(x) for x in m.groups()[:2]] if m else []
        if not times or None in times:
            if kind == "vtt" and not lines:
                head.append(block)
            elif kind == "srt" and lines and block.strip() and not block.strip().isdigit():     # linha vazia no meio de uma fala
                lines[-1] = replace(lines[-1], text=lines[-1].text + "\n" + block.strip())
            continue
        ident = rows[i - 1].strip() if kind == "vtt" and i else ""
        lines.append(Line(times[0], times[1], "\n".join(r.rstrip() for r in rows[i + 1:]).strip("\n"), (ident, m.group(3).rstrip())))
    return Document(kind, lines, "\n\n".join(head) or ("WEBVTT" if kind == "vtt" else ""))


def _seconds(text: str) -> float | None:
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})", text.strip())
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4].ljust(3, "0")) / 1000 if m else None


def load(path: Path) -> Document:
    text = read_text(path, limit=50_000_000).replace("\r\n", "\n").replace("\r", "\n")
    ext = path.suffix.lower()
    if ext not in EXTS:
        raise ValueError(tr("não sei editar legendas {0}", ext))
    doc = _ass(text) if ext in (".ass", ".ssa") else _blocks(text, ext[1:])
    if not doc.lines:
        raise ValueError(tr("não achei falas nesse arquivo"))
    doc.ext = ext
    return doc


def open_track(info, track) -> Document:
    """As falas de uma faixa de legenda de texto (de arquivo ou de dentro do vídeo), já no tempo do vídeo."""
    from .mkvindex import source
    from .plan import TEXT_SUB_CODECS
    if track.external:
        doc = load(track.path)
    else:
        if track.codec not in TEXT_SUB_CODECS:
            raise ValueError(tr("não sei editar legendas {0}", track.codec))
        ext = TEXT_SUB_CODECS[track.codec]
        with tempfile.TemporaryDirectory(prefix="apposoflix-falas-") as d:
            src, stream = source(info, track.stream, d)
            if src.parent != Path(d) or src.suffix != ext:
                dst = Path(d) / f"falas{ext}"
                r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", f"0:{stream}", str(dst)],
                                   capture_output=True, text=True, timeout=900)
                if r.returncode != 0:
                    raise ValueError(r.stderr.strip()[-200:] or tr("o ffmpeg não conseguiu ler a legenda"))
                src = dst
            doc = load(src)
    doc.lines = on_video(doc.lines, track)
    if doc.kind != "ass":
        doc.lines = ordered(doc.lines)
    if not doc.lines:
        raise ValueError(tr("nenhuma fala fica dentro do tempo do vídeo"))
    return doc


def lines_of(info, track) -> list[Line]:
    """As falas de outra legenda (a de imagem passa pela leitura), só para comparar."""
    from .subshift import retimed_cues
    from .transcribe import subtitle_cues
    return [Line(c.start, c.end, c.text) for c in retimed_cues(subtitle_cues(info, track), track)]


# ------------------------------------------------------------------ a cópia editada

def is_copy(path: Path | None) -> bool:
    return path is not None and re.search(r" \[editada(?: \d+)?\]\.", path.name) is not None


def new_copy(folder: Path, video: Path, code: str, ext: str) -> Path:
    """Nome livre para a cópia: o que a pessoa corrigiu antes nunca é apagado por cima."""
    n = 1
    while (path := folder / f"{video.stem} [editada{f' {n}' if n > 1 else ''}].{code}{ext}").exists():
        n += 1
    return path


def earlier_copy(folder: Path, video: Path, doc: Document, skip=()) -> tuple[Path, Document] | None:
    """A cópia mais nova já editada desta mesma legenda (metade das falas no mesmo tempo ou com o mesmo texto)."""
    try:
        found = [p for p in folder.iterdir() if is_copy(p) and p.name.startswith(f"{video.stem} [editada") and p.suffix == doc.ext and p not in skip]
        found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None
    times, texts = {round(x.start, 1) for x in doc.lines}, {x.plain for x in doc.lines}
    for p in found:
        try:
            old = load(p)
        except (OSError, ValueError):
            continue
        same_text = sum(x.plain in texts for x in old.lines)
        same_time = sum(round(x.start, 1) in times for x in old.lines)
        if max(same_text, same_time) >= len(old.lines) / 2 and old.lines != doc.lines:
            return p, old
    return None


def on_video(lines: list[Line], track) -> list[Line]:
    """As falas no tempo em que aparecem no vídeo (com a sincronia da faixa); as de cenas que ele não tem saem."""
    if not track.retimed:
        return list(lines)
    out = []
    for x in lines:
        t = retime(x.start, x.end, track.offset, track.scale, track.segments)
        if t is not None:
            out.append(replace(x, start=t[0], end=t[1]))
    return out


# ------------------------------------------------------------------ mudanças (devolvem a lista nova)

def ordered(lines: list[Line]) -> list[Line]:
    return sorted(lines, key=lambda x: (x.start, x.end))


def shift(lines: list[Line], rows, seconds: float) -> list[Line]:
    """Nenhuma fala passa para antes do começo: o grupo todo para no zero."""
    rows = set(rows)
    if rows and seconds < 0:
        seconds = max(seconds, -min(lines[r].start for r in rows))
    return [replace(x, start=x.start + seconds, end=x.end + seconds) if i in rows else x for i, x in enumerate(lines)]


def insert_after(lines: list[Line], r: int) -> tuple[list[Line], int]:
    """Uma fala vazia depois da r (−1 = no começo), no espaço que houver."""
    model = lines[r] if r >= 0 else lines[0] if lines else None
    start = model.end + GAP if r >= 0 else 0.0
    end = start + NEW
    if r + 1 < len(lines) and lines[r + 1].start > start:
        end = min(end, lines[r + 1].start - 0.001)
    new = Line(start, max(end, start + 0.1), "", model.extra if model is not None and len(model.extra) > 2 else ())
    return lines[:r + 1] + [new] + lines[r + 1:], r + 1


def split(lines: list[Line], r: int, at: int) -> list[Line]:
    """Divide a fala no caractere `at`; o tempo é repartido pelo tamanho de cada parte. Marcas abertas não são repetidas."""
    x = lines[r]
    a, b = x.text[:at].strip(), x.text[at:].strip()
    if not a or not b:
        return lines
    size = lambda t: len(_TAGS.sub("", t)) or 1      # noqa: E731
    middle = x.start + (x.end - x.start) * size(a) / (size(a) + size(b))
    return lines[:r] + [replace(x, end=middle, text=a), replace(x, start=middle, text=b)] + lines[r + 1:]


def join(lines: list[Line], rows: list[int]) -> list[Line]:
    """Junta falas seguidas numa só, do começo da primeira ao fim da última."""
    rows = sorted(rows)
    picked = [lines[r] for r in rows]
    if len(picked) < 2:
        return lines
    one = replace(picked[0], end=max(x.end for x in picked), text="\n".join(x.text.strip() for x in picked if x.text.strip()))
    gone = set(rows[1:])
    return [one if i == rows[0] else x for i, x in enumerate(lines) if i not in gone]


def pattern(what: str, case: bool = False, word: bool = False) -> re.Pattern:
    text = re.escape(what)
    if word:
        text = rf"(?<!\w){text}(?!\w)"
    return re.compile(text, 0 if case else re.I)


def swap(text: str, rx: re.Pattern, new: str) -> tuple[str, int]:
    """Troca só no que se lê: o que está dentro de {…} e <…> não muda."""
    out, n, at = [], 0, 0
    for m in [*_TAGS.finditer(text), None]:
        piece, k = rx.subn(lambda _m: new, text[at:m.start() if m else len(text)])
        out.append(piece + (m.group() if m else ""))
        n, at = n + k, m.end() if m else at
    return "".join(out), n


def replace_all(lines: list[Line], rx: re.Pattern, new: str) -> tuple[list[Line], int]:
    out, total = [], 0
    for x in lines:
        text, n = swap(x.text, rx, new) if not x.drawing else (x.text, 0)
        out.append(replace(x, text=text) if n else x)
        total += n
    return out, total


# ------------------------------------------------------------------ o que conferir

def problems(lines: list[Line]) -> dict[int, str]:
    """{linha: o que chama a atenção}. Placas e letreiros do ASS ficam de fora."""
    out: dict[int, list[str]] = {}
    say = lambda i, text: out.setdefault(i, []).append(text)      # noqa: E731
    talk = [(i, x) for i, x in enumerate(lines) if not x.placed]
    for i, x in talk:
        if x.end <= x.start:
            say(i, tr("termina antes de começar"))
            continue
        if not x.plain:
            say(i, tr("sem texto"))
            continue
        if x.end - x.start < SHORT:
            say(i, decimal(tr("fica só {0:.1f} s na tela", x.end - x.start)))
        elif x.speed > FAST:
            say(i, tr("rápida demais ({0:.0f} letras por segundo)", x.speed))
        if x.end - x.start > LONG:
            say(i, tr("fica {0:.0f} s na tela", x.end - x.start))
    last: dict = {}                                               # por estilo: no ASS, dois estilos podem se cruzar
    for i, x in sorted(talk, key=lambda p: (p[1].start, p[1].end)):
        style = x.extra[1] if len(x.extra) > 2 else ""
        if style in last and last[style][1] - x.start > GAP:
            say(i, tr("começa antes de a fala {0} sair", last[style][0] + 1))
        if style not in last or x.end > last[style][1]:
            last[style] = (i, x.end)
    return {i: "; ".join(t) for i, t in out.items()}
