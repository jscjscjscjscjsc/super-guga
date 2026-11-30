"""专注模式界面冒烟：对话框构造/开始、悬浮计时卡绘制与跟随，全部在 offscreen 下跑。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication, QWidget

from core.focus_session import FocusSession
from ui.focus_dialog import FocusDialog
from ui.focus_hud import FocusHud

app = QApplication.instance() or QApplication([])


class FakePet(QWidget):
    def __init__(self, ini):
        super().__init__(None)
        self._desktop_hidden = False
        self._config = SimpleNamespace(_s=QSettings(ini, QSettings.IniFormat))
        self.resize(250, 300)
        self.move(600, 400)


class FocusUiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.session = FocusSession(root / 'focus.json')
        self.pet = FakePet(str(root / 'settings.ini'))
        self.pet.show()

    def tearDown(self):
        self.pet.close()
        self.tmp.cleanup()

    def test_dialog_start_and_end(self):
        dlg = FocusDialog(self.pet, self.session)
        dlg.minutes.setValue(30)
        dlg.label_edit.setText('写周报')
        dlg._refresh()
        self.assertFalse(self.session.status()['active'])
        dlg._start()
        st = self.session.status()
        self.assertTrue(st['active'])
        self.assertEqual(st['label'], '写周报')
        self.assertAlmostEqual(st['remaining'], 1800, places=2)
        self.assertEqual(dlg.started['phase'], 'focus')

        dlg2 = FocusDialog(self.pet, self.session)
        dlg2._refresh()
        self.assertIn('专注中', dlg2.active_info.text())
        dlg2._end()
        self.assertFalse(self.session.status()['active'])
        self.assertEqual(dlg2.started['phase'], 'stopped')

    def test_dialog_remembers_last_duration(self):
        dlg = FocusDialog(self.pet, self.session)
        dlg.minutes.setValue(45)
        dlg._start()
        self.session.stop()
        again = FocusDialog(self.pet, self.session)
        self.assertEqual(again.minutes.value(), 45)
        self.assertEqual(again.pet._config._s.value('focus/minutes', type=int), 45)

    def test_hud_paints_and_follows_pet(self):
        self.session.start(25, '专注测试')
        hud = FocusHud(self.pet, self.session)
        hud.refresh()
        self.assertTrue(hud.isVisible())
        pix = hud.grab()
        self.assertEqual((pix.width(), pix.height()), (hud.W, hud.H))
        x0 = hud.x()
        self.pet.move(320, 260)
        hud.refresh()
        self.assertNotEqual(hud.x(), x0)
        self.assertLess(hud.y(), self.pet.y())
        self.session.stop()
        hud.refresh()
        self.assertFalse(hud.isVisible())
        hud.close()

    def test_hud_signals_toggle_pause(self):
        self.session.start(25)
        hud = FocusHud(self.pet, self.session)
        hud.refresh()
        hud.pause_toggled.connect(lambda: (self.session.pause()
                                           if not self.session.status()['paused']
                                           else self.session.resume()))
        hud.pause_toggled.emit()
        self.assertTrue(self.session.status()['paused'])
        hud.pause_toggled.emit()
        self.assertFalse(self.session.status()['paused'])
        hud.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
