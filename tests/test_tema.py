"""Cores do tema (tema.py): legíveis, tiradas do esquema certo e trocadas com o app aberto."""
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from apposoflix import tema

APP = QApplication.instance() or QApplication([])

# trecho real do gdbus (Settings.ReadAll), tema escuro
PORTAL = ("({'org.freedesktop.appearance': {'contrast': <uint32 0>, 'color-scheme': <uint32 1>, "
          "'accent-color': <(0.10588235408067703, 0.56862747669219971, 0.83529412746429443)>}, "
          "'org.kde.kdeglobals.Colors:View': {'ForegroundLink': <'0,100,255'>, 'ForegroundNeutral': <'246,116,0'>, "
          "'BackgroundNormal': <'44,44,44'>, 'ForegroundNegative': <'218,68,83'>, 'ForegroundPositive': <'36,173,89'>}},)")


def palette(window: str, base: str, text: str, accent: str) -> QPalette:
    p = QPalette()
    for role, c in ((QPalette.Window, window), (QPalette.Base, base), (QPalette.Text, text), (QPalette.WindowText, text),
                    (QPalette.Highlight, accent), (QPalette.PlaceholderText, "#8a8f94")):
        p.setColor(role, QColor(c))
    return p


DARK = palette("#222222", "#2c2c2c", "#f1f1f1", "#1b91d5")
LIGHT = palette("#eff0f1", "#ffffff", "#232629", "#3daee9")


class ContrasteTest(unittest.TestCase):
    def test_contas(self):
        self.assertAlmostEqual(tema.contrast(QColor("white"), QColor("black")), 21, places=1)
        # medidas do estudo: azul do Darkly sobre a lista escura = 2,8; verde do Breeze sobre branco = 2,9
        self.assertAlmostEqual(tema.contrast(QColor("#0064ff"), QColor("#2c2c2c")), 2.8, delta=0.1)
        self.assertAlmostEqual(tema.contrast(QColor("#27ae60"), QColor("white")), 2.9, delta=0.1)

    def test_texto_fica_legivel(self):
        for c, bg in (("#0064ff", "#2c2c2c"), ("#27ae60", "#ffffff"), ("#f67400", "#ffffff"), ("#da4453", "#000000")):
            out = tema.readable(QColor(c), QColor(bg))
            self.assertGreaterEqual(tema.contrast(out, QColor(bg)), tema.TEXT, (c, bg))
        same = tema.readable(QColor("#f1f1f1"), QColor("#2c2c2c"))
        self.assertEqual(same.name(), "#f1f1f1", "o que já é legível não muda")

    def test_botao_pintado_tem_texto_branco_legivel(self):
        for c in ("#27ae60", "#3daee9", "#f67400", "#fdbc4b"):
            self.assertGreaterEqual(tema.contrast(tema.fill(QColor(c)), QColor("white")), tema.TEXT, c)


