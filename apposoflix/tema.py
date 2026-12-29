"""Cores do app tiradas do tema do sistema, legíveis e acompanhando a troca de tema com o app aberto.

De onde vêm as cores com sentido (verde de "ok", vermelho de erro, laranja de aviso, link):
1. o kdeglobals da pessoa (rodando fora do Flatpak);
2. o portal de configurações (org.freedesktop.portal.Settings), que entrega as mesmas cores ao Flatpak;
3. as do Breeze claro ou escuro, conforme o fundo da janela.
Uma fonte só vale se o fundo das listas dela for o mesmo da paleta que o Qt está usando (senão é de outro tema).

Toda cor de texto passa por readable(): contraste de pelo menos 4,5 com o fundo (o mínimo do WCAG para texto).
Botão pintado (Processar, Reprocessar, apagar) usa fill(): fundo escurecido até o texto branco ficar legível.

Folhas de estilo e textos com cor: use style(widget, função) e follow_html(label). Quando a paleta muda (troca de
tema, claro/escuro do Plasma), o app refaz as cores e reaplica tudo; quem desenha cor por conta própria liga em
changed().changed.
"""
from __future__ import annotations

import configparser
import os
import re
import subprocess
import weakref
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from .i18n import tr

TEXT = 4.5                       # contraste mínimo para texto (WCAG AA)
ROLES = ("positive", "negative", "neutral", "link")
_KEYS = {"positive": "ForegroundPositive", "negative": "ForegroundNegative",
         "neutral": "ForegroundNeutral", "link": "ForegroundLink"}

# Breeze (esquemas oficiais do KDE), grupo View
BREEZE_LIGHT = {"positive": "#27ae60", "negative": "#da4453", "neutral": "#f67400", "link": "#2980b9"}
BREEZE_DARK = {"positive": "#27ae60", "negative": "#da4453", "neutral": "#f67400", "link": "#1d99f3"}


# ------------------------------------------------------------------ contas de cor

def luminance(c: QColor) -> float:
    def ch(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.redF()) + 0.7152 * ch(c.greenF()) + 0.0722 * ch(c.blueF())


def contrast(a: QColor, b: QColor) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def is_dark(c: QColor) -> bool:
    return luminance(c) < 0.18


def _shift(c: QColor, lighter: bool, step: float = 0.02) -> QColor:
    h, s, l, a = c.getHslF()
    return QColor.fromHslF(max(h, 0.0), s, min(1.0, l + step) if lighter else max(0.0, l - step), a)


def readable(c: QColor, background: QColor, target: float = TEXT) -> QColor:
    """A mesma cor, mais clara (fundo escuro) ou mais escura (fundo claro), até ter o contraste pedido."""
    out, lighter = QColor(c), is_dark(background)
    for _ in range(50):
        if contrast(out, background) >= target:
            break
        out = _shift(out, lighter)
    return out


def fill(c: QColor, text: QColor = QColor("white"), target: float = TEXT) -> QColor:
    """Fundo de botão pintado: escurece (texto claro) ou clareia (texto escuro) até o texto ficar legível."""
    out, lighter = QColor(c), is_dark(text)
    for _ in range(50):
        if contrast(out, text) >= target:
            break
        out = _shift(out, lighter)
    return out


def _rgb(text: str) -> QColor | None:
    parts = [p.strip() for p in str(text).split(",")]
    if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
        return QColor(*(int(p) for p in parts[:3]))
    return None


def _near(a: QColor | None, b: QColor, tolerance: int = 6) -> bool:
    return a is not None and max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) <= tolerance


# ------------------------------------------------------------------ fontes das cores

def scheme_file(path: str | os.PathLike) -> dict[str, QColor]:
    """Cores de um esquema do KDE (kdeglobals ou .colors): {papel: cor, "base": fundo das listas}."""
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    try:
        cfg.read(path, encoding="utf-8")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return {}
    if not cfg.has_section("Colors:View"):
        return {}
    view = cfg["Colors:View"]
    out = {role: _rgb(view.get(key, "")) for role, key in _KEYS.items()}
    out["base"] = _rgb(view.get("BackgroundNormal", ""))
    return {k: v for k, v in out.items() if v is not None}


