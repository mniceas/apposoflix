"""Menus da barra ao passar o mouse (menus.py). Com o mouse de verdade: build/estudos/visual-0.6.5/scripts/roda3.sh."""
import unittest
from unittest import mock

from tests.harness import Bench


class MenusAoPassarTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        self.b = Bench(self)
        self.w = self.b.window()
        self.b.timer.stop()                          # a bancada fecha os menus que abrem
        self.w.activateWindow()
        self.h = self.w.hover_menus
        self.popup = QApplication.activePopupWidget
        self.addCleanup(self.close)

    def close(self):
        while self.popup() is not None:
            self.popup().close()

    def enter(self, button):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QCursor, QEnterEvent
        QCursor.setPos(self.center(button))            # o cursor parado noutro botão abriria o menu dele
        from PySide6.QtWidgets import QApplication
        self.assertEqual(QEvent.Enter, QEnterEvent(QPointF(), QPointF(), QPointF()).type())
        QApplication.sendEvent(button, QEnterEvent(QPointF(3, 3), QPointF(3, 3), QPointF(button.mapToGlobal(button.rect().center()))))

    def mouse(self, menu, where, kind="MouseMove"):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QCursor, QMouseEvent
        QCursor.setPos(where)
        from PySide6.QtWidgets import QApplication
        button = Qt.NoButton if kind == "MouseMove" else Qt.LeftButton
        QApplication.sendEvent(menu, QMouseEvent(getattr(QEvent, kind), QPointF(menu.mapFromGlobal(where)), QPointF(where),
                                                 button, button, Qt.NoModifier))

    def wait(self, ms):
        from PySide6.QtTest import QTest
        QTest.qWait(ms)

    def center(self, widget):
        return widget.mapToGlobal(widget.rect().center())

    def test_os_quatro_menus(self):
        self.assertEqual([b.text() for b in self.h.buttons], ["Abrir", "Abas", "Verificar", "Ajuda"])

    def test_abre_troca_e_fecha_sozinho(self):
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        help_, check = self.w.help_btn, self.h.buttons[2]
        self.enter(help_)
        self.assertIsNone(self.popup(), "só atravessar a barra não abre")
        self.wait(250)
        self.assertIs(self.popup(), help_.menu())
        self.assertTrue(help_.isDown())
        self.mouse(help_.menu(), self.center(check))
        self.wait(200)
        self.assertIs(self.popup(), check.menu(), "o vizinho troca de menu")
        self.assertFalse(help_.isDown())
        self.mouse(check.menu(), self.center(check.menu()))
        self.wait(500)
        self.assertIs(self.popup(), check.menu(), "dentro do menu continua aberto")
        self.mouse(check.menu(), self.center(check))
        QApplication.sendEvent(check.menu(), QEvent(QEvent.Leave))
        self.wait(500)
        self.assertIs(self.popup(), check.menu(), "voltou ao botão: continua aberto")
        self.mouse(check.menu(), self.w.mapToGlobal(self.w.rect().bottomLeft()))
        self.wait(600)
        self.assertFalse(check.menu().isVisible(), "fora do botão e do menu, fecha")

    def test_clique_com_o_menu_aberto(self):
        tabs = self.w.tabs_btn
        self.enter(tabs)
        self.wait(250)
        self.mouse(tabs.menu(), self.center(tabs), "MouseButtonPress")
        self.assertIs(self.popup(), tabs.menu(), "o clique não fecha o que o mouse acabou de abrir")
        self.mouse(tabs.menu(), self.w.mapToGlobal(self.w.rect().bottomLeft()))
        self.wait(500)
        self.assertIs(self.popup(), tabs.menu(), "clicado: não fecha sozinho")
        self.mouse(tabs.menu(), self.center(tabs), "MouseButtonPress")
        self.assertIsNone(self.popup())

    def test_clique_em_abrir_abre_a_pasta(self):
        b = self.w.open_btn
        self.enter(b)
        self.wait(250)
        with mock.patch.object(self.w.ws, "open_folder") as go:
            self.mouse(b.menu(), b.mapToGlobal(b.rect().center()) - __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(15, 0),
                       "MouseButtonPress")
            self.wait(50)
        go.assert_called_once()
        self.assertIsNone(self.popup())


if __name__ == "__main__":
    unittest.main()
