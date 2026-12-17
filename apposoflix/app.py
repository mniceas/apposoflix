"""Interface do ApposoFlix (PySide6)."""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from . import __version__
from .match import Pair, SubtitleFile, pair, scan
from .naming import LANGUAGES, SUB_EXTS, subtitle_tags
from .plan import Options, Track, apply_to, build, external_track, language_name, space_problems, tracks_from
from .portal import host_path
from .preview import audio_clip, subtitle_lines
from .probe import MediaInfo, ProbeError, probe
from .runner import Cancelled, run

APP = "ApposoFlix"
LANG_CHOICES = [(k, f"{v.name or 'Indefinido'} ({k})") for k, v in LANGUAGES.items()]


@dataclass
class Episode:
    pair: Pair
    info: MediaInfo | None = None
    error: str = ""
    row: int = 0
    tracks: list[Track] | None = None     # None = ainda lendo o arquivo


# ------------------------------------------------------------------ trabalho em segundo plano

class ProbeWorker(QObject):
    done = Signal(int, object, str)   # linha, MediaInfo|None, erro
    finished = Signal()

    def __init__(self, episodes):
        super().__init__()
        self.episodes = episodes

    def work(self):
        for ep in self.episodes:
            try:
                self.done.emit(ep.row, probe(ep.pair.video), "")
            except ProbeError as e:
                self.done.emit(ep.row, None, str(e))
        self.finished.emit()


class MuxWorker(QObject):
    started_row = Signal(int)
    progress = Signal(int, float)
    row_done = Signal(int, str, str)  # linha, status ("ok"/"erro"/"cancelado"), mensagem
    finished = Signal()

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs          # [(linha, Plan)]
        self.stop = False

    def work(self):
        for row, plan in self.jobs:
            if self.stop:
                self.row_done.emit(row, "cancelado", "")
                continue
            self.started_row.emit(row)
            try:
                final = run(plan, None, lambda f, r=row: self.progress.emit(r, f), lambda: self.stop)
                note = ("; ".join(plan.warnings)) if plan.warnings else ""
                self.row_done.emit(row, "ok", f"{final.name}" + (f" — {note}" if note else ""))
            except Cancelled:
                self.row_done.emit(row, "cancelado", "")
            except Exception as e:  # noqa: BLE001 — mostra qualquer erro na linha e segue para a próxima
                self.row_done.emit(row, "erro", str(e))
        self.finished.emit()


# ------------------------------------------------------------------ janela

COL_EP, COL_VIDEO, COL_AUDIO, COL_SUBS, COL_STATUS = range(5)
TRACK_HEADERS = ["Manter", "Tipo", "De onde", "Formato", "Idioma", "Nome da faixa", "Padrão", "Forçada",
                 "Sincronia", ""]
T_KEEP, T_KIND, T_FROM, T_FMT, T_LANG, T_TITLE, T_DEFAULT, T_FORCED, T_SYNC, T_PREVIEW = range(len(TRACK_HEADERS))


APP_ID = "io.github.mniceas.ApposoFlix"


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