def mix(a: QColor, b: QColor, amount: float) -> QColor:
    return QColor.fromRgbF(*(x + (y - x) * amount for x, y in zip(a.getRgbF()[:3], b.getRgbF()[:3])))


def palette_from_scheme(path: str | os.PathLike) -> QPalette | None:
    """QPalette de um esquema de cores do KDE (.colors), do jeito do KColorScheme (sem depender do KDE).
    É assim que o app força claro/escuro: o QStyleHints.setColorScheme é ignorado no KDE."""
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    try:
        cfg.read(path, encoding="utf-8")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return None

    def get(group: str, key: str, fallback: QColor | None = None) -> QColor | None:
        sec = cfg[f"Colors:{group}"] if cfg.has_section(f"Colors:{group}") else {}
        c = _rgb(sec.get(key, "")) if sec else None
        return c if c is not None else fallback

    view_bg, view_fg = get("View", "BackgroundNormal"), get("View", "ForegroundNormal")
    if view_bg is None or view_fg is None:
        return None
    window_bg = get("Window", "BackgroundNormal", view_bg)
    window_fg = get("Window", "ForegroundNormal", view_fg)
    button_bg = get("Button", "BackgroundNormal", window_bg)
    button_fg = get("Button", "ForegroundNormal", window_fg)
    sel_bg = get("Selection", "BackgroundNormal", QColor("#3daee9"))
    sel_fg = get("Selection", "ForegroundNormal", QColor("white"))
    roles = {
        QPalette.Window: window_bg, QPalette.WindowText: window_fg,
        QPalette.Base: view_bg, QPalette.AlternateBase: get("View", "BackgroundAlternate", view_bg), QPalette.Text: view_fg,
        QPalette.Button: button_bg, QPalette.ButtonText: button_fg, QPalette.BrightText: get("View", "ForegroundNegative", view_fg),
        QPalette.Highlight: sel_bg, QPalette.HighlightedText: sel_fg,
        QPalette.ToolTipBase: get("Tooltip", "BackgroundNormal", window_bg), QPalette.ToolTipText: get("Tooltip", "ForegroundNormal", window_fg),
        QPalette.Link: get("View", "ForegroundLink", sel_bg), QPalette.LinkVisited: get("View", "ForegroundVisited", sel_bg),
        QPalette.PlaceholderText: get("View", "ForegroundInactive", mix(view_fg, view_bg, 0.4)),
        QPalette.Light: button_bg.lighter(150), QPalette.Midlight: button_bg.lighter(125),
        QPalette.Mid: mix(button_bg, button_fg, 0.3), QPalette.Dark: button_bg.darker(170), QPalette.Shadow: QColor(0, 0, 0),
        QPalette.Accent: _rgb(cfg["General"].get("AccentColor", "")) if cfg.has_section("General") and
        _rgb(cfg["General"].get("AccentColor", "")) else sel_bg,
    }
    pal = QPalette()
    for role, c in roles.items():
        for group in (QPalette.Active, QPalette.Inactive):
            pal.setColor(group, role, c)
        dim = {QPalette.WindowText: window_bg, QPalette.Text: view_bg, QPalette.ButtonText: button_bg,
               QPalette.HighlightedText: sel_bg}.get(role)
        pal.setColor(QPalette.Disabled, role, mix(c, dim, 0.55) if dim is not None else c)
    pal.setColor(QPalette.Disabled, QPalette.Highlight, mix(sel_bg, window_bg, 0.5))
    return pal


def _kdeglobals() -> dict[str, QColor]:
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(home) / "kdeglobals"
    return scheme_file(path) if path.is_file() else {}


_PORTAL_GROUP = re.compile(r"'org\.kde\.kdeglobals\.Colors:View':\s*\{(.*?)\}", re.S)
_PORTAL_ITEM = re.compile(r"'(\w+)':\s*<'(\d+,\d+,\d+)'>")
_PORTAL_ACCENT = re.compile(r"'accent-color':\s*<\(([-\d.e]+),\s*([-\d.e]+),\s*([-\d.e]+)\)>")