class FonteTest(unittest.TestCase):
    def setUp(self):
        self.old_sources, self.old_palette = list(tema.SOURCES), APP.palette()
        tema._theme = None

    def tearDown(self):
        tema.SOURCES[:] = self.old_sources
        APP.setPalette(self.old_palette)
        tema._theme = None

    def test_le_o_portal(self):
        got = tema.parse_portal(PORTAL)
        self.assertEqual(got["link"].name(), "#0064ff")
        self.assertEqual(got["positive"].name(), "#24ad59")
        self.assertEqual(got["base"].name(), "#2c2c2c")
        self.assertEqual(got["accent"].name(), "#1b91d5")
        self.assertNotIn("accent", tema.parse_portal(PORTAL.replace("0.10588235408067703", "-1")))
        self.assertEqual(tema.parse_portal("Error: no portal"), {})

    def test_esquema_do_sistema_quando_bate_com_a_paleta(self):
        tema.SOURCES[:] = [lambda: tema.parse_portal(PORTAL)]
        t = tema.Theme(DARK)
        self.assertEqual(t.source, "<lambda>")
        self.assertEqual(t.raw["link"].name(), "#0064ff")
        self.assertGreaterEqual(tema.contrast(t.color("link"), QColor("#2c2c2c")), tema.TEXT)
        self.assertEqual(t.accent.name(), "#1b91d5")

    def test_esquema_de_outro_tema_nao_vale(self):
        """Portal diz escuro, mas o app está claro (ex.: testes ou tema forçado): fica o Breeze claro."""
        tema.SOURCES[:] = [lambda: tema.parse_portal(PORTAL)]
        t = tema.Theme(LIGHT)
        self.assertEqual(t.source, "breeze")
        self.assertEqual(t.raw["link"].name(), tema.BREEZE_LIGHT["link"])
        for role in ("positive", "negative", "neutral", "link", "muted"):
            self.assertGreaterEqual(tema.contrast(t.color(role), QColor("#ffffff")), 3.0 if role == "muted" else tema.TEXT, role)

    def test_arquivo_de_esquema(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "kdeglobals"
            f.write_text("[General]\nColorScheme=X\n\n[Colors:View]\nBackgroundNormal=44,44,44\n"
                         "ForegroundPositive=1,200,2\nForegroundLink=0,100,255\n", encoding="utf-8")
            got = tema.scheme_file(f)
            self.assertEqual((got["positive"].name(), got["base"].name()), ("#01c802", "#2c2c2c"))
            self.assertEqual(tema.scheme_file(Path(d) / "nao-existe"), {})


class EsquemaTest(unittest.TestCase):
    def test_paleta_de_um_esquema(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "Escuro.colors"
            f.write_text("[Colors:View]\nBackgroundNormal=20,22,24\nForegroundNormal=252,252,252\nForegroundLink=29,153,243\n"
                         "[Colors:Window]\nBackgroundNormal=32,35,38\nForegroundNormal=252,252,252\n"
                         "[Colors:Selection]\nBackgroundNormal=61,174,233\nForegroundNormal=252,252,252\n", encoding="utf-8")
            pal = tema.palette_from_scheme(f)
            self.assertEqual(pal.color(QPalette.Base).name(), "#141618")
            self.assertEqual(pal.color(QPalette.Window).name(), "#202326")
            self.assertEqual(pal.color(QPalette.Highlight).name(), "#3daee9")
            self.assertTrue(tema.is_dark(pal.color(QPalette.Window)))
            self.assertNotEqual(pal.color(QPalette.Disabled, QPalette.Text), pal.color(QPalette.Text), "desativado fica apagado")
            self.assertIsNone(tema.palette_from_scheme(Path(d) / "nada.colors"))


class TrocaAoVivoTest(unittest.TestCase):
    def setUp(self):
        self.old_sources, self.old_palette = list(tema.SOURCES), APP.palette()
        tema.SOURCES[:] = []
        APP.setPalette(LIGHT)

    def tearDown(self):
        tema.SOURCES[:] = self.old_sources
        APP.setPalette(self.old_palette)

    def test_folhas_e_textos_acompanham(self):
        label, button, html = QLabel("aviso"), QPushButton("Processar"), QLabel()
        tema.style(label, lambda: f"color: {tema.css('neutral')};")
        tema.style(button, lambda: tema.button("accent"))
        tema.follow_html(html)
        html.setText(f"<b>{tema.span('positive', '✔')} Conectado</b>")
        before = (label.styleSheet(), button.styleSheet(), html.text())
        seen = []
        tema.changed().changed.connect(lambda: seen.append(1))
        APP.setPalette(DARK)                                   # a troca de tema do sistema chega assim
        after = (label.styleSheet(), button.styleSheet(), html.text())
        self.assertTrue(seen, "o app é avisado")
        for b, a in zip(before, after):
            self.assertNotEqual(b, a)
        self.assertIn(tema.css("positive"), html.text())
        self.assertEqual(label.styleSheet(), f"color: {tema.css('neutral')};")
        self.assertGreaterEqual(tema.contrast(tema.color("neutral"), QColor("#2c2c2c")), tema.TEXT)

    def test_link_so_no_widget(self):
        """A cor do link vai no widget; a paleta do app fica sem nada explícito (senão a barra e as abas param de seguir o tema)."""
        APP.setPalette(DARK)
        label = QLabel("<a href='#'>x</a>")
        tema.links(label)
        self.assertGreaterEqual(tema.contrast(label.palette().color(QPalette.Link), QColor("#2c2c2c")), tema.TEXT)
        self.assertEqual(APP.palette().color(QPalette.Link), DARK.color(QPalette.Link))
        APP.setPalette(LIGHT)
        self.assertEqual(label.palette().color(QPalette.Link), tema.color("link"))
        self.assertEqual(label.palette().color(QPalette.Window), LIGHT.color(QPalette.Window), "o resto segue o app")

    def test_widget_apagado_sai_da_lista(self):
        label = QLabel()
        tema.style(label, "color: palette(link);")
        label.deleteLater()
        APP.sendPostedEvents(None, 0)
        from PySide6.QtCore import QEvent, QCoreApplication
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.setPalette(DARK)                                   # não pode dar erro com o rótulo já apagado
        self.assertFalse(any(ref() is label for ref, _ in tema.changed().styled))


class AparenciaTest(unittest.TestCase):
    def setUp(self):
        self.old_sources, self.old_palette = list(tema.SOURCES), APP.palette()
        self.dir = tempfile.TemporaryDirectory()
        d = Path(self.dir.name)
        for name, (bg, fg) in {"BreezeLight": ("252,252,252", "35,38,41"), "BreezeDark": ("20,22,24", "252,252,252")}.items():
            (d / f"{name}.colors").write_text(f"[Colors:View]\nBackgroundNormal={bg}\nForegroundNormal={fg}\n"
                                              f"[Colors:Window]\nBackgroundNormal={bg}\nForegroundNormal={fg}\n", encoding="utf-8")
        self.old_path = tema.scheme_path
        tema.scheme_path = lambda name: str(d / f"{name}.colors")
        self.system = {"base": QColor("#ffffff")}              # sistema claro
        tema.SOURCES[:] = [lambda: dict(self.system)]
        APP.setPalette(LIGHT)

    def tearDown(self):
        tema._unforce()
        tema.scheme_path = self.old_path
        tema.SOURCES[:] = self.old_sources
        APP.setPalette(self.old_palette)
        self.dir.cleanup()

    def test_horario(self):
        from datetime import datetime
        at = lambda h, m=0: datetime(2026, 12, 21, h, m)          # noqa: E731
        self.assertFalse(tema.wants_dark("horario", "06:00", "18:00", at(12)))
        self.assertTrue(tema.wants_dark("horario", "06:00", "18:00", at(18)))
        self.assertTrue(tema.wants_dark("horario", "06:00", "18:00", at(5, 59)))
        self.assertFalse(tema.wants_dark("horario", "06:00", "18:00", at(6)))
        self.assertTrue(tema.wants_dark("horario", "20:00", "08:00", at(12)), "claro à noite: invertido")
        self.assertIsNone(tema.wants_dark("sistema"))
        self.assertFalse(tema.wants_dark("horario", "xx", "18:00", at(12)), "hora estragada = 06:00")

    def test_escuro_com_sistema_claro_forca_e_volta(self):
        self.assertEqual(tema.apply_appearance("escuro"), "BreezeDark")
        self.assertTrue(tema.is_dark(APP.palette().color(QPalette.Window)))
        # o KWin (título e borda) não enxerga /app nem /usr do Flatpak: o caminho dado é o da cópia no cache
        given = Path(APP.property("KDE_COLOR_SCHEME_PATH"))
        self.assertEqual(given, tema._cache_folder() / "BreezeDark.colors")
        self.assertEqual(given.read_bytes(), Path(tema.scheme_path("BreezeDark")).read_bytes())
        self.assertEqual(tema.current().source, "app")
        self.assertGreaterEqual(tema.contrast(tema.color("positive"), QColor("#141618")), tema.TEXT)
        self.assertEqual(tema.apply_appearance("sistema"), "")
        self.assertIsNone(APP.property("KDE_COLOR_SCHEME_PATH"))
        self.assertEqual(tema.forced(), "")

    def test_escuro_com_sistema_escuro_fica_o_do_sistema(self):
        self.system = {"base": QColor("#2c2c2c")}              # ex.: Darkly
        self.assertEqual(tema.apply_appearance("escuro"), "")
        self.assertEqual(tema.apply_appearance("claro"), "BreezeLight")

    def test_cor_de_destaque(self):
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.dir.name + "/nada"}):
            self.assertEqual(tema.apply_appearance("sistema", accent="#9b59b6"), "BreezeLight")
            self.assertEqual(APP.palette().color(QPalette.Highlight).name(), "#9b59b6")
            self.assertEqual(APP.palette().color(QPalette.HighlightedText).name(), "#ffffff")
            self.assertEqual(tema.current().accent.name(), "#9b59b6", "o botão Processar usa ela")
            tema.apply_appearance("sistema", accent="#f1c40f")                 # amarelo: texto preto
            self.assertEqual(APP.palette().color(QPalette.HighlightedText).name(), "#000000")
            self.assertEqual(tema.apply_appearance("escuro", accent="#27ae60"), "BreezeDark")
            self.assertTrue(tema.is_dark(APP.palette().color(QPalette.Window)))
            self.assertEqual(APP.palette().color(QPalette.Highlight).name(), "#27ae60")
            self.assertEqual(tema.apply_appearance("sistema", accent=""), "")
            self.assertEqual(tema.forced(), "")

    def test_kdeglobals_do_sistema_com_destaque(self):
        home = Path(self.dir.name) / "cfg"
        home.mkdir()
        (home / "kdeglobals").write_text("[Colors:View]\nBackgroundNormal=255,255,255\nForegroundNormal=0,0,0\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(home)}):
            self.assertEqual(tema.apply_appearance("sistema", accent="#da4453"), "kdeglobals")
            copy = APP.property("KDE_COLOR_SCHEME_PATH")
            self.assertTrue(copy.endswith("kdeglobals-da4453.colors"), copy)
            got = tema.scheme_file(copy)
            self.assertEqual(got["base"].name(), "#ffffff", "o resto do esquema é o do sistema")
            text = Path(copy).read_text(encoding="utf-8")
            self.assertIn("[Colors:Selection]\nBackgroundNormal=218,68,83", text)
            self.assertIn("AccentColor=218,68,83", text)

    def test_sem_arquivo_de_esquema_segue_o_sistema(self):
        tema.scheme_path = lambda name: None
        self.assertEqual(tema.apply_appearance("escuro"), "")


class EstiloTest(unittest.TestCase):
    def tearDown(self):
        tema.apply_style("")

    def test_troca_e_volta(self):
        start = APP.style().name()
        other = "Windows" if start.lower() != "windows" else "Fusion"
        self.assertEqual(tema.apply_style(other).lower(), other.lower())
        self.assertEqual(tema.apply_style("NaoExiste").lower(), other.lower(), "estilo que não existe: fica como está")
        with unittest.mock.patch.object(tema, "system_style", return_value=""):
            self.assertEqual(tema.apply_style("").lower(), start.lower(), "volta ao do sistema (o da abertura)")

    def test_folhas_refeitas_na_troca(self):
        label = QLabel()
        tema.style(label, lambda: f"color: {tema.css('negative')};")
        label.setStyleSheet("")
        tema.apply_style("Windows" if APP.style().name().lower() != "windows" else "Fusion")
        self.assertIn(tema.css("negative"), label.styleSheet())

    def test_caixa_de_marcar_com_folga_no_union(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QStyleOptionViewItem, QTableWidget, QTableWidgetItem
        t = QTableWidget(1, 1)
        it = QTableWidgetItem("S01E01")
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked)
        t.setItem(0, 0, it)
        d = tema.CheckGap(t)
        opt = QStyleOptionViewItem()
        opt.widget = t
        d.initStyleOption(opt, t.model().index(0, 0))
        self.assertEqual(opt.text, "S01E01", "nos outros estilos nada muda")
        if "union" in {k.lower() for k in __import__("PySide6.QtWidgets", fromlist=["QStyleFactory"]).QStyleFactory.keys()}:
            t.setStyle(__import__("PySide6.QtWidgets", fromlist=["QStyleFactory"]).QStyleFactory.create("Union"))
            opt = QStyleOptionViewItem()
            opt.widget = t
            d.initStyleOption(opt, t.model().index(0, 0))
            self.assertEqual(opt.text, "\u2002S01E01")
            self.assertEqual(it.text(), "S01E01", "o dado não muda")


class EsquemaProprioTest(unittest.TestCase):
    def setUp(self):
        self.old_sources, self.old_palette = list(tema.SOURCES), APP.palette()
        tema.SOURCES[:] = [lambda: {"base": QColor("#ffffff")}]     # sistema claro

    def tearDown(self):
        tema._unforce()
        tema.SOURCES[:] = self.old_sources
        APP.setPalette(self.old_palette)

    def test_arquivos_legiveis(self):
        self.assertEqual([k for k, *_ in tema.SCHEMES if k], list(tema.OWN))
        pairs = ((QPalette.Text, QPalette.Base), (QPalette.WindowText, QPalette.Window), (QPalette.ButtonText, QPalette.Button),
                 (QPalette.Text, QPalette.AlternateBase), (QPalette.HighlightedText, QPalette.Highlight),
                 (QPalette.ToolTipText, QPalette.ToolTipBase))
        for key, names in tema.OWN.items():
            for name, dark in zip(names, (False, True)):
                path = tema.scheme_path(name)
                self.assertTrue(path and path.endswith(f"esquemas/{name}.colors"), path)
                got, pal = tema.scheme_file(path), tema.palette_from_scheme(path)
                self.assertEqual(tema.is_dark(pal.color(QPalette.Window)), dark, name)
                for role in tema.ROLES:
                    self.assertGreaterEqual(tema.contrast(got[role], got["base"]), tema.TEXT, (name, role))
                for text, back in pairs:
                    self.assertGreaterEqual(tema.contrast(pal.color(text), pal.color(back)), tema.TEXT, (name, text, back))
                self.assertGreaterEqual(tema.contrast(pal.color(QPalette.PlaceholderText), pal.color(QPalette.Base)), 3, name)
                # no Darkly a caixa desmarcada e o botão não têm contorno: sumiam nos temas claros
                self.assertGreaterEqual(tema.contrast(pal.color(QPalette.Button), pal.color(QPalette.Window)), 1.15, name)
        for name in tema.OWN["altocontraste"]:
            pal = tema.palette_from_scheme(tema.scheme_path(name))
            self.assertGreaterEqual(tema.contrast(pal.color(QPalette.Text), pal.color(QPalette.Base)), 15)

    def test_botoes_pintados_em_todos(self):
        for key in tema.OWN:
            for mode in ("claro", "escuro"):
                tema.apply_appearance(mode, scheme=key)
                for role in ("accent", "positive", "negative"):
                    back, text, *_ = tema.button_colors(role)
                    self.assertGreaterEqual(tema.contrast(text, back), tema.TEXT, (key, mode, role))
        tema.apply_appearance("escuro", scheme="dracula")
        self.assertEqual(tema.button_colors("accent")[0].name(), "#bd93f9", "o roxo do Dracula, sem escurecer")

    def test_segue_o_modo_de_cor(self):
        self.assertEqual(tema.apply_appearance("sistema", scheme="apposoflix"), "ApposoFlixClaro")
        self.assertEqual(tema.current().source, "app")
        self.assertEqual(tema.apply_appearance("escuro", scheme="apposoflix"), "ApposoFlixEscuro")
        self.assertTrue(tema.is_dark(APP.palette().color(QPalette.Window)))
        self.assertEqual(tema.apply_appearance("escuro", scheme="apposoflix", accent="#3daee9"), "ApposoFlixEscuro")
        self.assertEqual(APP.palette().color(QPalette.Highlight).name(), "#3daee9")
        self.assertEqual(tema.apply_appearance("sistema"), "")


if __name__ == "__main__":
    unittest.main()