def short(t: Track) -> str:
    """Resumo de uma faixa para a lista de episódios: idioma, ★ se padrão, F se forçada."""
    s = t.language
    if t.forced:
        s += " F"
    if t.default:
        s += " ★"
    return s


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.setWindowIcon(app_icon())
        self.settings = QSettings(APP, APP)
        self.episodes: list[Episode] = []
        self.leftover: list[SubtitleFile] = []
        self.current: Episode | None = None
        self.thread: QThread | None = None
        self.worker = None
        self.sources: list[str] = []

        self._toolbar()
        central = QWidget()
        lay = QVBoxLayout(central)
        self.hint = QLabel("Arraste uma pasta de temporada (ou vídeos e legendas) para cá, ou use “Abrir pasta”.")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: palette(placeholder-text); padding: 6px;")
        lay.addWidget(self.hint)

        split = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Ep.", "Vídeo", "Áudios", "Legendas", "Situação"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setToolTip("Clique num vídeo para ver e mudar as faixas dele (Ctrl/Shift: vários, para "
                              "“Aplicar aos selecionados”). ★ = padrão · F = forçada · + = de arquivo · "
                              "a caixinha marca quem será processado")
        h = self.table.horizontalHeader()
        for c, mode in ((COL_EP, QHeaderView.ResizeToContents), (COL_VIDEO, QHeaderView.Stretch),
                        (COL_AUDIO, QHeaderView.ResizeToContents), (COL_SUBS, QHeaderView.ResizeToContents),
                        (COL_STATUS, QHeaderView.Stretch)):
            h.setSectionResizeMode(c, mode)
        self.table.currentCellChanged.connect(lambda row, *_: self._select(row))
        self.table.itemSelectionChanged.connect(lambda: self._refresh_apply_label())
        split.addWidget(self.table)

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

        self.setCentralWidget(central)
        self.setAcceptDrops(True)
        self.resize(1300, 820)
        self._load_settings()
        self._show_tracks()

    # ---------------------------------------------------------------- montagem

    def _toolbar(self):
        tb = QToolBar()
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        for icon, text, slot in (("folder-open", "Abrir pasta", self.open_folder),
                                 ("list-add", "Adicionar arquivos", self.open_files),
                                 ("edit-clear-all", "Limpar", lambda: self.load([]))):
            a = QAction(QIcon.fromTheme(icon), text, self)
            a.triggered.connect(slot)
            tb.addAction(a)
        tb.addSeparator()
        a = QAction(QIcon.fromTheme("help-about"), "Sobre", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP, f"<b>{APP} {__version__}</b><br>Junta legendas e escolhe áudios de temporadas inteiras "
                       "de uma vez, em MKV ou MP4, sem recomprimir o áudio.<br>Usa o ffmpeg."))
        tb.addAction(a)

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
        self.tracks.setTextElideMode(Qt.ElideMiddle)
        self.tracks.horizontalHeaderItem(T_SYNC).setToolTip(
            "Ajuste de tempo da legenda em segundos: + atrasa (aparece depois), − adianta.")
        self.tracks.horizontalHeaderItem(T_PREVIEW).setToolTip("Ouvir 20 s do áudio / ver as primeiras falas")
        self.tracks.currentCellChanged.connect(lambda *_: self._update_buttons())
        v.addWidget(self.tracks)

        row = QHBoxLayout()
        self.add_sub = QPushButton(QIcon.fromTheme("add-subtitle", QIcon.fromTheme("list-add")), "Adicionar legenda…")
        self.add_sub.setToolTip("Escolher um arquivo de legenda para este vídeo")
        self.add_sub.clicked.connect(self.add_subtitle_dialog)
        self.del_sub = QPushButton(QIcon.fromTheme("list-remove"), "Tirar")
        self.del_sub.setToolTip("Tira da lista a legenda de arquivo selecionada (o arquivo não é apagado).\n"
                                "Para tirar uma faixa que já está no vídeo, desmarque “Manter”.")
        self.del_sub.clicked.connect(self.remove_subtitle)
        self.up = QPushButton(QIcon.fromTheme("go-up"), "")
        self.up.setToolTip("Subir a faixa (ordem no arquivo final e no Jellyfin)")
        self.up.clicked.connect(lambda: self.move_track(-1))
        self.down = QPushButton(QIcon.fromTheme("go-down"), "")
        self.down.setToolTip("Descer a faixa")
        self.down.clicked.connect(lambda: self.move_track(1))
        self.apply_all = QPushButton(QIcon.fromTheme("edit-copy"), "Aplicar a todos os vídeos")
        self.apply_all.setToolTip("Copia estas escolhas para os outros vídeos (ou só para os selecionados na lista),\n"
                                  "faixa por faixa: faixas do vídeo pela posição (1º áudio, 2º áudio…),\n"
                                  "legendas de arquivo pelo idioma. Para selecionar vários: Ctrl ou Shift + clique.")
        self.apply_all.clicked.connect(self.apply_to_all)
        for w in (self.add_sub, self.del_sub, self.up, self.down):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.apply_all)
        v.addLayout(row)
        tip = QLabel("“Padrão” liga a faixa sozinha no Jellyfin. “Forçada” é a legenda só de placas e falas em "
                     "outra língua. Nome vazio numa legenda de arquivo = nome do idioma.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(tip)
        return self.tracks_box

    def _output_box(self):
        box = QGroupBox("Saída (vale para todos)")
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
        self._form = f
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

    SAVED = (("container", "container"), ("compress", "compress"), ("encoder", "encoder"),
             ("out_mode", "out_mode"), ("name_mode", "name_mode"), ("title_mode", "title_mode"))

    def _load_settings(self):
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
        geo = s.value("janela/geometria")
        if geo is not None:
            self.restoreGeometry(geo)
        self._refresh_output_rows()

    def _save_settings(self):
        s = self.settings
        for attr, key in self.SAVED:
            s.setValue(f"saida/{key}", str(getattr(self, attr).currentData()))
        for attr in ("sub_tpl", "out_dir", "name_tpl"):
            s.setValue(f"saida/{attr}", getattr(self, attr).text())
        for attr in ("replace", "trash_subs"):
            s.setValue(f"saida/{attr}", getattr(self, attr).isChecked())
        s.setValue("janela/geometria", self.saveGeometry())

    # ---------------------------------------------------------------- entrada

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [host_path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_paths(paths)

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta da temporada", self.settings.value("last_dir", str(Path.home())))
        if d:
            self.settings.setValue("last_dir", d)
            self.load([d])

    def open_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Vídeos e legendas", self.settings.value("last_dir", str(Path.home())),
            "Vídeos e legendas (*.mkv *.mp4 *.m4v *.avi *.mov *.webm *.ts *.m2ts *.srt *.ass *.ssa *.vtt *.sup);;Todos (*)")
        if files:
            self.settings.setValue("last_dir", str(Path(files[0]).parent))
            self.add_paths(files)

    def add_paths(self, paths):
        """Só legendas e já há vídeos abertos: junta aos vídeos (sem perder o que foi ajustado).
        Senão, abre tudo de novo junto com o que já estava."""
        paths = [Path(p) for p in paths]
        only_subs = paths and all(p.is_file() and p.suffix.lower() in SUB_EXTS for p in paths)
        if only_subs and self.episodes:
            self.attach_subtitles(paths)
        else:
            self.load(self.sources + [str(p) for p in paths])

    def load(self, paths):
        if self.busy():
            return
        self.sources = list(dict.fromkeys(paths))
        videos, subs = scan(self.sources)
        pairs, self.leftover = pair(videos, subs)
        self.episodes = [Episode(p, row=i) for i, p in enumerate(pairs)]
        self.current = None
        self.table.setRowCount(len(self.episodes))
        many_folders = len({ep.pair.video.parent for ep in self.episodes}) > 1
        for ep in self.episodes:
            v = ep.pair.video
            self._set(ep.row, COL_EP, ep.pair.key.label() if ep.pair.key else "—")
            it = self.table.item(ep.row, COL_EP)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            # Só marca quem ganha legenda; os outros entram quando forem editados
            it.setCheckState(Qt.Checked if ep.pair.subtitles else Qt.Unchecked)
            self._set(ep.row, COL_VIDEO, f"{v.parent.name} / {v.name}" if many_folders else v.name, tip=str(v))
            for c in (COL_AUDIO, COL_SUBS):
                self._set(ep.row, c, "…")
            self._set(ep.row, COL_STATUS, "lendo faixas…")
        self._hint()
        self._show_tracks()
        if self.episodes:
            self._spawn(ProbeWorker(self.episodes))
            self.worker.done.connect(self._probed)
            self.table.selectRow(0)
        self.go.setEnabled(False)

    def _hint(self):
        if not self.episodes:
            self.hint.setText("Nenhum vídeo encontrado. Arraste uma pasta de temporada para cá."
                              if self.sources else "Arraste uma pasta de temporada (ou vídeos e legendas) para cá, "
                                                   "ou use “Abrir pasta”.")
            return
        n_new = sum(1 for ep in self.episodes for t in (ep.tracks or []) if t.external) if \
            all(ep.tracks is not None for ep in self.episodes) else sum(len(ep.pair.subtitles) for ep in self.episodes)
        hint = f"{len(self.episodes)} vídeos · {n_new} legendas de arquivo encontradas · clique num vídeo para ver as faixas dele"
        if self.leftover:
            hint += f" · {len(self.leftover)} legenda(s) sem vídeo: " + ", ".join(s.path.name for s in self.leftover[:3])
        self.hint.setText(hint)

    def _probed(self, row, info, error):
        ep = self.episodes[row]
        ep.info, ep.error = info, error
        if info:
            ep.tracks = tracks_from(info, [(s.path, s.tags) for s in ep.pair.subtitles])
            self._set(row, COL_STATUS, "pronto")
            self._refresh_row(ep)
        else:
            ep.tracks = []
            self._set(row, COL_STATUS, f"erro: {error}")
        if ep is self.current:
            self._show_tracks()

    # ---------------------------------------------------------------- lista de episódios

    def _refresh_row(self, ep: Episode):
        if ep.tracks is None:
            return
        for col, kind in ((COL_AUDIO, "audio"), (COL_SUBS, "subtitle")):
            kept = [t for t in ep.tracks if t.kind == kind and t.keep]
            text = ", ".join(short(t) + ("+" if t.external else "") for t in kept) or "nenhuma"
            tip = "\n".join(("arquivo " + t.path.name if t.external else "no vídeo") + f": {language_name(t.language)}"
                            + (f" “{t.final_title()}”" if t.final_title() else "")
                            + (" · padrão" if t.default else "") + (" · forçada" if t.forced else "") for t in kept)
            removed = sum(1 for t in ep.tracks if t.kind == kind and not t.keep)
            if removed:
                text += f"  (−{removed})"
            self._set(ep.row, col, text, tip=(tip + "\n\n+ = de arquivo · ★ = padrão · F = forçada").strip())

    def _select(self, row):
        self.current = self.episodes[row] if 0 <= row < len(self.episodes) else None
        self._show_tracks()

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
            lang.addItem(label, k)
        if lang.findData(t.language) < 0:
            lang.addItem(t.language, t.language)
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
        self.tracks.setCellWidget(r, T_KEEP, self._centered(keep))
        self.tracks.setCellWidget(r, T_LANG, lang)
        self.tracks.setCellWidget(r, T_TITLE, title)
        self.tracks.setCellWidget(r, T_DEFAULT, self._centered(dflt))
        self.tracks.setCellWidget(r, T_FORCED, self._centered(frc))
        sync = None
        if t.kind == "subtitle":
            sync = QDoubleSpinBox()
            sync.setRange(-600, 600)
            sync.setDecimals(2)
            sync.setSingleStep(0.1)
            sync.setSuffix(" s")
            sync.setValue(t.offset)
            sync.setToolTip("+ atrasa a legenda (aparece depois) · − adianta")
            sync.valueChanged.connect(lambda v, t=t: self._edit(t, offset=round(v, 3)))
            self.tracks.setCellWidget(r, T_SYNC, sync)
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
        self.tracks.setCellWidget(r, T_PREVIEW, self._centered(prev))
        for w in (lang, title, dflt, frc, sync):
            if w is not None:
                w.setEnabled(t.keep)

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
        if "language" in changes or "forced" in changes:
            rebuild = True               # atualiza o nome automático
        # mexeu num vídeo: ele entra na lista de processamento
        self.table.item(ep.row, COL_EP).setCheckState(Qt.Checked)
        self._refresh_row(ep)
        if rebuild:
            cur = self.tracks.currentRow()
            self._show_tracks()
            self.tracks.selectRow(cur)

    def _update_buttons(self):
        ep = self.current
        ready = ep is not None and ep.tracks is not None and ep.info is not None and not self.busy_muxing()
        self.add_sub.setEnabled(ready)
        self.apply_all.setEnabled(ready and len(self.episodes) > 1)
        r = self.tracks.currentRow()
        self.del_sub.setEnabled(ready and 0 <= r < len(ep.tracks) and ep.tracks[r].external)
        self.up.setEnabled(ready and 0 <= r < len(ep.tracks))
        self.down.setEnabled(ready and 0 <= r < len(ep.tracks))

    def add_subtitle_dialog(self):
        ep = self.current
        files, _ = QFileDialog.getOpenFileNames(
            self, f"Legendas para {ep.pair.video.name}", str(ep.pair.video.parent),
            "Legendas (*.srt *.ass *.ssa *.vtt *.sup);;Todos (*)")
        for f in files:
            self._add_track(ep, Path(f), origin=False)
        self._refresh_row(ep)
        self._show_tracks()
        self.table.item(ep.row, COL_EP).setCheckState(Qt.Checked)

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
                self._refresh_row(ep)
                self.table.item(ep.row, COL_EP).setCheckState(Qt.Checked)
        # Uma legenda só que não casou com nada: vai para o vídeo selecionado
        if len(left) == 1 and self.current is not None and self.current.tracks is not None:
            self._add_track(self.current, left[0].path, origin=False)
            self._refresh_row(self.current)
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
            self._refresh_row(ep)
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
        self.table.item(ep.row, COL_EP).setCheckState(Qt.Checked)
        self._refresh_row(ep)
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
        q = (f"Copiar as escolhas de “{src.pair.video.name}” para os {which} {len(targets)} vídeos?\n\n"
             "Faixas do vídeo casam pela posição (1º áudio com 1º áudio…), legendas de arquivo pelo idioma.")
        if hand_added:
            q += f"\n\n{hand_added} legenda(s) escolhida(s) à mão neste vídeo não são copiadas (são deste vídeo)."
        if QMessageBox.question(self, APP, q) != QMessageBox.Yes:
            return
        partial = []
        for ep in targets:
            _done, missing = apply_to(src.tracks, ep.tracks)
            if missing:
                partial.append(ep.pair.video.name)
            self._refresh_row(ep)
            self.table.item(ep.row, COL_EP).setCheckState(Qt.Checked)
        self.table.item(src.row, COL_EP).setCheckState(Qt.Checked)
        msg = f"Aplicado a {len(targets)} vídeos."
        if partial:
            msg += (f" {len(partial)} {'não tem' if len(partial) == 1 else 'não têm'} alguma faixa deste "
                    "(nessa faixa ficaram como estavam): "
                    + ", ".join(partial[:3]) + ("…" if len(partial) > 3 else ""))
        self.hint.setText(msg)

    @staticmethod
    def _centered(w):
        box = QWidget()
        l = QHBoxLayout(box)
        l.setContentsMargins(0, 0, 0, 0)
        l.setAlignment(Qt.AlignCenter)
        l.addWidget(w)
        return box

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
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit):
            focus.editingFinished.emit()   # grava o nome que ainda está sendo digitado
        opt = self.options()
        jobs, problems, outputs = [], [], {}
        for ep in self.episodes:
            if not ep.info or self.table.item(ep.row, COL_EP).checkState() != Qt.Checked:
                continue
            plan = build(ep.info, ep.tracks, opt, key=ep.pair.key)
            if plan.output in outputs:
                plan.errors.append(f"mesmo nome de saída de {outputs[plan.output]}")
            outputs[plan.output] = ep.pair.video.name
            if plan.ok:
                jobs.append((ep.row, plan))
                self._set(ep.row, COL_STATUS, "na fila" + (" — " + plan.warnings[0] if plan.warnings else ""),
                          tip="\n".join(plan.warnings))
            else:
                problems.append(f"{ep.pair.video.name}: {'; '.join(plan.errors)}")
                self._set(ep.row, COL_STATUS, "não dá: " + "; ".join(plan.errors))
        try:
            opt.subfolder_template.format(name="x", serie="x", ep="x", pasta="x")
            opt.name_template.format(name="x", serie="x", ep="x", pasta="x")
        except (KeyError, IndexError, ValueError):
            QMessageBox.warning(self, APP, "Nos nomes só valem {name}, {serie}, {ep} e {pasta}.")
            return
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
                                   if opt.replace_original else ""))
            return
        self._save_settings()
        to_trash = []
        if opt.replace_original:
            to_trash.append(f"os {len(jobs)} vídeos originais")
        if opt.trash_subtitles:
            to_trash.append(f"as {sum(len(p.used_subtitles) for _, p in jobs)} legendas usadas")
        if to_trash and QMessageBox.question(
                self, APP, f"Vão para a lixeira {' e '.join(to_trash)}, cada um só depois que o seu vídeo novo "
                           "ficar pronto. Continuar?") != QMessageBox.Yes:
            return
        self.total.setRange(0, len(jobs))
        self.total.setValue(0)
        self.total.show()
        self.cancel.show()
        self.cancel.setEnabled(True)
        self.go.setEnabled(False)
        self._spawn(MuxWorker(jobs), self._all_done)
        self.worker.started_row.connect(lambda r: self._set(r, COL_STATUS, "processando… 0%"))
        self.worker.progress.connect(lambda r, f: self._set(r, COL_STATUS, f"processando… {f*100:.0f}%"))
        self.worker.row_done.connect(self._row_done)
        self.tracks_box.setEnabled(False)

    def _row_done(self, row, status, msg):
        label = {"ok": "✔ pronto", "erro": "✘ erro", "cancelado": "parado"}[status]
        self._set(row, COL_STATUS, f"{label}: {msg}" if msg else label, tip=msg)
        self.total.setValue(self.total.value() + 1)

    def _all_done(self):
        self.cancel.hide()
        self.go.setEnabled(True)
        self.tracks_box.setEnabled(True)
        ok = sum(1 for r in range(self.table.rowCount()) if self.table.item(r, COL_STATUS).text().startswith("✔"))
        self.hint.setText(f"Concluído: {ok} de {self.total.maximum()} vídeos.")

    def stop(self):
        if isinstance(self.worker, MuxWorker):
            self.worker.stop = True
            self.cancel.setEnabled(False)

    # ---------------------------------------------------------------- utilidades

    def busy(self):
        return self.thread is not None and self.thread.isRunning()

    def busy_muxing(self):
        return self.busy() and isinstance(self.worker, MuxWorker)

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

    def closeEvent(self, e):
        self._save_settings()
        if self.busy_muxing():
            if QMessageBox.question(self, APP, "Ainda processando. Parar e sair?") != QMessageBox.Yes:
                e.ignore()
                return
            self.worker.stop = True
            self.thread.wait(15000)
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
        w.load(sys.argv[1:])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
