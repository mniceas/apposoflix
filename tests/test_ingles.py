"""A interface em inglês. O idioma é escolhido ao carregar o app: cada parte roda em outro processo, com APPOSOFLIX_LANG=en."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def english(*args, timeout=200):
    env = dict(os.environ, APPOSOFLIX_LANG="en", QT_QPA_PLATFORM="offscreen")
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout)


class CatalogoTest(unittest.TestCase):
    """idiomas/en.json: completo, sem sobras, com os mesmos campos e sem quebrar as comparações do app."""

    @classmethod
    def setUpClass(cls):
        import textos
        cls.keys = set(textos.keys())
        cls.en = json.loads((ROOT / "apposoflix/idiomas/en.json").read_text(encoding="utf-8"))

    def test_completo(self):
        self.assertEqual(self.keys - set(self.en), set(), "sem tradução (tools/textos.py en)")
        self.assertEqual(set(self.en) - self.keys, set(), "o app não usa mais")

    def test_campos(self):
        for pt, en in self.en.items():
            have = {int(n) for n in re.findall(r"\{(\d+)", pt)}
            self.assertLessEqual({int(n) for n in re.findall(r"\{(\d+)", en)}, have, pt)
            self.assertEqual(en[:1] in " \n", pt[:1] in " \n", f"espaço no começo: {pt!r}")
            self.assertEqual(en[-1:] in " \n", pt[-1:] in " \n", f"espaço no fim: {pt!r}")
            self.assertEqual(set(re.findall(r"%\w+%|\{[a-z]+\}", pt.replace("{serie}", "{show}").replace("{pasta}", "{folder}"))), {t for t in re.findall(r"%\w+%|\{[a-z]+\}", en)}, pt)

    def test_o_que_o_app_compara(self):
        """O app procura um texto dentro do outro: na tradução tem de continuar valendo."""
        e = self.en
        starts = [("sincronia: ", "sincronia: {0}"), ("idioma do áudio descoberto", "idioma do áudio descoberto: {0}"),
                  ("esperando o outro", "esperando o outro programa…"), ("áudio", "áudio {0} {1}"), ("áudio", "áudio sem idioma"),
                  ("transcrição", "transcrição do áudio (falas achadas pelo whisper)"), ("Sem legenda", "Sem legenda em {0}"),
                  ("Legenda só", "Legenda só em outro idioma, falta em {0}"), ("Áudio sem", "Áudio sem idioma marcado"),
                  ("Legenda sem", "Legenda sem idioma marcado")]
        for a, b in starts:
            self.assertTrue(e[b].startswith(e[a]), (a, b, e[a], e[b]))
        self.assertIn(e["na imagem"], e["legenda em {0} já na imagem (queimada)"])
        for reason in ("nenhuma legenda", "só legenda forçada (placas)", "sem pasta da temporada", "sem o ano", "sem pasta própria",
                       "sem S01E01 no nome", "áudio sem idioma", "título interno de download", "nome de grupo ou de site nas faixas"):
            self.assertNotIn(",", e[reason], reason)


class InglesTest(unittest.TestCase):
    def test_ajuda(self):
        r = english("-c", """
import re
from PySide6.QtWidgets import QApplication
app = QApplication([])
from apposoflix import config, help_ui as H
pages = H.pages()
assert tuple(pages) == H.ORDER, (tuple(pages), H.ORDER)
assert {H.page_file(n).name for n in pages} == {p.name for p in H.PAGES_DIR.glob("*.md")}
for name, text in pages.items():
    for link in re.findall(r"\\[\\[(.+?)\\]\\]", text):
        assert link in pages, (name, link)
    for img in re.findall(r"!\\[[^\\]]*\\]\\(([^)]+)\\)", text):
        assert (H.PAGES_DIR / img).is_file() or (H.IMAGES_DIR / img).is_file(), (name, img)
text = pages["Keyboard shortcuts"]
for _, _, label, keys in config.SHORTCUTS:
    row = next((x for x in text.splitlines() if x.startswith(f"| {label} |")), "")
    want = keys.replace("Return", "Enter").replace("Alt+Up", "Alt+↑").replace("Alt+Down", "Alt+↓")
    assert (f"`{want}`" if want else "no shortcut") in row, label
d = H.HelpWindow()
assert "Where to start" in d.view.toPlainText()
assert d.web_url().toString().endswith("/English")
""")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])

    def test_titulos_da_verificacao(self):
        """check_ui ordena os grupos pelo começo do título."""
        r = english("-c", """
from PySide6.QtWidgets import QApplication
app = QApplication([])
from apposoflix import check_ui as C
from pathlib import Path
kinds = ("sem", "outro", "semidioma", "sincronia", "maquina", "literal", "solta", "duvida", "comentario", "nomes", "erro")
found = [C.Found(Path("a.mkv"), k, "") for k in kinds] + [C.Found(Path("a.mkv"), "dados", C.NO_AUDIO + ", x")]
assert len(C.lacks(found)) == 13, list(C.lacks(found))
for title in C.lacks(found):
    assert any(title.startswith(x) for x in C.ORDER), title
""")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])

    def test_telas_pequenas(self):
        r = english("-m", "unittest", "tests.test_tela_pequena.TodosOsTamanhosTest")
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])

    def test_plural_e_numeros(self):
        r = english("-c", """
from apposoflix.i18n import decimal, thousands
assert thousands(9000) == "9,000"
assert decimal("1.5") == "1.5"
from apposoflix import config, naming, library
assert dict((d, t) for t, d, _ in config.short_choices("out_mode"))["library"] == "Jellyfin library"
library.set_program("outro")
assert dict((d, t) for t, d, _ in config.short_choices("out_mode"))["library"] == "Library", config.short_choices("out_mode")
assert naming.in_text("jpn") == "Japanese"
assert config.APP_LANGUAGE == "en-US"
""")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])


def _add(name):
    def test(self):
        r = english("-m", "unittest", f"tests.test_botoes.BotoesTest.{name}")
        self.assertEqual(r.returncode, 0, r.stderr[-6000:])
    setattr(InglesTest, name, test)


# clica em tudo, em inglês, e lê todos os textos da tela (tests/harness.py: screen_texts) atrás de português
for _name in re.findall(r"def (test_\w+)", (ROOT / "tests/test_botoes.py").read_text(encoding="utf-8")):
    _add(_name)


if __name__ == "__main__":
    unittest.main()