def parse_portal(out: str) -> dict[str, QColor]:
    """Resposta do gdbus a Settings.ReadAll → {papel: cor, "base": …, "accent": …}."""
    found: dict[str, QColor] = {}
    m = _PORTAL_GROUP.search(out)
    if m:
        items = dict(_PORTAL_ITEM.findall(m.group(1)))
        for role, key in (*_KEYS.items(), ("base", "BackgroundNormal")):
            c = _rgb(items.get(key, ""))
            if c is not None:
                found[role] = c
    a = _PORTAL_ACCENT.search(out)
    if a:
        rgb = [float(x) for x in a.groups()]
        if all(0.0 <= x <= 1.0 for x in rgb):          # fora disso = a pessoa não escolheu cor de destaque
            found["accent"] = QColor.fromRgbF(*rgb)
    return found


def _portal() -> dict[str, QColor]:
    cmd = ["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
           "--object-path", "/org/freedesktop/portal/desktop",
           "--method", "org.freedesktop.portal.Settings.ReadAll",
           "['org.kde.kdeglobals.Colors:View', 'org.freedesktop.appearance']"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return parse_portal(out)


SOURCES: list[Callable[[], dict[str, QColor]]] = [_kdeglobals, _portal]
FORCED: dict[str, QColor] = {}     # esquema escolhido no app (Aparência), quando não segue o sistema


# ------------------------------------------------------------------ a paleta do app

class Theme:
    def __init__(self, palette: QPalette):
        self.palette = palette
        base, window = palette.color(QPalette.Base), palette.color(QPalette.Window)
        self.dark = is_dark(window)
        self.source = "breeze"
        raw = {k: QColor(v) for k, v in (BREEZE_DARK if self.dark else BREEZE_LIGHT).items()}
        accent = None
        for name, get in (("app", lambda: FORCED), *((f.__name__.strip("_"), f) for f in SOURCES)):
            got = get()
            if got and _near(got.get("base"), base):
                raw.update({k: got[k] for k in ROLES if k in got})
                accent = got.get("accent")
                self.source = name
                break
        self.raw = raw
        self.accent = QColor(accent) if accent is not None else palette.color(QPalette.Highlight)
        self.muted = palette.color(QPalette.PlaceholderText)
        # texto sobre o fundo das listas e da janela: legível nos dois
        self.text = {k: readable(readable(c, base), window) for k, c in raw.items()}
        self.text["muted"] = readable(readable(self.muted, base), window, 3.0)   # texto secundário: 3,0 basta

    def color(self, role: str) -> QColor:
        return QColor(self.text[role])

    def css(self, role: str) -> str:
        return self.text[role].name()


_theme: Theme | None = None


def current() -> Theme:
    global _theme
    app = QGuiApplication.instance()
    pal = app.palette() if app is not None else QPalette()
    if _theme is None or _theme.palette != pal:
        _theme = Theme(pal)
    return _theme


def color(role: str) -> QColor:
    """Cor de texto do papel ("positive", "negative", "neutral", "link", "muted"), legível no tema atual."""
    return current().color(role)


def css(role: str) -> str:
    return current().css(role)


def button_colors(role: str) -> tuple[QColor, QColor, QColor, QColor]:
    """(fundo, texto, com o mouse em cima, apertado) de um botão pintado."""
    t = current()
    raw = t.accent if role == "accent" else t.raw[role]
    text = t.palette.color(QPalette.HighlightedText)
    if t.source == "app" and is_dark(text) and contrast(text, raw) >= TEXT:
        base = raw                                          # tema de tons pastel (Dracula…): a cor do tema, com texto escuro
        return base, text, base.lighter(108), base.lighter(116)
    base = fill(raw)
    return base, QColor("white"), base.darker(112), base.darker(128)     # já está no limite do contraste: só escurece


def tinted(icon_name: str, color: QColor):
    """Ícone do tema pintado de uma cor só (o ícone segue o fundo da janela, não o do botão pintado)."""
    from PySide6.QtGui import QIcon, QPainter
    source, out = QIcon.fromTheme(icon_name), QIcon()
    off = current().palette.color(QPalette.Disabled, QPalette.ButtonText)
    for size in (16, 22, 32, 44):
        for mode, paint in ((QIcon.Normal, color), (QIcon.Disabled, off)):
            pix = source.pixmap(size, size)
            if pix.isNull():
                return source
            p = QPainter(pix)
            p.setCompositionMode(QPainter.CompositionMode_SourceIn)
            p.fillRect(pix.rect(), paint)
            p.end()
            out.addPixmap(pix, mode)
    return out


def button(role: str) -> str:
    """Folha de estilo de botão pintado. role: "accent" (ação principal), "positive" ou "negative" (apagar/sair)."""
    t = current()
    base, text, hover, pressed = button_colors(role)
    focus = t.palette.color(QPalette.Highlight) if role != "accent" else t.palette.color(QPalette.WindowText)
    off = t.palette.color(QPalette.Disabled, QPalette.ButtonText).name()
    edge = mix(t.palette.color(QPalette.Window), t.palette.color(QPalette.WindowText), 0.18).name()    # desligado: discreto
    return (f"QPushButton {{ background: {base.name()}; color: {text.name()}; border: 1px solid {pressed.name()};"
            f" border-radius: 4px; padding: 6px 14px; }}"
            f" QPushButton:hover {{ background: {hover.name()}; }}"
            f" QPushButton:pressed {{ background: {pressed.name()}; }}"
            f" QPushButton:focus {{ border: 2px solid {focus.name()}; }}"
            f" QPushButton:disabled {{ background: transparent; color: {off}; border: 1px solid {edge}; }}")


def tool_button(role: str) -> str:
    """O mesmo, para um botão da barra de ferramentas."""
    return button(role).replace("QPushButton", "QToolButton").replace("padding: 6px 14px", "padding: 4px 10px; font-weight: bold")


# ------------------------------------------------------------------ troca de tema com o app aberto

class _Watcher(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.styled: list[tuple[weakref.ref, Callable[[], str]]] = []
        self.htmls: list[weakref.ref] = []
        self.linked: list[weakref.ref] = []
        self.busy = False
        self.colors = self._snapshot()

    @staticmethod
    def _snapshot() -> dict[str, str]:
        t = current()
        return {**{k: v.name() for k, v in t.text.items()}}

    def refresh(self, *_):
        """Refaz as cores e reaplica tudo o que foi registrado (folhas com palette(...) também precisam)."""
        if self.busy:
            return
        self.busy = True
        try:
            global _theme
            _theme = None
            old, self.colors = self.colors, self._snapshot()
            self.styled = [(ref, make) for ref, make in self.styled if _alive(ref())]
            for ref, make in self.styled:
                ref().setStyleSheet(make())
            self.linked = [ref for ref in self.linked if _alive(ref())]
            for ref in self.linked:
                _set_link(ref())
            self.htmls = [ref for ref in self.htmls if _alive(ref())]
            swap = {o: self.colors[k] for k, o in old.items() if k in self.colors and o != self.colors[k]}
            if swap:
                pattern = re.compile("|".join(re.escape(o) for o in swap), re.I)
                for ref in self.htmls:
                    label = ref()
                    text = label.text()
                    new = pattern.sub(lambda m: swap[m.group(0).lower()], text)
                    if new != text:
                        label.setText(new)
            self.changed.emit()
        finally:
            self.busy = False


def _alive(w) -> bool:
    if w is None:
        return False
    try:
        from shiboken6 import isValid
        return isValid(w)
    except ImportError:          # pragma: no cover
        return True


_watcher: _Watcher | None = None


def changed() -> _Watcher:
    """O vigia da troca de tema (criado na 1ª chamada; escuta a aplicação)."""
    global _watcher
    if _watcher is None:
        _watcher = _Watcher()
        app = QGuiApplication.instance()
        if app is not None:
            app.paletteChanged.connect(_watcher.refresh)
    return _watcher


def links(widget):
    """Links deste rótulo/navegador na cor de link do tema, legível (o Darkly usa #0064ff: contraste 2,8 no escuro).
    Só no widget: uma paleta posta no app inteiro faz o Qt parar de trocar a barra e as abas junto com o tema."""
    w = changed()
    if not any(ref() is widget for ref in w.linked):
        w.linked.append(weakref.ref(widget))
    _set_link(widget)


def _set_link(widget):
    pal = widget.palette()
    want = color("link")
    if pal.color(QPalette.Link) != want:
        pal.setColor(QPalette.Link, want)
        pal.setColor(QPalette.LinkVisited, want)
        widget.setPalette(pal)


def style(widget, make: Callable[[], str] | str):
    """setStyleSheet que acompanha a troca de tema. make: função que monta a folha (ou a folha pronta)."""
    build = make if callable(make) else (lambda text=make: text)
    w = changed()
    w.styled = [(ref, m) for ref, m in w.styled if ref() is not widget]
    w.styled.append((weakref.ref(widget), build))
    widget.setStyleSheet(build())


def follow_html(label):
    """Rótulo com <span style='color:…'> de cores daqui: na troca de tema, troca as cores no texto."""
    w = changed()
    if not any(ref() is label for ref in w.htmls):
        w.htmls.append(weakref.ref(label))


def span(role: str, text: str) -> str:
    return f"<span style='color:{css(role)}'>{text}</span>"


# ------------------------------------------------------------------ Aparência: seguir o sistema, claro, escuro, pelo horário

APPEARANCES = (("sistema", tr("Igual ao sistema (recomendado)")), ("claro", tr("Claro")), ("escuro", tr("Escuro")),
               ("horario", tr("Claro de dia, escuro à noite")))
LIGHT_SCHEME, DARK_SCHEME = "BreezeLight", "BreezeDark"
_forced_name = ""


# esquemas do app (apposoflix/esquemas; os outros vêm de tools/gerar_esquemas.py): cada um tem versão clara e escura
SCHEMES = (("", tr("Do sistema"), tr("As cores do KDE")),
           ("apposoflix", "ApposoFlix", tr("As cores do ícone: creme, café e âmbar")),
           ("dracula", "Dracula", tr("Roxo e rosa sobre cinza-azulado; a versão clara é a Alucard")),
           ("catppuccin", "Catppuccin", tr("Tons pastel: Latte (claro) e Mocha (escuro)")),
           ("nord", "Nord", tr("Azuis frios do Ártico")),
           ("gruvbox", "Gruvbox", tr("Retrô, quente, com laranja")),
           ("solarized", "Solarized", tr("Creme de dia, azul-petróleo à noite")),
           ("tokyonight", "Tokyo Night", tr("Azul da noite de Tóquio; Day na versão clara")),
           ("rosepine", "Rosé Pine", tr("Rosa suave; Dawn na versão clara")),
           ("one", "One (Atom)", tr("O do editor Atom: neutro, com azul")),
           ("everforest", "Everforest", tr("Verdes de floresta, confortável")),
           ("kanagawa", "Kanagawa", tr("Tinta e papel japonês: Wave (escuro) e Lotus (claro)")),
           ("altocontraste", tr("Alto contraste"), tr("Preto e branco puros, para ler com mais facilidade")),
           ("negativo", tr("Negativo"), tr("As cores do Breeze invertidas, como um negativo de foto")))
OWN = {key: (f"{base}Claro", f"{base}Escuro") for key, base in (
    ("apposoflix", "ApposoFlix"), ("dracula", "Dracula"), ("catppuccin", "Catppuccin"), ("nord", "Nord"),
    ("gruvbox", "Gruvbox"), ("solarized", "Solarized"), ("tokyonight", "TokyoNight"), ("rosepine", "RosePine"),
    ("one", "One"), ("everforest", "Everforest"), ("kanagawa", "Kanagawa"), ("altocontraste", "AltoContraste"),
    ("negativo", "Negativo"))}


def scheme_pair(key: str) -> tuple[str | None, str | None]:
    """Arquivos (claro, escuro) de um esquema da lista; "" = os do sistema."""
    if key in OWN:
        light, dark = OWN[key]
        return scheme_path(light), scheme_path(dark)
    return _system_scheme(False), _system_scheme(True)


def scheme_path(name: str) -> str | None:
    from PySide6.QtCore import QStandardPaths
    own = Path(__file__).with_name("esquemas") / f"{name}.colors"      # os do app vêm junto com o código
    if own.is_file():
        return str(own)
    found = QStandardPaths.locate(QStandardPaths.GenericDataLocation, f"color-schemes/{name}.colors")
    if found:
        return found
    for base in ("/usr/share", "/app/share", "/run/host/usr/share"):
        p = Path(base) / "color-schemes" / f"{name}.colors"
        if p.is_file():
            return str(p)
    return None


def system_dark() -> bool:
    """O tema do SISTEMA é escuro? (mesmo com o app forçando outro: lê o kdeglobals/portal, não a paleta do app)"""
    for get in SOURCES:
        base = get().get("base")
        if base is not None:
            return is_dark(base)
    if _forced_name:
        return False
    app = QGuiApplication.instance()
    return is_dark(app.palette().color(QPalette.Window)) if app is not None else False


def _minutes(text: str, default: int) -> int:
    try:
        h, m = str(text).split(":")[:2]
        return (int(h) % 24) * 60 + int(m) % 60
    except (ValueError, TypeError):
        return default


def wants_dark(mode: str, light_at: str = "06:00", dark_at: str = "18:00", now=None) -> bool | None:
    """True/False = o app pede escuro/claro; None = segue o sistema."""
    if mode == "claro":
        return False
    if mode == "escuro":
        return True
    if mode == "horario":
        from datetime import datetime
        t = now or datetime.now()
        cur, light, dark = t.hour * 60 + t.minute, _minutes(light_at, 360), _minutes(dark_at, 1080)
        if light == dark:
            return False
        day = light <= cur < dark if light < dark else not (dark <= cur < light)
        return not day
    return None


def forced() -> str:
    """Esquema que o app está forçando ("" = segue o sistema; "kdeglobals" = o do sistema com a cor de destaque do app)."""
    return _forced_name


ACCENTS = (("#3daee9", tr("Azul")), ("#1abc9c", tr("Verde-água")), ("#27ae60", tr("Verde")), ("#f1c40f", tr("Amarelo")),
           ("#f67400", tr("Laranja")), ("#da4453", tr("Vermelho")), ("#e93a9a", tr("Rosa")), ("#9b59b6", tr("Roxo")), ("#7f8c8d", tr("Grafite")))
_forced_key: tuple = ()


def _system_scheme(dark: bool) -> str | None:
    """Arquivo com as cores do sistema: o kdeglobals da pessoa (se for do tema atual) ou o Breeze do mesmo modo."""
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(home) / "kdeglobals"
    got = scheme_file(path) if path.is_file() else {}
    if got.get("base") is not None and is_dark(got["base"]) == dark:
        return str(path)
    return scheme_path(DARK_SCHEME if dark else LIGHT_SCHEME)


def apply_appearance(mode: str, light_at: str = "06:00", dark_at: str = "18:00", now=None, accent: str = "",
                     scheme: str = "") -> str:
    """Põe o app no claro/escuro pedido e com a cor de destaque escolhida. Só força um esquema quando precisa: escolhendo
    Escuro com o sistema já escuro (Darkly, Breeze escuro…), fica o do sistema. Devolve o esquema forçado ou ""."""
    want = wants_dark(mode, light_at, dark_at, now)
    dark = system_dark()
    accent_color = QColor(accent) if accent and QColor(accent).isValid() else None
    if scheme in OWN:                                   # esquema do app: sempre forçado, no modo pedido (ou no do sistema)
        light, darkname = OWN[scheme]
        path = scheme_path(darkname if (dark if want is None else want) else light)
    elif want is not None and want != dark:
        path = scheme_path(DARK_SCHEME if want else LIGHT_SCHEME)
    elif accent_color is not None:
        path = _system_scheme(dark)
    else:
        path = None
    if not path or not _force(path, accent_color):
        _unforce()
        return ""
    return _forced_name


def with_accent(pal: QPalette, accent: QColor) -> QPalette:
    """A paleta com a cor de destaque no lugar da seleção; o texto selecionado fica branco ou preto, o que for legível."""
    text = QColor("white") if contrast(QColor("white"), accent) >= contrast(QColor("black"), accent) else QColor("black")
    for group in (QPalette.Active, QPalette.Inactive):
        pal.setColor(group, QPalette.Highlight, accent)
        pal.setColor(group, QPalette.Accent, accent)
        pal.setColor(group, QPalette.HighlightedText, text)
    pal.setColor(QPalette.Disabled, QPalette.Highlight, mix(accent, pal.color(QPalette.Window), 0.5))
    pal.setColor(QPalette.Disabled, QPalette.Accent, mix(accent, pal.color(QPalette.Window), 0.5))
    return pal


def _cache_folder() -> Path:
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation) or Path.home() / ".cache") / "aparencia"


