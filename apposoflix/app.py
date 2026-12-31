"""Interface do ApposoFlix (PySide6).

Cada aba é um trabalho independente (uma série, um filme…): lista de vídeos, faixas de cada vídeo,
opções de saída e processamento próprios. Abas diferentes processam ao mesmo tempo; a % aparece no
nome da aba e a soma de todas vira a barra verde no ícone da barra de tarefas.
"""
from __future__ import annotations

import copy
import functools
import html
import math
import os
import re
import shutil
import sys
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace as clone
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRect, QEvent, QItemSelection, QItemSelectionModel, QObject, QPoint, QSettings, QSize, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QFrame, QInputDialog, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QProgressBar, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStyle, QStyleOptionToolButton, QStylePainter, QTableWidget, QTableWidgetItem,
    QTabWidget, QToolBar, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from .i18n import LANG, choose, decimal, desktop_language, stamp, thousands, tr
from .chapters_ui import ChaptersDialog
from .dialogos import MessageBox as QMessageBox, fit, header   # janelas de aviso centralizadas

from . import __version__, cartao, chapters, choices, comeback, config, donor, estimate, fixes, history, library, logbook, mediaserver, mkvedit, mkvindex, naming, nfo, notify, priority, subedit, tema, translate, watch
from .autosync import other_episode
from .cartao import Card, Splitter
from .check import SMALL
from .check_ui import CheckWindow
from .config import (
    libraries, online_config, output_key, quota_text, remember_quota, start_dir,
    subtitles_dir, tmdb_client, tmdb_key, translate_config,
)
from .library import Identity, identify, jellyfin_stem, library_path, library_root_here
from .match import Pair, SubtitleFile, adopt, assign, neighbor_subs, pair, scan, stale_temps
from .models import installer
from .ocr import is_pgs
from .naming import LANGUAGES, SUB_EXTS, EpisodeKey, clean_release_name, flag, in_text, is_main, is_season_dir, series_name, subtitle_tags
from .plan import (
    fill_fields,
    can_keep_dolby, keeps_dolby,
    Options, Track, apply_to, best_main, build, counterpart, external_track, find_variants, keep_languages, keep_only_mine, language_name, layout,
    prefer_audio, space_problems, takes_over, tracks_from,
)
from .portal import host_path
from .preview import audio_clip, peek_spots, subtitle_lines, video_clip
from .probe import MediaInfo, ProbeError, probe
from .help_ui import WIKI_URL, HelpWindow
from .history_ui import HistoryDialog
from .report import ErrorWatcher, ReportDialog, watch_qt
from .runner import Cancelled, run, trash
from .settings_ui import Check, SettingsDialog, checks_running
from .subedit_ui import LinesEditor
from .tmdb import latin
from .transcribe import transcript_code
from .steps import Step, about
from .shelves import fits, kind_by_name, refine, route

APP = "ApposoFlix"
TAGLINE = tr("facilite sua vida e assista suas coisas na paz")
APP_ID = "io.github.mniceas.ApposoFlix"
LANG_CHOICES = [(k, f"{v.name or tr('Indefinido')} ({k})") for k, v in LANGUAGES.items() if k != "por"]      # sempre com a variante


@dataclass(eq=False)      # dois vídeos só são o mesmo se forem o mesmo objeto
class Episode:
    pair: Pair
    info: MediaInfo | None = None
    error: str = ""
    row: int = 0
    tracks: list[Track] | None = None     # None = ainda lendo o arquivo
    checked: bool = False                 # entra no processamento
    status: str = tr("lendo faixas…")
    status_tip: str = ""
    ident: Identity | None = None         # série/filme, título, ano (dos arquivos ou do TMDB)
    work: object = None                   # tmdb.Work (série ou filme)
    ep_info: object = None                # tmdb.EpisodeInfo (nome e sinopse do episódio)
    poster: bytes | None = None
    custom_dir: str = ""                  # pasta de saída escolhida à mão (vazio = automática)
    custom_name: str = ""                 # nome do arquivo escolhido à mão (sem extensão)
    done_output: str = ""                 # arquivo gerado nesta sessão
    done_id: str = ""                     # o registro dele no histórico
    online_name: str = ""                 # nome e temporada da obra no OpenSubtitles, quando são outros
    skipped: bool = False                 # pulado por já existir pronto no destino
    not_found: str = ""                   # o TMDB não tem este episódio (número errado?)
    renumbered: str = ""                  # o número mudou para o do TMDB (temporadas juntas ou divididas de outro jeito)
    burned: object = None                 # burned.Burned: o vídeo já mostra a legenda escrita na imagem
    dub: object = None                    # dubs.About: existe dublagem no idioma principal? (só em vídeo sem ela)
    poor: set = field(default_factory=set)    # (arquivo, faixa) das legendas com tradução malfeita (literal.py)
    sources: list = field(default_factory=list)   # vídeos juntados neste (MediaInfo), o que foi aberto primeiro; vazio = só ele
    shelf: dict = field(default_factory=dict)     # caminho da imagem → como as faixas estavam com ela (para voltar na hora)
    chapters: bool = True                 # os capítulos do vídeo (se tiver) vão para o arquivo novo
    edited_marks: list | None = None      # capítulos editados à mão [(segundos, nome)]; None = os do arquivo
    site: object = None                   # opensubs.Catalog: o que o site tem da obra, quando a busca não achou nada

    @property
    def marks(self) -> list:
        """Os capítulos como vão ficar: os editados ou os do vídeo da imagem."""
        if self.info is None:                  # arquivo que não deu para ler
            return []
        return self.info.chapters if self.edited_marks is None else self.edited_marks

    @property
    def movie(self) -> bool:
        return self.pair.key is None

    @property
    def opened(self) -> MediaInfo | None:
        """O arquivo que foi aberto. `info` é o da imagem escolhida, que pode ser outro."""
        return self.sources[0] if self.sources else self.info

    @property
    def pictures(self) -> list[MediaInfo]:
        return [i for i in self.sources or [self.info] if i is not None and i.videos]

    def origin_name(self, info: MediaInfo) -> str:
        """De onde veio uma faixa: "vídeo 2" (o número da linha dele nas faixas) ou "outro arquivo" (só áudio)."""
        return next((tr("vídeo {0}", n) for n, i in enumerate(self.pictures, 1) if i.path == info.path), tr("outro arquivo"))


# ------------------------------------------------------------------ trabalho em segundo plano

def guarded(work):
    """Erro não previsto num trabalho: registra, avisa e termina (senão a aba ficaria ocupada para sempre)."""
    @functools.wraps(work)
    def safe(self):
        logbook.log.info("%s: começou (%s)", type(self).__name__, self.size())
        try:
            work(self)
        except Exception:  # noqa: BLE001
            logbook.captured(*sys.exc_info())
            self.finished.emit()
        logbook.log.info("%s: terminou%s", type(self).__name__, " (parado)" if self.stop else "")
    return safe


class Worker(QObject):
    """Trabalho que roda fora da janela: work() faz tudo e emite finished no fim."""
    stop = False
    crowded = Signal(object, str)          # Episode, motivo: um jogo ou outro programa pesado está rodando
    cleared = Signal(object)               # ficou livre antes da resposta
    heavy = ""                             # "gpu" | "cpu": o que este trabalho ocupa
    need = 0                               # memória da placa de que precisa (bytes)
    quiet = False                          # começou sozinho (sincronia das legendas novas)
    POLL = 4.0

    def __init__(self):
        super().__init__()
        self.dropped: set[int] = set()     # vídeos que saíram da lista: o trabalho pula
        self.watch = True                  # Configurações → Geral
        self.go_ahead = False              # respondeu "continuar": não pergunta mais neste lote
        self.answer = threading.Event()

    def clear_to_go(self, ep) -> bool:
        """Antes de cada vídeo: se a placa (ou o processador) está com outro programa, espera a resposta.
        Se ficar livre antes, continua sozinho. False = parar (ou pular este vídeo)."""
        def reason() -> str:
            if not self.heavy or not self.watch or self.go_ahead or others_working(self):
                return ""                  # com outra tarefa do app rodando, a medida seria de nós mesmos
            return priority.crowded(self.heavy, self.need)
        why = reason()
        if not why or self.halted(ep):
            return not self.halted(ep)
        self.crowded.emit(ep, why)
        free = 0
        while not self.halted(ep):
            if self.answer.wait(self.POLL):
                break
            free = free + 1 if not reason() else 0
            if free >= 2:                  # duas vezes seguidas: não é só a tela de carregamento do jogo
                break
        self.cleared.emit(ep)
        return not self.halted(ep)

    def halted(self, ep) -> bool:
        return self.stop or id(ep) in self.dropped

    def items(self) -> list | None:
        return next((getattr(self, n) for n in ("jobs", "episodes", "groups") if hasattr(self, n)), None)

    def size(self) -> str:
        items = self.items()
        return tr("{0} item(ns)", len(items)) if items is not None else tr("1 item")

    def problem(self, e: Exception) -> None:
        if not self.stop:             # parado pelo usuário não é erro
            logbook.problem(type(self).__name__, e)


class ProbeWorker(Worker):
    done = Signal(object, object, str)   # Episode, MediaInfo|None, erro
    finished = Signal()
    AT_ONCE = 6                          # medido: 127 ms por vídeo um a um, 22 ms com 8 juntos

    def __init__(self, episodes):
        super().__init__()
        self.episodes = episodes
        self.stop = False

    @guarded
    def work(self):
        """Vários por vez (o ffprobe leva 0,1 s só para começar), mas entregues na ordem da lista."""
        with ThreadPoolExecutor(self.AT_ONCE) as pool:
            for ep, result in zip(self.episodes, pool.map(self._read, self.episodes)):
                if self.stop:
                    break
                info, error = result
                if error is not None:
                    if not isinstance(error, ProbeError):
                        raise error
                    self.problem(error)
                self.done.emit(ep, info, str(error or ""))
        self.finished.emit()

    def _read(self, ep):
        if self.stop:
            return None, None
        try:
            info = probe(ep.pair.video)
            try:
                find_variants(info)
            except Exception as e:  # noqa: BLE001 — sem a variante, fica "por"
                self.problem(e)
            for s in info.subtitles:           # marcada como forçada, mas completa? Conta as falas (milissegundos)
                s.count = s.count or mkvindex.lines(info, s.index)
            return info, None
        except Exception as e:  # noqa: BLE001 — quem trata é o work(), na ordem
            return None, e


class MuxWorker(Worker):
    started_ep = Signal(object)
    progress = Signal(object, float)
    logged = Signal(object, str)        # Episode, registro no histórico
    ep_done = Signal(object, str, str)  # Episode, status ("ok"/"erro"/"cancelado"), mensagem
    finished = Signal()

    def __init__(self, jobs, heavy: str = ""):
        super().__init__()
        self.jobs = jobs          # [(Episode, Plan)]
        self.heavy = heavy        # só quando comprime: copiar as faixas quase não ocupa nada
        self.stop = False

    @guarded
    def work(self):
        for ep, plan in self.jobs:
            if not self.clear_to_go(ep):
                self.ep_done.emit(ep, "cancelado", "")
                continue
            self.started_ep.emit(ep)
            try:
                final = run(plan, None, lambda f, e=ep: self.progress.emit(e, f), lambda: self.stop)
                if plan.journal:
                    self.logged.emit(ep, plan.journal.id)
                note = "; ".join(([tr("só as etiquetas mudaram, no próprio arquivo")] if plan.tagged else []) + plan.warnings)
                self.ep_done.emit(ep, "ok", f"{final.name}" + (f" — {note}" if note else ""))
            except Cancelled:
                self.ep_done.emit(ep, "cancelado", "")
            except Exception as e:  # noqa: BLE001 — mostra qualquer erro na linha e segue para a próxima
                self.problem(e)
                self.ep_done.emit(ep, "erro", str(e))
        self.finished.emit()


class SyncWorker(Worker):
    step = Signal(object, str, float)            # Episode, o que está fazendo, quanto já foi (-1: não dá para dizer)
    done = Signal(object, object, object, str)   # Episode, Track, SyncResult|None, erro
    finished = Signal()

    AT_ONCE = 3                   # vídeos ao mesmo tempo

    def __init__(self, jobs, folder: Path, quiet: bool = False, compare: bool = False):
        super().__init__()
        self.compare = compare    # pediram a transcrição: vai direto a ela, sem tentar pelo áudio antes
        self.folder = folder      # das transcrições
        self.jobs = jobs          # [(Episode, Track)]
        self.quiet = quiet
        self.whisper = threading.Lock()
        self.translator = threading.Lock()
        self.stop = False

    @guarded
    def work(self):
        videos: dict[int, list] = {}        # as legendas do mesmo vídeo seguidas: só a primeira lê o vídeo
        for ep, t in self.jobs:
            videos.setdefault(id(ep), []).append((ep, t))
        with ThreadPoolExecutor(self.AT_ONCE) as pool:
            for f in [pool.submit(self._video, jobs) for jobs in videos.values()]:
                f.result()
        self.finished.emit()

    def _video(self, jobs):
        from .autosync import longer_than_video, sync    # numpy só carrega quando precisa
        for ep, t in jobs:
            if self.halted(ep):
                return
            self.step.emit(ep, tr("lendo a legenda") if self.compare else tr("sincronizando pelo áudio"), -1.0)
            try:
                if self.compare:
                    result = self._by_transcript(ep, t)
                    if self.halted(ep):
                        return
                    self.done.emit(ep, t, result, "" if result else tr("a transcrição não saiu ou tem poucas falas"))
                    continue
                result = sync(ep.info, list(ep.tracks), t)
                # sem certeza, ou legenda mais comprida que o vídeo (versão estendida): confere pela transcrição
                if result.reference.startswith(tr("áudio")) and (not result.reliable or longer_than_video(ep.info, t)):
                    better = self._by_transcript(ep, t)
                    if self.halted(ep):
                        return
                    if better is not None and (better.segments or better.confidence / better.threshold
                                               > result.confidence / result.threshold):
                        result = better
                    elif self.quiet:        # sozinho, só mexe com certeza
                        result.confidence = min(result.confidence, result.threshold - 0.1)
                self.done.emit(ep, t, result, "")
            except Exception as e:  # noqa: BLE001
                self.problem(e)
                self.done.emit(ep, t, None, str(e))

    def _by_transcript(self, ep, t):
        """Pelo áudio não deu certeza (música o tempo todo, desenho…): compara com a transcrição.
        Usa uma transcrição que já exista; senão transcreve (~1 min) se o whisper estiver instalado."""
        from .autosync import SyncError, sync_with_transcript
        from .naming import SubTags
        from .transcribe import find_model, find_whisper, pick_audio, spoken_language, transcribe, transcript_code
        ready = next((x for x in list(ep.tracks) if x.external and "[transcrição]" in x.path.name and x.path.exists()), None)
        lang = ""
        if ready is not None:
            path, lang = ready.path, ready.language
        elif self.quiet:
            return None            # transcrever ocupa a placa por 1 min: só quando a pessoa pede
        else:
            audio = pick_audio(list(ep.tracks))
            if audio is None or find_whisper() is None or find_model() is None:
                return None
            with self.whisper:
                lang = spoken_language(ep.info, audio, lambda: self.halted(ep))
            path = self.folder / f"{ep.pair.video.stem} [transcrição].{transcript_code(lang or 'und')}.srt"
            if not path.exists():
                quick = self._by_clips(ep, t, audio, lang)
                if quick is not None or self.halted(ep):
                    return quick
                doing = tr("transcrevendo para conferir a sincronia")
                if self.whisper.locked():
                    self.step.emit(ep, tr("esperando a vez de transcrever"), -1.0)
                try:
                    with self.whisper:         # um por vez na placa de vídeo
                        if self.halted(ep):
                            return None
                        self.step.emit(ep, doing, 0.0)
                        transcribe(ep.info, audio, path, lambda f: self.step.emit(ep, doing, f), lambda: self.halted(ep),
                                   language=lang)
                except Exception as e:  # noqa: BLE001
                    self.problem(e)
                    return None
        self.step.emit(ep, tr("comparando com a transcrição"), -1.0)
        try:
            result = sync_with_transcript(ep.info, t, external_track(path, SubTags(lang or "und", False, False)))
        except SyncError:
            result = None
        if (result is None or not result.reliable) and not self.quiet and not self.halted(ep):
            # o tempo das falas não deu certeza: compara o que é dito (a transcrição traduzida para o idioma da legenda)
            by_text = self._by_text(ep, t, path, lang)
            if by_text is not None and (by_text.reliable or result is None or other_episode(by_text)):
                result = by_text
        return result

    def _by_clips(self, ep, t, audio, lang: str):
        """Filme longo: ouve só 64 trechos de 30 s. None = sem certeza (ou cena cortada): aí se transcreve tudo."""
        from . import autosync as A
        from .transcribe import transcribe_clips
        if (ep.info.duration or 0) < A.CLIPS_FROM or A.longer_than_video(ep.info, t):
            return None
        doing, starts = tr("ouvindo uns trechos para conferir a sincronia"), A.clip_starts(ep.info.duration)
        if self.whisper.locked():
            self.step.emit(ep, tr("esperando a vez de transcrever"), -1.0)
        try:
            with self.whisper:
                if self.halted(ep):
                    return None
                self.step.emit(ep, doing, 0.0)
                heard = A.HEARD.get(ep.info.path, (audio.stream, lang), lambda: transcribe_clips(
                    ep.info, audio, starts, A.CLIP_SPAN, lambda f: self.step.emit(ep, doing, f), lambda: self.halted(ep), language=lang))
            return A.sync_with_clips(ep.info, t, starts, heard)
        except Exception as e:  # noqa: BLE001
            if not self.halted(ep):
                self.problem(e)
            return None

    def _by_text(self, ep, t, path: Path, lang: str):
        """Sincronia pelo texto: traduz a transcrição (só com o modelo leve, uma vez; fica guardada) e alinha as falas que dizem
        a mesma coisa. Serve para legenda em português ou inglês. Sem o Ollama ou o modelo, None."""
        from . import translate as T
        from .autosync import SyncError, sync_by_text
        from .naming import read_text
        from .transcribe import parse_srt, subtitle_cues, write_srt
        goal = "pt" if t.language in ("por", "pt-br", "pt-pt") else "en" if t.language == "eng" else ""
        if not goal:
            return None
        try:
            heard = parse_srt(read_text(path))
            mine = [(c.start, c.end, c.text) for c in subtitle_cues(ep.info, t)]
        except Exception:  # noqa: BLE001
            return None
        same = (goal == "pt" and lang in ("por", "pt-br", "pt-pt")) or (goal == "en" and lang == "eng")
        if same:
            said = heard
        else:
            cache = self.folder / f"{ep.pair.video.stem} [transcrição traduzida].{'pt-BR' if goal == 'pt' else 'en'}.srt"
            if cache.exists():
                said = parse_srt(read_text(cache))
            else:
                if T.FAST not in T.installed_models():
                    return None
                doing = tr("traduzindo a transcrição para comparar pelo texto")
                if self.translator.locked():
                    self.step.emit(ep, tr("esperando a vez de traduzir"), -1.0)
                try:
                    with self.translator:          # um por vez no Ollama
                        if self.halted(ep):
                            return None
                        self.step.emit(ep, doing, 0.0)
                        model, stop = T.model_for(T.FAST), lambda: self.halted(ep)
                        progress = lambda f: self.step.emit(ep, doing, f)  # noqa: E731
                        if goal == "pt":
                            said = T.translate_cues(heard, lang or "und", model, progress=progress, should_stop=stop)
                        else:
                            try:
                                said = T.to_english(heard, lang or "und", model, progress=progress, should_stop=stop)
                            finally:
                                T.unload(model)
                except Exception as e:  # noqa: BLE001
                    if not self.halted(ep):
                        self.problem(e)
                    return None
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(write_srt(said), encoding="utf-8")
        self.step.emit(ep, tr("comparando pelo texto"), -1.0)
        try:
            return sync_by_text([(c.start, c.end, c.text) for c in said], mine)
        except SyncError:
            return None


class OnlineSearchWorker(Worker):
    """Login (opcional) + busca no OpenSubtitles e no SubDL (extra) para cada vídeo; os resultados vão juntos."""
    done = Signal(object, object, str)     # Episode, [Result], erro
    failed = Signal(str)                   # erro geral (login, chave)
    finished = Signal()

    def __init__(self, client, username, password, episodes, languages, other: tuple[str, int] | None = None, tmdb=None,
                 extra=None):
        super().__init__()
        self.extra = extra                 # SubDL (ou None); client (OpenSubtitles) também pode ser None
        self.tmdb = tmdb                   # para os nomes dos episódios em inglês
        self.aliases: dict = {}
        self.catalogs: dict = {}                     # (tmdb_id, série?) → opensubs.Catalog | None
        self.other = other                 # (nome, temporada) ditos pela pessoa: o site usa outros
        self.client, self.username, self.password = client, username, password
        self.episodes, self.languages = episodes, languages
        self.stop = False

    def _catalog(self, tmdb_id: int, series: bool):
        """O que o site tem da obra em qualquer idioma (uma consulta por obra)."""
        from .opensubs import OSError_
        if (tmdb_id, series) not in self.catalogs:
            try:
                self.catalogs[tmdb_id, series] = self.client.catalog(tmdb_id, series)
            except OSError_ as e:
                self.problem(e)
                self.catalogs[tmdb_id, series] = None
        return self.catalogs[tmdb_id, series]

    def _alias(self, show: int, season: int, episode: int):
        """Como o site chama esta obra (uma consulta por temporada, não por episódio)."""
        if (show, season) not in self.aliases:
            self.aliases[show, season] = self.client.find_alias(self.tmdb.english_names(show, season), episode)
        return self.aliases[show, season]

    @guarded
    def work(self):
        from .opensubs import OSError_, rank
        from .subdl import SubDLError
        try:
            if self.client and self.username and self.password:
                self.client.login(self.username, self.password)
        except OSError_ as e:
            self.problem(e)
            self.failed.emit(str(e))
            self.finished.emit()
            return
        for ep in self.episodes:
            if self.stop:
                break
            k = ep.pair.key
            ident = ep.ident or identify(ep.pair.video, k)
            query = ident.title
            quality, fps = video_quality(ep.info)
            season, tmdb_id, year = (k.season or 1) if k else None, ident.tmdb_id, ident.year
            names = (ep.work.original_title if ep.work else "", identify(ep.pair.video, k).title)
            if self.other:
                query, season, tmdb_id, year, names = self.other[0], self.other[1] if k else None, None, None, ()
            more, extra_error = [], ""
            if self.extra:
                try:
                    more = self.extra.search(ep.info.path if ep.info else ep.pair.video, self.languages, query=query, season=season,
                                             episode=k.episode if k else None, quality=quality, fps=fps, tmdb_id=tmdb_id, year=year)
                    if not more and tmdb_id and query:          # o SubDL às vezes não liga o número do TMDB: tenta o nome
                        more = self.extra.search(ep.info.path if ep.info else ep.pair.video, self.languages, query=search_name(ep) or query, season=season,
                                                 episode=k.episode if k else None, quality=quality, fps=fps, year=year)
                except SubDLError as e:
                    self.problem(e)
                    extra_error = str(e)
            if not self.client:
                self.done.emit(ep, rank(more, ep.pair.video.name, self.languages, quality, fps), extra_error if not more else "")
                continue
            try:
                res = self.client.search(ep.info.path if ep.info else ep.pair.video, self.languages, query=query, season=season,
                                         episode=k.episode if k else None, quality=quality, fps=fps, tmdb_id=tmdb_id, year=year,
                                         names=names)
                ep.online_name = ""
                if not res and k and ident.tmdb_id and self.tmdb and not self.other:
                    alias = self._alias(ident.tmdb_id, season, k.episode)
                    if alias:
                        res = self.client.search(ep.info.path if ep.info else ep.pair.video, self.languages, episode=k.episode, quality=quality, fps=fps, alias=alias)
                        ep.online_name = str(alias)
                ep.site = self._catalog(ident.tmdb_id, k is not None) if not res and not more and ident.tmdb_id and not self.other else None
                self.done.emit(ep, rank(res + more, ep.pair.video.name, self.languages, quality, fps) if more else res, "")
            except OSError_ as e:
                self.problem(e)
                self.done.emit(ep, rank(more, ep.pair.video.name, self.languages, quality, fps), "" if more else str(e))
        self.finished.emit()


def language_list(keys: list[str]) -> str:
    """["es-419", "fre"] → "espanhol (América Latina) e francês"."""
    names = [in_text(k) or language_name(k) or k for k in keys]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + tr(" e ") + names[-1]


def episode_list(eps) -> str:
    """{(1, 7), (1, 8)} → "episódios 7 e 8"; com mais de uma temporada, "S01E07"."""
    eps = sorted(e for e in eps if e)
    if not eps:
        return ""
    seasons = {s for s, _ in eps}
    names = [str(e) if len(seasons) == 1 else f"S{s:02}E{e:02}" for s, e in eps]
    if len(names) > 6:
        return tr("{0} episódios", len(names))
    return (tr("episódio ") if len(names) == 1 else tr("episódios ")) + (names[0] if len(names) == 1 else
                                                                 ", ".join(names[:-1]) + tr(" e ") + names[-1])


def site_summary(site, series: bool, can_make: bool = True) -> str:
    """Uma frase do que o OpenSubtitles tem desta obra, para quem não achou nada no seu idioma."""
    name = f"“{site.name}”" if site.name else (tr("esta série") if series else tr("este filme"))
    make = tr(" Dá para gerar pelo áudio.") if can_make else ""
    if not site.total:
        return (tr("O OpenSubtitles conhece {0}, mas não tem nenhuma legenda dela em idioma nenhum.", name) + make if site.name else
                tr("O OpenSubtitles não tem nenhuma legenda desta obra, em idioma nenhum.") + make)
    parts = []
    for k in site.languages()[:6]:
        where = episode_list(site.episodes[k]) if series else ""
        parts.append(in_text(k) or language_name(k) or k) if not where else parts.append(f"{in_text(k) or language_name(k) or k} ({where})")
    more = len(site.languages()) - len(parts)
    count = tr("só {0} legenda{1}", site.total, plural_s(site.total)) if site.total <= 20 else tr("{0} legendas", site.total)
    return (tr("No OpenSubtitles, {0} tem {1}, em: ", name, count) + "; ".join(parts) + (tr(" e mais {0} idiomas", more) if more > 0 else "")
            + tr(". Nada nos seus idiomas") + (tr(": dá para gerar pelo áudio.") if can_make else "."))


def other_title(ep) -> str:
    """O título original da obra, só quando é diferente do que o app mostra."""
    original = ep.work.original_title.strip() if ep.work else ""
    shown = {ep.work.title.strip().casefold(), ep.ident.title.strip().casefold() if ep.ident else ""} if ep.work else set()
    return "" if original.casefold() in shown else original


def search_name(ep) -> str:
    """Nome para buscar no site: o original só se for em letras latinas (site de legenda não acha "少林足球");
    senão o título em português, ou o do arquivo."""
    original = ep.work.original_title if ep.work else ""
    if original and latin(original):
        return original
    return (ep.work.title if ep.work else "") or (ep.ident.title if ep.ident else "")


class DownloadWorker(Worker):
    done = Signal(object, object, object, str)   # Episode, Result, Path|None, erro
    finished = Signal()

    def __init__(self, client, jobs, folder: Path, extra=None):
        super().__init__()
        self.client, self.jobs, self.folder, self.extra = client, jobs, folder, extra
        self.stop = False

    @guarded
    def work(self):
        from .opensubs import OSError_, QuotaExceeded
        from .subdl import SubDLError
        full = False
        for ep, res in self.jobs:
            if self.stop:
                break
            dest = already_downloaded(self.folder, ep, res)
            if dest:
                self.done.emit(ep, res, dest, "")       # já baixada antes: não gasta a cota
                continue
            client = self.extra if res.source == "SubDL" else self.client
            if client is None or (full and res.source != "SubDL"):
                self.done.emit(ep, res, None, tr("sem a conta deste site") if client is None else tr("cota do OpenSubtitles acabou"))
                continue
            try:
                self.done.emit(ep, res, client.download(res, downloaded_file(self.folder, ep, res)), "")
            except QuotaExceeded as e:
                self.problem(e)
                self.done.emit(ep, res, None, str(e))
                full = True                            # as do SubDL ainda podem vir
            except (OSError_, SubDLError) as e:
                self.problem(e)
                self.done.emit(ep, res, None, str(e))
        self.finished.emit()



IN_ENGLISH = "[transcrição em inglês]"       # nome do arquivo quando o modelo ouve outra língua e escreve em inglês


def is_transcript(track: Track) -> bool:
    return track.external and ("[transcrição]" in track.path.name or IN_ENGLISH in track.path.name)


class TranscribeWorker(Worker):
    heavy, need = "gpu", 2_500_000_000
    started_ep = Signal(object)
    progress = Signal(object, float)
    done = Signal(object, object, object, str)   # Episode, Track (áudio), Path|None, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path, then_translate: bool = False):
        super().__init__()
        self.jobs, self.folder, self.then_translate = jobs, folder, then_translate
        self.stop = False

    @guarded
    def work(self):
        from .transcribe import TranscribeError, english_model, spoken_language, transcribe, transcript_code
        for ep, audio in self.jobs:
            if self.stop:
                break
            if not self.clear_to_go(ep):
                continue
            self.started_ep.emit(ep)
            try:
                lang = spoken_language(ep.info, audio, lambda e=ep: self.halted(e))      # áudio sem idioma: ouve antes
                dest = self.folder / f"{ep.pair.video.stem} [transcrição].{transcript_code(lang or 'und')}.srt"
                how = {}
                if self.then_translate and (direct := english_model(lang)) is not None:      # hindi: já sai em inglês
                    dest = self.folder / f"{ep.pair.video.stem} {IN_ENGLISH}.en.srt"
                    how = {"model": direct, "english": True}
                path = transcribe(ep.info, audio, dest, lambda f, e=ep: self.progress.emit(e, f), lambda e=ep: self.halted(e),
                                  language=lang, **how)
                self.done.emit(ep, audio, path, "")
            except TranscribeError as e:
                if not self.halted(ep):
                    self.problem(e)
                self.done.emit(ep, audio, None, str(e))
            except Exception as e:  # noqa: BLE001
                if not self.halted(ep):
                    self.problem(e)
                self.done.emit(ep, audio, None, str(e))
        self.finished.emit()


class ReadWorker(Worker):
    """Legenda de imagem (PGS, de Blu-ray) → texto (SRT), com os mesmos tempos."""
    started_ep = Signal(object)
    progress = Signal(object, float)
    done = Signal(object, object, object, str, str)   # Episode, Track (a de imagem), Path|None, idioma, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path):
        super().__init__()
        self.jobs, self.folder = jobs, folder
        self.stop = False

    @guarded
    def work(self):
        from .ocr import OcrError, available, find_language, ocr_track
        from .subshift import retimed_cues
        from .transcribe import transcript_code, write_srt
        for ep, track in self.jobs:
            if self.stop:
                break
            self.started_ep.emit(ep)
            lang = track.language
            try:
                source = track
                if lang == "und":
                    lang = find_language(ep.info, track) or "und"
                    if available(lang):
                        source = copy.copy(track)
                        source.language = lang
                cues = ocr_track(ep.info, source, lambda f, e=ep: self.progress.emit(e, f), lambda e=ep: self.halted(e))
                cues = retimed_cues(cues, track)
                if not cues:
                    raise OcrError(tr("nenhuma fala ficou dentro do tempo do vídeo"))
                n = f" {track.stream}" if not track.external and sum(t.image and t.language == track.language for t in ep.tracks or []) > 1 else ""
                dest = self.folder / f"{ep.pair.video.stem}{n and ' faixa'}{n} [lida da imagem].{transcript_code(lang)}.srt"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(write_srt(cues), encoding="utf-8")
                self.done.emit(ep, track, dest, lang, "")
            except Exception as e:  # noqa: BLE001
                if not self.halted(ep):
                    self.problem(e)
                self.done.emit(ep, track, None, lang, str(e))
        self.finished.emit()


class DonorWorker(Worker):
    """Lê os outros vídeos (de onde vêm a dublagem e as legendas) e, depois da escolha, tira deles as legendas."""
    done = Signal(object, object, str)           # Episode, MediaInfo | [Track], erro
    finished = Signal()

    def __init__(self, jobs, keys: dict | None = None, folder: Path | None = None):
        super().__init__()
        self.jobs = jobs           # [(Episode, Path)] para ler; [(Episode, MediaInfo)] para tirar as faixas `keys[id(ep)]`
        self.keys, self.folder = keys, folder
        self.stop = False

    @guarded
    def work(self):
        for ep, what in self.jobs:
            if self.halted(ep):
                break
            try:
                if self.keys is None:
                    info = probe(what)
                    find_variants(info)
                    self.done.emit(ep, info, "")
                else:
                    self.done.emit(ep, donor.bring(what, self.keys[id(ep)], self.folder), "")
            except Exception as e:  # noqa: BLE001 — um arquivo ruim não para os outros
                self.problem(e)
                self.done.emit(ep, None, str(e))
        self.finished.emit()


class PictureWorker(Worker):
    """Antes de trocar a imagem: tira do vídeo que sai as legendas que vão acompanhar a imagem nova."""
    done = Signal(object, object, str)           # Episode, {faixa: arquivo} | None, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path):
        super().__init__()
        self.jobs, self.folder = jobs, folder    # [(Episode, MediaInfo que sai, [Track legenda])]
        self.stop = False

    @guarded
    def work(self):
        for ep, info, subs in self.jobs:
            if self.halted(ep):
                break
            try:
                self.done.emit(ep, donor.extract(info, subs, self.folder), "")
            except Exception as e:  # noqa: BLE001 — um arquivo ruim não para os outros
                self.problem(e)
                self.done.emit(ep, None, str(e))
        self.finished.emit()


class LanguageWorker(Worker):
    """Idioma falado em cada áudio (spoken.detect, ~6 s por vídeo). Roda na fila da sincronia automática."""
    heavy, need = "gpu", 2_000_000_000
    quiet = True
    done = Signal(object, object, object, str)   # Episode, Track (áudio), spoken.Guess|None, erro
    finished = Signal()

    def __init__(self, jobs, asked: bool = False):
        super().__init__()
        self.jobs = jobs           # [(Episode, Track)]
        self.asked = asked         # pedido com o botão direito (sozinho, ao abrir, não pergunta nada)
        self.stop = False

    @guarded
    def work(self):
        from .spoken import detect_many
        jobs = [(ep, t) for ep, t in self.jobs if not self.halted(ep)]
        if jobs and self.asked:
            if not self.clear_to_go(jobs[0][0]):
                jobs = []
        elif jobs and self.watch and not others_working(self) and priority.crowded(self.heavy, self.need):
            for ep, t in jobs:                # sozinho, não disputa a placa com um jogo
                self.done.emit(ep, t, None, tr("a placa de vídeo está ocupada com outro programa"))
            jobs = []
        if jobs:
            try:
                # todos de uma vez: o modelo carrega poucas vezes e os episódios da mesma pasta se ajudam
                answered = set()

                def found(i, guess):
                    answered.add(i)
                    self.done.emit(jobs[i][0], jobs[i][1], guess, "")
                detect_many([(t.donor or ep.info, t) for ep, t in jobs], should_stop=lambda i: self.halted(jobs[i][0]), found=found,
                            same=[str(ep.pair.video.parent) for ep, _ in jobs])
            except Exception as e:  # noqa: BLE001
                self.problem(e)
                for i, (ep, t) in enumerate(jobs):
                    if i not in answered:
                        self.done.emit(ep, t, None, str(e))
        self.finished.emit()


class BurnedWorker(Worker):
    """Legenda queimada na imagem (burned.detect, ~2–10 s por vídeo, só processador). Fila da sincronia automática."""
    quiet = True
    done = Signal(object, object)                # Episode, burned.Burned|None
    finished = Signal()

    def __init__(self, episodes):
        super().__init__()
        self.episodes = episodes
        self.stop = False

    @guarded
    def work(self):
        from concurrent.futures import ThreadPoolExecutor
        from . import burned

        def one(ep):
            if self.halted(ep):
                return
            try:
                found = burned.cached(ep.info, lambda: self.halted(ep))
            except Exception as e:  # noqa: BLE001 — sem OCR, só não avisa
                self.problem(e)
                found = None
            if not self.halted(ep):
                self.done.emit(ep, found)
        with ThreadPoolExecutor(3) as pool:      # 3 vídeos por vez (cada um já lê 6 quadros ao mesmo tempo)
            list(pool.map(one, self.episodes))
        self.finished.emit()


PACE_FROM = 60               # segundos: um vídeo mais curto que isso não diz nada sobre o ritmo do PC


class SizeWorker(Worker):
    """Comprime trechos curtos para saber que tamanho o vídeo vai ter (estimate.py). Fila própria: para na hora se for processar."""
    quiet = True
    measured = Signal(object, int, object)       # MediaInfo, número do trecho, estimate.Sample
    failed = Signal(str)
    waiting = Signal(str)                        # outro programa está usando a placa ou o processador
    finished = Signal()

    def __init__(self, jobs, opt, pace=False):
        super().__init__()
        self.jobs, self.opt = jobs, opt          # [(MediaInfo, número do trecho)]
        self.pace = pace                         # só para aprender o ritmo, depois do vídeo pronto (Workspace._measure_pace)
        self.heavy = "gpu" if opt.av1_encoder == "av1_vaapi" else "cpu"
        self.stop = False

    @guarded
    def work(self):
        from . import estimate
        why = priority.crowded(self.heavy) if self.watch and not others_working(self) else ""
        if why and not self.stop:
            self.waiting.emit(why)
        elif not self.stop:
            try:
                seen: dict = {}
                for info, n in self.jobs:
                    began = time.monotonic()
                    got = estimate.sample(info, self.opt, n, lambda: self.stop, seen)
                    if got is None or self.stop:
                        break
                    got.seconds = time.monotonic() - began
                    self.measured.emit(info, n, got)
            except (OSError, RuntimeError) as e:
                self.problem(e)
                self.failed.emit(str(e))
        self.finished.emit()


class DubWorker(Worker):
    """Vídeos sem áudio no idioma principal: existe dublagem? onde passa? há uma cópia dublada nas pastas da pessoa? (dubs.py)"""
    quiet = True
    done = Signal(object, object)                # Episode, dubs.About
    listed = Signal(str)                         # a lista de dublagens foi usada; erro ("" = ok)
    finished = Signal()

    def __init__(self, episodes, client, dub_list, folders, country):
        super().__init__()
        self.episodes, self.client, self.list, self.folders, self.country = episodes, client, dub_list, folders, country
        self.opened = {i.path for ep in episodes for i in (ep.opened, *ep.sources)}
        self.stop = False

    @guarded
    def work(self):
        from . import dubs
        from .library import identify as from_file
        videos = dubs.list_videos(self.folders, lambda: self.stop)
        places, error = {}, None
        for ep in self.episodes:
            if self.halted(ep):
                continue
            about, work, key = dubs.About(), ep.work, ep.pair.key
            if error is None or not error:
                try:
                    about.sources = self.list.sources(work, key)
                    error = "" if about.sources is not None else error
                except dubs.DubError as e:
                    self.problem(e)
                    error = str(e)
            season = (key.season or 1) if key else None
            if (work.id, season) not in places:
                try:
                    names, link = self.client.where_to_watch(work, season, self.country) or ([], "")
                    places[work.id, season] = dubs.services(names), link
                except Exception as e:  # noqa: BLE001 — sem isto, só não diz onde passa
                    self.problem(e)
                    places[work.id, season] = [], ""
            about.where, about.link = places[work.id, season]
            about.file = dubs.dubbed_copy(videos, work, key, [from_file(ep.pair.video, key).title], self.opened, lambda: self.halted(ep))
            self.done.emit(ep, about)
        if error is not None:
            self.listed.emit(error)
        self.finished.emit()


def full_subtitle(ep, t: Track) -> bool:
    """Legenda completa: não marcada como forçada, ou marcada mas com falas do vídeo inteiro."""
    if not t.forced or ep.info is None:
        return not t.forced
    return fixes.complete(t, ep.info.duration, {s.index: s.count for s in ep.info.subtitles})


class CheckWorker(Worker):
    """Verificar legendas dos vídeos já abertos na aba (check.look): primeiro o que é rápido em todos, depois a sincronia dos que
    só têm uma legenda, que obriga a ler o áudio inteiro. Só lê."""
    listening = Signal(object)                   # Episode: falta ouvir
    done = Signal(object, object, bool)          # Episode, [check.Found], sincronia conferida (False: parou antes)
    finished = Signal()

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs                         # [(Episode, Pair)]
        self.stop = False

    @guarded
    def work(self):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from .check import AT_ONCE, Found, What, look

        def safe(ep, fn, fallback):
            if self.halted(ep):
                return fallback
            try:
                return fn()
            except Exception as e:  # noqa: BLE001 — um vídeo com defeito não para os outros
                self.problem(e)
                return fallback
        with ThreadPoolExecutor(AT_ONCE) as pool:
            def each(calls):
                jobs = {pool.submit(safe, *c): c[0] for c in calls}
                for job in as_completed(jobs):
                    yield jobs[job], job.result()
            later = []
            for ep, got in each([(ep, lambda p=p: look(p, What(deep=True)), None) for ep, p in self.jobs]):
                if got is None:
                    if not self.halted(ep):
                        self.done.emit(ep, [Found(ep.pair.video, "erro", tr("não deu para verificar"))], True)
                elif got[1] is None:
                    self.done.emit(ep, got[0], True)
                else:
                    later.append((ep, got[0], got[1]))
                    self.listening.emit(ep)
            first = {id(ep): found for ep, found, _ in later}
            for ep, found in each([(ep, listen, None) for ep, _, listen in later]):
                self.done.emit(ep, found or first[id(ep)], found is not None)
        self.finished.emit()


class TranslateWorker(Worker):
    heavy = "gpu"
    started_ep = Signal(object)
    reading = Signal(object, float)              # lendo a legenda de imagem (OCR)
    progress = Signal(object, float)
    done = Signal(object, object, object, str)   # Episode, Track (origem), Path|None, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path, model: str, reviewer: str | None, siblings=(), target: str = "pt-br"):
        super().__init__()
        self.jobs, self.folder, self.model, self.reviewer = jobs, folder, model, reviewer
        from .translate import KNOWN_MODELS
        self.need = int(next((size for n, size, _ in KNOWN_MODELS if n == model), 3_300_000_000) * 1.15)
        self.target = target                  # translate.goal(): "pt-br" ou "eng"
        self.siblings = list(siblings)        # vídeos da aba: as legendas pt boas deles dão os nomes da série
        self.glossaries: dict = {}
        self.stop = False

    def scene(self, ep):
        """Só o que está no nome do arquivo e da pasta, e os nomes das suas legendas dos outros episódios.
        Nada do TMDB: os termos dele proíbem usar os dados com IA."""
        from .translate import Scene
        ident = identify(ep.pair.video, ep.pair.key)
        return Scene(ident.title, ident.year, glossary=self.glossary(ep))

    def glossary(self, ep) -> list[str]:
        """Nomes da série tirados das legendas em português de OUTROS episódios da mesma pasta (só as que parecem boas:
        completas, de texto, não geradas pelo app e sem cara de transcrição automática)."""
        from .check import machine_made
        from .glossary import FULL, PT, SOURCES, names
        from .plan import TEXT_SUB_CODECS
        from .transcribe import subtitle_cues
        folder = ep.pair.video.parent
        if folder in self.glossaries:
            return self.glossaries[folder]
        found = []
        for other in self.siblings:
            if len(found) >= SOURCES or self.stop:
                break
            if other is ep or other.pair.video.parent != folder or other.info is None or other.tracks is None:
                continue
            for t in list(other.tracks):
                if t.kind != "subtitle" or t.language not in PT or t.forced or is_pgs(t) \
                        or (t.external and re.search(r"\[(tradução|transcrição)", t.path.name)) \
                        or (not t.external and t.codec not in TEXT_SUB_CODECS):
                    continue
                try:
                    cues = subtitle_cues(other.info, t)
                except Exception:  # noqa: BLE001 — sem esta, segue com as outras
                    continue
                if len(cues) >= FULL and not machine_made(cues):
                    found.append([c.text for c in cues])
                    break
        self.glossaries[folder] = names(found) if found else []
        return self.glossaries[folder]

    @guarded
    def work(self):
        from .subshift import retimed_cues
        from .transcribe import subtitle_cues, write_srt
        from .translate import model_for, translate_cues
        for ep, track in self.jobs:
            if self.stop:
                break
            if not self.clear_to_go(ep):
                continue
            self.started_ep.emit(ep)
            try:
                cues = subtitle_cues(ep.info, track, lambda f, e=ep: self.reading.emit(e, f), lambda e=ep: self.halted(e))
                out = translate_cues(cues, track.language, model_for(self.model), scene=self.scene(ep),
                                     reviewer=model_for(self.reviewer) if self.reviewer else None,
                                     progress=lambda f, e=ep: self.progress.emit(e, f), should_stop=lambda e=ep: self.halted(e),
                                     target="en" if self.target == "eng" else "pt")
                out = retimed_cues(out, track)            # a tradução já sai com a sincronia da original
                dest = self.folder / f"{ep.pair.video.stem} [tradução].{'en' if self.target == 'eng' else 'pt-BR'}.srt"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(write_srt(out), encoding="utf-8")
                self.done.emit(ep, track, dest, "")
            except Exception as e:  # noqa: BLE001
                if not self.halted(ep):
                    self.problem(e)
                self.done.emit(ep, track, None, str(e))
        self.finished.emit()


LEGAL = (tr("Use só com vídeos e legendas que você tem o direito de usar. O ApposoFlix não baixa vídeos e não remove proteção contra "
         "cópia. É um projeto independente, sem ligação com Netflix, Jellyfin, Plex, Emby, Kodi, OpenSubtitles, SubDL ou TMDB; as marcas "
         "são dos seus donos."))


class MetadataWorker(Worker):
    """Busca no TMDB cada obra da aba (uma série = um grupo de episódios; cada filme sozinho)."""
    done = Signal(object, object, object, object, str, object)   # [Episode], Work|None, {(t,e): EpisodeInfo}, pôster, erro,
    #                                                          {id(Episode): EpisodeKey} (temporada achada pelo TMDB)
    finished = Signal()

    def __init__(self, client, groups, forced: dict | None = None):
        super().__init__()
        self.client, self.groups, self.forced = client, groups, forced or {}
        self.stop = False

    @guarded
    def work(self):
        from .tmdb import TMDBError, best_match, looks_like, renumber, season_by_name, season_by_number
        for eps in self.groups:
            if self.stop:
                break
            ident: Identity = eps[0].ident
            kind = ident.kind
            try:
                wid = self.forced.get(id(eps[0]))
                if wid is None:
                    results, used = self.client.find(kind, ident.title, ident.year)
                    found = best_match(results, used, ident.year)
                    if kind == "serie" and len(eps) == 1 and not looks_like(found, ident.title):
                        # Nome nada parecido (série buscada pelo nome da PASTA, ex. "FILMES"): pode ser filme com um
                        # número no nome. O filme é buscado pelo nome do arquivo.
                        from .library import guess_year, movie_title
                        video = eps[0].pair.video
                        title, year = movie_title(video), guess_year(video.stem, video.parent.name)
                        film = best_match(self.client.search("filme", title, year), title, year)
                        if looks_like(film, title):
                            found, kind = film, "filme"
                    wid = found.id if found else None
                if wid is None:
                    self.done.emit(eps, None, {}, None, tr("não achei no TMDB"), {})
                    continue
                work = self.client.details(kind, wid)
                episodes, keys = {}, {}
                if kind == "serie":
                    keys = self._seasons(work, [e for e in eps if e.pair.key and e.pair.key.season is None],
                                         season_by_name, season_by_number)
                    def fetch(seasons):
                        for season in sorted(seasons):
                            for info in self.client.season(work.id, season):
                                episodes[(info.season, info.episode)] = info
                    key = lambda e: keys.get(id(e)) or e.pair.key  # noqa: E731  (None = temporada desconhecida)
                    fetch({key(e).season or 1 for e in eps if e.pair.key})
                    mine: dict = {}                  # (temporada, episódio) → vídeos (mais de um: episódio em partes)
                    for e in eps:
                        if e.pair.key:
                            mine.setdefault((key(e).season or 1, key(e).episode), []).append(e)
                    if work.season_list and any(k not in episodes for k in mine):
                        # o TMDB numera diferente (ex.: junta duas temporadas em uma): vale a numeração alternativa que
                        # explica todos os arquivos e não mexe nos que já batem
                        fetch({n for n, _, c in work.season_list if c} - {n for n, _ in episodes})
                        moved = renumber(self.client.episode_groups(work.id), list(mine), set(episodes))
                        for old, new in (moved or {}).items():
                            for e in mine[old]:
                                keys[id(e)] = EpisodeKey(*new, e.pair.key.part)
                self.done.emit(eps, work, episodes, self.client.image(work.poster), "", keys)
            except TMDBError as e:
                self.problem(e)
                self.done.emit(eps, None, {}, None, str(e), {})
        self.finished.emit()


    def _seasons(self, work, loose, by_name, by_number) -> dict:
        """Episódios sem temporada no nome, de série com várias: a temporada pelo nome da parte ("… - Vento Sul - 05")
        ou pela numeração corrida ("… - 118"). Na dúvida, fica como está (temporada 1)."""
        if not loose or len(work.season_list) < 2:
            return {}
        names = self.client.season_names(work.id) or {n: [name] for n, name, _ in work.season_list}
        everywhere = None                      # os nomes em todas as línguas: só se pt e inglês não bastarem
        keys = {}
        for ep in loose:
            v = ep.pair.video
            text = " ".join((v.stem, v.parent.name, v.parent.parent.name))
            season = by_name(work, names, text)
            if season is None:
                if everywhere is None:
                    everywhere = {n: [*names.get(n, []), *more] for n, more in
                                  self.client.season_translations(work.id, [n for n, _, _ in work.season_list]).items()}
                season = by_name(work, everywhere, text)
            if season is not None:
                keys[id(ep)] = EpisodeKey(season, ep.pair.key.episode, ep.pair.key.part)
            elif (hit := by_number(work, ep.pair.key.episode)) is not None:
                keys[id(ep)] = EpisodeKey(*hit, ep.pair.key.part)
            else:
                keys[id(ep)] = None            # não dá para saber: fica na 1 e o Status avisa
        return keys


class ModelDownloadWorker(Worker):
    progress = Signal(float)
    done = Signal(str)          # erro ("" = ok)
    finished = Signal()

    def __init__(self, extra: str = ""):
        super().__init__()
        self.extra = extra              # chave de extras.EXTRAS; "" = o modelo da transcrição
        self.stop = False

    @guarded
    def work(self):
        from . import extras
        from .transcribe import download_model
        try:
            if self.extra:
                extras.install(self.extra, self.progress.emit, lambda: self.stop)
            else:
                download_model(self.progress.emit, lambda: self.stop)
            self.done.emit("")
        except Exception as e:  # noqa: BLE001
            self.problem(e)
            self.done.emit(str(e))
        self.finished.emit()


class Relay(QObject):
    """Leva o sinal de um trabalho para a thread da janela.

    Função solta (lambda) ligada direto ao sinal rodaria na thread do trabalho, e mexer na janela de lá
    congela ou derruba o app."""

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def call(self, *args):
        self.fn(*args)


class Lane:
    """Uma fila de trabalho da aba: um trabalho por vez em cada uma."""

    def __init__(self):
        self.thread: QThread | None = None
        self.worker: Worker | None = None
        self.relays: list[Relay] = []
        self.active = False            # até a janela tratar o fim (não só até a thread parar)
        self.seen = 0                  # quantos itens deste trabalho já acabaram
        self.step = Step("")           # há quanto tempo está nele e quanto falta

    def running(self) -> bool:
        return self.active


# O que cada trabalho está fazendo, para a barra de status; o segundo valor: um item por vez (dá para dizer qual)
DOING = {ProbeWorker: (tr("Lendo o arquivo"), True), DonorWorker: (tr("Lendo as faixas"), True), PictureWorker: (tr("Trocando a imagem"), True),
         MetadataWorker: (tr("Buscando informações no TMDB"), True), OnlineSearchWorker: (tr("Buscando legendas"), True),
         DownloadWorker: (tr("Baixando legendas"), True), MuxWorker: (tr("Processando"), True), CheckWorker: (tr("Verificando as legendas"), False),
         SyncWorker: (tr("Sincronizando"), False), LanguageWorker: (tr("Ouvindo o idioma do áudio"), False),
         BurnedWorker: (tr("Procurando legenda na imagem"), False), DubWorker: (tr("Procurando a dublagem"), False)}
AI_WORKERS = (TranscribeWorker, TranslateWorker, ReadWorker, ModelDownloadWorker)     # demorados: têm a fila deles
_THREADS: list[tuple] = []     # (thread, trabalho) vivos: a aba pode fechar antes de o trabalho perceber


def running_threads() -> bool:
    _THREADS[:] = [x for x in _THREADS if not x[0].isFinished()]
    return bool(_THREADS)


def others_working(me) -> bool:
    """Outra tarefa do próprio app está ocupando o computador (nesta ou noutra aba)?"""
    return any(w is not me and (w.heavy or isinstance(w, (MuxWorker, SyncWorker))) and not t.isFinished()
               for t, w in list(_THREADS))


def short_tasks() -> bool:
    """O próprio app está numa das conferências curtas de quando abre os vídeos?"""
    return any(isinstance(w, (ProbeWorker, LanguageWorker, BurnedWorker, DubWorker)) and not t.isFinished() for t, w in list(_THREADS))


def ahead_of_sizing(worker) -> bool:
    """Trabalho que a pessoa espera e que disputaria o computador com a medição do tamanho: a medição fica para depois.
    (Num filme 4K, medir e transcrever ao mesmo tempo atrasava os dois em minutos.)"""
    return isinstance(worker, (SyncWorker, TranscribeWorker, TranslateWorker, ReadWorker))


def sizing_waits() -> bool:
    return any(ahead_of_sizing(w) and not t.isFinished() for t, w in list(_THREADS))


class Note(QLabel):
    """Recado de texto que não ocupa lugar quando está vazio."""

    def setText(self, text: str, right: bool = False):
        self.setAlignment((Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter)
        super().setText(text)
        self.setVisible(bool(text))


class FormBox(QWidget):
    """Formulário que avisa quando muda o que ele precisa (um recado que quebrou em duas linhas) ou o espaço que tem."""
    changed = Signal(bool)              # True = mudou o conteúdo ou a largura; False = só a altura

    def event(self, e):
        got = super().event(e)
        if e.type() == QEvent.LayoutRequest or (e.type() == QEvent.Resize and e.size().width() != e.oldSize().width()):
            self.changed.emit(True)
        elif e.type() in (QEvent.Resize, QEvent.Show):
            self.changed.emit(False)
        return got

    def minimumSizeHint(self):
        """Os recados não seguram a altura da janela: abaixo de Workspace.SHORT a saída vira uma linha de resumo."""
        notes = sum(w.minimumSizeHint().height() for w in self.findChildren(Note) if not w.isHidden())
        return super().minimumSizeHint() - QSize(0, notes)

    def need(self) -> int:
        f = self.layout()
        return max(f.heightForWidth(self.width()) if f.hasHeightForWidth() else 0, f.sizeHint().height() if not f.hasHeightForWidth() else 0)


class FolderPreview(Note):
    """As pastas e o arquivo que vão sair, uma linha cada: a que não cabe encurta no meio (inteira na dica)."""
    PAD = 8

    def __init__(self):
        super().__init__()
        self.names: list[str] = []
        self.room = True                # sem lugar para ele inteiro, some (a pasta também aparece nas faixas)
        self.setObjectName("arvore")
        tema.style(self, f"#arvore {{ background: palette(base); border-radius: 4px; padding: {self.PAD}px; }}")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def setText(self, text: str):
        super().setText(text)
        self.setVisible(bool(text) and self.room)

    def show_names(self, names: list[str]):
        self.names = names
        self.setToolTip(tr("Pastas que vão ser criadas (exemplo com o vídeo selecionado):\n") + "/".join(names))
        self._fit()

    def _fit(self):
        room = max(self.width() - 2 * self.PAD - 4, 60)
        last = len(self.names) - 1
        self.setText("\n".join(self.fontMetrics().elidedText(
            "\u2003" * i + ("🎬 " if i == last else "📁 ") + n, Qt.ElideMiddle, room) for i, n in enumerate(self.names)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self._fit()


class Elided(QLabel):
    """Texto de uma linha que encurta no meio em vez de alargar a janela."""

    def __init__(self):
        super().__init__()
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text: str):
        self.full = text
        self.setToolTip(text)
        self._fit()

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, max(self.width() - 4, 20)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class MenuButton(QToolButton):
    """Botão da barra que só abre um menu. O Darkly não desenha a setinha nesse tipo de botão: aqui ela é desenhada,
    como a do botão Abrir; os outros estilos já têm a deles."""
    ARROW = 20          # largura reservada; a seta tem 14

    def _needs_arrow(self) -> bool:
        return self.style().name().lower() == "darkly"

    # O espaço da setinha é uma largura mínima, e não um sizeHint() próprio: este derrubava o app ao abrir (Python 3.15 +
    # PySide 6.12, dentro do shiboken, quando o layout da barra pergunta o tamanho).
    def showEvent(self, e):
        self.fit_arrow()
        super().showEvent(e)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.StyleChange, QEvent.FontChange):
            self.fit_arrow()

    def fit_arrow(self):
        self.setMinimumWidth(self.sizeHint().width() + self.ARROW if self._needs_arrow() else 0)

    def paintEvent(self, event):
        if not self._needs_arrow():
            return super().paintEvent(event)
        p = QStylePainter(self)
        opt = QStyleOptionToolButton()
        self.initStyleOption(opt)
        text, icon, rect = opt.text, QIcon(opt.icon), QRect(opt.rect)      # cópias: opt muda logo abaixo
        opt.text, opt.icon = "", QIcon()
        p.drawComplexControl(QStyle.CC_ToolButton, opt)               # só o fundo
        opt.text, opt.icon = text, icon
        opt.rect = rect.adjusted(0, 0, -self.ARROW, 0)
        p.drawControl(QStyle.CE_ToolButtonLabel, opt)
        opt.rect = QRect(rect.right() - 19, rect.top(), 14, rect.height())
        p.drawPrimitive(QStyle.PE_IndicatorArrowDown, opt)


class SplitButton(MenuButton):
    """Botão com uma parte que age e outra, com a seta, que abre o menu. No Darkly a linha entre as duas encosta na seta:
    aqui a parte da seta é mais larga, com a seta no meio."""
    ARROW = 32

    def __init__(self):
        super().__init__()
        self.setPopupMode(QToolButton.MenuButtonPopup)
        self.setFont(QApplication.font("QPushButton"))         # o tema usa letra menor nos botões de barra; este fica entre os comuns

    def setToolButtonStyle(self, style):
        super().setToolButtonStyle(style)
        self.fit_arrow()

    def fit_arrow(self):
        if not self._needs_arrow():
            return self.setMinimumWidth(0)
        opt = QStyleOptionToolButton()
        self.initStyleOption(opt)
        theirs = self.style().subControlRect(QStyle.CC_ToolButton, opt, QStyle.SC_ToolButtonMenu, self).width()
        self.setMinimumWidth(self.sizeHint().width() + self.ARROW - theirs)      # o tamanho sugerido já conta a seta do estilo

    def mousePressEvent(self, e):
        if self._needs_arrow() and e.button() == Qt.LeftButton and self.isEnabled() and e.position().x() >= self.width() - self.ARROW:
            self.showMenu()
        else:
            super().mousePressEvent(e)

    def paintEvent(self, event):
        if not self._needs_arrow():
            return super().paintEvent(event)
        p = QStylePainter(self)
        opt = QStyleOptionToolButton()
        self.initStyleOption(opt)
        text, icon, rect = opt.text, QIcon(opt.icon), QRect(opt.rect)      # cópias: opt muda logo abaixo
        opt.features = QStyleOptionToolButton.ToolButtonFeature(0)         # um botão inteiro, sem a linha e a seta do estilo
        opt.subControls = QStyle.SC_ToolButton
        opt.text, opt.icon = "", QIcon()
        p.drawComplexControl(QStyle.CC_ToolButton, opt)
        opt.text, opt.icon = text, icon
        opt.rect = rect.adjusted(0, 0, -self.ARROW, 0)
        p.drawControl(QStyle.CE_ToolButtonLabel, opt)
        x = rect.right() - self.ARROW
        line = QColor(self.palette().color(QPalette.ButtonText))
        line.setAlpha(60)
        p.setPen(line)
        p.drawLine(x, rect.top() + 9, x, rect.bottom() - 9)
        opt.rect = QRect(x + 1 + (self.ARROW - 14) // 2, rect.top(), 14, rect.height())
        p.drawPrimitive(QStyle.PE_IndicatorArrowDown, opt)


class TabChoice(QComboBox):
    """Opção da aba que um vídeo pode ignorar: se o nome ou a pasta dele foi editado à mão, mostra
    "Personalizado neste vídeo". currentData() continua sendo a opção da aba, que vale para os outros."""
    overridden = Signal()         # escolheu outra opção: o que foi editado à mão neste vídeo deixa de valer

    def __init__(self, label: str):
        super().__init__()
        self.label = label
        self.tab_index: int | None = None       # opção da aba enquanto mostra a personalizada
        self.currentIndexChanged.connect(self._picked)

    def currentData(self, role=Qt.UserRole):
        return self.itemData(self.currentIndex() if self.tab_index is None else self.tab_index, role)

    def set_tab(self, index: int):
        """Muda a opção da aba sem mexer no que foi editado neste vídeo."""
        if self.tab_index is None:
            self.setCurrentIndex(index)
        else:
            self.tab_index = index

    def show_manual(self, on: bool):
        if on == (self.tab_index is not None):
            return
        blocked = self.blockSignals(True)
        if on:
            self.tab_index = self.currentIndex()
            self.addItem(self.label)
            self.setCurrentIndex(self.count() - 1)
            self.setItemData(self.count() - 1, tr("Editado à mão neste vídeo. Os outros vídeos da aba seguem a opção:\n")
                             + self.itemText(self.tab_index), Qt.ToolTipRole)
        else:
            self.setCurrentIndex(self.tab_index)
            self.removeItem(self.count() - 1)
            self.tab_index = None
        self.blockSignals(blocked)

    def _picked(self, index: int):
        if self.tab_index is not None and index != self.count() - 1:
            self.tab_index = None
            blocked = self.blockSignals(True)
            self.removeItem(self.count() - 1)
            self.blockSignals(blocked)
            self.overridden.emit()


class MessageBar(QFrame):
    """Faixa de aviso dentro da janela, no estilo do KDE (KMessageWidget): cor do tipo, ícone, texto, ações e ×.
    No lugar das janelas que só informam: não interrompe e não some atrás da janela. Informação some sozinha depois de
    um tempo; aviso e erro ficam até a pessoa fechar ou até o próximo recado."""
    KINDS = {"info": ("link", "dialog-information"), "positive": ("positive", "dialog-positive"),
             "warning": ("neutral", "dialog-warning"), "error": ("negative", "dialog-error")}
    LINGER = 15_000
    toggled = Signal()                         # apareceu ou sumiu

    def __init__(self):
        super().__init__()
        self.setObjectName("recado")
        self.kind, self.full, self.compact = "info", "", False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 6, 6)
        lay.setSpacing(8)
        self.icon = QLabel()
        lay.addWidget(self.icon, 0, Qt.AlignVCenter)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.PlainText)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.text, 1)
        self.actions_row = QHBoxLayout()
        lay.addLayout(self.actions_row)
        close = QToolButton()
        close.setIcon(QIcon.fromTheme("window-close", QIcon.fromTheme("dialog-close")))
        close.setAutoRaise(True)
        close.setToolTip(tr("Fechar este aviso"))
        close.setAccessibleName(tr("Fechar aviso"))
        close.clicked.connect(self.hide)
        lay.addWidget(close, 0, Qt.AlignVCenter)
        self.timer = QTimer(self, singleShot=True, interval=self.LINGER)
        self.timer.timeout.connect(self.hide)
        tema.style(self, self._css)
        self.hide()

    def _css(self) -> str:
        c = tema.current().raw[self.KINDS[self.kind][0]]
        back = QColor(c)
        back.setAlpha(38)
        return (f"#recado {{ background: rgba({back.red()},{back.green()},{back.blue()},{back.alpha()});"
                f" border: 1px solid {c.name()}; border-radius: 6px; }}")

    def say(self, text: str, kind: str = "info", actions=()):
        self.kind = kind if kind in self.KINDS else "info"
        self.icon.setPixmap(QIcon.fromTheme(self.KINDS[self.kind][1]).pixmap(22, 22))
        self.full = text.strip()
        self._fit()
        while self.actions_row.count():
            w = self.actions_row.takeAt(0).widget()
            if w is not None:
                w.hide()                    # some já: o deleteLater só apaga quando o Qt volta ao laço principal
                w.setParent(None)
                w.deleteLater()
        for label, fn in actions:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, fn=fn: (self.hide(), fn()))
            self.actions_row.addWidget(b, 0, Qt.AlignVCenter)
        tema.style(self, self._css)
        self.show()
        self.toggled.emit()
        if self.kind in ("info", "positive") and not actions:
            self.timer.start()
        else:
            self.timer.stop()

    def set_compact(self, on: bool):
        """Janela baixa: uma linha só, com o texto inteiro na dica. Erro continua inteiro à vista."""
        self.compact = on
        self._fit()

    def _fit(self):
        one = self.compact and self.kind != "error"
        self.text.setWordWrap(not one)
        self.text.setSizePolicy(QSizePolicy.Ignored if one else QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.text.setToolTip(self.full if one else "")
        self.layout().setContentsMargins(10, 1 if one else 6, 6, 1 if one else 6)
        self.text.setText(self.text.fontMetrics().elidedText(self.full, Qt.ElideRight, max(self.text.width() - 4, 60)) if one else self.full)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.compact and e.size().width() != e.oldSize().width():
            QTimer.singleShot(0, self._fit)        # depois de o layout dar a largura ao texto

    def hideEvent(self, e):
        super().hideEvent(e)
        self.toggled.emit()


class EmptyState(QWidget):
    """Lista vazia: ícone, título, uma frase e os botões para começar (como no Dolphin e no Elisa).
    Fica por cima da área da lista; botão direito e arrastar passam direto para a lista e para a janela."""

    def __init__(self, view: QAbstractItemView, open_folder, open_files):
        super().__init__(view.viewport())
        self.view = view
        self.setContextMenuPolicy(Qt.NoContextMenu)      # o botão direito chega ao menu da lista
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.icon)
        self.title = QLabel()
        self.title.setAlignment(Qt.AlignCenter)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.45)
        f.setBold(True)
        self.title.setFont(f)
        lay.addWidget(self.title)
        self.text = QLabel()
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setWordWrap(True)
        tema.style(self.text, "color: palette(placeholder-text);")
        lay.addWidget(self.text, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.addStretch(1)
        self.folder_btn = QPushButton(QIcon.fromTheme("folder-open"), tr("Abrir pasta…"))
        self.folder_btn.clicked.connect(open_folder)
        self.files_btn = QPushButton(QIcon.fromTheme("list-add"), tr("Adicionar arquivos…"))
        self.files_btn.clicked.connect(open_files)
        for b in (self.folder_btn, self.files_btn):
            b.setMinimumHeight(34)
            row.addWidget(b)
        row.addStretch(1)
        lay.addSpacing(6)
        lay.addLayout(row)
        lay.addStretch(1)
        view.viewport().installEventFilter(self)
        self.show_for(False)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self._fit()
        return False

    def _fit(self):
        r = self.view.viewport().rect()
        self.setGeometry(r)
        big = r.height() >= 260
        self.icon.setVisible(r.height() >= 170)
        self.text.setVisible(r.height() >= 120)
        side = 96 if big else 48
        if getattr(self, "side", 0) != side:          # desenhar o ícone custa; só quando muda de tamanho
            self.side = side
            self.icon.setPixmap(app_icon().pixmap(side, side))
        width = max(200, min(560, r.width() - 40))
        self.text.setFixedWidth(width)
        self.text.setMinimumHeight(self.text.heightForWidth(width))     # duas linhas não podem ser espremidas

    def show_for(self, nothing_found: bool):
        """nothing_found: as pastas abertas não tinham vídeo."""
        if nothing_found:
            self.title.setText(tr("Nenhum vídeo encontrado"))
            self.text.setText(tr("As pastas abertas não têm vídeos (MKV, MP4…). Abra outra pasta ou arraste os vídeos para cá."))
            self.folder_btn.setText(tr("Abrir outra pasta…"))
        else:
            self.title.setText(tr("Comece por uma pasta"))
            self.text.setText(tr("Arraste para cá uma pasta de temporada ou de filme, ou vídeos e legendas. "
                              "Cada aba é um trabalho separado."))
            self.folder_btn.setText(tr("Abrir pasta…"))
        self._fit()
        self.show()
        self.raise_()


def green_arrow() -> QLabel:
    arrow = QLabel("➜")
    font = arrow.font()
    font.setBold(True)
    font.setPointSizeF(font.pointSizeF() * 1.5)
    arrow.setFont(font)
    tema.style(arrow, lambda: f"color: {tema.css('positive')};")
    arrow.setToolTip(tr("O arquivo da esquerda vai sair com o nome da direita"))
    arrow.setAccessibleName(tr("vira"))
    return arrow


# ------------------------------------------------------------------ utilidades

COL_EP, COL_VIDEO, COL_FORMAT, COL_AUDIO, COL_SUBS, COL_STATUS = range(6)
NO_AUDIO = tr("Nenhum áudio marcado: marque pelo menos um, senão o vídeo não é processado.")
LIBRARY_MODES = ("library", "library_here")
EP_HEADERS = [tr("Ep. / Ano"), tr("Vídeo"), tr("Formato"), tr("Áudios"), tr("Legendas"), "Status"]
TRACK_HEADERS = [tr("Manter"), tr("Tipo"), tr("Formato"), tr("Nome da faixa"), tr("Idioma"), tr("Padrão"), tr("Forçada"),
                 tr("Sincronia"), ""]
T_KEEP, T_KIND, T_FMT, T_TITLE, T_LANG, T_DEFAULT, T_FORCED, T_SYNC, T_PREVIEW = range(len(TRACK_HEADERS))
VIDEO_CODECS = {"h264": "H.264", "hevc": "HEVC", "av1": "AV1", "mpeg4": "MPEG-4", "vp9": "VP9",
                "mpeg2video": "MPEG-2", "vc1": "VC-1"}


@functools.cache
def app_icon() -> QIcon:
    """Ícone do app lido direto do arquivo (Flatpak, RPM ou código-fonte); lido uma vez só.

    Pelo tema (QIcon.fromTheme) não é confiável: dentro do Flatpak ele não achava nada, a janela
    ficava sem ícone e o KWin desenhava na barra de título uma versão velha que tinha em memória.
    """
    here = Path(__file__).resolve().parent
    candidates = [here.parent / "icons" / "apposoflix.svg"]                       # código-fonte
    for prefix in ("/app", "/usr", "/usr/local", str(Path.home() / ".local")):     # Flatpak, RPM, pip
        candidates.append(Path(prefix) / "share/icons/hicolor/scalable/apps" / f"{APP_ID}.svg")
    for svg in candidates:
        if svg.exists():
            icon = QIcon(str(svg))
            png_dir = svg.parent.parent.parent      # …/hicolor
            for size in (48, 128, 256, 512):
                png = png_dir / f"{size}x{size}/apps/{APP_ID}.png"
                if png.exists():
                    icon.addFile(str(png))
            return icon
    return QIcon.fromTheme(APP_ID, QIcon.fromTheme("video-x-generic"))


def natural(text: str):
    """Ordem "humana": Episódio 2 antes de Episódio 10."""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", text)]


def many(n: int, one: str, more: str) -> str:
    """"1 vídeo", "3 vídeos"."""
    return f"{n} {one if n == 1 else more}"


def clock(t: float) -> str:
    """3725 → "1:02:05"."""
    return f"{int(t) // 3600}:{int(t) // 60 % 60:02d}:{int(t) % 60:02d}"


def plural_s(n: int) -> str:
    """Plural com s: f"{n} legenda{plural_s(n)}"."""
    return "" if n == 1 else "s"


def many_videos(n: int) -> str:
    return many(n, tr("vídeo"), tr("vídeos"))


def gb(size: int) -> str:
    return decimal(f"{size / 1024**3:.1f} GB") if size >= 1024**3 else f"{size / 1024**2:.0f} MB"


def video_format(info: MediaInfo) -> tuple[str, str]:
    """("MKV · H.264 1080p · 2,1 GB", dica com duração e taxa)."""
    v = info.videos[0] if info.videos else None
    parts = [info.path.suffix.lstrip(".").upper()]
    if v:
        res = ""
        if v.width >= 3800 or v.height >= 2000:
            res = "4K"
        elif v.width >= 1900 or v.height >= 1000:
            res = "1080p"
        elif v.width >= 1260 or v.height >= 700:
            res = "720p"
        elif v.height:
            res = f"{v.height}p"
        parts.append(f"{VIDEO_CODECS.get(v.codec, v.codec.upper())} {res}".strip())
    else:
        parts.append(tr("sem vídeo"))
    size = info.size or (info.path.stat().st_size if info.path.exists() else 0)
    parts.append(gb(size))
    mins = int(info.duration // 60)
    tip = f"{mins // 60}h{mins % 60:02d}" if mins >= 60 else f"{mins} min"
    if v and v.width:
        tip += f" · {v.width}×{v.height}"
    if info.duration:
        tip += decimal(f" · {size * 8 / info.duration / 1e6:.1f} Mbps")
    return " · ".join(parts), tip


def video_quality(info: MediaInfo | None) -> tuple[str, float]:
    """("1080p", 23.976) do vídeo principal."""
    from .opensubs import quality_from_size
    v = info.videos[0] if info and info.videos else None
    return (quality_from_size(v.width, v.height), v.fps) if v else ("", 0.0)


def search_cache_file(ep: "Episode", languages: list[str], sites: str = "OpenSubtitles") -> Path:
    """sites entra no nome: guardar a chave do SubDL depois faz a busca de novo, agora nos dois."""
    import hashlib
    v = ep.info.path if ep.info else ep.pair.video        # o arquivo da imagem: é para ela que a legenda tem de servir
    try:
        st = v.stat()
        ident = f"3|{v.name}|{st.st_size}|{ep.ident.tmdb_id if ep.ident else ''}|{','.join(languages)}"
    except OSError:
        ident = f"{v}|{','.join(languages)}"
    if sites != "OpenSubtitles":
        ident += "|" + sites
    return (Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "buscas"
            / (hashlib.sha1(ident.encode()).hexdigest() + ".json"))


def done_icon() -> QIcon:
    """Círculo verde com ✔ (desenhado: o tema pode não ter um ícone verde). O verde vem do tema."""
    return _done_icon(tema.fill(tema.current().raw["positive"]).name())


@functools.cache
def _done_icon(green: str) -> QIcon:
    icon = QIcon()
    for size in (16, 22, 32, 48):
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(green))
        p.drawEllipse(1, 1, size - 2, size - 2)
        pen = QPen(Qt.white, max(1.6, size / 9), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline([QPoint(int(size * .28), int(size * .52)), QPoint(int(size * .44), int(size * .68)),
                        QPoint(int(size * .73), int(size * .34))])
        p.end()
        icon.addPixmap(pix)
    return icon


def done_tint() -> QColor:
    tint = QColor(tema.current().raw["positive"])
    tint.setAlpha(48)                  # suave: o texto continua legível no tema claro e no escuro
    return tint


def burned_tip(found) -> str:
    """Dica da legenda queimada: o que é e algumas falas lidas na imagem."""
    lang = naming.in_text(found.language).lower() if found.language else ""
    lines = [l for l in found.lines if len(l) <= 70][:3] or found.lines[:2]
    return (tr("Legenda{0} queimada na imagem: as falas já aparecem escritas no próprio vídeo (não é uma faixa, não dá para tirar nem trocar). "
               "Lido em alguns quadros:\n",
               tr(' em ') + lang if lang else '')
            + "\n".join(f"  “{l[:70]}”" for l in lines))


def summary(tracks: list[Track], kind: str, limit: int = 5) -> tuple[str, str]:
    """Resumo compacto com bandeiras (🇧🇷★ 🇧🇷F 🇺🇸 +30) e a dica com a lista completa."""
    kept = [t for t in tracks if t.kind == kind and t.keep]
    removed = sum(1 for t in tracks if t.kind == kind and not t.keep)
    # padrão primeiro, depois na ordem do arquivo
    shown = sorted(kept, key=lambda t: not t.default)
    items = [flag(t.language) + ("★" if t.default else "") + ("F" if t.forced else "") + ("+" if t.external else "")
             for t in shown[:limit]]
    text = " ".join(items) or tr("nenhuma")
    if len(kept) > limit:
        text += f" +{len(kept) - limit}"
    if removed:
        text += f"  (−{removed})"
    tip = "\n".join(f"{flag(t.language)} " + (tr("arquivo ") + t.path.name if t.external else tr("no vídeo"))
                    + f": {language_name(t.language) or t.language}"
                    + (f" “{t.final_title()}”" if t.final_title() else "")
                    + (tr(" · padrão") if t.default else "") + (tr(" · forçada") if t.forced else "")
                    + (" · SDH" if t.sdh else "") for t in kept)
    tip += ("\n" if tip else "") + (tr("\n{0} removida{1}", removed, plural_s(removed)) if removed else "")
    return text, (tip + tr("\n★ = padrão · F = forçada · + = de arquivo")).strip()


def centered(w):
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setAlignment(Qt.AlignCenter)
    lay.addWidget(w)
    return box


class TaskbarProgress:
    """Preenchimento atrás do ícone na barra de tarefas (KDE/GNOME: sinal Unity LauncherEntry). Processando, a porcentagem;
    nas outras tarefas, uma onda que vai e volta. A cor é a do tema do painel: o Plasma não deixa o app escolher, e o desenho
    do ícone vem sempre do arquivo .desktop."""
    WAVE = 1.2          # segundos de um lado ao outro
    EVERY = 100         # ms entre os passos (medido: ~2,5% de um núcleo no plasmashell)
    FLOOR = 0.4         # largura mínima do verde: mais estreito que os cantos do tema, o Plasma o desenha para fora do quadrado
    WAIT = 0.6          # tarefa mais curta que isto não chega a mexer no ícone

    def __init__(self):
        self.last = None
        self.since: float | None = None       # quando a onda começou
        self.timer = QTimer()
        self.timer.setInterval(self.EVERY)
        self.timer.timeout.connect(self._wave)
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusMessage
            self.bus, self.Message = QDBusConnection.sessionBus(), QDBusMessage
        except ImportError:
            self.bus = None

    def update(self, value: float | None, busy: bool = False):
        """value: quanto já foi; busy: trabalhando em algo sem porcentagem do conjunto."""
        if value is None and busy:
            if self.since is None:
                self.since = time.monotonic()
                self.timer.start()
                if self.last is not None:      # acabou de processar e já está em outra tarefa
                    self._send(None)
            return
        self.since = None
        self.timer.stop()
        self._send(value)

    def _wave(self):
        t = time.monotonic() - self.since - self.WAIT
        if t < 0:
            return
        if not QApplication.style().styleHint(QStyle.SH_Widget_Animation_Duration):
            self._send(1.0)                   # animações desligadas no sistema: aceso, sem se mexer
            return
        self._send((1 - math.cos(math.pi * t / self.WAVE)) / 2)

    def _send(self, value: float | None):
        state = None if value is None else round(self.FLOOR + (1 - self.FLOOR) * value, 2)
        if state == self.last or self.bus is None or not self.bus.isConnected():
            return
        self.last = state
        msg = self.Message.createSignal("/io/github/mniceas/ApposoFlix", "com.canonical.Unity.LauncherEntry", "Update")
        msg.setArguments([f"application://{APP_ID}.desktop",
                          {"progress": float(state or 0.0), "progress-visible": state is not None}])
        self.bus.send(msg)


def result_label(r) -> str:
    bits = [f"{flag(r.language)} {language_name(r.language) or r.language}"]
    if r.hash_match:
        bits.append(tr("✔ feita para este arquivo"))
    elif r.why:
        bits.append(r.why)
    bits.append(r.release or r.file_name or f"#{r.file_id}")
    extra = [r.source] if r.source != "OpenSubtitles" else []
    if r.hearing_impaired:
        extra.append("SDH")
    if r.foreign_parts_only:
        extra.append(tr("só partes estrangeiras"))
    if r.machine_translated:
        extra.append(tr("tradução automática"))
    if r.fps and r.fps not in (0,) and "fps" not in r.why:
        extra.append(decimal(f"{r.fps:g} fps"))
    if r.downloads or r.source == "OpenSubtitles":
        extra.append(tr("{0} downloads", thousands(r.downloads)))
    if r.upload_date:
        extra.append(tr("enviada {0}/{1}/{2}", r.upload_date[8:10], r.upload_date[5:7], r.upload_date[:4]))
    return " · ".join(bits) + f"  ({', '.join(extra)})"


def downloaded_file(folder: Path, ep: "Episode", r) -> Path:
    code = "pt-BR" if r.language == "pt-br" else r.language
    ext = Path(r.file_name).suffix.lower() if r.source == "SubDL" else ""
    return folder / f"{ep.pair.video.stem} [{r.source} {r.file_id}].{code}{ext if ext in ('.ass', '.ssa', '.vtt') else '.srt'}"


def already_downloaded(folder: Path, ep: "Episode", r) -> Path | None:
    """A legenda já baixada antes (do zip do SubDL pode ter vindo com outra extensão)."""
    base = downloaded_file(folder, ep, r).with_suffix("")
    for ext in (".srt", ".ass", ".ssa", ".vtt"):
        f = base.with_suffix(base.suffix + ext)
        if f.exists() and f.stat().st_size > 0:
            return f
    return None


class OnlineDialog(QDialog):
    """Resultados por vídeo: as que combinam com o vídeo (★ recomendada já marcada) e as outras.

    Dá para marcar mais de uma por vídeo. Mostra quais já foram baixadas (não gastam a cota) e de
    quando é a busca (resultados guardados não fazem nova busca)."""
    SEARCH_AGAIN, MAKE = 2, 3

    def __init__(self, parent, found: list[tuple[Episode, list, str, str]], languages: list[str], folder: Path,
                 quota: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("Legendas encontradas na internet"))
        self.folder = folder
        lay = QVBoxLayout(self)
        header(lay, "edit-find", tr("Escolha as legendas para baixar"),
               tr("★ = recomendada (já marcada): primeiro o seu idioma, depois a que mais combina com o vídeo. "
               "Legenda de outra qualidade ou versão serve: a sincronia é acertada depois de baixar, mesmo com "
               "cenas cortadas. Marque mais de uma se quiser comparar, ou deixe o app traduzir uma de outro idioma."))
        self.tree = QTreeWidget()
        self.tree.setItemDelegateForColumn(0, tema.CheckGap(self.tree))
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        lay.addWidget(self.tree, 1)
        self.items: list[tuple[Episode, object, QTreeWidgetItem]] = []
        self.to_translate: list[tuple] = []        # (Episode, legenda do vídeo | None, resultado em inglês | None, item)
        dates = set()
        for ep, results, error, date in found:
            if date:
                dates.add(date)
            name = ep.pair.key.label() if ep.pair.key else (ep.ident.title if ep.ident else ep.pair.video.name)
            quality, fps = video_quality(ep.info)
            head = QTreeWidgetItem([f"{name} — {ep.pair.video.name}"
                                    + (f"   ({quality}" + (decimal(f" · {fps:g} fps") if fps else "") + ")"
                                       if quality else "")])
            f = head.font(0)
            f.setBold(True)
            head.setFont(0, f)
            self.tree.addTopLevelItem(head)
            if ep.online_name:
                head.setText(0, head.text(0) + tr("   — no site: {0}", ep.online_name))
                head.setToolTip(0, tr("O OpenSubtitles conhece esta obra por outro nome; achei pelos nomes dos episódios."))
            if error:
                head.addChild(QTreeWidgetItem([tr("erro: {0}", error)]))
            elif not results:
                said = tr(" nem em ").join(in_text(k) for k in languages)
                here = ""
                if ep.site is not None:
                    k = ep.pair.key
                    langs = ep.site.languages(k.season or 1, k.episode) if k else ep.site.languages()
                    here = (tr(" · o site tem ") + (tr("deste episódio") if k else "") + tr(" em ") + language_list(langs) if langs else
                            tr(" · o site não tem nenhuma legenda ") + (tr("deste episódio") if k else tr("deste filme")))
                head.addChild(QTreeWidgetItem([tr("nada em {0}{1}", said, here)]))
            has_main = any(t.kind == "subtitle" and t.keep and not t.forced and t.language in
                           ({languages[0], "por"} if languages[0] == "pt-br" else {languages[0]})
                           and (t.path, t.stream) not in ep.poor        # tradução malfeita: é para trocar
                           for t in ep.tracks or [])
            best = results[0] if results else None
            # por idioma, na ordem de preferência: a que está no seu idioma vem antes de qualquer outra,
            # mesmo de outra qualidade (a sincronia é acertada depois, até com cenas cortadas)
            order = [k for k in languages if any(r.language == k for r in results)]
            order += sorted({r.language for r in results} - set(order))
            for k in order:
                group = [r for r in results if r.language == k]
                g = QTreeWidgetItem([f"{flag(k)} {language_name(k) or k} ({len(group)})"])
                head.addChild(g)
                for r in group[:30]:
                    already = already_downloaded(folder, ep, r) is not None
                    text = (tr("★ recomendada · ") if r is best else "") + result_label(r) \
                        + ("" if r.fits else tr("  — outra versão: passa pela sincronia automática")) \
                        + (tr("  — já baixada, não gasta a cota") if already else "")
                    it = QTreeWidgetItem([text])
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    on = r is best and not has_main and r.language == languages[0]
                    it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                    it.setToolTip(0, f"{r.file_name}\nfps: {r.fps or '?'}")
                    g.addChild(it)
                    self.items.append((ep, r, it))
                g.setExpanded(k == order[0])
            # tradução: da legenda em inglês que já está no vídeo, ou da melhor em inglês da busca
            goal = translate.goal()
            english = next((r for r in results if not r.foreign_parts_only and (r.language == "eng" if goal == "pt-br" else
                                                                                r.language != "eng")), None)
            inside = Workspace.pick_translation_source(ep.tracks or [])
            if inside is not None and (inside.language != "eng" if goal == "pt-br" else inside.language == "und" or is_transcript(inside)):
                inside = None
            if translate.serves_main() and (english or inside):
                come = (inside or english).language
                way = f"{flag(come)}→{flag(goal)} " if flag(come) else ""
                if inside is not None:
                    text = way + tr("Traduzir a legenda em {0} que já está no vídeo (não gasta a cota, já está em sincronia)", in_text(come))
                else:
                    text = (way + tr("Baixar em {0} e traduzir para {1}: {2}", in_text(come), in_text(goal), english.release or english.file_name)
                            + (f"  ({english.why})" if english.why else ""))
                it = QTreeWidgetItem([text])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                none_pt = not any(translate.in_goal(r.language) for r in results)
                it.setCheckState(0, Qt.Checked if none_pt and not has_main else Qt.Unchecked)
                it.setToolTip(0, tr("Tradução no seu computador (Ollama).\n"
                                 "Leva alguns minutos por episódio."))
                head.addChild(it)
                self.to_translate.append((ep, inside, english, it))
            if has_main:
                head.setText(0, head.text(0) + tr("   — já tem legenda em ") + (language_name(languages[0]) or languages[0])
                             + tr(", nada marcado"))
                head.setToolTip(0, tr("Este vídeo já tem legenda no seu primeiro idioma: nada vem marcado para não gastar a cota."))
            head.setExpanded(True)
        self.tree.itemChanged.connect(lambda *_: self._count())
        # nada achado é quase sempre nome ou temporada diferentes no site
        empty = [ep for ep, results, error, _ in found if not results and not error]
        ep0 = (empty or [found[0][0]])[0]
        site = next((ep.site for ep in empty if ep.site is not None), None)
        if site is not None:
            note = QLabel(site_summary(site, ep0.pair.key is not None, translate.serves_main()))
            note.setWordWrap(True)
            lay.addWidget(note)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("<b>Não achou?</b> O site pode usar outro nome ou temporada:") if empty else
                             tr("Procurar com outro nome ou temporada:")))
        self.name = QLineEdit(site.name if site is not None and site.name else search_name(ep0))
        self.name.setToolTip(tr("Ex.: “The Lighthouse Band” pode estar no site como “Letters from the Lighthouse”, temporada 3"))
        self.first_name = self.name.text()
        row.addWidget(self.name, 1)
        self.season = QSpinBox()
        self.season.setRange(0, 99)
        self.season.setPrefix(tr("Temporada "))
        self.season.setValue((ep0.pair.key.season or 1) if ep0.pair.key else 1)
        self.season.setVisible(ep0.pair.key is not None)
        self.first_season = self.season.value()
        row.addWidget(self.season)
        find = QPushButton(QIcon.fromTheme("edit-find"), tr("Buscar assim"))
        find.setAutoDefault(False)
        find.clicked.connect(lambda: self.done(self.SEARCH_AGAIN) if self.name.text().strip() else None)
        self.name.returnPressed.connect(find.click)
        row.addWidget(find)
        if empty and translate.serves_main():
            make = QPushButton(QIcon.fromTheme("audio-input-microphone"), tr("Gerar pelo áudio"))
            make.setAutoDefault(False)
            make.setToolTip(tr("Transcreve o áudio e traduz para {0}, no seu computador (alguns minutos por vídeo)", in_text(translate.goal())))
            make.clicked.connect(lambda: self.done(self.MAKE))
            row.addWidget(make)
        lay.addLayout(row)
        foot = QHBoxLayout()
        self.count = QLabel()
        self.count.setWordWrap(True)
        self.count.setAlignment(Qt.AlignHCenter)
        foot.addWidget(self.count, 1)
        lay.addLayout(foot)
        self.quota = quota
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        again = bb.addButton(tr("Buscar de novo na internet"), QDialogButtonBox.ResetRole)
        again.setToolTip(tr("Refaz a busca destes vídeos (a busca não gasta downloads da cota, mas tem limite por minuto)"))
        again.setVisible(bool(dates))
        again.clicked.connect(lambda: self.done(self.SEARCH_AGAIN))
        self.ok = bb.addButton(tr("Baixar marcadas"), QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        if dates:
            old = QLabel(tr("<i>Resultados guardados da busca de {0}.</i>", ', '.join(sorted(dates))))
            old.setAlignment(Qt.AlignHCenter)
            lay.insertWidget(lay.indexOf(self.tree), old)
        bb.setCenterButtons(True)
        self._count()
        fit(self, 1050, 680)

    def other(self) -> tuple[str, int] | None:
        """(nome, temporada) se a pessoa mudou algum dos dois."""
        now = (self.name.text().strip(), self.season.value())
        return now if now != (self.first_name, self.first_season) else None

    def _count(self):
        chosen = self.chosen()
        new = sum(1 for _, r, it in self.items if it.checkState(0) == Qt.Checked and tr("já baixada") not in it.text(0))
        new += sum(1 for ep, r in self.downloads_to_translate()
                   if already_downloaded(self.folder, ep, r) is None and (ep, r) not in chosen)
        missing = len(self.translations())
        self.count.setText(tr("{0} legenda{1} marcada{1}; {2} gastam download da cota.", len(chosen), plural_s(len(chosen)), new)
                           + (tr(" {0} para traduzir.", missing) if missing else "")
                           + (f"<br>{self.quota}" if self.quota else ""))
        self.ok.setEnabled(bool(chosen or missing))
        self.ok.setText(tr("Baixar e traduzir") if missing else tr("Baixar marcadas"))

    def translations(self) -> list[tuple]:
        """[(Episode, legenda que já está no vídeo)] a traduzir sem baixar nada, e as que dependem de download."""
        return [(ep, inside, english) for ep, inside, english, it in self.to_translate
                if it.checkState(0) == Qt.Checked]

    def downloads_to_translate(self) -> list[tuple]:
        return [(ep, english) for ep, inside, english in self.translations() if inside is None]

    def chosen(self):
        return [(ep, r) for ep, r, it in self.items if it.checkState(0) == Qt.Checked]


# ------------------------------------------------------------------ "Manter só idiomas…"

class DonorDialog(QDialog):
    """O que trazer dos outros vídeos: áudios e legendas, uma vez para todos os episódios."""
    def __init__(self, parent, jobs: list[tuple[Episode, object]], left: list[str]):
        super().__init__(parent)
        self.setWindowTitle(tr("Trazer faixas de outro vídeo"))
        lay = QVBoxLayout(self)
        one = len(jobs) == 1
        header(lay, "video-x-generic", tr("O que trazer do outro vídeo?") if one else tr("O que trazer dos {0} outros vídeos?", len(jobs)),
               tr("Entra como faixa nova, sem recomprimir, e a sincronia é acertada sozinha: o app compara o som dos dois vídeos, mesmo "
               "com dublagem em outro idioma ou cenas cortadas."))
        lay.setSpacing(12)
        self.boxes: list[tuple[donor.Choice, QCheckBox]] = []
        found = donor.choices([info for _, info in jobs])
        mine = [ep.tracks for ep, _ in jobs]
        for kind, title in (("audio", tr("Áudios")), ("subtitle", tr("Legendas"))):
            items = [c for c in found if c.track.kind == kind]
            if not items:
                continue
            card = Card(title)
            v = QVBoxLayout(card)
            v.setContentsMargins(14, 10, 14, 12)
            if len(items) > 8:                       # algumas séries trazem 30 legendas
                area = QScrollArea()
                area.setWidgetResizable(True)
                area.setFrameShape(QFrame.NoFrame)
                area.setMaximumHeight(240)
                inside = QWidget()
                area.setWidget(inside)
                v.addWidget(area)
                v = QVBoxLayout(inside)
                v.setContentsMargins(0, 0, 0, 0)
            for c in items:
                box = QCheckBox(f"{flag(c.track.language)}  {c.label()}" + ("" if c.count == len(jobs) else tr("  (em {0} de {1})", c.count, len(jobs))))
                box.setChecked(donor.suggested(c, mine))
                box.toggled.connect(self._refresh)
                v.addWidget(box)
                self.boxes.append((c, box))
            lay.addWidget(card)
        size = lambda i: f"{i.videos[0].width}×{i.videos[0].height}" if i.videos else ""      # noqa: E731
        ep, info = jobs[0]
        self.picture = QCheckBox(tr("Usar também a imagem do outro vídeo ({0}) no lugar da imagem do que está aberto ({1})", size(info), size(ep.info)))
        self.picture.setToolTip(tr("As faixas do que está aberto acompanham a imagem nova, já em sincronia. Dá para trocar depois, na lista de faixas."))
        self.picture.setVisible(all(i.videos and e.info.videos for e, i in jobs))
        self.picture.setChecked(all(donor.better_picture(e.info, i) for e, i in jobs))
        self.picture.toggled.connect(self._refresh)
        lay.addWidget(self.picture)
        if left:
            note = QLabel(tr("Sem episódio correspondente nesta aba, fica{0} de fora: ", '' if len(left) == 1 else 'm') + ", ".join(left[:4])
                          + ("…" if len(left) > 4 else ""))
            note.setWordWrap(True)
            lay.addWidget(note)
        lay.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.setCenterButtons(True)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText(tr("Trazer e sincronizar"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._refresh()
        fit(self, 640, 420)

    def _refresh(self):
        self.ok.setEnabled(bool(self.chosen()) or (self.picture.isChecked() and not self.picture.isHidden()))

    def chosen(self) -> set[tuple]:
        return {c.key for c, box in self.boxes if box.isChecked()}


class KeepDialog(QDialog):
    ROWS = 10                # idiomas por coluna

    def __init__(self, parent, episodes: list[Episode], current: Episode):
        super().__init__(parent)
        self.setWindowTitle(tr("Manter só alguns idiomas"))
        lay = QVBoxLayout(self)
        header(lay, "preferences-desktop-locale", tr("Quais idiomas ficam?"),
               tr("Valem todas as faixas do idioma, inclusive forçadas e SDH. As outras saem do vídeo novo."))
        lay.setSpacing(14)
        groups = QHBoxLayout()
        groups.setSpacing(14)
        self.boxes: dict[str, dict[str, QCheckBox]] = {}
        for kind, title, none in (("audio", tr("Áudios"), tr("nenhum")), ("subtitle", tr("Legendas"), tr("nenhuma"))):
            group = Card(title)
            v = QVBoxLayout(group)
            v.setContentsMargins(14, 10, 14, 12)
            v.setSpacing(10)
            g = QGridLayout()
            g.setHorizontalSpacing(28)
            g.setVerticalSpacing(8)
            counts: dict[str, int] = {}
            for ep in episodes:
                for t in ep.tracks or []:
                    if t.kind == kind:
                        counts[t.language] = counts.get(t.language, 0) + 1
            kept_now = {t.language for t in current.tracks if t.kind == kind and t.keep}
            self.boxes[kind] = {}
            order = sorted(counts, key=lambda k: (next((i for i, p in enumerate(naming.PREFERRED)
                                                        if naming.same_language(k, p)), 99), language_name(k) or k))
            for i, k in enumerate(order):
                cb = QCheckBox(f"{flag(k)}  {language_name(k) or k}")
                cb.setToolTip(tr("{0} faixa{1} em {2}", counts[k], plural_s(counts[k]), many_videos(len({id(e) for e in episodes}))))
                cb.setChecked(k in kept_now)
                g.addWidget(cb, i % self.ROWS, i // self.ROWS)
                self.boxes[kind][k] = cb
            if not counts:
                g.addWidget(QLabel(none), 0, 0)
            v.addLayout(g)
            v.addStretch(1)                       # poucos idiomas: ficam juntos em cima, sem se espalhar
            if len(counts) > 1:
                row = QHBoxLayout()
                for text, tip, pick in ((tr("Todos"), tr("Marca todos"), lambda k: True), (tr("Nenhum"), tr("Desmarca todos"), lambda k: False),
                                        (tr("Meus idiomas"), tr("Só os idiomas de Configurações → Idiomas"),
                                         lambda k: any(naming.same_language(k, p) for p in naming.PREFERRED))):
                    b = QToolButton()
                    b.setText(text)
                    b.setToolTip(tip)
                    b.clicked.connect(lambda _=False, kind=kind, pick=pick: [
                        cb.setChecked(pick(k)) for k, cb in self.boxes[kind].items()])
                    row.addWidget(b)
                row.addStretch(1)
                v.addLayout(row)
            groups.addWidget(group, 1 if kind == "subtitle" else 0)
        lay.addLayout(groups, 1)
        where = QVBoxLayout()
        where.setSpacing(6)
        name = current.pair.video.name
        self.only_this = QRadioButton(tr("Só em “{0}”", name if len(name) < 70 else name[:67] + '…'))
        self.all = QRadioButton(tr("Em todos os {0} vídeos desta aba", len(episodes)))
        group = QButtonGroup(self)
        for b in (self.all, self.only_this):
            group.addButton(b)
            where.addWidget(b, 0, Qt.AlignHCenter)
        lay.addLayout(where)
        (self.all if len(episodes) > 1 else self.only_this).setChecked(True)
        self.all.setEnabled(len(episodes) > 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.setCenterButtons(True)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def chosen(self, kind: str) -> set[str]:
        return {k for k, cb in self.boxes[kind].items() if cb.isChecked()}


# ------------------------------------------------------------------ painel do pôster

class InfoPanel(QScrollArea):
    """Pôster + informações da série/filme selecionado (TMDB), como um cartaz de cinema.
    Rola quando a janela é baixa (nada se sobrepõe)."""
    identify = Signal()

    W, H = 160, 240

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(self.W + 50)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.setWidget(inner)
        for w in (self.viewport(), inner):
            w.setAutoFillBackground(False)     # quem pinta o fundo é o cartão (paintEvent)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        self.poster = QLabel()
        self.poster.setFixedSize(self.W, self.H)
        self.poster.setAlignment(Qt.AlignCenter)
        tema.style(self.poster, "background: palette(base); border-radius: 6px;")
        lay.addWidget(self.poster, 0, Qt.AlignHCenter)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setAlignment(Qt.AlignHCenter)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        f.setBold(True)
        self.title.setFont(f)
        lay.addWidget(self.title)
        self.original = QLabel()                 # título original, quando é outro (dá para copiar e pesquisar)
        self.original.setWordWrap(True)
        self.original.setTextFormat(Qt.PlainText)
        self.original.setAlignment(Qt.AlignHCenter)
        self.original.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.original.setToolTip(tr("Título original"))
        lay.addWidget(self.original)
        self.facts = QLabel()
        self.facts.setWordWrap(True)
        self.facts.setAlignment(Qt.AlignHCenter)
        tema.style(self.facts, "color: palette(placeholder-text);")
        lay.addWidget(self.facts)
        self.dub = QLabel()
        self.dub.setWordWrap(True)
        self.dub.setTextFormat(Qt.RichText)
        self.dub.setOpenExternalLinks(True)
        tema.follow_html(self.dub)
        lay.addWidget(self.dub)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.text.setTextFormat(Qt.RichText)
        tema.follow_html(self.text)
        self.text.setOpenExternalLinks(True)
        lay.addWidget(self.text)
        self.fix = QPushButton(QIcon.fromTheme("edit-find"), tr("Não é esse? Corrigir…"))
        self.fix.setFlat(True)
        self.fix.clicked.connect(self.identify.emit)
        lay.addWidget(self.fix, 0, Qt.AlignHCenter)
        lay.addStretch(1)
        self.show_episode(None)

    def paintEvent(self, event):
        cartao.paint(self.viewport(), QPainter(self.viewport()))
        super().paintEvent(event)

    def _poster(self, data: bytes | None):
        self._data = data
        # pela largura da coluna, mas nunca mais de 40% da altura: em janela baixa o texto cabe sem rolar
        w = max(80, min(300, self.viewport().width() - 40, self.viewport().height() * 2 * 40 // 300))
        h = w * 3 // 2
        self.poster.setFixedSize(w, h)
        pm = QPixmap()
        if data and pm.loadFromData(data):
            self.poster.setPixmap(pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.poster.setPixmap(app_icon().pixmap(min(120, w), min(120, w)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._poster(getattr(self, "_data", None))

    def _show_dub(self, ep: "Episode | None"):
        """Só em vídeo sem áudio no idioma principal: se a dublagem existe e onde passa. As fontes pedem crédito: MyDubList e
        JustWatch (pelo TMDB). Cópia dublada nos arquivos da pessoa não entra aqui: é com o aviso, o Status e o botão direito."""
        about = ep.dub if ep is not None and Workspace._lacks_dub(ep) and ep.dub is not None and ep.dub.file is None else None
        parts, credit = [], []
        if about is not None:
            from .dubs import SITE
            name = in_text(naming.PREFERRED[0])
            if about.sources is not None:
                parts.append(tr("<b>Dublagem em {0}:</b> ", name) + (tr("não consta na lista") if not about.sources else
                                                               tr("existe") if about.sources > 1 else tr("talvez exista (só uma fonte diz)")))
                credit.append(f"<a href='{SITE}'>MyDubList</a>")
            if about.where:
                parts.append(tr("<b>Onde assistir:</b> ") + html.escape(", ".join(about.where[:4])) + ("…" if len(about.where) > 4 else "")
                             + tr(" <small>(confira o áudio lá)</small>"))
                credit.append(f"<a href='{html.escape(about.link, True)}'>JustWatch</a>" if about.link.startswith("https://") else "JustWatch")
        self.dub.setToolTip(tr("A lista de dublagens só cobre animes e não separa português do Brasil e de Portugal.") if len(credit) and "MyDubList" in credit[0]
                            and naming.PREFERRED[0] in ("pt-br", "pt-pt") else "")
        self.dub.setText("<p>" + "<br>".join(parts) + (tr("<br><small>Fontes: {0}</small>", ' · '.join(credit)) if credit else "") + "</p>" if parts else "")
        self.dub.setVisible(bool(parts))

    def show_episode(self, ep: "Episode | None", has_key: bool = True, state: str = ""):
        self._show_dub(ep)
        self.fix.setVisible(bool(ep and ep.ident and has_key))
        original = other_title(ep) if ep is not None else ""
        self.original.setText(original)
        self.original.setVisible(bool(original))
        if ep is None or ep.ident is None:
            self._poster(None)
            self.title.setText(APP)
            self.facts.setText(TAGLINE)
            self.text.setText("")
            return
        w, i = ep.work, ep.ident
        self._poster(ep.poster)
        self.title.setText(i.title + (f" ({i.year})" if i.year else ""))
        facts = [tr("Série") if i.kind == "serie" else tr("Filme")]
        html = []
        if w is not None:
            facts += w.genres[:3]
            if w.rating:
                facts.append(decimal(f"★ {w.rating:.1f}"))
            if w.seasons:
                facts.append(tr("{0} temporada{1}", w.seasons, 's' if w.seasons > 1 else ''))
            if w.runtime:
                facts.append(f"{w.runtime // 60}h{w.runtime % 60:02d}" if w.runtime >= 60 else f"{w.runtime} min")
            e = ep.ep_info
            if e is not None:
                html.append(f"<p><b>{ep.pair.key.label()} — {e.name or tr('episódio')}</b>"
                            + (f"<br><small>{e.air_date[8:10]}/{e.air_date[5:7]}/{e.air_date[:4]}</small>"
                               if len(e.air_date) == 10 else "") + "</p>")
                if e.overview:
                    html.append(f"<p>{e.overview}</p>")
            if w.overview:
                html.append(f"<p style='color: {tema.css("muted")}'>{w.overview}</p>" if e is not None else f"<p>{w.overview}</p>")
            ids = [f"<a href='{w.url}'>TMDB {w.id}</a>"]
            if w.imdb_id:
                ids.append(f"<a href='https://www.imdb.com/title/{w.imdb_id}/'>IMDb</a>")
            if w.tvdb_id:
                ids.append(f"TVDB {w.tvdb_id}")
            html.append("<p><small>" + " · ".join(ids) + "</small></p>")
        else:
            html.append(f"<p style='color: {tema.css("muted")}'>"
                        + (state or (tr("Sem informações da internet: o nome e o ano vêm dos arquivos e pastas. "
                                     "Para pôster e sinopse, coloque a chave do TMDB em Configurações.")
                                     if not has_key else tr("Buscando no TMDB…"))) + "</p>")
        self.facts.setText(" · ".join(facts))
        self.text.setText("".join(html))


class IdentifyDialog(QDialog):
    """Procurar a série/filme certo no TMDB quando a identificação automática errou."""

    def __init__(self, parent, client, ident: Identity, guesses: dict | None = None):
        """guesses: {"serie"|"filme": texto da busca} tirado do NOME DO ARQUIVO; o título que o TMDB deu pode ser o errado."""
        super().__init__(parent)
        self.client = client
        self.guesses = guesses or {}
        self.setWindowTitle(tr("Qual é este título?"))
        lay = QVBoxLayout(self)
        header(lay, "folder-videos", tr("Qual é este título?"),
               tr("Procure pelo nome e escolha na lista. Se trocar entre série e filme, a busca é refeita."))
        row = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItem(tr("Série"), "serie")
        self.kind.addItem(tr("Filme"), "filme")
        self.kind.setCurrentIndex(0 if ident.kind == "serie" else 1)
        self.query = QLineEdit(self.guesses.get(ident.kind) or ident.title + (f" {ident.year}" if ident.year else ""))
        self.kind.currentIndexChanged.connect(self._kind_changed)
        go = QPushButton(QIcon.fromTheme("edit-find"), tr("Buscar"))
        go.clicked.connect(self.search)
        self.query.returnPressed.connect(self.search)
        row.addWidget(self.kind)
        row.addWidget(self.query, 1)
        row.addWidget(go)
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        lay.addWidget(self.list, 1)
        self.note = QLabel()
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.setCenterButtons(True)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        fit(self, 600, 540)
        self.query.setFocus()
        self.search()

    def _kind_changed(self, _i):
        """Trocou Série ↔ Filme: o texto vira o do arquivo para o outro tipo (se a pessoa não escreveu outro) e busca de novo."""
        if self.query.text().strip() in self.guesses.values() and self.guesses.get(self.kind.currentData()):
            self.query.setText(self.guesses[self.kind.currentData()])
        self.search()

    def search(self):
        from .library import guess_year, strip_year
        from .tmdb import TMDBError
        text = self.query.text().strip()
        year = guess_year(text) if re.search(r"\b(19|20)\d\d\s*$", text) else None
        query = strip_year(re.sub(r"\s+(19|20)\d\d\s*$", "", text))
        self.list.clear()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for w in self.client.search(self.kind.currentData(), query, year)[:20]:
                it = QListWidgetItem(f"{w.title} ({w.year or '?'})" + (f" — {w.original_title}"
                                                                     if w.original_title and w.original_title != w.title else ""))
                it.setData(Qt.UserRole, w.id)
                it.setToolTip(w.overview[:400])
                self.list.addItem(it)
            self.note.setText("" if self.list.count() else tr("Nada encontrado; tente outro nome (em inglês costuma achar)."))
            if self.list.count():
                self.list.setCurrentRow(0)
        except TMDBError as e:
            self.note.setText(str(e))
        finally:
            QApplication.restoreOverrideCursor()

    def chosen(self) -> tuple[str, int] | None:
        it = self.list.currentItem()
        return (self.kind.currentData(), it.data(Qt.UserRole)) if it else None


# ------------------------------------------------------------------ uma aba

def confirm_loss(parent, busy: list[str], tabs: list, action: str) -> bool:
    """Antes de fechar ou limpar: avisa do trabalho em andamento (busy) e dos vídeos ainda não processados das abas.
    Sem nada a perder, não pergunta. action: texto do botão vermelho."""
    waiting = [(ws.display_name(), len(ws.unprocessed())) for ws in tabs if ws.unprocessed()]
    if not busy and not waiting:
        return True
    text = []
    if busy:
        text.append(tr("Ainda trabalhando ({0}).", ', '.join(busy)))
    if waiting:
        lines = [tr("• {0}: {1} vídeo{2}", name, n, '' if n == 1 else 's') for name, n in waiting[:8]]
        if len(waiting) > 8:
            lines.append(tr("… e mais {0} aba{1}", len(waiting) - 8, plural_s(len(waiting) - 8)))
        text.append(tr("Ainda não processados:\n") + "\n".join(lines) + tr("\n\nOs arquivos originais não mudam, mas as escolhas "
                    "feitas aqui (faixas, nomes, sincronia) se perdem."))
    box = QMessageBox(QMessageBox.Warning, APP, "\n\n".join(text), parent=parent)
    box.setOption(QMessageBox.Option.DontUseNativeDialog)      # a janela do KDE ignora a cor do botão
    go = box.addButton(action, QMessageBox.DestructiveRole)
    tema.style(go, lambda: tema.button("negative"))
    back = box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
    box.setDefaultButton(back)
    box.setEscapeButton(back)
    box.exec()
    return box.clickedButton() is go


# botões pintados: as cores vêm do tema (tema.button) e acompanham a troca de tema
GREEN = "positive"       # reprocessar: troca vídeos que já existem
BLUE = "accent"          # processar vídeos novos: a cor de destaque do tema


def confirm_replace(parent, title: str, text: str) -> bool | None:
    """Reprocessar o que a verificação corrigiu: True = originais para a lixeira; False = ficam; None = desistiu."""
    box = QMessageBox(QMessageBox.Question, APP, title, parent=parent)
    box.setOption(QMessageBox.Option.DontUseNativeDialog)      # a janela do KDE ignora a cor do botão
    box.setInformativeText(text)
    go = box.addButton(tr("Substituir os originais"), QMessageBox.AcceptRole)
    tema.style(go, lambda: tema.button(GREEN))
    keep = box.addButton(tr("Manter os originais"), QMessageBox.ActionRole)
    back = box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
    box.setDefaultButton(go)
    box.setEscapeButton(back)
    box.exec()
    return {go: True, keep: False}.get(box.clickedButton())


# o que falta → a linha do painel
FIX_TEXT = {"legenda": tr("Falta uma legenda boa"),
            "literal": tr("A tradução parece automática e malfeita (exemplos no Status, ao passar o mouse)"),
            "traduzir": tr("Legenda só em outro idioma"), "duvida": tr("Sincronia que não deu para confirmar"),
            "episodio": tr("A legenda parece ser de outro episódio: veja um trecho"),
            "comentario": tr("Parece haver um áudio de comentários: ouça 20 s"),
            "incerta": tr("Nem a transcrição deu certeza da sincronia: veja um trecho e confirme"),
            "idioma_legenda": tr("Legenda sem idioma marcado"), "idioma_audio": tr("Áudio sem idioma marcado"),
            "obra": tr("Obra não encontrada no TMDB")}


class _NoWheel(QObject):
    """A roda do mouse rola a lista; não muda o idioma nem a sincronia da faixa que estiver embaixo do cursor."""
    def eventFilter(self, _w, e):
        if e.type() == QEvent.Wheel:
            e.ignore()                 # quem rola é a lista, o pai
            return True
        return False


def compact_screen() -> bool:
    """Notebook 1366×768 (ou tela com escala grande): a janela usa o modo apertado. APPOSOFLIX_COMPACT=1/0 força."""
    forced = os.environ.get("APPOSOFLIX_COMPACT", "")
    if forced in ("0", "1"):
        return forced == "1"
    if QApplication.platformName() == "offscreen":
        return False
    screen = QApplication.primaryScreen()
    if screen is None:
        return False
    g = screen.availableGeometry()
    return g.width() < 1300 or g.height() < 760


def info_key() -> str:
    """Mostrar a coluna de informações é lembrado à parte na tela pequena (lá ela começa fechada)."""
    return "janela/informacoes_compacta" if compact_screen() else "janela/informacoes"


class SlimButton(QPushButton):
    """Botão que, em janela estreita, mostra só o ícone; o texto vai para a primeira linha da dica."""

    def __init__(self, icon: QIcon, text: str = ""):
        super().__init__(icon, "")
        self.slim = False
        self._text, self._tip = "", ""
        self.setText(text)

    def set_slim(self, on: bool):
        if on != self.slim:
            self.slim = on
            self.setText(self._text)

    def setText(self, text: str):
        self._text = text
        super().setText("" if self.slim else text)
        self.setAccessibleName(text)
        self._update_tip()

    def text(self) -> str:
        return self._text

    def setToolTip(self, tip: str):
        self._tip = tip
        self._update_tip()

    def _update_tip(self):
        super().setToolTip("\n".join(x for x in (self._text, self._tip) if x) if self.slim else self._tip)


def no_wheel(*widgets):
    for w in widgets:
        w.setFocusPolicy(Qt.StrongFocus)
        w.installEventFilter(_NoWheel(w))


class FixBar(QFrame):
    """Painel da verificação, em cima da lista: o que está pronto, o que falta e o botão que resolve cada coisa.
    Em janela baixa fica numa linha só; “Ver o que falta” abre o resto por cima, sem empurrar a lista."""

    def __init__(self):
        super().__init__()
        self.setObjectName("fixbar")
        tema.style(self, "#fixbar { border: 1px solid palette(highlight); border-radius: 6px; }")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(10, 6, 10, 6)
        self.lay.setSpacing(4)
        top = QHBoxLayout()
        self.head = QLabel()
        self.head.setWordWrap(True)
        top.addWidget(self.head, 1)
        self.more = QToolButton()
        self.more.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.more.clicked.connect(self.open_details)
        self.more.hide()
        top.addWidget(self.more)
        self.close_btn = QToolButton()         # só quando a verificação foi feita na própria aba
        self.close_btn.setAutoRaise(True)
        self.close_btn.setIcon(QIcon.fromTheme("window-close"))
        self.close_btn.setToolTip(tr("Fechar o resultado da verificação. As faixas ficam como estão."))
        self.close_btn.hide()
        top.addWidget(self.close_btn)
        self.lay.addLayout(top)
        self.detail = QWidget()
        self.detail_lay = QVBoxLayout(self.detail)
        self.detail_lay.setContentsMargins(0, 0, 0, 0)
        self.detail_lay.setSpacing(4)
        self.lay.addWidget(self.detail)
        self.pop = QFrame(self, Qt.Popup)
        self.pop.setObjectName("fixpop")
        tema.style(self.pop, "#fixpop { border: 1px solid palette(highlight); background: palette(window); }")
        QVBoxLayout(self.pop).setContentsMargins(10, 8, 10, 8)
        self.compact = False
        self.lines = 0
        self.state = None
        self.hide()

    def set_compact(self, on: bool):
        if on == self.compact:
            return
        self.compact = on
        if on:
            self.pop.layout().addWidget(self.detail)
        else:
            self.pop.hide()
            self.lay.addWidget(self.detail)
            self.detail.show()
        self.more.setVisible(on)
        self.head.setWordWrap(not on)          # numa linha: o texto inteiro fica na dica
        self.head.setSizePolicy(QSizePolicy.Ignored if on else QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.lay.setContentsMargins(*((8, 2, 4, 2) if on else (10, 6, 10, 6)))

    def open_details(self):
        self.pop.setMinimumWidth(min(max(self.width(), 520), 900))
        self.pop.adjustSize()
        self.pop.move(self.mapToGlobal(self.rect().bottomLeft()))
        self.pop.show()

    def _call(self, fn):
        self.pop.hide()                        # o botão abre janela ou muda a lista: o quadro por cima atrapalharia
        fn()

    def show_state(self, title: str, lines: list, where: str):
        """lines: (texto, botões, o que fazer ao clicar nos episódios citados)."""
        now = (title, [(text, [b[0] for b in bs]) for text, bs, _ in lines], where)
        self.calls = [[b[2] for b in bs] for _, bs, _ in lines]      # os vídeos podem mudar sem mudar o texto
        self.picks = [pick for _, _, pick in lines]
        if now != self.state:                  # refazer à toa perderia o clique de quem está com o mouse no botão
            self.state = now
            while self.detail_lay.count():
                self.detail_lay.takeAt(0).widget().deleteLater()
            self.head.setText(f"<b>{title}</b>")
            self.head.setToolTip(title)
            for i, (text, bs, pick) in enumerate(lines):
                w = QWidget()
                row = QHBoxLayout(w)
                row.setContentsMargins(0, 0, 0, 0)
                label = QLabel("⚠ " + text)
                label.setWordWrap(True)
                if pick:
                    label.setToolTip(tr("Clique nos episódios para selecionar todos eles na lista."))
                    label.linkActivated.connect(lambda _href, i=i: (self.pop.hide(), self.picks[i]()))
                row.addWidget(label, 1)
                for j, (name, icon, _) in enumerate(bs):
                    b = QPushButton(QIcon.fromTheme(icon), name)
                    b.clicked.connect(lambda _=False, i=i, j=j: self._call(self.calls[i][j]))
                    row.addWidget(b)
                self.detail_lay.addWidget(w)
            if where:
                note = QLabel(where)
                note.setWordWrap(True)
                tema.style(note, "color: palette(placeholder-text);")
                self.detail_lay.addWidget(note)
            self.lines = len(lines)
            self.more.setText(tr("Ver o que falta ({0}) ▾", len(lines)) if lines else tr("Detalhes ▾"))
            self.more.setEnabled(bool(lines or where))
        self.show()


class Workspace(QWidget):
    progress_changed = Signal()       # a % desta aba mudou (ou terminou)
    busy_changed = Signal()           # uma tarefa começou ou acabou
    name_changed = Signal()
    work_done = Signal(str, str)     # título e texto do aviso: uma tarefa demorada terminou (ou espera resposta)
    settings_wanted = Signal(str)    # abrir as Configurações numa seção
    check_wanted = Signal(list)      # verificar só estes vídeos
    history_wanted = Signal(list)    # abrir o histórico com estes registros escolhidos
    info_toggled = Signal(bool)      # botão de mostrar/ocultar a coluna de informações

    SAVED = (("container", "container"), ("compress", "compress"), ("encoder", "encoder"),
             ("out_mode", "out_mode"), ("name_mode", "name_mode"), ("title_mode", "title_mode"))

    def __init__(self, settings: QSettings):
        super().__init__()
        self.settings = settings
        self.choices_offered: set[Path] = set()     # vídeos em que já ofereci repetir as escolhas de faixas
        self.opening_lines: tuple | None = None    # (vídeo, legenda) cujas falas estão sendo lidas para o editor
        self.choices_made: dict[int, tuple] = {}    # vídeo processando → (obra, modelo), guardado quando ficar pronto
        self.auto = Lane()                    # sincronia das legendas novas: não ocupa a aba
        self.auto_queue: list[tuple[Episode, Track]] = []
        self.listen_queue: list[tuple[Episode, Track, bool]] = []      # áudios para descobrir o idioma (pedido à mão?)
        self.dub_queue: list[Episode] = []                             # vídeos sem áudio no idioma principal (dubs.py)
        self.burn_queue: list[Episode] = []                            # vídeos para ver se a legenda está na imagem
        self.priority_boxes: dict[Worker, QMessageBox] = {}     # perguntas “continuar mesmo assim?” abertas
        self.auto_timer = QTimer(self, singleShot=True, interval=150)
        self.auto_timer.timeout.connect(self._next_auto_sync)
        self.mux_guess, self.mux_raw, self.mux_began = 0.0, {}, 0.0   # quanto a compressão deve levar (expected_time)
        self.go_after_sync = False            # clicou em Processar antes de a sincronia terminar
        self.mode_dirs = {"custom": "", "library": ""}     # a pasta escolhida em cada modo de salvar
        self.dir_mode = ""
        self.sizing = Lane()                  # estimativa do tamanho comprimido: não ocupa a aba e para quando se processa
        self.size_book = estimate.Book()
        self.size_short = ""                  # “~2,1 GB”, para o resumo da janela estreita
        self.size_trouble: tuple | None = None                 # (opções, recado): não deu, ou está esperando outro programa
        self.size_timer = QTimer(self, singleShot=True, interval=1200)          # espera acabar de escolher e de marcar
        self.size_timer.timeout.connect(self._measure_size)
        self.pace_due: tuple | None = None    # (MediaInfo, opções, segundos): vídeo que ficou pronto sem trecho medido antes
        self.pace_timer = QTimer(self, singleShot=True, interval=1500)
        self.pace_timer.timeout.connect(self._measure_pace)
        self.episodes: list[Episode] = []
        self.leftover: list[SubtitleFile] = []
        self.current: Episode | None = None
        self.main = Lane()                # ler, processar, sincronizar, buscar, baixar
        self.ai = Lane()                  # transcrever e traduzir: demora, não pode segurar o resto
        self.ai_queue: list[tuple] = []   # pedidos esperando a vez: ([(Episode, Track)], função que começa)
        self.ai_finished: set[int] = set()
        self.sources: list[str] = []
        self.sort_col, self.sort_desc = COL_EP, False
        self.jobs_total = self.jobs_done = self.jobs_ok = self.jobs_bad = 0
        self.job_fraction = 0.0
        self.finished_note = ""
        self.findings: dict = {}          # vídeo → [check.Found]: o que a verificação achou
        self.in_place = False             # aba aberta pelo menu Verificar: troca os arquivos no lugar
        self.unheard: set = set()         # verificados na aba, mas parou antes de conferir a sincronia
        self.offer, self.turn_after, self.turning, self.turned, self.turn_sync = None, [], {}, [], []     # imagem de outro vídeo
        self.carry: dict = {}             # id da faixa → ajuste à mão que se soma ao da imagem nova
        self.compared: dict = {}          # vídeo → o que a transcrição respondeu, quando não deu certeza
        self.confirmed: set = set()       # vídeos com a sincronia conferida depois
        self.quality_ok: set = set()      # vídeos em que a pessoa disse que a tradução está boa
        self.audio_ok: set = set()        # vídeos em que a pessoa ouviu e manteve os dois áudios
        self.fix_waiting: set = set()     # vídeos em que ainda falta alguma coisa
        self.many_folders = False
        self.temps_offered: set = set()      # temporários já oferecidos para a lixeira (pergunta uma vez só)
        self.fix_roots: dict = {}         # vídeo → biblioteca em que ele já está (corrigir nomes e pastas)
        self.after_open = None            # o que fazer quando os vídeos terminarem de abrir
        self.translate_after: list[tuple[Episode, Track]] = []     # a traduzir quando baixar/sincronizar terminar
        self.translate_downloads: list[tuple] = []

        self.compact = compact_screen()        # tela pequena: só decide como a janela COMEÇA; depois vale o tamanho (_adapt)
        self.layout_mode = None
        self.info_auto_hidden = False
        lay = QVBoxLayout(self)
        if self.compact:
            lay.setContentsMargins(4, 4, 4, 4)
            lay.setSpacing(4)
        self.counts = Note()                   # quantos vídeos e legendas (barra de status)
        self.hint = Note()                     # recados: o que fazer, o que terminou (barra de status)
        for label in (self.counts, self.hint):
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            label.setWordWrap(True)
        self.counts.setWordWrap(False)
        tema.style(self.hint, "color: palette(placeholder-text);")

        # | lista de vídeos          | informações |
        # | faixas        | saída    | (coluna)    |   todas as divisões podem ser arrastadas
        # Janela pequena: a saída vira uma linha de resumo (“Alterar…”), o painel da verificação uma linha só, a coluna de
        # informações se fecha e os botões ficam só com o ícone. Nenhuma parte rola, só as listas.
        left = Splitter(Qt.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        self.fix_bar = FixBar()                # janela baixa: vai para a linha do botão de marcar
        self.fix_bar.close_btn.clicked.connect(self.forget_check)
        tl.addWidget(self.fix_bar)
        self.message = MessageBar()            # muda de lugar conforme o assunto: say()
        self.message_of: Episode | None = None
        self.message.toggled.connect(self._save_height)
        tl.addWidget(self.message)
        self.top_lay = tl
        self.fix_timer = QTimer(self, singleShot=True, interval=60)
        self.fix_timer.timeout.connect(self._refresh_fix_bar)
        self.top_marks = QWidget()
        self.top_marks_row = self._marks_row()
        self.top_marks_row.setContentsMargins(0, 0, 0, 0)
        self.top_marks.setLayout(self.top_marks_row)
        tl.addWidget(self.top_marks)
        tl.addWidget(self._episode_table(), 1)
        left.addWidget(top)
        self.bottom = bottom = Splitter(Qt.Horizontal)
        bottom.addWidget(self._tracks_box())
        self.output_form = self._output_form()
        self.output_form.setAutoFillBackground(False)
        self.form_grew = False
        self.form_timer = QTimer(self, singleShot=True, interval=0)
        self.form_timer.timeout.connect(self._fit_form)
        self.output_form.changed.connect(self._form_changed)
        no_wheel(*self.output_form.findChildren(QComboBox), *self.output_form.findChildren(QSpinBox))
        self.output_box = Card(tr("Saída desta aba"))
        QVBoxLayout(self.output_box).addWidget(self.output_form)
        self.output_box.layout().setContentsMargins(4, 4, 4, 4)
        self.output_box.setMinimumWidth(300)
        bottom.addWidget(self.output_box)
        bottom.setStretchFactor(0, 3)
        bottom.setStretchFactor(1, 1)
        bottom.setSizes([940, 350])
        self.output_dialog = None              # “Alterar…”: a mesma caixa de opções, numa janela à parte
        self.low = QWidget()                   # as faixas e a saída, com o lugar dos avisos sobre as faixas em cima
        self.low_lay = QVBoxLayout(self.low)
        self.low_lay.setContentsMargins(0, 0, 0, 0)
        self.low_lay.addWidget(bottom, 1)
        left.addWidget(self.low)
        left.setSizes([380, 460] if self.compact else [420, 420])
        self.info = InfoPanel()
        self.info.identify.connect(self.identify_dialog)
        self.across = across = Splitter(Qt.Horizontal)
        across.addWidget(left)
        across.addWidget(self.info)
        across.setStretchFactor(0, 1)
        across.setStretchFactor(1, 0)
        across.setSizes([1100, 240])
        self.splitters = {"lista": left, "faixas": bottom, "informacoes": across}
        for sp in self.splitters.values():
            sp.setChildrenCollapsible(False)
            sp.setHandleWidth(8)
        # a altura da lista e das faixas se ajusta ao que há nelas (_fit_split), a partir da divisão lembrada
        self.split_share, self.split_state, self.split_by_hand = 0.5, None, False
        self.split_timer = QTimer(self, singleShot=True, interval=0)
        self.split_timer.timeout.connect(self._fit_split)
        left.splitterMoved.connect(self._split_moved)
        self.show_info(settings.value(info_key(), not self.compact, type=bool))
        lay.addWidget(across, 1)

        self.total = QProgressBar()
        self.total.setFormat("%p%")
        self.total.hide()
        self.total.setMinimumWidth(140)
        self.total.setMaximumWidth(220)
        self.doing = Elided()                       # ao lado da barra: o que está fazendo, em qual vídeo e há quanto tempo
        self.doing.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.doing.hide()
        self.doing_since = self.doing_seen = 0.0
        self.doing_timer = QTimer(self)
        self.doing_timer.setInterval(300)
        self.doing_timer.timeout.connect(self._refresh_doing)
        self.sync_results: list = []
        self.ai_step = None                         # o vídeo da transcrição ou tradução em andamento
        self.steps: dict[int, tuple] = {}           # id(Episode) → (Episode, Step) das etapas demoradas
        self.step_timer = QTimer(self)
        self.step_timer.setInterval(1000)
        self.step_timer.timeout.connect(self._tick_steps)
        self.out_summary = QWidget()           # janela pequena: a saída numa linha
        srow = QHBoxLayout(self.out_summary)
        srow.setContentsMargins(4, 0, 4, 0)
        self.out_summary_text = QLabel()
        self.out_summary_text.setTextFormat(Qt.RichText)
        self.out_summary_text.setWordWrap(True)
        self.out_summary_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # não alarga a janela
        self.out_summary_text.setMinimumWidth(0)
        srow.addWidget(self.out_summary_text, 1)
        change = QPushButton(QIcon.fromTheme("configure"), tr("Alterar…"))
        change.setToolTip(tr("Onde salvar, nome do arquivo, formato e compressão desta aba"))
        change.clicked.connect(self.open_output_dialog)
        srow.addWidget(change)
        self.out_summary.hide()
        run_row = QHBoxLayout()
        self.go = QPushButton(QIcon.fromTheme("media-playback-start"), tr("Processar vídeos marcados"))
        self.go.setEnabled(False)
        self.go.clicked.connect(self.start)
        tall = 34 if self.compact else 46
        self.go.setMinimumSize(200 if self.compact else 340, tall)
        bold = self.go.font()
        bold.setBold(True)
        bold.setPointSizeF(bold.pointSizeF() * 1.15)
        self.go.setFont(bold)
        self.go.setToolTip(tr("Gera os vídeos marcados (caixinha na coluna Ep.). Para fazer de novo um que já foi\n"
                           "processado, marque a caixinha dele outra vez."))
        self.cancel = QPushButton(QIcon.fromTheme("process-stop"), tr("Parar"))
        self.cancel.setMinimumHeight(tall)
        self.cancel.hide()
        self.cancel.clicked.connect(self.stop)
        self.peek = SplitButton()
        self.peek.setIcon(QIcon.fromTheme("media-playback-start"))
        self.peek.setText(tr("Testar um trecho"))
        self.peek.setToolTip(tr("Abre no seu player 1 minuto e meio do vídeo, com o áudio, a legenda (se houver) e a sincronia\n"
                             "como estão agora, sem processar o vídeo inteiro. Para testar outro áudio ou outra legenda,\n"
                             "selecione a faixa antes; sem isso, vale a padrão. Seta: escolher o trecho."))
        self.peek.clicked.connect(lambda: self.sneak_peek(0.35))
        self.peek_menu = QMenu(self)
        self.peek_menu.aboutToShow.connect(self._fill_peek_menu)
        self.peek.setMenu(self.peek_menu)
        self.open_out = SlimButton(QIcon.fromTheme("document-open-folder"), tr("Abrir pasta do arquivo gerado"))
        self.open_out.setToolTip(tr("Abre a pasta onde o vídeo selecionado foi (ou será) salvo"))
        self.open_out.clicked.connect(self.open_output_folder)
        self.peek.setToolButtonStyle(Qt.ToolButtonIconOnly if self.compact else Qt.ToolButtonTextBesideIcon)
        for w in (self.peek, self.open_out):
            w.setMinimumHeight(tall)
            w.setEnabled(False)
        self.replace = QCheckBox(tr("Mandar o original para a lixeira"))
        self.replace.setToolTip(tr("Só depois que o novo arquivo ficar pronto. Dá para recuperar pela lixeira.\n"
                                "Se só mudam as etiquetas de um MKV, o próprio arquivo é alterado, sem cópia (Configurações → Idiomas e legendas)."))
        self.trash_subs = QCheckBox(tr("Mandar as legendas usadas para a lixeira"))
        self.trash_subs.setToolTip(tr("Os .srt/.ass que entraram no vídeo, só depois que ele ficar pronto.\n"
                                   "Evita legenda repetida no player (a de dentro do vídeo e a do arquivo)."))
        self.replace.toggled.connect(lambda _on: (self._show_target(), self.fix_timer.start()))
        self.after_box = QWidget()            # o que acontece com os arquivos de hoje, ao lado do botão que processa
        after = QVBoxLayout(self.after_box)   # (janela pequena: dentro de “Alterar…”, com as outras opções de saída)
        after.setContentsMargins(0, 0, 0, 0)
        after.setSpacing(2)
        after.addWidget(self.replace)
        after.addWidget(self.trash_subs)
        self.trash_subs.toggled.connect(lambda _on: self._refresh_out_summary())
        run_row.addWidget(self.after_box)
        self.run_row = run_row
        run_row.addWidget(self.out_summary, 1)          # janela pequena: a saída numa linha, ao lado do botão
        run_row.addStretch()
        run_row.addWidget(self.peek)
        run_row.addWidget(self.go)
        run_row.addWidget(self.cancel)
        run_row.addWidget(self.open_out)
        run_row.addStretch()
        lay.addLayout(run_row)
        lay.addWidget(self._ai_bar())          # tradução e transcrição: uma linha própria, só enquanto trabalham
        # barra de status, uma linha só: contagem | recado | andamento. Um recado comprido quebra em duas linhas.
        self.status_row = QHBoxLayout()
        self.status_row.setContentsMargins(4, 0, 4, 0)
        self.status_row.setSpacing(12)
        self.status_row.addWidget(self.counts)
        self.status_row.addWidget(self.hint, 1)
        self.status_row.addStretch()
        self.status_row.addWidget(self.doing, 1)
        self.status_row.addWidget(self.total)
        lay.addLayout(self.status_row)
        self.meta_state = ""

        self.load_settings()
        self._hint()
        self._show_tracks()
        self._adapt()            # nasce no arranjo menor (ainda sem tamanho): a janela nunca pede mais que a tela e cresce depois

    # ---------------------------------------------------------------- montagem

    def _ai_bar(self):
        """Andamento da tradução/transcrição, com o seu próprio Parar: o resto da aba continua livre."""
        self.ai_box = QWidget()
        row = QHBoxLayout(self.ai_box)
        row.setContentsMargins(0, 0, 0, 0)
        self.ai_label = QLabel()
        self.ai_progress = QProgressBar()
        self.ai_progress.setRange(0, 100)
        self.ai_stop = QPushButton(QIcon.fromTheme("process-stop"), tr("Parar"))
        self.ai_stop.clicked.connect(self.stop_ai)
        row.addWidget(self.ai_label)
        row.addWidget(self.ai_progress, 1)
        row.addWidget(self.ai_stop)
        self.ai_box.hide()
        return self.ai_box

    def _marks_row(self):
        row = QHBoxLayout()
        self.mark_videos = SlimButton(QIcon.fromTheme("video-x-generic"), tr("Desmarcar todos os arquivos"))
        self.mark_videos.setToolTip(tr("Marca ou desmarca todos os arquivos da lista (os marcados entram no processamento)"))
        self.mark_videos.clicked.connect(self._toggle_videos)
        row.addWidget(self.mark_videos)
        self.check_btn = SlimButton(QIcon.fromTheme("checkbox"), tr("Verificar legendas"))
        self.check_btn.setToolTip(tr("Vê se cada vídeo desta aba tem legenda no seu idioma, se ela é completa, se está no tempo certo\n"
                                  "e se não é automática com defeito. Mostra aqui mesmo o que falta e como resolver.\n"
                                  "Só lê: nada muda nos arquivos. Com vários vídeos selecionados, verifica só eles."))
        self.check_btn.clicked.connect(lambda: self.check_here())
        row.addWidget(self.check_btn)
        row.addStretch()
        self.info_button = QToolButton()
        self.info_button.setAutoRaise(True)
        self.info_button.clicked.connect(lambda: self.info_toggled.emit(self.info.isHidden()))
        row.addWidget(self.info_button)
        return row

    # ---------------------------------------------------------------- tamanho da janela

    ROOMY = 1400
    NARROW, SHORT = 1180, 720          # abaixo disso (largura/altura da aba) a aba se reorganiza

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt()

    def showEvent(self, event):
        super().showEvent(event)
        self._adapt()

    def _adapt(self):
        """Reorganiza a aba para caber sem rolar: notebook pequeno, tela grande, janela pela metade."""
        narrow, short = self.width() < self.NARROW, self.height() < self.SHORT
        self.add_other.set_slim(self.width() < self.ROOMY)       # a linha dos botões das faixas é a mais larga da aba
        if (narrow, short) == self.layout_mode:
            return
        self.layout_mode = (narrow, short)
        for b in self.findChildren(SlimButton):
            if b is not self.add_other:
                b.set_slim(narrow)
        self.peek.setToolButtonStyle(Qt.ToolButtonIconOnly if narrow else Qt.ToolButtonTextBesideIcon)
        tall = 34 if short else 46
        self.go.setMinimumSize(200 if narrow else 260, tall)
        for w in (self.cancel, self.peek, self.open_out):
            w.setMinimumHeight(tall)
        self.tracks.setMinimumHeight(62 if short else 110)
        self.table.setMinimumHeight(78 if short else 0)          # o cabeçalho e um vídeo (0 = o normal da tabela)
        self._tracks_title(getattr(self, "tracks_title_text", self.tracks_box.title()))
        self._place_output(summary=narrow or short)
        self.fix_bar.set_compact(short)
        self.message.set_compact(short)
        if short:                              # uma linha a menos em cima da lista
            self.top_marks_row.insertWidget(2, self.fix_bar, 2)
        else:
            self.top_lay.insertWidget(0, self.fix_bar)
        self.counts.setWordWrap(narrow)        # a contagem quebra em duas linhas em vez de alargar a janela…
        self.status_row.setStretchFactor(self.counts, 1 if narrow else 0)      # …mas só se faltar lugar
        if short and narrow:                   # e outra nas faixas: os botões (só ícone) no fim da linha da pasta
            self.where_row.addWidget(self.track_marks)
        else:
            self.tracks_v.insertWidget(self.tracks_v.indexOf(self.t_exists) + 1, self.track_marks)
        if narrow and not self.info.isHidden():          # volta sozinha quando a janela alargar; o F9 abre antes
            self.show_info(False, auto=True)
            self.info_auto_hidden = True
        elif not narrow and self.info_auto_hidden:
            self.show_info(True)
        self._save_height()

    def _save_height(self):
        """Janela pequena: enquanto há um aviso, a linha dos botões de marcar dá o lugar a ele (menos se o painel da verificação
        está nela); enquanto há uma tarefa, a contagem de vídeos dá o lugar à descrição dela."""
        narrow, short = self.layout_mode or (False, False)
        self.top_marks.setVisible(not (short and not self.message.isHidden() and self.fix_bar.isHidden()))
        self.counts.setVisible(not (narrow and not self.doing.isHidden()))

    def _name_tracks(self, ep: Episode):
        self._tracks_title(tr("Faixas de {0}", ep.pair.key.label() if ep.pair.key else ep.pair.video.stem))

    def _tracks_title(self, text: str):
        """Janela baixa: sem o título “Faixas de …” (o nome do arquivo já aparece logo abaixo)."""
        self.tracks_title_text = text
        self.tracks_box.setTitle("" if self.layout_mode and self.layout_mode[1] else text)

    def _place_output(self, summary: bool):
        if summary:
            self.output_form.layout().addRow(self.after_box)
            self.output_box.hide()
            self.out_summary.show()
            self._refresh_out_summary()
        else:
            self.run_row.insertWidget(0, self.after_box)
            if self.output_form.parent() is not self.output_box:
                self.output_box.layout().addWidget(self.output_form)
                self.output_form.show()
            if self.output_dialog is not None:
                self.output_dialog.hide()
            self.output_box.show()
            self.out_summary.hide()

    def open_output_dialog(self):
        """Janela pequena: as opções de saída numa janela à parte (as mesmas, valem para esta aba)."""
        if self.output_dialog is None:
            d = QDialog(self)
            d.setWindowTitle(tr("Saída desta aba"))
            QVBoxLayout(d)
            bb = QDialogButtonBox(QDialogButtonBox.Close)
            bb.rejected.connect(d.close)
            d.layout().addWidget(bb)
            d.finished.connect(lambda _r: self._refresh_out_summary())
            self.output_dialog = d
        self.output_dialog.layout().insertWidget(0, self.output_form)
        self.output_form.show()
        self.output_dialog.show()
        self.output_dialog.raise_()
        self.output_dialog.activateWindow()

    def _refresh_out_summary(self):
        if self.out_summary.isHidden():
            return
        parts = [self.out_mode.currentText()]
        if not self.shelf.isHidden() and self.shelf.count():
            parts.append(tr("biblioteca: {0}", self.shelf.currentText()))
        out = self.out_dir.text().strip()
        if out and not self.out_dir_row.isHidden():
            parts.append(Path(out).name or out)
        parts += [self.name_mode.currentText(), self.container.currentText().split(" (")[0]]
        if self.compress.currentData():
            parts.append(tr("comprimir: ") + self.compress.currentText() + (f" ({self.size_short})" if self.size_short else ""))
        if self.replace.isChecked():
            parts.append(tr("original vai para a lixeira"))
        self.out_summary_text.setText(tr("<b>Saída:</b> ") + " · ".join(html.escape(p) for p in parts if p))

    def show_info(self, on: bool, auto: bool = False):
        if not auto:
            self.info_auto_hidden = False      # a pessoa decidiu: a janela não reabre sozinha
        self.info.setVisible(on)
        name = tr("Ocultar informações") if on else tr("Mostrar informações")
        keys = config.shortcut(self.settings, "informacoes")
        self.info_button.setToolTip(tr("{0}: coluna com pôster e sinopse", name) + (f" ({keys})" if keys else ""))
        self.info_button.setAccessibleName(name)
        self.info_button.setIcon(QIcon.fromTheme("sidebar-collapse-right" if on else "sidebar-expand-right",
                                                 QIcon.fromTheme("documentinfo")))

    def _in_focus(self, kind: str) -> list[Track]:
        return [t for ep in self._selected_episodes() for t in ep.tracks or [] if t.kind == kind]

    def _refresh_marks(self):
        videos = [ep for ep in self.episodes if not ep.error]
        on = any(ep.checked for ep in videos)
        self._refresh_go()
        self.mark_videos.setText(tr("Desmarcar todos os arquivos") if on else tr("Marcar todos os arquivos"))
        self.mark_videos.setEnabled(bool(videos) and not self.busy_muxing())
        self.check_btn.setEnabled(any(ep.info and not ep.done_output for ep in videos) and not self.busy())
        many = len(self._selected_episodes())
        for button, kind, name in ((self.mark_subs, "subtitle", tr("todas as legendas")),
                                   (self.mark_audios, "audio", tr("todos os áudios"))):
            tracks = self._in_focus(kind)
            button.setText((tr("Desmarcar ") if not tracks or any(t.keep for t in tracks) else tr("Marcar ")) + name
                           + (f" ({many})" if many > 1 else ""))
            button.setEnabled(bool(tracks) and not self.busy_muxing())
        self._refresh_counts()

    def _toggle_videos(self):
        videos = [ep for ep in self.episodes if not ep.error]
        on = not any(ep.checked for ep in videos)
        for ep in videos:
            self._mark(ep, on)
        self._refresh_marks()

    def _toggle_kind(self, kind: str):
        """Marca/desmarca todas as legendas (ou todos os áudios) dos vídeos selecionados."""
        on = not any(t.keep for t in self._in_focus(kind))
        for ep in self._selected_episodes():
            tracks = [t for t in ep.tracks or [] if t.kind == kind]
            for t in tracks:
                t.keep = on
                if not on:
                    t.was_default, t.default = t.default, False
            if on and tracks and not any(t.default for t in tracks):
                # marcou de volta: a padrão é a que era antes; sem nenhuma, a em português
                main = next((t for t in tracks if t.was_default), None) or next(
                    (t for t in tracks if is_main(t.language) and not t.forced), None)
                if main is not None:
                    main.default = True
            if tracks:
                self._mark(ep)
        self._rebuild_tracks()
        self._refresh_marks()
        if kind == "audio" and not on:
            self.hint.setText(NO_AUDIO)
        elif kind == "audio":
            self.hint.setText("")

    def _episode_table(self):
        self.table = QTableWidget(0, len(EP_HEADERS))
        self.table.setItemDelegateForColumn(COL_EP, tema.CheckGap(self.table))
        self.table.setHorizontalHeaderLabels(EP_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.setToolTip(tr("Clique num vídeo para ver e mudar as faixas dele · Ctrl/Shift: vários · "
                              "botão direito: mais opções · clique no cabeçalho para ordenar"))
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(True)
        h.setSortIndicator(COL_EP, Qt.AscendingOrder)
        h.sectionClicked.connect(self._header_clicked)
        for c, width in ((COL_EP, 108), (COL_VIDEO, 380), (COL_FORMAT, 200), (COL_AUDIO, 110), (COL_SUBS, 190)):
            self.table.setColumnWidth(c, width)
        self.table.currentCellChanged.connect(lambda row, *_: self._select(row))
        self.table.itemSelectionChanged.connect(self._refresh_apply_label)
        self.table.itemChanged.connect(self._item_changed)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._episode_menu)
        self.empty = EmptyState(self.table, self.open_folder, self.open_files)
        return self.table

    def _tracks_box(self):
        self.tracks_box = Card(tr("Faixas"))
        v = QVBoxLayout(self.tracks_box)
        self.tracks = QTableWidget(0, len(TRACK_HEADERS))
        self.tracks.setFrameShape(QFrame.NoFrame)              # o cartão já é a moldura
        self.tracks.setHorizontalHeaderLabels(TRACK_HEADERS)
        self.tracks.verticalHeader().hide()
        self.tracks.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tracks.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tracks.setEditTriggers(QAbstractItemView.NoEditTriggers)
        th = self.tracks.horizontalHeader()
        for c in range(len(TRACK_HEADERS)):
            th.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.fit_timer = QTimer(self.tracks, singleShot=True, interval=0)     # some junto com a tabela
        self.fit_timer.timeout.connect(self._fit_title)
        th.setSectionResizeMode(T_TITLE, QHeaderView.Fixed)      # ocupa o que sobra: _fit_title
        self.tracks.viewport().installEventFilter(self)
        th.setMinimumSectionSize(40)
        self.tracks.setTextElideMode(Qt.ElideMiddle)
        self.tracks.horizontalHeaderItem(T_KEEP).setToolTip(tr("Marcada = a faixa fica no vídeo novo"))
        self.tracks.horizontalHeaderItem(T_SYNC).setToolTip(
            tr("Ajuste de tempo da legenda em segundos: + atrasa (aparece depois), − adianta.\n"
            "“Auto” compara com o áudio (ou com outra legenda do vídeo) e acerta sozinho."))
        self.tracks.horizontalHeaderItem(T_PREVIEW).setToolTip(tr("Ouvir 20 s do áudio / ver as primeiras falas"))
        self.tracks.currentCellChanged.connect(lambda *_: self._update_buttons())
        self.tracks.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tracks.customContextMenuRequested.connect(self._track_menu)
        self.tracks.verticalHeader().setDefaultSectionSize(34)
        self.tracks.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)

        self.t_dir = QLineEdit()
        self.t_dir.setToolTip(tr("Pasta onde o vídeo novo será salvo (pode editar; vale só para este vídeo)"))
        self.t_name = QLineEdit()
        self.t_name.setToolTip(tr("Nome do arquivo novo, sem a extensão (pode editar; vale só para este vídeo)"))
        self.t_ext = QLabel(".mkv")
        self.t_reset = QToolButton()
        self.t_reset.setIcon(QIcon.fromTheme("edit-undo"))
        self.t_reset.setAutoRaise(True)
        self.t_reset.setToolTip(tr("Voltar ao nome e pasta automáticos"))
        self.t_reset.clicked.connect(self._reset_target)
        self.t_dir.textEdited.connect(lambda text: self._typing_target("custom_dir", text))
        self.t_name.textEdited.connect(lambda text: self._typing_target("custom_name", text))
        self.t_dir.editingFinished.connect(lambda: self._edit_target("custom_dir", self.t_dir))
        self.t_name.editingFinished.connect(lambda: self._edit_target("custom_name", self.t_name))
        self.t_source = Elided()
        rename = QHBoxLayout()                 # nome de hoje ➜ nome que vai sair
        rename.addWidget(self.t_source, 1)
        rename.addWidget(green_arrow())
        rename.addWidget(self.t_name, 1)
        rename.addWidget(self.t_ext)
        rename.addWidget(self.t_reset)
        where = QHBoxLayout()
        where.addWidget(QLabel(tr("Pasta de saída:")))
        where.addWidget(self.t_dir, 1)
        self.t_exists = Note()
        tema.style(self.t_exists, lambda: f"color: {tema.css('neutral')};")
        self.mark_subs = SlimButton(QIcon.fromTheme("media-view-subtitles-symbolic", QIcon.fromTheme("add-subtitle")),
                                     tr("Desmarcar todas as legendas"))
        self.mark_subs.setToolTip(tr("Marca ou desmarca todas as legendas do vídeo selecionado\n"
                                  "(ou dos vídeos selecionados com Ctrl/Shift). Os áudios não mudam."))
        self.mark_subs.clicked.connect(lambda: self._toggle_kind("subtitle"))
        self.track_marks = QWidget()          # pode ir para o fim da linha da pasta (janela baixa)
        marks = QHBoxLayout(self.track_marks)
        marks.setContentsMargins(0, 0, 0, 0)
        self.mark_audios = SlimButton(QIcon.fromTheme("audio-volume-high"), tr("Desmarcar todos os áudios"))
        self.mark_audios.setToolTip(tr("Marca ou desmarca todos os áudios do vídeo selecionado\n"
                                    "(ou dos vídeos selecionados com Ctrl/Shift). As legendas não mudam.\n"
                                    "Para ficar com um só: desmarque todos e marque o que quer."))
        self.mark_audios.clicked.connect(lambda: self._toggle_kind("audio"))
        marks.addWidget(self.mark_subs)
        marks.addWidget(self.mark_audios)
        marks.addStretch()
        v.addLayout(rename)
        v.addLayout(where)
        v.addWidget(self.t_exists)
        v.addWidget(self.track_marks)
        self.tracks_v, self.where_row = v, where
        v.addWidget(self.tracks)

        row = QHBoxLayout()
        self.add_sub = SlimButton(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")), tr("Adicionar legenda…"))
        self.add_sub.setToolTip(tr("Escolher um arquivo de legenda para este vídeo"))
        self.add_sub.clicked.connect(self.add_subtitle_dialog)
        self.add_other = SlimButton(QIcon.fromTheme("video-x-generic", QIcon.fromTheme("list-add")), tr("Adicionar vídeo ou áudio…"))
        self.add_other.setToolTip(tr("Juntar outra versão deste vídeo (ou um arquivo de áudio): a imagem, os áudios e as legendas dela entram\n"
                                  "nas faixas, já em sincronia, e você escolhe o que fica. Também dá para arrastar os arquivos,\n"
                                  "ou a pasta deles, até aqui. Escolha a temporada toda de uma vez: casa pelo episódio."))
        self.add_other.clicked.connect(self.add_from_video)
        self.add_other.setMinimumWidth(40)      # não alarga a janela: abaixo de ROOMY mostra só o ícone
        self.del_sub = QPushButton(QIcon.fromTheme("list-remove"), tr("Tirar"))
        self.del_sub.setToolTip(tr("Tira da lista a faixa de arquivo ou o vídeo adicionado (o arquivo não é apagado).\n"
                                "Para tirar uma faixa que já está no vídeo, desmarque “Manter”."))
        self.del_sub.clicked.connect(self.remove_subtitle)
        self.keep_btn = SlimButton(QIcon.fromTheme("languages", QIcon.fromTheme("preferences-desktop-locale")),
                                    tr("Manter idiomas…"))
        self.keep_btn.setToolTip(tr("Ficar só com as faixas dos idiomas escolhidos, neste vídeo ou em todos"))
        self.keep_btn.clicked.connect(self.keep_languages_dialog)
        self.up = QPushButton(QIcon.fromTheme("go-up"), "")
        self.up.setToolTip(tr("Subir a faixa (ordem no arquivo final e no player)"))
        self.up.clicked.connect(lambda: self.move_track(-1))
        self.down = QPushButton(QIcon.fromTheme("go-down"), "")
        self.down.setToolTip(tr("Descer a faixa"))
        self.down.clicked.connect(lambda: self.move_track(1))
        self.apply_all = QPushButton(QIcon.fromTheme("edit-copy"), tr("Aplicar a todos os vídeos"))
        self.apply_all.setToolTip(tr("Copia estas escolhas (manter, idioma, nome, padrão, forçada, ordem, sincronia)\n"
                                  "para os outros vídeos DESTA ABA, ou só para os selecionados na lista.\n"
                                  "Faixas do vídeo casam pelo idioma e forçada/SDH; legendas de arquivo pelo idioma.\n"
                                  "Outras abas não são afetadas."))
        self.apply_all.clicked.connect(self.apply_to_all)
        marks.insertWidget(2, self.keep_btn)
        for w in (self.add_sub, self.add_other, self.del_sub, self.up, self.down):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.apply_all)
        v.addLayout(row)
        self.tracks.setMinimumHeight(110)
        self.tracks.setToolTip(tr("Botão direito numa faixa: mais opções (traduzir, sincronizar, transcrever…)"))
        self.tracks.horizontalHeaderItem(T_DEFAULT).setToolTip(tr("Liga a faixa sozinha nos players (Jellyfin, Plex, VLC…)"))
        self.tracks.horizontalHeaderItem(T_FORCED).setToolTip(tr("Legenda só de placas e falas em outra língua"))
        return self.tracks_box

    def _fit_title(self):
        """O nome da faixa ocupa o que sobra, mas nunca fica menor que o próprio cabeçalho (aí a tabela rola)."""
        th = self.tracks.horizontalHeader()
        combos = [c for c in (self.tracks.cellWidget(r, T_LANG) for r in range(self.tracks.rowCount())) if isinstance(c, QComboBox)]
        if combos and combos[0].minimumContentsLength() != self._lang_chars():      # a janela mudou de tamanho
            for c in combos:
                c.setMinimumContentsLength(self._lang_chars())
            self.tracks.resizeColumnToContents(T_LANG)
        others = sum(th.sectionSize(c) for c in range(th.count()) if c != T_TITLE)
        need = th.sectionSizeHint(T_TITLE) + 8
        th.resizeSection(T_TITLE, max(need, self.tracks.viewport().width() - others))

    def _lang_chars(self) -> int:
        return 19 if self.tracks.viewport().width() > 1000 else 10     # “Português Brasileiro” inteiro, se couber

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and obj is self.tracks.viewport():
            self.fit_timer.start()
            self.split_timer.start()
        return super().eventFilter(obj, event)

    @staticmethod
    def _fill_choices(combo: QComboBox, key: str):
        """Nomes curtos, que cabem na coluna; o completo aparece ao passar o mouse na opção."""
        for i, (text, data, full) in enumerate(config.short_choices(key)):
            combo.addItem(text, data)
            if full != text:
                combo.setItemData(i, full, Qt.ToolTipRole)

    def _remember_split(self):
        """A divisão escolhida (a lembrada ou a arrastada); os ajustes automáticos partem dela e não são gravados."""
        sizes = self.splitters["lista"].sizes()
        self.split_state = self.splitters["lista"].saveState()
        if sum(sizes):
            self.split_share = sizes[0] / sum(sizes)

    def _split_moved(self, *_):
        self.split_by_hand = True              # arrastou: nesta aba fica onde a pessoa deixou
        self._remember_split()

    @staticmethod
    def _table_need(table: QTableWidget, rows: int) -> int:
        """Altura para mostrar tantas linhas sem rolar."""
        bar = table.horizontalScrollBar()
        height = max((table.rowHeight(r) for r in range(min(table.rowCount(), 50))), default=table.verticalHeader().defaultSectionSize())
        return (table.horizontalHeader().height() + rows * height + 2 * table.frameWidth()
                + (bar.sizeHint().height() if bar.maximum() > 0 else 0))

    def _fit_split(self):
        """Faixas cortadas com lugar vazio na lista de vídeos? O vazio vai para as faixas. Com a lista cheia, as duas dividem.
        Conta o vídeo com mais faixas da aba, para a divisão não pular a cada vídeo escolhido."""
        split = self.splitters["lista"]
        top, low = split.sizes()
        total = top + low
        if self.split_by_hand or not self.isVisible() or not total:
            return
        want = total - round(total * self.split_share)
        form = self.output_form
        if form.isVisible() and form.parent() is self.output_box:        # o que a saída já ganhou da lista (_fit_form) continua dela
            tree = self.tree
            extra = tree.sizeHint().height() + form.layout().verticalSpacing() if tree.text() and tree.isHidden() else 0
            least = max(split.widget(0).minimumSizeHint().height(), 150)
            want = max(want, min(low + form.need() + extra - form.height(), total - least))
        rows = max((len(e.pictures) + len(e.tracks) + bool(e.marks) for e in self.episodes if e.tracks is not None), default=0)
        if rows:
            count = max(self.table.rowCount(), 1)
            # todas as faixas, se todos os vídeos continuam à vista; ao menos três, se ficam três vídeos
            for show, keep in ((rows, count), (min(rows, 3), min(count, 3))):
                videos = max(top - self.table.height() + self._table_need(self.table, keep), split.widget(0).minimumSizeHint().height())
                want = max(want, min(low + self._table_need(self.tracks, show) - self.tracks.height(), total - videos))
        if abs(want - low) > 2:
            split.setSizes([total - want, want])

    def _form_changed(self, grew: bool):
        self.form_grew = self.form_grew or grew
        self.form_timer.start()

    def _fit_form(self):
        """A saída precisa de mais altura do que tem? A lista de vídeos cede; se não der, o exemplo das pastas some inteiro."""
        form, tree, grew = self.output_form, self.tree, self.form_grew
        self.form_grew = False
        if not form.isVisible():
            return
        extra = tree.sizeHint().height() + form.layout().verticalSpacing() if tree.text() and tree.isHidden() else 0
        lack = form.need() + extra - form.height()
        if form.parent() is not self.output_box:       # na janela “Alterar…” há lugar
            lack = 0
        elif lack > 0 and grew:
            top, low = self.splitters["lista"].sizes()
            give = min(lack, top - max(self.splitters["lista"].widget(0).minimumSizeHint().height(), 150))
            if give > 0:
                self.splitters["lista"].setSizes([top - give, low + give])
                lack -= give
        tree.room = lack <= 0
        tree.setVisible(bool(tree.text()) and tree.room)

    def _output_form(self):
        box = FormBox()
        f = QFormLayout(box)
        f.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        f.setVerticalSpacing(4)
        f.setContentsMargins(6, 0, 6, 4)

        def section(text):
            label = QLabel(text)
            tema.style(label, "font-weight: bold; padding-top: 4px;")
            f.addRow(label)
        section(tr("Onde salvar"))
        self.out_mode = TabChoice(tr("Personalizada neste vídeo"))
        self.out_mode.overridden.connect(lambda: self._forget_edit("custom_dir"))
        self._fill_choices(self.out_mode, "out_mode")
        layout = (tr("Séries: Série (Ano)/Season 03/Série S03E05 · Filmes: Filme (Ano)/Filme (Ano).\n"
                  "Os originais ficam onde estão."))
        self.out_mode.setItemData(3, tr("Cria a pasta da série ou do filme já pronta para o programa de mídia, dentro da pasta onde "
                                     "o vídeo está;\ndepois é só copiar para a biblioteca.\n") + layout, Qt.ToolTipRole)
        self.out_mode.setItemData(4, tr("Escolha a pasta da biblioteca (ex.: Séries ou Filmes no disco do Jellyfin).\n")
                                     + layout, Qt.ToolTipRole)
        self.out_mode.currentIndexChanged.connect(self._refresh_output_rows)
        f.addRow(tr("Salvar:"), self.out_mode)
        self.sub_tpl = QLineEdit(tr("{pasta}-apposoflix"))
        self.sub_tpl.setToolTip(tr("Nome da pasta nova. {pasta} = pasta do vídeo · {name} = nome do vídeo "
                                "(uma pasta por vídeo) · {serie}"))
        self.sub_tpl_label = QLabel(tr("Pasta nova:"))
        f.addRow(self.sub_tpl_label, self.sub_tpl)
        out_row = QHBoxLayout()
        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText(tr("escolha a pasta"))
        self.out_dir.setToolTip(tr("“Em outra pasta”: as subpastas (temporadas, filmes) são recriadas lá dentro.\n"
                                "Biblioteca: as pastas são criadas no padrão do programa de mídia."))
        pick = QPushButton(QIcon.fromTheme("folder"), "")
        pick.setToolTip(tr("Escolher pasta de saída"))
        pick.clicked.connect(self._pick_out)
        out_row.addWidget(self.out_dir)
        out_row.addWidget(pick)
        self.out_dir_label = QLabel(tr("Pasta:"))
        self.out_dir_row = QWidget()
        self.out_dir_row.setLayout(out_row)
        out_row.setContentsMargins(0, 0, 0, 0)
        self.shelf = QComboBox()            # "" = automática · pasta · None = outra, escolhida na linha de baixo
        self.shelf.setToolTip(tr("Automática: a biblioteca onde a obra já está; se é nova, a do tipo dela.\n"
                              "As bibliotecas ficam em Configurações → Pastas."))
        self.shelf.activated.connect(self._shelf_picked)
        self.shelf_label = QLabel(tr("Biblioteca:"))
        f.addRow(self.shelf_label, self.shelf)
        self.shelf_note = Note()               # escolheu Séries, mas o vídeo é filme: diz para onde ele vai
        self.shelf_note.setWordWrap(True)
        tema.style(self.shelf_note, lambda: f"color: {tema.css('neutral')};")
        self.shelf_note.setText("")
        f.addRow(self.shelf_note)
        f.addRow(self.out_dir_label, self.out_dir_row)
        self.name_mode = TabChoice(tr("Personalizado neste vídeo"))
        self.name_mode.overridden.connect(lambda: self._forget_edit("custom_name"))
        self._fill_choices(self.name_mode, "name_mode")
        self.name_mode.setToolTip(tr("Padrão de biblioteca: série “Nome S01E05”, filme “Nome (Ano)”. Nome e ano vêm do TMDB\n"
                                  "(com a chave em Configurações) ou das pastas e arquivos."))
        self.name_mode.currentIndexChanged.connect(self._refresh_output_rows)
        f.addRow(tr("Nome do arquivo:"), self.name_mode)
        self.name_tpl = QLineEdit("{name}")
        self.name_tpl.setToolTip(tr("{name} = nome original · {serie} = série · {ep} = S01E05 · {pasta} = pasta do vídeo"))
        self.name_tpl_label = QLabel(tr("Modelo:"))
        f.addRow(self.name_tpl_label, self.name_tpl)
        self.tree = FolderPreview()
        f.addRow(self.tree)

        section(tr("Arquivo de vídeo"))
        self.container = QComboBox()
        self._fill_choices(self.container, "container")
        self.container.currentIndexChanged.connect(self._refresh_warnings)
        f.addRow(tr("Formato:"), self.container)
        self.compress = QComboBox()
        self._fill_choices(self.compress, "compress")
        self.compress.setToolTip(tr("O áudio nunca é recomprimido. Sem compressão é instantâneo;\n"
                                 "AV1 demora, mas o vídeo fica bem menor: o app mede uns trechos e diz quanto."))
        f.addRow(tr("Comprimir vídeo:"), self.compress)
        self.encoder = QComboBox()
        self.encoder.addItem(tr("Processador"), "libsvtav1")
        self.encoder.setItemData(0, tr("Arquivo menor, mas lento"), Qt.ToolTipRole)
        if Path("/dev/dri/renderD128").exists():
            self.encoder.addItem(tr("Placa de vídeo"), "av1_vaapi")
            self.encoder.setItemData(1, tr("Cerca de 10 vezes mais rápido, com arquivo maior"), Qt.ToolTipRole)
        f.addRow(tr("Comprimir com:"), self.encoder)
        self.compress.currentIndexChanged.connect(
            lambda: f.setRowVisible(self.encoder, self.compress.currentData() is not None))
        f.setRowVisible(self.encoder, False)          # só interessa a quem comprime
        self.size_note = Note()
        self.size_note.setWordWrap(True)
        f.addRow(self.size_note)
        self.dolby_note = Note()
        self.dolby_note.setWordWrap(True)
        tema.style(self.dolby_note, lambda: f"color: {tema.css('neutral')};")
        self.dolby_note.linkActivated.connect(self._use_processor)
        f.addRow(self.dolby_note)
        for combo in (self.compress, self.encoder):
            combo.currentIndexChanged.connect(lambda _i: self._refresh_size())
        self.title_mode = QComboBox()
        self._fill_choices(self.title_mode, "title_mode")
        self.title_mode.setToolTip(tr("Título gravado dentro do vídeo (players mostram; releases costumam trazer\n"
                                   "lixo como “[Grupo] Série - Episode 003”). Também limpa o título da faixa de vídeo."))
        f.addRow(tr("Título interno:"), self.title_mode)

        self.warn = Note()
        self.warn.setWordWrap(True)
        tema.style(self.warn, lambda: f"color: {tema.css('neutral')};")
        f.addRow(self.warn)
        for combo in box.findChildren(QComboBox):          # coluna estreita: o texto encurta em vez de sair da tela
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
            combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for w in (self.container, self.out_mode, self.name_mode):
            w.currentIndexChanged.connect(lambda _i: self._show_target())
        for w in (self.out_dir, self.name_tpl, self.sub_tpl):
            w.textChanged.connect(lambda _t: self._show_target())
        return box

    def _refresh_output_rows(self):
        mode = self.out_mode.currentData()
        for w in (self.sub_tpl_label, self.sub_tpl):
            w.setVisible(mode == "subfolder")
        if mode in LIBRARY_MODES and self.name_mode.currentData() == "{name}":
            self.name_mode.set_tab(1)          # biblioteca do Jellyfin pede o nome do Jellyfin
        custom = self.name_mode.currentData() is None
        for w in (self.name_tpl_label, self.name_tpl):
            w.setVisible(custom)
        if not custom:
            self.name_tpl.setText(self.name_mode.currentData())
        if self.dir_mode in self.mode_dirs:
            self.mode_dirs[self.dir_mode] = self.out_dir.text()
        if mode != self.dir_mode:
            self.dir_mode = mode
            self.out_dir.setText(self.mode_dirs.get(mode, ""))
        shelves = libraries(self.settings) if mode == "library" else []
        if mode == "library" and not shelves and self.isVisible() and not self.out_dir.text():
            shelves = self._offer_libraries()
        ready = bool(shelves)
        self._fill_shelves(shelves)
        for w in (self.shelf_label, self.shelf):
            w.setVisible(ready)
        for w in (self.out_dir_label, self.out_dir_row):
            w.setVisible(mode == "custom" or (mode == "library" and self.shelf.currentData() is None))
        if mode in ("custom", "library") and not self.out_dir.text() and not ready and self.isVisible():
            self._pick_out()
        self._show_target()

    def _offer_libraries(self) -> list:
        """Primeira vez salvando na biblioteca, sem nenhuma cadastrada: procura sozinho (discos montados, Vídeos, pastas
        com nome de servidor de mídia) e oferece o que achou. Cada pasta achada é oferecida uma vez só."""
        from .shelves import TYPES, suggest
        found = suggest()
        offered = set(str(self.settings.value("janela/bibliotecas_oferecidas", "") or "").split("\n")) - {""}
        if len(found) < 2 or {str(x.folder) for x in found} <= offered:
            return []
        self.settings.setValue("janela/bibliotecas_oferecidas", "\n".join(sorted(offered | {str(x.folder) for x in found})))
        kinds = dict(TYPES)
        listed = "\n".join(f"• {x.name} → {kinds.get(x.kind, x.kind)}" for x in found)
        box = QMessageBox(QMessageBox.Question, APP, tr("Achei estas bibliotecas em “{0}”:\n\n{1}\n\nCada vídeo vai para a biblioteca onde a obra "
                                                        "já está; se é nova, para a do tipo dela (série, filme, anime…). Dá para mudar o tipo "
                                                        "de cada uma, tirar ou pôr outras em Configurações → Pastas.",
                                                        found[0].folder.parent, listed), parent=self)
        use = box.addButton(tr("Usar estas"), QMessageBox.AcceptRole)
        change = box.addButton(tr("Mudar…"), QMessageBox.ActionRole)
        box.addButton(tr("Escolher uma pasta só"), QMessageBox.RejectRole)
        box.setDefaultButton(use)
        box.exec()
        if box.clickedButton() in (use, change):
            config.save_libraries(self.settings, found)
            if box.clickedButton() is change:
                QTimer.singleShot(0, lambda: self.settings_wanted.emit("pastas"))
            return libraries(self.settings)
        return []

    def _fill_shelves(self, shelves):
        now = self.out_dir.text().strip()
        self.shelf.clear()
        if shelves:
            self.shelf.addItem(tr("Automática"), "")
            for s in shelves:
                self.shelf.addItem(s.name, str(s.folder))
        self.shelf.addItem(tr("Outra pasta…"), None)
        at = next((i for i in range(self.shelf.count()) if self.shelf.itemData(i) == now), -1)
        self.shelf.setCurrentIndex(at if at >= 0 else self.shelf.count() - 1)

    def _shelf_picked(self, _index: int):
        picked = self.shelf.currentData()
        if picked is None:
            self._pick_out()
        else:
            self.out_dir.setText(picked)
        self._refresh_output_rows()            # desistiu de escolher outra pasta: volta ao que era

    def _tidy_root(self, ep: Episode, output: Path, opt: Options) -> Path | None:
        """Até onde a pasta antiga do vídeo pode ser limpa depois que ele muda de pasta (só trocando o original).
        Só quando a pasta é claramente desta obra (nome parecido): nunca a pasta de downloads ou a da biblioteca."""
        from .tmdb import looks_like
        src = ep.pair.video.parent
        if not opt.replace_original or opt.output_mode not in ("library", "library_here") or output.parent == src \
                or output.is_relative_to(src):
            return None
        folder = src.parent if is_season_dir(src.name) else src
        ident = ep.ident or identify(ep.pair.video, ep.pair.key)
        names = [ident.title] + ([ep.work.title, ep.work.original_title] if ep.work else [])
        work_like = type("W", (), {"title": clean_release_name(folder.name), "original_title": ""})()
        if kind_by_name(folder.name) or not any(n and looks_like(work_like, n) for n in names):
            return None
        return folder.parent

    def _library_root(self, ep: Episode, ident: Identity) -> Path | None:
        """Verificar: a biblioteca em que o vídeo já está, a não ser que ela seja do outro tipo (filme que estava como série)."""
        shelves = libraries(self.settings)
        fixed = self.fix_roots.get(ep.pair.video)
        if fixed is not None:
            kind = next((s.kind for s in shelves if s.folder == fixed), "")
            if kind and not fits(kind, ident):
                fixed = None
        root = fixed or route(shelves, ident, ep.work)
        return refine(root, ident, ep.work) if root else None

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(self, tr("Pasta de saída"), self.out_dir.text() or str(Path.home()))
        if d:
            self.out_dir.setText(d)

    def _refresh_warnings(self):
        self.warn.setText(tr("MP4: legendas ASS perdem cores e posições; legendas de imagem e fontes anexadas "
                          "ficam de fora. O app avisa por vídeo antes de começar.")
                          if self.container.currentData() == "mp4" else "")

    # ---------------------------------------------------------------- tamanho comprimido (estimate.py)

    def _size_targets(self) -> list[Episode]:
        """Os vídeos da conta: os marcados; sem nenhum, o que está aberto nas faixas."""
        marked = [ep for ep in self.episodes if ep.checked and ep.info]
        return marked or ([self.current] if self.current in self.episodes and self.current.info and not self.current.done_output else [])

    def expected_size(self, ep, opt) -> tuple[float, float] | None:
        """(bytes do arquivo novo, margem), pelos trechos já medidos."""
        got = self.size_book.size(ep.info, opt, [e.info for e in self.episodes if e.info])
        return (got.video + estimate.tracks_size(ep.info, ep.tracks or []), got.error) if got else None

    def expected_time(self, eps, opt) -> float | None:
        """Segundos para comprimir estes vídeos neste PC; None enquanto algum não tem trecho medido."""
        infos = [e.info for e in self.episodes if e.info]
        times = [self.size_book.time(ep.info, opt, infos) for ep in eps]
        return sum(times) * config.encode_pace(self.settings, opt.av1_encoder) if times and all(times) else None

    def _use_processor(self, _href=""):
        self.encoder.setCurrentIndex(self.encoder.findData("libsvtav1"))

    def _refresh_dolby(self, opt, eps):
        """O que acontece com o Dolby Vision; se só o processador guarda, oferece trocar."""
        have = [ep.info.videos[0] for ep in eps if ep.info.videos and ep.info.videos[0].dolby and not ep.info.videos[0].dolby_only]
        text = ""
        if opt.video == "av1" and have:
            lost = [v for v in have if not keeps_dolby(v, opt)]
            if not lost:
                text = tr("O Dolby Vision fica. O HDR10+, se houver, se perde.")
            else:
                text = tr("O Dolby Vision se perde; o HDR comum fica.")
                if any(can_keep_dolby(v) for v in lost):
                    text += tr(" <a href='cpu'>Usar o processador</a> mantém (bem mais lento).")
        self.dolby_note.setText(text)
        self.dolby_note.setToolTip(tr("Pelo processador demora várias vezes mais: horas, num filme 4K.") if "href" in text else "")

    def _refresh_size(self):
        """Reescreve a estimativa e, se faltam trechos, mede daqui a pouco."""
        opt, eps = self.options(), self._size_targets()
        self._refresh_dolby(opt, eps)
        self.size_short = ""
        if opt.video != "av1" or not eps:
            self.size_timer.stop()
            if self.sizing.running() and not self.sizing.worker.pace:
                self.sizing.worker.stop = True
            self.size_note.setText("")
            self._refresh_out_summary()
            return
        kind = (opt.av1_encoder, opt.av1_preset)
        if self.size_trouble and self.size_trouble[0] != kind:
            self.size_trouble = None
        w = self.sizing.worker
        if self.sizing.running() and not w.pace and (w.opt.av1_encoder, w.opt.av1_preset) != kind:
            w.stop = True
        fit = [ep for ep in eps if estimate.possible(ep.info, opt)]
        missing = self.size_book.missing([ep.info for ep in fit], opt)
        if not missing and self.sizing.running() and not w.pace and (w.opt.av1_encoder, w.opt.av1_preset) == kind:
            w.stop = True                      # a margem já é pequena, ou já demorou o bastante
        known = [(ep, self.expected_size(ep, opt)) for ep in fit]
        known = [(ep, x) for ep, x in known if x]
        tip = (tr("O app comprime trechos curtos, espalhados pelo vídeo, com as opções escolhidas, e soma os áudios que vão ficar.\n"
               "Nada é gravado no disco."))
        tone = "muted"
        if fit and len(known) == len(fit):
            new, old = sum(x[0] for _, x in known), sum(ep.info.size for ep, _ in known)
            error = sum(x[0] * x[1] for _, x in known) / new
            self.size_short = f"~{gb(int(new))}"
            many_eps = len(known) > 1
            text = tr("Tamanho: <b>{0}</b>", self.size_short) + (tr(" nos {0} vídeos (eram {1})", len(known), gb(old)) if many_eps else tr(" (era {0})", gb(old)))
            if error > 0.12:
                text += tr(", margem de {0}%", round(error * 100))
            long = self.expected_time(fit, opt)
            if long and long >= 60:
                text += tr(" · leva cerca de {0}", about(long))
                tip = tr("O tempo é com o computador livre como durante a medida: jogo ou outro programa pesado aberto deixa mais lento.\n") + tip
            if new > old * 0.9:
                tone, text = "neutral", text + tr(". Quase não economiza: melhor não comprimir.")
            tip = tr("Pode variar uns {0}% para mais ou para menos.\n", max(5, round(error * 100))) + tip
            if missing and not self.size_trouble:
                text += tr(" · refinando…") if not sizing_waits() else ""
        elif fit and sizing_waits():
            text = tr("Tamanho: meço quando a tarefa em andamento terminar.")
        elif fit:
            done = self.size_book.count([ep.info for ep in fit], opt)
            text = tr("Tamanho: medindo uns trechos…") + (tr(" ({0} de {1})", done, estimate.SHOW_AT) if done and len(fit) == 1 else "")
        else:
            text = tr("Tamanho: não dá para estimar neste vídeo.")
        if self.size_trouble and missing:
            text = (text + "<br>" if known else "") + html.escape(self.size_trouble[1])
        tema.style(self.size_note, lambda: f"color: {tema.css(tone)};")
        self.size_note.setText(text)
        self.size_note.setToolTip(tip)
        self._refresh_out_summary()
        if missing and not self.size_trouble and not self.sizing.running() and not self.busy_muxing():
            self.size_timer.start()

    def _measure_size(self):
        opt = self.options()
        if opt.video != "av1" or self.sizing.running() or self.busy_muxing():
            return
        if any(ep.info is None and not ep.error for ep in self.episodes):
            self.size_timer.start()            # ainda lendo a pasta
            return
        if short_tasks():
            self.size_timer.start()            # o app ainda confere os vídeos: atrapalharia, e pareceria "computador ocupado"
            return
        if sizing_waits():
            self._refresh_size()               # diz que espera, e tenta de novo daqui a pouco
            return
        jobs = self.size_book.missing([ep.info for ep in self._size_targets()], opt)
        if jobs:
            self._spawn(SizeWorker(jobs, opt), self._refresh_size, measured=self._size_measured,
                        failed=lambda _e: self._size_stuck(tr("Tamanho: não deu para medir com estas opções.")), waiting=self._size_waits)

    def _size_measured(self, info, n: int, got):
        self.size_book.add(info, self.sizing.worker.opt, n, got)
        self._refresh_size()

    def _size_stuck(self, text: str):
        o = self.sizing.worker.opt
        self.size_trouble = ((o.av1_encoder, o.av1_preset), text)

    def _size_waits(self, why: str):
        self._size_stuck(tr("Meço o tamanho quando o computador estiver livre: {0}.", why))
        QTimer.singleShot(30_000, self, self._size_again)

    def _size_again(self):
        if not self.sizing.running():
            self.size_trouble = None
            self._refresh_size()

    def _measure_pace(self):
        """Processou antes de haver trechos: mede uns poucos agora, só para aprender o ritmo deste PC."""
        if self.pace_due is None:
            return
        info, opt, _took = self.pace_due
        if not info.path.is_file():            # o original já foi para a lixeira: não há de onde medir
            self.pace_due = None
        elif self.sizing.running() or short_tasks() or others_working(None):
            self.pace_timer.start(60_000)      # medir com outra tarefa do app rodando daria um ritmo errado
        else:
            self._spawn(SizeWorker([(info, n) for n in estimate.pace_clips(info, opt)], opt, pace=True), self._pace_measured,
                        measured=self._size_measured, waiting=lambda _w: self.pace_timer.start(60_000), failed=self._pace_failed)

    def _pace_failed(self, _error: str):
        self.pace_due = None

    def _pace_measured(self):
        if self.pace_due is not None and not self.sizing.worker.stop and not self.pace_timer.isActive():
            info, opt, took = self.pace_due
            self.pace_due = None
            raw = self.size_book.time(info, opt)
            if raw:
                config.learn_pace(self.settings, opt.av1_encoder, took / raw)
        self._refresh_size()

    def _stop_sizing(self):
        self.size_timer.stop()
        self.pace_timer.stop()
        if self.sizing.running():
            self.sizing.worker.stop = True

    # ---------------------------------------------------------------- configurações lembradas

    def load_settings(self):
        s = self.settings
        for attr, key in self.SAVED:
            box: QComboBox = getattr(self, attr)
            value = s.value(output_key(s, key))
            if value == "{serie} {ep}":
                value = "{jellyfin}"           # padrão antigo do Jellyfin (só séries)
            if value is not None:
                i = next((i for i in range(box.count()) if str(box.itemData(i)) == value), -1)
                if i >= 0:
                    box.setCurrentIndex(i)
        self.dir_mode = ""
        self.mode_dirs = {"custom": str(s.value("saida/out_dir", "") or ""),
                          "library": str(s.value("saida/out_dir_jellyfin", "") or "")}
        if not s.contains("saida/out_dir_jellyfin") and s.value("saida/out_mode") == "library":
            self.mode_dirs["library"] = self.mode_dirs["custom"]        # até a 0.5 era uma pasta só para os dois
        if self.mode_dirs["library"] in {str(x.folder) for x in libraries(s)}:
            self.mode_dirs["library"] = ""     # uma biblioteca da lista vale só para a aba em que foi escolhida: a nova começa em Automática
        for attr in ("sub_tpl", "name_tpl"):
            value = s.value(f"saida/{attr}")
            if value:
                getattr(self, attr).setText("{jellyfin}" if value == "{serie} {ep}" else value)
        ready = self.name_mode.findData(self.name_tpl.text())
        if self.name_mode.currentData() is None and ready >= 0:
            self.name_mode.setCurrentIndex(ready)      # "Personalizado" com um modelo que já tem nome na lista
        for attr in ("replace", "trash_subs"):
            getattr(self, attr).setChecked(s.value(output_key(s, attr), False, type=bool))
        for name, sp in self.splitters.items():
            state = s.value(self._split_key(name))
            if state is not None:
                sp.restoreState(state)
                sp.setChildrenCollapsible(False)
        self._remember_split()
        self._refresh_output_rows()

    def _split_key(self, name: str) -> str:
        """A tela pequena lembra as divisões dela: as da tela grande não cabem lá."""
        return f"janela/divisao_{name}" + ("_compacta" if self.compact else "")

    def save_settings(self):
        if self.in_place:
            return                             # "trocar o original" não pode virar o padrão das próximas abas
        s = self.settings
        for name, sp in self.splitters.items():
            s.setValue(self._split_key(name), self.split_state if name == "lista" and self.split_state is not None else sp.saveState())
        for attr, key in self.SAVED:
            s.setValue(f"saida/{key}", str(getattr(self, attr).currentData()))
        if self.dir_mode in self.mode_dirs:
            self.mode_dirs[self.dir_mode] = self.out_dir.text()
        s.setValue("saida/out_dir", self.mode_dirs["custom"])
        s.setValue("saida/out_dir_jellyfin", "" if self.mode_dirs["library"] in {str(x.folder) for x in libraries(s)}
                   else self.mode_dirs["library"])
        for attr in ("sub_tpl", "name_tpl"):
            s.setValue(f"saida/{attr}", getattr(self, attr).text())
        for attr in ("replace", "trash_subs"):
            s.setValue(f"saida/{attr}", getattr(self, attr).isChecked())

    def refresh_media_names(self):
        """O programa de mídia mudou: o nome dele aparece nas opções, e o código dele, nas pastas."""
        for box, key in ((self.out_mode, "out_mode"), (self.name_mode, "name_mode")):
            for i, (text, _data, _full) in enumerate(config.short_choices(key)):
                box.setItemText(i, text)
        self._show_target()

    def settings_changed(self, metadata: bool):
        """As Configurações foram gravadas. metadata: mudou a chave ou o idioma do TMDB."""
        self.refresh_media_names()
        if not self.episodes:
            self.load_settings()               # aba vazia já começa com os padrões novos
        else:
            self._refresh_output_rows()
            self._render_all()
        if metadata and not self.busy_muxing():
            # a mesma obra (pelo número), no idioma novo; as que faltavam são procuradas pelo nome
            self.fetch_metadata({id(ep): ep.work.id for ep in self.episodes if ep.work is not None})
        self._show_info()

    def ready_selection(self) -> list[Episode]:
        """Vídeos selecionados que já foram lidos (para os atalhos)."""
        if self.busy_muxing():
            return []
        return [ep for ep in self._selected_episodes() if ep.tracks is not None and ep.info]

    # ---------------------------------------------------------------- nome e progresso da aba

    def display_name(self) -> str:
        if not self.episodes:
            return Path(self.sources[0]).name if self.sources else tr("Nova aba")
        idents = [ep.ident or identify(ep.pair.video, ep.pair.key) for ep in self.episodes]
        works = {(i.kind, i.title.lower()) for i in idents}
        movies = sum(1 for i in idents if i.kind == "filme")
        if len(works) == 1:
            i = idents[0]
            seasons = {ep.pair.key.season for ep in self.episodes if ep.pair.key}
            season = tr(" — T{0}", next(iter(seasons))) if self.in_place and len(seasons) == 1 and None not in seasons else ""
            return i.title + season + (f" ({i.year})" if i.kind == "filme" and i.year else "")
        if movies == len(idents):
            return tr("{0} filmes", movies)
        shows = len({w for w in works if w[0] == "serie"})
        if movies == 0:
            return tr("{0} séries", shows)
        return tr("{0} série{1} e {2} filme{3}", shows, 's' if shows > 1 else '', movies, 's' if movies > 1 else '')

    def original_name(self) -> str:
        """Título original da obra da aba, se ela tem uma só e ele é diferente do nome mostrado."""
        names = {other_title(ep) for ep in self.episodes}
        return names.pop() if len(names) == 1 else ""

    def progress_value(self) -> float | None:
        """0–1 enquanto processa; None parado."""
        if not self.busy_muxing() or not self.jobs_total:
            return None
        return min(1.0, (self.jobs_done + self.job_fraction) / self.jobs_total)

    # ---------------------------------------------------------------- entrada

    def pick_folder(self) -> str | None:
        d = QFileDialog.getExistingDirectory(self, tr("Pasta da temporada ou do filme"),
                                             start_dir(self.settings))
        if d:
            self.settings.setValue("last_dir", d)
        return d or None

    def pick_files(self) -> list[str]:
        files, _ = QFileDialog.getOpenFileNames(
            self, tr("Vídeos e legendas"), start_dir(self.settings),
            tr("Vídeos e legendas (*.mkv *.mp4 *.m4v *.avi *.mov *.webm *.ts *.m2ts *.srt *.ass *.ssa *.vtt *.sup);;Todos (*)"))
        if files:
            self.settings.setValue("last_dir", str(Path(files[0]).parent))
        return files

    def open_folder(self):
        d = self.pick_folder()
        if d:
            self.add_paths([d])

    def _folders_dialog(self) -> QFileDialog:
        """A janela do sistema só deixa escolher uma pasta; esta, do Qt, aceita várias com Ctrl ou Shift."""
        dlg = QFileDialog(self, tr("Escolha as pastas (Ctrl ou Shift para marcar várias)"),
                          start_dir(self.settings))
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        dlg.setFileMode(QFileDialog.Directory)
        dlg.setOption(QFileDialog.ShowDirsOnly, True)
        dlg.setViewMode(QFileDialog.Detail)
        for label, text in ((QFileDialog.Accept, tr("Abrir pastas")), (QFileDialog.Reject, tr("Cancelar")),
                            (QFileDialog.LookIn, tr("Local:")), (QFileDialog.FileName, tr("Pastas:")),
                            (QFileDialog.FileType, tr("Mostrar:"))):
            dlg.setLabelText(label, text)
        for kind, name in ((QListView, "listView"), (QTreeView, "treeView")):
            view = dlg.findChild(kind, name)
            if view is not None:
                view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # atalhos na lateral: pasta pessoal, Downloads e os discos montados
        places = [Path.home(), Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))]
        for base in (Path("/mnt"), Path("/media"), Path("/run/media")):
            try:
                found = sorted(d for d in base.iterdir() if d.is_dir())
                if base.name == "media":              # /run/media/<usuário>/<disco>
                    found = [x for d in found for x in ([d] if d.is_mount() else sorted(d.iterdir()))]
                places += found
            except OSError:
                pass
        dlg.setSidebarUrls([QUrl.fromLocalFile(str(p)) for p in dict.fromkeys(places) if p.is_dir()])
        split = dlg.findChild(QSplitter, "splitter")
        if split is not None:
            split.setSizes([190, 630])
        dlg.resize(860, 520)
        return dlg

    def open_folders(self):
        """Várias pastas de uma vez (ex.: vários filmes, ou temporadas da mesma série)."""
        dlg = self._folders_dialog()
        if dlg.exec() != QDialog.Accepted:
            return
        dirs = [d for d in dlg.selectedFiles() if Path(d).is_dir()]
        if dirs:
            self.settings.setValue("last_dir", str(Path(dirs[0]).parent))
            self.add_paths(dirs)

    def open_files(self):
        files = self.pick_files()
        if files:
            self.add_paths(files)

    def add_paths(self, paths):
        """Só legendas e já há vídeos abertos: junta aos vídeos (sem perder o que foi ajustado).
        Vídeos/pastas: acrescenta à lista, mantendo os ajustes dos vídeos que já estavam."""
        paths = [Path(p) for p in paths]
        only_subs = paths and all(p.is_file() and p.suffix.lower() in SUB_EXTS for p in paths)
        if only_subs and self.episodes:
            self.attach_subtitles(paths)
        else:
            self.load(self.sources + [str(p) for p in paths], keep_edits=True)

    def _offer_temp_cleanup(self, temps: list[Path]):
        """Sobras de um processamento interrompido (".apposoflix-tmp"): o vídeo novo não chegou a ficar pronto."""
        temps = [t for t in temps if t not in self.temps_offered]
        if not temps:
            return
        self.temps_offered.update(temps)
        names = "\n".join(f"• {t.parent.name}/{t.name}" for t in temps[:6]) + (tr("\n… e mais {0}", len(temps) - 6) if len(temps) > 6 else "")
        box = QMessageBox(QMessageBox.Question, APP,
                          tr("Achei {0} arquivo{1} temporário{1} de um processamento que não terminou:\n\n{2}\n\nO vídeo original não foi mexido. "
                             "Esses arquivos podem estar incompletos e só ocupam espaço.",
                             len(temps), 's' if len(temps) > 1 else '', names), parent=self)
        box.setOption(QMessageBox.Option.DontUseNativeDialog)
        go = box.addButton(tr("Mandar para a lixeira"), QMessageBox.AcceptRole)
        box.addButton(tr("Deixar como está"), QMessageBox.RejectRole)

        def answered(_r, box=box, go=go, temps=temps):
            if box.clickedButton() is not go:
                return
            failed = []
            for t in temps:
                try:
                    trash(t)
                except (OSError, subprocess.SubprocessError):
                    failed.append(t.name)
            self.hint.setText(tr("Não deu para mandar para a lixeira: {0}", ', '.join(failed)) if failed
                              else tr("Temporários mandados para a lixeira."))
        box.finished.connect(answered)
        box.open()                             # não trava: a lista continua carregando

    def load(self, paths, keep_edits=False):
        if self.busy_muxing():
            self.hint.setText(tr("Espere terminar o processamento desta aba (ou abra uma aba nova)."))
            return
        self._stop_worker()
        before = self.episodes
        old = {ep.pair.video: ep for ep in before} if keep_edits else {}
        self.sources = list(dict.fromkeys(paths))
        videos, subs = scan(self.sources)
        pairs, self.leftover = pair(videos, subs)
        adopt(pairs, neighbor_subs(self.sources, subs))      # abriu só o vídeo: as legendas dele que estão ao lado
        self._offer_temp_cleanup(stale_temps([p for p in paths if Path(p).is_dir()]))
        logbook.hide_files([p.video for p in pairs] + [x.path for p in pairs for x in p.subtitles]
                           + [x.path for x in self.leftover] + self.sources)
        self.episodes = []
        for p in pairs:
            prev = old.get(p.video)
            if prev is not None and prev.tracks is not None:
                # já estava aberto: mantém o que foi ajustado e junta as legendas novas que apareceram
                for s in p.subtitles:
                    if not any(t.path == s.path for t in prev.tracks):
                        self._add_track(prev, s.path)
                prev.pair = Pair(p.video, p.key, prev.pair.subtitles + [s for s in p.subtitles
                                                                         if s not in prev.pair.subtitles])
                self.episodes.append(prev)
            else:
                self.episodes.append(Episode(p, checked=bool(p.subtitles), ident=identify(p.video, p.key)))
        self._drop_ai([ep for ep in before if ep not in self.episodes])
        self.current = None
        self._sort_episodes()
        self._render_all()
        self.meta_state = ""
        self._hint()
        self._show_tracks()
        self._show_info()
        self._show_target()
        self.name_changed.emit()
        todo = [ep for ep in self.episodes if ep.tracks is None]
        if todo:
            self._spawn(ProbeWorker(todo), self._probe_finished, done=self._probed)
        if self.episodes:
            self.table.selectRow(0)
        self._refresh_busy()

    def clear(self):
        self.load([])
        if not self.episodes and (self.findings or self.in_place):
            was, self.in_place = self.in_place, False
            self.findings, self.after_open, self.fix_roots, self.unheard = {}, None, {}, set()
            self._refresh_fix_bar()
            if was:
                self.load_settings()           # volta às opções normais (sem trocar o original)

    # ---------------------------------------------------------------- corrigir o que a verificação achou

    def open_fixes(self, found: list[list]):
        """Vídeos da verificação: o arquivo novo toma o lugar do original, que vai para a lixeira. O que dá para resolver sozinho
        já vem resolvido. As opções são só desta aba (save_settings não as guarda)."""
        self.findings, self.in_place, self.unheard = {f[0].video: f for f in found}, True, set()
        self.confirmed, self.compared, self.audio_ok = set(), {}, set()
        move = any(x.kind == "nomes" for f in found for x in f)     # pasta e nome no padrão, na biblioteca em que já está
        shelves_ = [s.folder for s in libraries(self.settings)]
        self.fix_roots = {v: next((d for d in shelves_ if v.is_relative_to(d)), None) for v in self.findings} if move else {}
        place = ("library" if shelves_ else "library_here") if move else "same"
        for box, value in ((self.out_mode, place), (self.name_mode, "{jellyfin}" if move else "{name}"),
                           (self.title_mode, "name" if move or any(x.kind == "dados" and tr("título") in x.reason for f in found for x in f) else "keep"),
                           (self.compress, None),
                           (self.container, "mp4" if all(v.suffix.lower() == ".mp4" for v in self.findings) else "mkv")):
            box.setCurrentIndex(next(i for i in range(box.count()) if box.itemData(i) == value))
        self.replace.setChecked(True)
        self.trash_subs.setChecked(any(f[0].subtitles for f in found))       # solta e dentro do vídeo: apareceria duas vezes
        if move:
            self.out_dir.setText("")           # nada de pasta fixa: cada vídeo fica na biblioteca dele
            self.mode_dirs["library"] = ""
            self._refresh_output_rows()        # a lista mostrava a última biblioteca usada, e não “Automática”
        self.table.setColumnWidth(COL_VIDEO, 260)                   # aqui o importante é o Status
        self.table.setColumnWidth(COL_STATUS, 420)
        left = self.splitters["lista"]
        room = sum(left.sizes()) or 840
        share = 0.5 if self.compact else 0.6
        left.setSizes([round(room * share), round(room * (1 - share))])   # o painel ocupa lugar: a lista precisa de mais…
        self.split_share, self.split_by_hand = share, False               # …se tiver vídeos para mostrar (_fit_split)
        self.after_open = self._apply_findings
        self.load([str(p) for v, f in self.findings.items() for p in (v, *f[0].subtitles)])

    def _apply_findings(self):
        for ep in self.episodes:
            found = self.findings.get(ep.pair.video)
            if not found or not ep.info:
                continue
            self._apply_found(ep, found)
            self._mark(ep, not self.fix_state(ep)[1])
        self._show_tracks()
        self._refresh_fix_bar()

    @staticmethod
    def _apply_found(ep: Episode, found: list) -> bool:
        """O que dá para resolver sozinho nas faixas. True se mudou alguma coisa."""
        def now():
            return [(t.keep, t.default, t.language, t.title, t.offset, t.scale, t.segments) for t in ep.tracks]
        before = now()
        for f in found:
            for t in ep.tracks:            # idioma descoberto pelo texto, legenda com defeito desmarcada
                # a mudança é de uma faixa de DENTRO do vídeo: as de arquivo também têm stream 0
                for attr, value in ({} if t.external else f.changes.get(t.stream, {})).items():
                    setattr(t, attr, value)
                if fixes.condemned(found, t):
                    t.keep = t.default = False
                elif f.kind == "sincronia" and f.fix is not None and not t.retimed \
                        and (t.path, t.stream) == (f.fix.path, f.fix.stream):
                    t.offset, t.scale, t.segments = f.fix.offset, f.fix.scale, f.fix.segments
        return now() != before

    # verificar os vídeos que já estão abertos, sem sair da aba nem mudar as opções de saída

    def check_here(self, eps=None):
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        if eps is None:
            picked = self._selected_episodes()
            eps = picked if len(picked) > 1 else self.episodes
        eps = [ep for ep in eps if ep.info and ep.tracks is not None and not ep.done_output]
        if eps and all(ep.info is not ep.opened for ep in eps):
            self.hint.setText(tr("Com a imagem de outro vídeo, a verificação só vale para o arquivo pronto: processe e abra o resultado."))
            return
        eps = [ep for ep in eps if ep.info is ep.opened]
        if not eps:
            self.hint.setText(tr("Abra vídeos primeiro."))
            return
        jobs = []
        for ep in eps:
            video = ep.pair.video
            for old in (self.findings, self.compared):
                old.pop(video, None)
            self.unheard.discard(video)
            self.fix_waiting.discard(video)
            files = [SubtitleFile(t.path, subtitle_tags(t.path), None) for t in ep.tracks if t.external and t.kind == "subtitle"]
            jobs.append((ep, Pair(video, ep.pair.key, files)))
            self._set_status(ep, tr("verificando…"))
        self.check_seen, self.check_eps = 0, eps
        self._spawn(CheckWorker(jobs), self._check_finished, done=self._checked_ep,
                    listening=lambda ep: self._set_status(ep, tr("conferindo a sincronia pelo áudio…")))
        self.hint.setText(tr("Onde só há uma legenda, a sincronia é conferida pelo áudio: alguns segundos por vídeo."))
        self._refresh_fix_bar()

    def _checked_ep(self, ep, found, heard):
        ep.poor = {(f.fix.path, f.fix.stream) for f in found if f.kind == "literal"}
        self.check_seen += 1
        if ep not in self.episodes:
            return
        self.findings[ep.pair.video] = found
        if not heard:
            self.unheard.add(ep.pair.video)
        changed = self._apply_found(ep, found)
        ep.status, ep.status_tip = tr("pronto"), ""
        if changed and not self.fix_state(ep)[1]:
            ep.checked, ep.skipped = True, False       # só quem ganhou alguma coisa: os certos não precisam ser refeitos
        self._render(ep)
        if ep is self.current:
            self._show_tracks()

    def _check_finished(self):
        for ep in self.episodes:                       # parado antes de chegar nele
            if ep.status in (tr("verificando…"), tr("conferindo a sincronia pelo áudio…")):
                self._set_status(ep, tr("pronto"))
        self.hint.setText(tr("Verificação parada: o resultado é só dos vídeos já vistos.") if self.main.worker.stop else "")
        self._refresh_marks()
        self._refresh_fix_bar()

    def forget_check(self):
        """Fecha o resultado da verificação feita na aba; o que ela já acertou nas faixas fica."""
        if self.in_place or (self.busy() and isinstance(self.main.worker, CheckWorker)):
            return
        self.findings, self.unheard, self.fix_waiting = {}, set(), set()
        self._refresh_fix_bar()
        for ep in self.episodes:
            self._render(ep)

    def _check_title(self, eps: list, ready: list, need: dict) -> str:
        """O título do painel quando a verificação foi feita na própria aba."""
        if self.busy() and isinstance(self.main.worker, CheckWorker):
            return tr("Verificando as legendas: {0} de {1}…", self.check_seen, len(self.main.worker.jobs))
        broken = [ep for ep in eps if any(f.kind == "erro" for f in self.findings[ep.pair.video])]
        fixed = [ep for ep in ready if self.fix_state(ep)[0]]
        text = tr("O vídeo foi verificado: ") if len(eps) == 1 else tr("{0} vídeos verificados: ", len(eps))
        if not need:
            text += (tr("pronto para processar.") if len(eps) == 1 else
                     tr("{0} com ajuste, {1} para processar.", len(fixed), tr('pronto') if len(fixed) == 1 else tr('prontos'))) if fixed else \
                tr("nada a corrigir.") if not broken else ""
        elif len(eps) > 1:
            text += tr("{0} sem problema. O que falta:", len(ready) - len(broken)) if len(ready) > len(broken) else tr("O que falta:")
        else:
            text += tr("o que falta:")
        if broken:
            text += tr(" Não deu para verificar: {0}.", self._names(broken))
        late = [ep for ep in eps if ep.pair.video in self.unheard]
        if late:
            text += tr(" Sincronia não conferida em {0}.", many_videos(len(late)))
        return text

    def fix_state(self, ep: Episode) -> tuple[list, list]:
        """(já resolvido, o que falta) de um vídeo aberto pela verificação."""
        return fixes.state(self.findings.get(ep.pair.video, []), ep.tracks or [],
                           not tmdb_key(self.settings) or bool(ep.ident and ep.ident.tmdb_id),
                           ep.pair.video in self.confirmed, ep.info.duration if ep.info else 0,
                           self.compared.get(ep.pair.video, ""), ep.pair.video in self.audio_ok,
                           {s.index: s.count for s in ep.info.subtitles} if ep.info else None,
                           ep.pair.video in self.quality_ok, ep.poor)

    def _refresh_fix_bar(self):
        """O painel em cima da lista: quantos estão prontos, o que falta (com o botão que resolve) e onde vai ficar."""
        checking = self.busy() and isinstance(self.main.worker, CheckWorker)
        if not self.findings and not checking:
            self.fix_bar.hide()
            self._refresh_go()
            return
        eps = [ep for ep in self.episodes if ep.pair.video in self.findings and not ep.done_output and ep.info]
        self._refresh_go()
        self.fix_bar.close_btn.setVisible(not self.in_place)
        if not eps and not self.in_place and not checking:
            self.fix_bar.hide()
            return
        opening = self.after_open is not None
        ready, need = [], {}
        working = self.ai_pending()
        done_sync = {id(r[0]) for r in self.sync_results} if self.busy() else set()
        syncing = [] if not (self.busy() and isinstance(self.main.worker, SyncWorker)) else \
            [ep for ep in eps if any(ep is j[0] for j in self.main.worker.jobs) and id(ep) not in done_sync]
        for ep in eps:
            todo = self.fix_state(ep)[1]
            if ep in syncing:
                continue
            if not todo:
                ready.append(ep)
                if ep.pair.video in self.fix_waiting and not opening:     # acabou de ficar pronto
                    self.fix_waiting.discard(ep.pair.video)
                    QTimer.singleShot(0, lambda ep=ep: self._mark(ep) if ep in self.episodes else None)
            else:
                self.fix_waiting.add(ep.pair.video)
                for kind, _ in todo:
                    need.setdefault(kind, []).append(ep)
        title = tr("Abrindo os vídeos…") if opening else tr("Tudo corrigido.") if not eps else \
            (tr("O vídeo está pronto") if len(eps) == 1 else tr("{0} de {1} prontos", len(ready), len(eps))) + tr(". Clique em “Reprocessar”.") if ready and not need and not syncing else \
            ("" if len(eps) == 1 else tr("{0} de {1} prontos para processar. ", len(ready), len(eps))) + tr("O que falta:")
        if not self.in_place:
            title = self._check_title(eps, ready, need)
        lines = []
        if syncing and not opening:
            lines.append(((tr("Comparando a legenda com a transcrição") if self.main.worker.compare else tr("Sincronizando a legenda"))
                          + tr(": <b>{0}</b> — em andamento, veja o Status", self._names(syncing)), [], None))
        for kind, waiting in need.items() if not opening else ():
            names = self._names(waiting)
            busy = all(ep in working for ep in waiting)
            text = FIX_TEXT[kind] + tr(': <a href="#"><b>{0}</b></a>', names) + (tr(" — em andamento…") if busy else "")
            lines.append((text, [] if busy else [(label, icon, lambda a=action, w=waiting: self._fix_action(a, w))
                                                 for label, icon, action in fixes.buttons(kind)],
                          lambda w=waiting: self._select_eps(w)))
        unsure = [ep for ep in eps if ep.pair.key and ep.pair.key.season is None]
        if unsure and self.fix_roots and not opening:
            lines.append((tr("O nome do arquivo não diz a temporada: usei a 1."),
                          [(tr("Mudar a temporada…"), "edit-rename", lambda: self._fix_season(unsure))], lambda: self._select_eps(unsure)))
        where = ""
        if eps and not opening and self.in_place:
            path = self.planned_output(eps[0])
            where = (tr("Vai ficar em: ") + "/".join(path.parts[-3 if eps[0].pair.key else -2:]) + ". " if self.fix_roots else "") \
                + (tr("O original vai para a lixeira.") if self.replace.isChecked() else tr("O original continua onde está."))
        self.fix_bar.show_state(title, lines, where)

    @staticmethod
    def _names(eps: list) -> str:
        """Os vídeos numa linha: "S04E02–E12, S04E14"; filmes pelo título."""
        keys = [ep.pair.key for ep in eps if ep.pair.key]
        films = [ep.ident.title if ep.ident else ep.pair.video.stem for ep in eps if not ep.pair.key]
        text = naming.ranges(keys) if keys else ""
        return text + (", " if text and films else "") + ", ".join(films[:6]) + ("…" if len(films) > 6 else "")

    def _select_eps(self, eps: list):
        """Seleciona estes vídeos na lista (para “Aplicar aos selecionados”, botão direito…)."""
        eps = [ep for ep in eps if ep in self.episodes]
        if not eps:
            return
        self.table.selectRow(eps[0].row)
        pick = QItemSelection()
        for ep in eps:
            i = self.table.model().index(ep.row, 0)
            pick.select(i, i)
        self.table.selectionModel().select(pick, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        self.table.scrollTo(self.table.model().index(eps[0].row, COL_VIDEO), QAbstractItemView.PositionAtTop)
        self._refresh_apply_label()

    def _refresh_go(self):
        """Na aba da verificação o botão é outro: refaz os vídeos no lugar dos que existem."""
        fixing = self.in_place
        n = sum(1 for ep in self.episodes if ep.info and ep.checked)
        what = tr("vídeo marcado") if n == 1 else tr("vídeos marcados")
        self.go.setText(tr("Reprocessar {0}", what) + (f" ({n})" if n > 1 else "") if fixing else tr("Processar {0}", what))
        role = GREEN if fixing else BLUE
        if getattr(self, "_go_role", None) != role:
            self._go_role = role
            tema.style(self.go, lambda: tema.button(role))
            self._tint_go()

    def _tint_go(self):
        """O ▶ do botão na cor do texto dele (branco ou escuro, conforme o tema)."""
        self.go.setIcon(tema.tinted("media-playback-start", tema.button_colors(self._go_role)[1]))

    def _ask_replace(self, marked: list, opt: Options) -> bool | None:
        """A pasta foi toda ajustada: diz o que vai ser recriado e pergunta dos originais."""
        new = Options(**{**opt.__dict__, "replace_original": True})
        many = len(marked) != 1
        outs = [(ep.pair.video, self.planned_output(ep, new)) for ep in marked]
        moved = [(a, b) for a, b in outs if a.parent != b.parent]
        text = []
        if moved:
            a, b = moved[0]
            base = self.fix_roots.get(a)
            short = lambda p: str(p.relative_to(base)) if base and p.is_relative_to(base) else str(p)   # noqa: E731
            text.append(tr("O ApposoFlix vai recriar a pasta no padrão {0}:\n{1}\n➜  {2}", library.program().of, short(a), short(b))
                        + (tr("\n… e mais {0}", len(moved) - 1) if len(moved) > 1 else ""))
        elif any(a != b for a, b in outs):
            text.append(tr("Os vídeos novos ficam na mesma pasta, com o nome corrigido."))
        else:
            text.append(tr("Os vídeos novos ficam na mesma pasta, com o mesmo nome."))
        text.append(tr("Substituir: cada original vai para a lixeira só depois que o novo ficar pronto.")
                    + (tr(" A pasta antiga sai se ficar vazia.") if moved else "")
                    + (tr(" Nos MKV em que só mudam idioma, nome ou marcação das faixas, o próprio arquivo é alterado, sem cópia na lixeira.")
                       if new.tags_in_place else ""))
        size = sum(ep.pair.video.stat().st_size for ep in marked if ep.pair.video.exists())
        text.append(tr("Manter: os dois ficam no disco, com cerca de {0} a mais, e podem aparecer em dobro no programa de mídia.",
                       gb(size)))
        lacking = [ep for ep in marked if self.fix_state(ep)[1]]
        if lacking:
            text.insert(0, tr("⚠ {0} ainda {1} algo faltando ({2}). Vão ser refeitos assim mesmo; para deixar de fora, cancele e desmarque.",
                              many_videos(len(lacking)), tr('têm') if len(lacking) > 1 else tr('tem'), self._names(lacking)))
        left = sum(1 for ep in self.episodes if ep.info and not ep.checked and not ep.done_output)
        if left:
            text.append(tr("1 vídeo desta aba não está marcado e continua como está.") if left == 1 else
                        tr("{0} vídeos desta aba não estão marcados e continuam como estão.", left))
        return confirm_replace(self, tr("Reprocessar {0} vídeo{1} e mandar {2} para a lixeira?",
                                        len(marked), 's' if many else '', tr('os originais') if many else tr('o original')), "\n\n".join(text))

    def _fix_action(self, action: str, eps: list):
        eps = [ep for ep in eps if ep in self.episodes]
        if not eps:
            return
        if action == "buscar":
            self.search_online(eps)
        elif action == "gerar":
            self.transcribe(eps, then_translate=True)
        elif action == "traduzir":
            self.translate(eps)
        elif action == "comparar":
            if self._whisper_ready(lambda: self._fix_action(action, eps)):
                self._run_sync(self._main_subtitles(eps), compare=True)
        elif action == "testar":
            self.table.selectRow(eps[0].row)
            self.sneak_peek(0.35)
        elif action == "confirmar":
            self.confirmed |= {ep.pair.video for ep in eps}
            for ep in eps:
                self._mark(ep, not self.fix_state(ep)[1])
            self._refresh_marks()
            self._refresh_fix_bar()
            self.hint.setText(tr("Sincronia confirmada por você: {0}.", self._names(eps)))
        elif action == "aceitar":
            self.quality_ok |= {ep.pair.video for ep in eps}
            for ep in eps:
                ep.poor.clear()
                self._render(ep)
            self._refresh_fix_bar()
        elif action == "identificar":
            self.table.selectRow(eps[0].row)
            self.identify_dialog()
        elif action in ("ouvir", "tirar_audio", "manter_audio"):
            pairs = [(ep, t) for ep in eps for f in self.findings.get(ep.pair.video, []) if f.kind == "comentario"
                     for t in ep.tracks or [] if t.kind == "audio" and f.fix is not None and t.stream == f.fix.stream]
            if action == "ouvir" and pairs:
                self.table.selectRow(pairs[0][0].row)
                self.preview(pairs[0][1])
                return
            for ep, t in pairs:
                if action == "tirar_audio":
                    t.keep = t.default = False
                    if not any(o.default for o in ep.tracks if o.kind == "audio" and o.keep):
                        first = next((o for o in ep.tracks if o.kind == "audio" and o.keep), None)
                        if first is not None:
                            first.default = True
                else:
                    self.audio_ok.add(ep.pair.video)
                self._mark(ep, not self.fix_state(ep)[1])
            self._show_tracks()
            self._refresh_marks()
            self._refresh_fix_bar()
        elif action == "ouvir_idioma":
            for ep in eps:
                self._want_language(ep, [t for t in ep.tracks or [] if t.kind == "audio" and t.keep and t.language == "und"],
                                    asked=True)
        else:
            self._ask_language(eps, "audio" if action == "idioma_audio" else "subtitle")

    def listen_all(self):
        for ep in self.episodes:
            if ep.tracks:
                self._want_language(ep, [t for t in ep.tracks if t.kind == "audio" and t.language == "und"], asked=True)

    @staticmethod
    def _main_subtitles(eps: list) -> list[tuple]:
        """A legenda que importa em cada vídeo: a completa no idioma principal, senão a padrão ou a primeira mantida."""
        jobs = []
        for ep in eps:
            kept = [t for t in ep.tracks or [] if t.kind == "subtitle" and t.keep and not t.image and not t.forced]
            t = best_main(kept) or next((t for t in kept if t.default), kept[0] if kept else None)
            if t is not None:
                jobs.append((ep, t))
        return jobs

    def _ask_language(self, eps: list, kind: str):
        """Um idioma para todas as faixas sem idioma destes vídeos."""
        heard = [t.heard for ep in eps for t in ep.tracks or [] if t.kind == kind and t.language == "und" and t.heard]
        first = list(dict.fromkeys([*heard, "pt-br", "eng", "jpn", "kor", "spa", "fre", *naming.PREFERRED]))
        order = first + [k for k, _ in LANG_CHOICES if k not in first and k != "und"]
        names = {f"{flag(k)} {LANGUAGES[k].name}".strip(): k for k in order if k in LANGUAGES}
        what = tr("do áudio") if kind == "audio" else tr("da legenda")
        name, ok = QInputDialog.getItem(self, APP, tr("Qual é o idioma {0}? Vale para {1} vídeo{2}.\n(Na dúvida, cancele e use “Ouvir” ou “Ver "
                                                      "falas” com o botão direito na faixa.)",
                                                      what, len(eps), plural_s(len(eps))),
                                        list(names), 0, False)
        if not ok:
            return
        for ep in eps:
            for t in ep.tracks:
                if t.kind == kind and t.keep and t.language == "und":
                    t.language = names[name]
            self._render(ep)
        self._show_tracks()

    def _fix_season(self, eps: list):
        n, ok = QInputDialog.getInt(self, APP, tr("Temporada destes episódios:"), 1, 0, 99)
        if not ok:
            return
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        for ep in eps:
            ep.pair = Pair(ep.pair.video, EpisodeKey(n, ep.pair.key.episode, ep.pair.key.part), ep.pair.subtitles)
            ep.work = ep.ep_info = None
            self._render(ep)
        self._show_target()
        self.fetch_metadata(eps=eps)

    def _run_after_open(self):
        """Espera a leitura e as informações do TMDB, que usam a mesma fila."""
        if self.after_open is None:
            return
        if self.busy() or any(ep.tracks is None for ep in self.episodes):
            QTimer.singleShot(150, self._run_after_open)
            return
        run_, self.after_open = self.after_open, None
        run_()

    def ask_clear(self):
        """Botão Limpar: avisa antes, se há o que perder. Processando, load() só manda esperar."""
        busy = [self.display_name()] if self.busy_ai() else []
        if self.busy_muxing() or confirm_loss(self, busy, [self], tr("Parar e limpar") if busy else tr("Limpar sem processar")):
            self.clear()

    def say(self, text: str, kind: str = "info", actions=(), tracks: bool = False):
        """Recado (info, positive, warning, error) no lugar de uma janela que só informa: em cima da lista de vídeos ou,
        se fala das faixas do vídeo escolhido (tracks), em cima da seção delas."""
        home = self.low_lay if tracks else self.top_lay
        if home.indexOf(self.message) != (0 if tracks else home.indexOf(self.top_marks) + 1):
            self.message.hide()
            for lay in (self.low_lay, self.top_lay):      # tirar antes de contar: senão a posição sai errada em uma
                lay.removeWidget(self.message)
            home.insertWidget(0 if tracks else home.indexOf(self.top_marks) + 1, self.message)
        self.message_of = self.current if tracks else None       # escolheu outro vídeo: o aviso não é dele, some
        self.message.say(text, kind, actions)

    def _hint(self):
        if not self.episodes:
            self.empty.show_for(bool(self.sources))      # a explicação fica no meio da lista vazia
            self.hint.setText("")
            return
        self.empty.hide()
        self.hint.setText(tr("{0} legenda{1} sem vídeo: ", len(self.leftover), plural_s(len(self.leftover))) + ", ".join(
            x.path.name for x in self.leftover[:3]) + ("…" if len(self.leftover) > 3 else "") if self.leftover else "")

    def _refresh_counts(self):
        if not self.episodes:
            self.counts.setText("")
            return
        marked = sum(1 for ep in self.episodes if ep.checked and not ep.error)
        found = sum(sum(1 for t in ep.tracks if t.external and t.kind == "subtitle") if ep.tracks is not None else len(ep.pair.subtitles)
                    for ep in self.episodes)
        kept = sum(1 for ep in self.episodes for t in ep.tracks or [] if t.kind == "subtitle" and t.keep)
        self.counts.setText(" · ".join((
            many(len(self.episodes), tr("vídeo"), tr("vídeos")) + f" ({many(marked, tr('selecionado'), tr('selecionados'))})",
            many(kept, tr("legenda marcada"), tr("legendas marcadas")),
            many(found, tr("legenda de arquivo"), tr("legendas de arquivo")))))
        self._refresh_size()

    def _probed(self, ep, info, error):
        if ep not in self.episodes:
            return
        ep.info, ep.error = info, error
        if info:
            ep.tracks = tracks_from(info, [(s.path, s.tags) for s in ep.pair.subtitles])
            prefer_audio(ep.tracks, config.audio_language(self.settings))
            if config.only_my_languages(self.settings):
                keep_only_mine(ep.tracks)
            self._want_sync([(ep, t) for t in ep.tracks if t.external])
            self._want_language(ep, [t for t in ep.tracks if t.kind == "audio" and t.language == "und"])
            self._want_burned(ep)
            ep.status = tr("pronto")
        else:
            ep.tracks = []
            ep.status = tr("erro: {0}", error)
        self._render(ep)
        if ep is self.current:
            self._show_tracks()

    # ---------------------------------------------------------------- lista de episódios

    def _render_all(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.episodes))
        self._count_folders()
        for i, ep in enumerate(self.episodes):
            ep.row = i
            self._render(ep, marks=False)
        self.table.blockSignals(False)
        self._refresh_marks()

    def _count_folders(self):
        """Vídeos de mais de uma pasta: a coluna mostra a pasta também. Contado uma vez por lista, não a cada linha."""
        self.many_folders = len({os.path.dirname(ep.pair.video) for ep in self.episodes}) > 1

    def _render(self, ep: Episode, marks: bool = True):
        """Escreve a linha inteira a partir do estado do episódio."""
        blocked = self.table.blockSignals(True)
        v = ep.pair.video
        if ep.pair.key:
            label = ep.pair.key.label()
        else:
            label = f"🎬 {ep.ident.year}" if ep.ident and ep.ident.year else "🎬 " + tr("filme")
        it = self._set(ep.row, COL_EP, label)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if ep.checked else Qt.Unchecked)
        it.setToolTip(tr("Caixinha marcada = este vídeo será processado") + ("" if ep.pair.key else tr("\nFilme (ano do lançamento)")))
        self._set(ep.row, COL_VIDEO, f"{v.parent.name} / {v.name}" if self.many_folders else v.name, tip=str(v))
        if ep.info:
            self._set(ep.row, COL_FORMAT, *video_format(ep.info))
        else:
            self._set(ep.row, COL_FORMAT, "…", tip="")
        if ep.tracks is None:
            self._set(ep.row, COL_AUDIO, "…", tip="")
            self._set(ep.row, COL_SUBS, "…", tip="")
        else:
            self._set(ep.row, COL_AUDIO, *summary(ep.tracks, "audio", limit=3))
            text, tip = summary(ep.tracks, "subtitle")
            if ep.burned is not None:
                lang = ep.burned.language
                shown = tr("{0} na imagem", flag(lang)) if lang else tr("na imagem")
                text = shown if text == tr("nenhuma") else f"{text} · {shown}"
                tip = (tip + "\n" if text != shown else "") + burned_tip(ep.burned)
            self._set(ep.row, COL_SUBS, text, tip=tip)
        self._set(ep.row, COL_STATUS, *self._info_cell(ep))
        self._paint_done(ep)
        self.table.blockSignals(blocked)
        if marks:
            self._refresh_marks()

    def _paint_done(self, ep: Episode):
        """Vídeo processado nesta sessão: linha verde e ✔ verde na coluna Ep."""
        done = bool(ep.done_output)
        for col in range(self.table.columnCount()):
            it = self.table.item(ep.row, col)
            if it is not None:
                it.setData(Qt.BackgroundRole, done_tint() if done else None)
        it = self.table.item(ep.row, COL_EP)
        if it is not None:
            it.setIcon(done_icon() if done else QIcon())

    IDLE = (tr("pronto"), "")

    def _info_cell(self, ep: Episode) -> tuple[str, str]:
        """Coluna Status: a tarefa em andamento; parado, o que falta neste vídeo."""
        tip = []
        if ep.ep_info is not None and ep.ep_info.name:
            tip.append(f"{ep.pair.key.label()} — {ep.ep_info.name}")
        if ep.renumbered:
            tip.append(ep.renumbered)
        if self.findings and ep.info and ep.pair.video in self.findings and self.after_open is None:
            self.fix_timer.start()
            # tarefa andando ou resultado do processamento aparecem como sempre; parado, o que foi e o que falta corrigir
            if not re.search("…|%|^(?:✔|✘|" + "|".join(re.escape(x) for x in (tr("na fila"), tr("não dá: "), tr("erro: {0}").split("{")[0], tr("pulado (já existe)"))) + ")", ep.status):
                done, todo = self.fix_state(ep)
                tip += [f"✔ {x}" for x in done] + [tr("⚠ falta {0}", x) for _, x in todo]
                if ep.status not in self.IDLE:
                    tip.append(ep.status_tip or ep.status)
                found = self.findings[ep.pair.video]
                if not self.in_place and found[0].kind == "erro":
                    return "⚠ " + found[0].reason, "\n".join(tip)
                late = tr("; sincronia não conferida") if ep.pair.video in self.unheard else ""
                if not self.in_place:
                    return fixes.brief(found, done, todo) + late, "\n".join([*tip, *([] if done or todo else [found[0].reason])])
                return fixes.status(done, todo), "\n".join(tip)
        if ep.status not in self.IDLE:
            text = ep.status
            tip.append(ep.status_tip or ep.status)
        elif ep.not_found:
            text = "⚠ " + ep.not_found
            tip.append(tr("O nome que o vídeo vai ganhar pode sair errado. Corrija em “Não é esse? Corrigir…” ou no nome novo."))
        else:
            text = self._what_is_missing(ep)
            if ep.status_tip:
                tip.append(ep.status_tip)
            if ep.burned is not None:
                tip.append(burned_tip(ep.burned))
        if self._can_join(ep):                      # o aviso pode ter sido fechado: aqui continua à vista
            if ep.status in self.IDLE and not ep.not_found:
                text += tr(" · dublagem para juntar")
            tip.append(tr("Dublagem em {0} achada em: {1}\nPara usar: botão direito → Juntar a dublagem.", in_text(naming.PREFERRED[0]), ep.dub.file))
        if ep.done_output:
            tip.append(tr("gerado: {0}", ep.done_output))
        return text, "\n".join(tip)

    @staticmethod
    def _what_is_missing(ep: Episode) -> str:
        subs = [t for t in ep.tracks or [] if t.kind == "subtitle" and t.keep and full_subtitle(ep, t)]
        main = in_text(naming.PREFERRED[0])
        if any(is_main(t.language) for t in subs):
            new = any(t.external for t in subs)
            return tr("pronto") if new else tr("já tem legenda em {0}", main)
        if ep.burned is not None and is_main(ep.burned.language):
            return tr("legenda em {0} já na imagem: não precisa de outra", main)
        if translate.serves_main() and (source := Workspace.pick_translation_source(subs)) is not None and source.language != "und":
            return tr("só legenda em {0} (dá para traduzir)", in_text(source.language) or language_name(source.language))
        return tr("sem legenda em {0}", main)

    def _set_status(self, ep: Episode, text: str, tip: str = ""):
        ep.status, ep.status_tip = text, tip
        if ep in self.episodes:
            self._set(ep.row, COL_STATUS, *self._info_cell(ep))

    def _item_changed(self, item):
        if item.column() == COL_EP and 0 <= item.row() < len(self.episodes):
            ep = self.episodes[item.row()]
            ep.checked, ep.skipped = item.checkState() == Qt.Checked, False
            self._refresh_marks()

    def _mark(self, ep: Episode, on: bool = True):
        ep.checked, ep.skipped = on, False
        self._render(ep)

    def _header_clicked(self, col):
        if col == self.sort_col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, False
        self._sort_episodes()
        self._render_all()
        if self.current is not None:
            self.table.blockSignals(True)
            self.table.selectRow(self.current.row)
            self.table.blockSignals(False)

    def _sort_episodes(self):
        def key(ep: Episode):
            name = natural(str(ep.pair.video))
            if self.sort_col == COL_EP:
                k = ep.pair.key
                return (k is None, (k.season or 0) if k else 0, k.episode if k else 0, name)
            if self.sort_col == COL_FORMAT:
                return (ep.info.size if ep.info else 0, name)
            if self.sort_col in (COL_AUDIO, COL_SUBS):
                kind = "audio" if self.sort_col == COL_AUDIO else "subtitle"
                return (sum(1 for t in ep.tracks or [] if t.kind == kind and t.keep), name)
            if self.sort_col == COL_STATUS:
                return (ep.status, name)
            return (name,)
        self.episodes.sort(key=key, reverse=self.sort_desc)
        self.table.horizontalHeader().setSortIndicator(self.sort_col,
                                                       Qt.DescendingOrder if self.sort_desc else Qt.AscendingOrder)

    def _select(self, row):
        self.current = self.episodes[row] if 0 <= row < len(self.episodes) else None
        self._show_tracks()
        self._show_info()
        self._show_target()

    def _show_info(self):
        self.info.show_episode(self.current, bool(tmdb_key(self.settings)), self.meta_state)

    # ---------------------------------------------------------------- nome e pasta do arquivo gerado

    def planned_output(self, ep: Episode, opt: Options | None = None) -> Path | None:
        if ep.info is None:
            return None
        opt = opt or self.options()
        ext = opt.container
        ident = ep.ident or identify(ep.pair.video, ep.pair.key)
        root = None
        if opt.output_mode == "library":
            root = refine(opt.output_dir, ident, ep.work) if opt.output_dir else self._library_root(ep, ident)
        if opt.output_mode == "library_here":
            root = library_root_here(ep.pair.video, ident)
        if root:
            path = library_path(root, ident, ep.pair.key, ext)
        else:
            from .plan import output_path
            tpl = opt.name_template
            o = Options(**{**opt.__dict__, "name_template": "{name}" if tpl == "{jellyfin}" else tpl})
            path = output_path(ep.opened, o, ep.pair.key)
            if tpl == "{jellyfin}":
                path = path.with_name(f"{jellyfin_stem(ident, ep.pair.key)}.{ext}")
        if ep.custom_dir:
            path = Path(ep.custom_dir) / path.name
        if ep.custom_name:
            path = path.with_name(f"{ep.custom_name}.{ext}")
        if path == ep.pair.video and not opt.replace_original:
            path = path.with_name(f"{path.stem} [ApposoFlix]{path.suffix}")
        return path

    def _would_overwrite(self, path: Path, ep: Episode) -> bool:
        """Já existe outro arquivo no destino? Trocar o próprio original (que vai para a lixeira) não conta."""
        return path.exists() and path != ep.pair.video

    def _show_target(self):
        self._refresh_out_summary()
        ep = self.current
        on = ep is not None and ep.info is not None
        for w in (self.t_dir, self.t_name, self.t_reset):
            w.setEnabled(on)
        if not on:
            self.t_source.setText(ep.pair.video.name if ep is not None else "")
            self.t_dir.setText("")
            self.t_name.setText("")
            self.out_mode.show_manual(False)
            self.name_mode.show_manual(False)
            self._show_tree(None)
            self.t_exists.setText("")
            return
        path = self.planned_output(ep)
        self.out_mode.show_manual(bool(ep.custom_dir))
        self.name_mode.show_manual(bool(ep.custom_name))
        self._show_tree(path)
        self.t_source.setText(ep.pair.video.name)
        self.t_dir.setText(str(path.parent))
        self.t_name.setText(path.stem)
        self.t_ext.setText(path.suffix)
        self.t_reset.setVisible(bool(ep.custom_dir or ep.custom_name))
        self.t_exists.setText(tr("⚠ Já existe um arquivo com esse nome nessa pasta (ApposoFlix já processou este vídeo?). "
                              "Ao processar você escolhe substituir ou pular.") if self._would_overwrite(path, ep) else "")
        self.t_exists.setVisible(self._would_overwrite(path, ep))

    def _show_tree(self, path: Path | None):
        """As pastas da biblioteca que vão ser criadas, com o vídeo selecionado de exemplo."""
        on = path is not None and self.out_mode.currentData() in LIBRARY_MODES and not self.current.custom_dir
        # com a pasta da biblioteca em cima (Filmes ▸ Obra ▸ arquivo): mostra para onde vai de verdade
        self.tree.show_names(list(path.parts[-4 if self.current.pair.key else -3:]) if on else [])
        picked = self.shelf.currentData() if not self.shelf.isHidden() else ""
        if on and picked and not path.is_relative_to(picked):
            kind = "filme" if (self.current.ident and self.current.ident.kind == "filme") else tr("série")
            library = path.parents[1 if self.current.pair.key else 0].parent.name
            self.shelf_note.setText(tr("Este vídeo é {0}: vai para “{1}”, não para “{2}”.", kind, library, Path(picked).name))
        else:
            self.shelf_note.setText("")

    def _edit_target(self, attr: str, w: QLineEdit):
        ep = self.current
        if ep is None or ep.info is None:
            return
        text = w.text().strip()
        setattr(ep, attr, "" if text in ("", self._auto_target(attr)) else
                (text if attr == "custom_dir" else re.sub(r'[/\\:*?"<>|]+', " ", text).strip()))
        self._show_target()

    def _auto_target(self, attr: str) -> str:
        """A pasta ou o nome que o vídeo teria sem nada editado à mão."""
        ep = self.current
        auto = self.planned_output(Episode(ep.pair, ep.info, ident=ep.ident, work=ep.work, sources=ep.sources))
        return str(auto.parent) if attr == "custom_dir" else auto.stem

    def _typing_target(self, attr: str, text: str):
        """Enquanto digita, a opção da saída já mostra que este vídeo ficou personalizado."""
        if self.current is not None and self.current.info is not None:
            box = self.out_mode if attr == "custom_dir" else self.name_mode
            box.show_manual(text.strip() not in ("", self._auto_target(attr)))

    def _forget_edit(self, attr: str):
        if self.current is not None:
            setattr(self.current, attr, "")

    def _reset_target(self):
        if self.current is not None:
            self.current.custom_dir = self.current.custom_name = ""
            self._show_target()

    # ---------------------------------------------------------------- metadados (TMDB)

    def fetch_metadata(self, forced: dict | None = None, eps: list | None = None):
        client = tmdb_client(self.settings)
        if client is None or self.busy():
            return
        groups: dict = {}
        for ep in eps or self.episodes:
            if ep.ident is None:
                continue
            if forced is None and ep.work is not None:
                continue
            k = (ep.ident.kind, ep.ident.title.lower()) if ep.ident.kind == "serie" else ("filme", id(ep))
            groups.setdefault(k, []).append(ep)
        if not groups:
            return
        self.meta_state = tr("Buscando no TMDB…")
        worker = MetadataWorker(client, list(groups.values()), forced)
        self._spawn(worker, self._metadata_finished, done=self._metadata_done)

    def _metadata_done(self, eps, work, episodes, poster, error, keys=None):
        for ep in eps:
            if ep not in self.episodes:
                continue
            if work is None:
                ep.status_tip = f"TMDB: {error}"
                continue
            ep.work, ep.poster, ep.dub = work, poster, None
            if work.kind == "filme" and ep.pair.key is not None:
                ep.pair = Pair(ep.pair.video, None, ep.pair.subtitles)      # era filme: o "episódio" era outro número
            ep.ident = Identity(work.kind, work.title, work.year or ep.ident.year, work.id)
            unsure = bool(keys) and id(ep) in keys and keys[id(ep)] is None
            if keys and keys.get(id(ep)) is not None:
                if ep.pair.key.season is not None and keys[id(ep)] != ep.pair.key:
                    ep.renumbered = (tr("No arquivo é {0}; o TMDB (e o Jellyfin) numera {1}, porque junta ou divide as temporadas de outro "
                                        "jeito.",
                                        ep.pair.key.label(), keys[id(ep)].label()))
                ep.pair = Pair(ep.pair.video, keys[id(ep)], ep.pair.subtitles)
            ep.not_found = ""
            if ep.pair.key:
                ep.ep_info = episodes.get((ep.pair.key.season or 1, ep.pair.key.episode))
                counts = {n: c for n, _, c in work.season_list}
                k = ep.pair.key
                if ep.ep_info is None and work.kind == "serie" and counts and k.episode > counts.get(k.season or 1, 0):
                    have = counts.get(k.season or 1, 0)
                    ep.not_found = (tr("{0} não existe no TMDB", EpisodeKey(k.season or 1, k.episode).label())
                                    + (tr(" (a temporada {0} vai até o {1})", k.season or 1, have) if have else
                                       tr(" (lá a série tem {0} temporada{1})", len(counts), plural_s(len(counts))))
                                    + tr(": confira o número"))
            if unsure and not ep.not_found:
                ep.not_found = (tr("o nome não diz a temporada (a série tem {0}): ficou na 1. Se não for, botão direito → Mudar a temporada…",
                                   len(work.season_list)))
            self._render(ep)
        self.meta_state = "" if work else f"TMDB: {error}"
        if self.current in eps:
            self._show_info()
            self._show_target()
            if self.current.tracks is not None:
                self._name_tracks(self.current)          # a temporada pode ter vindo agora do TMDB: "E31" → "S05E31"
        self.name_changed.emit()

    def _metadata_finished(self):
        self.meta_state = ""
        self._show_info()
        self._offer_choices()
        self._want_dubs()

    # ---------------------------------------------------------------- escolhas de faixas da série (choices.py)

    def _choices_for(self, eps: list) -> list[tuple]:
        """[(vídeo, faixas como ficariam)] dos que mudariam com o que foi escolhido antes nesta série."""
        if self.in_place:                                   # Verificar: ali só se corrige o que ele achou
            return []
        eps = [ep for ep in eps if ep.tracks and ep.info and not ep.done_output and ep in self.episodes]
        new = choices.propose(choices.store_path(self.settings), [(ep.ident, ep.tracks) for ep in eps])
        return [(ep, tracks) for ep, tracks in zip(eps, new) if tracks is not None]

    def _offer_choices(self):
        """Ao abrir: a pessoa já escolheu faixas para esta série? Oferece repetir, uma vez por vídeo em cada aba."""
        if not config.remember_choices(self.settings):
            return
        fresh = [ep for ep in self.episodes if ep.ident and ep.pair.video not in self.choices_offered]
        found = self._choices_for(fresh)
        if not found:
            return
        titles = list(dict.fromkeys(ep.ident.title for ep, _ in found))
        self.choices_offered.update(ep.pair.video for ep in fresh)
        names = tr(" e ").join(f"“{t}”" for t in titles) if len(titles) < 3 else tr("{0} séries", len(titles))
        self.say(tr("Você já escolheu as faixas de {0} antes. Repetir em {1}?", names, many_videos(len(found))), "info",
                 [(tr("Repetir as escolhas"), lambda: self.repeat_choices([ep for ep, _ in found]))])

    def repeat_choices(self, eps: list):
        if self.busy_muxing():
            self.hint.setText(tr("Espere terminar o processamento desta aba."))
            return
        found = self._choices_for(eps)
        if not found:
            self.hint.setText(tr("As faixas já estão como você escolheu antes."))
            return
        before = [(ep, [clone(t) for t in ep.tracks], ep.checked) for ep, _ in found]
        for ep, tracks in found:
            choices.put(ep.tracks, tracks)
            self._mark(ep, True)
        self._show_tracks()

        def undo():
            for ep, tracks, checked in before:
                if ep in self.episodes and not ep.done_output:
                    choices.put(ep.tracks, tracks)
                    self._mark(ep, checked)
            self._show_tracks()
        self.say(tr("Escolhas repetidas em {0}. Confira as faixas antes de processar.", many_videos(len(found))), "positive", [(tr("Desfazer"), undo)])

    def identify_dialog(self):
        ep = self.current
        client = tmdb_client(self.settings)
        if ep is None or ep.ident is None or client is None:
            return
        from .library import guess_year, movie_title, show_title, show_year
        video, k = ep.pair.video, ep.pair.key
        year = guess_year(video.stem, video.parent.name)
        guesses = {"filme": movie_title(video) + (f" {year}" if year else ""),
                   "serie": show_title(video) + (f" {show_year(video)}" if show_year(video) else "")}
        dlg = IdentifyDialog(self, client, ep.ident, guesses)
        if dlg.exec() != QDialog.Accepted or dlg.chosen() is None:
            return
        kind, wid = dlg.chosen()
        if kind == "filme" and ep.pair.key is not None:
            # O número que parecia episódio era outra coisa ("6CH", número de quem subiu): sem ele, nada de
            # temporada, pasta Season ou busca de legenda por episódio.
            ep.pair = Pair(ep.pair.video, None, ep.pair.subtitles)
        if ep.ident.kind == "serie" and kind == "serie":
            same = [e for e in self.episodes if e.ident and e.ident.kind == "serie"
                    and e.ident.title.lower() == ep.ident.title.lower()]
        else:
            same = [ep]
        for e in same:
            e.ident = Identity(kind, e.ident.title, e.ident.year)
            e.work = e.ep_info = e.poster = None
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        self.fetch_metadata({id(same[0]): wid}, same)

    def _episode_menu(self, pos):
        m = QMenu(self)
        m.addAction(QIcon.fromTheme("folder-open"), tr("Abrir pasta…"), self.open_folder)
        m.addAction(QIcon.fromTheme("folder-new", QIcon.fromTheme("folder-open")), tr("Abrir várias pastas…"),
                    self.open_folders)
        m.addAction(QIcon.fromTheme("list-add"), tr("Adicionar arquivos…"), self.open_files)
        sel = self._selected_episodes()
        if sel:
            m.addSeparator()
            ready = [ep for ep in sel if ep.tracks is not None and ep.info]
            if len(sel) == 1 and ready:
                m.addAction(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")),
                            tr("Adicionar legenda a “{0}”…", sel[0].pair.video.name), self.add_subtitle_dialog)
            n = f" ({len(sel)})" if len(sel) > 1 else ""
            m.addAction(QIcon.fromTheme("checkbox"), tr("Marcar para processar") + n,
                        lambda: [self._mark(ep, True) for ep in sel])
            m.addAction(tr("Não processar") + n, lambda: [self._mark(ep, False) for ep in sel])
            if ready:
                m.addAction(QIcon.fromTheme("edit-find", QIcon.fromTheme("search")),
                            tr("Buscar legendas na internet") + n + "…", lambda: self.search_online(ready))
                m.addAction(QIcon.fromTheme("chronometer", QIcon.fromTheme("player-time")),
                            tr("Sincronizar legendas automaticamente") + n, lambda: self.auto_sync_new(ready))
                m.addAction(QIcon.fromTheme("audio-input-microphone", QIcon.fromTheme("media-record")),
                            tr("Gerar legenda em {0} pelo áudio", in_text(translate.goal())) + n,
                            lambda: self.transcribe(ready, then_translate=True))
                m.addAction(tr("Gerar legenda pelo áudio, na língua falada") + n, lambda: self.transcribe(ready))
                m.addAction(QIcon.fromTheme("translate", QIcon.fromTheme("preferences-desktop-locale")),
                            tr("Traduzir legenda para {0}", in_text(translate.goal())) + n, lambda: self.translate(ready))
                if any(is_pgs(t) for ep in ready for t in ep.tracks):
                    m.addAction(QIcon.fromTheme("text-x-generic"), tr("Transformar legenda de imagem em texto (SRT)") + n,
                                lambda: self.read_images(ready))
            known = [ep for ep in sel if ep.ident and ep.ident.tmdb_id]
            if known:
                m.addAction(QIcon.fromTheme("document-save"), tr("Gravar o código da obra (.nfo)") + (f" ({len(known)})" if len(known) > 1 else ""),
                            lambda: self.write_nfo(known))
            done = [ep.done_id for ep in sel if ep.done_output and ep.done_id]
            if done:
                m.addAction(QIcon.fromTheme("edit-undo"), tr("Desfazer o processamento") + (f" ({len(done)})" if len(done) > 1 else "") + "…",
                            lambda: self.history_wanted.emit(done))
            series = [ep for ep in sel if ep.pair.key is not None]
            if series:
                m.addAction(QIcon.fromTheme("edit-rename"), tr("Mudar a temporada") + (f" ({len(series)})" if len(series) > 1 else "") + "…",
                            lambda: self._fix_season(series))
            dubbed = [ep for ep in sel if self._can_join(ep)]
            if dubbed:
                m.addAction(QIcon.fromTheme("list-add"), tr("Juntar a dublagem") + (f" ({len(dubbed)})" if len(dubbed) > 1 else ""),
                            lambda: self.join_dubs(dubbed))
            again = self._choices_for(ready)
            if again:
                m.addAction(QIcon.fromTheme("edit-copy"), tr("Repetir as escolhas de faixas desta série")
                            + (f" ({len(again)})" if len(again) > 1 else ""), lambda: self.repeat_choices([ep for ep, _ in again]))
            if ready:
                m.addAction(QIcon.fromTheme("checkbox"), tr("Verificar legendas") + n, lambda: self.check_here(ready))
            m.addAction(tr("Verificar e corrigir no lugar, em outra aba") + n + "…",
                        lambda: self.check_wanted.emit([ep.pair.video for ep in sel]))
            m.addAction(QIcon.fromTheme("list-remove"), tr("Tirar da lista") + n, lambda: self.remove_episodes(sel))
            m.addSeparator()
            m.addAction(QIcon.fromTheme("document-open-folder"), tr("Abrir a pasta do vídeo"),
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(sel[0].pair.video.parent))))
        if self.episodes:
            m.addSeparator()
            m.addAction(tr("Marcar todos"), lambda: [self._mark(ep, True) for ep in self.episodes])
            m.addAction(tr("Desmarcar todos"), lambda: [self._mark(ep, False) for ep in self.episodes])
            m.addAction(QIcon.fromTheme("edit-clear-all"), tr("Limpar a lista"), self.ask_clear)
        busy = self.busy_muxing()
        for a in m.actions():
            a.setEnabled(not busy or a.text().startswith(tr("Abrir a pasta")))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def remove_episodes(self, eps):
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        for ep in eps:
            if ep in self.episodes:
                self.episodes.remove(ep)
        self._drop_ai(eps)
        row = min((ep.row for ep in eps), default=0)
        gone = self.current in eps
        self._render_all()
        if gone:                        # escolhe o vizinho; sem nenhum, faixas e informações ficam vazias
            row = min(row, len(self.episodes) - 1)
            blocked = self.table.blockSignals(True)
            self.table.clearSelection()
            if row >= 0:
                self.table.selectRow(row)
            self.table.blockSignals(blocked)
            self._select(row)
        self.sources = [x for x in self.sources if any(str(e.pair.video).startswith(x) for e in self.episodes)]
        self._hint()
        self._refresh_busy()
        self.name_changed.emit()

    def _drop_ai(self, eps):
        """Vídeos que saíram da lista: a tradução/transcrição deles não continua."""
        for lane in (self.ai, self.auto):
            if lane.running():
                lane.worker.dropped |= {id(ep) for ep in eps}
        self.ai_queue = [(left, start) for jobs, start in self.ai_queue if (left := [j for j in jobs if j[0] in self.episodes])]

    # ---------------------------------------------------------------- faixas do episódio

    def _refresh_tracks(self, ep: Episode):
        """Uma tarefa mudou as faixas: redesenha sem perder a linha escolhida nem o nome que está sendo digitado."""
        if ep is not self.current:
            return
        typing = QApplication.focusWidget()
        if isinstance(typing, QLineEdit) and self.tracks.isAncestorOf(typing):
            typing.editingFinished.emit()
        self._rebuild_tracks()
        self.info._show_dub(ep)                    # entrou (ou se descobriu) um áudio no idioma principal

    def _show_tracks(self):
        ep = self.current
        # o mesmo vídeo redesenhado (marcou uma caixa, trocou o idioma…): a rolagem fica onde estava
        same = ep is not None and getattr(self, "_tracks_of", None) is ep
        where = (self.tracks.verticalScrollBar().value(), self.tracks.horizontalScrollBar().value()) if same else None
        self._tracks_of = ep
        if self.message_of is not None and self.message_of is not ep:
            self.message_of = None
            self.message.hide()
        self.tracks.clearSpans()
        self.tracks.setRowCount(0)
        if ep is None:
            self._tracks_title(tr("Faixas — escolha um vídeo na lista"))
        elif ep.tracks is None:
            self._tracks_title(tr("Faixas de {0} — lendo o arquivo…", ep.pair.video.name))
        else:
            self._name_tracks(ep)
            first = self._first_track()
            self.tracks.setRowCount(first + len(ep.tracks) + bool(ep.marks))
            for r, info in enumerate(ep.pictures):
                self._picture_row(r, info)
            for r, t in enumerate(ep.tracks):
                self._track_row(first + r, t)
            if ep.marks:
                self._chapters_row(first + len(ep.tracks))
            self.fit_timer.start()      # depois que as outras colunas se ajustam
            if where is not None:
                self._scroll_tracks(where)
                QTimer.singleShot(0, lambda w=where, e=ep: self._tracks_of is e and self._scroll_tracks(w))
        self.split_timer.start()
        self._update_buttons()

    def _scroll_tracks(self, where):
        self.tracks.verticalScrollBar().setValue(where[0])
        self.tracks.horizontalScrollBar().setValue(where[1])

    # as primeiras linhas são os vídeos (de onde vem a imagem); depois vêm os áudios e as legendas de ep.tracks
    def _first_track(self) -> int:
        ep = self.current
        return len(ep.pictures) if ep is not None and ep.tracks is not None else 0

    def _picture_at(self, r: int) -> MediaInfo | None:
        return self.current.pictures[r] if 0 <= r < self._first_track() else None

    def _track_at(self, r: int) -> Track | None:
        k = r - self._first_track()
        return self.current.tracks[k] if self.current is not None and 0 <= k < len(self.current.tracks or []) else None

    def _select_track(self, t: Track):
        self.tracks.selectRow(self._first_track() + next(i for i, o in enumerate(self.current.tracks) if o is t))

    def _kind_text(self, t: Track) -> str:
        """Com mais de um vídeo, diz de qual deles é a faixa."""
        ep, name = self.current, tr("Áudio") if t.kind == "audio" else tr("Legenda")
        if len(ep.pictures) > 1 and (t.donor or not t.external):
            source = ep.origin_name(t.donor or ep.info)
            if source.startswith(tr("vídeo")):
                return f"{name} · {source}"
        return name + (" +" if t.external else "")

    def _picture_row(self, r: int, info: MediaInfo):
        ep = self.current
        several, used = len(ep.pictures) > 1, info is ep.info
        pick = QRadioButton()
        pick.setAutoExclusive(False)
        pick.setChecked(used)
        pick.setAccessibleName(tr("Usar a imagem de {0}", info.path.name))
        pick.setToolTip(tr("A imagem do vídeo novo é a deste arquivo") if used else tr("Usar a imagem deste arquivo: as faixas são acertadas para ela"))
        pick.clicked.connect(lambda _=False, i=info, w=pick: (w.setChecked(i is ep.info), self.use_picture(ep, i)))
        v = info.videos[0]
        about, tip = video_format(info)
        container, codec, size = about.split(" · ")
        kind = QTableWidgetItem(QIcon.fromTheme("video-x-generic"), tr("Vídeo {0}", r + 1) if several else tr("Vídeo"))
        kind.setToolTip(str(info.path))
        fmt = QTableWidgetItem(codec)
        name = Elided()
        name.setText(f"{info.path.name}  ·  {container}  ·  {size}  ·  {tip}" + (decimal(tr("  ·  {0:g} quadros/s", v.fps)) if v.fps else ""))
        name.setToolTip(str(info.path))
        name.setContentsMargins(6, 0, 6, 0)
        for c, it in ((T_KIND, kind), (T_FMT, fmt)):
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if not used:
                it.setForeground(self.palette().placeholderText())
            self.tracks.setItem(r, c, it)
        name.setEnabled(used)
        self.tracks.setCellWidget(r, T_KEEP, centered(pick))
        self.tracks.setSpan(r, T_TITLE, 1, T_PREVIEW - T_TITLE)
        self.tracks.setCellWidget(r, T_TITLE, name)
        play = QToolButton()
        play.setAutoRaise(True)
        play.setIcon(QIcon.fromTheme("media-playback-start"))
        play.setToolTip(tr("Abrir este vídeo no seu player"))
        play.clicked.connect(lambda _=False, i=info: QDesktopServices.openUrl(QUrl.fromLocalFile(str(i.path))))
        self.tracks.setCellWidget(r, T_PREVIEW, centered(play))

    def _chapters_at(self, r: int) -> bool:
        """A última linha, só quando o vídeo da imagem tem capítulos."""
        ep = self.current
        return ep is not None and ep.tracks is not None and bool(ep.marks) and r == self._first_track() + len(ep.tracks)

    def _chapters_row(self, r: int):
        ep = self.current
        marks = ep.marks
        keep = QCheckBox()
        keep.setChecked(ep.chapters)
        keep.setAccessibleName(tr("Manter os capítulos"))
        keep.setToolTip(tr("Capítulos: os pontos para pular de cena no player.\nDesmarcado, o vídeo novo sai sem eles."))
        keep.toggled.connect(lambda on: self.keep_chapters([ep], on))
        kind = QTableWidgetItem(QIcon.fromTheme("view-list-details"), tr("Capítulos"))
        fmt = QTableWidgetItem(str(len(marks)))
        named = any(name for _, name in marks)
        text = [f"{clock(at)} {name}".strip() for at, name in marks]
        full = "\n".join(text[:40]) + (tr("\n…") if len(text) > 40 else "")
        name = Elided()
        name.setText(many(len(marks), tr("capítulo"), tr("capítulos")) + ("" if named else tr(", sem nome")) + (tr(", editados") if ep.edited_marks is not None else "") + "  ·  " + "  ·  ".join(text))
        name.setToolTip(full)
        name.setContentsMargins(6, 0, 6, 0)
        name.setEnabled(ep.chapters)
        for c, it in ((T_KIND, kind), (T_FMT, fmt)):
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            it.setToolTip(full)
            if not ep.chapters:
                it.setForeground(self.palette().placeholderText())
            self.tracks.setItem(r, c, it)
        self.tracks.setCellWidget(r, T_KEEP, centered(keep))
        self.tracks.setSpan(r, T_TITLE, 1, T_PREVIEW - T_TITLE)
        self.tracks.setCellWidget(r, T_TITLE, name)
        edit = QToolButton()
        edit.setAutoRaise(True)
        edit.setIcon(QIcon.fromTheme("document-edit"))
        edit.setToolTip(tr("Editar os capítulos: nomes e tempos"))
        edit.clicked.connect(lambda: self.edit_chapters(ep))
        self.tracks.setCellWidget(r, T_PREVIEW, centered(edit))

    def edit_chapters(self, ep: Episode):
        if ep.info is None or self.busy_muxing():
            return
        others = [o for o in self.episodes if o is not ep and o.info is not None and o.marks]
        look = lambda at: self.sneak_peek(at / max(ep.info.duration, 1))     # noqa: E731
        dlg = ChaptersDialog(self, ep.pair.video.name, ep.marks, ep.info.chapters, ep.info.duration, len(others), look)
        if dlg.exec() != QDialog.Accepted:
            return
        self._set_marks(ep, dlg.marks())
        if dlg.all.isChecked():
            names, n = dlg.changes(), 0
            for o in others:
                n += self._set_marks(o, chapters.renamed(o.marks, names, dlg.translated))
            self.hint.setText(tr("Nomes dos capítulos trocados em mais {0}.", many_videos(n)) if n else tr("Nenhum outro vídeo tem capítulos com esses nomes."))
        self._rebuild_tracks()
        self._refresh_marks()

    # ---------------------------------------------------------------- editor de falas (subedit.py)

    def edit_lines(self, ep: Episode, t: Track):
        """Lê a legenda sem prender a janela (num MP4 é preciso ler o arquivo todo) e abre o editor."""
        if ep.info is None or self.busy_muxing() or self.opening_lines is not None:
            return
        folder, info = config.subtitles_dir(self.settings, "geradas"), ep.info
        mine = {o.path for o in ep.tracks if o.external}

        def read():
            doc = subedit.open_track(info, t)
            return doc, None if subedit.is_copy(t.path) else subedit.earlier_copy(folder, ep.pair.video, doc, mine)
        self.hint.setText(tr("Abrindo as falas…"))
        self.opening_lines = (ep, t)
        self.lines_reader = Check(read)
        self.lines_reader.result.connect(self._lines_read)
        self.lines_reader.start()

    def _lines_read(self, out):
        (ep, t), self.opening_lines = self.opening_lines, None
        self.hint.setText("")
        if ep not in self.episodes or not any(o is t for o in ep.tracks or []) or self.busy_muxing():
            return
        if isinstance(out, Exception):
            self.say(tr("Não deu para abrir as falas: {0}", out), "error", tracks=True)
            return
        doc, old = out
        dest = {"path": t.path if subedit.is_copy(t.path) else None, "track": t if subedit.is_copy(t.path) else None}
        if old is not None:
            when = datetime.fromtimestamp(old[0].stat().st_mtime) if old[0].exists() else None
            box = QMessageBox(QMessageBox.Question, tr("Continuar a edição?"), tr("Você já editou esta legenda"), QMessageBox.NoButton, self)
            box.setInformativeText(tr("A cópia editada{0} ainda está guardada.", when.strftime(tr(' em %d/%m/%Y às %H:%M')) if when else ''))
            go_on = box.addButton(tr("Continuar dela"), QMessageBox.AcceptRole)
            box.addButton(tr("Começar da original"), QMessageBox.ActionRole)
            cancel = box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is go_on:
                doc = old[1]
                dest["path"] = old[0]
                dest["track"] = self._use_edited(ep, t, old[0])
            elif box.clickedButton() in (cancel, None):
                return

        def save(new):
            path = dest["path"] or subedit.new_copy(config.subtitles_dir(self.settings, "geradas"), ep.pair.video, transcript_code(t.language), new.ext)
            new.save(path)
            dest["path"] = path
            if dest["track"] is None:
                dest["track"] = self._use_edited(ep, t, path)
            else:                                    # os tempos gravados já são os do vídeo
                dest["track"].offset, dest["track"].scale, dest["track"].segments = 0.0, 1.0, ()
                self._lines_changed(ep)
        audios = [a for a in ep.tracks if a.kind == "audio" and a.keep]
        others = [(f"{o.final_title() or language_name(o.language)} ({o.describe_format()})", lambda o=o: subedit.lines_of(ep.info, o))
                  for o in ep.tracks if o.kind == "subtitle" and o is not t and o is not dest["track"] and (not o.image or is_pgs(o))]
        if dest["track"] is not None and dest["track"] is not t:
            others.insert(0, (tr("A original"), lambda: subedit.lines_of(ep.info, t)))
        name = f"{t.final_title() or language_name(t.language)} · {ep.pair.video.name}"
        dlg = LinesEditor(self, name, doc, ep.info, next((a for a in audios if a.default), audios[0] if audios else None), save, others,
                          lambda at, now: self._peek_lines(ep, at, now, dlg))
        dlg.exec()
        dlg.deleteLater()

    def _use_edited(self, ep: Episode, source: Track, path: Path) -> Track:
        """A cópia corrigida entra logo abaixo da original e assume o lugar dela."""
        new = Track("subtitle", path=path, codec=path.suffix.lower().lstrip("."), language=source.language, title=source.title, default=source.default,
                    forced=source.forced, sdh=source.sdh, keep=True, edited=source)
        ep.tracks.insert(next(i for i, o in enumerate(ep.tracks) if o is source) + 1, new)
        source.keep = source.default = False
        logbook.hide_files([path])
        self._lines_changed(ep)
        if ep is self.current:
            self._select_track(new)
        return new

    def _lines_changed(self, ep: Episode):
        self._mark(ep)
        self._refresh_tracks(ep)

    def drop_edited(self, ep: Episode, t: Track):
        """Volta à original; a cópia fica guardada e o editor oferece continuar dela."""
        old = t.edited
        old.keep, old.default = t.keep, t.default
        ep.tracks[:] = [o for o in ep.tracks if o is not t]
        self._lines_changed(ep)
        if ep is self.current:
            self._select_track(old)
        self.hint.setText(tr("Legenda original de volta. A editada continua guardada: “Editar as falas…” oferece continuar dela."))

    def _peek_lines(self, ep: Episode, at: float, doc, parent):
        """Um trecho no player com as falas como estão no editor, salvas ou não."""
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "amostras"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        error = None
        try:
            now = folder / f"falas{doc.ext}"
            doc.save(now)
            clip = video_clip(ep.info, ep.tracks, Track("subtitle", path=now, codec=doc.ext[1:]), folder, max(0.0, at - 3))
        except Exception as e:  # noqa: BLE001 — mostra o erro e segue
            logbook.problem("amostra", e)
            error = e
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.warning(parent, tr("Não deu para abrir o trecho"), str(error))
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(clip)))

    def _set_marks(self, ep: Episode, marks: list) -> bool:
        if marks == ep.marks:
            return False
        ep.edited_marks = None if marks == ep.info.chapters else marks
        ep.chapters = True
        self._mark(ep, not (self.in_place and ep is not self.current and self.fix_state(ep)[1]))
        return True

    def keep_chapters(self, eps: list[Episode], on: bool):
        """Leva ou não os capítulos para o arquivo novo; só mexe em quem tem."""
        changed = [ep for ep in eps if ep.info is not None and ep.marks and ep.chapters != on]
        for ep in changed:
            ep.chapters = on
            self._mark(ep, not (self.in_place and ep is not self.current and self.fix_state(ep)[1]))
        if changed:
            self._rebuild_tracks()
            self._refresh_marks()
            if len(eps) > 1:
                self.hint.setText(tr("Capítulos {0} {1}.", tr('mantidos em') if on else tr('removidos de'), many_videos(len(changed))))

    def _track_row(self, r: int, t: Track):
        keep = QCheckBox()
        keep.setChecked(t.keep)
        keep.toggled.connect(lambda on, t=t: self._edit(t, keep=on))
        kind = QTableWidgetItem(QIcon.fromTheme("audio-volume-high") if t.kind == "audio" else QIcon.fromTheme(
            "media-view-subtitles-symbolic", QIcon.fromTheme("add-subtitle")),
                                self._kind_text(t))
        kind.setToolTip(tr("de outro vídeo: {0}", t.donor.path) if t.donor else tr("de arquivo: {0}", t.path) if t.external else tr("faixa que já está dentro do vídeo"))
        fmt = QTableWidgetItem(t.describe_format())
        lang = QComboBox()
        lang.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        lang.setMinimumContentsLength(self._lang_chars())
        for k, label in LANG_CHOICES:
            short = naming.title_name(k) or label
            lang.addItem(f"{flag(k)}  {short}" if flag(k) not in ("?", k) else short, k)
            lang.setItemData(lang.count() - 1, label, Qt.ToolTipRole)
        if lang.findData(t.language) < 0:
            label = f"{language_name(t.language)} ({t.language})" if language_name(t.language) != t.language \
                else t.language
            lang.addItem(f"{flag(t.language)}  {label}" if flag(t.language) != t.language else label, t.language)
        lang.setCurrentIndex(lang.findData(t.language))
        no_wheel(lang)
        lang.currentIndexChanged.connect(lambda _i, t=t, w=lang: self._edit(t, language=w.currentData()))
        title = QLineEdit(t.title)
        title.setPlaceholderText(t.auto_title() or tr("(sem nome)"))       # sem nome = vai com o nome do idioma
        if t.orig_title and t.title != t.orig_title:
            title.setToolTip(tr("No arquivo: {0}", t.orig_title))
        title.editingFinished.connect(lambda t=t, w=title: self._edit(t, title=w.text().strip()))
        dflt = QCheckBox()
        dflt.setChecked(t.default)
        dflt.toggled.connect(lambda on, t=t: self._edit(t, default=on))
        frc = QCheckBox()
        frc.setChecked(t.forced)
        frc.toggled.connect(lambda on, t=t: self._edit(t, forced=on))
        for c, it in ((T_KIND, kind), (T_FMT, fmt)):
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if not t.keep:
                it.setForeground(self.palette().placeholderText())
            self.tracks.setItem(r, c, it)
        self.tracks.setCellWidget(r, T_KEEP, centered(keep))
        self.tracks.setCellWidget(r, T_LANG, lang)
        self.tracks.setCellWidget(r, T_TITLE, title)
        self.tracks.setCellWidget(r, T_DEFAULT, centered(dflt))
        self.tracks.setCellWidget(r, T_FORCED, centered(frc))
        sync_box = None
        audio = t.kind == "audio"
        if not audio or t.donor or sum(x.kind == "audio" for x in self.current.tracks) > 1:
            sync_box = QWidget()
            sl = QHBoxLayout(sync_box)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(2)
            sync = QDoubleSpinBox()
            sync.setObjectName("sync")
            no_wheel(sync)
            sync.setRange(-600, 600)
            sync.setDecimals(2)
            sync.setSingleStep(0.1)
            sync.setSuffix(tr(" s"))
            sync.setValue(t.offset)
            tip = tr("+ atrasa o áudio (toca depois) · − adianta") if audio else tr("+ atrasa a legenda (aparece depois) · − adianta")
            if t.scale != 1:
                tip += tr("\nCom correção de taxa de quadros (×{0:.4f}), achada pela sincronia automática.", t.scale)
                sync.setPrefix(tr("fps "))
            if t.segments and t.donor:
                tip = (tr("Veio de uma versão com outras cenas: ajustado em {0} trechos.\nO número aqui soma em todos os trechos: ",
                          sum(o is not None for _, o in t.segments)) + tip)
                sync.setPrefix("✂ ")
            elif t.segments:
                cuts = sum(1 for _, o in t.segments if o is None)
                tip = (tr("Sincronizada por trechos ({0} pontos com cenas que este vídeo não tem).\nO número aqui soma em todos os trechos: ",
                          cuts) + tip)
                sync.setPrefix("✂ ")
            sync.setToolTip(tip)
            sync.valueChanged.connect(lambda v, t=t: self._edit(t, offset=round(v, 3)))
            auto = QToolButton()
            auto.setText(tr("Auto"))
            auto.setAutoRaise(True)
            auto.setToolTip(tr("Sincronizar sozinho: compara as falas com o áudio do vídeo\n"
                            "(ou com outra legenda que já está nele). Leva alguns segundos.") if not audio else
                            tr("Sincronizar sozinho: compara a música e os efeitos deste áudio com os do áudio principal do vídeo,\n"
                            "mesmo em outro idioma. Leva alguns segundos."))
            auto.setEnabled(not t.image)
            auto.clicked.connect(lambda _=False, t=t: self.auto_sync(t))
            sl.addWidget(sync, 1)
            sl.addWidget(auto)
            self.tracks.setCellWidget(r, T_SYNC, sync_box)
        prev = QToolButton()
        prev.setAutoRaise(True)
        if t.kind == "audio":
            prev.setIcon(QIcon.fromTheme("media-playback-start"))
            prev.setToolTip(tr("Ouvir 20 s desta faixa no seu player"))
        else:
            prev.setIcon(QIcon.fromTheme("document-preview", QIcon.fromTheme("view-preview")))
            prev.setToolTip(tr("Ver as primeiras falas desta legenda"))
            prev.setEnabled(not t.image or is_pgs(t))
        prev.clicked.connect(lambda _=False, t=t: self.preview(t))
        self.tracks.setCellWidget(r, T_PREVIEW, centered(prev))
        for w in (lang, title, dflt, frc, sync_box):
            if w is not None:
                w.setEnabled(t.keep)

    def _track_menu(self, pos):
        ep = self.current
        if ep is None or ep.tracks is None or self.busy_muxing():
            return
        r = self.tracks.rowAt(pos.y())
        t, picture = self._track_at(r), self._picture_at(r)
        m = QMenu(self)
        if picture is not None:
            self.tracks.selectRow(r)
            if picture is not ep.info:
                m.addAction(QIcon.fromTheme("video-x-generic"), tr("Usar esta imagem"), lambda: self.use_picture(ep, picture))
            m.addAction(QIcon.fromTheme("media-playback-start"), tr("Abrir este vídeo no player"),
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(picture.path))))
            if self._can_drop(ep, picture):
                m.addAction(QIcon.fromTheme("list-remove"), tr("Tirar este vídeo e as faixas dele"), lambda: self.drop_source(ep, picture))
            m.addSeparator()
        if self._chapters_at(r):
            self.tracks.selectRow(r)
            on, verb = not ep.chapters, tr("Remover") if ep.chapters else tr("Manter")
            icon = QIcon.fromTheme("list-remove" if ep.chapters else "edit-undo")
            m.addAction(QIcon.fromTheme("document-edit"), tr("Editar os capítulos…"), lambda: self.edit_chapters(ep))
            m.addAction(icon, tr("{0} os capítulos", verb), lambda: self.keep_chapters([ep], on))
            if len(self.episodes) > 1:
                m.addAction(tr("{0} os capítulos de todos os vídeos da aba", verb), lambda: self.keep_chapters(self.episodes, on))
            m.addSeparator()
        if t is not None:
            self.tracks.selectRow(r)
            if is_pgs(t):
                m.addAction(QIcon.fromTheme("text-x-generic"), tr("Transformar em texto (SRT)"), lambda: self.read_images([ep], source=t))
                if len(self.episodes) > 1:
                    m.addAction(tr("Transformar em texto as legendas de imagem de todos os vídeos da aba"), lambda: self.read_images(self.episodes))
            if t.kind == "subtitle" and t.image and not translate.in_goal(t.language):
                m.addAction(QIcon.fromTheme("translate", QIcon.fromTheme("preferences-desktop-locale")),
                            tr("Ler esta legenda de imagem e traduzir para {0}", in_text(translate.goal())),
                            lambda: self.translate([ep], source=t))
            if t.kind == "subtitle" and not t.image:
                m.addAction(QIcon.fromTheme("document-edit"), tr("Editar as falas…"), lambda: self.edit_lines(ep, t))
                if t.edited is not None and any(o is t.edited for o in ep.tracks):
                    m.addAction(QIcon.fromTheme("edit-undo"), tr("Voltar à legenda original"), lambda: self.drop_edited(ep, t))
                m.addAction(QIcon.fromTheme("chronometer", QIcon.fromTheme("player-time")),
                            tr("Sincronizar automaticamente"), lambda: self.auto_sync(t))
                if len(self.episodes) > 1:
                    m.addAction(tr("Sincronizar esta legenda em todos os vídeos da aba"), lambda: self.auto_sync_all(t))
                if t.retimed:
                    m.addAction(tr("Zerar a sincronia"), lambda: self._edit(t, offset=0.0, scale=1.0, segments=()))
                if not translate.in_goal(t.language):
                    m.addAction(QIcon.fromTheme("translate", QIcon.fromTheme("preferences-desktop-locale")),
                                tr("Traduzir esta legenda para {0}", in_text(translate.goal())), lambda: self.translate([ep], source=t))
            if t.kind == "audio" and (t.donor or sum(x.kind == "audio" for x in ep.tracks) > 1):
                m.addAction(QIcon.fromTheme("chronometer", QIcon.fromTheme("player-time")),
                            tr("Sincronizar este áudio com o vídeo"), lambda: self.auto_sync(t))
                if t.retimed:
                    m.addAction(tr("Zerar a sincronia"), lambda: self._edit(t, offset=0.0, scale=1.0, segments=()))
            if t.kind == "audio" and not t.donor:
                m.addAction(QIcon.fromTheme("audio-input-microphone", QIcon.fromTheme("media-record")),
                            tr("Gerar legenda transcrevendo este áudio"), lambda: self.transcribe([ep], audio=t))
                m.addAction(QIcon.fromTheme("preferences-desktop-locale"), tr("Descobrir o idioma deste áudio pelo som"),
                            lambda: self._want_language(ep, [t], asked=True))
                if len(self.episodes) > 1:
                    m.addAction(tr("Descobrir o idioma dos áudios sem idioma de todos os vídeos"), lambda: self.listen_all())
            m.addAction(QIcon.fromTheme("media-playback-start" if t.kind == "audio" else "document-preview"),
                        tr("Ouvir 20 s") if t.kind == "audio" else tr("Ver as primeiras falas"), lambda: self.preview(t))
            m.addSeparator()
            what, trash = tr("este áudio") if t.kind == "audio" else tr("esta legenda"), QIcon.fromTheme("list-remove")
            if t.keep or t.external:
                m.addAction(trash, tr("Remover {0}", what), lambda: self.remove_track(t))
                if len(self.episodes) > 1:
                    m.addAction(tr("Remover {0} de todos os vídeos da aba", what), lambda: self.remove_track_all(t))
            else:
                m.addAction(QIcon.fromTheme("edit-undo"), tr("Manter {0}", what), lambda: self._edit(t, keep=True))
            m.addSeparator()
        m.addAction(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")), tr("Adicionar legenda…"),
                    self.add_subtitle_dialog)
        m.addAction(QIcon.fromTheme("video-x-generic", QIcon.fromTheme("list-add")), tr("Adicionar outro vídeo ou áudio…"), self.add_from_video)
        if not ep.marks:
            m.addAction(QIcon.fromTheme("view-list-details"), tr("Criar capítulos…"), lambda: self.edit_chapters(ep))
        m.addAction(QIcon.fromTheme("languages", QIcon.fromTheme("preferences-desktop-locale")), tr("Manter só alguns idiomas…"),
                    self.keep_languages_dialog)
        m.exec(self.tracks.viewport().mapToGlobal(pos))

    def _edit(self, t: Track, **changes):
        ep = self.current
        if ep is None or ep.tracks is None:
            return
        if all(getattr(t, k) == v for k, v in changes.items()):
            return
        for k, v in changes.items():
            setattr(t, k, v)
        if "offset" in changes:
            t.unsure = False                 # acertada à mão
        rebuild = False
        if changes.get("default"):
            for o in ep.tracks:          # só um padrão por tipo
                if o is not t and o.kind == t.kind and o.default:
                    o.default = False
                    rebuild = True
        if "keep" in changes:
            if t.keep and t.kind == "audio" and self.hint.text() == NO_AUDIO:
                self.hint.setText("")
            if not t.keep and t.default:
                t.default = False
            rebuild = True
        if {"language", "forced", "scale", "segments"} & changes.keys():
            rebuild = True               # atualiza o nome automático / a marca de fps
        self._mark(ep)                   # mexeu num vídeo: ele entra na lista de processamento
        if rebuild:
            self._rebuild_tracks()

    def _rebuild_tracks(self):
        cur = self.tracks.currentRow()
        bar = self.tracks.verticalScrollBar()
        self._show_tracks()
        at = bar.value()
        self.tracks.selectRow(cur)          # selecionar rola até a linha: a rolagem continua onde estava
        bar.setValue(at)

    def keep_languages_dialog(self):
        ep = self.current
        if ep is None or not ep.tracks:
            return
        ready = [e for e in self.episodes if e.tracks]
        dlg = KeepDialog(self, ready, ep)
        if dlg.exec() != QDialog.Accepted:
            return
        targets = ready if dlg.all.isChecked() else [ep]
        audio, subs = dlg.chosen("audio"), dlg.chosen("subtitle")
        notes = []
        for e in targets:
            for n in keep_languages(e.tracks, audio, subs):
                notes.append(f"{e.pair.key.label() if e.pair.key else e.pair.video.name}: {n}")
            self._mark(e)
        self._show_tracks()
        msg = tr("Idiomas aplicados a {0} vídeo{1}.", len(targets), plural_s(len(targets)))
        if notes:
            msg += " " + "; ".join(notes[:3]) + ("…" if len(notes) > 3 else "")
        self.hint.setText(msg)

    def _update_buttons(self):
        ep = self.current
        ready = ep is not None and ep.tracks is not None and ep.info is not None and not self.busy_muxing()
        self.add_sub.setEnabled(ready)
        self.add_other.setEnabled(ready)
        self.keep_btn.setEnabled(ready and bool(ep.tracks))
        self.peek.setEnabled(ready)
        self.open_out.setEnabled(ep is not None and ep.info is not None)
        self._refresh_marks()
        self.apply_all.setEnabled(ready and len(self.episodes) > 1)
        r = self.tracks.currentRow()
        t, picture = self._track_at(r) if ready else None, self._picture_at(r) if ready else None
        self.del_sub.setEnabled(t is not None and t.external or picture is not None and self._can_drop(ep, picture))
        self.up.setEnabled(t is not None)
        self.down.setEnabled(t is not None)

    def add_subtitle_dialog(self):
        ep = self.current
        if ep is None or ep.tracks is None:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, tr("Legendas para {0}", ep.pair.video.name), str(ep.pair.video.parent),
            tr("Legendas (*.srt *.ass *.ssa *.vtt *.sup);;Todos (*)"))
        for f in files:
            self._add_track(ep, Path(host_path(f)), origin=False)
        if files:
            self._mark(ep)
            self._show_tracks()

    def _add_track(self, ep: Episode, path: Path, origin: bool = True, sync: bool = True):
        """sync: pode sincronizar sozinho (não para as que o app fez no tempo do vídeo)."""
        if any(t.path == path for t in ep.tracks):
            return
        # só um padrão: a nova no idioma principal assume
        logbook.hide_files([path])
        t = external_track(path, subtitle_tags(path), origin=origin)
        if takes_over(t, ep.tracks):
            for o in ep.tracks:
                if o.kind == "subtitle":
                    o.default = False
            t.default = True
        ep.tracks.append(t)
        if sync:
            self._want_sync([(ep, t)])

    def attach_subtitles(self, paths):
        """Legendas soltas arrastadas para a janela: casa com os vídeos abertos pelo episódio."""
        pairs = [Pair(ep.pair.video, ep.pair.key) for ep in self.episodes if ep.tracks is not None]
        left = assign(pairs, paths)
        by_video = {ep.pair.video: ep for ep in self.episodes}
        added = 0
        for p in pairs:
            ep = by_video[p.video]
            for s in p.subtitles:
                self._add_track(ep, s.path)
                added += 1
            if p.subtitles:
                self._mark(ep)
        # Uma legenda só que não casou com nada: vai para o vídeo selecionado
        if len(left) == 1 and self.current is not None and self.current.tracks is not None:
            self._add_track(self.current, left[0].path, origin=False)
            self._mark(self.current)
            added += 1
            left = []
        self._show_tracks()
        msg = tr("{0} legenda{1} adicionada{1}.", added, plural_s(added))
        if left:
            msg += tr(" Sem vídeo correspondente: ") + ", ".join(s.path.name for s in left[:5])
        self.hint.setText(msg)

    # faixas de outro vídeo: a dublagem do 720p na imagem 4K

    def add_from_video(self):
        ep = self.current
        if ep is None or ep.tracks is None or ep.info is None:
            return
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        kinds = " ".join(f"*{x}" for x in sorted(naming.VIDEO_EXTS | donor.AUDIO_EXTS))
        start = str(self.settings.value("janela/outro_video", "") or "") or str(ep.pair.video.parent)
        files, _ = QFileDialog.getOpenFileNames(
            self, tr("O outro vídeo (ou a temporada toda: casa pelo episódio)"), start, tr("Vídeos e áudios ({0});;Todos (*)", kinds))
        if files:
            files = [Path(host_path(f)) for f in files]
            self.settings.setValue("janela/outro_video", str(files[0].parent))
            self.bring_from(files)

    def takes_drop(self, pos, window, paths) -> bool:
        """Vídeo, áudio ou pasta com eles, solto em cima das faixas: é para juntar aos vídeos abertos, e não para abrir na lista."""
        at = self.tracks_box.mapFrom(window, pos)
        return (self.current is not None and self.current.tracks is not None and not self.busy() and self.tracks_box.isVisible()
                and self.tracks_box.rect().contains(at) and all(Path(x).is_dir() or donor.is_media(Path(x)) for x in paths)
                and bool(donor.media_in(paths)))

    def bring_from(self, files: list[Path]):
        eps = [ep for ep in self.episodes if ep.tracks is not None and ep.info and not ep.done_output]
        if self.current not in eps:
            self.hint.setText(tr("Escolha na lista um vídeo que ainda não foi processado."))
            return
        logbook.hide_files(files)
        pairs, left = donor.match_files([ep.pair for ep in eps], files, self.current.pair)
        if not pairs:
            self.say(tr("Nenhum desses arquivos é de um episódio aberto nesta aba."), "warning", tracks=True)
            return
        by_pair = {id(ep.pair): ep for ep in eps}
        self._read_donors([(by_pair[id(p)], f) for p, f in pairs], [f.name for f in left])

    def _read_donors(self, jobs: list, left: list[str], dub: bool = False):
        self.donors = []
        self._spawn(DonorWorker(jobs), lambda: self._donors_read(left, dub),
                    done=lambda ep, info, error: self.donors.append((ep, info, error)))
        self.hint.setText("")

    def _donors_read(self, left: list[str], dub: bool = False):
        jobs = []
        for ep, info, _ in self.donors:
            if info is None or ep not in self.episodes:
                continue
            ep.sources = ep.sources or [ep.info]
            known = next((i for i in ep.sources if i.path == info.path), None)       # escolhido de novo: o mesmo vídeo
            if known is None:
                ep.sources.append(info)
            jobs.append((ep, known or info))
        bad = [error for _, info, error in self.donors if info is None]
        if bad:
            self.say(tr("Não deu para ler {0}: {1}", many_videos(len(bad)), bad[0]), "error", tracks=True)
        self.hint.setText("")
        if jobs:
            QTimer.singleShot(0, lambda: self._choose_donor_tracks(jobs, left, dub))

    MANY_TRACKS = 8          # daqui para cima, ou com vários episódios, pergunta o que trazer

    def _choose_donor_tracks(self, jobs, left, dub: bool = False):
        if self.busy():
            return
        found, turn = donor.choices([info for _, info in jobs]), False
        pictures = any(info.videos for _, info in jobs)
        if not found and not pictures:
            self.say(tr("Esse arquivo não tem imagem, áudio nem legenda para trazer."), "warning", tracks=True)
            self._forget_sources(jobs)
            return
        keys = None
        if dub:                                                 # “Juntar a dublagem”: só o áudio no idioma principal, sem perguntar
            keys = {c.key for c in found if c.track.kind == "audio" and is_main(c.track.language) and c.key[-1] == 1}
        elif len(jobs) > 1 or len(found) > self.MANY_TRACKS:
            dlg = DonorDialog(self, jobs, left)
            if dlg.exec() != QDialog.Accepted or self.busy():
                self._forget_sources(jobs)
                return
            keys = dlg.chosen()
            turn = dlg.picture.isChecked() and not dlg.picture.isHidden()
        self.turn_after = list(jobs) if turn else []
        self.offer = jobs[0] if len(jobs) == 1 and not turn and not dub and jobs[0][1].videos and jobs[0][1] is not jobs[0][0].info else None
        self.donors = []
        jobs = [(ep, info) for ep, info in jobs if info is not ep.info]        # as faixas da imagem em uso já estão aqui
        for ep, _ in jobs:
            self._mark(ep)
        self._spawn(DonorWorker(jobs, {id(ep): keys for ep, _ in jobs}, subtitles_dir(self.settings, "geradas")), self._donors_added,
                    done=self._donor_tracks)
        self.hint.setText("")
        self._show_tracks()

    def _forget_sources(self, jobs):
        """Desistiu de trazer: some da lista o vídeo de que nada está em uso."""
        for ep, info in jobs:
            if info is not ep.info and info is not ep.opened and not any(t.donor is info for t in ep.tracks):
                ep.sources = [i for i in ep.sources if i is not info]
        self._show_tracks()

    def _can_drop(self, ep, info) -> bool:
        return info is not ep.opened and info is not ep.info

    def drop_source(self, ep, info):
        """Tira o vídeo adicionado e tudo o que veio dele."""
        ep.sources = [i for i in ep.sources if i is not info]
        ep.shelf.pop(str(info.path), None)
        lost = any(t.donor is info and t.kind == "audio" and t.default for t in ep.tracks)
        ep.tracks = [t for t in ep.tracks if t.donor is not info]
        if lost and (first := next((t for t in ep.tracks if t.kind == "audio" and t.keep), None)) is not None:
            first.default = True
        self.message.hide()
        self._render(ep)
        self._show_tracks()
        self.hint.setText(tr("“{0}” saiu da lista. O arquivo continua onde estava.", info.path.name))

    # a imagem de outro vídeo

    def use_picture(self, ep, info):
        if info is ep.info or ep not in self.episodes:
            return
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        self.message.hide()
        self._use_pictures([(ep, info)])

    def _use_pictures(self, jobs, also=()):
        """A imagem de cada vídeo passa a ser a do outro; as faixas acompanham. also: outras faixas esperando a sincronia."""
        self.turning = {id(ep): info for ep, info in jobs if info is not ep.info}
        self.turned, self.turn_sync = [], list(also)
        work = [(ep, ep.info, [t for t in ep.tracks if t.kind == "subtitle" and not t.external and t.keep and donor.movable(t)])
                for ep, info in jobs if info is not ep.info]
        self._spawn(PictureWorker(work, subtitles_dir(self.settings, "geradas")), self._pictures_turned, done=self._turn_picture)
        self.hint.setText("")

    def _turn_picture(self, ep, files, error):
        if ep not in self.episodes:
            return
        if files is None:
            self._set_status(ep, tr("⚠ a imagem não foi trocada: {0}", error))
            return
        old, new = ep.info, self.turning[id(ep)]
        timing = lambda t: (t.offset, t.scale, t.segments)      # noqa: E731
        # guarda a faixa junto (o id só vale enquanto ela existe); sem certeza da sincronia, melhor comparar de novo
        saved = {id(t): (t, timing(t)) for t in ep.tracks if not t.unsure}
        known = ep.shelf.get(str(new.path), {"times": {}, "left": []})
        left, loose, tracks = [], [], []
        for t in ep.tracks:
            before = timing(t)
            if t.donor is None and not t.external:              # é do vídeo que sai
                if t.kind == "subtitle" and t.stream not in files:
                    left.append(t)
                    continue
                donor.move_out(t, old, files.get(t.stream))
            elif t.donor is new:
                donor.move_in(t)
            tracks.append(t)
            back = known["times"].get(id(t))
            if t.donor is None and not t.external:
                pass                                            # faixa da própria imagem: tempo original
            elif back is not None:
                (t.offset, t.scale, t.segments), t.unsure = back[1], False
            elif t.donor is not None:
                t.offset, t.scale, t.segments = 0.0, 1.0, ()
                self.turn_sync.append((ep, t))
                if t.donor is old and before[0] and before[1:] == (1.0, ()):
                    self.carry[id(t)] = before[0]               # já tinha um ajuste à mão: soma ao da imagem nova
            else:
                loose.append(t)                                 # legenda solta, no tempo da imagem que sai
        lost = [t for t in left if t.keep]
        ep.shelf[str(old.path)] = {"times": saved, "left": left, "marks": ep.edited_marks}
        ep.edited_marks = known.get("marks")                    # os tempos são da imagem: cada uma com os seus
        tracks += [t for t in known["left"] if not any(o is t for o in tracks)]
        have = {t.stream for t in tracks if t.donor is None and not t.external}
        for t in tracks_from(new):                              # o que há nela e ainda não estava na lista: desmarcado
            if t.stream not in have:
                t.keep = t.default = False
                tracks.append(t)
        tracks.sort(key=lambda t: t.kind != "audio")            # áudios primeiro; a ordem de cada tipo não muda
        ep.info, ep.tracks, ep.burned = new, tracks, None
        video = ep.pair.video
        for seen in (self.findings, self.compared):
            seen.pop(video, None)
        for seen in (self.unheard, self.fix_waiting, self.confirmed):
            seen.discard(video)
        self.turned.append((ep, old, loose))
        self._set_status(ep, tr("⚠ legenda em imagem (VobSub) não acompanha a outra imagem: ficou de fora") if lost else tr("pronto"))
        self._mark(ep)
        self._refresh_tracks(ep)
        self._want_burned(ep)

    def _pictures_turned(self):
        self.name_changed.emit()
        self._show_target()
        gone = {id(ep): new for ep, new in ((e, e.info) for e, _, _ in self.turned)}
        jobs, seen = [], set()
        for ep, t in self.turn_sync:                            # a faixa que virou "da própria imagem" não precisa de sincronia
            if id(t) not in seen and any(o is t for o in ep.tracks) and not (t.donor is None and id(ep) in gone):
                seen.add(id(t))
                jobs.append((ep, t))
        if jobs:
            QTimer.singleShot(0, lambda: self._run_sync(jobs))
        elif self.turned:
            self._settle_loose([])
            self.hint.setText(tr("Imagem trocada."))

    def _settle_loose(self, results):
        """Legendas soltas estavam no tempo da imagem que saiu: recebem o mesmo ajuste das faixas dela."""
        waiting, self.turned = self.turned, []
        for ep, old, loose in waiting:
            result = next((r for e, t, r, _ in results if e is ep and t.donor is old and r is not None and r.reliable), None)
            for t in loose:
                if result is not None and result.scale == 1 and not result.segments:
                    t.offset = round(t.offset + result.offset, 3)
                elif result is not None and not t.retimed:
                    t.offset, t.scale, t.segments = result.offset, result.scale, result.segments
                else:
                    t.offset, t.scale, t.segments = 0.0, 1.0, ()
                    self._want_sync([(ep, t)])
            if loose:
                self._render(ep)
                self._refresh_tracks(ep)

    def _donor_tracks(self, ep, tracks, error):
        if ep not in self.episodes:
            return
        if tracks is None:
            self._set_status(ep, tr("outro vídeo: {0}", error))
            return
        have = {(t.donor.path, t.kind, t.stream, t.path) for t in ep.tracks if t.donor}
        new = [t for t in tracks if (t.donor.path, t.kind, t.stream, t.path) not in have]
        mine = any(o.kind == "audio" and o.keep and o.default and is_main(o.language) for o in ep.tracks)
        audio = None if mine else next((t for t in new if t.kind == "audio" and is_main(t.language)), None)
        for t in new:
            if t.kind == "subtitle" and takes_over(t, ep.tracks):
                for o in ep.tracks:
                    o.default = o.default and o.kind != "subtitle"
                t.default = True
            place = max((i for i, o in enumerate(ep.tracks) if o.kind == t.kind), default=-1 if t.kind == "audio" else len(ep.tracks) - 1)
            ep.tracks.insert(place + 1, t)                  # áudios juntos, legendas depois
        if audio is not None or not any(o.default and o.keep for o in ep.tracks if o.kind == "audio"):
            pick = audio or next((o for o in ep.tracks if o.kind == "audio" and o.keep), None)
            for o in ep.tracks:
                if o.kind == "audio":
                    o.default = o is pick
        prefer_audio(ep.tracks, config.audio_language(self.settings))
        self.donors += [(ep, t) for t in new]
        self._want_language(ep, [t for t in new if t.kind == "audio" and t.language == "und"])
        self._mark(ep)
        self._render(ep)
        self._refresh_tracks(ep)

    def _donors_added(self):
        jobs = self.donors
        if self.current is not None:
            self._show_tracks()
        self.name_changed.emit()
        turn, self.turn_after = [(ep, info) for ep, info in self.turn_after if info is not ep.info], []
        if self.main.worker.stop:
            self.hint.setText(tr("Parado."))
        elif turn:
            QTimer.singleShot(0, lambda: self._use_pictures(turn, jobs))
        elif jobs:
            QTimer.singleShot(0, lambda: self._run_sync(jobs))
        else:
            self.hint.setText(tr("Nenhuma faixa nova: elas já estavam aqui."))
            self._offer_picture()

    def _offer_picture(self):
        """Um vídeo acabou de entrar: lembra que a imagem dele também pode ser usada."""
        offer, self.offer = self.offer, None
        if offer is None or offer[0] not in self.episodes or offer[1] is offer[0].info:
            return
        ep, info = offer
        name = ep.origin_name(info)
        self.say(tr("“{0}” entrou nas faixas como {1}. A imagem continua a do {2}: para trocar, marque o {1} na lista de faixas.",
                    info.path.name, name, ep.origin_name(ep.info)), "info", [(tr("Usar a imagem do {0}", name), lambda: self.use_picture(ep, info))], tracks=ep is self.current)

    def _dub_synced(self, ep, t, result, error):
        """Faixa de outro vídeo (ou áudio) comparada pelo som."""
        what = tr("áudio") if t.kind == "audio" else tr("legenda")
        if result is None:
            self._set_status(ep, tr("⚠ {0} sem sincronia: {1}", what, error))
        elif not result.reliable:
            t.unsure = True
            self._set_status(ep, tr("⚠ confira a sincronia ({0})", what),
                             tip=tr("O som dos dois vídeos não bate com certeza (confiança {0:.1f}; seguro a partir de {1:g}): pode ser outro "
                                    "episódio ou uma versão muito diferente. A faixa ficou sem ajuste. Confira com “Testar um trecho”.",
                                    result.confidence, result.threshold).replace(".", ",", 1))
        else:
            t.offset, t.scale, t.segments, t.unsure = round(result.offset + self.carry.pop(id(t), 0.0), 3), result.scale, result.segments, False
            ep.checked, ep.skipped = True, False
            pieces = sum(o is not None for _, o in result.segments)
            text = tr("em {0} trechos", pieces) if pieces > 1 else decimal(f"{result.offset:+.2f} s")
            others = [r for r in self.sync_results[:-1] if r[0] is ep and (r[2] is None or not r[2].reliable)]
            if not others:                         # não esconde o aviso de outra faixa do mesmo vídeo
                self._set_status(ep, tr("{0} do {1} em sincronia: {2}", what, ep.origin_name(t.donor), text) if t.donor else tr("áudio: {0}", text),
                                 tip=tr("Pelo {0}; confiança {1:.0f} (seguro a partir de {2:g}).", result.reference, result.confidence, result.threshold)
                                     + (tr(" As duas versões têm cenas diferentes: as que sobravam saíram, e onde falta o áudio fica mudo.")
                                        if pieces > 1 else "")
                                     + (tr(" Vinha com outra velocidade.") if result.scale != 1 else ""))
        if ep in self.episodes:
            self._render(ep)
            self._refresh_tracks(ep)

    def _dubs_finished(self, results):
        good = [r for r in results if r[2] is not None and r[2].reliable]
        bad = {id(r[0]): r[0] for r in results if r not in good}
        msg = tr("{0} faixa{1} em sincronia pelo som dos vídeos.", len(good), plural_s(len(good)))
        if any(r[2].segments for r in good):
            msg += tr(" Há versões com cenas diferentes (✂): confira perto dos cortes em “Testar um trecho”.")
        self.hint.setText(msg)
        if bad:
            self.offer = None
            self.say(tr("Sem certeza da sincronia em {0}: as faixas entraram sem ajuste. Confira se é o mesmo episódio e teste antes de "
                        "processar.",
                        self._names(list(bad.values()))), "warning",
                     tracks=list(bad.values()) == [self.current])
        slow = [(ep, t) for ep, t, r, _ in good if t.kind == "audio" and r.scale != 1]
        if slow and QMessageBox.question(
                self, APP, tr("{0} de uma versão com outra velocidade (25 quadros por segundo). Para acompanhar esta imagem, só recomprimindo: "
                              "a perda é pequena, mas existe.\n\nRecomprimir só esse áudio?",
                              tr('Um áudio vem') if len(slow) == 1 else tr("{0} áudios vêm", len(slow)))
                ) != QMessageBox.Yes:
            for ep, t in slow:
                if t.donor:
                    ep.tracks = [x for x in ep.tracks if x is not t]
                    if not any(o.default for o in ep.tracks if o.kind == "audio"):
                        first = next((o for o in ep.tracks if o.kind == "audio" and o.keep), None)
                        if first is not None:
                            first.default = True
                else:
                    t.offset, t.scale, t.segments = 0.0, 1.0, ()
                self._render(ep)
            self._show_tracks()
        self._offer_picture()

    def remove_subtitle(self):
        ep, r = self.current, self.tracks.currentRow()
        picture, gone = self._picture_at(r), self._track_at(r)
        if picture is not None and self._can_drop(ep, picture):
            self.drop_source(ep, picture)
        elif gone is not None and gone.external:
            ep.tracks = [t for t in ep.tracks if t is not gone]
            self._render(ep)
            self._show_tracks()

    def remove_track(self, t: Track):
        """A faixa não vai para o vídeo novo: a de dentro do vídeo fica desmarcada, a de arquivo sai da lista."""
        ep = self.current
        if t.external:
            self._select_track(t)
            self.remove_subtitle()
            return
        self._edit(t, keep=False)
        if t.kind == "audio" and not any(o.keep for o in ep.tracks if o.kind == "audio"):
            self.hint.setText(NO_AUDIO)

    def remove_track_all(self, t: Track):
        """Tira a faixa deste vídeo e a correspondente dos outros. Nenhum dos outros fica sem áudio."""
        src, kind = self.current, t.kind
        jobs, without, only = [(src, t)], 0, []
        for ep in self.episodes:
            if ep is src or not ep.tracks:
                continue
            o = counterpart(src.tracks, t, ep.tracks)
            if o is None or (o.language, o.forced) != (t.language, t.forced):     # só pela posição não basta para tirar
                without += 1
            elif kind == "audio" and o.keep and sum(x.keep for x in ep.tracks if x.kind == "audio") == 1:
                only.append(ep.pair.key.label() if ep.pair.key else ep.pair.video.stem)
            elif o.keep or o.external:
                jobs.append((ep, o))
        for ep, o in jobs:
            if o.external:
                ep.tracks = [x for x in ep.tracks if x is not o]
            else:
                o.keep = o.default = False
            self._mark(ep, not (self.in_place and self.fix_state(ep)[1]))
        self._rebuild_tracks()
        self._refresh_marks()
        msg = tr("{0} de {1} vídeo{2}.", tr('Áudio removido') if kind == 'audio' else tr('Legenda removida'), len(jobs), 's' * (len(jobs) > 1))
        if without:
            msg += tr(" {0} não {1} essa faixa.", without, tr('têm') if without > 1 else tr('tem'))
        if only:
            msg += tr(" Mantido onde é o único áudio: {0}{1}.", ', '.join(only[:5]), '…' if len(only) > 5 else '')
        if kind == "audio" and not any(o.keep for o in src.tracks if o.kind == "audio"):
            msg += " " + NO_AUDIO
        self.hint.setText(msg)

    def move_track(self, step: int):
        """Sobe/desce a faixa entre as do mesmo tipo (no arquivo final os áudios vêm antes das legendas)."""
        ep, t = self.current, self._track_at(self.tracks.currentRow())
        if t is None:
            return
        r, kind = self.tracks.currentRow() - self._first_track(), t.kind
        j = r + step
        while 0 <= j < len(ep.tracks) and ep.tracks[j].kind != kind:
            j += step
        if not 0 <= j < len(ep.tracks):
            return
        ep.tracks[r], ep.tracks[j] = ep.tracks[j], ep.tracks[r]
        self._mark(ep)
        self._show_tracks()
        self._select_track(t)

    def preview(self, t: Track):
        ep = self.current
        if not ep or not ep.info:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if t.kind == "audio":
                folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "amostras"
                clip = audio_clip(ep.info, t, folder)
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(clip)))
                self.hint.setText(tr("Tocando 20 s de “{0} {1}” no seu player.", language_name(t.language), t.describe_format()))
            else:
                lines = subtitle_lines(ep.info, t)
                QApplication.restoreOverrideCursor()
                box = QMessageBox(self)
                box.setWindowTitle(f"{APP} — {t.path.name if t.external else tr('legenda do vídeo')}")
                box.setText(tr("Primeiras falas ({0}):", language_name(t.language) or tr('idioma indefinido')))
                box.setDetailedText("\n".join(lines) or tr("(sem falas)"))
                box.setInformativeText("\n".join(lines[:12]) or tr("(sem falas)"))
                edit = None
                if lines and not t.image and not self.busy_muxing():
                    edit = box.addButton(tr("Editar as falas…"), QMessageBox.ActionRole)
                    box.addButton(QMessageBox.Close).setText(tr("Fechar"))
                box.exec()
                if edit is not None and box.clickedButton() is edit:
                    self.edit_lines(ep, t)
                return
        except Exception as e:  # noqa: BLE001 — mostra o erro e segue
            logbook.problem("amostra", e)
            QApplication.restoreOverrideCursor()
            self.say(tr("Não deu para abrir a amostra: {0}", e), "error", tracks=True)
            return
        QApplication.restoreOverrideCursor()

    def _peek_subtitle(self) -> Track | None:
        """Legenda a testar: a selecionada nas faixas; senão a padrão; senão a primeira mantida."""
        ep = self.current
        rows = {i.row() - self._first_track() for i in self.tracks.selectedIndexes()}
        picked = [t for k, t in enumerate(ep.tracks) if k in rows and t.kind == "subtitle"]
        subs = [t for t in ep.tracks if t.kind == "subtitle" and t.keep]
        return (picked or [t for t in subs if t.default] or [t for t in subs if not t.forced] or subs or [None])[0]

    def _fill_peek_menu(self):
        self.peek_menu.clear()
        ep = self.current
        if ep is None or not ep.info or ep.tracks is None:
            return
        for label, at in peek_spots(ep.info, self._peek_subtitle()):
            self.peek_menu.addAction(label, lambda at=at: self.sneak_peek(at / max(ep.info.duration, 1)))

    def sneak_peek(self, fraction: float):
        ep = self.current
        if ep is None or not ep.info or not ep.tracks:
            return
        sub = self._peek_subtitle()
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "amostras"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rows = {i.row() - self._first_track() for i in self.tracks.selectedIndexes()}
            heard = next((t for k, t in enumerate(ep.tracks) if k in rows and t.kind == "audio"), None)
            clip = video_clip(ep.info, ep.tracks, sub, folder, ep.info.duration * fraction, audio=heard)
        except Exception as e:  # noqa: BLE001 — mostra o erro e segue
            logbook.problem("amostra", e)
            QApplication.restoreOverrideCursor()
            self.say(tr("Não deu para montar o trecho de teste: {0}", e), "error", tracks=True)
            return
        QApplication.restoreOverrideCursor()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(clip)))
        name = tr("a legenda “{0}”", sub.final_title() or language_name(sub.language)) if sub else tr("sem legenda")
        self.hint.setText(tr("Teste de 1min30 aberto no seu player com {0}. Fora de tempo? Ajuste em “Sincronia” e teste de novo; a seta do "
                             "botão escolhe outro trecho.",
                             name))

    def open_output_folder(self):
        ep = self.current
        if ep is None or ep.info is None:
            return
        path = Path(ep.done_output) if ep.done_output else self.planned_output(ep)
        folder = path.parent
        if not folder.exists():
            self.hint.setText(tr("A pasta ainda não existe (nada foi gerado): {0}", folder))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ---------------------------------------------------------------- sincronia automática

    def auto_sync(self, t: Track):
        if self.current is not None:
            self._run_sync([(self.current, t)])

    def auto_sync_all(self, t: Track):
        """A legenda correspondente de cada vídeo da aba, cada uma com o seu próprio ajuste."""
        src = self.current
        jobs = [(src, t)]
        for ep in self.episodes:
            if ep is not src and ep.tracks and ep.info:
                other = counterpart(src.tracks, t, ep.tracks)
                if other is not None and not other.image:
                    jobs.append((ep, other))
        self._run_sync(jobs)

    def auto_sync_new(self, eps):
        """Legendas de arquivo (as que estão entrando) dos vídeos escolhidos; no vídeo que não tem, a principal de dentro dele."""
        jobs = []
        for ep in eps:
            new = [(ep, t) for t in ep.tracks or [] if t.external and t.keep and not t.image]
            jobs += new or self._main_subtitles([ep])
        if not jobs:
            self.hint.setText(tr("Nenhuma legenda de texto marcada nesses vídeos."))
            return
        self._run_sync(jobs)

    def _want_sync(self, jobs):
        """Legendas que acabaram de entrar: sincroniza em segundo plano (Configurações → Idiomas e legendas)."""
        if not config.auto_sync(self.settings):
            return
        self.auto_queue += [(ep, t) for ep, t in jobs if not t.image and not t.forced and not t.retimed]
        if self.auto_queue:
            self.auto_timer.start()           # junta as que chegam juntas

    def _want_language(self, ep, audios, asked: bool = False):
        """Áudios sem idioma: ouve um pouco de cada um em segundo plano (Configurações → Idiomas)."""
        from .transcribe import find_model, find_whisper
        if not audios or (not asked and not config.detect_language(self.settings)):
            return
        if find_whisper() is None or find_model() is None:
            if asked:
                self._whisper_ready(lambda: self._want_language(ep, audios, asked))
            return
        self.listen_queue += [(ep, t, asked) for t in audios]
        self.auto_timer.start()

    def _want_burned(self, ep):
        """Vídeo sem legenda no idioma principal: vê se as falas já aparecem escritas na imagem (em segundo plano)."""
        from . import burned
        if ep.info and ep.info.videos and burned.needed(ep.tracks or []) and not any(
                t.kind == "subtitle" and is_main(t.language) and full_subtitle(ep, t) for t in ep.tracks or []):
            self.burn_queue.append(ep)
            self.auto_timer.start()

    # ---------------------------------------------------------------- dublagem (dubs.py)

    @staticmethod
    def _lacks_dub(ep) -> bool:
        from .dubs import has_main
        return bool(ep.info and ep.work and ep.tracks and not ep.done_output and any(t.kind == "audio" for t in ep.tracks)
                    and not has_main(ep.tracks))

    def _want_dubs(self):
        """Depois do TMDB: os vídeos sem áudio no idioma principal, uma vez cada (em segundo plano)."""
        if self.in_place or not config.find_dubs(self.settings):
            return
        fresh = [ep for ep in self.episodes if ep.dub is None and ep not in self.dub_queue and self._lacks_dub(ep)]
        if fresh:
            self.dub_queue += fresh
            self.auto_timer.start()

    def _dub_found(self, ep, about):
        if ep in self.episodes:
            ep.dub = about
            self._set(ep.row, COL_STATUS, *self._info_cell(ep))
            if ep is self.current:
                self._show_info()

    def _can_join(self, ep) -> bool:
        return ep.dub is not None and ep.dub.file is not None and self._lacks_dub(ep)

    def _dub_ready(self) -> list:
        """[(vídeo, cópia dublada)] que ainda dá para juntar."""
        return [(ep, ep.dub.file) for ep in self.episodes if self._can_join(ep)]

    def _dubs_looked(self):
        ready = self._dub_ready()
        if ready and not (self.message.isVisible() and self.message.actions_row.count()):    # outra pergunta na tela: fica no Status e no botão direito
            folders = list(dict.fromkeys(f.parent.name for _, f in ready))
            self.say(tr("Achei nos seus arquivos a dublagem em {0} de {1} (pasta “{2}”",
                        in_text(naming.PREFERRED[0]), many_videos(len(ready)), folders[0]) + (tr(" e mais {0}", len(folders) - 1) if len(folders) > 1 else "") + ").", "positive",
                     [(tr("Juntar a dublagem"), self.join_dubs)])
        self._show_info()
        self._auto_synced_all()

    def join_dubs(self, eps=None):
        """Traz só o áudio no idioma principal de cada cópia; a sincronia sai da comparação do som dos dois."""
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        ready = [(ep, f) for ep, f in self._dub_ready() if f.is_file() and (eps is None or ep in eps)]
        if not ready:
            self.hint.setText(tr("A cópia com a dublagem não está mais na pasta."))
            return
        logbook.hide_files([f for _, f in ready])
        self._read_donors(ready, [], dub=True)

    def _burned_found(self, ep, found):
        if ep not in self.episodes or found is None:
            return
        ep.burned = found
        if is_main(found.language) and (ep.status in self.IDLE or ep.status.startswith(tr("idioma do áudio descoberto"))):
            ep.status = tr("pronto")               # o idioma já aparece no Áudio; o Status passa a dizer que não precisa de legenda
        self._render(ep)
        if self.findings:
            self._refresh_fix_bar()

    def _next_auto_sync(self):
        if self.auto.running():
            return
        reading = any(ep.info is None and not ep.error for ep in self.episodes)
        if self.listen_queue and reading and not any(a for _, _, a in self.listen_queue):
            self.auto_timer.start(400)         # espera a aba terminar de ler: os episódios vão juntos (mais rápido)
        elif self.listen_queue:
            asked = any(a for _, _, a in self.listen_queue)
            jobs = [(ep, t) for ep, t, a in self.listen_queue if a == asked and ep in self.episodes and ep.info and t in ep.tracks]
            self.listen_queue = [x for x in self.listen_queue if x[2] != asked]
            if jobs:
                for ep, _ in jobs:
                    if ep.status in self.IDLE or asked:
                        self._set_status(ep, tr("ouvindo o idioma do áudio…"))
                self._spawn(LanguageWorker(jobs, asked), self._auto_synced_all, done=self._listened)
                return
        if self.dub_queue and not reading:
            eps = [ep for ep in self.dub_queue if ep in self.episodes and self._lacks_dub(ep)]
            self.dub_queue = []
            client = tmdb_client(self.settings)
            if eps and client is not None:
                country = config.metadata_language(self.settings).partition("-")[2] or "BR"
                self._spawn(DubWorker(eps, client, config.dub_list(self.settings), config.dub_folders(self.settings), country),
                            self._dubs_looked, done=self._dub_found, listed=lambda e: config.store_dubs_check(self.settings, e))
                return
        if self.burn_queue and reading:
            self.auto_timer.start(400)         # junta a pasta toda num trabalho só
        elif self.burn_queue:
            eps = [ep for ep in self.burn_queue if ep in self.episodes]
            self.burn_queue = []
            if eps:
                self._spawn(BurnedWorker(eps), self._auto_synced_all, done=self._burned_found)
                return
        jobs = [(ep, t) for ep, t in self.auto_queue if ep in self.episodes and ep.info and t in ep.tracks and not t.retimed]
        self.auto_queue = []
        if jobs:
            for ep, _ in jobs:
                if ep.status in self.IDLE:
                    self._set_status(ep, tr("conferindo a sincronia…"))
            self._spawn(SyncWorker(jobs, subtitles_dir(self.settings, "geradas"), quiet=True), self._auto_synced_all,
                        done=self._auto_synced)
        elif self.go_after_sync:
            self._auto_synced_all()

    def _auto_synced(self, ep, t, result, error):
        if ep not in self.episodes or not any(x is t for x in ep.tracks) or t.retimed:
            return                             # saiu da lista, ou já foi ajustada à mão
        mine = ep.status == tr("conferindo a sincronia…")
        if result is None:
            if mine:
                self._set_status(ep, tr("pronto"))
            return
        if result.reliable and not result.segments and result.scale == 1 and abs(result.offset) < 0.1:
            if mine:
                self._set_status(ep, tr("pronto"), tip=tr("A legenda nova já está sincronizada (conferida pela {0})", result.reference))
        elif result.reliable:
            t.offset, t.scale, t.segments = result.offset, result.scale, result.segments
            if mine:
                self._set_status(ep, self._sync_text(result), tip=tr("Ajustada sozinha pela {0}; confiança {1:.1f}. Para desfazer, zere a "
                                                                     "Sincronia.",
                                                                     result.reference, result.confidence))
        elif mine:
            self._set_status(ep, tr("confira a sincronia da legenda"), tip=tr("Não deu para ter certeza, então a legenda ficou como "
                             "estava. “Auto”, na coluna Sincronia, tenta também pela transcrição do áudio."))
        self._render(ep)
        self._refresh_tracks(ep)

    def _listened(self, ep, t, guess, error):
        if ep not in self.episodes or not any(x is t for x in ep.tracks):
            return
        asked = self.auto.worker is not None and getattr(self.auto.worker, "asked", False)
        mine = ep.status == tr("ouvindo o idioma do áudio…")
        if guess is None:
            if mine:
                self._set_status(ep, tr("idioma do áudio: {0}", error) if asked and error else
                                 tr("idioma do áudio: não deu para saber pelo som") if asked else tr("pronto"),
                                 tip=tr("Só música, pouca fala ou som que o modelo não reconhece. Diga o idioma com o botão "
                                     "direito no áudio.") if asked else None)
            return
        t.heard, t.heard_sure = guess.language, guess.sure
        portuguese = ("por", "pt-br", "pt-pt")
        spoken = guess.variant or (t.language if t.language in portuguese else naming.full_portuguese("por")) \
            if guess.language in portuguese else guess.language
        name = naming.variant_name(spoken) if spoken in portuguese else naming.in_text(spoken)
        tip = (tr("Ouvido em {0} trecho{1} do áudio: {2} em {3}{4}.",
                  guess.heard, plural_s(guess.heard), guess.votes, name, '' if guess.sure else tr(' (sem certeza)')))
        if t.language == "und":
            if guess.sure:
                t.language = spoken
                prefer_audio(ep.tracks, config.audio_language(self.settings))
                self._set_status(ep, tr("idioma do áudio descoberto: {0}", name), tip=tip + tr(" Dá para trocar na coluna Idioma."))
            else:
                self._set_status(ep, tr("idioma do áudio: talvez {0}, confira", name), tip=tip + tr(" Nada foi mudado: confira com "
                                 "“Ouvir 20 s” e escolha na coluna Idioma."))
        elif asked:
            if naming.same_language(t.language, spoken) or not guess.sure:
                self._set_status(ep, tr("idioma do áudio confere: {0}", naming.in_text(t.language)) if naming.same_language(
                    t.language, spoken) else tr("idioma do áudio: talvez {0}, confira", name), tip=tip)
            else:
                marked = naming.in_text(t.language)
                self._set_status(ep, tr("o áudio parece {0}, mas está marcado como {1}", name, marked), tip=tip)
                box = QMessageBox(QMessageBox.Question, APP, tr("{0}\n\nO áudio “{1}” está marcado como {2}, mas o que se ouve nele é {3} ({4} de "
                                                                "{5} trechos).",
                                                                ep.pair.video.name, t.title or marked, marked, name, guess.votes, guess.heard),
                                  parent=self)
                fix = box.addButton(tr("Marcar como {0}", name), QMessageBox.AcceptRole)
                box.addButton(tr("Deixar como está"), QMessageBox.RejectRole)
                box.setDefaultButton(fix)
                box.finished.connect(lambda _r, box=box, fix=fix, ep=ep, t=t, lang=spoken: (
                    box.clickedButton() is fix and self._relabel(ep, t, lang)))
                box.open()
        elif mine:
            self._set_status(ep, tr("pronto"))
        self._render(ep)
        self._refresh_tracks(ep)

    def _relabel(self, ep, t, lang):
        t.language = lang
        self._mark(ep)
        self._set_status(ep, tr("idioma do áudio: {0}", naming.in_text(lang)))
        self._render(ep)
        self._refresh_tracks(ep)

    def _auto_synced_all(self):
        if self.auto_queue or self.listen_queue or self.burn_queue or self.dub_queue:
            self._next_auto_sync()
            if self.auto.running():
                return
        for ep in self.episodes:              # parado no meio
            if ep.status in (tr("conferindo a sincronia…"), tr("ouvindo o idioma do áudio…")):
                self._set_status(ep, tr("pronto"))
        if self.go_after_sync:
            self.go_after_sync = False
            QTimer.singleShot(0, self.start)

    @staticmethod
    def _sync_text(result) -> str:
        fps = f", fps ×{result.scale:.4f}" if result.scale != 1 else ""
        if result.segments:
            return decimal(tr("sincronia: por trechos, {0} falas de cenas cortadas saíram{1}", result.dropped, fps))
        return decimal(tr("sincronia: {0:+.2f} s{1}", result.offset, fps))

    def _run_sync(self, jobs, compare: bool = False):
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        self.sync_results = []
        for ep, _ in jobs:
            self._set_status(ep, tr("na fila da sincronia…"))
        self._spawn(SyncWorker(jobs, subtitles_dir(self.settings, "geradas"), compare=compare), self._sync_finished,
                    done=self._synced, step=self._sync_step)
        self.hint.setText(tr("Transcrevendo as falas de {0} para comparar com a legenda: cerca de 1 minuto cada. Fica guardado: da próxima vez "
                             "é rápido.",
                             many_videos(len(jobs))) if compare else "")

    def _sync_step(self, ep, doing: str, f: float):
        if self.main.worker.stop or ep not in self.episodes:
            return
        self._step(ep, doing, f)
        self._set_status(ep, self.steps[id(ep)][1].text())
        self._refresh_doing()
        if f == 0 and not self.main.worker.compare:
            self.hint.setText(tr("O áudio sozinho não deu certeza, então estou transcrevendo as falas para conferir. Leva de 1 a "
                              "poucos minutos por vídeo."))

    # barra de status: o que a aba está fazendo agora

    def activity(self) -> tuple[str, float | None] | None:
        """(descrição, 0–1 ou None sem porcentagem) da tarefa em andamento; None parada. A tradução e a transcrição têm linha própria."""
        lane = self.main if self.main.running() else self.auto if self.auto.running() else None
        if lane is None:
            return None
        w = lane.worker
        if w.stop:
            return tr("Parando…"), None
        items = w.items() or []
        eps = [i if isinstance(i, Episode) else i[0] for i in items]
        n, k = len(eps), min(lane.seen, len(eps))
        what, one_by_one = DOING.get(type(w), (tr("Trabalhando"), False))
        fraction, clock = (k / n if n > 1 and k else None), lane.step
        if w in self.priority_boxes:
            what = tr("Esperando o outro programa")
        elif isinstance(w, DonorWorker) and w.keys:
            what = tr("Trazendo as faixas")
        elif isinstance(w, MuxWorker):
            what, fraction = tr("Comprimindo") if w.heavy else what, self.progress_value()
        elif isinstance(w, SyncWorker) and not w.quiet:
            mine = [s for ep, s in self.steps.values() if any(ep is e for e in eps)]
            now = next((s for s in mine if s.fraction >= 0), mine[0] if mine else None)
            if now is not None:
                what, clock = now.doing[0].upper() + now.doing[1:], now
            done = (k + sum(s.fraction for s in mine if s.fraction > 0)) / max(n, 1)
            fraction = min(0.99, done) if done else None
        elif isinstance(w, SyncWorker):
            what = tr("Conferindo a sincronia das legendas")
        if clock is lane.step:
            clock.advance(-1.0 if fraction is None else fraction)
        parts = [what]
        if eps and (all(e is eps[0] for e in eps) or one_by_one):
            parts.append(self._short_name(eps[min(k, n - 1)]))
        if n > 1 and one_by_one:
            parts.append(tr("{0} de {1}", min(k + 1, n), n))
        elif n > 1 and k:                         # vários ao mesmo tempo: quantos já acabaram
            parts.append(tr("{0} de {1} {2}", k, n, tr('faixas') if isinstance(w, (SyncWorker, LanguageWorker)) else tr('vídeos')))
        if clock.left() is not None or time.monotonic() - clock.started >= 3:
            parts.append(clock.time_text())
        return " · ".join(parts), fraction

    @staticmethod
    def _short_name(ep) -> str:
        return (ep.pair.key.label() if ep.pair.key else ep.ident.title if ep.ident else ep.pair.video.stem)[:40]

    def _refresh_doing(self):
        now, doing = time.monotonic(), self.activity()
        if doing is None:
            self.doing_timer.stop()
            self.doing.hide()
            self.total.hide()
            self._save_height()
            return
        if now - self.doing_seen > 0.5:           # uma tarefa logo depois da outra: continua à mostra, sem piscar
            self.doing_since = now
        self.doing_seen = now
        if not self.doing_timer.isActive():
            self.doing_timer.start()
        text, fraction = doing
        if fraction is None and now - self.doing_since < 0.25:
            return                                # coisa de um instante: não aparece
        if text != self.doing.full:
            self.doing.setText(text)
        self.total.setRange(0, 0 if fraction is None else 100)       # sem porcentagem: a barra fica se mexendo
        if fraction is not None:
            self.total.setValue(round(fraction * 100))
        self.doing.show()
        self.total.show()
        self._save_height()

    # etapas demoradas: porcentagem, tempo que falta e um relógio que anda a cada segundo
    def _step(self, ep, doing: str, f: float = -1.0):
        old = self.steps.get(id(ep))
        if old is None or old[1].doing != doing:
            old = self.steps[id(ep)] = (ep, Step(doing))
        old[1].advance(f)
        if not self.step_timer.isActive():
            self.step_timer.start()
        return old[1]

    def _step_over(self, ep):
        self.steps.pop(id(ep), None)

    def _tick_steps(self):
        for key, (ep, step) in list(self.steps.items()):
            if ep not in self.episodes or not (self.busy() or self.busy_ai()):
                del self.steps[key]
            elif ep.status.startswith(step.doing):        # senão outra tarefa já escreveu ali
                self._set_status(ep, step.text())
                if self.ai_step is ep:
                    self._ai_text(ep, step)
        if not self.steps:
            self.step_timer.stop()

    def _synced(self, ep, t, result, error):
        self._step_over(ep)
        self.sync_results.append((ep, t, result, error))
        if t.kind == "audio" or t.donor:
            self._dub_synced(ep, t, result, error)
            return
        if result is None:
            self.compared[ep.pair.video] = tr("não deu para comparar ({0})", error)
            self._set_status(ep, tr("sincronia: não deu ({0})", error))
            return
        text = self._sync_text(result).removeprefix(tr("sincronia: "))
        near = not result.segments and result.scale == 1 and abs(result.offset) < SMALL
        if near and self.main.worker.compare and (result.reliable or result.confidence >= 4):     # mesma regra da verificação: já estava no lugar
            result.confidence = max(result.confidence, result.threshold)
            result.offset = 0.0
            text = tr("conferida pela transcrição, já estava certa")
        if result.reliable:
            t.offset, t.scale, t.segments = result.offset, result.scale, result.segments
            self.compared.pop(ep.pair.video, None)
            self.confirmed.add(ep.pair.video)
            ep.checked, ep.skipped = True, False
            self._set_status(ep, tr("sincronia: {0}", text), tip=tr("Pela {0}; confiança {1:.1f} (seguro a partir de {2:g})", result.reference, result.confidence, result.threshold))
        elif other_episode(result):
            self.compared[ep.pair.video] = fixes.OTHER_EPISODE
            self._set_status(ep, tr("⚠ a legenda parece ser de outro episódio"),
                             tip=tr("As falas da legenda não batem com o áudio em nenhum ponto (pela {0}; confiança {1:.1f}; de outro episódio "
                                    "costuma dar menos de 4). Confira com “Testar um trecho” e troque a legenda.",
                                    result.reference, result.confidence))
        else:
            self.compared[ep.pair.video] = tr("o melhor encaixe foi {0}, sem certeza", text)
            self._set_status(ep, tr("sincronia incerta ({0}): não aplicada", text),
                             tip=tr("Pela {0}; confiança {1:.0f} (baixa). A legenda pode ser de outra versão do vídeo (cenas cortadas) ou de "
                                    "outro episódio.",
                                    result.reference, result.confidence))
        if ep in self.episodes:
            self._render(ep)
            self._refresh_tracks(ep)

    def _sync_finished(self):
        results = self.sync_results
        self.carry.clear()
        self._settle_loose(results)             # mesmo parada no meio, se a imagem foi trocada
        seen = {id(r[0]) for r in results}
        for ep, _ in self.main.worker.jobs:            # parado no meio
            self._step_over(ep)
            if id(ep) not in seen and ep in self.episodes:
                self._set_status(ep, tr("pronto"), tip=tr("A sincronia foi parada: a legenda ficou como estava."))
        ok = [r for r in results if r[2] is not None and r[2].reliable]
        doubtful = [r for r in results if r[2] is not None and not r[2].reliable]
        failed = [r for r in results if r[2] is None]
        if results and all(r[1].kind == "audio" or r[1].donor for r in results):
            self._dubs_finished(results)
        elif not results:
            self.hint.setText(tr("Sincronia parada: a legenda ficou como estava. “Auto”, na coluna Sincronia, tenta de novo."))
        elif len(results) == 1:
            ep, t, res, err = results[0]
            if res is None:
                self.say(tr("Não deu para sincronizar: {0}", err), "error", tracks=ep is self.current)
            elif res.segments:
                self.hint.setText(
                    tr("Esta legenda é de outra versão do vídeo. Sincronizada por trechos pela {0}; {1} de {2} falas são de cenas que este "
                       "vídeo não tem e saíram. Perto dos cortes pode sobrar uma fala fora do lugar: confira em “Testar um trecho” (seta: cenas "
                       "cortadas).",
                       res.reference, res.dropped, res.total))
            elif res.reliable and self.main.worker.compare and not res.offset and res.scale == 1:
                self.hint.setText(tr("Comparada com a transcrição: a legenda já estava no tempo certo."))
            elif res.reliable:
                fps = (tr("\nTambém corrigiu a taxa de quadros (×{0:.4f}): a legenda era de uma versão com outro fps.",
                          res.scale) if res.scale != 1 else "")
                self.hint.setText(tr("Sincronia automática: {0:+.2f} s pela {1}.", res.offset, res.reference).replace(".", ",", 1)
                                  + fps.replace("\n", " "))
            elif QMessageBox.question(
                    self, APP, tr("O melhor encaixe achado foi {0:+.2f} s, mas com pouca certeza (confiança {1:.1f}; acima de {2:g} é seguro).\n\n"
                                  "A legenda pode ser de outra versão do vídeo (cenas cortadas) ou de outro episódio.\n\nAplicar mesmo assim?",
                                  res.offset, res.confidence, res.threshold)
                    ) == QMessageBox.Yes:
                t.offset, t.scale, t.segments = res.offset, res.scale, ()
                self.hint.setText(tr("Sincronia aplicada, mas sem certeza: confira em “Testar um trecho”."))
                self._mark(ep)
                self._show_tracks()
            else:
                self.hint.setText(tr("Sincronia não aplicada: a legenda ficou como estava."))
        else:
            same = sum(1 for r in ok if self.main.worker.compare and not (r[2].offset or r[2].segments or r[2].scale != 1))
            msg = tr("Sincronia automática: {0} ajustada{1}", len(ok) - same, plural_s(len(ok) - same)) + (tr(", {0} já no tempo certo", same) if same else "")
            if doubtful:
                msg += tr(", {0} incerta{1} não aplicada{1} (confira na coluna Status)", len(doubtful), plural_s(len(doubtful)))
            if failed:
                msg += tr(", {0} com erro", len(failed))
            self.hint.setText(msg + ".")
        if self.translate_after:
            QTimer.singleShot(0, self._translate_pending)

    # ---------------------------------------------------------------- legendas na internet

    def search_online(self, eps=None, force: bool = False, other: tuple[str, int] | None = None):
        """other: (nome, temporada) para procurar no lugar dos da obra."""
        from .opensubs import OpenSubtitles, OSError_
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        if eps is None:
            sel = [e for e in self._selected_episodes() if e.tracks is not None and e.info]
            eps = sel if len(sel) > 1 else [e for e in self.episodes if e.tracks is not None and e.info]
        if not eps:
            self.hint.setText(tr("Abra vídeos primeiro (ou selecione quais)."))
            return
        cfg = online_config(self.settings)
        if not cfg["api_key"] and not cfg["subdl"]:
            if QMessageBox.question(self, APP, tr("Para buscar legendas falta a chave da API do OpenSubtitles (grátis, criada no "
                                               "site com uma conta). Abrir as configurações?")) == QMessageBox.Yes:
                self.settings_wanted.emit("contas")
                cfg = online_config(self.settings)
            if not cfg["api_key"] and not cfg["subdl"]:
                return
        try:
            self.online = OpenSubtitles(cfg["api_key"]) if cfg["api_key"] else None
        except OSError_ as e:
            self.say(str(e), "error", [(tr("Abrir Configurações"), lambda: self.settings_wanted.emit("contas"))])
            return
        from .subdl import SubDL
        self.online_extra = SubDL(cfg["subdl"]) if cfg["subdl"] else None
        self.online_sites = tr(" e ").join(n for n, c in (("OpenSubtitles", self.online), ("SubDL", self.online_extra)) if c)
        # em inglês também: se não houver no idioma da pessoa, dá para traduzir
        self.online_langs = cfg["languages"] + ["eng"] * ("eng" not in cfg["languages"] and is_main("pt-br"))
        self.online_eps = eps
        self.online_found = []
        todo = []
        for ep in eps:
            cached = None if force or other else self._cached_search(ep)
            if cached is not None:
                self.online_found.append((ep, cached[0], "", cached[1]))
            else:
                todo.append(ep)
        if not todo:
            self._online_searched()
            return
        for ep in todo:
            self._set_status(ep, tr("buscando legenda…"))
        worker = OnlineSearchWorker(self.online, cfg["user"], cfg["password"], todo, self.online_langs, other,
                                    tmdb_client(self.settings), extra=self.online_extra)
        self._spawn(worker, self._online_searched, done=self._online_result,
                    failed=lambda err: self.say(err, "error"))
        found = len(eps) - len(todo)
        self.hint.setText(tr("{0} já {1} a busca guardada.", many_videos(found), tr('tinha') if found == 1 else tr('tinham')) if found else "")

    def _cached_search(self, ep):
        import json
        from .opensubs import Result, rank
        f = search_cache_file(ep, self.online_langs, self.online_sites)
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            return None
        ep.online_name = data.get("site", "")
        results = [Result.from_dict(d) for d in data.get("results", [])]
        quality, fps = video_quality(ep.info)
        return rank(results, ep.pair.video.name, self.online_langs, quality, fps), data.get("date", "")

    def _online_result(self, ep, res, err):
        import json
        from datetime import datetime
        self.online_found.append((ep, res, err, ""))
        self._set_status(ep, tr("{0} legenda{1} na internet", len(res), plural_s(len(res))) if not err else tr("busca: {0}", err))
        if res and not err:                    # busca vazia não se guarda: a legenda pode aparecer amanhã
            f = search_cache_file(ep, self.online_langs, self.online_sites)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"date": stamp(),
                                     "site": ep.online_name, "results": [r.to_dict() for r in res]}))

    def _online_searched(self):
        found = sorted(self.online_found, key=lambda x: x[0].row)
        if not found:
            self.hint.setText(tr("Busca cancelada."))
            return
        folder = subtitles_dir(self.settings, "baixadas")
        remember_quota(self.settings, self.online)
        dlg = OnlineDialog(self, found, self.online_langs, folder, quota_text(self.settings))
        code = dlg.exec()
        eps = self.online_eps
        if code == OnlineDialog.SEARCH_AGAIN:
            QTimer.singleShot(0, lambda: self.search_online(eps, force=True, other=dlg.other()))
            return
        if code == OnlineDialog.MAKE:
            QTimer.singleShot(0, lambda: self.transcribe(eps, then_translate=True))
            return
        if code != QDialog.Accepted:
            self.hint.setText(tr("Nada baixado. Os resultados ficaram guardados: buscar de novo não repete a busca."))
            return
        jobs = dlg.chosen()
        if dlg.translations() and not self._translation_ready():
            return
        self.translate_after = [(ep, inside) for ep, inside, _ in dlg.translations() if inside is not None]
        self.translate_downloads = dlg.downloads_to_translate()
        jobs += [j for j in self.translate_downloads if j not in jobs]
        self.downloaded = []
        if not jobs:
            QTimer.singleShot(0, self._translate_pending)
            return
        QTimer.singleShot(0, lambda: self._start_downloads(jobs, folder))

    def _start_downloads(self, jobs, folder):
        if self.busy():
            QTimer.singleShot(100, lambda: self._start_downloads(jobs, folder))
            return
        worker = DownloadWorker(self.online, jobs, folder, extra=getattr(self, "online_extra", None))
        self._spawn(worker, self._downloads_finished, done=self._downloaded)
        self.hint.setText("")

    def _downloaded(self, ep, res, path, error):
        if ep not in self.episodes:
            return
        if path is None:
            self._set_status(ep, tr("download: {0}", error))
            return
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=True, sync=False)
        if len(ep.tracks) > before:
            ep.tracks[-1].language = res.language
            ep.tracks[-1].sdh = res.hearing_impaired
            self.downloaded.append((ep, ep.tracks[-1], res))
        poor = self._poor_translation(ep, ep.tracks[-1]) if len(ep.tracks) > before and res.language in ("pt-br", "por") else ""
        if poor:
            ep.poor.add((ep.tracks[-1].path, ep.tracks[-1].stream))
        self._set_status(ep, tr("⚠ baixada, mas a tradução parece ruim") if poor else
                         tr("legenda baixada") + (tr(" (feita para este arquivo)") if res.hash_match else ""),
                         tip=tr("Parece tradução automática malfeita: {0}", poor) if poor else "")
        self._mark(ep)
        self._refresh_tracks(ep)

    @staticmethod
    def _poor_translation(ep: Episode, t: Track) -> str:
        from .literal import looks_bad
        from .transcribe import subtitle_cues
        try:
            return looks_bad([c.text for c in subtitle_cues(ep.info, t)])
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            return ""

    def _downloads_finished(self):
        remember_quota(self.settings, self.online)
        msg = tr("{0} legenda{1} baixada{1}", len(self.downloaded), plural_s(len(self.downloaded)))
        quota = quota_text(self.settings)
        if quota:
            msg += " · " + quota.split(tr(" · conferido"))[0]
        self.hint.setText(msg + ".")
        # as inglesas baixadas só para traduzir: entram na fila da tradução e não vão para o vídeo
        for ep, res in self.translate_downloads:
            folder = subtitles_dir(self.settings, "baixadas")
            base = downloaded_file(folder, ep, res).with_suffix("")
            t = next((t for t in ep.tracks if t.path and Path(t.path).with_suffix("") == base), None)
            if t is not None:
                t.keep = t.default = False
                self.translate_after.append((ep, t))
        self.translate_downloads = []
        to_sync = [(ep, t) for ep, t, res in self.downloaded if not res.hash_match]
        if to_sync:
            QTimer.singleShot(0, lambda: self._sync_when_idle(to_sync))     # a tradução vem depois (_sync_finished)
        elif self.translate_after:
            QTimer.singleShot(0, self._translate_pending)

    def _translate_pending(self):
        """Traduções pedidas na janela de busca, depois de baixar e sincronizar."""
        jobs, self.translate_after = self.translate_after, []
        if jobs:
            self._start_translation(jobs)

    def _sync_when_idle(self, jobs):
        if self.busy():
            QTimer.singleShot(100, lambda: self._sync_when_idle(jobs))
            return
        self._run_sync(jobs)

    # ---------------------------------------------------------------- transcrição (whisper.cpp)

    def _whisper_ready(self, again) -> bool:
        """O programa e o modelo da transcrição estão aqui? Sem o modelo, oferece baixar e depois chama again()."""
        from .transcribe import MODEL_SIZE, find_model, find_whisper
        if find_whisper() is None:
            self.say(tr("Para transcrever o áudio falta o whisper.cpp (programa “whisper-cli”). Ele vem junto no Flatpak do "
                     "ApposoFlix; rodando de outro jeito, instale o whisper.cpp com suporte a Vulkan."), "warning")
            return False
        if find_model() is None:
            if QMessageBox.question(
                    self, APP, tr("A transcrição usa o modelo “large-v3-turbo” do Whisper ({0:.1f} GB), que ainda não está neste computador.\n\n"
                                  "Baixar agora (do repositório oficial do whisper.cpp no Hugging Face)? É só uma vez.",
                                  MODEL_SIZE / 1e9)) != QMessageBox.Yes:
                return False
            self._download_model_then(again)
            return False
        return True

    def transcribe(self, eps, audio: Track | None = None, then_translate: bool = False):
        from .transcribe import pick_audio
        eps = self._not_pending(eps)
        if not eps:
            return
        jobs = []
        for ep in eps:
            a = audio if audio is not None else pick_audio(ep.tracks or [])
            if a is not None:
                jobs.append((ep, a))
        if not jobs:
            self.hint.setText(tr("Nenhum desses vídeos tem áudio."))
            return
        if not self._whisper_ready(lambda: self.transcribe(eps, audio, then_translate)):
            return
        names = {j[1].language for j in jobs}
        known = {a.heard if a.language == "und" else a.language for _, a in jobs}
        spoken_goal = all(translate.in_goal(x) for x in known)        # o áudio já é no idioma pedido: a transcrição basta
        if then_translate and not spoken_goal and not self._translation_ready():
            return
        if then_translate and audio is None and not spoken_goal:
            ready = {id(ep): self.pick_translation_source([t for t in ep.tracks if not is_transcript(t)]) for ep, _ in jobs}
            # para o português, a legenda em inglês é a que rende; para o inglês, qualquer uma feita por gente
            have = [ep for ep, _ in jobs if ready[id(ep)] is not None and ready[id(ep)].language in
                    (("eng",) if translate.goal() == "pt-br" else (ready[id(ep)].language,)) and ready[id(ep)].language != "und"]
            if have:
                langs = ", ".join(dict.fromkeys(in_text(ready[id(ep)].language) for ep in have))
                box = QMessageBox(QMessageBox.Question, APP, tr("{0} de {1} já {2} legenda em {3}. Traduzir essa legenda dá um resultado "
                                                                "melhor e mais rápido do que transcrever o áudio, que erra nomes e gírias.",
                                                                len(have), many_videos(len(jobs)), tr('tem') if len(have) == 1 else tr('têm'), langs), parent=self)
                use = box.addButton(tr("Traduzir a legenda em {0}", langs), QMessageBox.AcceptRole)
                hear = box.addButton(tr("Transcrever o áudio mesmo assim"), QMessageBox.ActionRole)
                box.addButton(QMessageBox.Cancel)
                box.setDefaultButton(use)
                box.exec()
                if box.clickedButton() is use:
                    self._start_translation([(ep, ready[id(ep)]) for ep in have])
                    return
                if box.clickedButton() is not hear:
                    return
        q = (tr("Transcrever o áudio de {0} vídeo{1}? Leva cerca de 1 minuto por episódio na placa de vídeo (áudio usado: {2}).\n\n",
                len(jobs), plural_s(len(jobs)), ', '.join(language_name(n) or n for n in names))
             + (tr("Depois a legenda é traduzida para {0} (mais uns 3 minutos por episódio). ", in_text(translate.goal()))
                if then_translate and not spoken_goal else tr("A legenda gerada entra como faixa nova, na língua falada. "))
             + tr("Confira antes de processar: legenda automática erra nomes e gírias.") + self._better_model(jobs, then_translate))
        if QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        folder = subtitles_dir(self.settings, "geradas")

        def start(jobs):
            self.transcribed, self.ai_finished = [], set()
            worker = TranscribeWorker(jobs, folder, then_translate)
            self._spawn(worker, self._transcribe_finished, done=self._transcribed,
                        started_ep=lambda ep: self._ai_step(ep, "transcrevendo"),
                        progress=lambda ep, f: self._ai_step(ep, "transcrevendo", f))
            self.hint.setText(tr("Transcrevendo {0} vídeo{1}… Pode continuar usando esta aba enquanto isso.", len(jobs), plural_s(len(jobs))))
        self._queue_ai(jobs, start, tr("na fila da transcrição…"))

    @staticmethod
    def _better_model(jobs, then_translate: bool) -> str:
        """Áudio num idioma em que o modelo extra ajuda, e ele não está instalado: só conta que existe."""
        from .transcribe import HEARS_ENGLISH, english_model
        langs = {a.heard if a.language == "und" else a.language for _, a in jobs} & HEARS_ENGLISH
        if not then_translate or not langs or any(english_model(x) for x in langs):
            return ""
        return (tr("\n\nDica: para hindi existe um modelo opcional (1,1 GB) com resultado bem melhor. Instale em Configurações → "
                "Tradução e transcrição → Extras opcionais."))

    def _transcribed(self, ep, audio, path, error):
        if ep not in self.episodes or (path is None and self.ai.worker.stop):
            return
        self.ai_finished.add(id(ep))
        if path is None:
            self._set_status(ep, tr("transcrição: {0}", error))
            return
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=False, sync=False)
        if len(ep.tracks) > before:
            t = ep.tracks[-1]
            if IN_ENGLISH in t.path.name:
                t.language = "eng"
            elif audio.language != "und":
                t.language = audio.language
            t.default = t.default and is_main(t.language)
            t.title = tr("{0} (transcrição automática)", language_name(t.language) or tr('Legenda'))
            self.transcribed.append((ep, t))
        self._set_status(ep, tr("legenda gerada pelo áudio"))
        self._mark(ep)
        self._refresh_tracks(ep)

    def _transcribe_finished(self):
        self._ai_ended()
        self.hint.setText(tr("Transcrição: {0} legenda{1} gerada{1}. Use 📄 para conferir as falas.", len(self.transcribed), plural_s(len(self.transcribed))))
        worker = self.ai.worker
        if worker.then_translate and not worker.stop:
            jobs = [(ep, t) for ep, t in self.transcribed if not translate.in_goal(t.language) and ep in self.episodes]
            if jobs:
                self._start_translation(jobs)        # antes dos outros que esperam na fila
        self._next_ai()
        self._ai_notice(worker, tr("{0} legenda{1} gerada{1} pelo áudio.", len(self.transcribed), plural_s(len(self.transcribed))))

    # ---------------------------------------------------------------- legenda de imagem → texto (Tesseract)

    @staticmethod
    def images_to_read(tracks: list[Track]) -> list[Track]:
        """As de imagem marcadas; sem nenhuma marcada, a do idioma principal (ou a primeira)."""
        found = [t for t in tracks if is_pgs(t)]
        return [t for t in found if t.keep] or [t for t in found if is_main(t.language)][:1] or found[:1]

    def read_images(self, eps, source: Track | None = None):
        from . import extras
        from .ocr import _library, available, readable
        eps = self._not_pending([ep for ep in eps if ep.tracks is not None and ep.info])
        if not eps:
            return
        found = [(ep, t) for ep in eps for t in ([source] if source is not None else self.images_to_read(ep.tracks))]
        jobs = [(ep, t) for ep, t in found if readable(t.language)]
        if not jobs:
            self.say(tr("Ainda não sei ler legenda de imagem em ") + ", ".join(sorted({language_name(t.language) for _, t in found})) + "."
                     if found else tr("Nenhum desses vídeos tem legenda de imagem de Blu-ray (PGS). As de DVD (VobSub) ainda não dá para ler."),
                     "warning")
            return
        if _library() is None:
            self.say(tr("Para ler legendas de imagem falta a biblioteca Tesseract. Ela vem junto no Flatpak do ApposoFlix; no Fedora: "
                     "sudo dnf install tesseract-libs"), "warning")
            return
        if any(not available(t.language) for _, t in jobs) or (any(t.language == "und" for _, t in jobs)
                                                               and extras.installed("leitura") is None):
            size = extras.EXTRAS["leitura"].size / 1e6
            if QMessageBox.question(self, APP, tr("Para ler essa legenda faltam os dados do idioma.\n\nBaixar agora o extra “Leitura de legendas "
                                                  "de imagem” ({0:.0f} MB, do repositório oficial do Tesseract)? É só uma vez, e dá para "
                                                  "remover em Configurações → Tradução e transcrição.",
                                                  size)) != QMessageBox.Yes:
                return
            self._download_model_then(lambda: self.read_images(eps, source), "leitura")
            return
        folder = subtitles_dir(self.settings, "geradas")

        def start(jobs):
            self.read_done, self.ai_finished = 0, set()
            self._spawn(ReadWorker(jobs, folder), self._read_finished, done=self._image_read,
                        started_ep=lambda ep: self._ai_step(ep, tr("lendo a legenda de imagem")),
                        progress=lambda ep, f: self._ai_step(ep, tr("lendo a legenda de imagem"), f))
        self._queue_ai(jobs, start, tr("na fila da leitura…"))

    def _image_read(self, ep, source, path, language, error):
        if ep not in self.episodes or (path is None and self.ai.worker.stop):
            return
        self.ai_finished.add(id(ep))
        if path is None:
            self._set_status(ep, tr("leitura: {0}", error))
            return
        was = next((t for t in ep.tracks if t.path == Path(path)), None)
        ep.tracks[:] = [t for t in ep.tracks if t is not was]             # lida de novo: entra a versão nova
        default = source.default or bool(was and was.default)
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=False, sync=False)
        if len(ep.tracks) > before:
            t = ep.tracks[-1]
            if source.language != "und":
                t.language = source.language         # senão, vale o que o texto mostrou (com a variante do português)
            t.title, t.forced, t.sdh = source.title, source.forced, source.sdh
            if default:                              # a de texto assume o lugar da de imagem
                for o in ep.tracks:
                    if o.kind == "subtitle":
                        o.default = o is t
            source.keep = source.default = False
            self.read_done += 1
        self._set_status(ep, tr("legenda de imagem virou texto"))
        self._mark(ep)
        self._refresh_tracks(ep)

    def _read_finished(self):
        self._ai_ended()
        worker, n = self.ai.worker, self.read_done
        text = tr("{0} legenda{1} de imagem {2} texto.", n, plural_s(n), tr('virou') if n == 1 else tr('viraram'))
        self.hint.setText(text + tr(" Confira as falas (📄): a leitura pode trocar uma letra ou outra."))
        self._next_ai()
        self._ai_notice(worker, text)

    # ---------------------------------------------------------------- tradução (Ollama)

    def _translation_ready(self) -> bool:
        from .translate import installed_models, usable_model
        models = installed_models()
        cfg = translate_config(self.settings)
        want = usable_model(cfg["model"], models)
        if want != cfg["model"]:                # o escolhido foi removido: o leve basta
            self.settings.setValue("traducao/modelo", want)
        if models and cfg["reviewer"] and cfg["reviewer"] not in models:
            self.settings.setValue("traducao/revisao", "")
        if not models:
            self.say(tr("A tradução usa o Ollama, que não está respondendo. No Konsole: sudo systemctl enable --now ollama"),
                     "warning")
            return False
        if want not in models:
            if installer().running():
                self.say(tr("O modelo “{0}” ainda está sendo instalado. Traduza quando terminar, ou escolha outro modelo em Configurações.",
                            installer().job.name))
            elif QMessageBox.question(self, APP, tr("O modelo de tradução “{0}” não está instalado.\n\nAbrir as Configurações para instalar?",
                                                    want)) == QMessageBox.Yes:
                self.settings_wanted.emit("traducao")
            return False
        return True

    @staticmethod
    def pick_translation_source(tracks: list[Track]) -> Track | None:
        """Legenda a traduzir: inglês de texto > inglês de imagem (OCR) > transcrição > outra língua.

        Legenda feita por gente vem antes da transcrição, que erra nomes e gírias. Nunca uma que já está no idioma pedido,
        nem forçada. Para o inglês: qualquer outro idioma > transcrição."""
        from .ocr import available, is_pgs
        from .plan import TEXT_SUB_CODECS
        cands = [t for t in tracks if t.kind == "subtitle" and not t.forced and not translate.in_goal(t.language)
                 and ((t.external and t.path.suffix.lower() in (".srt", ".vtt", ".ass", ".ssa"))
                      or (not t.external and t.codec in TEXT_SUB_CODECS) or (is_pgs(t) and available(t.language)))]
        if translate.goal() == "eng":            # português, espanhol, francês… rendem mais do que japonês ou chinês
            cands.sort(key=lambda t: (is_transcript(t), translate.via_english(t.language), t.language == "und", t.image, not t.keep))
        else:
            cands.sort(key=lambda t: (t.language not in ("eng", "und"), is_transcript(t),
                                      t.image, not t.keep))
        return cands[0] if cands else None

    def _not_pending(self, eps) -> list[Episode]:
        """Tira os que já estão sendo traduzidos/transcritos ou já esperam na fila."""
        pending = self.ai_pending()
        left = [ep for ep in eps if ep not in pending]
        if eps and not left:
            self.hint.setText(tr("Já está na fila da tradução ou da transcrição."))
        return left

    def translate(self, eps, source: Track | None = None):
        eps = self._not_pending(eps)
        if not eps:
            return
        jobs, missing = [], []
        for ep in eps:
            t = source if source is not None else self.pick_translation_source(ep.tracks or [])
            (jobs.append((ep, t)) if t is not None else missing.append(ep))
        if not jobs:
            images = any(t.image and t.kind == "subtitle" for ep in eps for t in ep.tracks or [])
            self.say(tr("Não achei uma legenda em outra língua que dê para traduzir nesses vídeos. ")
                     + (tr("A que está no vídeo é de imagem (não é texto) e falta o leitor de imagens (Tesseract) para esse "
                        "idioma, ou é de um tipo que não sei ler (VobSub, de DVD). ") if images else "")
                     + tr("Outras saídas: “Buscar legendas” (a janela oferece baixar em outro idioma e traduzir) ou “Gerar legenda em "
                       "{0} pelo áudio”.", in_text(translate.goal())), "warning")
            return
        if not self._translation_ready():
            return
        if self._choose_quality(len(jobs), any(t.image for _, t in jobs), len(missing)):
            self._start_translation(jobs)

    def _choose_quality(self, n: int, image: bool, missing: int) -> bool:
        """Confirma a tradução; com os dois modelos instalados, escolhe entre rápida e melhor (fica lembrado)."""
        from .translate import BEST, FAST, installed_models
        models = installed_models()
        current = translate_config(self.settings)["model"]
        text = tr("Traduzir para {2} a legenda de {0} vídeo{1}?", n, plural_s(n), in_text(translate.goal()))
        if image:
            text += tr("\n\nA legenda é de imagem (Blu-ray): primeiro o texto é lido das imagens (uns 15 s).")
        if missing:
            text += tr("\n\n{0} sem legenda para traduzir {1} de fora.", many_videos(missing), tr('fica') if missing == 1 else tr('ficam'))
        box = QMessageBox(QMessageBox.Question, APP, text, parent=self)
        choices = {}
        for model, label in ((FAST, tr("Rápida (~2 min por episódio)") if BEST in models else tr("Traduzir (~2 min por episódio)")), (BEST, tr("Melhor qualidade (~12 min por episódio)"))):
            if model in models:
                choices[box.addButton(label, QMessageBox.AcceptRole)] = model
        if current not in choices.values():
            choices[box.addButton(tr("Traduzir com {0}", current), QMessageBox.AcceptRole)] = current
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(next((b for b, m in choices.items() if m == current), next(iter(choices))))
        if BEST in models:
            box.setInformativeText(tr("A melhor acerta mais o sentido e o gênero. Tempos medidos numa RX 7600."))
        box.exec()
        picked = choices.get(box.clickedButton())
        if picked is None:
            return False
        self.settings.setValue("traducao/modelo", picked)
        return True

    def _start_translation(self, jobs):
        cfg = translate_config(self.settings)
        folder, goal = subtitles_dir(self.settings, "traduzidas"), translate.goal()

        def start(jobs):
            self.translated, self.ai_finished = [], set()
            worker = TranslateWorker(jobs, folder, cfg["model"], cfg["reviewer"] or None, siblings=list(self.episodes),
                                     target=goal)
            self._spawn(worker, self._translate_finished, done=self._translated,
                        started_ep=lambda ep: self._ai_step(ep, "traduzindo"),
                        progress=lambda ep, f: self._ai_step(ep, "traduzindo", f),
                        reading=lambda ep, f: self._ai_step(ep, tr("lendo a legenda de imagem"), f))
            self.hint.setText(tr("Traduzindo {0} legenda{1}… Pode continuar usando esta aba enquanto isso.", len(jobs), plural_s(len(jobs))))
        self._queue_ai(jobs, start, tr("na fila da tradução…"))

    def _translated(self, ep, source, path, error):
        if ep not in self.episodes or (path is None and self.ai.worker.stop):
            return
        self.ai_finished.add(id(ep))
        if path is None:
            self._set_status(ep, tr("tradução: {0}", error))
            return
        ep.tracks[:] = [t for t in ep.tracks if t.path != Path(path)]     # traduzida de novo: entra a versão nova
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=False, sync=False)
        if len(ep.tracks) > before:
            t = ep.tracks[-1]
            t.language = self.ai.worker.target
            t.title = tr("{0} (tradução automática)", language_name(t.language))
            self.translated.append(ep)
            if is_transcript(source):
                source.keep = False     # a transcrição em inglês era só um passo: não vai para o vídeo
        self._set_status(ep, tr("legenda traduzida"))
        self._mark(ep)
        self._refresh_tracks(ep)

    def _translate_finished(self):
        self._ai_ended()
        worker = self.ai.worker
        self.hint.setText(tr("Tradução: {0} legenda{1} em {2}. Confira as falas (📄) antes de processar: tradução automática pode errar "
                             "gênero e nomes.",
                             len(self.translated), plural_s(len(self.translated)), in_text(worker.target)))
        self._next_ai()
        self._ai_notice(worker, tr("{0} legenda{1} traduzida{1} para {2}.", len(self.translated), plural_s(len(self.translated)), in_text(worker.target)))

    def _ai_notice(self, worker, text: str):
        """Só avisa quando a fila acabou (não a cada etapa) e não foi a pessoa que parou."""
        if not self.busy_ai() and not worker.stop:
            self.work_done.emit(tr("{0}: legendas prontas", self.display_name()), text)

    def _download_model_then(self, after, extra: str = ""):
        if self.ai.running():
            self.hint.setText(tr("Espere a tarefa atual terminar para baixar."))
            return
        self.model_error = ""

        def step(f):
            self.ai_label.setText(tr("Baixando os dados de leitura") if extra else tr("Baixando o modelo de transcrição"))
            self.ai_progress.setValue(round(f * 100))

        def finished():
            if self.ai.worker.stop:
                self.hint.setText(tr("Download parado."))
            elif self.model_error:
                self.say(tr("Não deu para baixar: {0}", self.model_error), "error")
            else:
                self.hint.setText(tr("Download concluído."))
                after()
            self._next_ai()
        step(0)
        self._spawn(ModelDownloadWorker(extra), finished, progress=step, done=lambda err: setattr(self, "model_error", err))

    # ---------------------------------------------------------------- aplicar a vários

    def _selected_episodes(self) -> list[Episode]:
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.episodes[r] for r in rows if r < len(self.episodes)]

    def _refresh_apply_label(self):
        self._refresh_marks()
        sel = [ep for ep in self._selected_episodes() if ep is not self.current]
        if sel and len(self._selected_episodes()) > 1:
            self.apply_all.setText(tr("Aplicar ao 1 selecionado") if len(sel) == 1 else tr("Aplicar aos {0} selecionados", len(sel)))
        else:
            self.apply_all.setText(tr("Aplicar a todos os vídeos"))

    def apply_to_all(self):
        src = self.current
        chosen = [ep for ep in self._selected_episodes() if ep is not src]
        pool = chosen if len(self._selected_episodes()) > 1 else self.episodes
        targets = [ep for ep in pool if ep is not src and ep.tracks is not None and ep.info]
        if not targets:
            return
        hand_added = sum(1 for t in src.tracks if t.external and not t.origin)
        which = tr("selecionados") if pool is chosen else tr("outros")
        whom = (tr("o outro vídeo") if which == tr("outros") else tr("o vídeo selecionado")) if len(targets) == 1 else tr("os {0} {1} vídeos", which, len(targets))
        q = (tr("Copiar as escolhas de “{0}” para {1} desta aba?\n\nFaixas do vídeo casam pelo idioma e forçada/SDH, legendas de arquivo pelo "
                "idioma.",
                src.pair.video.name, whom))
        if hand_added:
            q += (tr("\n\n1 legenda escolhida à mão neste vídeo não é copiada (é só deste vídeo).") if hand_added == 1 else
                  tr("\n\n{0} legendas escolhidas à mão neste vídeo não são copiadas (são só deste vídeo).", hand_added))
        if self.findings:
            q += tr("\n\nA sincronia de cada vídeo fica como está.")
        elif any(t.retimed for t in src.tracks):
            q += (tr("\n\nA sincronia também é copiada. Se cada episódio precisa de um ajuste diferente, use "
                  "“Sincronizar esta legenda em todos os vídeos” (botão direito na legenda)."))
        like = layout(src.tracks)
        same = [ep for ep in targets if layout(ep.tracks) == like]
        if len(same) < len(targets):
            targets = self._ask_apply(q, same, targets)
            if not targets:
                return
        elif QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        partial = []
        for ep in targets:
            _done, missing = apply_to(src.tracks, ep.tracks, sync=not self.findings)
            if src.marks:
                ep.chapters = src.chapters
            if missing:
                partial.append(ep.pair.video.name)
        for ep in (*targets, src):
            self._mark(ep, not self.in_place or not self.fix_state(ep)[1])      # na verificação, só quem está pronto
        msg = tr("Aplicado a {0}.", many_videos(len(targets)))
        if partial:
            msg += (tr(" {0} {1} alguma faixa deste (nessa faixa ficaram como estavam): ",
                       len(partial), tr('não tem') if len(partial) == 1 else tr('não têm'))
                    + ", ".join(partial[:3]) + ("…" if len(partial) > 3 else ""))
        self.hint.setText(msg)

    def _ask_apply(self, text: str, same: list, every: list) -> list:
        """Nem todos têm as mesmas faixas: aplica só aos iguais (o seguro) ou a todos?"""
        box = QMessageBox(QMessageBox.Question, APP, text, parent=self)
        box.setOption(QMessageBox.Option.DontUseNativeDialog)
        head = tr("{0} de {1} têm as mesmas faixas deste vídeo: {2}.\n\nNos outros as faixas são ", len(same), len(every), self._names(same)) if same else \
            tr("Nenhum outro vídeo tem as mesmas faixas deste. Elas são ")
        box.setInformativeText(head + tr("diferentes: o que não tiver par fica como está, e nenhum perde a única legenda em {0}.",
                                         naming.in_text(naming.PREFERRED[0])))
        only = box.addButton(tr("Só ao que tem as mesmas faixas") if len(same) == 1 else tr("Só aos {0} com as mesmas faixas", len(same)),
                             QMessageBox.AcceptRole) if same else None
        all_ = box.addButton(tr("Aplicar assim mesmo") if not same else tr("Aos {0} vídeos", len(every)), QMessageBox.YesRole)
        back = box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        box.setDefaultButton(only or back)
        box.setEscapeButton(back)
        box.exec()
        chosen = box.clickedButton()
        return every if chosen is all_ else same if only is not None and chosen is only else []

    # ---------------------------------------------------------------- execução

    def options(self) -> Options:
        preset = self.compress.currentData()
        out = self.out_dir.text().strip()
        return Options(
            container=self.container.currentData(),
            video="av1" if preset else "copy",
            av1_encoder=self.encoder.currentData(),
            av1_preset=preset or "balanced",
            output_mode="same" if self.out_mode.currentData() == "custom" and not out else self.out_mode.currentData(),
            output_dir=Path(out) if out else None,
            source_root=self._common_root(),
            subfolder_template=self.sub_tpl.text().strip() or tr("{pasta}-apposoflix"),
            name_template=self.name_tpl.text().strip() or "{name}",
            title_mode=self.title_mode.currentData(),
            replace_original=self.replace.isChecked(),
            trash_subtitles=self.trash_subs.isChecked(),
            tags_in_place=config.tags_in_place(self.settings),
        )

    def _common_root(self) -> Path | None:
        """Pasta comum dos vídeos abertos: com “Em outra pasta”, as subpastas abaixo dela são recriadas."""
        folders = [str(ep.pair.video.parent) for ep in self.episodes]
        if not folders:
            return None
        root = Path(os.path.commonpath(folders))
        # abriu uma pasta só (ex.: a temporada): recria a partir da pasta de cima, para manter "Série/S1"
        return root.parent if len(set(folders)) == 1 else root

    def start(self):
        if self.busy():
            self.hint.setText(tr("Espere a tarefa atual desta aba terminar."))
            return
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit):
            focus.editingFinished.emit()   # grava o nome que ainda está sendo digitado
        waits = self.auto.running() and not isinstance(self.auto.worker, (BurnedWorker, DubWorker))    # estas não mudam nada
        if any(ep.checked for ep in self.episodes) and (waits or self.auto_queue or self.listen_queue):
            self.go_after_sync = True
            self.hint.setText(tr("Conferindo a sincronia das legendas novas e o idioma dos áudios; os vídeos começam sozinhos logo depois.")
                              if self.listen_queue or isinstance(self.auto.worker, LanguageWorker) and self.auto.running() else
                              tr("Conferindo a sincronia das legendas novas; os vídeos começam sozinhos logo depois."))
            return
        opt = self.options()
        try:
            fill_fields(opt.subfolder_template, {k: "x" for k in ("name", "serie", "ep", "pasta")})
            fill_fields(opt.name_template, {k: "x" for k in ("name", "serie", "ep", "pasta", "jellyfin")})
        except (KeyError, IndexError, ValueError):
            self.say(tr("Nos nomes só valem {name}, {serie}, {ep} e {pasta}."), "warning")
            return
        if opt.output_mode == "library" and not opt.output_dir:
            idents = [(ep, ep.ident or identify(ep.pair.video, ep.pair.key)) for ep in self.episodes if ep.info and ep.checked]
            kinds = {i.kind for ep, i in idents if self._library_root(ep, i) is None}
            missing = [n for k, n in (("serie", tr("séries")), ("filme", tr("filmes"))) if k in kinds]
            if missing:
                self.say(tr("Falta a pasta da biblioteca de {0}. Escolha em “Biblioteca”, embaixo de “Salvar”, ou cadastre em Configurações → "
                            "Pastas.",
                            tr(' e de ').join(missing)), "warning",
                         [(tr("Abrir Pastas"), lambda: self.settings_wanted.emit("pastas"))])
                return
        marked = [ep for ep in self.episodes if ep.info and ep.checked]
        pending = self.ai_pending()
        waiting = [ep for ep in marked if ep in pending]
        if waiting:                        # sairiam sem a legenda que ainda está sendo feita
            marked = [ep for ep in marked if ep not in waiting]
            text = many(len(waiting), tr("vídeo marcado ainda espera"), tr("vídeos marcados ainda esperam")) + tr(" a tradução ou a transcrição da legenda.")
            if not marked:
                self.say(text + tr(" Espere terminar (ou clique em Parar ao lado do andamento) e processe depois."))
                return
            if QMessageBox.question(self, APP, text + tr("\n\nProcessar agora só ") + (tr("o outro") if len(marked) == 1 else tr("os outros {0}", len(marked)))
                                    + tr("? O que espera continua marcado para depois.")) != QMessageBox.Yes:
                return
        dubbed = [ep for ep in marked if self._can_join(ep) and ep.dub.file.is_file()]
        if dubbed:                         # o aviso fica fácil de passar batido, e comprimir pode levar horas
            box = QMessageBox(QMessageBox.Question, APP, tr("A dublagem não vai entrar"),
                              parent=self)
            box.setInformativeText(tr("Achei nos seus arquivos a dublagem em {0} de {1}, mas ela ainda não foi juntada. Depois de juntar, "
                                      "confira a sincronia e clique em Processar de novo.",
                                      in_text(naming.PREFERRED[0]), many_videos(len(dubbed))))
            join = box.addButton(tr("Juntar a dublagem"), QMessageBox.AcceptRole)
            without = box.addButton(tr("Processar sem ela"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(join)
            box.exec()
            if box.clickedButton() is join:
                self.join_dubs(dubbed)
                return
            if box.clickedButton() is not without:
                return
        asked = False
        if self.in_place and marked:
            choice = self._ask_replace(marked, opt)
            if choice is None:
                return
            self.replace.setChecked(choice)
            opt, asked = self.options(), True
            opt.trash_subtitles = opt.trash_subtitles and choice      # manter é manter tudo
        for ep in marked:                 # marcou mesmo sem a legenda nova: melhor a ruim do que nenhuma
            if any(k == "legenda" for k, _ in self.fix_state(ep)[1]):
                for t in ep.tracks:
                    t.keep = t.keep or fixes.condemned(self.findings[ep.pair.video], t)
        existing = [ep for ep in marked if self._would_overwrite(self.planned_output(ep, opt), ep)]
        skip = set()
        if existing:
            box = QMessageBox(QMessageBox.Question, APP,
                              many(len(existing), tr("vídeo já tem"), tr("vídeos já têm")) + tr(" um arquivo pronto com o mesmo nome no destino "
                              "(provavelmente já processados pelo ApposoFlix):\n\n")
                              + "\n".join(self.planned_output(e, opt).name for e in existing[:6])
                              + (tr("\n…") if len(existing) > 6 else ""), parent=self)
            replace = box.addButton(tr("Substituir"), QMessageBox.AcceptRole)
            skip_btn = box.addButton(tr("Pular esses"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(skip_btn)
            box.exec()
            if box.clickedButton() is skip_btn:
                skip = {id(e) for e in existing}
            elif box.clickedButton() is not replace:
                return
        jobs, problems, outputs = [], [], {}
        batch = history.Batch(history.store_path(self.settings))
        for ep in marked:
            if id(ep) in skip:
                ep.skipped = True
                self._set_status(ep, tr("pulado (já existe)"))
                continue
            plan = build(ep.info, ep.tracks, opt, key=ep.pair.key, output=self.planned_output(ep, opt),
                         original=ep.pair.video, chapters=ep.chapters and (True if ep.edited_marks is None else ep.edited_marks))
            plan.expected = int(size[0] * (1 + size[1])) if opt.video == "av1" and (size := self.expected_size(ep, opt)) else 0
            plan.undo_dir = config.cache_dir() / "etiquetas"
            plan.journal = batch.journal(ep.pair.video)
            plan.tidy_root = self.fix_roots.get(ep.pair.video) or self._tidy_root(ep, plan.output, opt)
            if config.write_nfo(self.settings):
                plan.nfo = self._nfo_files(ep, plan.output)
            if plan.output in outputs:
                plan.errors.append(tr("mesmo nome de saída de {0}", outputs[plan.output]))
            outputs[plan.output] = ep.pair.video.name
            if plan.ok:
                jobs.append((ep, plan))          # "na fila" só depois das perguntas: quem cancela não fica com vídeo parado na fila
            else:
                problems.append(f"{ep.pair.video.name}: {'; '.join(plan.errors)}")
                self._set_status(ep, tr("não dá: ") + "; ".join(plan.errors))
        if not jobs and not problems:
            if skip:
                self.hint.setText(tr("Nada a processar: os vídeos marcados já estavam prontos no destino."))
            else:
                self.say(tr("Nenhum vídeo marcado para processar. Marque os vídeos na lista (a caixa ao lado do episódio)."))
            return
        if problems and not jobs:
            self.say(tr("Nenhum vídeo pode ser processado:\n") + "\n".join(problems[:10]), "warning")
            return
        if problems and QMessageBox.question(
                self, APP, many(len(problems), tr("vídeo não pode ser processado"), tr("vídeos não podem ser processados")) + tr(" assim:\n\n")
                           + "\n".join(problems[:8]) + tr("\n\nProcessar os outros?")) != QMessageBox.Yes:
            return
        space = space_problems([p for _, p in jobs], opt)
        if space:
            self.say(tr("Não cabe no disco:\n") + "\n".join(space)
                     + tr("\nLibere espaço, escolha outra pasta ou processe menos vídeos de cada vez.")
                     + (tr(" Arquivos na lixeira continuam ocupando espaço no disco.") if opt.replace_original else "")
                     + tr(" Se outra aba está processando para o mesmo disco, ela também vai ocupar espaço."), "error")
            return
        self.save_settings()
        to_trash = []
        direct = sum(p.tags is not None for _, p in jobs)
        if opt.replace_original and direct == len(jobs):       # nada vai para a lixeira: a pergunta é outra
            if not asked and QMessageBox.question(self, APP, tr("Só mudam as etiquetas (idioma, nome e marcação das faixas): ")
                                                  + (tr("o próprio arquivo é alterado") if direct == 1 else tr("os próprios {0} arquivos são alterados", direct))
                                                  + tr(", na hora e sem cópia na lixeira. Continuar?")) != QMessageBox.Yes:
                return
            asked = True
        elif opt.replace_original:
            to_trash.append(tr("o vídeo original") if len(jobs) - direct == 1 else tr("os {0} vídeos originais", len(jobs) - direct))
            if len(jobs) == 1 and len(jobs[0][0].sources) > 1:
                to_trash[-1] += tr(" (“{0}”; os arquivos adicionados ficam)", jobs[0][0].pair.video.name)
        if opt.trash_subtitles:
            used = sum(len(p.used_subtitles) for _, p in jobs)
            if used:
                to_trash.append(tr("a legenda usada") if used == 1 else tr("as {0} legendas usadas", used))
        if to_trash and not asked and QMessageBox.question(
                self, APP, tr("Para a lixeira: {0}, só depois que o vídeo novo ficar pronto.",
                              tr(' e ').join(to_trash)) + (tr(" Em {0} só mudam as etiquetas: o próprio arquivo é alterado, sem cópia.", many_videos(direct))
                                              if direct and opt.replace_original else "") + tr(" Continuar?")) != QMessageBox.Yes:
            return
        for ep, plan in jobs:
            self._set_status(ep, tr("na fila") + (" — " + plan.warnings[0] if plan.warnings else ""), tip="\n".join(plan.warnings))
        self.choices_made = {}
        if config.remember_choices(self.settings) and not self.in_place:
            for ep, _ in jobs:
                model = choices.pack(ep.tracks) if ep.ident and ep.ident.kind == "serie" else None
                if model:
                    self.choices_made[id(ep)] = (ep.ident, model)
        self.jobs_total, self.jobs_done, self.job_fraction = len(jobs), 0, 0.0
        self.jobs_ok, self.jobs_bad = 0, 0
        heavy = "" if opt.video != "av1" else "gpu" if opt.av1_encoder == "av1_vaapi" else "cpu"
        self._stop_sizing()
        self.mux_guess, self.mux_raw = 0.0, {}
        if heavy:
            infos = [e.info for e in self.episodes if e.info]
            self.mux_guess = self.expected_time([ep for ep, _ in jobs], opt) or 0.0
            self.mux_raw = {id(ep): (opt, self.size_book.time(ep.info, opt, infos) or 0.0) for ep, _ in jobs}
        self._spawn(MuxWorker(jobs, heavy), self._all_done, started_ep=self._mux_started, progress=self._mux_progress,
                    logged=self._logged, ep_done=self._ep_done)
        self.progress_changed.emit()

    @staticmethod
    def _nfo_files(ep: Episode, video: Path) -> list:
        names = [ep.work.title, ep.work.original_title] if ep.work else []
        return nfo.files(video, ep.ident, [n for n in names if n])

    def write_nfo(self, eps: list):
        """Botão direito: grava o código da obra ao lado dos vídeos como eles estão agora, sem processar."""
        wanted = {}
        for ep in eps:
            wanted.update(self._nfo_files(ep, Path(ep.done_output) if ep.done_output else ep.pair.video))
        try:
            n = len(nfo.write(list(wanted.items())))
        except OSError as e:
            self.say(tr("Não deu para gravar o .nfo: {0}", e.strerror or e), "error")
            return
        kept = len(wanted) - n
        if not wanted:
            self.say(tr("Nada a gravar: a pasta não tem o nome da série, e um .nfo ali valeria para tudo o que está nela."), "warning")
        else:
            self.say((many(n, tr("arquivo .nfo gravado"), tr("arquivos .nfo gravados")) + "." if n else "")
                     + (" " if n and kept else "") + (many(kept, tr("já existia e ficou"), tr("já existiam e ficaram")) + tr(" como estava")
                                                       + ("." if kept == 1 else "m.") if kept else ""), "positive" if n else "info")

    def _mux_started(self, ep):
        self.job_fraction, self.mux_began = 0.0, time.monotonic()
        if self.main.worker.heavy and not self.jobs_done:        # conta daqui: antes, podia estar esperando a pessoa responder
            self.main.step = Step("", long=True, guess=self.mux_guess)
        self._set_status(ep, tr("processando… 0%"))
        self.progress_changed.emit()

    def _mux_progress(self, ep, f):
        self.job_fraction = f
        # comprimindo, 1% pode levar minutos: a casa a mais mostra que está andando
        self._set_status(ep, decimal(tr("processando… {0}%", f"{f * 100:.{1 if self.main.worker.heavy else 0}f}")))
        self.progress_changed.emit()

    def _logged(self, ep, entry):
        ep.done_id = entry

    def forget_done(self, undone: list):
        """Desfeito no histórico: o vídeo volta a estar por processar."""
        by_id = {e["id"]: info for e, info in undone}
        for ep in self.episodes:
            if not ep.done_id or ep.done_id not in by_id:
                continue
            if by_id[ep.done_id] is not None and ep.opened is ep.info:
                ep.info = by_id[ep.done_id]               # etiquetas: o arquivo voltou a ser o de antes
                ep.sources = [ep.info] + ep.sources[1:] if ep.sources else []
            ep.done_id = ep.done_output = ""
            ep.checked = False
            self._set_status(ep, tr("desfeito: o vídeo voltou ao que era"))
            self._render(ep)
            if ep is self.current:
                self._show_tracks()
                self._show_target()
        self.progress_changed.emit()

    def _ep_done(self, ep, status, msg):
        label = {"ok": tr("✔ pronto"), "erro": tr("✘ erro"), "cancelado": tr("parado")}[status]
        self._set_status(ep, f"{label}: {msg}" if msg else label, tip=msg)
        self.jobs_ok += status == "ok"
        self.jobs_bad += status == "erro"
        opt, raw = self.mux_raw.pop(id(ep), (None, 0.0))
        took = time.monotonic() - self.mux_began
        if status == "ok" and raw >= 60:
            config.learn_pace(self.settings, opt.av1_encoder, took / raw)
        elif status == "ok" and opt and not raw and took >= PACE_FROM and ep.info and estimate.possible(ep.info, opt):
            self.pace_due = ep.info, opt, took
        if status == "ok":
            ep.checked = False      # já foi: não reprocessa se apertar de novo (marque de novo para refazer)
            ep.done_output = str(self.planned_output(ep)) if ep.info else ""
            self._render(ep)
            if ep is self.current:
                self._show_target()
        self.jobs_done += 1
        self.job_fraction = 0.0
        self.progress_changed.emit()

    def all_done(self) -> bool:
        """Todos os vídeos da aba já foram processados (nesta sessão, sem erro)."""
        return bool(self.episodes) and all(ep.done_output for ep in self.episodes)

    def _all_done(self):
        try:
            choices.remember(choices.store_path(self.settings),
                             [self.choices_made[id(ep)] for ep in self.episodes if ep.done_output and id(ep) in self.choices_made])
        except OSError as e:
            logbook.problem("guardar as escolhas da série", e)
        self.choices_made = {}
        if self.pace_due:
            self.pace_timer.start(1500)
        ok = self.jobs_ok                    # só os desta rodada (a aba pode ter outros já prontos de antes)
        self.finished_note = f"{ok}/{self.jobs_total}"
        self.hint.setText(tr("Concluído: ") + (tr("vídeo pronto.") if ok == self.jobs_total == 1 else tr("{0} de {1}.", ok, many(self.jobs_total, tr('vídeo'), tr('vídeos')))))
        if not self.main.worker.stop:
            bad = self.jobs_bad
            self.work_done.emit(f"{self.display_name()}: " + (tr("vídeo pronto") if self.jobs_total == 1 else tr("vídeos prontos")), tr("{0} de {1} concluídos", ok, self.jobs_total)
                                + (tr(", {0} com erro", bad) if bad else "") + ".")
        self.progress_changed.emit()

    def stop(self):
        self.go_after_sync = False
        if self.busy():
            self.main.worker.stop = True
            self.main.worker.answer.set()
            self.cancel.setEnabled(False)
        elif self.auto.running():
            self.auto_queue, self.listen_queue, self.burn_queue, self.dub_queue = [], [], [], []
            self.auto.worker.stop = True
            self.cancel.setEnabled(False)

    # ---------------------------------------------------------------- utilidades

    def busy(self) -> bool:
        """Ocupada com uma tarefa curta ou processando. Tradução e transcrição não contam (ver busy_ai)."""
        return self.main.running()

    def busy_muxing(self) -> bool:
        return self.busy() and isinstance(self.main.worker, MuxWorker)

    def unprocessed(self) -> list[Episode]:
        """O que se perde ao fechar: os marcados que ainda não saíram; se nada foi processado na aba, todos os vídeos."""
        videos = [ep for ep in self.episodes if not ep.error]
        if not any(ep.done_output or ep.skipped for ep in videos):
            return videos
        return [ep for ep in videos if ep.checked and not ep.skipped]

    def busy_ai(self) -> bool:
        return self.ai.running() or bool(self.ai_queue)

    def _stop_worker(self):
        if self.busy():
            self.main.worker.stop = True
            self.main.thread.wait(30000)
            self.main.worker, self.main.active = None, False       # o que ele ainda ia avisar já não interessa
            for ep in self.episodes:
                if ep.status.endswith("…") and ep not in self.ai_pending():
                    ep.status, ep.status_tip = tr("pronto") if ep.info else ep.status, ""

    def _spawn(self, worker, on_finished=None, **handlers):
        """Começa um trabalho na fila dele. handlers: sinal=função; todas rodam na thread da janela."""
        lane = self.ai if isinstance(worker, AI_WORKERS) else self.sizing if isinstance(worker, SizeWorker) \
            else self.auto if worker.quiet else self.main
        worker.watch = config.warn_crowded(self.settings)
        for old in lane.relays:
            old.deleteLater()
        thread = QThread()
        lane.thread, lane.worker, lane.relays, lane.active = thread, worker, [], True
        lane.seen, lane.step = 0, Step("")
        running_threads()                         # esquece as que já terminaram
        if ahead_of_sizing(worker):
            for _t, w in _THREADS:                # em qualquer aba; o que já mediu fica guardado, e continua depois
                if isinstance(w, SizeWorker) and not w.pace:
                    w.stop = True
        _THREADS.append((thread, worker))
        worker.moveToThread(thread)

        def link(signal, fn):
            relay = Relay(fn, self)
            lane.relays.append(relay)
            signal.connect(relay.call, Qt.QueuedConnection)

        def counted(fn):
            def call(*args):
                if lane.worker is worker:
                    lane.seen += 1
                fn(*args)
            return call
        for name, fn in handlers.items():
            link(getattr(worker, name), counted(fn) if name in ("done", "ep_done") else fn)
        link(worker.crowded, lambda ep, why: self._ask_priority(lane, worker, ep, why))
        link(worker.cleared, lambda ep: self._answered(worker, ep))
        thread.started.connect(worker.work)
        worker.finished.connect(thread.quit, Qt.DirectConnection)

        def ended():
            self._answered(worker)
            if lane.worker is worker and lane.active:   # senão a lista foi recarregada e o trabalho não vale mais
                lane.active = False
                self._refresh_busy()
                if on_finished:
                    on_finished()
                self._refresh_busy()
        link(thread.finished, ended)
        thread.start()
        self._refresh_busy()

    def _ask_priority(self, lane, worker, ep, why: str):
        """Um jogo ou outro programa pesado está rodando: o trabalho fica parado até a resposta."""
        if worker is not lane.worker or worker.stop:
            return
        what = {TranslateWorker: tr("A tradução"), TranscribeWorker: tr("A transcrição")}.get(type(worker), tr("A compressão do vídeo"))
        box = QMessageBox(QMessageBox.Question, APP, tr("Outro programa parece precisar do computador agora: {0}. Pode ser um jogo.\n\nContinuar "
                                                        "mesmo assim?",
                                                        why), parent=self)
        box.setInformativeText(tr("{0} pode deixar o outro programa lento, e ficar mais lenta também. Se você esperar, ela começa sozinha "
                                  "quando ele liberar.",
                                  what))
        go = box.addButton(tr("Continuar mesmo assim"), QMessageBox.AcceptRole)
        wait = box.addButton(tr("Esperar liberar"), QMessageBox.RejectRole)
        stop = box.addButton(tr("Parar"), QMessageBox.DestructiveRole)
        box.setDefaultButton(wait)
        box.setEscapeButton(wait)
        box.setWindowModality(Qt.NonModal)            # dá para continuar usando o app

        def answered(button):
            if button is go:
                worker.go_ahead = True
                worker.answer.set()
            elif button is stop and lane.worker is worker:
                self.stop_ai() if lane is self.ai else self.stop()
        box.buttonClicked.connect(answered)
        self.priority_boxes[worker] = box
        box.show()
        if ep in self.episodes:
            self._set_status(ep, tr("esperando o outro programa…"), tip=why)
        if lane is self.ai:
            self.ai_label.setText(tr("Esperando: ") + why)
        self.work_done.emit(tr("Continuar mesmo assim?"), tr("{0} está parada: {1}.", what, why))

    def _answered(self, worker, ep=None):
        box = self.priority_boxes.pop(worker, None)
        if box is not None:
            box.close()
            box.deleteLater()
        if ep is not None and ep in self.episodes and ep.status.startswith(tr("esperando o outro")):
            self._set_status(ep, tr("na fila…"))

    def _refresh_busy(self):
        """Liga e desliga o que depende das tarefas em andamento."""
        muxing = self.busy_muxing()
        self.go.setEnabled(not muxing and any(ep.info for ep in self.episodes))
        self.tracks_box.setEnabled(not muxing)
        self.output_box.setEnabled(not muxing)
        for box in (self.replace, self.trash_subs):
            box.setEnabled(not muxing)
        stoppable = self.busy() and isinstance(self.main.worker, (MuxWorker, SyncWorker, OnlineSearchWorker, DownloadWorker, CheckWorker))
        syncing = self.auto.running() and not self.auto.worker.stop
        self.cancel.setVisible(stoppable or self.auto.running())
        self.cancel.setEnabled((stoppable and not self.main.worker.stop) or syncing)
        self.ai_box.setVisible(self.busy_ai())
        self.ai_stop.setEnabled(self.ai.running() and not self.ai.worker.stop)
        self._update_buttons()
        self._refresh_doing()
        self.busy_changed.emit()

    # ---------------------------------------------------------------- fila da tradução e da transcrição

    def _queue_ai(self, jobs, start, status: str):
        """Começa agora ou espera a vez; a aba continua livre."""
        for ep, _ in jobs:
            self._set_status(ep, status)
        if self.ai.running():
            self.ai_queue.append((jobs, start))
            self.hint.setText(tr("{0} vídeo{1} na fila: começa quando a tarefa atual terminar.", len(jobs), plural_s(len(jobs))))
            self._refresh_busy()
        else:
            start(jobs)

    def _next_ai(self):
        while self.ai_queue and not self.ai.running():
            jobs, start = self.ai_queue.pop(0)
            jobs = [j for j in jobs if j[0] in self.episodes]
            if jobs:
                start(jobs)

    def _ai_ended(self):
        """Vídeos que ficaram pela metade (parou) não podem continuar dizendo "traduzindo…"."""
        self.ai_step = None
        for ep, _ in getattr(self.ai.worker, "jobs", ()):
            self._step_over(ep)
            if id(ep) not in self.ai_finished and ep in self.episodes:
                self._set_status(ep, tr("pronto"))

    def ai_pending(self) -> list[Episode]:
        """Vídeos que ainda esperam a legenda da tradução/transcrição."""
        jobs = []
        if self.ai.running():
            w = self.ai.worker
            jobs += [j for j in getattr(w, "jobs", ())
                     if getattr(w, "then_translate", False) or id(j[0]) not in self.ai_finished]
        jobs += [j for queued, _ in self.ai_queue for j in queued]
        return list(dict.fromkeys(ep for ep, _ in jobs if ep in self.episodes))

    def _ai_step(self, ep, doing: str, f: float = 0.0):
        if self.ai.worker.stop:
            return                                 # “Parando…” fica até acabar
        step = self._step(ep, doing, f)
        self.ai_step = ep
        if ep in self.episodes:
            self._set_status(ep, step.text())
        self._ai_text(ep, step)
        self.ai_progress.setValue(round(f * 100))

    def _ai_text(self, ep, step):
        if not self.ai.running() or self.ai.worker.stop:
            return
        doing = step.doing
        jobs = getattr(self.ai.worker, "jobs", ())
        at = next((i for i, j in enumerate(jobs, 1) if j[0] is ep), 0)
        name = self._short_name(ep)
        waiting = sum(len(q[0]) for q in self.ai_queue)
        self.ai_label.setText(f"{doing[0].upper() + doing[1:]} {name}" + (tr(" ({0} de {1})", at, len(jobs)) if len(jobs) > 1 else "")
                              + f" · {step.time_text()}" + (tr(" · {0} na fila", waiting) if waiting else ""))

    def stop_ai(self):
        for jobs, _ in self.ai_queue:
            for ep, _t in jobs:
                if ep in self.episodes:
                    self._set_status(ep, tr("pronto"))
        self.ai_queue = []
        if self.ai.running():
            self.ai.worker.stop = True
            self.ai.worker.answer.set()
            self.ai_label.setText(tr("Parando…"))
        self._refresh_busy()

    def _probe_finished(self):
        self._hint()
        self._show_target()
        QTimer.singleShot(0, self.fetch_metadata)
        QTimer.singleShot(0, self._offer_choices)
        if self.after_open is not None:
            QTimer.singleShot(50, self._run_after_open)

    def _set(self, row, col, text, tip=None):
        it = self.table.item(row, col)
        if it is None:
            it = QTableWidgetItem()
            self.table.setItem(row, col, it)
        it.setText(text)
        if tip is not None:
            it.setToolTip(tip)
        return it

    def shutdown(self, wait_ms=15000):
        self.ai_queue, self.auto_queue, self.listen_queue, self.burn_queue, self.dub_queue = [], [], [], [], []
        self.auto_timer.stop()
        self.size_timer.stop()
        self.pace_timer.stop()
        lanes = [x for x in (self.main, self.ai, self.auto, self.sizing) if x.running()]
        for lane in lanes:
            lane.worker.stop = True
            lane.worker.answer.set()
        for lane in lanes:
            lane.thread.wait(wait_ms)


# ------------------------------------------------------------------ janela

UPDATES_DELAY = 800           # ms depois de abrir: a pergunta ao GitHub por versão nova (a cada abertura)
ACCOUNTS_DELAY = 4000          # ms depois de abrir: a janela aparece antes de qualquer pedido pela internet


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP} — {TAGLINE}")
        self.setWindowIcon(app_icon())
        self.settings = QSettings(APP, APP)
        config.first_languages(self.settings)
        config.apply_languages(self.settings)
        config.apply_media(self.settings)
        self.checker: CheckWindow | None = None
        self.update_panel = None         # update_ui.UpdatePanel, criado no primeiro clique
        self.first_fix = None            # a primeira das abas que a verificação está abrindo
        self.taskbar = TaskbarProgress()
        installer().ended.connect(self._model_ended)
        for signal in (installer().ended, installer().progress):
            signal.connect(self._installer_moved)          # um método, e não lambda: o Qt desliga quando a janela some
        tema.changed().changed.connect(self._theme_changed)
        tema.links(self)
        self.apply_style()
        self.apply_appearance()
        self.restarting = False          # a pergunta de reiniciar já avisou do que se perde
        self.look_timer = QTimer(self)               # pelo horário, e o sistema que trocou com o app forçando outro
        self.look_timer.setInterval(60_000)
        self.look_timer.timeout.connect(self.apply_appearance)
        self.look_timer.start()

        self.help: HelpWindow | None = None
        self._toolbar()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_menu)
        self.tabs.currentChanged.connect(lambda _i: self._refresh_title())
        self.setCentralWidget(self.tabs)
        self.setAcceptDrops(True)
        self.resize(1300, 820)
        geo = self.settings.value("janela/geometria")
        if geo is not None:
            self.restoreGeometry(geo)
        self.new_tab()
        self.accounts_check: Check | None = None
        QTimer.singleShot(ACCOUNTS_DELAY, self._check_accounts)
        self.updates_check: Check | None = None
        self.pending_release = None
        QTimer.singleShot(UPDATES_DELAY, self._check_updates)
        self._whats_new()
        self.watch: watch.Watch | None = None        # pasta vigiada (Configurações → Pastas)
        self.watch_check: Check | None = None
        self.arrived: list[Path] = []                # chegaram e ainda não foram abertos
        self.watch_timer = QTimer(self, interval=watch.EVERY * 1000)
        self.watch_timer.timeout.connect(self._look_watched)
        self.apply_watch()

    # ---------------------------------------------------------------- pasta vigiada

    def apply_watch(self):
        """Liga, desliga ou troca a pasta vigiada conforme as Configurações."""
        folder = config.watch_folder(self.settings)
        naming.LOOSE = {folder} if folder else set()       # vídeo solto nela: o nome da série vem do arquivo
        if folder is None:
            self.watch = None
            self.watch_timer.stop()
            self._set_arrived([])
        elif self.watch is None or self.watch.folder != folder:
            self.watch = watch.Watch(folder, config.cache_dir() / "vigiada.json")
            self._set_arrived([])
            self.watch_timer.start()
            QTimer.singleShot(1500, self._look_watched)

    def _look_watched(self):
        if self.watch is None or self.watch_check is not None:
            return
        now = self.watch
        self.watch_check = Check(now.look)
        self.watch_check.result.connect(self._watched)
        self.watch_asked = now
        self.watch_check.start()

    def _watched(self, out):
        self.watch_check = None
        if isinstance(out, Exception) or self.watch is None or self.watch_asked is not self.watch:
            return
        known = {ep.pair.video for ws in self.workspaces() for ep in ws.episodes} \
            | {Path(ep.done_output) for ws in self.workspaces() for ep in ws.episodes if ep.done_output}
        new = [p for p in out if p not in known and p not in self.arrived]
        still = [p for p in self.arrived if p not in known and p.exists()]
        self._set_arrived(still + new)
        if not new:
            return
        text = tr("Chegou em {0}: {1}.", self.watch.folder.name, self._arrived_names(new))
        self.ws.say(text, "info", [(tr("Abrir"), self.open_arrived)])
        self.notify(tr("Vídeo novo") if len(new) == 1 else tr("{0} vídeos novos", len(new)), text)

    @staticmethod
    def _arrived_names(videos: list[Path]) -> str:
        """“Série S01E05–E06, Filme”."""
        works: dict[str, list] = {}
        for v in videos:
            key = naming.episode_key(v)
            works.setdefault(identify(v, key).title or v.stem, []).append(key)
        names = [t + (" " + naming.ranges([k for k in keys if k]) if any(keys) else "") for t, keys in works.items()]
        return ", ".join(names[:3]) + (tr(" e mais {0}", len(names) - 3) if len(names) > 3 else "")

    def _set_arrived(self, videos: list[Path]):
        self.arrived = videos
        a = self.actions_by_name["chegaram"]
        a.setVisible(bool(videos))
        if videos:
            a.setText(tr("Abrir o vídeo que chegou") if len(videos) == 1 else tr("Abrir os {0} vídeos que chegaram", len(videos)))

    def open_arrived(self):
        """Uma aba por série; os filmes juntos em outra."""
        from .check_ui import work_of
        works: dict[str, list[Path]] = {}
        for v in self.arrived:
            if v.exists():
                works.setdefault(work_of(v), []).append(v)
        self._set_arrived([])
        if not works:
            self.ws.hint.setText(tr("Os vídeos que chegaram não estão mais na pasta."))
        for videos in works.values():
            ws = self.ws if not self.ws.episodes and not self.ws.sources and not self.ws.busy() else self.new_tab()
            ws.add_paths(videos)

    def _whats_new(self):
        """Primeira vez numa versão nova: lembra que as novidades estão na Ajuda (instalação nova não precisa)."""
        seen = str(self.settings.value("janela/versao_vista", "") or "")
        self.settings.setValue("janela/versao_vista", __version__)
        if seen and seen != __version__:
            self.ws.hint.setText(tr("Atualizado para a versão {0}. O que mudou: Ajuda → Novidades desta versão.", __version__), right=True)

    def _check_updates(self, manual: bool = False):
        """Pergunta ao GitHub pela última versão, sem prender a janela. Sozinho: a cada abertura, com a opção ligada."""
        from . import updates
        if self.updates_check is not None:
            return
        if not manual and not (config.check_updates(self.settings) and updates.AUTO):
            return
        self.updates_check = Check(updates.latest)
        self.updates_check.result.connect(lambda r, m=manual: self._updates_checked(r, m))
        self.updates_check.start()
        if manual:
            self.ws.hint.setText(tr("Procurando uma versão nova no GitHub…"))

    def _updates_checked(self, release, manual: bool):
        from . import updates
        self.updates_check = None
        if isinstance(release, Exception):
            config.store_update_check(self.settings, None, str(release))
            if manual:
                self.ws.hint.setText("")
                self.ws.say(tr("Não deu para procurar uma versão nova: {0}.", release), "warning")
            return
        config.store_update_check(self.settings, release)
        if not updates.newer(release.version):
            if manual:
                self.ws.hint.setText("")
                self.ws.say(tr("Você já tem a versão mais nova ({0}).", __version__), "positive")
            return
        self.pending_release = release
        self._show_update()
        if manual:
            self.ws.hint.setText("")
            self.open_update()
        elif str(self.settings.value("atualizacoes/pular", "") or "") != release.version:
            self.ws.hint.setText(tr("Versão {0} do {1} disponível: botão “Atualizar” no canto direito da barra.", release.version, APP))

    def _show_update(self):
        """Sem versão nova: "Procurar atualização" (pergunta na hora). Com versão nova: "Atualizar para a X", pintado de verde (menos
        se a pessoa pulou essa versão); baixando, o andamento."""
        from .updates import newer
        r, b, panel = getattr(self, "pending_release", None), self.update_button, self.update_panel
        b.setToolButtonStyle(Qt.ToolButtonIconOnly if compact_screen() else Qt.ToolButtonTextBesideIcon)
        plain = QIcon.fromTheme("system-software-update", QIcon.fromTheme("view-refresh"))
        known = r.version if r else str(self.settings.value("atualizacoes/ultima", "") or "")
        if not (known and newer(known)):         # a última conferência já achou uma nova: verde desde a abertura
            b.setText(tr("Procurar atualização"))
            b.setToolTip(tr("Pergunta ao GitHub se há uma versão nova do app"))
            b.setAccessibleName(b.text())
            b.setIcon(plain)
            tema.style(b, "")
            return
        b.setText(panel.label() if panel is not None else tr("Atualizar para a {0}", known))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setToolTip(tr("Versão {0} disponível: ver as novidades e instalar", known))
        b.setAccessibleName(b.text())
        skipped = str(self.settings.value("atualizacoes/pular", "") or "") == known and not (panel is not None and panel.running())
        b.setIcon(plain if skipped else tema.tinted("system-software-update", tema.button_colors("positive")[1]))
        if skipped != getattr(self, "_update_plain", None) or not b.styleSheet():
            self._update_plain = skipped
            tema.style(b, "" if skipped else lambda: tema.tool_button("positive"))

    def open_update(self):
        """O painel com as novidades desce do botão; clicar no botão outra vez o fecha."""
        from .update_ui import UpdatePanel
        if self.pending_release is None:
            self._check_updates(manual=True)
            return
        if self.update_panel is not None and self.update_panel.release.version != self.pending_release.version \
                and not self.update_panel.running():
            self.update_panel.deleteLater()
            self.update_panel = None
        if self.update_panel is None:
            self.update_panel = UpdatePanel(self, self.pending_release, self.settings, button=self.update_button)
            self.update_panel.moved.connect(self._show_update)
            self.update_panel.reopen.connect(self._reopen_updated)
        if self.update_panel.isHidden():
            self.update_panel.open()
        else:
            self.update_panel.hide()

    def _reopen_updated(self):
        """Fecha (perguntando, se há trabalho a perder) e abre a versão que acabou de ser instalada."""
        from .update_ui import reopen
        kind = self.update_panel.kind
        if self.close():
            self.remember_tabs()
            reopen(kind)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.version_action.setVisible(self.width() >= 1180)      # estreita: o botão de atualizar não pode sair da barra
        if self.update_panel is not None and not self.update_panel.isHidden():
            self.update_panel.place()

    def _check_accounts(self):
        """Confere as contas pela internet em segundo plano, no máximo a cada accounts.EVERY (não pesa ao abrir)."""
        from . import accounts
        if not (accounts.filled(self.settings) and accounts.due(self.settings)) or self.accounts_check:
            return
        values = accounts.gather(self.settings)
        self.accounts_check = Check(lambda: accounts.check_online(values))
        self._accounts_values = values
        self.accounts_check.result.connect(self._accounts_checked)
        self.accounts_check.start()

    def _accounts_checked(self, out):
        from . import accounts
        if isinstance(out, Exception):
            return
        refused = accounts.store(self.settings, self._accounts_values, out)
        if refused:
            # aviso que fica: o ícone de Configurações vira alerta até a janela ser aberta
            text = (tr("{0} {1} a chave: veja Configurações → Status.",
                       tr(' e ').join(refused), tr('recusou') if len(refused) == 1 else tr('recusaram')))
            a = self.actions_by_name["configuracoes"]
            a.setIcon(QIcon.fromTheme("dialog-warning"))
            a.setToolTip(text)
            self.accounts_warning = text
            self.ws.hint.setText(text)

    # ---------------------------------------------------------------- montagem

    def createPopupMenu(self):
        """Sem o menu do Qt no botão direito da barra (mostrava só uma caixa sem nome, a de esconder a barra)."""
        return None

    def _toolbar(self):
        self.actions_by_name: dict[str, QAction] = {}      # nome em config.SHORTCUTS → ação
        tb = QToolBar(tr("Barra principal"))
        tb.setObjectName("barra")
        tb.setMovable(False)
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        for icon, text, slot, name, tip in (
                ("folder-open", tr("Abrir pasta"), lambda: self.ws.open_folder(), "abrir_pasta",
                 tr("Acrescenta uma pasta (temporada, filme) a esta aba")),
                ("folder-new", tr("Várias pastas"), lambda: self.ws.open_folders(), "varias_pastas",
                 tr("Acrescenta várias pastas de uma vez (Ctrl ou Shift na janela de escolha): vários filmes,\n"
                 "ou temporadas da mesma série")),
                ("list-add", tr("Adicionar arquivos"), lambda: self.ws.open_files(), "adicionar_arquivos",
                 tr("Acrescenta vídeos e legendas a esta aba")),
                ("view-history", tr("Histórico e desfazer…"), lambda: self.open_history(), "historico",
                 tr("O que já foi processado; dá para desfazer")),
                ("folder-download", tr("Abrir os vídeos que chegaram"), lambda: self.open_arrived(), "chegaram",
                 tr("Os vídeos novos da pasta vigiada (Configurações → Pastas)")),
                ("tab-new", tr("Nova aba"), lambda: self.new_tab(), "nova_aba",
                 tr("Outro trabalho (outra série, um filme), com opções próprias; abas processam ao mesmo tempo")),
                ("tab-close", tr("Fechar todas as abas"), lambda: self.close_all_tabs(), "fechar_todas",
                 tr("Fica só uma aba vazia; pergunta antes se houver vídeos ainda não processados")),
                ("edit-find", tr("Buscar legendas"), lambda: self.ws.search_online(), "buscar_legendas",
                 tr("Procura legendas no OpenSubtitles (e no SubDL, se tiver a chave) para os vídeos selecionados (ou todos) desta aba")),
                ("folder-videos", tr("Biblioteca…"), lambda: self.check_library(), "conferir",
                 tr("As pastas cadastradas em Configurações → Pastas")),
                ("folder", tr("Uma pasta…"), lambda: self.check_folder(), "verificar_pasta", tr("Uma série, uma temporada, um filme…")),
                ("video-x-generic", tr("Um ou mais arquivos…"), lambda: self.check_files(), "verificar_arquivos", tr("Só os vídeos que você escolher")),
                ("edit-clear-all", tr("Limpar"), lambda: self.ws.ask_clear(), "limpar", tr("Esvazia a lista desta aba"))):
            a = QAction(QIcon.fromTheme(icon), text, self)
            a.triggered.connect(slot)
            a.setToolTip(tip)
            self.actions_by_name[name] = a
            if name in ("abrir_pasta", "varias_pastas", "adicionar_arquivos", "chegaram", "historico", "nova_aba", "fechar_todas",
                        "conferir", "verificar_pasta", "verificar_arquivos"):
                self.addAction(a)              # ficam nos botões Abrir, Abas e Verificar; o atalho vale com o menu fechado
            else:
                tb.addAction(a)
            if name == "chegaram":
                a.setVisible(False)            # só quando chega algum
                tb.addWidget(self._open_button())
            elif name == "fechar_todas":
                self.tabs_btn = self._menu_button(tr("Abas"), "tab-new", tr("Cada aba é um trabalho (uma série, um filme), com opções "
                                                  "próprias"), ("nova_aba", "fechar_todas"))
                tb.addWidget(self.tabs_btn)
            elif name == "verificar_arquivos":
                tb.addWidget(self._check_button())
        info = QAction(tr("Informações"), self)          # sem botão na barra: o ícone fica acima da lista; aqui, só o F9
        info.setCheckable(True)
        info.setChecked(self.settings.value(info_key(), not compact_screen(), type=bool))
        info.toggled.connect(self._toggle_info)
        self.info_action = self.actions_by_name["informacoes"] = info
        self.addAction(info)
        tb.addSeparator()
        a = QAction(QIcon.fromTheme("configure", QIcon.fromTheme("preferences-system")), tr("Configurações"), self)
        a.triggered.connect(lambda: self.open_settings())
        self.actions_by_name["configuracoes"] = a
        tb.addAction(a)
        tb.addWidget(self._help_button())
        gap = QWidget()                                  # o resto fica no canto direito, embaixo dos botões da janela
        gap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(gap)
        self.version_label = QLabel(tr("Versão atual: {0}", __version__))
        self.version_label.setEnabled(False)             # cinza: só informação
        self.version_label.setContentsMargins(0, 0, 6, 0)
        self.version_action = tb.addWidget(self.version_label)
        b = QToolButton()
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setIcon(QIcon.fromTheme("system-software-update", QIcon.fromTheme("view-refresh")))
        b.clicked.connect(self.open_update)
        self.update_button = b
        tb.addWidget(b)
        self._show_update()
        from .menus import HoverMenus
        self.hover_menus = HoverMenus([b for b in tb.findChildren(QToolButton) if b.menu() is not None])

        for name, run_ in (                  # sem botão na barra: só o atalho (botão desligado não responde)
                ("fechar_aba", lambda: self.close_tab(self.tabs.currentIndex())),
                ("proxima_aba", lambda: self._step_tab(1)), ("aba_anterior", lambda: self._step_tab(-1)),
                ("marcar_arquivos", lambda: self.ws.mark_videos.click()),
                ("marcar_legendas", lambda: self.ws.mark_subs.click()),
                ("marcar_audios", lambda: self.ws.mark_audios.click()),
                ("manter_idiomas", lambda: self.ws.keep_btn.click()),
                ("adicionar_legenda", lambda: self.ws.add_sub.click()),
                ("faixas_de_outro", lambda: self.ws.add_other.click()),
                ("subir_faixa", lambda: self.ws.up.click()), ("descer_faixa", lambda: self.ws.down.click()),
                ("aplicar_todos", lambda: self.ws.apply_all.click()),
                ("sincronizar", lambda: self._on_selection(self.ws.auto_sync_new)),
                ("traduzir", lambda: self._on_selection(self.ws.translate)),
                ("transcrever", lambda: self._on_selection(lambda eps: self.ws.transcribe(eps, then_translate=True))),
                ("processar", lambda: self.ws.go.click()),
                ("parar", lambda: (self.ws.cancel if self.ws.busy() or self.ws.auto.running() else self.ws.ai_stop).click()),
                ("testar", lambda: self.ws.peek.click()), ("pasta_gerado", lambda: self.ws.open_out.click())):
            a = QAction(self)
            a.triggered.connect(run_)
            self.addAction(a)
            self.actions_by_name[name] = a
        self.tips = {n: a.toolTip() for n, a in self.actions_by_name.items()}
        self.apply_shortcuts()

    def _help_button(self) -> QToolButton:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for group in (
                (("help-contents", tr("Documentação"), lambda: self.open_help(), "ajuda", tr("Como usar o app, sem precisar de internet")),
                 ("input-keyboard", tr("Atalhos de teclado"), lambda: self.open_settings("atalhos"), "", ""),
                 ("internet-web-browser", tr("Wiki na internet"), lambda: QDesktopServices.openUrl(QUrl(WIKI_URL)), "", "")),
                (("view-calendar-whatsnew", tr("Novidades desta versão"), lambda: self.open_help(tr("Novidades")), "",
                  tr("O que mudou nesta versão; as anteriores estão nas releases do GitHub")),),
                (("tools-report-bug", tr("Relatar um erro…"), lambda: ReportDialog(self).exec(), "relatar",
                  tr("Abre uma issue no GitHub já preenchida com o erro e o registro do app")),),
                (("help-about", tr("Sobre o {0}", APP), self.about, "", ""),)):
            if menu.actions():
                menu.addSeparator()
            for icon, text, slot, name, tip in group:
                a = QAction(QIcon.fromTheme(icon), text, self)
                a.triggered.connect(slot)
                a.setToolTip(tip)
                menu.addAction(a)
                if name:
                    self.actions_by_name[name] = a
                    self.addAction(a)              # o atalho vale com o menu fechado
        b = MenuButton()
        b.setText(tr("Ajuda"))
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)           # senão a janela abre com ele em destaque
        b.setIcon(QIcon.fromTheme("help-contents", QIcon.fromTheme("help-about")))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMenu(menu)
        self.help_btn = b
        return b

    def open_history(self, select: list = ()):
        dlg = HistoryDialog(self, self.settings, select, lambda: any(ws.busy_muxing() for ws in self.workspaces()))
        dlg.undone.connect(self._undone)
        dlg.exec()

    def _undone(self, done: list):
        for ws in self.workspaces():
            ws.forget_done(done)

    def _open_button(self) -> QToolButton:
        """Clique: abre uma pasta. Seta: as outras formas de abrir."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for name in ("abrir_pasta", "varias_pastas", "adicionar_arquivos", "chegaram"):
            menu.addAction(self.actions_by_name[name])
        menu.addSeparator()
        menu.addAction(self.actions_by_name["historico"])
        b = QToolButton()
        b.setText(tr("Abrir"))
        b.setIcon(QIcon.fromTheme("folder-open"))
        b.setToolTip(tr("Abrir uma pasta. Na seta: várias pastas ou arquivos soltos"))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setPopupMode(QToolButton.MenuButtonPopup)
        b.setMenu(menu)
        b.clicked.connect(self.actions_by_name["abrir_pasta"].trigger)
        self.open_btn = b
        return b

    # ---------------------------------------------------------------- programa de mídia e biblioteca

    def look_for_media(self):
        """Qual programa de mídia está neste computador (só pergunta a ele mesmo, em segundo plano)."""
        if config.media_choice(self.settings):
            return
        self.media_check = Check(mediaserver.detect)
        self.media_check.result.connect(self._media_found)
        self.media_check.start()

    def _media_found(self, found):
        if isinstance(found, Exception):
            return
        config.remember_media(self.settings, found)
        before = library.program()
        config.apply_media(self.settings)
        if library.program() is not before:
            for ws in self.workspaces():
                ws.refresh_media_names()

    def _menu_button(self, text: str, icon: str, tip: str, names: tuple) -> QToolButton:
        """Botão da barra que só abre um menu com estas ações."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for name in names:
            menu.addAction(self.actions_by_name[name])
        b = MenuButton()
        b.setText(text)
        b.setIcon(QIcon.fromTheme(icon))
        b.setToolTip(tip)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMenu(menu)
        return b

    def _check_button(self) -> QToolButton:
        b = self.check_btn = self._menu_button(
            tr("Verificar"), "checkbox", tr("Acha problemas nos vídeos que você já tem (legenda, sincronia, nomes) e ajuda a corrigir"),
            ("conferir", "verificar_pasta", "verificar_arquivos"))
        b.menu().aboutToShow.connect(self._name_check)
        self._name_check()
        return b

    def _name_check(self):
        p = library.program()
        self.actions_by_name["conferir"].setText(tr("Biblioteca…") if p.key == "outro" else tr("Biblioteca {0}…", p.of))

    def _checker(self) -> CheckWindow:
        if self.checker is None or not self.checker.isVisible() and self.checker.scan is None:
            if self.checker is not None:
                self.checker.deleteLater()     # as bibliotecas e o idioma podem ter mudado
            self.checker = CheckWindow(self, self.settings)
            self.checker.fix.connect(self.open_fixes)
            self.checker.opened.connect(self._fixes_opened)
            self.checker.settings_wanted.connect(self.open_settings)
            self.checker.working.connect(self._refresh_taskbar)
        self.checker.show()
        self.checker.raise_()
        self.checker.activateWindow()
        return self.checker

    def check_library(self):
        self._checker().library()

    def check_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Pasta para verificar"), start_dir(self.settings))
        if d:
            self._checker().run([Path(d)])

    def check_files(self, videos: list | None = None):
        if not videos:
            videos, _ = QFileDialog.getOpenFileNames(self, tr("Vídeos para verificar"), start_dir(self.settings),
                                                     tr("Vídeos ({0})", ' '.join('*' + x for x in sorted(naming.VIDEO_EXTS))))
        if videos:
            self._checker().run([Path(v) for v in videos])

    def open_fixes(self, title: str, found: list):
        """Uma obra da verificação abre numa aba própria."""
        ws = self.ws if not self.ws.episodes and not self.ws.sources and not self.ws.busy() else self.new_tab()
        self.first_fix = self.first_fix or ws
        ws.open_fixes(found)
        self.raise_()
        self.activateWindow()

    def _fixes_opened(self):
        """Várias temporadas: mostra a primeira."""
        if self.first_fix is not None:
            self.tabs.setCurrentWidget(self.first_fix)
        self.first_fix = None

    def open_help(self, page: str = "Home"):
        """Uma janela só, que fica aberta ao lado; chamar de novo traz para a frente."""
        if self.help is None:
            self.help = HelpWindow(self, page)
        elif page != "Home":
            self.help.go(page)
        self.help.show()
        self.help.raise_()
        self.help.activateWindow()

    def apply_shortcuts(self):
        for name, a in self.actions_by_name.items():
            keys = QKeySequence(config.shortcut(self.settings, name))
            a.setShortcut(keys)
            a.setToolTip(self.tips[name] + (f" ({keys.toString(QKeySequence.NativeText)})" if not keys.isEmpty() else ""))

    def _step_tab(self, step: int):
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % max(self.tabs.count(), 1))

    def _on_selection(self, fn):
        eps = self.ws.ready_selection()
        if eps:
            fn(eps)

    def open_settings(self, page: str = "status"):
        if getattr(self, "accounts_warning", ""):
            a = self.actions_by_name["configuracoes"]
            a.setIcon(QIcon.fromTheme("configure", QIcon.fromTheme("preferences-system")))
            a.setToolTip(tr("Configurações"))
            self.accounts_warning = ""
        def metadata():
            return tmdb_key(self.settings), config.metadata_language(self.settings)
        before = metadata()

        def refresh(saved: bool):
            nonlocal before
            now = metadata()
            if saved:
                self.apply_style()
                self.apply_appearance()
                config.apply_languages(self.settings)
                config.apply_media(self.settings)
                self.apply_shortcuts()
                self.apply_watch()
                for ws in self.workspaces():
                    ws.show_info(self.info_action.isChecked())      # a dica do botão mostra o atalho
            if saved or now != before:
                for ws in self.workspaces():
                    ws.settings_changed(now != before)
            before = now
        language = choose()
        dlg = SettingsDialog(self, self.settings, page)
        dlg.applied.connect(lambda: refresh(True))                  # botão Aplicar: a janela continua aberta
        dlg.previewed.connect(self._preview_look)
        saved = dlg.exec() == QDialog.Accepted
        self.look_preview = None
        dlg.deleteLater()
        refresh(saved)
        if not saved:
            self.apply_appearance()                                 # Cancelar: volta às cores gravadas
        if choose() != LANG and choose() != language:
            self._offer_restart()

    def _offer_restart(self):
        """O idioma da interface é lido ao abrir: trocou, oferece reabrir (fechar pergunta, se há trabalho a perder)."""
        from .update_ui import reopen
        box = QMessageBox(QMessageBox.Question, APP, tr("Reiniciar o ApposoFlix para mudar o idioma?"), parent=self)
        if any(ws.sources for ws in self.workspaces()):
            box.setInformativeText(tr("As mesmas pastas e arquivos abrem de novo, mas as escolhas feitas aqui (faixas, nomes, sincronia) "
                                      "se perdem."))
        now = box.addButton(tr("Reiniciar agora"), QMessageBox.AcceptRole)
        box.addButton(tr("Depois"), QMessageBox.RejectRole)
        box.setDefaultButton(now)
        box.exec()
        if box.clickedButton() is not now:
            return
        self.restarting = True                 # esta janela já avisou do que se perde: não pergunta de novo
        closed = self.close()
        self.restarting = False
        if closed:
            from .updates import how_installed
            self.remember_tabs()
            reopen(how_installed())

    @staticmethod
    def _comeback_file() -> Path:
        return config.cache_dir() / "reabrir.json"

    def remember_tabs(self):
        """O app vai reiniciar: guarda o que está aberto em cada aba, para restore_tabs."""
        comeback.save(self._comeback_file(), [ws.sources for ws in self.workspaces()], self.tabs.currentIndex())

    def restore_tabs(self):
        tabs, current = comeback.take(self._comeback_file())
        for i, paths in enumerate(tabs):
            self.ws.add_paths(paths) if i == 0 else self.new_tab(paths)
        if tabs:
            self.tabs.setCurrentIndex(current)

    def _preview_look(self, mode: tuple, accent: str, scheme: str):
        """Cores escolhidas nas Configurações, ainda sem gravar: já aparecem no app."""
        self.look_preview = (mode, accent, scheme)
        self.apply_appearance()

    def ai_busy(self) -> bool:
        return any(ws.busy_ai() for ws in self.workspaces())

    def subtitles_in_use(self) -> set[Path]:
        """Legendas de arquivo nas abas abertas (não podem ser apagadas agora)."""
        return {t.path for ws in self.workspaces() for ep in ws.episodes for t in ep.tracks or [] if t.external}

    def notify(self, title: str, text: str):
        """Tarefa demorada terminou: notificação do sistema, conforme Configurações → Geral."""
        when = config.notify_when(self.settings)
        if when == "nunca" or (when == "fundo" and QApplication.activeWindow() is not None):
            return
        notify.send(title, text)
        QApplication.alert(self)               # destaca o app na barra de tarefas

    def _model_ended(self, name: str, removed: bool, error: str):
        if not removed and error != "parado":
            self.notify(tr("Modelo não instalado") if error else tr("Modelo instalado"), f"{name}: {error}" if error else
                        tr("{0} está pronto para traduzir.", name))

    def _toggle_info(self, on: bool):
        ws = self.ws
        if ws is not None and ws.info.isHidden() != on:      # fechada sozinha (janela estreita): o F9 abre
            on = ws.info.isHidden()
            self.info_action.blockSignals(True)
            self.info_action.setChecked(on)
            self.info_action.blockSignals(False)
        self.settings.setValue(info_key(), on)
        for ws in self.workspaces():
            ws.show_info(on)

    def about(self):
        from .tmdb import LOGO, NOTICE
        box = QMessageBox(QMessageBox.NoIcon, tr("Sobre o {0}", APP), "", QMessageBox.Ok, self)
        box.setOption(QMessageBox.Option.DontUseNativeDialog)      # a janela do KDE não mostra o logotipo
        box.setIconPixmap(app_icon().pixmap(96, 96))
        tema.links(box)
        box.setText(
            f"<h3>{APP} {__version__}</h3><p><i>{TAGLINE[0].upper() + TAGLINE[1:]}.</i></p>"
            + tr("<p>Junta legendas e escolhe áudios de temporadas inteiras de uma vez, em MKV ou MP4, sem recomprimir "
                 "o áudio, com nomes e pastas no padrão do Jellyfin, Plex, Emby e Kodi.</p>")
            + tr("<p>Usa o ffmpeg; whisper.cpp para transcrever; Ollama para traduzir; legendas do "
            "<a href='https://www.opensubtitles.com'>OpenSubtitles.com</a> e do <a href='https://subdl.com'>SubDL</a>; informações e pôsteres do "
            "<a href='https://www.themoviedb.org'>TMDB</a>; onde assistir, <a href='https://www.justwatch.com'>JustWatch</a> (pelo TMDB); animes com dublagem, "
            "<a href='https://mydublist.com'>MyDubList</a> (CC BY 4.0) e <a href='https://github.com/Fribb/anime-lists'>anime-lists</a> (ODbL).</p>")
            + f"<p><img src='{LOGO}' height='14'><br><small>{NOTICE}</small></p>"
            f"<p><small>{LEGAL}</small></p>"
            + tr("<p><a href='https://github.com/mniceas/apposoflix'>github.com/mniceas/apposoflix</a> · © 2026 Matheus Nicéas · software livre, sem garantia, sob a licença "
            "<a href='https://www.gnu.org/licenses/gpl-3.0.html'>GPL-3.0</a></p>"))
        box.exec()

    @property
    def ws(self) -> Workspace:
        return self.tabs.currentWidget()

    def workspaces(self) -> list[Workspace]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def new_tab(self, paths=None) -> Workspace:
        ws = Workspace(self.settings)
        ws.info_toggled.connect(self.info_action.setChecked)
        ws.settings_wanted.connect(self.open_settings)
        ws.check_wanted.connect(self.check_files)
        ws.history_wanted.connect(self.open_history)
        ws.work_done.connect(self.notify)
        ws.progress_changed.connect(self._refresh_progress)
        ws.busy_changed.connect(self._refresh_taskbar)
        ws.name_changed.connect(self._refresh_progress)
        i = self.tabs.addTab(ws, ws.display_name())
        self.tabs.setCurrentIndex(i)
        if paths:
            ws.add_paths(paths)
        return ws

    def close_tab(self, i):
        ws = self.tabs.widget(i)
        if ws is None:
            return
        busy = [ws.display_name()] if ws.busy_muxing() or ws.busy_ai() else []
        if not confirm_loss(self, busy, [ws], tr("Parar e fechar a aba") if busy else tr("Fechar sem processar")):
            return
        self._drop_tab(ws)
        if self.tabs.count() == 0:
            self.new_tab()
        self._refresh_progress()

    def _drop_tab(self, ws):
        ws.shutdown()
        self.tabs.removeTab(self.tabs.indexOf(ws))
        ws.deleteLater()

    def _tab_menu(self, pos):
        """Botão direito nas abas: "Fechar esta aba" é a que está debaixo do mouse, não a aberta."""
        bar = self.tabs.tabBar()
        ws = self.tabs.widget(bar.tabAt(pos))
        menu = QMenu(self)
        menu.addAction(self.actions_by_name["nova_aba"])
        if ws is not None:
            menu.addAction(QIcon.fromTheme("tab-close"), tr("Fechar esta aba"), lambda: self.close_tab(self.tabs.indexOf(ws)))
        menu.addAction(self.actions_by_name["fechar_todas"])
        menu.exec(bar.mapToGlobal(pos))
        menu.deleteLater()

    def close_all_tabs(self):
        """Uma pergunta só, para todas; sobra uma aba vazia."""
        old = self.workspaces()
        busy = [ws.display_name() for ws in old if ws.busy_muxing() or ws.busy_ai()]
        if not confirm_loss(self, busy, old, tr("Parar e fechar todas") if busy else tr("Fechar todas sem processar")):
            return
        self.new_tab()
        for ws in old:
            self._drop_tab(ws)
        self._refresh_progress()

    def apply_style(self):
        """Configurações → Aparência → Estilo dos controles ("" = o do sistema: não troca nada)."""
        name = config.widget_style(self.settings)
        if name or tema._startup_style:
            tema.apply_style(name)

    def apply_appearance(self):
        """Configurações → Aparência: modo de cor (igual ao sistema, claro, escuro, pelo horário) e cor de destaque."""
        mode, accent, scheme = getattr(self, "look_preview", None) or (
            config.appearance(self.settings), config.accent(self.settings), config.color_scheme(self.settings))
        if mode[0] == "sistema" and not accent and not scheme and not tema.forced():
            return                                   # o caso comum não lê nada a cada minuto
        tema.apply_appearance(*mode, accent=accent, scheme=scheme)
        if tema.forced() and not getattr(self, "listening", False):
            # com cores forçadas a paleta do Qt não muda sozinha: ouvir o aviso do sistema (D-Bus) para conferir na hora.
            # Só aqui: no caso comum (igual ao sistema) o módulo de D-Bus nem é carregado ao abrir.
            self.listening = tema.listen_system(self.apply_appearance)

    def _theme_changed(self):
        """Tema trocado com o app aberto: as folhas de estilo já foram refeitas (tema.style); aqui, o que é pintado à mão."""
        if not hasattr(self, "tabs"):
            return                                   # ainda montando a janela (estilo/cores aplicados ao abrir)
        for ws in self.workspaces():
            ws._refresh_go()
            ws._tint_go()
            for ep in ws.episodes:
                if ep.row is not None and ep.row < ws.table.rowCount():
                    ws._paint_done(ep)
            if ws.current is not None:
                ws._rebuild_tracks()
        self._refresh_progress()

    # ---------------------------------------------------------------- progresso

    def _refresh_progress(self):
        total_jobs = done = 0.0
        running = 0
        for i, ws in enumerate(self.workspaces()):
            value = ws.progress_value()
            name = ws.display_name()
            original = ws.original_name()
            if len(name) > 40:
                name = name[:38] + "…"
            elif original and len(name) + len(original) <= 45:      # comprido demais: só na dica
                name += f" · {original}"
            if value is not None:
                running += 1
                self.tabs.setTabText(i, f"{name} — {value * 100:.0f}%")
                self.tabs.setTabIcon(i, QIcon.fromTheme("media-playback-start"))
                total_jobs += ws.jobs_total
                done += value * ws.jobs_total
            else:
                complete = ws.all_done()
                self.tabs.setTabText(i, name + (" ✔" if complete else f" ✔ {ws.finished_note}" if ws.finished_note else ""))
                self.tabs.setTabIcon(i, done_icon() if complete else QIcon())
            # aba toda processada: verde (texto e ícone); senão, a cor normal do tema
            self.tabs.tabBar().setTabTextColor(i, tema.color("positive") if value is None and ws.all_done() else QColor())
            self.tabs.setTabToolTip(i, "\n".join(([tr("Título original: {0}", original)] if original else []) + list(ws.sources)) or tr("aba vazia"))
        overall = done / total_jobs if total_jobs else None
        self._refresh_taskbar(overall)
        self._refresh_title(running, overall)

    def _overall(self) -> tuple[int, float | None]:
        """(abas processando, 0–1 do conjunto ou None)"""
        active = [(v, ws.jobs_total) for ws in self.workspaces() if (v := ws.progress_value()) is not None]
        total = sum(n for _, n in active)
        return len(active), sum(v * n for v, n in active) / total if total else None

    def _installer_moved(self, *_):
        self._refresh_taskbar()

    def _refresh_taskbar(self, overall: float | None = None):
        """O ícone na barra de tarefas: a porcentagem processando; uma onda em qualquer outra tarefa do app."""
        if overall is None:
            overall = self._overall()[1]
        busy = any(ws.main.running() or ws.auto.running() or ws.busy_ai() for ws in self.workspaces()) or installer().running() \
            or self.checker is not None and self.checker.scan is not None
        self.taskbar.update(overall, busy)

    def _refresh_title(self, running=None, overall=None):
        if running is None:
            running, overall = self._overall()
        if overall is None:
            self.setWindowTitle(f"{APP} — {TAGLINE}")
        else:
            tabs = tr(" ({0} abas)", running) if running > 1 else ""
            self.setWindowTitle(tr("{0:.0f}% processando{1} — {2}", overall * 100, tabs, APP))

    # ---------------------------------------------------------------- arrastar e soltar

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._fit_screen)

    def _fit_screen(self):
        """A janela nasce com o arranjo grande e só depois se reorganiza para a tela pequena: aí já cabe, mas continuava mais alta que ela."""
        room = self.screen().availableGeometry().size()
        if not (self.isMaximized() or self.isFullScreen()) and (self.height() > room.height() or self.width() > room.width()):
            self.resize(self.size().boundedTo(QSize(room.width(), room.height() - 40)))        # 40: a barra de título

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [host_path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        ws = self.ws
        if ws.takes_drop(e.position().toPoint(), self, paths):
            ws.bring_from(donor.media_in(paths))
            return
        # aba ocupada processando: o que chega vai para uma aba nova
        if ws.busy_muxing():
            ws = self.new_tab()
        ws.add_paths(paths)

    def _may_quit(self) -> bool:
        """Pergunta antes de sair com trabalho em andamento ou vídeos abertos ainda não processados."""
        busy = [ws.display_name() for ws in self.workspaces() if ws.busy_muxing() or ws.busy_ai()]
        if installer().running():
            busy.append(tr("instalando o modelo"))
        if self.update_panel is not None and self.update_panel.running():
            busy.append(tr("baixando a atualização"))
        return confirm_loss(self, busy, [] if self.restarting else self.workspaces(), tr("Parar e sair") if busy else tr("Sair sem processar"))

    def closeEvent(self, e):
        self.settings.setValue("janela/geometria", self.saveGeometry())
        self.ws.save_settings()
        if not self._may_quit():
            e.ignore()
            return
        if self.checker is not None:
            self.checker.stop()
        installer().stop()                     # o Ollama guarda o que já baixou
        if self.update_panel is not None:
            self.update_panel.shutdown()
        for ws in self.workspaces():
            ws.shutdown()
        self.taskbar.update(None)
        e.accept()


def main():
    desktop_language()
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())
    try:
        logbook.install(Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "registro")
        watch_qt()
    except OSError as e:                # sem registro o app funciona igual
        print(tr("registro desligado: {0}", e), file=sys.stderr)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        QMessageBox.critical(None, APP, tr("O ApposoFlix precisa do ffmpeg. Instale com: sudo dnf install ffmpeg"))
        return 1
    undone = mkvedit.recover(config.cache_dir() / "etiquetas")     # a luz caiu no meio de uma mudança de etiquetas?
    w = MainWindow()
    if undone:
        logbook.log.warning("%d cabeçalho(s) de MKV devolvidos ao que eram", len(undone))
        w.ws.say(tr("A mudança de etiquetas foi interrompida da última vez; o arquivo voltou ao que era: ")
                 + ", ".join(p.name for p in undone) + ".", "warning")
    online_config(w.settings), tmdb_key(w.settings)      # chaves e senha nunca vão para o registro
    watcher = ErrorWatcher(w)
    w.show()
    QTimer.singleShot(500, watcher.check_last_time)
    QTimer.singleShot(0, w.look_for_media)
    w.restore_tabs()
    if len(sys.argv) > 1:
        w.ws.add_paths(sys.argv[1:])
    code = app.exec()
    logbook.close()
    if running_threads() or checks_running() or installer().running():        # um pedido ao Ollama ainda sem resposta: sair já (o Qt derrubaria o app)
        os._exit(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
