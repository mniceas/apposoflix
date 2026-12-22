"""Clica em TUDO: cada ação da barra e dos menus, cada botão da aba, cada item dos menus de botão direito
(lista, faixas, abas) e cada botão das janelas que abrirem por causa deles. Com a aba vazia e com vídeos abertos.

Não confere o resultado de cada botão (isso fica nos testes de fluxo): confere que nada dá erro não tratado,
nada trava e nada sai para a internet ou para programas de fora sem a bancada saber."""
import os
import time
import unittest
import unittest.mock

import shiboken6

from tests.harness import Bench, sub, video

# fecham o app ou trocam o estado de todo o resto: clicados por último, num teste próprio
LAST = {"Sair", "Limpar", "Fechar todas as abas", "Fechar aba", "Fechar esta aba", "Fechar as outras abas"}


def label(w):
    text = w.text() if hasattr(w, "text") else ""
    return (text or w.toolTip() or w.objectName() or type(w).__name__).replace("&", "").splitlines()[0]


class BotoesTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self)
        r = self.b.root
        season = r / "Downloads" / "Mirante" / "Season 01"
        for n in (1, 2):
            video(season / f"Mirante S01E0{n}.mkv")
            sub(season / f"Mirante - 1x0{n} [WEB].pt-BR.srt")
        video(r / "Downloads" / "Kazemori.1996.1080p.BluRay.x264.mkv")
        sub(r / "Downloads" / "Kazemori.1996.1080p.BluRay.x264.srt")
        self.season = season
        self.log = []
        self.b.explore = self.explore
        self.addCleanup(lambda: print(f"\n{self.id().split('.')[-1]}: {len(self.log)} cliques, {len(self.b.dialogs)} janelas, "
                                      f"barrados {sorted(set(self.b.blocked))}, avisos {self.b.problems[:5]}"))

    # ---------------------------------------------------------------- janelas abertas por um botão: clica nos delas
    def explore(self, dlg):
        from PySide6.QtWidgets import QAbstractButton, QDialogButtonBox
        closing = {QDialogButtonBox.AcceptRole, QDialogButtonBox.RejectRole, QDialogButtonBox.DestructiveRole,
                   QDialogButtonBox.YesRole, QDialogButtonBox.NoRole}
        boxes = dlg.findChildren(QDialogButtonBox)
        last = {b for box in boxes for b in box.buttons() if box.buttonRole(b) in closing}
        for btn in dlg.findChildren(QAbstractButton):
            if btn in last or not btn.isVisible() or not btn.isEnabled() or not dlg.isVisible():
                continue
            self.log.append(f"  {type(dlg).__name__} › {label(btn)}")
            if os.environ.get("BOTOES_LOG"):
                with open(os.environ["BOTOES_LOG"], "a") as f:
                    f.write(f"    dentro de {type(dlg).__name__} › {label(btn)}\n")
            btn.click()
            self.b.app.processEvents()

    def window_with_media(self):
        w = self.b.window()
        w.ws.add_paths([str(self.season.parent)])
        self.b.idle(w.ws)
        w.new_tab()
        w.ws.add_paths([str(self.b.root / "Downloads" / "Kazemori.1996.1080p.BluRay.x264.mkv")])
        self.b.idle(w.ws)
        w.tabs.setCurrentIndex(0)
        w.ws.table.selectRow(0)
        w.ws.tracks.selectRow(0)
        self.b.app.processEvents()
        return w

    def settle(self, w):
        for ws in w.workspaces():
            self.b.idle(ws, 40)

    def click(self, w, name, fn):
        before = len(self.b.errors)
        self.log.append(name)
        t = time.time()
        n = len(self.b.dialogs)
        fn()
        self.settle(w)
        if os.environ.get("BOTOES_LOG"):
            with open(os.environ["BOTOES_LOG"], "a") as f:
                f.write(f"{self.id().split('.')[-1]} | {name} | {time.time() - t:.1f}s | "
                        + " || ".join(d.replace(chr(10), " ⏎ ")[:200] for d in self.b.dialogs[n:]) + "\n")
        if len(self.b.errors) > before:
            self.b.errors[before] = f"[{name}]\n" + self.b.errors[before]
        return time.time() - t

    # ---------------------------------------------------------------- a barra e os menus dela
    def actions(self, w):
        from PySide6.QtGui import QAction
        seen, out = set(), []
        for a in w.findChildren(QAction):
            text = a.text().replace("&", "")
            if not text or a.isSeparator() or a.menu() is not None or text in seen:
                continue
            seen.add(text)
            out.append((text, a))
        return out

    def test_cada_acao_com_a_aba_vazia(self):
        w = self.b.window()
        for text, a in self.actions(w):
            if text not in LAST and a.isEnabled():
                self.click(w, text, a.trigger)

    def test_cada_acao_com_videos_abertos(self):
        w = self.window_with_media()
        for text, a in self.actions(w):
            if text not in LAST and a.isEnabled():
                self.click(w, text, a.trigger)

    def test_cada_botao_da_aba(self):
        from PySide6.QtWidgets import QAbstractButton, QCheckBox, QRadioButton
        w = self.window_with_media()
        ws = w.ws
        done = set()
        for _ in range(3):                         # botões que só aparecem depois de outro clique
            for btn in ws.findChildren(QAbstractButton):
                if not shiboken6.isValid(btn):
                    continue
                name = label(btn)
                if btn in done or not btn.isVisible() or not btn.isEnabled() or name in LAST:
                    continue
                if isinstance(btn, (QCheckBox, QRadioButton)) or btn.parent() is ws.table or btn.parent() is ws.tracks:
                    continue                       # caixas de marcar: testadas nos fluxos
                done.add(btn)
                self.click(w, name, btn.click)
                if ws is not w.ws or not ws.episodes:
                    break

    # ---------------------------------------------------------------- botão direito
    def menu_items(self, open_menu):
        from apposoflix import app as A
        seen = []

        class Menu(A.QMenu):
            def exec(self, *_):
                for a in self.actions():
                    if a.text() and not a.isSeparator():
                        seen.append((a.text().replace("&", ""), a.isEnabled(), a.menu() is not None))
                return None
        with unittest.mock.patch.object(A, "QMenu", Menu):
            open_menu()
        return seen

    def choose(self, open_menu, text):
        from apposoflix import app as A

        class Menu(A.QMenu):
            def exec(self, *_):
                def walk(menu):
                    for a in menu.actions():
                        if a.text().replace("&", "") == text and a.menu() is None:
                            return a
                        if a.menu() is not None:
                            found = walk(a.menu())
                            if found:
                                return found
                found = walk(self)
                if found:
                    found.trigger()
                return found
        with unittest.mock.patch.object(A, "QMenu", Menu):
            open_menu()

    def every_item(self, w, where, open_menu):
        items = self.menu_items(open_menu)
        self.assertTrue(items, f"o menu {where} veio vazio")
        for text, enabled, submenu in items:
            if enabled and not submenu and text not in LAST:
                self.click(w, f"{where} › {text}", lambda t=text: self.choose(open_menu, t))

    def test_botao_direito_na_barra_nao_abre_menu_vazio(self):
        """Relato do usuário: botão direito na barra de cima abria um menu só com uma caixa sem nome."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QToolBar
        w = self.b.window()
        self.assertIsNone(w.createPopupMenu())
        for tb in w.findChildren(QToolBar):
            self.assertEqual(tb.contextMenuPolicy(), Qt.PreventContextMenu)

    def test_botao_direito_na_lista(self):
        from PySide6.QtCore import QPoint
        w = self.window_with_media()
        ws = w.ws
        pos = lambda: QPoint(5, ws.table.rowViewportPosition(0) + 5)  # noqa: E731
        self.every_item(w, "lista", lambda: (ws.table.selectRow(0), ws._episode_menu(pos())))

    def test_botao_direito_nas_faixas(self):
        from PySide6.QtCore import QPoint
        w = self.window_with_media()
        ws = w.ws
        for row in range(ws.tracks.rowCount()):
            def open_menu(row=row):
                ws.table.selectRow(0)
                if row < ws.tracks.rowCount():
                    ws._track_menu(QPoint(5, ws.tracks.rowViewportPosition(row) + 5))
            self.every_item(w, f"faixa {row}", open_menu)

    def test_botao_direito_nas_abas(self):
        from PySide6.QtCore import QPoint
        w = self.window_with_media()
        bar = w.tabs.tabBar()
        self.every_item(w, "aba", lambda: w._tab_menu(bar.tabRect(0).center()))

    def test_o_que_fecha_e_limpa(self):
        w = self.window_with_media()
        acts = dict(self.actions(w))
        for text in ("Limpar", "Fechar aba", "Fechar todas as abas"):
            if text in acts:
                self.b.answer(lambda box: box.accept())
                self.click(w, text, acts[text].trigger)
                w.ws.add_paths([str(self.season.parent)])
                self.b.idle(w.ws)


    def test_cada_secao_das_configuracoes(self):
        from PySide6.QtWidgets import QAbstractButton, QDialogButtonBox
        from apposoflix.settings_ui import SettingsDialog
        w = self.window_with_media()
        dlg = SettingsDialog(w, w.settings)
        dlg.show()
        self.addCleanup(dlg.deleteLater)
        for i, (page, title, _) in enumerate(SettingsDialog.PAGES):
            dlg.go(page)
            self.b.app.processEvents()
            body = dlg.stack.widget(i)
            for btn in body.findChildren(QAbstractButton):
                if shiboken6.isValid(btn) and btn.isVisible() and btn.isEnabled():
                    self.click(w, f"Configurações › {title} › {label(btn)}", btn.click)
                    if not dlg.isVisible():
                        dlg.show()
        self.b.wait(lambda: not dlg.checks_running() if hasattr(dlg, "checks_running") else True, 20, "as conferências")
        dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
        self.settle(w)


if __name__ == "__main__":
    unittest.main()