def shared_copy(path: str) -> str | None:
    """Cópia do esquema no cache do app. A barra de título e a borda são do KWin, que abre este arquivo por conta própria:
    os de /app e /usr do Flatpak não existem fora dele, e a janela escura ficava com a borda branca. O cache tem o mesmo
    caminho dentro e fora do pacote."""
    try:
        data = Path(path).read_bytes()
        out = _cache_folder() / Path(path).with_suffix(".colors").name
        if not out.is_file() or out.read_bytes() != data:
            out.parent.mkdir(parents=True, exist_ok=True)
            new = out.with_suffix(".novo")
            new.write_bytes(data)
            new.replace(out)                               # troca de uma vez: o KWin nunca lê pela metade
    except OSError:
        return None
    return str(out)


def scheme_with_accent(path: str, accent: QColor) -> str | None:
    """Cópia do esquema com a cor de destaque na seleção e no foco. Os estilos do KDE (Breeze, Union, Darkly) leem a seleção
    do arquivo do esquema, não da paleta do Qt. Fica no cache do app; devolve o caminho da cópia."""
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    try:
        cfg.read(path, encoding="utf-8")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return None
    rgb = f"{accent.red()},{accent.green()},{accent.blue()}"
    text = QColor("white") if contrast(QColor("white"), accent) >= contrast(QColor("black"), accent) else QColor("black")
    if not cfg.has_section("Colors:Selection"):
        cfg.add_section("Colors:Selection")
    sel = cfg["Colors:Selection"]
    sel["BackgroundNormal"] = rgb
    sel["BackgroundAlternate"] = f"{mix(accent, text, 0.12).red()},{mix(accent, text, 0.12).green()},{mix(accent, text, 0.12).blue()}"
    for key in ("ForegroundNormal", "ForegroundActive", "ForegroundInactive"):
        sel[key] = f"{text.red()},{text.green()},{text.blue()}"
    for group in [g for g in cfg.sections() if g.startswith("Colors:")]:
        for key in ("DecorationFocus", "DecorationHover"):
            cfg[group][key] = rgb
    if not cfg.has_section("General"):
        cfg.add_section("General")
    cfg["General"]["AccentColor"] = rgb
    folder = _cache_folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{Path(path).stem}-{accent.name()[1:]}.colors"
        with open(out, "w", encoding="utf-8") as f:
            cfg.write(f, space_around_delimiters=False)
    except OSError:
        return None
    return str(out)


