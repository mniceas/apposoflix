"""Preferências guardadas (QSettings): idiomas, pastas, padrões das abas, contas, modelos e atalhos. Sem janelas."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

from .i18n import LANG, stamp, system_language, tr
from . import library, logbook, naming, plan
from .mediaserver import PROGRAMS
from .shelves import TYPES, Shelf

# ------------------------------------------------------------------ idiomas

APP_LANGUAGE = "pt-BR" if LANG == "pt" else "en-US"       # o da interface: vale para os títulos do TMDB
_SYSTEM_SUBTITLES = {"pt": "pt-br", "en": "eng", "es": "spa", "fr": "fre", "de": "ger", "it": "ita", "ja": "jpn", "ko": "kor", "zh": "chi",
                     "ru": "rus", "pl": "pol", "nl": "dut", "sv": "swe", "tr": "tur", "uk": "ukr", "ar": "ara", "hi": "hin"}
SUBTITLE_CHOICES = [k for k in naming.LANGUAGES if k not in ("und", "por")]
METADATA_CHOICES = (("pt-BR", tr("Português (Brasil)")), ("pt-PT", tr("Português (Portugal)")), ("en-US", "English"),
                    ("es-ES", "Español"), ("es-MX", "Español (Latinoamérica)"), ("fr-FR", "Français"),
                    ("de-DE", "Deutsch"), ("it-IT", "Italiano"), ("ja-JP", "日本語"), ("ko-KR", "한국어"),
                    ("zh-CN", "中文"), ("ru-RU", "Русский"))


def first_languages(settings: QSettings) -> None:
    """Primeira abertura: os idiomas de legenda começam pelo do sistema. Quem já usava o app fica com o que tinha."""
    if settings.value("idiomas/legendas") or settings.value("opensubtitles/idiomas"):
        return
    main = "pt-br" if settings.value("janela/versao_vista") else _SYSTEM_SUBTITLES.get(system_language(), "eng")
    settings.setValue("idiomas/legendas", "eng" if main == "eng" else f"{main}, eng")


def subtitle_languages(settings: QSettings) -> list[str]:
    """Idiomas de legenda em ordem de preferência; o primeiro é o principal."""
    raw = settings.value("idiomas/legendas") or settings.value("opensubtitles/idiomas") or "pt-br, eng"   # 2º: até a 0.5
    langs = [x.strip().lower() for x in str(raw).split(",") if x.strip()]
    return list(dict.fromkeys("pt-br" if x == "por" else x for x in langs)) or ["pt-br", "eng"]


def audio_language(settings: QSettings) -> str:
    """Áudio que deve ser o padrão ("" = o que já é padrão em cada vídeo)."""
    return str(settings.value("idiomas/audio", "") or "")


def metadata_language(settings: QSettings) -> str:
    """Idioma do TMDB (títulos, sinopses): o do app, se não escolheu outro."""
    return str(settings.value("idiomas/metadados", "") or "") or APP_LANGUAGE


def prefer_sdh(settings: QSettings) -> bool:
    return settings.value("idiomas/sdh", False, type=bool)


def apply_languages(settings: QSettings) -> None:
    """Passa as preferências de legenda para quem escolhe as faixas."""
    naming.set_preferred(subtitle_languages(settings), prefer_sdh(settings))
    plan.CLEAN_NAMES = clean_names(settings)


# ------------------------------------------------------------------ comportamento

NOTIFY_CHOICES = ((tr("Quando o ApposoFlix não estiver na frente"), "fundo"), (tr("Sempre"), "sempre"), (tr("Nunca"), "nunca"))


def auto_sync(settings: QSettings) -> bool:
    """Sincronizar sozinho as legendas que entram nos vídeos."""
    return settings.value("legendas/sincronizar", True, type=bool)


def detect_language(settings: QSettings) -> bool:
    """Descobrir sozinho, pelo áudio, o idioma dos áudios sem idioma marcado (~6 s por vídeo na placa)."""
    return settings.value("idiomas/descobrir_audio", True, type=bool)


def clean_names(settings: QSettings) -> bool:
    """Tirar nomes de grupo, de site e dados técnicos do nome das faixas."""
    return settings.value("idiomas/limpar_nomes", True, type=bool)


def tags_in_place(settings: QSettings) -> bool:
    """Ao trocar o original, se só mudam etiquetas (idioma, nome, padrão), alterar o próprio MKV em vez de copiar tudo."""
    return settings.value("saida/so_etiquetas", True, type=bool)


def write_nfo(settings: QSettings) -> bool:
    """Deixar junto do vídeo pronto um .nfo só com o código da obra no TMDB (nfo.py)."""
    return settings.value("pastas/nfo", True, type=bool)


def watch_folder(settings: QSettings) -> Path | None:
    """Pasta onde avisar quando chega vídeo novo (watch.py); None = desligado. Sem escolha, a de Downloads."""
    if not settings.value("pastas/vigiar", False, type=bool):
        return None
    chosen = str(settings.value("pastas/vigiada", "") or "").strip()
    return Path(chosen or QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))


def remember_choices(settings: QSettings) -> bool:
    """Lembrar as escolhas de faixas de cada série (choices.py)."""
    return settings.value("idiomas/lembrar_series", True, type=bool)


def only_my_languages(settings: QSettings) -> bool:
    """Abrir os vídeos só com as legendas dos idiomas preferidos marcadas."""
    return settings.value("legendas/so_meus_idiomas", False, type=bool)


def notify_when(settings: QSettings) -> str:
    return str(settings.value("avisos/fim", "fundo") or "fundo")


def appearance(settings: QSettings) -> tuple[str, str, str]:
    """(modo, claro a partir de, escuro a partir de). Modo: sistema | claro | escuro | horario."""
    mode = str(settings.value("aparencia/modo", "sistema") or "sistema")
    return (mode if mode in ("sistema", "claro", "escuro", "horario") else "sistema",
            str(settings.value("aparencia/claro", "06:00") or "06:00"), str(settings.value("aparencia/escuro", "18:00") or "18:00"))


def accent(settings: QSettings) -> str:
    """Cor de destaque escolhida no app ("#rrggbb"; "" = a do sistema)."""
    from PySide6.QtGui import QColor
    value = str(settings.value("aparencia/destaque", "") or "")
    return value if value and QColor(value).isValid() else ""


def color_scheme(settings: QSettings) -> str:
    """Esquema de cores do app ("" = o do sistema; senão uma chave de tema.OWN)."""
    from .tema import OWN
    value = str(settings.value("aparencia/esquema", "") or "")
    return value if value in OWN else ""


def widget_style(settings: QSettings) -> str:
    """Estilo dos controles escolhido no app ("" = o do sistema)."""
    return str(settings.value("aparencia/estilo", "") or "")


def check_updates(settings: QSettings) -> bool:
    """Procurar uma versão nova do app no GitHub a cada abertura."""
    return settings.value("avisos/atualizacoes", True, type=bool)


def find_dubs(settings: QSettings) -> bool:
    """Vídeo sem áudio no idioma principal: dizer se há dublagem e procurar uma cópia dublada nos arquivos da pessoa (dubs.py)."""
    return settings.value("idiomas/dublagem", True, type=bool)


def dub_folders(settings: QSettings) -> list[Path]:
    """Onde procurar a cópia dublada: as bibliotecas, Downloads, a pasta vigiada e a do último “Adicionar vídeo ou áudio…”."""
    chosen = [str(settings.value(k, "") or "").strip() for k in ("pastas/vigiada", "janela/outro_video")]
    folders = [s.folder for s in libraries(settings)] + [Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))] \
        + [Path(x) for x in chosen if x]
    return [f for f in dict.fromkeys(folders) if f != Path.home() and f.is_dir()]


def dub_list(settings: QSettings):
    from .dubs import DubList
    return DubList(cache_dir() / "dublagem", subtitle_languages(settings)[0])


def dubs_status(settings: QSettings) -> tuple[str, str]:
    """(estado, texto) da lista de dublagens, para o Status: sem usar a internet."""
    when, error = (str(settings.value(k, "") or "") for k in ("dublagem/conferida", "dublagem/erro"))
    if not find_dubs(settings):
        return "falta", tr("desligada em Idiomas")
    if error:
        return "erro", error
    if not when:
        return "falta", tr("ainda não baixada: vem quando você abrir um anime sem áudio no seu idioma")
    return "ok", tr("lista de animes dublados · conferida {0}", when)


def store_dubs_check(settings: QSettings, error: str = "") -> None:
    from datetime import datetime
    settings.setValue("dublagem/erro", error)
    if not error:
        settings.setValue("dublagem/conferida", stamp())


def update_status(settings: QSettings) -> tuple[str, str]:
    """(estado, texto) da última conferência de versão, para o Status: sem usar a internet."""
    from . import __version__
    from .updates import newer
    when, last = str(settings.value("atualizacoes/conferida", "") or ""), str(settings.value("atualizacoes/ultima", "") or "")
    error = str(settings.value("atualizacoes/erro", "") or "")
    if error:
        return "erro", tr("{0} (você tem a {1})", error, __version__)
    if not when:
        return "falta", tr("ainda não conferido (você tem a {0})", __version__) + ("" if check_updates(settings) else
                                                                             tr(" · conferência ao abrir desligada"))
    if last and newer(last):
        return "erro", tr("versão {0} disponível (você tem a {1}): botão “Atualizar” no canto direito da barra", last, __version__)
    return "ok", tr("você tem a mais nova ({0}) · conferido {1}", __version__, when)


def store_update_check(settings: QSettings, release, error: str = "") -> None:
    from datetime import datetime
    if error:
        settings.setValue("atualizacoes/erro", error)
        return
    settings.setValue("atualizacoes/erro", "")
    settings.setValue("atualizacoes/ultima", release.version)
    settings.setValue("atualizacoes/conferida", stamp())


def warn_crowded(settings: QSettings) -> bool:
    """Perguntar antes de um trabalho pesado quando um jogo ou outro programa está usando a placa ou o processador."""
    return settings.value("avisos/ocupado", True, type=bool)


# ------------------------------------------------------------------ levar as configurações para outro lugar

# só o que é preferência. Contas, chaves, cotas e a posição da janela ficam de fora (lista do que entra, não do que sai)
def encode_pace(settings: QSettings, encoder: str) -> float:
    """Quanto o vídeo inteiro leva neste PC em relação aos trechos medidos (estimate.PACE até comprimir o primeiro)."""
    from .estimate import PACE
    try:
        got = float(settings.value(f"tempo/{encoder}", 0) or 0)
    except (TypeError, ValueError):
        got = 0.0
    return got if 0.1 <= got <= 5 else PACE.get(encoder, 1.0)


def learn_pace(settings: QSettings, encoder: str, ratio: float) -> None:
    """Um vídeo ficou pronto: a próxima estimativa de tempo anda meio caminho até o que ele levou (um jogo aberto não estraga a conta)."""
    settings.setValue(f"tempo/{encoder}", round((encode_pace(settings, encoder) + min(max(ratio, 0.1), 5.0)) / 2, 3))


EXPORTED = ("idiomas", "pastas", "padrao", "saida", "legendas", "traducao", "avisos", "atalhos", "aparencia")


def _exportable(key: str) -> bool:
    group, _, name = key.partition("/")
    return group in EXPORTED and bool(name) and (group != "atalhos" or any(name == x[0] for x in SHORTCUTS))


def export_settings(settings: QSettings) -> dict:
    def text(v) -> str:
        return str(v).lower() if isinstance(v, bool) else "" if v is None else str(v)
    values = {k: text(settings.value(k)) for k in sorted(settings.allKeys()) if _exportable(k)}
    values["idiomas/legendas"] = ", ".join(subtitle_languages(settings))        # até a 0.5 ficava em outra chave
    return {"apposoflix": 1, "configuracoes": values}


def import_settings(settings: QSettings, data) -> int:
    """Troca as preferências pelas do arquivo; contas e chaves continuam. ValueError se não for um arquivo destes."""
    values = data.get("configuracoes") if isinstance(data, dict) and data.get("apposoflix") == 1 else None
    if not isinstance(values, dict):
        raise ValueError(tr("este arquivo não é de configurações do ApposoFlix"))
    good = {k: v for k, v in values.items() if _exportable(k) and isinstance(v, str) and len(v) < 4096}
    if not good:
        raise ValueError(tr("o arquivo não tem nenhuma configuração"))
    for k in settings.allKeys():
        if _exportable(k):
            settings.remove(k)
    for k, v in good.items():
        settings.setValue(k, v)
    settings.sync()
    return len(good)


# ------------------------------------------------------------------ programa de mídia

def media_choice(settings: QSettings) -> str:
    """O escolhido em Configurações → Pastas; "" = automático."""
    key = str(settings.value("pastas/programa", "") or "")
    return key if key in PROGRAMS else ""


def media_program_auto(settings: QSettings) -> str:
    """O achado neste computador ou, sem nenhum, o Jellyfin."""
    found = str(settings.value("janela/programa_achado", "") or "")
    return found if found in PROGRAMS else "jellyfin"


def media_program(settings: QSettings) -> str:
    return media_choice(settings) or media_program_auto(settings)


def remember_media(settings: QSettings, found: list[str]) -> None:
    """Guarda o que foi achado. Nada respondendo agora não desfaz o de antes; com vários, o de antes tem a preferência."""
    if found and str(settings.value("janela/programa_achado", "") or "") not in found:
        settings.setValue("janela/programa_achado", found[0])


def apply_media(settings: QSettings) -> None:
    library.set_program(media_program(settings))


# ------------------------------------------------------------------ pastas

def cache_dir() -> Path:
    return Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation))


def subtitles_dir(settings: QSettings, kind: str) -> Path:
    """Onde ficam as legendas feitas pelo app. kind: baixadas | geradas | traduzidas"""
    chosen = str(settings.value("pastas/legendas", "") or "").strip()
    return Path(chosen) / kind if chosen else cache_dir() / f"legendas-{kind}"


def libraries(settings: QSettings) -> list[Shelf]:
    """Bibliotecas do programa de mídia, na ordem em que a pessoa pôs."""
    raw = str(settings.value("pastas/bibliotecas", "") or "")
    if not raw:                                        # primeiras montagens da 0.6: só séries e filmes
        old = ((k, str(settings.value(f"pastas/{name}", "") or "").strip()) for k, name in (("serie", "series"), ("filme", "filmes")))
        return [Shelf(Path(d), k) for k, d in old if d]
    try:
        known = {k for k, _ in TYPES}
        return [Shelf(Path(x["pasta"]), x["tipo"]) for x in json.loads(raw) if x["pasta"] and x["tipo"] in known]
    except (ValueError, TypeError, KeyError):
        return []


def save_libraries(settings: QSettings, shelves: list[Shelf]) -> None:
    settings.setValue("pastas/bibliotecas", json.dumps([{"pasta": str(s.folder), "tipo": s.kind} for s in shelves],
                                                       ensure_ascii=False))
    settings.remove("pastas/series")
    settings.remove("pastas/filmes")


def start_dir(settings: QSettings) -> str:
    """Pasta em que as janelas de abrir começam: a fixa, se existir agora; senão a última usada."""
    fixed = str(settings.value("pastas/abrir", "") or "").strip()
    if fixed and Path(fixed).is_dir():
        return fixed
    return str(settings.value("last_dir", "") or Path.home())


# ------------------------------------------------------------------ opções de saída (a aba e os padrões usam as mesmas)

OUTPUT_CHOICES = {
    "container": ((tr("MKV (aceita tudo)"), "mkv"), ("MP4", "mp4")),
    "compress": ((tr("Não (rápido, sem perda)"), None), (tr("AV1 alta qualidade"), "high"),
                 (tr("AV1 equilibrado"), "balanced"), (tr("AV1 compacto"), "compact"),
                 (tr("AV1 mais rápido (1/3 menos tempo, arquivo um pouco maior)"), "fast")),
    "out_mode": ((tr("Na mesma pasta do vídeo"), "same"), (tr("Numa pasta nova junto do vídeo"), "subfolder"),
                 (tr("Em outra pasta…"), "custom"), (tr("Pastas %DO%, junto do vídeo"), "library_here"),
                 (tr("Na biblioteca %DO%"), "library")),
    "name_mode": ((tr("Igual ao original"), "{name}"), (tr("Padrão %DO% (Série S01E01 · Filme (Ano))"), "{jellyfin}"),
                  (tr("Personalizado…"), None)),
    "title_mode": ((tr("Manter o que está no arquivo"), "keep"), (tr("Usar o nome do arquivo novo"), "name"), (tr("Apagar"), "clear")),
}


def output_choices(key: str) -> tuple:
    """As opções com o nome do programa de mídia em uso ("Na biblioteca do Jellyfin")."""
    p = library.program()
    return tuple((text.replace("%DO%", p.of).replace(tr("biblioteca de biblioteca"), tr("biblioteca")), data)
                 for text, data in OUTPUT_CHOICES[key])


# na aba a coluna é estreita: o nome curto na opção e o completo na dica
SHORT_CHOICES = {"compress": {None: tr("Não (sem perda)"), "balanced": tr("AV1 equilibrado"), "fast": tr("AV1 mais rápido")},
                 "out_mode": {"same": tr("Na mesma pasta"), "subfolder": tr("Numa pasta nova"), "library_here": tr("Pastas %DO%"), "library": tr("Biblioteca %DO%")},
                 "name_mode": {"{jellyfin}": tr("Padrão %DO%")},
                 "title_mode": {"keep": tr("Manter o atual"), "name": tr("Usar o nome novo")}}


def short_choices(key: str) -> tuple:
    """(nome curto, valor, nome completo) das opções, para as caixas da aba."""
    of, short = library.program().of, SHORT_CHOICES.get(key, {})
    return tuple((short[data].replace("%DO%", of).replace(tr("Biblioteca de biblioteca"), tr("Biblioteca")) if data in short else text, data, text) for text, data in output_choices(key))


def output_key(settings: QSettings, key: str) -> str:
    """De onde a aba nova lê a opção: dos padrões fixos ou da última usada."""
    fixed = settings.value("padrao/usar", False, type=bool)
    return f"padrao/{key}" if fixed and settings.contains(f"padrao/{key}") else f"saida/{key}"


# ------------------------------------------------------------------ atalhos: (nome, grupo, o que faz, tecla de fábrica)

SHORTCUTS = (
    ("abrir_pasta", tr("Arquivos"), tr("Abrir pasta"), "Ctrl+O"),
    ("varias_pastas", tr("Arquivos"), tr("Abrir várias pastas"), "Ctrl+Shift+O"),
    ("adicionar_arquivos", tr("Arquivos"), tr("Adicionar arquivos"), "Ctrl+I"),
    ("chegaram", tr("Arquivos"), tr("Abrir os vídeos que chegaram"), ""),
    ("historico", tr("Arquivos"), tr("Histórico e desfazer"), "Ctrl+H"),
    ("conferir", tr("Arquivos"), tr("Verificar a biblioteca"), "Ctrl+Shift+B"),
    ("verificar_pasta", tr("Arquivos"), tr("Verificar uma pasta"), ""),
    ("verificar_arquivos", tr("Arquivos"), tr("Verificar arquivos"), ""),
    ("limpar", tr("Arquivos"), tr("Limpar a lista"), ""),
    ("marcar_arquivos", tr("Arquivos"), tr("Marcar ou desmarcar todos os arquivos"), "Ctrl+M"),
    ("nova_aba", tr("Abas e janela"), tr("Nova aba"), "Ctrl+T"),
    ("fechar_aba", tr("Abas e janela"), tr("Fechar a aba"), "Ctrl+W"),
    ("fechar_todas", tr("Abas e janela"), tr("Fechar todas as abas"), "Ctrl+Shift+W"),
    ("proxima_aba", tr("Abas e janela"), tr("Próxima aba"), "Ctrl+Tab"),
    ("aba_anterior", tr("Abas e janela"), tr("Aba anterior"), "Ctrl+Shift+Tab"),
    ("informacoes", tr("Abas e janela"), tr("Mostrar ou ocultar as informações"), "F9"),
    ("configuracoes", tr("Abas e janela"), tr("Configurações"), "Ctrl+,"),
    ("ajuda", tr("Abas e janela"), tr("Documentação"), "F1"),
    ("relatar", tr("Abas e janela"), tr("Relatar um erro"), ""),
    ("buscar_legendas", tr("Legendas"), tr("Buscar legendas na internet"), "Ctrl+F"),
    ("adicionar_legenda", tr("Legendas"), tr("Adicionar legenda ao vídeo"), "Ctrl+L"),
    ("faixas_de_outro", tr("Faixas"), tr("Adicionar outro vídeo ou áudio"), "Ctrl+Shift+E"),
    ("sincronizar", tr("Legendas"), tr("Sincronizar as legendas"), "Ctrl+Shift+S"),
    ("traduzir", tr("Legendas"), tr("Traduzir para português (Brasil)"), "Ctrl+Shift+T"),
    ("transcrever", tr("Legendas"), tr("Gerar legenda em português pelo áudio"), "Ctrl+Shift+G"),
    ("marcar_legendas", tr("Faixas"), tr("Marcar ou desmarcar todas as legendas"), "Ctrl+Shift+L"),
    ("marcar_audios", tr("Faixas"), tr("Marcar ou desmarcar todos os áudios"), "Ctrl+Shift+A"),
    ("manter_idiomas", tr("Faixas"), tr("Manter só alguns idiomas"), "Ctrl+K"),
    ("subir_faixa", tr("Faixas"), tr("Subir a faixa"), "Alt+Up"),
    ("descer_faixa", tr("Faixas"), tr("Descer a faixa"), "Alt+Down"),
    ("aplicar_todos", tr("Faixas"), tr("Aplicar a todos os vídeos"), "Ctrl+Shift+D"),
    ("processar", tr("Processar"), tr("Processar vídeos marcados"), "Ctrl+Return"),
    ("parar", tr("Processar"), tr("Parar o que está em andamento"), "Ctrl+Shift+X"),
    ("testar", tr("Processar"), tr("Testar um trecho"), "Ctrl+P"),
    ("pasta_gerado", tr("Processar"), tr("Abrir pasta do arquivo gerado"), "Ctrl+G"),
)


def shortcut(settings: QSettings, name: str) -> str:
    """Tecla escolhida; "" = sem atalho."""
    default = next(x[3] for x in SHORTCUTS if x[0] == name)
    key = f"atalhos/{name}"
    return str(settings.value(key) or "") if settings.contains(key) else default


# ------------------------------------------------------------------ contas e modelos

SESSION = {"password": ""}     # senha do OpenSubtitles só na memória (se não pediu para lembrar)
CONSUMERS_URL = "https://www.opensubtitles.com/consumers"


def online_config(settings: QSettings) -> dict:
    cfg = {"api_key": str(settings.value("opensubtitles/chave", "") or "").strip(),
           "user": str(settings.value("opensubtitles/usuario", "") or "").strip(),
           "password": SESSION["password"] or str(settings.value("opensubtitles/senha", "") or ""),
           "languages": subtitle_languages(settings),
           "subdl": str(settings.value("subdl/chave", "") or "").strip()}
    logbook.hide_secret(cfg["api_key"], cfg["user"], cfg["password"], cfg["subdl"])
    return cfg


def tmdb_key(settings: QSettings) -> str:
    key = str(settings.value("tmdb/chave", "") or "").strip()
    logbook.hide_secret(key)
    return key


def tmdb_client(settings: QSettings):
    from .tmdb import TMDB
    key = tmdb_key(settings)
    if not key:
        return None
    return TMDB(key, language=metadata_language(settings), cache_dir=cache_dir() / "tmdb")


def quota_text(settings: QSettings) -> str:
    """Última cota do OpenSubtitles que a API informou (login ou download)."""
    left = settings.value("opensubtitles/restantes")
    if left in (None, ""):
        return ""
    allowed = settings.value("opensubtitles/permitidos")
    when = str(settings.value("opensubtitles/cota_quando", "") or "")
    reset = str(settings.value("opensubtitles/renova", "") or "")
    # o limite pode ser de uma conferência antiga (a conta mudou de plano): mais restantes que o limite = limite velho
    fresh = allowed not in (None, "") and int(allowed) >= int(left)
    used = tr("{0} de {1} usados, ", int(allowed) - int(left), allowed) if fresh else ""
    text = tr("Downloads hoje: {0}restam {1}", used, left)
    if reset:
        text += tr(" (renova {0})", reset)
    return text + (tr(" · conferido {0}", when) if when else "")


def remember_quota(settings: QSettings, client) -> None:
    from datetime import datetime
    if client is None or client.remaining is None:
        return
    settings.setValue("opensubtitles/restantes", int(client.remaining))
    if getattr(client, "allowed", None) is not None:
        settings.setValue("opensubtitles/permitidos", int(client.allowed))
    elif int(client.remaining) > int(settings.value("opensubtitles/permitidos", 0) or 0):
        settings.remove("opensubtitles/permitidos")         # limite guardado ficou velho
    if getattr(client, "reset_time", ""):
        settings.setValue("opensubtitles/renova", client.reset_time)
    settings.setValue("opensubtitles/cota_quando", stamp())


def translate_config(settings: QSettings) -> dict:
    return {"model": str(settings.value("traducao/modelo", "translategemma:4b") or "translategemma:4b"),
            "reviewer": str(settings.value("traducao/revisao", "") or "")}
