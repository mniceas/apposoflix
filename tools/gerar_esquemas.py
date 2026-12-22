#!/usr/bin/env python3
"""Gera apposoflix/esquemas/*.colors (formato do KDE) a partir das paletas dos temas abaixo.

    python3 tools/gerar_esquemas.py

As cores são as publicadas por cada projeto (créditos em TEMAS). Só muda o que ficaria ilegível: texto com contraste menor
que 4,5 com algum dos fundos é clareado/escurecido, na mesma cor, até chegar lá. Os do ApposoFlix não são gerados aqui.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PySide6.QtGui import QColor  # noqa: E402

from apposoflix.tema import contrast, is_dark, mix, readable  # noqa: E402

OUT = ROOT / "apposoflix" / "esquemas"
# header (barra e abas), window (janela), view (listas), alt (linha alternada), button, text, muted, accent (destaque), link, visited,
# positive, negative, neutral
KEYS = ("header", "window", "view", "alt", "button", "text", "muted", "accent", "link", "visited", "positive", "negative", "neutral")


def cores(texto: str) -> dict[str, QColor]:
    return dict(zip(KEYS, (QColor("#" + c) for c in texto.split()), strict=True))


# arquivo: (nome, crédito, claro, escuro)
TEMAS = {
    "Dracula": ("Dracula", "Dracula e Alucard, draculatheme.com (MIT)",
                "dedccf eeeadb fffbeb f6f2e2 eeeadb 1f1f1f 6c664b 644ac9 036a96 a3144d 14710a cb3a2a a34d14",
                "191a21 21222c 282a36 2f313f 343746 f8f8f2 6272a4 bd93f9 8be9fd ff79c6 50fa7b ff5555 ffb86c"),
    "Catppuccin": ("Catppuccin", "Catppuccin Latte e Mocha, catppuccin.com (MIT)",
                   "dce0e8 e6e9ef eff1f5 e6e9ef ccd0da 4c4f69 6c6f85 8839ef 1e66f5 7287fd 40a02b d20f39 fe640b",
                   "11111b 181825 1e1e2e 232334 313244 cdd6f4 a6adc8 cba6f7 89b4fa b4befe a6e3a1 f38ba8 fab387"),
    "Nord": ("Nord", "Nord, nordtheme.com (MIT)",
             "d8dee9 e5e9f0 eceff4 e5e9f0 d8dee9 2e3440 4c566a 5e81ac 5e81ac b48ead a3be8c bf616a d08770",
             "242933 2e3440 3b4252 434c5e 434c5e eceff4 d8dee9 88c0d0 81a1c1 b48ead a3be8c bf616a d08770"),
    "Gruvbox": ("Gruvbox", "gruvbox, github.com/morhetz/gruvbox (MIT)",
                "ebdbb2 f2e5bc fbf1c7 f2e5bc ebdbb2 3c3836 7c6f64 af3a03 076678 8f3f71 79740e 9d0006 b57614",
                "1d2021 282828 32302f 3c3836 3c3836 ebdbb2 a89984 fe8019 83a598 d3869b b8bb26 fb4934 fabd2f"),
    "Solarized": ("Solarized", "Solarized, ethanschoonover.com/solarized (MIT)",
                  "eee8d5 eee8d5 fdf6e3 f6efdc eee8d5 073642 657b83 268bd2 268bd2 6c71c4 859900 dc322f cb4b16",
                  "00212b 002b36 073642 0b3d4a 0b4452 eee8d5 93a1a1 268bd2 268bd2 6c71c4 859900 dc322f cb4b16"),
    "TokyoNight": ("Tokyo Night", "Tokyo Night, github.com/folke/tokyonight.nvim (Apache-2.0)",
                   "c4c8da d0d5e3 e1e2e7 d9dce5 c4c8da 3760bf 6172b0 2e7de9 2e7de9 9854f1 587539 f52a65 b15c00",
                   "121218 16161e 1a1b26 20222f 292e42 c0caf5 a9b1d6 7aa2f7 7aa2f7 bb9af7 9ece6a f7768e ff9e64"),
    "RosePine": ("Rosé Pine", "Rosé Pine e Dawn, rosepinetheme.com (MIT)",
                 "f2e9e1 faf4ed fffaf3 faf4ed f2e9e1 464261 797593 b4637a 286983 907aa9 56949f b4637a ea9d34",
                 "16141f 191724 1f1d2e 26233a 26233a e0def4 908caa ebbcba 9ccfd8 c4a7e7 95b1ac eb6f92 f6c177"),
    "One": ("One (Atom)", "One Light e One Dark, github.com/atom (MIT)",
            "e5e5e6 f0f0f1 fafafa f4f4f5 e5e5e6 383a42 696c77 4078f2 4078f2 a626a4 50a14f e45649 986801",
            "21252b 21252b 282c34 2c313a 353b45 abb2bf 828997 61afef 61afef c678dd 98c379 e06c75 d19a66"),
    "Everforest": ("Everforest", "Everforest, github.com/sainnhe/everforest (MIT)",
                   "efebd4 f4f0d9 fdf6e3 f4f0d9 efebd4 5c6a72 939f91 8da101 3a94c5 df69ba 8da101 f85552 f57d26",
                   "232a2e 2d353b 343f44 3d484d 3d484d d3c6aa 859289 a7c080 7fbbb3 d699b6 a7c080 e67e80 e69875"),
    "Kanagawa": ("Kanagawa", "Kanagawa Wave e Lotus, github.com/rebelot/kanagawa.nvim (MIT)",
                 "d5cea3 e5ddb0 f2ecbc e7dba0 dcd5ac 545464 716e61 4d699b 4d699b 624c83 6f894e c84053 cc6d00",
                 "16161d 1a1a22 1f1f28 2a2a37 2a2a37 dcd7ba c8c093 7e9cd8 7fb4ca 957fb8 98bb6c e46876 ffa066"),
    "AltoContraste": ("Alto contraste", "feito para o ApposoFlix: preto e branco puros",
                      "ffffff ffffff ffffff f0f0f0 ffffff 000000 333333 0000c8 0000c8 6a0080 005c00 b00000 7a3d00",
                      "000000 000000 000000 141414 000000 ffffff d0d0d0 ffe600 7fd4ff e0b0ff 5dff7a ff8a8a ffb648"),
    # fundos, textos, destaque e links do Breeze (KDE) com a cor invertida, como um negativo de foto: o claro sai do Breeze
    # escuro e o escuro sai do claro. Verde, vermelho e laranja dos avisos não são invertidos: continuam dizendo o mesmo.
    "Negativo": ("Negativo", "o Breeze do KDE com as cores invertidas",
                 "d6d3cf dfdcd9 ebe9e7 e2e0dd d6d3cf 030303 5e564e c25116 e2660c 64a649 27ae60 da4453 f67400",
                 "211f1d 100f0e 000000 080808 211f1d dcd9d6 8f8275 c25116 d67f46 64a649 27ae60 da4453 f67400"),
}


def rgb(c: QColor) -> str:
    return f"{c.red()},{c.green()},{c.blue()}"


def legivel(c: QColor, fundos, alvo: float) -> QColor:
    for _ in range(3):
        for f in fundos:
            c = readable(c, f, alvo)
    return c


def sobre(fundo: QColor, escuro: QColor, claro: QColor) -> QColor:
    """Texto por cima da cor de destaque: o tom mais escuro ou o mais claro do tema, o que se ler melhor."""
    return max((escuro, claro), key=lambda c: contrast(c, fundo))


def grupo(nome: str, fundo: QColor, alt: QColor, texto: QColor, c: dict, base: dict) -> str:
    return "\n".join([f"[{nome}]", f"BackgroundNormal={rgb(fundo)}", f"BackgroundAlternate={rgb(alt)}",
                      f"ForegroundNormal={rgb(texto)}", f"ForegroundInactive={rgb(c['muted'])}",
                      f"ForegroundActive={rgb(c['accent_text'])}", f"ForegroundLink={rgb(c['link'])}",
                      f"ForegroundVisited={rgb(c['visited'])}", f"ForegroundNegative={rgb(c['negative'])}",
                      f"ForegroundNeutral={rgb(c['neutral'])}", f"ForegroundPositive={rgb(c['positive'])}",
                      f"DecorationFocus={rgb(base['accent'])}", f"DecorationHover={rgb(base['accent'])}", ""])


def esquema(arquivo: str, nome: str, credito: str, c: dict[str, QColor]) -> str:
    # botões e caixas de marcar do Darkly não têm contorno: precisam aparecer sobre a janela e sobre as listas
    for i in range(101):
        c["button"] = mix(c["button"], c["text"], 0.01 if i else 0.0)
        if min(contrast(c["button"], c["window"]), contrast(c["button"], c["view"])) >= 1.2:
            break
    fundos = [c[k] for k in ("header", "window", "view", "alt", "button")]
    escuro = is_dark(c["window"])
    base = dict(c)
    c = dict(c, accent_text=c["accent"])
    for k in ("text", "link", "visited", "positive", "negative", "neutral", "accent_text"):
        c[k] = legivel(c[k], fundos, 4.6)
    c["muted"] = legivel(c["muted"], fundos, 3.6)
    tons = (c["header"], c["text"]) if escuro else (c["text"], c["view"])
    sel = sobre(c["accent"], *tons)
    if contrast(sel, c["accent"]) < 4.6:                 # nem o tom claro nem o escuro bastam: mexe no destaque
        lado = QColor("black") if contrast(QColor("white"), sel) < contrast(QColor("black"), sel) else QColor("white")
        base["accent"] = c["accent"] = next(
            m for i in range(101) if contrast(sel, m := mix(c["accent"], lado, i / 100)) >= 4.6)
    ns = {k: sel for k in ("muted", "accent_text", "link", "visited", "negative", "neutral", "positive")}
    head = f"""# Esquema de cores para o ApposoFlix. Paleta: {credito}.