def _force(path: str, accent: QColor | None = None) -> bool:
    global _forced_name, _forced_key
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return False
    key = (path, stamp, accent.name() if accent is not None else "")
    if key == _forced_key:
        return True                                        # já está assim (a conferência de cada minuto não refaz nada)
    pal = palette_from_scheme(path)
    app = QGuiApplication.instance()
    if pal is None or app is None:
        return False
    if accent is not None:
        pal = with_accent(pal, accent)
    style_path = (scheme_with_accent(path, accent) if accent is not None else shared_copy(path)) or path
    FORCED.clear()
    FORCED.update(scheme_file(path))
    if accent is not None:
        FORCED["accent"] = QColor(accent)
    _forced_name, _forced_key = Path(path).stem, key
    app.setProperty("KDE_COLOR_SCHEME_PATH", style_path)  # lido pelos estilos do KDE (barra, abas, seleção) e pelo KWin (título e borda)
    app.setPalette(pal)
    return True


def _unforce():
    global _forced_name, _forced_key
    if not _forced_name:
        return
    _forced_name, _forced_key = "", ()
    FORCED.clear()
    app = QGuiApplication.instance()
    if app is not None:
        app.setProperty("KDE_COLOR_SCHEME_PATH", None)
        app.setPalette(QPalette())                       # paleta vazia = volta a do tema do sistema


