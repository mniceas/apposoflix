"""Executa um Plan: roda o ffmpeg com progresso e, só se der certo, põe o arquivo no lugar."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .logbook import log
from .plan import Plan
from .subshift import shift_file


class Cancelled(Exception):
    pass


def trash(path: Path) -> None:
    """Manda para a lixeira (gio, padrão do freedesktop); se não der, não apaga nada."""
    gio = shutil.which("gio")
    if not gio:
        raise OSError("gio não encontrado: o original não foi para a lixeira")
    subprocess.run([gio, "trash", str(path)], check=True, capture_output=True, timeout=60)


def run(plan: Plan, replace_original: bool | None = None,
        progress: Callable[[float], None] | None = None,
        should_stop: Callable[[], bool] | None = None) -> Path:
    """Devolve o caminho final. Levanta RuntimeError com a mensagem do ffmpeg se falhar."""
    if replace_original is None:
        replace_original = plan.replace_original
    if not plan.ok:
        raise RuntimeError("; ".join(plan.errors))
    plan.temp_output.parent.mkdir(parents=True, exist_ok=True)
    try:
        _prepare(plan)
        return _mux(plan, replace_original, progress, should_stop)
    finally:
        if plan.workdir:
            shutil.rmtree(plan.workdir, ignore_errors=True)


def _prepare(plan: Plan) -> None:
    """Legendas com tempo ajustado: extrai do vídeo (se preciso) e desloca, numa pasta temporária."""
    if not plan.prepare:
        return
    plan.workdir.mkdir(parents=True, exist_ok=True)
    for step in plan.prepare:
        if step[0] == "extract":
            _, video, stream, dst = step
            r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(video), "-map", f"0:{stream}",
                                str(dst)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"não deu para extrair a legenda do vídeo: {r.stderr.strip()[-200:]}")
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
        raise RuntimeError(stderr.strip().splitlines()[-1] if stderr.strip() else f"ffmpeg saiu com código {code}")

    src, final = plan.source.path, plan.output
    if replace_original:
        trash(src)  # se falhar, o original continua e o temporário fica para o usuário ver
    elif final.exists() and final != src:
        final.unlink()  # o usuário escolheu esse nome de saída: sobrescreve a saída antiga
    os.replace(plan.temp_output, final)
    if replace_original and plan.tidy_root is not None:
        for folder in (src.parent, *src.parent.parents):
            if folder == plan.tidy_root or not folder.is_relative_to(plan.tidy_root):
                break
            try:
                folder.rmdir()                # só sai se estiver vazia
            except OSError:
                break
    if plan.trash_subtitles:
        # Só depois do vídeo pronto. Falha aqui não desfaz nada: vira aviso.
        for sub in plan.used_subtitles:
            try:
                trash(sub)
            except (OSError, subprocess.SubprocessError) as e:
                plan.warnings.append(f"não deu para mandar {sub.name} para a lixeira: {e}")
    if progress:
        progress(1.0)
    return final