# Gerado por tools/gerar_esquemas.py: não editar à mão.
[ColorEffects:Disabled]
Color={rgb(mix(c["window"], c["text"], 0.15))}
ColorAmount=0
ColorEffect=0
ContrastAmount=0.65
ContrastEffect=1
IntensityAmount=0.1
IntensityEffect=2

[ColorEffects:Inactive]
ChangeSelectionColor=false
Enable=false
"""
    dica = mix(c["window"], c["text"], 0.08)
    c_dica = {k: legivel(v, [dica], 4.6) for k, v in c.items()}
    partes = [head,
              grupo("Colors:View", c["view"], c["alt"], c["text"], c, base),
              grupo("Colors:Window", c["window"], c["alt"], c["text"], c, base),
              grupo("Colors:Button", c["button"], c["alt"], c["text"], c, base),
              grupo("Colors:Header", c["header"], c["window"], c["text"], c, base),
              grupo("Colors:Header][Inactive", c["window"], c["header"], c["text"], c, base),
              grupo("Colors:Selection", c["accent"], c["accent"], sel, {**c, **ns}, base),
              grupo("Colors:Tooltip", dica, dica, c_dica["text"], c_dica, base),
              grupo("Colors:Complementary", c["header"], c["window"], c["text"], c, base),
              f"""[General]
ColorScheme={arquivo}
Name={nome}
AccentColor={rgb(c["accent"])}
shadeSortColumn=true

[KDE]
contrast=4

[WM]
activeBackground={rgb(c["header"])}
activeForeground={rgb(c["text"])}
inactiveBackground={rgb(c["window"])}
inactiveForeground={rgb(c["muted"])}
"""]
    return "\n".join(partes)


def main():
    for chave, (nome, credito, claro, escuro) in TEMAS.items():
        for sufixo, texto in (("Claro", claro), ("Escuro", escuro)):
            c = cores(texto)
            assert is_dark(c["window"]) == (sufixo == "Escuro"), (chave, sufixo)
            arquivo = chave + sufixo
            (OUT / f"{arquivo}.colors").write_text(
                esquema(arquivo, f"{nome} {sufixo.lower()}", credito, c), encoding="utf-8")
    print(f"{2 * len(TEMAS)} esquemas em {OUT}")


if __name__ == "__main__":
    main()