class _SystemListener(QObject):
    """Avisos de troca de tema do KDE (fora do Flatpak) e do portal (dentro): com o app forçando cores, a paleta do Qt
    não muda sozinha, então o app confere de novo na hora em vez de esperar a conferência de cada minuto."""
    poke = Signal()

    def __init__(self):
        super().__init__()
        from PySide6.QtCore import QTimer
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)                    # o KDE grava o kdeglobals e avisa várias vezes seguidas
        self.timer.timeout.connect(self.poke)

    @Slot(int, int)
    def kde(self, kind, _arg):
        if kind == 0:                                  # 0 = PaletteChanged
            self.timer.start()

    @Slot(str, str, "QDBusVariant")
    def portal(self, namespace, _key, _value):
        if namespace.startswith("org.kde.kdeglobals") or namespace == "org.freedesktop.appearance":
            self.timer.start()


_listener: _SystemListener | None = None


def listen_system(callback) -> bool:
    """Chama callback quando o tema do sistema muda (D-Bus). False se não deu para ouvir (sem D-Bus)."""
    global _listener
    try:
        from PySide6.QtDBus import QDBusConnection
    except ImportError:          # pragma: no cover
        return False
    if _listener is None:
        _listener = _SystemListener()
        bus = QDBusConnection.sessionBus()
        a = bus.connect("", "/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange", _listener, "1kde(int,int)")
        b = bus.connect("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                        "org.freedesktop.portal.Settings", "SettingChanged", _listener, "1portal(QString,QString,QDBusVariant)")
        if not (a or b):
            return False
    _listener.poke.connect(callback)
    return True


# ------------------------------------------------------------------ estilo dos controles (formato de botões, caixas, abas)

STYLES = (("", tr("Igual ao sistema")), ("Union", tr("Union (o novo do KDE)")), ("Breeze", "Breeze"), ("Darkly", "Darkly"),
          ("Fusion", tr("Fusion (simples e leve)")))
_startup_style = ""


def available_styles() -> list[str]:
    from PySide6.QtWidgets import QStyleFactory
    have = {k.lower() for k in QStyleFactory.keys()}
    return [name for name, _ in STYLES if name and name.lower() in have]


def system_style() -> str:
    """Estilo escolhido no KDE (kdeglobals [KDE] widgetStyle); vazio se não der para saber."""
    home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    try:
        cfg.read(Path(home) / "kdeglobals", encoding="utf-8")
        return cfg.get("KDE", "widgetStyle", fallback="")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return ""


def apply_style(name: str) -> str:
    """Troca o estilo do app na hora ("" = o do sistema). Devolve o nome do estilo em uso."""
    from PySide6.QtWidgets import QApplication, QStyleFactory
    global _startup_style
    app = QApplication.instance()
    if app is None:
        return ""
    current_name = app.style().name()
    if not _startup_style:
        _startup_style = current_name              # o que o Qt escolheu sozinho ao abrir (o do sistema)
    have = {k.lower(): k for k in QStyleFactory.keys()}
    want = name or system_style() or _startup_style
    if want.lower() not in have:
        want = _startup_style if not name else current_name       # estilo que não existe aqui: fica como está
    if want.lower() != current_name.lower():
        style = QStyleFactory.create(have.get(want.lower(), want))
        if style is not None:
            app.setStyle(style)
            changed().refresh()                     # folhas de estilo e cores pintadas à mão, de novo
    return app.style().name()


try:
    from PySide6.QtWidgets import QStyledItemDelegate as _Delegate
except ImportError:          # pragma: no cover
    _Delegate = object


class CheckGap(_Delegate):
    """No estilo Union a caixa de marcar de um item encosta no texto: um espaço na frente, só na tela (o dado não muda)."""
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        from PySide6.QtWidgets import QStyleOptionViewItem
        if option.features & QStyleOptionViewItem.HasCheckIndicator and option.text:
            w = option.widget
            if w is not None and w.style().name().lower() == "union":
                if option.features & QStyleOptionViewItem.HasDecoration:       # o ✔ verde também encostava na caixa
                    option.decorationSize = option.decorationSize + QSize(8, 0)
                    option.decorationAlignment = Qt.AlignRight | Qt.AlignVCenter
                else:
                    option.text = "\u2002" + option.text
