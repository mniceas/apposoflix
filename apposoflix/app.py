"""Interface do ApposoFlix (PySide6).

Cada aba é um trabalho independente (uma série, um filme…): lista de vídeos, faixas de cada vídeo,
opções de saída e processamento próprios. Abas diferentes processam ao mesmo tempo; a % aparece no
nome da aba e a soma de todas vira a barra verde no ícone da barra de tarefas.
"""
from __future__ import annotations

import os
import re
from collections import Counter
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QRadioButton, QSplitter,
    QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from . import __version__
from .match import Pair, SubtitleFile, pair, scan
from .naming import LANGUAGES, SUB_EXTS, clean_release_name, flag, series_name, subtitle_tags
from .plan import (
    Options, Track, apply_to, build, counterpart, external_track, keep_languages, language_name,
    space_problems, tracks_from,
)
from .portal import host_path
from .preview import audio_clip, subtitle_lines
from .probe import MediaInfo, ProbeError, probe
from .runner import Cancelled, run

APP = "ApposoFlix"
APP_ID = "io.github.mniceas.ApposoFlix"
LANG_CHOICES = [(k, f"{v.name or 'Indefinido'} ({k})") for k, v in LANGUAGES.items()]


@dataclass(eq=False)
class Episode:
    pair: Pair
    info: MediaInfo | None = None
    error: str = ""
    row: int = 0
    tracks: list[Track] | None = None     # None = ainda lendo o arquivo
    checked: bool = False                 # entra no processamento
    status: str = "lendo faixas…"
    status_tip: str = ""


# ------------------------------------------------------------------ trabalho em segundo plano

class ProbeWorker(QObject):
    done = Signal(object, object, str)   # Episode, MediaInfo|None, erro
    finished = Signal()

    def __init__(self, episodes):
        super().__init__()
        self.episodes = episodes
        self.stop = False

    def work(self):
        for ep in self.episodes:
            if self.stop:
                break
            try:
                self.done.emit(ep, probe(ep.pair.video), "")
            except ProbeError as e:
                self.done.emit(ep, None, str(e))
        self.finished.emit()


class MuxWorker(QObject):
    started_ep = Signal(object)
    progress = Signal(object, float)
    ep_done = Signal(object, str, str)  # Episode, status ("ok"/"erro"/"cancelado"), mensagem
    finished = Signal()

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs          # [(Episode, Plan)]
        self.stop = False

    def work(self):
        for ep, plan in self.jobs:
            if self.stop:
                self.ep_done.emit(ep, "cancelado", "")
                continue
            self.started_ep.emit(ep)
            try:
                final = run(plan, None, lambda f, e=ep: self.progress.emit(e, f), lambda: self.stop)
                note = ("; ".join(plan.warnings)) if plan.warnings else ""
                self.ep_done.emit(ep, "ok", f"{final.name}" + (f" — {note}" if note else ""))
            except Cancelled:
                self.ep_done.emit(ep, "cancelado", "")
            except Exception as e:  # noqa: BLE001 — mostra qualquer erro na linha e segue para a próxima
                self.ep_done.emit(ep, "erro", str(e))
        self.finished.emit()


class SyncWorker(QObject):
    started_ep = Signal(object)
    done = Signal(object, object, object, str)   # Episode, Track, SyncResult|None, erro
    finished = Signal()

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs          # [(Episode, Track)]
        self.stop = False

    def work(self):
        from .autosync import sync    # numpy só carrega quando precisa
        for ep, t in self.jobs:
            if self.stop:
                break
            self.started_ep.emit(ep)
            try:
                self.done.emit(ep, t, sync(ep.info, ep.tracks, t), "")
            except Exception as e:  # noqa: BLE001
                self.done.emit(ep, t, None, str(e))
        self.finished.emit()


class OnlineSearchWorker(QObject):
    """Login (opcional) + busca no OpenSubtitles para cada vídeo."""
    done = Signal(object, object, str)     # Episode, [Result], erro
    failed = Signal(str)                   # erro geral (login, chave)
    finished = Signal()

    def __init__(self, client, username, password, episodes, languages):
        super().__init__()
        self.client, self.username, self.password = client, username, password
        self.episodes, self.languages = episodes, languages
        self.stop = False

    def work(self):
        from .opensubs import OSError_
        try:
            if self.username and self.password:
                self.client.login(self.username, self.password)
        except OSError_ as e:
            self.failed.emit(str(e))
            self.finished.emit()
            return
        for ep in self.episodes:
            if self.stop:
                break
            k = ep.pair.key
            query = series_name(ep.pair.video) if k else clean_release_name(ep.pair.video.stem)
            try:
                res = self.client.search(ep.pair.video, self.languages, query=query,
                                         season=(k.season or 1) if k else None, episode=k.episode if k else None)
                self.done.emit(ep, res, "")
            except OSError_ as e:
                self.done.emit(ep, [], str(e))
        self.finished.emit()


class DownloadWorker(QObject):
    done = Signal(object, object, object, str)   # Episode, Result, Path|None, erro
    finished = Signal()

    def __init__(self, client, jobs, folder: Path):
        super().__init__()
        self.client, self.jobs, self.folder = client, jobs, folder
        self.stop = False

    def work(self):
        from .opensubs import OSError_, QuotaExceeded
        for ep, res in self.jobs:
            if self.stop:
                break
            code = "pt-BR" if res.language == "pt-br" else res.language
            dest = self.folder / f"{ep.pair.video.stem} [OpenSubtitles {res.file_id}].{code}.srt"
            try:
                self.done.emit(ep, res, self.client.download(res, dest), "")
            except QuotaExceeded as e:
                self.done.emit(ep, res, None, str(e))
                break
            except OSError_ as e:
                self.done.emit(ep, res, None, str(e))
        self.finished.emit()


class TranscribeWorker(QObject):
    started_ep = Signal(object)
    progress = Signal(object, float)
    done = Signal(object, object, object, str)   # Episode, Track (áudio), Path|None, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path):
        super().__init__()
        self.jobs, self.folder = jobs, folder
        self.stop = False

    def work(self):
        from .transcribe import TranscribeError, WHISPER_LANG, transcribe
        for ep, audio in self.jobs:
            if self.stop:
                break
            self.started_ep.emit(ep)
            code = WHISPER_LANG.get(audio.language, "und")
            dest = self.folder / f"{ep.pair.video.stem} [transcrição].{code}.srt"
            try:
                path = transcribe(ep.info, audio, dest, lambda f, e=ep: self.progress.emit(e, f), lambda: self.stop)
                self.done.emit(ep, audio, path, "")
            except TranscribeError as e:
                self.done.emit(ep, audio, None, str(e))
            except Exception as e:  # noqa: BLE001
                self.done.emit(ep, audio, None, str(e))
        self.finished.emit()


class TranslateWorker(QObject):
    started_ep = Signal(object)
    progress = Signal(object, float)
    done = Signal(object, object, object, str)   # Episode, Track (origem), Path|None, erro
    finished = Signal()

    def __init__(self, jobs, folder: Path, model: str, reviewer: str | None):
        super().__init__()
        self.jobs, self.folder, self.model, self.reviewer = jobs, folder, model, reviewer
        self.stop = False

    def work(self):
        from .transcribe import subtitle_cues, write_srt
        from .translate import model_for, translate_cues
        for ep, track in self.jobs:
            if self.stop:
                break
            self.started_ep.emit(ep)
            try:
                cues = subtitle_cues(ep.info, track)
                title = series_name(ep.pair.video) if ep.pair.key else clean_release_name(ep.pair.video.stem)
                out = translate_cues(cues, track.language, model_for(self.model), title=title,
                                     reviewer=model_for(self.reviewer) if self.reviewer else None,
                                     progress=lambda f, e=ep: self.progress.emit(e, f), should_stop=lambda: self.stop)
                if track.offset or track.scale != 1:      # a tradução já sai com a sincronia da original
                    for c in out:
                        c.start, c.end = c.start * track.scale + track.offset, c.end * track.scale + track.offset
                    out = [c for c in out if c.end > 0]
                dest = self.folder / f"{ep.pair.video.stem} [tradução].pt-BR.srt"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(write_srt(out), encoding="utf-8")
                self.done.emit(ep, track, dest, "")
            except Exception as e:  # noqa: BLE001
                self.done.emit(ep, track, None, str(e))
        self.finished.emit()


class ModelDownloadWorker(QObject):
    progress = Signal(float)
    done = Signal(str)          # erro ("" = ok)
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.stop = False

    def work(self):
        from .transcribe import download_model
        try:
            download_model(self.progress.emit, lambda: self.stop)
            self.done.emit("")
        except Exception as e:  # noqa: BLE001
            self.done.emit(str(e))
        self.finished.emit()


# ------------------------------------------------------------------ utilidades

COL_EP, COL_VIDEO, COL_FORMAT, COL_AUDIO, COL_SUBS, COL_STATUS = range(6)
EP_HEADERS = ["Ep.", "Vídeo", "Formato", "Áudios", "Legendas", "Situação"]
TRACK_HEADERS = ["Manter", "Tipo", "De onde", "Formato", "Idioma", "Nome da faixa", "Padrão", "Forçada",
                 "Sincronia", ""]
T_KEEP, T_KIND, T_FROM, T_FMT, T_LANG, T_TITLE, T_DEFAULT, T_FORCED, T_SYNC, T_PREVIEW = range(len(TRACK_HEADERS))
VIDEO_CODECS = {"h264": "H.264", "hevc": "HEVC", "av1": "AV1", "mpeg4": "MPEG-4", "vp9": "VP9",
                "mpeg2video": "MPEG-2", "vc1": "VC-1"}


