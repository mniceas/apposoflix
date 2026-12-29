"""Executa um Plan: roda o ffmpeg com progresso e, só se der certo, põe o arquivo no lugar."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from .i18n import tr
from .logbook import log
from . import chapters, mkvedit, nfo, trashcan
from .plan import Plan
from .probe import ProbeError
from .subshift import shift_file


class Cancelled(Exception):
    pass


def trash(path: Path) -> None:
    """Manda para a lixeira (gio, padrão do freedesktop); se não der, não apaga nada."""
    gio = shutil.which("gio")
    if not gio:
        raise OSError(tr("gio não encontrado: o original não foi para a lixeira"))
    subprocess.run([gio, "trash", str(path)], check=True, capture_output=True, timeout=60)


def _trash(plan: Plan, path: Path, role: str) -> None:
    """trash() com anotação no histórico."""
    seen = trashcan.mark(path) if plan.journal else None
    trash(path)
    if plan.journal:
        try:
            plan.journal.trashed(path, seen, role)
        except OSError as e:            # já está na lixeira: sem a anotação, só não dá para desfazer pelo app
            log.warning("histórico: não achei na lixeira (%s)", type(e).__name__)


def _place(plan: Plan, final: Path) -> None:
    """O arquivo pronto vai para o lugar dele."""
    replaced = final.exists()
    os.replace(plan.temp_output, final)
    if plan.journal:
        plan.journal.created(final, replaced)


def _short(e: BaseException) -> str:
    """Motivo curto de uma falha da lixeira (o gio diz o motivo no stderr)."""
    err = getattr(e, "stderr", None)
    text = (err.decode(errors="replace") if isinstance(err, bytes) else err or str(e)).strip()
    return text.splitlines()[-1][-160:] if text else type(e).__name__


def _free_name(path: Path) -> Path:
    n = 2
    out = path
    while out.exists():
        out = path.with_name(f"{path.stem} {n}{path.suffix}")
        n += 1
    return out


# O que o Jellyfin/Plex e quem baixou deixam junto do vídeo: sem vídeo nenhum, a pasta é só sobra.
LEFTOVERS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tbn", ".nfo", ".txt", ".url", ".xml", ".db",
             ".srt", ".ass", ".ssa", ".sub", ".idx", ".sup", ".vtt", ".md5", ".sfv", ".torrent", ".bif"}
# pastas que o programa de mídia cria ao lado dos vídeos (prévias da barra de tempo, imagens extras): tudo dentro é sobra
GENERATED = re.compile(r"^(trickplay|.+\.trickplay|extrafanart|extrathumbs|metadata|\.actors)$", re.I)


def _only_leftovers(folder: Path) -> bool:
    found = False
    for dirpath, _dirs, files in os.walk(folder):
        if any(GENERATED.match(part) for part in Path(dirpath).relative_to(folder).parts):
            found = found or bool(files)
            continue
        for name in files:
            if Path(name).suffix.lower() not in LEFTOVERS and name.lower() not in ("desktop.ini", ".ds_store", "thumbs.db"):
                return False
            found = True
    return found


def _tidy(plan: Plan, src: Path, final: Path) -> None:
    """O vídeo mudou de pasta: a pasta antiga sai se ficou vazia, ou vai para a lixeira se só sobraram pôsteres,
    .nfo e legendas (senão o programa de mídia mostra a obra duas vezes). Nunca a pasta para onde o vídeo foi."""
    for folder in (src.parent, *src.parent.parents):
        if folder == plan.tidy_root or not folder.is_relative_to(plan.tidy_root) or final.is_relative_to(folder):
            break
        try:
            folder.rmdir()                # vazia: sai
            continue
        except OSError:
            pass
        if not _only_leftovers(folder):
            break
        try:
            _trash(plan, folder, "folder")
            plan.warnings.append(tr("a pasta antiga “{0}” foi para a lixeira (só tinha imagens, legendas ou .nfo)", folder.name))
        except (OSError, subprocess.SubprocessError) as e:
            plan.warnings.append(tr("a pasta antiga “{0}” ficou ({1})", folder.name, _short(e)))
            break


def run(plan: Plan, replace_original: bool | None = None,
        progress: Callable[[float], None] | None = None,
        should_stop: Callable[[], bool] | None = None) -> Path:
    """Devolve o caminho final. Levanta RuntimeError com a mensagem do ffmpeg se falhar."""
    if replace_original is None:
        replace_original = plan.replace_original
    if not plan.ok:
        raise RuntimeError("; ".join(plan.errors))
    if plan.journal:
        plan.journal.making(plan.temp_output.parent)
    plan.temp_output.parent.mkdir(parents=True, exist_ok=True)
    if replace_original and plan.tags is not None and _retag(plan):
        return _finish(plan, plan.original or plan.source.path, plan.output, True, progress)
    try:
        _prepare(plan)
        return _mux(plan, replace_original, progress, should_stop)
    finally:
        if plan.workdir:
            shutil.rmtree(plan.workdir, ignore_errors=True)


def _retag(plan: Plan) -> bool:
    """Só etiquetas: altera o próprio arquivo (e muda o nome dele, se for o caso). False = não deu, copie as faixas."""
    src = plan.original or plan.source.path
    try:
        st = src.stat()
        if st.st_nlink > 1:                  # o mesmo arquivo em dois lugares (torrent semeando…): alterar um estraga o outro
            raise mkvedit.Unfit(tr("o arquivo tem outro nome apontando para ele"))
        if st.st_dev != plan.output.parent.stat().st_dev:
            raise mkvedit.Unfit(tr("vai para outro disco"))
        patch = mkvedit.prepare(plan.source, plan.tags, plan.new_title)
        mkvedit.apply(plan.source, patch, plan.tags, plan.new_title,
                      plan.undo_dir or Path(tempfile.gettempdir()) / "apposoflix-etiquetas")
    except (mkvedit.Unfit, ProbeError, OSError, subprocess.SubprocessError) as e:
        log.info("etiquetas no próprio arquivo: não deu (%s), copiando as faixas", type(e).__name__ if isinstance(e, OSError) else e)
        return False
    if plan.output != src:
        os.replace(src, plan.output)
    if plan.journal:
        plan.journal.tagged(src, plan.output, patch, st.st_mtime_ns)
    plan.tagged = True
    return True


def _prepare(plan: Plan) -> None:
    """Legendas com tempo ajustado: extrai do vídeo (se preciso) e desloca, numa pasta temporária."""
    if not plan.prepare:
        return
    plan.workdir.mkdir(parents=True, exist_ok=True)
    for step in plan.prepare:
        if step[0] == "chapters":
            step[3].write_text(chapters.metadata(step[1], step[2]), encoding="utf-8")
        elif step[0] == "extract":
            _, video, stream, dst = step
            r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(video), "-map", f"0:{stream}",
                                str(dst)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(tr("não deu para extrair a legenda do vídeo: {0}", r.stderr.strip()[-200:]))
        else:
            _, src, dst, offset, scale, segments = step
            shift_file(Path(src), Path(dst), offset, scale, segments)


def _mux(plan: Plan, replace_original: bool, progress, should_stop) -> Path:
    duration_us = plan.source.duration * 1_000_000
    with subprocess.Popen(plan.args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            for line in proc.stdout:
                if should_stop and should_stop():
                    proc.terminate()
                    proc.wait(10)
                    raise Cancelled()
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration_us and progress:
                    progress(min(1.0, int(value) / duration_us))
            stderr = proc.stderr.read()
            code = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            plan.temp_output.unlink(missing_ok=True)
            raise
    if code != 0:
        plan.temp_output.unlink(missing_ok=True)
        log.warning("ffmpeg saiu com código %s\n%s", code, "\n".join(stderr.strip().splitlines()[-15:]))
        raise RuntimeError(stderr.strip().splitlines()[-1] if stderr.strip() else tr("ffmpeg saiu com código {0}", code))

    src, final = plan.original or plan.source.path, plan.output
    if final == src:
        # Mesmo nome do original: ele precisa sair antes. Se a lixeira falhar, o novo fica ao lado com outro nome
        # (nunca apaga o original sem lixeira, nunca deixa o ".apposoflix-tmp" escondido).
        try:
            _trash(plan, src, "original")
        except (OSError, subprocess.SubprocessError) as e:
            beside = _free_name(final.with_name(tr("{0} (novo){1}", final.stem, final.suffix)))
            os.replace(plan.temp_output, beside)
            log.warning("lixeira falhou: %s", e)
            raise RuntimeError(tr("o original não foi para a lixeira ({0}); o arquivo novo ficou ao lado: {1}",
                                  _short(e), beside.name)) from e
        _place(plan, final)
    else:
        # Primeiro o arquivo novo no lugar (substitui uma saída antiga com o mesmo nome); o original sai depois.
        _place(plan, final)
        if replace_original:
            try:
                _trash(plan, src, "original")
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("lixeira falhou: %s", e)
                plan.warnings.append(tr("o original não foi para a lixeira ({0}): ele continua em {1}", _short(e), src.parent.name))
                replace_original = False      # o original ficou: nada de apagar a pasta dele
    return _finish(plan, src, final, replace_original, progress)


def _finish(plan: Plan, src: Path, final: Path, replace_original: bool, progress) -> Path:
    if replace_original and plan.tidy_root is not None:
        _tidy(plan, src, final)
    if plan.nfo:
        try:
            wrote = nfo.write(plan.nfo)
            if plan.journal:
                plan.journal.wrote_nfo(wrote)
        except OSError as e:                # o vídeo está pronto: não é motivo para dar erro
            plan.warnings.append(tr("não deu para gravar o .nfo ({0})", _short(e)))
    if plan.trash_subtitles:
        # Só depois do vídeo pronto. Falha aqui não desfaz nada: vira aviso.
        for sub in plan.used_subtitles:
            try:
                _trash(plan, sub, "subtitle")
            except (OSError, subprocess.SubprocessError) as e:
                plan.warnings.append(tr("não deu para mandar {0} para a lixeira: {1}", sub.name, e))
    if plan.journal:
        plan.journal.close()
    if progress:
        progress(1.0)
    return final