def app_icon() -> QIcon:
    """Ícone do app lido direto do arquivo (Flatpak, RPM ou código-fonte).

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


def gb(size: int) -> str:
    return f"{size / 1024**3:.1f} GB".replace(".", ",") if size >= 1024**3 else f"{size / 1024**2:.0f} MB"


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
        parts.append("sem vídeo")
    size = info.size or (info.path.stat().st_size if info.path.exists() else 0)
    parts.append(gb(size))
    mins = int(info.duration // 60)
    tip = f"{mins // 60}h{mins % 60:02d}" if mins >= 60 else f"{mins} min"
    if v and v.width:
        tip += f" · {v.width}×{v.height}"
    if info.duration:
        tip += f" · {size * 8 / info.duration / 1e6:.1f} Mbps"
    return " · ".join(parts), tip


def summary(tracks: list[Track], kind: str, limit: int = 5) -> tuple[str, str]:
    """Resumo compacto com bandeiras (🇧🇷★ 🇧🇷F 🇺🇸 +30) e a dica com a lista completa."""
    kept = [t for t in tracks if t.kind == kind and t.keep]
    removed = sum(1 for t in tracks if t.kind == kind and not t.keep)
    # padrão primeiro, depois na ordem do arquivo
    shown = sorted(kept, key=lambda t: not t.default)
    items = [flag(t.language) + ("★" if t.default else "") + ("F" if t.forced else "") + ("+" if t.external else "")
             for t in shown[:limit]]
    text = " ".join(items) or "nenhuma"
    if len(kept) > limit:
        text += f" +{len(kept) - limit}"
    if removed:
        text += f"  (−{removed})"
    tip = "\n".join(f"{flag(t.language)} " + ("arquivo " + t.path.name if t.external else "no vídeo")
                    + f": {language_name(t.language) or t.language}"
                    + (f" “{t.final_title()}”" if t.final_title() else "")
                    + (" · padrão" if t.default else "") + (" · forçada" if t.forced else "")
                    + (" · SDH" if t.sdh else "") for t in kept)
    tip += ("\n" if tip else "") + (f"\n{removed} removida(s)" if removed else "")
    return text, (tip + "\n★ = padrão · F = forçada · + = de arquivo").strip()


def centered(w):
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setAlignment(Qt.AlignCenter)
    lay.addWidget(w)
    return box


class TaskbarProgress:
    """Barra de progresso no ícone da barra de tarefas (KDE/GNOME: sinal Unity LauncherEntry)."""

    def __init__(self):
        self.last = None
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusMessage
            self.bus, self.Message = QDBusConnection.sessionBus(), QDBusMessage
        except ImportError:
            self.bus = None

    def update(self, value: float | None):
        state = None if value is None else round(value, 2)
        if state == self.last or self.bus is None or not self.bus.isConnected():
            return
        self.last = state
        msg = self.Message.createSignal("/io/github/mniceas/ApposoFlix", "com.canonical.Unity.LauncherEntry", "Update")
        msg.setArguments([f"application://{APP_ID}.desktop",
                          {"progress": float(state or 0.0), "progress-visible": state is not None}])
        self.bus.send(msg)


SESSION = {"password": ""}     # senha do OpenSubtitles só na memória (se não pediu para lembrar)
CONSUMERS_URL = "https://www.opensubtitles.com/consumers"


def online_config(settings: QSettings) -> dict:
    langs = [x.strip().lower() for x in str(settings.value("opensubtitles/idiomas", "pt-br, eng")).split(",") if x.strip()]
    return {"api_key": str(settings.value("opensubtitles/chave", "") or "").strip(),
            "user": str(settings.value("opensubtitles/usuario", "") or "").strip(),
            "password": SESSION["password"] or str(settings.value("opensubtitles/senha", "") or ""),
            "languages": langs or ["pt-br", "eng"]}


def translate_config(settings: QSettings) -> dict:
    return {"model": str(settings.value("traducao/modelo", "translategemma:4b") or "translategemma:4b"),
            "reviewer": str(settings.value("traducao/revisao", "") or "")}


class SettingsDialog(QDialog):
    def __init__(self, parent, settings: QSettings):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(f"{APP} — Configurações")
        lay = QVBoxLayout(self)
        box = QGroupBox("Legendas na internet (OpenSubtitles.com)")
        outer = QVBoxLayout(box)
        f = QFormLayout()
        cfg = online_config(settings)
        intro = QLabel("A busca acha legendas prontas, de preferência as feitas para o seu arquivo exato "
                       "(já sincronizadas). Precisa de uma <b>chave da API</b>, criada (grátis) em "
                       f"<a href='{CONSUMERS_URL}'>opensubtitles.com/consumers</a> com uma conta do site. "
                       "Usuário e senha são opcionais: com login a cota diária de downloads é maior.")
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        intro.setMinimumWidth(520)
        outer.addWidget(intro)
        outer.addLayout(f)
        self.key = QLineEdit(cfg["api_key"])
        self.key.setPlaceholderText("cole aqui a chave da API")
        f.addRow("Chave da API:", self.key)
        self.user = QLineEdit(cfg["user"])
        self.user.setPlaceholderText("nome de usuário do site (não o e-mail)")
        f.addRow("Usuário:", self.user)
        self.password = QLineEdit(cfg["password"])
        self.password.setEchoMode(QLineEdit.Password)
        f.addRow("Senha:", self.password)
        self.remember = QCheckBox("Lembrar a senha neste computador")
        self.remember.setChecked(bool(settings.value("opensubtitles/senha", "")))
        self.remember.setToolTip("Fica no arquivo de configurações do ApposoFlix, legível só pela sua conta\n"
                                 "(não é criptografada). Desmarcado: o app pede de novo quando abrir.")
        f.addRow(self.remember)
        self.langs = QLineEdit(", ".join(cfg["languages"]))
        self.langs.setToolTip("Em ordem de preferência. Ex.: pt-br, eng, spa, jpn")
        f.addRow("Idiomas:", self.langs)
        lay.addWidget(box)

        from .translate import installed_models
        tbox = QGroupBox("Tradução automática (Ollama, no seu computador)")
        tf = QFormLayout(tbox)
        models = installed_models()
        self.tr_model = QComboBox()
        self.tr_review = QComboBox()
        self.tr_review.addItem("Não revisar", "")
        for m in models:
            self.tr_model.addItem(m, m)
            self.tr_review.addItem(f"Revisar com {m} (mais lento)", m)
        cfg_t = translate_config(settings)
        if not models:
            self.tr_model.addItem("(o Ollama não está rodando ou não tem modelos)", "")
        i = self.tr_model.findData(cfg_t["model"])
        self.tr_model.setCurrentIndex(max(i, 0))
        self.tr_review.setCurrentIndex(max(self.tr_review.findData(cfg_t["reviewer"]), 0))
        self.tr_model.setToolTip("translategemma:4b foi o melhor no teste (legenda do Percy Jackson × legenda oficial).")
        self.tr_review.setToolTip("Segunda passada que relê a tradução com o contexto e corrige gênero, pronomes e\n"
                                  "nomes. No teste com modelos que cabem em 8 GB mudou pouco e demorou bem mais.")
        tf.addRow("Modelo:", self.tr_model)
        tf.addRow("Revisão:", self.tr_review)
        lay.addWidget(tbox)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(560, 0)

    def save(self):
        s = self.settings
        s.setValue("opensubtitles/chave", self.key.text().strip())
        s.setValue("opensubtitles/usuario", self.user.text().strip())
        s.setValue("opensubtitles/idiomas", self.langs.text().strip() or "pt-br, eng")
        SESSION["password"] = self.password.text()
        s.setValue("opensubtitles/senha", self.password.text() if self.remember.isChecked() else "")
        if self.tr_model.currentData():
            s.setValue("traducao/modelo", self.tr_model.currentData())
        s.setValue("traducao/revisao", self.tr_review.currentData() or "")
        s.sync()
        try:
            os.chmod(s.fileName(), 0o600)
        except OSError:
            pass
        self.accept()


def result_label(r) -> str:
    bits = [f"{flag(r.language)} {language_name(r.language) or r.language}"]
    if r.hash_match:
        bits.append("✔ feita para este arquivo")
    bits.append(r.release or r.file_name or f"#{r.file_id}")
    extra = []
    if r.hearing_impaired:
        extra.append("SDH")
    if r.foreign_parts_only:
        extra.append("só partes estrangeiras")
    if r.machine_translated:
        extra.append("tradução automática")
    extra.append(f"{r.downloads:,} downloads".replace(",", "."))
    return " · ".join(bits) + f"  ({', '.join(extra)})"


class OnlineDialog(QDialog):
    """Resultados por vídeo, com a melhor opção já escolhida; o usuário confere e baixa."""

    def __init__(self, parent, found: list[tuple[Episode, list, str]], languages: list[str]):
        super().__init__(parent)
        self.setWindowTitle("Legendas encontradas no OpenSubtitles")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Confira a escolha de cada vídeo. “✔ feita para este arquivo” já vem sincronizada; "
                             "as outras passam pela sincronia automática depois de baixar."))
        self.table = QTableWidget(len(found), 2)
        self.table.setHorizontalHeaderLabels(["Vídeo", "Legenda"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.combos = []
        for row, (ep, results, error) in enumerate(found):
            name = ep.pair.key.label() if ep.pair.key else ep.pair.video.name
            self.table.setItem(row, 0, QTableWidgetItem(name))
            self.table.item(row, 0).setToolTip(str(ep.pair.video))
            combo = QComboBox()
            combo.addItem("— não baixar —", None)
            for r in results[:25]:
                combo.addItem(result_label(r), r)
            if error:
                combo.setItemText(0, f"— erro: {error} —")
            elif not results:
                combo.setItemText(0, "— nada encontrado —")
            # já tem legenda completa no 1º idioma? não gasta a cota
            has_main = any(t.kind == "subtitle" and t.keep and not t.forced and t.language in
                           ({languages[0], "por"} if languages[0] == "pt-br" else {languages[0]})
                           for t in ep.tracks or [])
            best = results[0] if results else None
            if best and not has_main and best.language in languages:
                combo.setCurrentIndex(1)
            elif has_main:
                combo.setToolTip("Este vídeo já tem legenda no seu primeiro idioma; escolha uma se quiser mesmo assim.")
            self.table.setCellWidget(row, 1, combo)
            self.combos.append((ep, combo))
        lay.addWidget(self.table)
        self.count = QLabel()
        lay.addWidget(self.count)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = bb.addButton("Baixar escolhidas", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for _, c in self.combos:
            c.currentIndexChanged.connect(self._count)
        self._count()
        self.resize(1000, 420)

    def _count(self):
        n = len(self.chosen())
        self.count.setText(f"{n} legenda(s) para baixar (cada uma gasta 1 da cota diária).")
        self.ok.setEnabled(n > 0)

    def chosen(self):
        return [(ep, c.currentData()) for ep, c in self.combos if c.currentData() is not None]


# ------------------------------------------------------------------ "Manter só idiomas…"

class KeepDialog(QDialog):
    def __init__(self, parent, episodes: list[Episode], current: Episode):
        super().__init__(parent)
        self.setWindowTitle("Manter só alguns idiomas")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Marque os idiomas que ficam. Valem todas as faixas do idioma (inclusive forçadas e SDH)."))
        grid = QHBoxLayout()
        self.boxes: dict[str, dict[str, QCheckBox]] = {}
        for kind, title in (("audio", "Áudios"), ("subtitle", "Legendas")):
            group = QGroupBox(title)
            g = QGridLayout(group)
            counts: dict[str, int] = {}
            for ep in episodes:
                for t in ep.tracks or []:
                    if t.kind == kind:
                        counts[t.language] = counts.get(t.language, 0) + 1
            kept_now = {t.language for t in current.tracks if t.kind == kind and t.keep}
            self.boxes[kind] = {}
            order = sorted(counts, key=lambda k: (k not in ("pt-br", "por", "eng", "jpn"), language_name(k) or k))
            for i, k in enumerate(order):
                cb = QCheckBox(f"{flag(k)}  {language_name(k) or k}")
                cb.setToolTip(f"{counts[k]} faixa(s) em {len({id(e) for e in episodes})} vídeo(s)")
                cb.setChecked(k in kept_now)
                g.addWidget(cb, i % 12, i // 12)
                self.boxes[kind][k] = cb
            if not counts:
                g.addWidget(QLabel("nenhuma"), 0, 0)
            grid.addWidget(group)
        lay.addLayout(grid)
        self.only_this = QRadioButton(f"Só em “{current.pair.video.name}”")
        self.all = QRadioButton(f"Em todos os {len(episodes)} vídeos desta aba")
        group = QButtonGroup(self)
        for b in (self.all, self.only_this):
            group.addButton(b)
            lay.addWidget(b)
        (self.all if len(episodes) > 1 else self.only_this).setChecked(True)
        self.all.setEnabled(len(episodes) > 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def chosen(self, kind: str) -> set[str]:
        return {k for k, cb in self.boxes[kind].items() if cb.isChecked()}


# ------------------------------------------------------------------ uma aba

class Workspace(QWidget):
    progress_changed = Signal()       # a % desta aba mudou (ou terminou)
    name_changed = Signal()

    SAVED = (("container", "container"), ("compress", "compress"), ("encoder", "encoder"),
             ("out_mode", "out_mode"), ("name_mode", "name_mode"), ("title_mode", "title_mode"))

    def __init__(self, settings: QSettings):
        super().__init__()
        self.settings = settings
        self.episodes: list[Episode] = []
        self.leftover: list[SubtitleFile] = []
        self.current: Episode | None = None
        self.thread: QThread | None = None
        self.worker = None
        self.sources: list[str] = []
        self.sort_col, self.sort_desc = COL_EP, False
        self.jobs_total = self.jobs_done = 0
        self.job_fraction = 0.0
        self.finished_note = ""

        lay = QVBoxLayout(self)
        self.hint = QLabel()
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: palette(placeholder-text); padding: 6px;")
        lay.addWidget(self.hint)

        split = QSplitter(Qt.Vertical)
        split.addWidget(self._episode_table())
        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self._tracks_box(), 3)
        bl.addWidget(self._output_box(), 1)
        split.addWidget(bottom)
        split.setSizes([330, 400])
        lay.addWidget(split, 1)

        run_row = QHBoxLayout()
        self.total = QProgressBar()
        self.total.setFormat("%v de %m vídeos")
        self.total.hide()
        self.go = QPushButton(QIcon.fromTheme("media-playback-start"), "Processar vídeos marcados")
        self.go.setEnabled(False)
        self.go.clicked.connect(self.start)
        self.cancel = QPushButton(QIcon.fromTheme("process-stop"), "Parar")
        self.cancel.hide()
        self.cancel.clicked.connect(self.stop)
        run_row.addWidget(self.total, 1)
        run_row.addStretch()
        run_row.addWidget(self.cancel)
        run_row.addWidget(self.go)
        lay.addLayout(run_row)

        self.load_settings()
        self._hint()
        self._show_tracks()

    # ---------------------------------------------------------------- montagem

    def _episode_table(self):
        self.table = QTableWidget(0, len(EP_HEADERS))
        self.table.setHorizontalHeaderLabels(EP_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideMiddle)
        self.table.setToolTip("Clique num vídeo para ver e mudar as faixas dele · Ctrl/Shift: vários · "
                              "botão direito: mais opções · clique no cabeçalho para ordenar")
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(True)
        h.setSortIndicator(COL_EP, Qt.AscendingOrder)
        h.sectionClicked.connect(self._header_clicked)
        for c, width in ((COL_EP, 90), (COL_VIDEO, 380), (COL_FORMAT, 200), (COL_AUDIO, 110), (COL_SUBS, 190)):
            self.table.setColumnWidth(c, width)
        self.table.currentCellChanged.connect(lambda row, *_: self._select(row))
        self.table.itemSelectionChanged.connect(self._refresh_apply_label)
        self.table.itemChanged.connect(self._item_changed)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._episode_menu)
        return self.table

    def _tracks_box(self):
        self.tracks_box = QGroupBox("Faixas")
        v = QVBoxLayout(self.tracks_box)
        self.tracks = QTableWidget(0, len(TRACK_HEADERS))
        self.tracks.setHorizontalHeaderLabels(TRACK_HEADERS)
        self.tracks.verticalHeader().hide()
        self.tracks.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tracks.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tracks.setEditTriggers(QAbstractItemView.NoEditTriggers)
        th = self.tracks.horizontalHeader()
        for c in range(len(TRACK_HEADERS)):
            th.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(T_FROM, QHeaderView.Stretch)
        th.setSectionResizeMode(T_TITLE, QHeaderView.Stretch)
        th.setSectionsClickable(True)
        th.sectionClicked.connect(lambda c: c == T_KEEP and self._keep_menu().exec(
            self.tracks.mapToGlobal(th.pos() + th.rect().bottomLeft())))
        self.tracks.setTextElideMode(Qt.ElideMiddle)
        self.tracks.horizontalHeaderItem(T_KEEP).setToolTip("Clique para manter/tirar várias de uma vez")
        self.tracks.horizontalHeaderItem(T_SYNC).setToolTip(
            "Ajuste de tempo da legenda em segundos: + atrasa (aparece depois), − adianta.\n"
            "“Auto” compara com o áudio (ou com outra legenda do vídeo) e acerta sozinho.")
        self.tracks.horizontalHeaderItem(T_PREVIEW).setToolTip("Ouvir 20 s do áudio / ver as primeiras falas")
        self.tracks.currentCellChanged.connect(lambda *_: self._update_buttons())
        self.tracks.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tracks.customContextMenuRequested.connect(self._track_menu)
        v.addWidget(self.tracks)

        row = QHBoxLayout()
        self.add_sub = QPushButton(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")), "Adicionar legenda…")
        self.add_sub.setToolTip("Escolher um arquivo de legenda para este vídeo")
        self.add_sub.clicked.connect(self.add_subtitle_dialog)
        self.del_sub = QPushButton(QIcon.fromTheme("list-remove"), "Tirar")
        self.del_sub.setToolTip("Tira da lista a legenda de arquivo selecionada (o arquivo não é apagado).\n"
                                "Para tirar uma faixa que já está no vídeo, desmarque “Manter”.")
        self.del_sub.clicked.connect(self.remove_subtitle)
        self.keep_btn = QToolButton()
        self.keep_btn.setText("Manter")
        self.keep_btn.setIcon(QIcon.fromTheme("checkbox"))
        self.keep_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.keep_btn.setPopupMode(QToolButton.InstantPopup)
        self.keep_btn.setToolTip("Manter ou tirar várias faixas de uma vez (todas, nenhuma, só alguns idiomas)")
        self.keep_btn.setMenu(self._keep_menu())
        self.up = QPushButton(QIcon.fromTheme("go-up"), "")
        self.up.setToolTip("Subir a faixa (ordem no arquivo final e no Jellyfin)")
        self.up.clicked.connect(lambda: self.move_track(-1))
        self.down = QPushButton(QIcon.fromTheme("go-down"), "")
        self.down.setToolTip("Descer a faixa")
        self.down.clicked.connect(lambda: self.move_track(1))
        self.apply_all = QPushButton(QIcon.fromTheme("edit-copy"), "Aplicar a todos os vídeos")
        self.apply_all.setToolTip("Copia estas escolhas (manter, idioma, nome, padrão, forçada, ordem, sincronia)\n"
                                  "para os outros vídeos DESTA ABA, ou só para os selecionados na lista.\n"
                                  "Faixas do vídeo casam pelo idioma e forçada/SDH; legendas de arquivo pelo idioma.\n"
                                  "Outras abas não são afetadas.")
        self.apply_all.clicked.connect(self.apply_to_all)
        for w in (self.add_sub, self.del_sub, self.keep_btn, self.up, self.down):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.apply_all)
        v.addLayout(row)
        tip = QLabel("“Padrão” liga a faixa sozinha no Jellyfin. “Forçada” é a legenda só de placas e falas em "
                     "outra língua. Botão direito numa faixa: mais opções.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(tip)
        return self.tracks_box

    def _keep_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction(QIcon.fromTheme("languages", QIcon.fromTheme("preferences-desktop-locale")),
                    "Manter só alguns idiomas…", self.keep_languages_dialog)
        m.addSeparator()
        m.addAction("Manter todas as faixas", lambda: self._keep_all(None, True))
        m.addAction("Manter todas as legendas", lambda: self._keep_all("subtitle", True))
        m.addAction("Tirar todas as legendas", lambda: self._keep_all("subtitle", False))
        return m

    def _output_box(self):
        box = QGroupBox("Saída desta aba")
        f = QFormLayout(box)
        self.container = QComboBox()
        self.container.addItem("MKV (aceita tudo)", "mkv")
        self.container.addItem("MP4", "mp4")
        self.container.currentIndexChanged.connect(self._refresh_warnings)
        f.addRow("Formato:", self.container)
        self.compress = QComboBox()
        self.compress.addItem("Não (rápido, sem perda)", None)
        self.compress.addItem("AV1 alta qualidade", "high")
        self.compress.addItem("AV1 equilibrado (~10–15%)", "balanced")
        self.compress.addItem("AV1 compacto", "compact")
        self.compress.setToolTip("O áudio nunca é recomprimido. Sem compressão é instantâneo;\n"
                                 "AV1 demora, mas o vídeo fica com ~10–15% do tamanho.")
        f.addRow("Comprimir vídeo:", self.compress)
        self.encoder = QComboBox()
        self.encoder.addItem("Processador (menor, lento)", "libsvtav1")
        if Path("/dev/dri/renderD128").exists():
            self.encoder.addItem("Placa de vídeo (≈10× mais rápido)", "av1_vaapi")
        f.addRow("Usar:", self.encoder)
        self.compress.currentIndexChanged.connect(lambda: self.encoder.setEnabled(self.compress.currentData() is not None))
        self.encoder.setEnabled(False)

        self.out_mode = QComboBox()
        self.out_mode.addItem("Na mesma pasta do vídeo", "same")
        self.out_mode.addItem("Numa pasta nova junto do vídeo", "subfolder")
        self.out_mode.addItem("Em outra pasta…", "custom")
        self.out_mode.currentIndexChanged.connect(self._refresh_output_rows)
        f.addRow("Salvar:", self.out_mode)
        self.sub_tpl = QLineEdit("{pasta}-apposoflix")
        self.sub_tpl.setToolTip("Nome da pasta nova. {pasta} = pasta do vídeo · {name} = nome do vídeo "
                                "(uma pasta por vídeo) · {serie}")
        self.sub_tpl_label = QLabel("Pasta nova:")
        f.addRow(self.sub_tpl_label, self.sub_tpl)
        out_row = QHBoxLayout()
        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText("escolha a pasta")
        self.out_dir.setToolTip("As subpastas (temporadas, filmes) são recriadas lá dentro.")
        pick = QPushButton(QIcon.fromTheme("folder"), "")
        pick.setToolTip("Escolher pasta de saída")
        pick.clicked.connect(self._pick_out)
        out_row.addWidget(self.out_dir)
        out_row.addWidget(pick)
        self.out_dir_label = QLabel("Pasta:")
        self.out_dir_row = QWidget()
        self.out_dir_row.setLayout(out_row)
        out_row.setContentsMargins(0, 0, 0, 0)
        f.addRow(self.out_dir_label, self.out_dir_row)

        self.name_mode = QComboBox()
        self.name_mode.addItem("Igual ao original", "{name}")
        self.name_mode.addItem("Padrão do Jellyfin (Série S01E01)", "{serie} {ep}")
        self.name_mode.addItem("Personalizado…", None)
        self.name_mode.setToolTip("Padrão do Jellyfin: o nome da série vem da pasta (a de cima, se a pasta for "
                                  "“S1”/“Season 1”). Filmes e vídeos sem episódio mantêm o nome original.")
        self.name_mode.currentIndexChanged.connect(self._refresh_output_rows)
        f.addRow("Nome do arquivo:", self.name_mode)
        self.name_tpl = QLineEdit("{name}")
        self.name_tpl.setToolTip("{name} = nome original · {serie} = série · {ep} = S01E05 · {pasta} = pasta do vídeo")
        self.name_tpl_label = QLabel("Modelo:")
        f.addRow(self.name_tpl_label, self.name_tpl)
        self.title_mode = QComboBox()
        self.title_mode.addItem("Manter o que está no arquivo", "keep")
        self.title_mode.addItem("Usar o nome do arquivo novo", "name")
        self.title_mode.addItem("Apagar", "clear")
        self.title_mode.setToolTip("Título gravado dentro do vídeo (players mostram; releases costumam trazer\n"
                                   "lixo como “[Grupo] Série - Episode 003”). Também limpa o título da faixa de vídeo.")
        f.addRow("Título interno:", self.title_mode)

        self.replace = QCheckBox("Mandar o original para a lixeira")
        self.replace.setToolTip("Só depois que o novo arquivo ficar pronto. Dá para recuperar pela lixeira.")
        f.addRow(self.replace)
        self.trash_subs = QCheckBox("Mandar as legendas usadas para a lixeira")
        self.trash_subs.setToolTip("Os .srt/.ass que entraram no vídeo, só depois que ele ficar pronto.\n"
                                   "Evita legenda repetida no Jellyfin (a de dentro do vídeo e a do arquivo).")
        f.addRow(self.trash_subs)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color: palette(link);")
        f.addRow(self.warn)
        self.output_box = box
        return box

    def _refresh_output_rows(self):
        mode = self.out_mode.currentData()
        for w in (self.sub_tpl_label, self.sub_tpl):
            w.setVisible(mode == "subfolder")
        for w in (self.out_dir_label, self.out_dir_row):
            w.setVisible(mode == "custom")
        custom = self.name_mode.currentData() is None
        for w in (self.name_tpl_label, self.name_tpl):
            w.setVisible(custom)
        if not custom:
            self.name_tpl.setText(self.name_mode.currentData())
        if mode == "custom" and not self.out_dir.text() and self.isVisible():
            self._pick_out()

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.out_dir.text() or str(Path.home()))
        if d:
            self.out_dir.setText(d)

    def _refresh_warnings(self):
        self.warn.setText("MP4: legendas ASS perdem cores e posições; legendas de imagem e fontes anexadas "
                          "ficam de fora. O app avisa por vídeo antes de começar."
                          if self.container.currentData() == "mp4" else "")

    # ---------------------------------------------------------------- configurações lembradas

    def load_settings(self):
        s = self.settings
        for attr, key in self.SAVED:
            box: QComboBox = getattr(self, attr)
            value = s.value(f"saida/{key}")
            if value is not None:
                i = next((i for i in range(box.count()) if str(box.itemData(i)) == value), -1)
                if i >= 0:
                    box.setCurrentIndex(i)
        for attr in ("sub_tpl", "out_dir", "name_tpl"):
            value = s.value(f"saida/{attr}")
            if value:
                getattr(self, attr).setText(value)
        for attr in ("replace", "trash_subs"):
            getattr(self, attr).setChecked(s.value(f"saida/{attr}", False, type=bool))
        self._refresh_output_rows()

    def save_settings(self):
        s = self.settings
        for attr, key in self.SAVED:
            s.setValue(f"saida/{key}", str(getattr(self, attr).currentData()))
        for attr in ("sub_tpl", "out_dir", "name_tpl"):
            s.setValue(f"saida/{attr}", getattr(self, attr).text())
        for attr in ("replace", "trash_subs"):
            s.setValue(f"saida/{attr}", getattr(self, attr).isChecked())

    # ---------------------------------------------------------------- nome e progresso da aba

    def display_name(self) -> str:
        if not self.episodes:
            return Path(self.sources[0]).name if self.sources else "Nova aba"
        names = Counter(series_name(ep.pair.video) for ep in self.episodes)
        return names.most_common(1)[0][0]

    def progress_value(self) -> float | None:
        """0–1 enquanto processa; None parado."""
        if not self.busy_muxing() or not self.jobs_total:
            return None
        return min(1.0, (self.jobs_done + self.job_fraction) / self.jobs_total)

    # ---------------------------------------------------------------- entrada

    def pick_folder(self) -> str | None:
        d = QFileDialog.getExistingDirectory(self, "Pasta da temporada ou do filme",
                                             self.settings.value("last_dir", str(Path.home())))
        if d:
            self.settings.setValue("last_dir", d)
        return d or None

    def pick_files(self) -> list[str]:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Vídeos e legendas", self.settings.value("last_dir", str(Path.home())),
            "Vídeos e legendas (*.mkv *.mp4 *.m4v *.avi *.mov *.webm *.ts *.m2ts *.srt *.ass *.ssa *.vtt *.sup);;Todos (*)")
        if files:
            self.settings.setValue("last_dir", str(Path(files[0]).parent))
        return files

    def open_folder(self):
        d = self.pick_folder()
        if d:
            self.add_paths([d])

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

    def load(self, paths, keep_edits=False):
        if self.busy_muxing():
            self.hint.setText("Espere terminar o processamento desta aba (ou abra uma aba nova).")
            return
        self._stop_worker()
        old = {ep.pair.video: ep for ep in self.episodes} if keep_edits else {}
        self.sources = list(dict.fromkeys(paths))
        videos, subs = scan(self.sources)
        pairs, self.leftover = pair(videos, subs)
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
                self.episodes.append(Episode(p, checked=bool(p.subtitles)))
        self.current = None
        self._sort_episodes()
        self._render_all()
        self._hint()
        self._show_tracks()
        self.name_changed.emit()
        todo = [ep for ep in self.episodes if ep.tracks is None]
        if todo:
            self._spawn(ProbeWorker(todo))
            self.worker.done.connect(self._probed)
        if self.episodes:
            self.table.selectRow(0)
        self.go.setEnabled(any(ep.info for ep in self.episodes))

    def clear(self):
        self.load([])

    def _hint(self):
        if not self.episodes:
            self.hint.setText("Nenhum vídeo encontrado nas pastas abertas." if self.sources else
                              "Arraste uma pasta de temporada ou de filme (ou vídeos e legendas) para cá, use "
                              "“Abrir pasta” ou clique com o botão direito. Cada aba é um trabalho separado.")
            return
        n_new = sum(1 for ep in self.episodes for t in (ep.tracks or []) if t.external) if \
            all(ep.tracks is not None for ep in self.episodes) else sum(len(ep.pair.subtitles) for ep in self.episodes)
        hint = f"{len(self.episodes)} vídeos · {n_new} legendas de arquivo encontradas · clique num vídeo para ver as faixas dele"
        if self.leftover:
            hint += f" · {len(self.leftover)} legenda(s) sem vídeo: " + ", ".join(s.path.name for s in self.leftover[:3])
        self.hint.setText(hint)

    def _probed(self, ep, info, error):
        if ep not in self.episodes:
            return
        ep.info, ep.error = info, error
        if info:
            ep.tracks = tracks_from(info, [(s.path, s.tags) for s in ep.pair.subtitles])
            ep.status = "pronto"
        else:
            ep.tracks = []
            ep.status = f"erro: {error}"
        self._render(ep)
        if ep is self.current:
            self._show_tracks()

    # ---------------------------------------------------------------- lista de episódios

    def _render_all(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.episodes))
        for i, ep in enumerate(self.episodes):
            ep.row = i
            self._render(ep)
        self.table.blockSignals(False)

    def _render(self, ep: Episode):
        """Escreve a linha inteira a partir do estado do episódio."""
        blocked = self.table.blockSignals(True)
        many_folders = len({e.pair.video.parent for e in self.episodes}) > 1
        v = ep.pair.video
        it = self._set(ep.row, COL_EP, ep.pair.key.label() if ep.pair.key else "—")
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if ep.checked else Qt.Unchecked)
        it.setToolTip("Caixinha marcada = este vídeo será processado")
        self._set(ep.row, COL_VIDEO, f"{v.parent.name} / {v.name}" if many_folders else v.name, tip=str(v))
        if ep.info:
            self._set(ep.row, COL_FORMAT, *video_format(ep.info))
        else:
            self._set(ep.row, COL_FORMAT, "…", tip="")
        if ep.tracks is None:
            self._set(ep.row, COL_AUDIO, "…", tip="")
            self._set(ep.row, COL_SUBS, "…", tip="")
        else:
            self._set(ep.row, COL_AUDIO, *summary(ep.tracks, "audio", limit=3))
            self._set(ep.row, COL_SUBS, *summary(ep.tracks, "subtitle"))
        self._set(ep.row, COL_STATUS, ep.status, tip=ep.status_tip or ep.status)
        self.table.blockSignals(blocked)

    def _set_status(self, ep: Episode, text: str, tip: str = ""):
        ep.status, ep.status_tip = text, tip
        if ep in self.episodes:
            self._set(ep.row, COL_STATUS, text, tip=tip or text)

    def _item_changed(self, item):
        if item.column() == COL_EP and 0 <= item.row() < len(self.episodes):
            self.episodes[item.row()].checked = item.checkState() == Qt.Checked

    def _mark(self, ep: Episode, on: bool = True):
        ep.checked = on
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

    def _episode_menu(self, pos):
        m = QMenu(self)
        m.addAction(QIcon.fromTheme("folder-open"), "Abrir pasta…", self.open_folder)
        m.addAction(QIcon.fromTheme("list-add"), "Adicionar arquivos…", self.open_files)
        sel = self._selected_episodes()
        if sel:
            m.addSeparator()
            ready = [ep for ep in sel if ep.tracks is not None and ep.info]
            if len(sel) == 1 and ready:
                m.addAction(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")),
                            f"Adicionar legenda a “{sel[0].pair.video.name}”…", self.add_subtitle_dialog)
            n = f" ({len(sel)})" if len(sel) > 1 else ""
            m.addAction(QIcon.fromTheme("checkbox"), "Marcar para processar" + n,
                        lambda: [self._mark(ep, True) for ep in sel])
            m.addAction("Não processar" + n, lambda: [self._mark(ep, False) for ep in sel])
            if ready:
                m.addAction(QIcon.fromTheme("edit-find", QIcon.fromTheme("search")),
                            "Buscar legendas no OpenSubtitles" + n + "…", lambda: self.search_online(ready))
                m.addAction(QIcon.fromTheme("chronometer", QIcon.fromTheme("player-time")),
                            "Sincronizar legendas novas automaticamente" + n, lambda: self.auto_sync_new(ready))
                m.addAction(QIcon.fromTheme("audio-input-microphone", QIcon.fromTheme("media-record")),
                            "Gerar legenda em português pelo áudio" + n,
                            lambda: self.transcribe(ready, then_translate=True))
                m.addAction("Gerar legenda pelo áudio, na língua falada" + n, lambda: self.transcribe(ready))
                m.addAction(QIcon.fromTheme("translate", QIcon.fromTheme("preferences-desktop-locale")),
                            "Traduzir legenda para português (Brasil)" + n, lambda: self.translate(ready))
            m.addAction(QIcon.fromTheme("list-remove"), "Tirar da lista" + n, lambda: self.remove_episodes(sel))
            m.addSeparator()
            m.addAction(QIcon.fromTheme("document-open-folder"), "Abrir a pasta do vídeo",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(sel[0].pair.video.parent))))
        if self.episodes:
            m.addSeparator()
            m.addAction("Marcar todos", lambda: [self._mark(ep, True) for ep in self.episodes])
            m.addAction("Desmarcar todos", lambda: [self._mark(ep, False) for ep in self.episodes])
            m.addAction(QIcon.fromTheme("edit-clear-all"), "Limpar a lista", self.clear)
        busy = self.busy_muxing()
        for a in m.actions():
            a.setEnabled(not busy or a.text().startswith("Abrir a pasta"))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def remove_episodes(self, eps):
        if self.busy():
            return
        for ep in eps:
            if ep in self.episodes:
                self.episodes.remove(ep)
        if self.current in eps:
            self.current = None
        self._render_all()
        self._show_tracks()
        self._hint()
        self.name_changed.emit()

    # ---------------------------------------------------------------- faixas do episódio

    def _show_tracks(self):
        ep = self.current
        self.tracks.setRowCount(0)
        if ep is None:
            self.tracks_box.setTitle("Faixas — escolha um vídeo na lista")
        elif ep.tracks is None:
            self.tracks_box.setTitle(f"Faixas de {ep.pair.video.name} — lendo o arquivo…")
        else:
            label = ep.pair.key.label() + " — " if ep.pair.key else ""
            self.tracks_box.setTitle(f"Faixas de {label}{ep.pair.video.name}")
            self.tracks.setRowCount(len(ep.tracks))
            for r, t in enumerate(ep.tracks):
                self._track_row(r, t)
        self._update_buttons()

    def _track_row(self, r: int, t: Track):
        keep = QCheckBox()
        keep.setChecked(t.keep)
        keep.toggled.connect(lambda on, t=t: self._edit(t, keep=on))
        kind = QTableWidgetItem(QIcon.fromTheme("audio-volume-high") if t.kind == "audio" else QIcon.fromTheme(
            "media-view-subtitles-symbolic", QIcon.fromTheme("add-subtitle")),
                                "Áudio" if t.kind == "audio" else "Legenda")
        origin = QTableWidgetItem(QIcon.fromTheme("document-new") if t.external else QIcon(),
                                  t.path.name if t.external else "no vídeo")
        origin.setToolTip(str(t.path) if t.external else "faixa que já está dentro do vídeo")
        fmt = QTableWidgetItem(t.describe_format())
        lang = QComboBox()
        lang.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        lang.setMinimumContentsLength(13)
        for k, label in LANG_CHOICES:
            lang.addItem(f"{flag(k)}  {label}" if flag(k) != "?" else label, k)
        if lang.findData(t.language) < 0:
            label = f"{language_name(t.language)} ({t.language})" if language_name(t.language) != t.language \
                else t.language
            lang.addItem(f"{flag(t.language)}  {label}" if flag(t.language) != t.language else label, t.language)
        lang.setCurrentIndex(lang.findData(t.language))
        lang.currentIndexChanged.connect(lambda _i, t=t, w=lang: self._edit(t, language=w.currentData()))
        title = QLineEdit(t.title)
        title.setPlaceholderText(t.auto_title() if t.external else "(sem nome)")
        title.editingFinished.connect(lambda t=t, w=title: self._edit(t, title=w.text().strip()))
        dflt = QCheckBox()
        dflt.setChecked(t.default)
        dflt.toggled.connect(lambda on, t=t: self._edit(t, default=on))
        frc = QCheckBox()
        frc.setChecked(t.forced)
        frc.toggled.connect(lambda on, t=t: self._edit(t, forced=on))
        for c, it in ((T_KIND, kind), (T_FROM, origin), (T_FMT, fmt)):
            if not t.keep:
                it.setForeground(self.palette().placeholderText())
            self.tracks.setItem(r, c, it)
        self.tracks.setCellWidget(r, T_KEEP, centered(keep))
        self.tracks.setCellWidget(r, T_LANG, lang)
        self.tracks.setCellWidget(r, T_TITLE, title)
        self.tracks.setCellWidget(r, T_DEFAULT, centered(dflt))
        self.tracks.setCellWidget(r, T_FORCED, centered(frc))
        sync_box = None
        if t.kind == "subtitle":
            sync_box = QWidget()
            sl = QHBoxLayout(sync_box)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(2)
            sync = QDoubleSpinBox()
            sync.setObjectName("sync")
            sync.setRange(-600, 600)
            sync.setDecimals(2)
            sync.setSingleStep(0.1)
            sync.setSuffix(" s")
            sync.setValue(t.offset)
            tip = "+ atrasa a legenda (aparece depois) · − adianta"
            if t.scale != 1:
                tip += f"\nCom correção de taxa de quadros (×{t.scale:.4f}), achada pela sincronia automática."
                sync.setPrefix("fps ")
            sync.setToolTip(tip)
            sync.valueChanged.connect(lambda v, t=t: self._edit(t, offset=round(v, 3)))
            auto = QToolButton()
            auto.setText("Auto")
            auto.setAutoRaise(True)
            auto.setToolTip("Sincronizar sozinho: compara as falas com o áudio do vídeo\n"
                            "(ou com outra legenda que já está nele). Leva alguns segundos.")
            auto.setEnabled(not t.image)
            auto.clicked.connect(lambda _=False, t=t: self.auto_sync(t))
            sl.addWidget(sync, 1)
            sl.addWidget(auto)
            self.tracks.setCellWidget(r, T_SYNC, sync_box)
        prev = QToolButton()
        prev.setAutoRaise(True)
        if t.kind == "audio":
            prev.setIcon(QIcon.fromTheme("media-playback-start"))
            prev.setToolTip("Ouvir 20 s desta faixa no seu player")
        else:
            prev.setIcon(QIcon.fromTheme("document-preview", QIcon.fromTheme("view-preview")))
            prev.setToolTip("Ver as primeiras falas desta legenda")
            prev.setEnabled(not t.image)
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
        t = ep.tracks[r] if 0 <= r < len(ep.tracks) else None
        m = QMenu(self)
        if t is not None:
            self.tracks.selectRow(r)
            if t.kind == "subtitle" and not t.image:
                m.addAction(QIcon.fromTheme("chronometer", QIcon.fromTheme("player-time")),
                            "Sincronizar automaticamente", lambda: self.auto_sync(t))
                if len(self.episodes) > 1:
                    m.addAction("Sincronizar esta legenda em todos os vídeos da aba", lambda: self.auto_sync_all(t))
                if t.offset or t.scale != 1:
                    m.addAction("Zerar a sincronia", lambda: self._edit(t, offset=0.0, scale=1.0))
                if t.language not in ("pt-br", "por"):
                    m.addAction(QIcon.fromTheme("translate", QIcon.fromTheme("preferences-desktop-locale")),
                                "Traduzir esta legenda para português (Brasil)", lambda: self.translate([ep], source=t))
            if t.kind == "audio":
                m.addAction(QIcon.fromTheme("audio-input-microphone", QIcon.fromTheme("media-record")),
                            "Gerar legenda transcrevendo este áudio", lambda: self.transcribe([ep], audio=t))
            m.addAction(QIcon.fromTheme("media-playback-start" if t.kind == "audio" else "document-preview"),
                        "Ouvir 20 s" if t.kind == "audio" else "Ver as primeiras falas", lambda: self.preview(t))
            if t.external:
                m.addAction(QIcon.fromTheme("list-remove"), "Tirar esta legenda", self.remove_subtitle)
            m.addSeparator()
        m.addAction(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")), "Adicionar legenda…",
                    self.add_subtitle_dialog)
        km = self._keep_menu()
        km.setTitle("Manter / tirar várias")
        m.addMenu(km)
        m.exec(self.tracks.viewport().mapToGlobal(pos))

    def _edit(self, t: Track, **changes):
        ep = self.current
        if ep is None or ep.tracks is None:
            return
        if all(getattr(t, k) == v for k, v in changes.items()):
            return
        for k, v in changes.items():
            setattr(t, k, v)
        rebuild = False
        if changes.get("default"):
            for o in ep.tracks:          # só um padrão por tipo
                if o is not t and o.kind == t.kind and o.default:
                    o.default = False
                    rebuild = True
        if "keep" in changes:
            if not t.keep and t.default:
                t.default = False
            rebuild = True
        if {"language", "forced", "scale"} & changes.keys():
            rebuild = True               # atualiza o nome automático / a marca de fps
        self._mark(ep)                   # mexeu num vídeo: ele entra na lista de processamento
        if rebuild:
            self._rebuild_tracks()

    def _rebuild_tracks(self):
        cur = self.tracks.currentRow()
        self._show_tracks()
        self.tracks.selectRow(cur)

    def _keep_all(self, kind: str | None, on: bool):
        ep = self.current
        if ep is None or not ep.tracks:
            return
        for t in ep.tracks:
            if kind is None or t.kind == kind:
                t.keep = on
                if not on:
                    t.default = False
        self._mark(ep)
        self._rebuild_tracks()
        self.hint.setText("Feito neste vídeo. Para repetir nos outros: “Aplicar a todos os vídeos”.")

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
        msg = f"Idiomas aplicados a {len(targets)} vídeo(s)."
        if notes:
            msg += " " + "; ".join(notes[:3]) + ("…" if len(notes) > 3 else "")
        self.hint.setText(msg)

    def _update_buttons(self):
        ep = self.current
        ready = ep is not None and ep.tracks is not None and ep.info is not None and not self.busy_muxing()
        self.add_sub.setEnabled(ready)
        self.keep_btn.setEnabled(ready and bool(ep.tracks))
        self.apply_all.setEnabled(ready and len(self.episodes) > 1)
        r = self.tracks.currentRow()
        self.del_sub.setEnabled(ready and 0 <= r < len(ep.tracks) and ep.tracks[r].external)
        self.up.setEnabled(ready and 0 <= r < len(ep.tracks))
        self.down.setEnabled(ready and 0 <= r < len(ep.tracks))

    def add_subtitle_dialog(self):
        ep = self.current
        if ep is None or ep.tracks is None:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, f"Legendas para {ep.pair.video.name}", str(ep.pair.video.parent),
            "Legendas (*.srt *.ass *.ssa *.vtt *.sup);;Todos (*)")
        for f in files:
            self._add_track(ep, Path(host_path(f)), origin=False)
        if files:
            self._mark(ep)
            self._show_tracks()

    def _add_track(self, ep: Episode, path: Path, origin: bool = True):
        if any(t.path == path for t in ep.tracks):
            return
        t = external_track(path, subtitle_tags(path), origin=origin)
        if t.language in ("pt-br", "por") and not t.forced and not t.sdh:
            for o in ep.tracks:
                if o.kind == "subtitle":
                    o.default = False
            t.default = True
        ep.tracks.append(t)

    def attach_subtitles(self, paths):
        """Legendas soltas arrastadas para a janela: casa com os vídeos abertos pelo episódio."""
        videos = [ep.pair.video for ep in self.episodes if ep.tracks is not None]
        pairs, left = pair(videos, paths)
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
        msg = f"{added} legenda(s) adicionada(s)."
        if left:
            msg += " Sem vídeo correspondente: " + ", ".join(s.path.name for s in left[:5])
        self.hint.setText(msg)

    def remove_subtitle(self):
        ep, r = self.current, self.tracks.currentRow()
        if ep and 0 <= r < len(ep.tracks) and ep.tracks[r].external:
            del ep.tracks[r]
            self._render(ep)
            self._show_tracks()

    def move_track(self, step: int):
        """Sobe/desce a faixa entre as do mesmo tipo (no arquivo final os áudios vêm antes das legendas)."""
        ep, r = self.current, self.tracks.currentRow()
        if not ep or not ep.tracks or not 0 <= r < len(ep.tracks):
            return
        kind = ep.tracks[r].kind
        j = r + step
        while 0 <= j < len(ep.tracks) and ep.tracks[j].kind != kind:
            j += step
        if not 0 <= j < len(ep.tracks):
            return
        ep.tracks[r], ep.tracks[j] = ep.tracks[j], ep.tracks[r]
        self._mark(ep)
        self._show_tracks()
        self.tracks.selectRow(j)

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
                self.hint.setText(f"Tocando 20 s de “{language_name(t.language)} {t.describe_format()}” no seu player.")
            else:
                lines = subtitle_lines(ep.info, t)
                QApplication.restoreOverrideCursor()
                box = QMessageBox(self)
                box.setWindowTitle(f"{APP} — {t.path.name if t.external else 'legenda do vídeo'}")
                box.setText(f"Primeiras falas ({language_name(t.language) or 'idioma indefinido'}):")
                box.setDetailedText("\n".join(lines) or "(sem falas)")
                box.setInformativeText("\n".join(lines[:12]) or "(sem falas)")
                box.exec()
                return
        except Exception as e:  # noqa: BLE001 — mostra o erro e segue
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, APP, f"Não deu para abrir a amostra:\n{e}")
            return
        QApplication.restoreOverrideCursor()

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
        """Legendas de arquivo (as que estão entrando) dos vídeos escolhidos."""
        jobs = [(ep, t) for ep in eps for t in ep.tracks if t.external and t.keep and not t.image]
        if not jobs:
            self.hint.setText("Nenhuma legenda de arquivo nesses vídeos. Para uma legenda que já está no vídeo, "
                              "use o botão direito nela (ou “Auto” na coluna Sincronia).")
            return
        self._run_sync(jobs)

    def _run_sync(self, jobs):
        if self.busy():
            self.hint.setText("Espere a tarefa atual desta aba terminar.")
            return
        self.sync_results = []
        for ep, _ in jobs:
            self._set_status(ep, "na fila da sincronia…")
        self._spawn(SyncWorker(jobs), self._sync_finished)
        self.worker.started_ep.connect(lambda ep: self._set_status(ep, "sincronizando…"))
        self.worker.done.connect(self._synced)
        self.tracks_box.setEnabled(False)
        self.hint.setText(f"Sincronizando {len(jobs)} legenda(s)… (alguns segundos cada)")

    def _synced(self, ep, t, result, error):
        self.sync_results.append((ep, t, result, error))
        if result is None:
            self._set_status(ep, f"sincronia: não deu ({error})")
            return
        fps = f", fps ×{result.scale:.4f}" if result.scale != 1 else ""
        text = f"{result.offset:+.2f} s{fps}".replace(".", ",")
        if result.reliable:
            t.offset, t.scale = result.offset, result.scale
            ep.checked = True
            self._set_status(ep, f"sincronia: {text}", tip=f"Pela {result.reference}; confiança {result.confidence:.0f}")
        else:
            self._set_status(ep, f"sincronia incerta ({text}): não aplicada",
                             tip=f"Pela {result.reference}; confiança {result.confidence:.0f} (baixa). "
                                 "A legenda pode ser de outra versão do vídeo (cenas cortadas) ou de outro episódio.")
        self._render(ep)

    def _sync_finished(self):
        self.tracks_box.setEnabled(True)
        self._show_tracks()
        results = self.sync_results
        ok = [r for r in results if r[2] is not None and r[2].reliable]
        doubtful = [r for r in results if r[2] is not None and not r[2].reliable]
        failed = [r for r in results if r[2] is None]
        if len(results) == 1:
            ep, t, res, err = results[0]
            if res is None:
                QMessageBox.warning(self, APP, f"Não deu para sincronizar:\n{err}")
            elif res.reliable:
                fps = (f"\nTambém corrigiu a taxa de quadros (×{res.scale:.4f}): a legenda era de uma versão "
                       "com outro fps." if res.scale != 1 else "")
                self.hint.setText(f"Sincronia automática: {res.offset:+.2f} s pela {res.reference}.".replace(".", ",", 1)
                                  + fps.replace("\n", " "))
            elif QMessageBox.question(
                    self, APP, f"O melhor encaixe achado foi {res.offset:+.2f} s, mas com pouca certeza "
                               f"(confiança {res.confidence:.0f}; acima de 8 é seguro).\n\nA legenda pode ser de outra "
                               "versão do vídeo (cenas cortadas) ou de outro episódio.\n\nAplicar mesmo assim?"
                    ) == QMessageBox.Yes:
                t.offset, t.scale = res.offset, res.scale
                self._mark(ep)
                self._show_tracks()
        else:
            msg = f"Sincronia automática: {len(ok)} ajustada(s)"
            if doubtful:
                msg += f", {len(doubtful)} incerta(s) não aplicada(s) (confira na coluna Situação)"
            if failed:
                msg += f", {len(failed)} com erro"
            self.hint.setText(msg + ".")

    # ---------------------------------------------------------------- legendas na internet

    def search_online(self, eps=None):
        from .opensubs import OpenSubtitles, OSError_
        if self.busy():
            self.hint.setText("Espere a tarefa atual desta aba terminar.")
            return
        if eps is None:
            sel = [e for e in self._selected_episodes() if e.tracks is not None and e.info]
            eps = sel if len(sel) > 1 else [e for e in self.episodes if e.tracks is not None and e.info]
        if not eps:
            self.hint.setText("Abra vídeos primeiro (ou selecione quais).")
            return
        cfg = online_config(self.settings)
        if not cfg["api_key"]:
            if QMessageBox.question(self, APP, "Para buscar no OpenSubtitles falta a chave da API (grátis, criada no "
                                               "site com uma conta). Abrir as configurações?") == QMessageBox.Yes:
                SettingsDialog(self, self.settings).exec()
                cfg = online_config(self.settings)
            if not cfg["api_key"]:
                return
        try:
            self.online = OpenSubtitles(cfg["api_key"])
        except OSError_ as e:
            QMessageBox.warning(self, APP, str(e))
            return
        self.online_langs = cfg["languages"]
        self.online_found = []
        for ep in eps:
            self._set_status(ep, "buscando legenda…")
        worker = OnlineSearchWorker(self.online, cfg["user"], cfg["password"], eps, cfg["languages"])
        self._spawn(worker, self._online_searched)
        worker.done.connect(lambda ep, res, err: (self.online_found.append((ep, res, err)),
                                                  self._set_status(ep, f"{len(res)} legenda(s) na internet"
                                                                   if not err else f"busca: {err}")))
        worker.failed.connect(lambda err: QMessageBox.warning(self, APP, err))
        self.hint.setText(f"Buscando legendas para {len(eps)} vídeo(s) no OpenSubtitles…")

    def _online_searched(self):
        found = sorted(self.online_found, key=lambda x: x[0].row)
        if not found:
            self.hint.setText("Busca cancelada.")
            return
        dlg = OnlineDialog(self, found, self.online_langs)
        if dlg.exec() != QDialog.Accepted:
            self.hint.setText("Nada baixado.")
            return
        jobs = dlg.chosen()
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "legendas-baixadas"
        self.downloaded = []
        QTimer.singleShot(0, lambda: self._start_downloads(jobs, folder))

    def _start_downloads(self, jobs, folder):
        if self.busy():
            QTimer.singleShot(100, lambda: self._start_downloads(jobs, folder))
            return
        worker = DownloadWorker(self.online, jobs, folder)
        self._spawn(worker, self._downloads_finished)
        worker.done.connect(self._downloaded)
        self.hint.setText(f"Baixando {len(jobs)} legenda(s)…")

    def _downloaded(self, ep, res, path, error):
        if path is None:
            self._set_status(ep, f"download: {error}")
            return
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=True)
        if len(ep.tracks) > before:
            ep.tracks[-1].language = res.language
            ep.tracks[-1].sdh = res.hearing_impaired
            self.downloaded.append((ep, ep.tracks[-1], res))
        self._set_status(ep, "legenda baixada" + (" (feita para este arquivo)" if res.hash_match else ""))
        self._mark(ep)
        if ep is self.current:
            self._show_tracks()

    def _downloads_finished(self):
        left = self.online.remaining
        msg = f"{len(self.downloaded)} legenda(s) baixada(s)"
        if left is not None:
            msg += f" · restam {left} downloads hoje"
        self.hint.setText(msg + ".")
        to_sync = [(ep, t) for ep, t, res in self.downloaded if not res.hash_match]
        if to_sync:
            QTimer.singleShot(0, lambda: self._sync_when_idle(to_sync))

    def _sync_when_idle(self, jobs):
        if self.busy():
            QTimer.singleShot(100, lambda: self._sync_when_idle(jobs))
            return
        self._run_sync(jobs)

    # ---------------------------------------------------------------- transcrição (whisper.cpp)

    def transcribe(self, eps, audio: Track | None = None, then_translate: bool = False):
        from .transcribe import MODEL_SIZE, find_model, find_whisper, pick_audio
        if self.busy():
            self.hint.setText("Espere a tarefa atual desta aba terminar.")
            return
        if find_whisper() is None:
            QMessageBox.warning(self, APP, "Para gerar legenda pelo áudio falta o whisper.cpp (programa “whisper-cli”).\n\n"
                                           "Ele vem junto no Flatpak do ApposoFlix; rodando de outro jeito, instale o "
                                           "whisper.cpp com suporte a Vulkan.")
            return
        jobs = []
        for ep in eps:
            a = audio if audio is not None else pick_audio(ep.tracks or [])
            if a is not None:
                jobs.append((ep, a))
        if not jobs:
            self.hint.setText("Nenhum desses vídeos tem áudio.")
            return
        if find_model() is None:
            if QMessageBox.question(
                    self, APP, f"A transcrição usa o modelo “large-v3-turbo” do Whisper ({MODEL_SIZE / 1e9:.1f} GB), "
                               "que ainda não está neste computador.\n\nBaixar agora (do repositório oficial do "
                               "whisper.cpp no Hugging Face)? É só uma vez.") != QMessageBox.Yes:
                return
            self._download_model_then(lambda: self.transcribe(eps, audio, then_translate))
            return
        names = {j[1].language for j in jobs}
        if then_translate and not self._translation_ready():
            return
        q = (f"Transcrever o áudio de {len(jobs)} vídeo(s)? Leva cerca de 1 minuto por episódio na placa de vídeo "
             f"(áudio usado: {', '.join(language_name(n) or n for n in names)}).\n\n"
             + ("Depois a legenda é traduzida para português (mais uns 3 minutos por episódio). "
                if then_translate else "A legenda gerada entra como faixa nova, na língua falada. ")
             + "Confira antes de processar: legenda automática erra nomes e gírias.")
        if QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "legendas-geradas"
        self.transcribed = []
        self.then_translate = then_translate
        for ep, _ in jobs:
            self._set_status(ep, "na fila da transcrição…")
        worker = TranscribeWorker(jobs, folder)
        self._spawn(worker, self._transcribe_finished)
        worker.started_ep.connect(lambda ep: self._set_status(ep, "transcrevendo… 0%"))
        worker.progress.connect(lambda ep, f: self._set_status(ep, f"transcrevendo… {f * 100:.0f}%"))
        worker.done.connect(self._transcribed)
        self.cancel.show()
        self.cancel.setEnabled(True)
        self.tracks_box.setEnabled(False)
        self.hint.setText(f"Transcrevendo {len(jobs)} vídeo(s)… (dá para usar as outras abas enquanto isso)")

    def _transcribed(self, ep, audio, path, error):
        if path is None:
            self._set_status(ep, f"transcrição: {error}")
            return
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=False)
        if len(ep.tracks) > before:
            t = ep.tracks[-1]
            t.language = audio.language if audio.language != "und" else t.language
            t.default = False if t.language not in ("pt-br", "por") else t.default
            t.title = f"{language_name(t.language) or 'Legenda'} (transcrição automática)"
            self.transcribed.append((ep, t))
        self._set_status(ep, "legenda gerada pelo áudio")
        self._mark(ep)
        if ep is self.current:
            self._show_tracks()

    def _transcribe_finished(self):
        self.cancel.hide()
        self.tracks_box.setEnabled(True)
        self._show_tracks()
        self.hint.setText(f"Transcrição: {len(self.transcribed)} legenda(s) gerada(s). Use 📄 para conferir as falas.")
        if self.then_translate:
            jobs = [(ep, t) for ep, t in self.transcribed if t.language not in ("pt-br", "por")]
            if jobs:
                QTimer.singleShot(0, lambda: self._when_idle(lambda: self._start_translation(jobs)))

    # ---------------------------------------------------------------- tradução (Ollama)

    def _translation_ready(self) -> bool:
        from .translate import installed_models
        models = installed_models()
        want = translate_config(self.settings)["model"]
        if not models:
            QMessageBox.warning(self, APP, "A tradução usa o Ollama, que não está respondendo.\n\n"
                                           "No Konsole: sudo systemctl enable --now ollama")
            return False
        if want not in models:
            QMessageBox.warning(self, APP, f"O modelo de tradução “{want}” não está no Ollama.\n\n"
                                           f"No Konsole: ollama pull {want}\n(ou escolha outro em Configurações)")
            return False
        return True

    @staticmethod
    def pick_translation_source(tracks: list[Track]) -> Track | None:
        """Legenda de texto a traduzir: transcrição > inglês completo > inglês SDH > outra (nunca pt, nem forçada)."""
        from .plan import TEXT_SUB_CODECS
        cands = [t for t in tracks if t.kind == "subtitle" and not t.forced and t.language not in ("pt-br", "por")
                 and ((t.external and t.path.suffix.lower() in (".srt", ".vtt", ".ass", ".ssa"))
                      or (not t.external and t.codec in TEXT_SUB_CODECS))]
        cands.sort(key=lambda t: (not (t.external and "[transcrição]" in t.path.name), t.language != "eng", t.sdh,
                                  not t.keep))
        return cands[0] if cands else None

    def translate(self, eps, source: Track | None = None):
        if self.busy():
            self.hint.setText("Espere a tarefa atual desta aba terminar.")
            return
        jobs, missing = [], []
        for ep in eps:
            t = source if source is not None else self.pick_translation_source(ep.tracks or [])
            (jobs.append((ep, t)) if t is not None else missing.append(ep))
        if not jobs:
            QMessageBox.information(self, APP, "Nenhuma legenda de texto (em outra língua) para traduzir nesses vídeos.\n\n"
                                               "Sem legenda nenhuma? Use “Gerar legenda em português pelo áudio”.")
            return
        if not self._translation_ready():
            return
        cfg = translate_config(self.settings)
        q = (f"Traduzir para português (Brasil) a legenda de {len(jobs)} vídeo(s) com o modelo {cfg['model']}"
             + (f" e revisão com {cfg['reviewer']}" if cfg["reviewer"] else "") + "?\nCerca de 3 minutos por episódio."
             + (f"\n\n{len(missing)} vídeo(s) sem legenda de texto ficam de fora." if missing else ""))
        if QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        self._start_translation(jobs)

    def _start_translation(self, jobs):
        cfg = translate_config(self.settings)
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "legendas-traduzidas"
        self.translated = []
        for ep, _ in jobs:
            self._set_status(ep, "na fila da tradução…")
        worker = TranslateWorker(jobs, folder, cfg["model"], cfg["reviewer"] or None)
        self._spawn(worker, self._translate_finished)
        worker.started_ep.connect(lambda ep: self._set_status(ep, "traduzindo… 0%"))
        worker.progress.connect(lambda ep, f: self._set_status(ep, f"traduzindo… {f * 100:.0f}%"))
        worker.done.connect(self._translated)
        self.cancel.show()
        self.cancel.setEnabled(True)
        self.tracks_box.setEnabled(False)
        self.hint.setText(f"Traduzindo {len(jobs)} legenda(s)… (dá para usar as outras abas enquanto isso)")

    def _translated(self, ep, source, path, error):
        if path is None:
            self._set_status(ep, f"tradução: {error}")
            return
        before = len(ep.tracks)
        self._add_track(ep, Path(path), origin=False)
        if len(ep.tracks) > before:
            t = ep.tracks[-1]
            t.language = "pt-br"
            t.title = "Português (Brasil) (tradução automática)"
            self.translated.append(ep)
            if source.external and "[transcrição]" in source.path.name:
                source.keep = False     # a transcrição em inglês era só um passo: não vai para o vídeo
        self._set_status(ep, "legenda traduzida")
        self._mark(ep)
        if ep is self.current:
            self._show_tracks()

    def _translate_finished(self):
        self.cancel.hide()
        self.tracks_box.setEnabled(True)
        self._show_tracks()
        self.hint.setText(f"Tradução: {len(self.translated)} legenda(s) em português. Confira as falas (📄) antes de "
                          "processar: tradução automática pode errar gênero e nomes.")

    def _when_idle(self, fn):
        if self.busy():
            QTimer.singleShot(100, lambda: self._when_idle(fn))
            return
        fn()

    def _download_model_then(self, after):
        worker = ModelDownloadWorker()
        self.model_error = ""
        self._spawn(worker, lambda: QTimer.singleShot(0, lambda: self._model_downloaded(after)))
        worker.progress.connect(lambda f: self.hint.setText(f"Baixando o modelo de transcrição… {f * 100:.0f}%"))
        worker.done.connect(lambda err: setattr(self, "model_error", err))
        self.cancel.show()
        self.cancel.setEnabled(True)

    def _model_downloaded(self, after):
        if self.busy():
            QTimer.singleShot(100, lambda: self._model_downloaded(after))
            return
        self.cancel.hide()
        if self.model_error:
            QMessageBox.warning(self, APP, f"Não deu para baixar o modelo:\n{self.model_error}")
            return
        self.hint.setText("Modelo baixado.")
        after()

    # ---------------------------------------------------------------- aplicar a vários

    def _selected_episodes(self) -> list[Episode]:
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.episodes[r] for r in rows if r < len(self.episodes)]

    def _refresh_apply_label(self):
        sel = [ep for ep in self._selected_episodes() if ep is not self.current]
        if sel and len(self._selected_episodes()) > 1:
            self.apply_all.setText("Aplicar ao 1 selecionado" if len(sel) == 1 else f"Aplicar aos {len(sel)} selecionados")
        else:
            self.apply_all.setText("Aplicar a todos os vídeos")

    def apply_to_all(self):
        src = self.current
        chosen = [ep for ep in self._selected_episodes() if ep is not src]
        pool = chosen if len(self._selected_episodes()) > 1 else self.episodes
        targets = [ep for ep in pool if ep is not src and ep.tracks is not None and ep.info]
        if not targets:
            return
        hand_added = sum(1 for t in src.tracks if t.external and not t.origin)
        which = "selecionados" if pool is chosen else "outros"
        q = (f"Copiar as escolhas de “{src.pair.video.name}” para os {which} {len(targets)} vídeos desta aba?\n\n"
             "Faixas do vídeo casam pelo idioma e forçada/SDH, legendas de arquivo pelo idioma.")
        if hand_added:
            q += f"\n\n{hand_added} legenda(s) escolhida(s) à mão neste vídeo não são copiadas (são deste vídeo)."
        if any(t.offset or t.scale != 1 for t in src.tracks):
            q += ("\n\nA sincronia também é copiada. Se cada episódio precisa de um ajuste diferente, use "
                  "“Sincronizar esta legenda em todos os vídeos” (botão direito na legenda).")
        if QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        partial = []
        for ep in targets:
            _done, missing = apply_to(src.tracks, ep.tracks)
            if missing:
                partial.append(ep.pair.video.name)
            self._mark(ep)
        self._mark(src)
        msg = f"Aplicado a {len(targets)} vídeos."
        if partial:
            msg += (f" {len(partial)} {'não tem' if len(partial) == 1 else 'não têm'} alguma faixa deste "
                    "(nessa faixa ficaram como estavam): "
                    + ", ".join(partial[:3]) + ("…" if len(partial) > 3 else ""))
        self.hint.setText(msg)

    # ---------------------------------------------------------------- execução

    def options(self) -> Options:
        preset = self.compress.currentData()
        out = self.out_dir.text().strip()
        return Options(
            container=self.container.currentData(),
            video="av1" if preset else "copy",
            av1_encoder=self.encoder.currentData(),
            av1_preset=preset or "balanced",
            output_mode=self.out_mode.currentData() if (self.out_mode.currentData() != "custom" or out) else "same",
            output_dir=Path(out) if out else None,
            source_root=self._common_root(),
            subfolder_template=self.sub_tpl.text().strip() or "{pasta}-apposoflix",
            name_template=self.name_tpl.text().strip() or "{name}",
            title_mode=self.title_mode.currentData(),
            replace_original=self.replace.isChecked(),
            trash_subtitles=self.trash_subs.isChecked(),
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
            self.hint.setText("Espere a tarefa atual desta aba terminar.")
            return
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit):
            focus.editingFinished.emit()   # grava o nome que ainda está sendo digitado
        opt = self.options()
        try:
            opt.subfolder_template.format(name="x", serie="x", ep="x", pasta="x")
            opt.name_template.format(name="x", serie="x", ep="x", pasta="x")
        except (KeyError, IndexError, ValueError):
            QMessageBox.warning(self, APP, "Nos nomes só valem {name}, {serie}, {ep} e {pasta}.")
            return
        jobs, problems, outputs = [], [], {}
        for ep in self.episodes:
            if not ep.info or not ep.checked:
                continue
            plan = build(ep.info, ep.tracks, opt, key=ep.pair.key)
            if plan.output in outputs:
                plan.errors.append(f"mesmo nome de saída de {outputs[plan.output]}")
            outputs[plan.output] = ep.pair.video.name
            if plan.ok:
                jobs.append((ep, plan))
                self._set_status(ep, "na fila" + (" — " + plan.warnings[0] if plan.warnings else ""),
                                 tip="\n".join(plan.warnings))
            else:
                problems.append(f"{ep.pair.video.name}: {'; '.join(plan.errors)}")
                self._set_status(ep, "não dá: " + "; ".join(plan.errors))
        if not jobs and not problems:
            QMessageBox.information(self, APP, "Nenhum vídeo marcado para processar.")
            return
        if problems and not jobs:
            QMessageBox.warning(self, APP, "Nenhum vídeo pode ser processado:\n\n" + "\n".join(problems[:10]))
            return
        if problems and QMessageBox.question(
                self, APP, f"{len(problems)} vídeo(s) não podem ser processados assim:\n\n"
                           + "\n".join(problems[:8]) + "\n\nProcessar os outros?") != QMessageBox.Yes:
            return
        space = space_problems([p for _, p in jobs], opt)
        if space:
            QMessageBox.warning(self, APP, "Não cabe no disco:\n\n" + "\n".join(space)
                                + "\n\nLibere espaço, escolha outra pasta ou processe menos vídeos de cada vez."
                                + ("\n\n(Arquivos na lixeira continuam ocupando espaço no disco.)"
                                   if opt.replace_original else "")
                                + "\n\n(Se outra aba está processando para o mesmo disco, ela também vai ocupar espaço.)")
            return
        self.save_settings()
        to_trash = []
        if opt.replace_original:
            to_trash.append(f"os {len(jobs)} vídeos originais")
        if opt.trash_subtitles:
            to_trash.append(f"as {sum(len(p.used_subtitles) for _, p in jobs)} legendas usadas")
        if to_trash and QMessageBox.question(
                self, APP, f"Vão para a lixeira {' e '.join(to_trash)}, cada um só depois que o seu vídeo novo "
                           "ficar pronto. Continuar?") != QMessageBox.Yes:
            return
        self.jobs_total, self.jobs_done, self.job_fraction = len(jobs), 0, 0.0
        self.total.setRange(0, len(jobs))
        self.total.setValue(0)
        self.total.show()
        self.cancel.show()
        self.cancel.setEnabled(True)
        self.go.setEnabled(False)
        self._spawn(MuxWorker(jobs), self._all_done)
        self.worker.started_ep.connect(self._mux_started)
        self.worker.progress.connect(self._mux_progress)
        self.worker.ep_done.connect(self._ep_done)
        self.tracks_box.setEnabled(False)
        self.output_box.setEnabled(False)
        self.progress_changed.emit()

    def _mux_started(self, ep):
        self.job_fraction = 0.0
        self._set_status(ep, "processando… 0%")
        self.progress_changed.emit()

    def _mux_progress(self, ep, f):
        self.job_fraction = f
        self._set_status(ep, f"processando… {f * 100:.0f}%")
        self.progress_changed.emit()

    def _ep_done(self, ep, status, msg):
        label = {"ok": "✔ pronto", "erro": "✘ erro", "cancelado": "parado"}[status]
        self._set_status(ep, f"{label}: {msg}" if msg else label, tip=msg)
        if status == "ok":
            ep.checked = False      # já foi: não reprocessa se apertar de novo
            self._render(ep)
        self.jobs_done += 1
        self.job_fraction = 0.0
        self.total.setValue(self.jobs_done)
        self.progress_changed.emit()

    def _all_done(self):
        self.cancel.hide()
        self.go.setEnabled(True)
        self.tracks_box.setEnabled(True)
        self.output_box.setEnabled(True)
        ok = sum(1 for ep in self.episodes if ep.status.startswith("✔"))
        self.finished_note = f"{ok}/{self.jobs_total}"
        self.hint.setText(f"Concluído: {ok} de {self.jobs_total} vídeos.")
        self.progress_changed.emit()

    def stop(self):
        if isinstance(self.worker, (MuxWorker, SyncWorker, OnlineSearchWorker, DownloadWorker, TranscribeWorker,
                                    ModelDownloadWorker, TranslateWorker)):
            self.worker.stop = True
            self.cancel.setEnabled(False)

    # ---------------------------------------------------------------- utilidades

    def busy(self):
        return self.thread is not None and self.thread.isRunning()

    def busy_muxing(self):
        return self.busy() and isinstance(self.worker, MuxWorker)

    def _stop_worker(self):
        if self.busy():
            self.worker.stop = True
            self.thread.wait(30000)

    def _spawn(self, worker, on_finished=None):
        self.thread = QThread(self)
        self.worker = worker
        worker.moveToThread(self.thread)
        self.thread.started.connect(worker.work)
        worker.finished.connect(self.thread.quit)
        if isinstance(worker, ProbeWorker):
            worker.finished.connect(self._probe_finished)
        if on_finished:
            worker.finished.connect(on_finished)
        self.thread.finished.connect(self._update_buttons)
        self.thread.start()

    def _probe_finished(self):
        self.go.setEnabled(any(ep.info for ep in self.episodes))
        self._hint()
        self._update_buttons()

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
        if self.busy():
            self.worker.stop = True
            self.thread.wait(wait_ms)


# ------------------------------------------------------------------ janela

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.setWindowIcon(app_icon())
        self.settings = QSettings(APP, APP)
        self.taskbar = TaskbarProgress()

        self._toolbar()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._refresh_title())
        plus = QToolButton()
        plus.setIcon(QIcon.fromTheme("tab-new", QIcon.fromTheme("list-add")))
        plus.setAutoRaise(True)
        plus.setToolTip("Nova aba (Ctrl+T): outro trabalho, processado ao mesmo tempo")
        plus.clicked.connect(lambda: self.new_tab())
        self.tabs.setCornerWidget(plus, Qt.TopRightCorner)
        self.setCentralWidget(self.tabs)
        self.setAcceptDrops(True)
        self.resize(1300, 820)
        geo = self.settings.value("janela/geometria")
        if geo is not None:
            self.restoreGeometry(geo)
        self.new_tab()

    # ---------------------------------------------------------------- montagem

    def _toolbar(self):
        tb = QToolBar()
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        for icon, text, slot, keys, tip in (
                ("folder-open", "Abrir pasta", lambda: self.ws.open_folder(), QKeySequence.Open,
                 "Acrescenta uma pasta (temporada, filme) a esta aba"),
                ("list-add", "Adicionar arquivos", lambda: self.ws.open_files(), None,
                 "Acrescenta vídeos e legendas a esta aba"),
                ("tab-new", "Nova aba", lambda: self.new_tab(), QKeySequence.AddTab,
                 "Outro trabalho (outra série, um filme), com opções próprias; abas processam ao mesmo tempo"),
                ("edit-find", "Buscar legendas", lambda: self.ws.search_online(), None,
                 "Procura legendas no OpenSubtitles para os vídeos selecionados (ou todos) desta aba"),
                ("edit-clear-all", "Limpar", lambda: self.ws.clear(), None, "Esvazia a lista desta aba")):
            a = QAction(QIcon.fromTheme(icon), text, self)
            a.triggered.connect(slot)
            a.setToolTip(tip)
            if keys:
                a.setShortcut(keys)
            tb.addAction(a)
        close = QAction(self)
        close.setShortcut(QKeySequence.Close)
        close.triggered.connect(lambda: self.close_tab(self.tabs.currentIndex()))
        self.addAction(close)
        tb.addSeparator()
        a = QAction(QIcon.fromTheme("configure", QIcon.fromTheme("preferences-system")), "Configurações", self)
        a.triggered.connect(lambda: SettingsDialog(self, self.settings).exec())
        tb.addAction(a)
        a = QAction(QIcon.fromTheme("help-about"), "Sobre", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP, f"<b>{APP} {__version__}</b><br>Junta legendas e escolhe áudios de temporadas inteiras "
                       "de uma vez, em MKV ou MP4, sem recomprimir o áudio.<br>Usa o ffmpeg."))
        tb.addAction(a)

    @property
    def ws(self) -> Workspace:
        return self.tabs.currentWidget()

    def workspaces(self) -> list[Workspace]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def new_tab(self, paths=None) -> Workspace:
        ws = Workspace(self.settings)
        ws.progress_changed.connect(self._refresh_progress)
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
        if ws.busy_muxing() and QMessageBox.question(
                self, APP, f"A aba “{ws.display_name()}” ainda está processando. Parar e fechar?") != QMessageBox.Yes:
            return
        ws.shutdown()
        self.tabs.removeTab(i)
        ws.deleteLater()
        if self.tabs.count() == 0:
            self.new_tab()
        self._refresh_progress()

    # ---------------------------------------------------------------- progresso

    def _refresh_progress(self):
        total_jobs = done = 0.0
        running = 0
        for i, ws in enumerate(self.workspaces()):
            value = ws.progress_value()
            name = ws.display_name()
            if len(name) > 40:
                name = name[:38] + "…"
            if value is not None:
                running += 1
                self.tabs.setTabText(i, f"{name} — {value * 100:.0f}%")
                self.tabs.setTabIcon(i, QIcon.fromTheme("media-playback-start"))
                total_jobs += ws.jobs_total
                done += value * ws.jobs_total
            else:
                self.tabs.setTabText(i, name + (f" ✔ {ws.finished_note}" if ws.finished_note else ""))
                self.tabs.setTabIcon(i, QIcon())
            self.tabs.setTabToolTip(i, "\n".join(ws.sources) or "aba vazia")
        overall = done / total_jobs if total_jobs else None
        self.taskbar.update(overall)
        self._refresh_title(running, overall)

    def _refresh_title(self, running=None, overall=None):
        if running is None:
            values = [(ws.progress_value(), ws.jobs_total) for ws in self.workspaces()]
            active = [(v, n) for v, n in values if v is not None]
            running = len(active)
            total = sum(n for _, n in active)
            overall = sum(v * n for v, n in active) / total if total else None
        if overall is None:
            self.setWindowTitle(APP)
        else:
            tabs = f" ({running} abas)" if running > 1 else ""
            self.setWindowTitle(f"{overall * 100:.0f}% processando{tabs} — {APP}")

    # ---------------------------------------------------------------- arrastar e soltar

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [host_path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        ws = self.ws
        # aba ocupada processando: o que chega vai para uma aba nova
        if ws.busy_muxing():
            ws = self.new_tab()
        ws.add_paths(paths)

    def closeEvent(self, e):
        self.settings.setValue("janela/geometria", self.saveGeometry())
        self.ws.save_settings()
        busy = [ws for ws in self.workspaces() if ws.busy_muxing()]
        if busy:
            names = ", ".join(ws.display_name() for ws in busy)
            if QMessageBox.question(self, APP, f"Ainda processando ({names}). Parar e sair?") != QMessageBox.Yes:
                e.ignore()
                return
        for ws in self.workspaces():
            ws.shutdown()
        self.taskbar.update(None)
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        QMessageBox.critical(None, APP, "O ApposoFlix precisa do ffmpeg. Instale com: sudo dnf install ffmpeg")
        return 1
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.ws.add_paths(sys.argv[1:])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
